#!/usr/bin/env python3
"""
Playwright uploader for Class 10 Mental Ability questions through the live Admin Console.

Rules enforced:
- Uses real Chrome or Edge (`headless=False`) so the user logs in manually.
- Stores browser profile outside git repo (`../../.browser_profile` or `--profile-dir`).
- Works ONLY on Class 10 -> Mental Ability; never touches Dropper Mathematics.
- Checks existing questions in the target chapter before saving to prevent duplicates.
- Asserts Class 10 + Mental Ability before clicking Save Question.
- Saves progress incrementally to output/upload_progress.json.
"""
from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path
from typing import Optional

from playwright.sync_api import Page, sync_playwright


def norm_text(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def is_class10(name: str) -> bool:
    n = norm_text(name)
    return "class 10" in n or n in {"10", "10th", "x", "class x"}


def is_mental_ability(name: str) -> bool:
    n = norm_text(name)
    return "mental ability" in n or n == "mat"


def match_chapter_name(existing_name: str, target_name: str) -> bool:
    a = re.sub(r"[^a-z0-9]+", " ", norm_text(existing_name)).strip()
    b = re.sub(r"[^a-z0-9]+", " ", norm_text(target_name)).strip()
    if a == b:
        return True
    # Handle singular/plural like "Cubes and Dices" vs "Cubes and Dice"
    if a.rstrip("s") == b.rstrip("s"):
        return True
    if "cube" in a and "dice" in a and "cube" in b and "dice" in b:
        return True
    return False


def wait_for_admin_login(page: Page, timeout_sec: int = 600) -> None:
    print("Waiting for Admin Console Question Bank to load (please log in if prompted)...")
    page.locator('button:has-text("Add Question")').wait_for(state="visible", timeout=timeout_sec * 1000)
    # Also wait for Syllabus Library tree loading spinner to finish
    time.sleep(1.5)
    print("Admin Console logged in and ready!")


def fetch_admin_tree_via_page(page: Page) -> dict:
    """Read academic options & courses from the authenticated browser session (read-only GET)."""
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


def fetch_chapter_questions(page: Page, chapter_id: str) -> list[str]:
    """Return existing normalized question_texts in this chapter to prevent duplicates."""
    texts: list[str] = []
    pg = 1
    while pg <= 10:
        res = page.evaluate(
            """async ({ chapterId, pg }) => {
                let token = null;
                try {
                    if (window.Clerk?.session?.getToken) {
                        token = await window.Clerk.session.getToken();
                    }
                } catch {}
                const headers = token ? { Authorization: `Bearer ${token}` } : {};
                const r = await fetch(`/api/admin-panel/questions/?chapter=${encodeURIComponent(chapterId)}&page=${pg}&page_size=50`, { credentials: 'include', headers });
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
                texts.append(norm_text(qt))
        if isinstance(res, dict) and res.get("next"):
            pg += 1
        else:
            break
    return texts


def upload_one_question_via_ui(
    page: Page,
    q: dict,
    subject_id: str,
    chapter_id: str,
    class_id: str,
    course_title: Optional[str],
    target_chapter_name: str,
) -> None:
    """Use the Admin Console UI modal to upload one question, verifying Class 10 Mental Ability."""
    # Ensure left tree selects target chapter or we pick via LocationPicker / AcademicPicker
    page.locator('button:has-text("Add Question")').click()

    # LocationPickerModal opens first!
    loc_modal = page.locator('div.fixed:has(h3:has-text("Pick Course > Class > Subject > Chapter"))').last
    loc_modal.wait_for(state="visible", timeout=15000)

    # Pick course (wait for courses list to load; click twice if React's activeCourseTitle effect resets activeCourseId)
    if course_title:
        course_btn = loc_modal.locator('button').filter(has_text=course_title).first
        course_btn.wait_for(state="visible", timeout=15000)
        for attempt in range(4):
            if course_btn.is_visible():
                course_btn.click()
            try:
                loc_modal.locator('button').filter(has_text=re.compile(r"Class\s*10", re.I)).first.wait_for(
                    state="visible", timeout=1800
                )
                break
            except Exception:
                pass
    else:
        loc_modal.locator('button').filter(has=page.locator('svg.lucide-graduation-cap')).first.click()

    # Wait for loading spinner inside LocationPickerModal to finish
    loading_loc = loc_modal.locator('text="Loading syllabus tree..."')
    if loading_loc.count() > 0:
        loading_loc.wait_for(state="hidden", timeout=20000)
    time.sleep(0.5)

    # Expand Class 10 if collapsed
    cls_btn = loc_modal.locator('button').filter(has_text=re.compile(r"Class\s*10", re.I)).first
    if cls_btn.count() == 0:
        raise RuntimeError("LocationPickerModal body:\n" + loc_modal.inner_text())
    cls_btn.wait_for(state="visible", timeout=15000)
    # Check if Mental Ability is already visible; if not, click Class 10 to expand
    subj_btn = loc_modal.locator('button').filter(has_text=re.compile(r"Mental\s+Ability", re.I)).first
    if not subj_btn.is_visible():
        cls_btn.click()
        subj_btn.wait_for(state="visible", timeout=5000)

    # Check if chapter is already visible; if not, click Mental Ability to expand
    # Anchor exact chapter name so e.g. "Analogy" does not match "Non-Verbal Analogy"
    ch_btn = loc_modal.locator('button').filter(
        has_text=re.compile(rf"^\s*{re.escape(target_chapter_name)}\s*$", re.I)
    ).first
    if not ch_btn.is_visible():
        subj_btn.click()
        ch_btn.wait_for(state="visible", timeout=5000)

    ch_btn.click()
    # Confirm Selection text shows Class 10 & Mental Ability
    footer_selected = loc_modal.locator('text=/Selected:/').locator('..').inner_text()
    assert is_class10(footer_selected) and is_mental_ability(footer_selected), (
        f"Safety abort! Selected location was {footer_selected!r}, expected Class 10 + Mental Ability"
    )
    loc_modal.locator('button:has-text("Confirm Location")').click()

    # Now QuestionFormModal is open!
    form_modal = page.locator('form').filter(has=page.locator('button:has-text("Save Question")'))
    form_modal.wait_for(state="visible", timeout=15000)

    # Safety check: verify Selected label inside QuestionFormModal shows Class 10 & Mental Ability
    sel_pill = form_modal.locator('p:has-text("Selected:")').inner_text()
    assert is_class10(sel_pill) and is_mental_ability(sel_pill), (
        f"Safety abort before filling! Form selected label: {sel_pill!r}"
    )

    # 1. Question Type
    qtype = q["question_type"]
    if qtype == "SINGLE":
        form_modal.locator('button:has-text("Single")').first.click()
    elif qtype == "NUMERICAL":
        form_modal.locator('button:has-text("Numerical")').first.click()
    else:
        raise ValueError(f"Unsupported question_type: {qtype}")

    # 2. Difficulty (target the specific Difficulty <select> so we never hit AcademicPicker selects)
    diff_select = form_modal.locator('select:has(option[value="EASY"])')
    diff_select.select_option(q.get("difficulty", "MEDIUM"))

    # 3. Question Text
    q_textarea = form_modal.locator('textarea[placeholder*="Enter question problem statement"]')
    q_textarea.fill(q["question_text"])

    # 4. Problem Image (ONLY when picture-based question has question_image)
    if q.get("question_image"):
        img_path = str(Path(q["question_image"]).resolve())
        file_input = form_modal.locator('input[type="file"]').first
        file_input.set_input_files(img_path)
        # Wait until "Problem diagram attached" appears
        form_modal.locator('text="Problem diagram attached"').wait_for(state="visible", timeout=30000)

    # 5. Options or Numerical bounds
    if qtype == "SINGLE":
        opts = q["options"]
        assert len(opts) == 4, "Expected 4 options for pictorial MCQ"
        for idx, opt in enumerate(opts):
            letter = chr(65 + idx)
            opt_input = form_modal.locator(f'input[placeholder*="Option {letter} text"]')
            opt_input.fill(opt["option_text"])
            if opt.get("is_correct"):
                # Click the circular A/B/C/D selector button inside that option row
                row = opt_input.locator("..")
                row.locator(f'button:text-is("{letter}")').click()
    elif qtype == "NUMERICAL":
        lower = str(q["numerical_lower_bound"])
        upper = str(q["numerical_upper_bound"])
        assert lower == upper, f"Expected lower == upper bound, got {lower} != {upper}"
        num_inputs = form_modal.locator('input[type="number"]')
        num_inputs.nth(0).fill(lower)
        num_inputs.nth(1).fill(upper)

    # 6. Solution Text
    sol_textarea = form_modal.locator('textarea[placeholder*="Detailed derivation"]')
    sol_textarea.fill(q.get("solution_text", ""))

    # Final safety check right before clicking Save
    sel_pill_final = form_modal.locator('p:has-text("Selected:")').inner_text()
    assert is_class10(sel_pill_final) and is_mental_ability(sel_pill_final), (
        f"Safety abort before Save! Form selected label: {sel_pill_final!r}"
    )

    form_modal.locator('button:has-text("Save Question")').click()
    # Wait for modal to close cleanly (60s handles slow API cold responses)
    form_modal.wait_for(state="hidden", timeout=60000)
    print(f"Saved Q#{q['source_q']} ({qtype}) cleanly!", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="https://www.adepteduverse.com/admin/questions")
    parser.add_argument("--input", default="output/ch20_preview.json")
    parser.add_argument("--batch", default="", help="Optional JSON file containing a list of topic payloads")
    parser.add_argument("--browser", choices=["chrome", "edge"], default="chrome")
    parser.add_argument("--profile-dir", default=r"F:\guhatech labs\adept eduverse\.browser_profile")
    parser.add_argument("--mode", choices=["probe", "one", "topic"], default="one")
    parser.add_argument("--progress", default="output/upload_progress.json")
    args = parser.parse_args()

    if args.batch:
        raw_batch = json.loads(Path(args.batch).read_text(encoding="utf-8"))
        topic_payloads = raw_batch["topics"] if isinstance(raw_batch, dict) else raw_batch
    else:
        topic_payloads = [json.loads(Path(args.input).read_text(encoding="utf-8"))]

    progress_path = Path(args.progress)
    progress = json.loads(progress_path.read_text(encoding="utf-8")) if progress_path.exists() else {"uploaded": []}
    uploaded_keys = {f"{u['chapter']}:{u['source_q']}:{u['question_type']}" for u in progress["uploaded"]}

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

        meta = fetch_admin_tree_via_page(page)
        Path("output/admin_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

        # Locate Class 10 -> Mental Ability in tree / courses
        tree = meta.get("tree", [])
        if isinstance(tree, dict):
            tree = tree.get("results", [])

        cls10 = next((c for c in tree if is_class10(c.get("name", ""))), None)
        if not cls10:
            raise RuntimeError(f"Could not find Class 10 in admin tree! Classes found: {[c.get('name') for c in tree]}")
        ma_subj = next((s for s in cls10.get("subjects", []) if is_mental_ability(s.get("name", ""))), None)
        if not ma_subj:
            raise RuntimeError(f"Could not find Mental Ability under {cls10.get('name')}! Subjects: {[s.get('name') for s in cls10.get('subjects', [])]}")

        chapters = ma_subj.get("chapters", [])
        Path("output/admin_chapters.json").write_text(
            json.dumps({"class": cls10["name"], "subject": ma_subj["name"], "chapters": chapters}, indent=2),
            encoding="utf-8",
        )
        print(f"Found {len(chapters)} chapters under {cls10['name']} -> {ma_subj['name']}:")
        for ch in chapters:
            print(f"  - {ch.get('name')} (id={ch.get('id')}, count={ch.get('questions_count')})")

        if args.mode == "probe":
            ctx.close()
            return

        courses = meta.get("courses", [])
        if isinstance(courses, dict):
            courses = courses.get("results", [])
        chapter_to_course: dict[str, str] = {}
        for crs in courses:
            c_tree = page.evaluate(
                """async (cid) => {
                    let token = null;
                    try {
                        if (window.Clerk?.session?.getToken) {
                            token = await window.Clerk.session.getToken();
                        }
                    } catch {}
                    const headers = token ? { Authorization: `Bearer ${token}` } : {};
                    const r = await fetch(`/api/admin-panel/courses/${cid}/tree/`, { credentials: 'include', headers });
                    return r.ok ? await r.json() : null;
                }""",
                crs["id"],
            )
            if not c_tree:
                continue
            for cnode in c_tree.get("classes", []):
                if is_class10(cnode.get("name", "")):
                    for snode in cnode.get("subjects", []):
                        if is_mental_ability(snode.get("name", "")):
                            for chn in snode.get("chapters", []):
                                chapter_to_course[str(chn.get("id"))] = crs.get("title")

        total_uploaded = 0
        for payload in topic_payloads:
            target_topic = payload["topic"]
            questions = payload["questions"]
            target_ch = next((ch for ch in chapters if match_chapter_name(ch.get("name", ""), target_topic)), None)
            if not target_ch:
                raise RuntimeError(f"Chapter '{target_topic}' not found under Class 10 -> Mental Ability!")

            ch_id = str(target_ch["id"])
            matching_course_title = chapter_to_course.get(ch_id)
            print(f"\n=== Topic Ch {payload['chapter']}: {target_ch['name']} (id={ch_id}), Course: {matching_course_title} ===")

            existing_texts = set(fetch_chapter_questions(page, ch_id))
            print(f"Existing questions in {target_ch['name']}: {len(existing_texts)}")

            uploaded_this_topic = 0
            for q in questions:
                key = f"{payload['chapter']}:{q['source_q']}:{q['question_type']}"
                q_norm = norm_text(q["question_text"])
                if key in uploaded_keys or q_norm in existing_texts:
                    print(f"Skipping duplicate Q#{q['source_q']} ({q['question_type']})")
                    continue

                saved_ok = False
                for retry in range(2):
                    try:
                        upload_one_question_via_ui(
                            page=page,
                            q=q,
                            subject_id=str(ma_subj["id"]),
                            chapter_id=ch_id,
                            class_id=str(cls10["id"]),
                            course_title=matching_course_title,
                            target_chapter_name=target_ch["name"],
                        )
                        saved_ok = True
                        break
                    except Exception as exc:
                        print(f"Transient error on Q#{q['source_q']} (attempt {retry + 1}): {exc}", flush=True)
                        # Reload page & check backend before retrying so we never duplicate
                        page.goto(args.url, wait_until="domcontentloaded")
                        wait_for_admin_login(page)
                        refreshed = set(fetch_chapter_questions(page, ch_id))
                        if q_norm in refreshed:
                            print(f"Q#{q['source_q']} actually saved on server; continuing.", flush=True)
                            saved_ok = True
                            break
                if not saved_ok:
                    raise RuntimeError(f"Failed to upload Ch {payload['chapter']} Q#{q['source_q']} after retry")
                uploaded_keys.add(key)
                existing_texts.add(q_norm)
                progress["uploaded"].append({
                    "chapter": payload["chapter"],
                    "topic": target_ch["name"],
                    "source_q": q["source_q"],
                    "question_type": q["question_type"],
                    "question_text": q["question_text"],
                })
                progress_path.write_text(json.dumps(progress, indent=2, ensure_ascii=False), encoding="utf-8")
                uploaded_this_topic += 1
                total_uploaded += 1
                if args.mode == "one":
                    print("Mode 'one': uploaded 1 question. Stopping for user verification.")
                    ctx.close()
                    return

            print(f"Topic complete: uploaded {uploaded_this_topic} question(s) for {target_ch['name']}.")

        print(f"\nAll done! Uploaded {total_uploaded} question(s) across {len(topic_payloads)} topic(s).")
        time.sleep(2)
        ctx.close()


if __name__ == "__main__":
    main()
