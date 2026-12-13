#!/usr/bin/env python3
"""
Isolated Playwright uploader for IOQM Class 10 Olympiad questions (IOQM_2026_BOOK_01).

Strict isolation & safety guarantees:
- Uses dedicated browser profile `olympiad class 10th/.browser_profile_ioqm` (never touches Mental Ability's `.browser_profile`).
- Enforces exclusive OS file lock (`checkpoints/ioqm_import.lock`) to block simultaneous import races.
- Refuses to import unless `ioqm_output/validation_report.json` has `validation_passed: true`.
- Never uploads `pending_manual_review` questions.
- Works ONLY on `Foundation - Class X` -> `Class 10` -> `Olympiad`; aborts immediately if `Mental Ability` or `Dropper` ever appears.
- Checks existing live questions in each chapter before uploading and after any error retry.
"""
from __future__ import annotations

import argparse
import json
import logging
import re
import sys
import time
from pathlib import Path
from typing import Any, Optional

from playwright.sync_api import Page, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import (  # noqa: E402
    BOOK_SECTIONS,
    IOQM_BROWSER_PROFILE,
    IOQM_LOGS_DIR,
    IOQM_OUTPUT_DIR,
    OPERATION_ID,
    TARGET_COURSE_TITLE,
    is_class10,
    is_forbidden_subject,
    is_olympiad,
    match_chapter_name,
    norm_text,
)
from validate_and_dedup import acquire_import_lock, validate_and_check_duplicates  # noqa: E402


def setup_logger() -> logging.Logger:
    IOQM_LOGS_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("ioqm_upload")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    fh = logging.FileHandler(IOQM_LOGS_DIR / "upload.log", encoding="utf-8")
    fh.setFormatter(fmt)
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    logger.addHandler(fh)
    logger.addHandler(sh)
    return logger


def atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def wait_for_admin_login(page: Page, timeout_sec: int = 600) -> None:
    print("Waiting for Admin Console Question Bank to load (please log in if prompted)...", flush=True)
    page.locator('button:has-text("Add Question")').wait_for(state="visible", timeout=timeout_sec * 1000)
    time.sleep(1.5)
    print("Admin Console logged in and ready!", flush=True)


def fetch_admin_meta(page: Page) -> dict[str, Any]:
    return page.evaluate(
        """async () => {
            let token = null;
            try {
                if (window.Clerk?.session?.getToken) {
                    token = await window.Clerk.session.getToken();
                }
            } catch {}
            const headers = token ? { Authorization: `Bearer ${token}` } : {};
            const getJson = async (url) => {
                const r = await fetch(url, { credentials: 'include', headers });
                if (!r.ok) return { _error: r.status, _url: url };
                return await r.json();
            };
            const options = await getJson('/api/admin-panel/options/');
            const tree = await getJson('/api/admin-panel/questions/tree/');
            const courses = await getJson('/api/admin-panel/courses/?page_size=100');
            return { options, tree, courses };
        }"""
    )


def ensure_olympiad_chapter(page: Page, subject_id: str, course_id: Optional[str], chapter_name: str) -> dict[str, Any]:
    """Ensure a book section exists as a Chapter under Class 10 -> Olympiad via existing get-or-create endpoint."""
    return page.evaluate(
        """async ({ subjectId, courseId, name }) => {
            let token = null;
            try {
                if (window.Clerk?.session?.getToken) {
                    token = await window.Clerk.session.getToken();
                }
            } catch {}
            const headers = { 'Content-Type': 'application/json' };
            if (token) headers.Authorization = `Bearer ${token}`;
            const r = await fetch('/api/admin-panel/chapters/get-or-create/', {
                method: 'POST',
                credentials: 'include',
                headers,
                body: JSON.stringify({ subject: subjectId, course_id: courseId, name }),
            });
            return { ok: r.ok, status: r.status, data: await r.json() };
        }""",
        {"subjectId": subject_id, "courseId": course_id, "name": chapter_name},
    )


