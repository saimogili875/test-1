#!/usr/bin/env python3
"""
Validator and 3-layer Duplicate Detector for IOQM Class 10 Olympiad (IOQM_2026_BOOK_01).

Checks:
1. Question schema, non-empty text, balanced KaTeX '$' delimiters, valid image files (<= 5 MB).
2. Answer integrity (no auto-invented answers; `pending_manual_review` isolated from upload).
3. Layer 1: Intra-operation duplicates (ID, normalized text + chapter, content_hash).
4. Layer 2: Cross-operation duplicates vs Mental Ability (read-only scan of Mental Ability JSONs).
5. Layer 3: Existing IOQM upload progress / live DB snapshot duplicates.
6. Writes `ioqm_output/validation_report.json` with `validation_passed` gate flag.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import re
import sys
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import (  # noqa: E402
    IOQM_CHECKPOINTS_DIR,
    IOQM_LOCK_FILE,
    IOQM_LOGS_DIR,
    IOQM_OUTPUT_DIR,
    MENTAL_ABILITY_OUTPUT_DIR,
    MENTAL_ABILITY_READONLY_FILES,
    OPERATION_ID,
    norm_text,
)

MAX_IMAGE_BYTES = 5 * 1024 * 1024


def setup_logger() -> logging.Logger:
    IOQM_LOGS_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("ioqm_validate")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    fh = logging.FileHandler(IOQM_LOGS_DIR / "validate.log", encoding="utf-8")
    fh.setFormatter(fmt)
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    logger.addHandler(fh)
    logger.addHandler(sh)
    return logger


@contextmanager
def acquire_import_lock(lock_path: Path = IOQM_LOCK_FILE) -> Iterator[None]:
    """
    Exclusive OS-level non-blocking file lock preventing simultaneous IOQM import runs.
    Never touches Mental Ability's files or browser profile.
    """
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fh = open(lock_path, "a+", encoding="utf-8")
    locked = False
    try:
        if os.name == "nt":
            import msvcrt
            fh.seek(0)
            if fh.tell() == 0 and os.path.getsize(lock_path) == 0:
                fh.write("0")
                fh.flush()
            fh.seek(0)
            try:
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                locked = True
            except OSError as exc:
                raise RuntimeError(f"Another IOQM import process holds lock {lock_path}: {exc}") from exc
        else:
            import fcntl
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                locked = True
            except OSError as exc:
                raise RuntimeError(f"Another IOQM import process holds lock {lock_path}: {exc}") from exc
        yield
    finally:
        if locked:
            if os.name == "nt":
                import msvcrt
                fh.seek(0)
                try:
                    msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
                except OSError:
                    pass
            else:
                import fcntl
                try:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
                except OSError:
                    pass
        fh.close()


def has_balanced_latex_dollars(text: str) -> bool:
    if not text:
        return True
    cleaned = text.replace(r"\$", "")
    # Remove $$...$$ blocks first
    cleaned = re.sub(r"\$\$[\s\S]*?\$\$", " ", cleaned)
    if "$$" in cleaned:
        return False
    return cleaned.count("$") % 2 == 0


def load_mental_ability_corpus(ma_dir: Path = MENTAL_ABILITY_OUTPUT_DIR) -> set[str]:
    """Read-only load of normalized question texts from Operation A (Mental Ability)."""
    corpus: set[str] = set()
    if not ma_dir.exists():
        return corpus
    for fname in MENTAL_ABILITY_READONLY_FILES:
        fpath = ma_dir / fname
        if not fpath.exists():
            continue
        try:
            data = json.loads(fpath.read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(data, dict):
            for q in data.get("questions", []) or []:
                qt = q.get("question_text") or q.get("question_text_hint") or ""
                if norm_text(qt):
                    corpus.add(norm_text(qt))
            for t in data.get("topics", []) or []:
                for q in t.get("questions", []) or []:
                    qt = q.get("question_text") or ""
                    if norm_text(qt):
                        corpus.add(norm_text(qt))
            for u in data.get("uploaded", []) or []:
                qt = u.get("question_text") or ""
                if norm_text(qt):
                    corpus.add(norm_text(qt))
    return corpus


def validate_question_record(q: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    for req in (
        "id", "operation_id", "source_pdf", "source_pdf_page",
        "original_question_number", "website_chapter", "question_type", "question_text",
    ):
        val = q.get(req)
        if val is None or (isinstance(val, str) and not val.strip()):
            errors.append(f"missing_required_field:{req}")

    if q.get("operation_id") != OPERATION_ID:
        errors.append(f"invalid_operation_id:{q.get('operation_id')}")

    qtext = q.get("question_text", "")
    if not has_balanced_latex_dollars(qtext):
        errors.append("unbalanced_latex_delimiters_in_question")
    if q.get("solution_text") and not has_balanced_latex_dollars(q["solution_text"]):
        errors.append("unbalanced_latex_delimiters_in_solution")

    img = q.get("question_image", "")
    if img:
        img_path = Path(img)
        if not img_path.exists():
            errors.append(f"missing_image_file:{img}")
        else:
            sz = img_path.stat().st_size
            if sz > MAX_IMAGE_BYTES or sz == 0:
                errors.append(f"invalid_image_size:{sz}")
            try:
                with Image.open(img_path) as im:
                    im.verify()
            except Exception:
                errors.append("corrupt_image_file")

    # If still pending_manual_review or skipped_duplicate_in_source_book, ensure no answer fabrication
    if q.get("status") in {"pending_manual_review", "skipped_duplicate_in_source_book"}:
        return errors

    qtype = q.get("question_type")
    if qtype == "NUMERICAL":
        lo = q.get("numerical_lower_bound")
        hi = q.get("numerical_upper_bound")
        if lo is None or hi is None or str(lo).strip() == "" or str(hi).strip() == "":
            errors.append("missing_numerical_bounds")
        else:
            try:
                if float(lo) > float(hi):
                    errors.append("numerical_lower_gt_upper")
            except (TypeError, ValueError):
                errors.append("non_numeric_numerical_bound")
    elif qtype == "multi_part_numerical":
        mp = q.get("multi_part_answers")
        if not mp or not isinstance(mp, (dict, list)):
            errors.append("missing_multi_part_answers")
        else:
            vals = mp.values() if isinstance(mp, dict) else mp
            for v in vals:
                try:
                    float(v)
                except (TypeError, ValueError):
                    errors.append(f"non_numeric_multipart_value:{v}")
    elif qtype == "symbolic_numerical":
        if not str(q.get("symbolic_answer", "")).strip():
            errors.append("missing_symbolic_answer")
    elif qtype in {"SINGLE", "MULTIPLE"}:
        opts = q.get("options") or []
        if len(opts) < 2:
            errors.append("insufficient_mcq_options")
        correct_n = sum(1 for o in opts if o.get("is_correct"))
        if qtype == "SINGLE" and correct_n != 1:
            errors.append(f"single_mcq_correct_count_{correct_n}")
        if qtype == "MULTIPLE" and correct_n < 1:
            errors.append("multiple_mcq_no_correct_option")
    else:
        errors.append(f"unsupported_question_type:{qtype}")

    return errors


def validate_and_check_duplicates(
    questions_file: Path,
    report_file: Path,
    ma_output_dir: Path = MENTAL_ABILITY_OUTPUT_DIR,
    progress_file: Path | None = None,
    live_existing_by_chapter: dict[str, set[str]] | None = None,
) -> dict[str, Any]:
    data = json.loads(questions_file.read_text(encoding="utf-8"))
    questions: list[dict[str, Any]] = data.get("questions", [])

    ma_corpus = load_mental_ability_corpus(ma_output_dir)

    uploaded_ids: set[str] = set()
    if progress_file and progress_file.exists():
        prog = json.loads(progress_file.read_text(encoding="utf-8"))
        uploaded_ids = {u.get("id", "") for u in prog.get("uploaded", []) if u.get("id")}

    seen_ids: set[str] = set()
    seen_chapter_text: dict[str, list[str]] = defaultdict(list)
    seen_hashes: dict[str, list[str]] = defaultdict(list)
    seen_img_hashes: dict[str, list[str]] = defaultdict(list)

    invalid_items: list[dict[str, Any]] = []
    intra_duplicates: list[dict[str, Any]] = []
    source_book_duplicates_skipped: list[dict[str, Any]] = []
    cross_op_duplicates: list[dict[str, Any]] = []
    already_uploaded: list[str] = []
    pending_review: list[str] = []
    ready_to_upload: list[str] = []

    for q in questions:
        qid = q.get("id", "")
        chap = q.get("website_chapter", "")
        qnorm = norm_text(q.get("question_text", ""))
        chash = q.get("content_hash", "")
        status = q.get("status", "")

        errs = validate_question_record(q)
        if errs:
            invalid_items.append({"id": qid, "errors": errs})

        # Layer 1: Intra-operation duplicate check
        if qid in seen_ids:
            intra_duplicates.append({"id": qid, "reason": "duplicate_id"})
        seen_ids.add(qid)

        if status == "skipped_duplicate_in_source_book":
            source_book_duplicates_skipped.append({"id": qid, "duplicate_of": q.get("duplicate_of", "")})
            continue

        if qnorm:
            key = f"{norm_text(chap)}||{qnorm}"
            if key in seen_chapter_text:
                intra_duplicates.append({"id": qid, "reason": "duplicate_chapter_question_text", "conflicts_with": seen_chapter_text[key]})
            seen_chapter_text[key].append(qid)

        if chash:
            if chash in seen_hashes:
                intra_duplicates.append({"id": qid, "reason": "duplicate_content_hash", "conflicts_with": seen_hashes[chash]})
            seen_hashes[chash].append(qid)

        img = q.get("question_image", "")
        if img and Path(img).exists():
            ihash = hashlib.sha256(Path(img).read_bytes()).hexdigest()
            if ihash in seen_img_hashes:
                intra_duplicates.append({"id": qid, "reason": "duplicate_figure_sha256", "conflicts_with": seen_img_hashes[ihash]})
            seen_img_hashes[ihash].append(qid)

        # Layer 2: Cross-operation duplicate check against Mental Ability
        if qnorm and qnorm in ma_corpus:
            cross_op_duplicates.append({"id": qid, "reason": "matches_mental_ability_question_text"})

        # Layer 3: Already uploaded / Live DB duplicate check
        live_set = (live_existing_by_chapter or {}).get(norm_text(chap), set())
        if qid in uploaded_ids or (qnorm and qnorm in live_set):
            already_uploaded.append(qid)
            continue

        if status == "pending_manual_review":
            pending_review.append(qid)
        elif not errs:
            ready_to_upload.append(qid)

    validation_passed = (len(invalid_items) == 0 and len(intra_duplicates) == 0 and len(cross_op_duplicates) == 0)
    report = {
        "operation_id": OPERATION_ID,
        "validation_passed": validation_passed,
        "total_questions": len(questions),
        "ready_to_upload_count": len(ready_to_upload),
        "pending_manual_review_count": len(pending_review),
        "source_book_duplicates_skipped_count": len(source_book_duplicates_skipped),
        "already_uploaded_count": len(already_uploaded),
        "invalid_count": len(invalid_items),
        "intra_duplicate_count": len(intra_duplicates),
        "cross_operation_duplicate_count": len(cross_op_duplicates),
        "mental_ability_corpus_size": len(ma_corpus),
        "invalid_items": invalid_items,
        "intra_duplicates": intra_duplicates,
        "source_book_duplicates_skipped": source_book_duplicates_skipped,
        "cross_operation_duplicates": cross_op_duplicates,
        "already_uploaded_ids": already_uploaded,
        "pending_manual_review_ids": pending_review,
        "ready_to_upload_ids": ready_to_upload,
    }
    report_file.parent.mkdir(parents=True, exist_ok=True)
    tmp = report_file.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(report_file)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate IOQM extracted questions and run duplicate detection.")
    parser.add_argument("--input", default=str(IOQM_OUTPUT_DIR / "questions.json"))
    parser.add_argument("--report", default=str(IOQM_OUTPUT_DIR / "validation_report.json"))
    parser.add_argument("--progress", default=str(IOQM_OUTPUT_DIR / "upload_progress.json"))
    args = parser.parse_args()

    logger = setup_logger()
    report = validate_and_check_duplicates(
        questions_file=Path(args.input),
        report_file=Path(args.report),
        progress_file=Path(args.progress),
    )
    logger.info(
        "Validation passed=%s | total=%d | ready=%d | pending_review=%d | already_uploaded=%d | invalid=%d | intra_dups=%d | cross_op_dups=%d",
        report["validation_passed"],
        report["total_questions"],
        report["ready_to_upload_count"],
        report["pending_manual_review_count"],
        report["already_uploaded_count"],
        report["invalid_count"],
        report["intra_duplicate_count"],
        report["cross_operation_duplicate_count"],
    )
    if not report["validation_passed"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