def fetch_chapter_question_texts(page: Page, chapter_id: str) -> set[str]:
    texts: set[str] = set()
    pg = 1
    while pg <= 20:
        res = page.evaluate(
            """async ({ chapterId, pg }) => {
                let token = null;
                try {
                    if (window.Clerk?.session?.getToken) {
                        token = await window.Clerk.session.getToken();
                    }
                } catch {}
                const headers = token ? { Authorization: `Bearer ${token}` } : {};
                const r = await fetch(`/api/admin-panel/questions/?chapter=${encodeURIComponent(chapterId)}&page=${pg}&page_size=50`, {
                    credentials: 'include',
                    headers
                });
                if (!r.ok) return null;
                return await r.json();
            }""",
            {"chapterId": chapter_id, "pg": pg},
        )
        if not res:
            break
        items = res.get("results", res) if isinstance(res, dict) else res
        if not isinstance(items, list) or not items:
            break
        for it in items:
            qt = it.get("question_text", "")
            if qt:
                texts.add(norm_text(qt))
        if isinstance(res, dict) and res.get("next"):
            pg += 1
        else:
            break
    return texts


def assert_olympiad_scope(label: str, context: str) -> None:
    if is_forbidden_subject(label):
        raise RuntimeError(f"SAFETY ABORT ({context}): Forbidden subject detected in {label!r}")
    if not (is_class10(label) and is_olympiad(label)):
        raise RuntimeError(f"SAFETY ABORT ({context}): Expected Class 10 + Olympiad, got {label!r}")


def upload_one_question_via_ui(
    page: Page,
    q: dict[str, Any],
    course_title: str,
    target_chapter_name: str,
) -> None:
    page.locator('button:has-text("Add Question")').click()

    loc_modal = page.locator('div.fixed:has(h3:has-text("Pick Course > Class > Subject > Chapter"))').last
    loc_modal.wait_for(state="visible", timeout=15000)

    course_btn = loc_modal.locator("button").filter(has_text=course_title).first
    course_btn.wait_for(state="visible", timeout=15000)
    for _ in range(4):
        if course_btn.is_visible():
            course_btn.click()
        try:
            loc_modal.locator("button").filter(has_text=re.compile(r"Class\s*10", re.I)).first.wait_for(
                state="visible", timeout=1800
            )
            break
        except Exception:
            pass

    loading_loc = loc_modal.locator('text="Loading syllabus tree..."')
    if loading_loc.count() > 0:
        loading_loc.wait_for(state="hidden", timeout=20000)
    time.sleep(0.5)

    cls_btn = loc_modal.locator("button").filter(has_text=re.compile(r"Class\s*10", re.I)).first
    cls_btn.wait_for(state="visible", timeout=15000)

    subj_btn = loc_modal.locator("button").filter(has_text=re.compile(r"^\s*Olympiad\s*$", re.I)).first
    if not subj_btn.is_visible():
        cls_btn.click()
        subj_btn.wait_for(state="visible", timeout=5000)

    ch_btn = loc_modal.locator("button").filter(
        has_text=re.compile(rf"^\s*{re.escape(target_chapter_name)}\s*$", re.I)
    ).first
    if not ch_btn.is_visible():
        subj_btn.click()
        ch_btn.wait_for(state="visible", timeout=5000)
    ch_btn.click()

    footer_selected = loc_modal.locator("text=/Selected:/").locator("..").inner_text()
    assert_olympiad_scope(footer_selected, "LocationPickerModal")
    loc_modal.locator('button:has-text("Confirm Location")').click()

    form_modal = page.locator("form").filter(has=page.locator('button:has-text("Save Question")'))
    form_modal.wait_for(state="visible", timeout=15000)

    sel_pill = form_modal.locator('p:has-text("Selected:")').inner_text()
    assert_olympiad_scope(sel_pill, "QuestionFormModal-open")

    qtype = q["question_type"]
    if qtype == "SINGLE":
        form_modal.locator('button:has-text("Single")').first.click()
    elif qtype == "MULTIPLE":
        form_modal.locator('button:has-text("Multiple")').first.click()
    elif qtype == "NUMERICAL":
        form_modal.locator('button:has-text("Numerical")').first.click()
    elif qtype == "multi_part_numerical":
        form_modal.locator('button:has-text("Multi-Part")').first.click()
    elif qtype == "symbolic_numerical":
        form_modal.locator('button:has-text("Symbolic")').first.click()
    else:
        raise ValueError(f"Unsupported question_type: {qtype}")

    diff_select = form_modal.locator('select:has(option[value="EASY"])')
    diff_select.select_option(q.get("difficulty", "MEDIUM"))

    q_textarea = form_modal.locator('textarea[placeholder*="Enter question problem statement"]')
    q_textarea.fill(q["question_text"])

    if q.get("question_image"):
        img_path = str(Path(q["question_image"]).resolve())
        file_input = form_modal.locator('input[type="file"]').first
        file_input.set_input_files(img_path)
        form_modal.locator('text="Problem diagram attached"').wait_for(state="visible", timeout=30000)

    if qtype in {"SINGLE", "MULTIPLE"}:
        opts = q["options"]
        for idx, opt in enumerate(opts):
            letter = chr(65 + idx)
            opt_input = form_modal.locator(f'input[placeholder*="Option {letter} text"]')
            opt_input.fill(opt["option_text"])
            if opt.get("is_correct"):
                row = opt_input.locator("..")
                row.locator(f'button:text-is("{letter}")').click()
    elif qtype == "NUMERICAL":
        num_inputs = form_modal.locator('input[type="number"]')
        num_inputs.nth(0).fill(str(q["numerical_lower_bound"]))
        num_inputs.nth(1).fill(str(q["numerical_upper_bound"]))
    elif qtype == "multi_part_numerical":
        mp = q["multi_part_answers"]
        items = list(mp.items()) if isinstance(mp, dict) else [(f"part_{i+1}", v) for i, v in enumerate(mp)]
        # Ensure enough rows
        for _ in range(max(0, len(items) - 2)):
            form_modal.locator('button:has-text("Add Part")').click()
        part_labels = form_modal.locator('input[placeholder^="part_"]')
        part_vals = form_modal.locator('input[placeholder="Numeric value"]')
        for idx, (lbl, val) in enumerate(items):
            part_labels.nth(idx).fill(str(lbl))
            part_vals.nth(idx).fill(str(val))
    elif qtype == "symbolic_numerical":
        sym_input = form_modal.locator('input[placeholder*="frac"]')
        sym_input.fill(str(q["symbolic_answer"]))

    sol_textarea = form_modal.locator('textarea[placeholder*="Detailed derivation"]')
    sol_textarea.fill(q.get("solution_text", ""))

    sel_pill_final = form_modal.locator('p:has-text("Selected:")').inner_text()
    assert_olympiad_scope(sel_pill_final, "QuestionFormModal-before-save")

    form_modal.locator('button:has-text("Save Question")').click()
    form_modal.wait_for(state="hidden", timeout=60000)


def main() -> None:
    parser = argparse.ArgumentParser(description="Upload validated IOQM Class 10 Olympiad questions.")
    parser.add_argument("--url", default="https://www.adepteduverse.com/admin/questions")
    parser.add_argument("--input", default=str(IOQM_OUTPUT_DIR / "questions.json"))
    parser.add_argument("--validation-report", default=str(IOQM_OUTPUT_DIR / "validation_report.json"))
    parser.add_argument("--progress", default=str(IOQM_OUTPUT_DIR / "upload_progress.json"))
    parser.add_argument("--browser", choices=["chrome", "edge"], default="chrome")
    parser.add_argument("--profile-dir", default=str(IOQM_BROWSER_PROFILE))
    parser.add_argument("--mode", choices=["probe", "dry-run", "one", "chapter", "all"], default="dry-run")
    parser.add_argument("--chapter", type=int, default=0, help="Chapter order 1..11 for --mode chapter")
    parser.add_argument("--max-chapter", type=int, default=0, help="Upload ready questions up to this chapter_order (inclusive)")
    parser.add_argument("--limit", type=int, default=0, help="Max number of ready questions to upload in this run (0 = all)")
    parser.add_argument("--ensure-chapters", action="store_true", help="Create missing sections 9-11 under Class 10 Olympiad")
    args = parser.parse_args()

    logger = setup_logger()
    input_path = Path(args.input)
    report_path = Path(args.validation_report)
    progress_path = Path(args.progress)

    if not input_path.exists():
        raise SystemExit(f"Input file missing: {input_path}")

    with acquire_import_lock():
        # Always run/verify validation gate before touching live upload
        report = validate_and_check_duplicates(
            questions_file=input_path,
            report_file=report_path,
            progress_file=progress_path,
        )
        if not report["validation_passed"]:
            raise SystemExit(
                f"ABORTED: Validation/duplicate gate failed! invalid={report['invalid_count']}, "
                f"intra_dups={report['intra_duplicate_count']}, cross_op_dups={report['cross_operation_duplicate_count']}"
            )

        data = json.loads(input_path.read_text(encoding="utf-8"))
        all_questions = data.get("questions", [])
        ready_ids = set(report["ready_to_upload_ids"])
        candidates = [q for q in all_questions if q["id"] in ready_ids]
        if args.chapter:
            candidates = [q for q in candidates if int(q["chapter_order"]) == args.chapter]
        if args.max_chapter:
            candidates = [q for q in candidates if int(q["chapter_order"]) <= args.max_chapter]
        if args.limit > 0:
            candidates = candidates[: args.limit]

        if args.mode == "dry-run":
            logger.info(
                "DRY-RUN OK | Operation=%s | Candidates ready=%d | Pending manual review=%d | Already uploaded=%d",
                OPERATION_ID,
                len(candidates),
                report["pending_manual_review_count"],
                report["already_uploaded_count"],
            )
            return

        progress = (
            json.loads(progress_path.read_text(encoding="utf-8"))
            if progress_path.exists()
            else {"operation_id": OPERATION_ID, "uploaded": []}
        )
        uploaded_ids = {u["id"] for u in progress.get("uploaded", []) if u.get("id")}

        profile_dir = Path(args.profile_dir)
        profile_dir.mkdir(parents=True, exist_ok=True)
        channel = "chrome" if args.browser == "chrome" else "msedge"

        with sync_playwright() as p:
            ctx = p.chromium.launch_persistent_context(
                user_data_dir=str(profile_dir),
                channel=channel,
                headless=False,
                viewport={"width": 1380, "height": 900},
            )
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto(args.url, wait_until="domcontentloaded")
            wait_for_admin_login(page)

            meta = fetch_admin_meta(page)
            atomic_write_json(IOQM_OUTPUT_DIR / "admin_meta_ioqm.json", meta)

            tree = meta.get("tree", [])
            if isinstance(tree, dict):
                tree = tree.get("results", [])

            cls10 = next((c for c in tree if is_class10(c.get("name", ""))), None)
            if not cls10:
                raise RuntimeError("Class 10 not found in live tree.")
            oly_subj = next((s for s in cls10.get("subjects", []) if is_olympiad(s.get("name", ""))), None)
            if not oly_subj:
                raise RuntimeError("Class 10 -> Olympiad subject not found in live tree.")

            courses = meta.get("courses", [])
            if isinstance(courses, dict):
                courses = courses.get("results", [])
            target_course = next((c for c in courses if TARGET_COURSE_TITLE.lower() in c.get("title", "").lower()), None)
            course_id = str(target_course["id"]) if target_course else None
            course_title = target_course["title"] if target_course else TARGET_COURSE_TITLE

            chapters = oly_subj.get("chapters", [])
            if args.ensure_chapters:
                for sec in BOOK_SECTIONS:
                    if not any(match_chapter_name(ch.get("name", ""), sec.website_chapter_name) for ch in chapters):
                        res = ensure_olympiad_chapter(page, str(oly_subj["id"]), course_id, sec.website_chapter_name)
                        logger.info("get-or-create chapter %s -> %s", sec.website_chapter_name, res.get("status"))
                meta = fetch_admin_meta(page)
                tree = meta.get("tree", [])
                if isinstance(tree, dict):
                    tree = tree.get("results", [])
                cls10 = next((c for c in tree if is_class10(c.get("name", ""))), None)
                oly_subj = next((s for s in cls10.get("subjects", []) if is_olympiad(s.get("name", ""))), None)
                chapters = oly_subj.get("chapters", [])

            if args.mode == "probe":
                logger.info("Class 10 -> Olympiad chapters on server (%d):", len(chapters))
                for ch in chapters:
                    logger.info("  - %s (id=%s, count=%s)", ch.get("name"), ch.get("id"), ch.get("questions_count"))
                ctx.close()
                return

            # Group candidates by website chapter and check live DB duplicates before each chapter
            by_chap: dict[str, list[dict[str, Any]]] = {}
            for q in candidates:
                by_chap.setdefault(q["website_chapter"], []).append(q)

            live_cache: dict[str, set[str]] = {}
            for ch_name, qs in by_chap.items():
                target_ch = next((ch for ch in chapters if match_chapter_name(ch.get("name", ""), ch_name)), None)
                if not target_ch:
                    raise RuntimeError(f"Chapter '{ch_name}' missing under Class 10 -> Olympiad! Run with --ensure-chapters first.")
                ch_id = str(target_ch["id"])
                existing_texts = fetch_chapter_question_texts(page, ch_id)
                live_cache[norm_text(ch_name)] = existing_texts
                logger.info("Chapter '%s' (id=%s): %d existing questions on server.", target_ch["name"], ch_id, len(existing_texts))

                for q in qs:
                    q_norm = norm_text(q["question_text"])
                    if q["id"] in uploaded_ids or q_norm in existing_texts:
                        logger.info("Skipping duplicate %s", q["id"])
                        continue

                    saved_ok = False
                    for attempt in range(2):
                        try:
                            upload_one_question_via_ui(page, q, course_title, target_ch["name"])
                            saved_ok = True
                            break
                        except Exception as exc:
                            logger.warning("Attempt %d error on %s: %s", attempt + 1, q["id"], exc)
                            page.goto(args.url, wait_until="domcontentloaded")
                            wait_for_admin_login(page)
                            if q_norm in fetch_chapter_question_texts(page, ch_id):
                                logger.info("%s already saved on server after transient error.", q["id"])
                                saved_ok = True
                                break
                    if not saved_ok:
                        raise RuntimeError(f"Failed uploading {q['id']} after retry")

                    uploaded_ids.add(q["id"])
                    existing_texts.add(q_norm)
                    progress["uploaded"].append({
                        "id": q["id"],
                        "operation_id": OPERATION_ID,
                        "chapter": target_ch["name"],
                        "source_pdf_page": q["source_pdf_page"],
                        "original_question_number": q["original_question_number"],
                        "question_type": q["question_type"],
                        "question_text": q["question_text"],
                        "content_hash": q["content_hash"],
                    })
                    atomic_write_json(progress_path, progress)
                    logger.info("Uploaded %s cleanly.", q["id"])
                    if args.mode == "one":
                        ctx.close()
                        return

            ctx.close()


if __name__ == "__main__":
    main()
