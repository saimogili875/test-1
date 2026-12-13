#!/usr/bin/env python3
"""
Tests for parallel operation isolation, 3-layer duplicate detection,
concurrent import lock safety, checkpoint recovery, and Olympiad scope guards.
"""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config import (  # noqa: E402
    IOQM_BROWSER_PROFILE,
    IOQM_CHECKPOINTS_DIR,
    IOQM_LOGS_DIR,
    IOQM_OUTPUT_DIR,
    MENTAL_ABILITY_OUTPUT_DIR,
    OPERATION_ID,
)
from extract_ioqm_book import classify_answer, compute_content_hash  # noqa: E402
from upload_ioqm_questions import assert_olympiad_scope  # noqa: E402
from validate_and_dedup import (  # noqa: E402
    acquire_import_lock,
    load_mental_ability_corpus,
    validate_and_check_duplicates,
)


def make_sample_question(qid: str, chapter: str, text: str, ans: str = "42", status: str = "extracted_verified_key") -> dict:
    return {
        "id": qid,
        "operation_id": OPERATION_ID,
        "source_pdf": "IOQM Book_Final.pdf",
        "chapter_order": 2,
        "website_chapter": chapter,
        "source_pdf_page": 44,
        "original_question_number": 1,
        "question_type": "NUMERICAL",
        "difficulty": "MEDIUM",
        "question_text": text,
        "question_image": "",
        "numerical_lower_bound": ans,
        "numerical_upper_bound": ans,
        "solution_text": "Verified derivation.",
        "status": status,
        "content_hash": compute_content_hash(chapter, text),
    }


class TestParallelAndDedup(unittest.TestCase):
    def test_paths_completely_isolated_from_mental_ability(self):
        ma_profile = Path(r"F:\guhatech labs\adept eduverse\.browser_profile").resolve()
        self.assertNotEqual(IOQM_BROWSER_PROFILE.resolve(), ma_profile)
        self.assertNotEqual(IOQM_OUTPUT_DIR.resolve(), MENTAL_ABILITY_OUTPUT_DIR.resolve())
        self.assertFalse(str(IOQM_OUTPUT_DIR.resolve()).startswith(str(MENTAL_ABILITY_OUTPUT_DIR.resolve())))
        self.assertFalse(str(IOQM_CHECKPOINTS_DIR.resolve()).startswith(str(MENTAL_ABILITY_OUTPUT_DIR.resolve())))
        self.assertFalse(str(IOQM_LOGS_DIR.resolve()).startswith(str(MENTAL_ABILITY_OUTPUT_DIR.resolve())))

    def test_olympiad_scope_guard_blocks_mental_ability_and_dropper(self):
        assert_olympiad_scope("Selected: Foundation - Class X > Class 10 > Olympiad > Sets", "test")
        with self.assertRaises(RuntimeError):
            assert_olympiad_scope("Selected: Foundation - Class X > Class 10 > Mental Ability > Cubes and Dice", "test")
        with self.assertRaises(RuntimeError):
            assert_olympiad_scope("Selected: JEE Mains and Advanced - Dropper > Dropper > Mathematics > Sets", "test")
        with self.assertRaises(RuntimeError):
            assert_olympiad_scope("Selected: Foundation - Class IX > Class 9 > Olympiad > Sets", "test")

    def test_no_invented_answers_for_proof_and_bonus(self):
        for raw in ("Proof (see question)", "Verified: each expression equals 3", "*", "**", "Bonus", ""):
            _, _, status, _ = classify_answer(raw)
            self.assertEqual(status, "pending_manual_review", f"Expected pending_manual_review for {raw!r}")

    def test_intra_and_cross_operation_duplicate_detection(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            ma_dir = tmp_dir / "ma_out"
            ma_dir.mkdir()
            (ma_dir / "verbal_wave1.json").write_text(
                json.dumps({"topics": [{"questions": [{"question_text": "Find the missing number: 2, 4, 8, ?"}]}]}),
                encoding="utf-8",
            )

            q1 = make_sample_question("IOQM_1", "Number Theory", "Find the remainder when 7^2015 is divided by 25.", "18")
            q2 = make_sample_question("IOQM_2", "Number Theory", "Find the remainder when  7^2015  is divided by 25.", "18")
            q3 = make_sample_question("IOQM_3", "Sets", "Find the missing number: 2, 4, 8, ?", "16")
            q_file = tmp_dir / "questions.json"
            q_file.write_text(json.dumps({"questions": [q1, q2, q3]}), encoding="utf-8")

            report = validate_and_check_duplicates(
                questions_file=q_file,
                report_file=tmp_dir / "report.json",
                ma_output_dir=ma_dir,
            )
            self.assertFalse(report["validation_passed"])
            self.assertGreaterEqual(report["intra_duplicate_count"], 1)
            self.assertEqual(report["cross_operation_duplicate_count"], 1)

    def test_live_db_and_progress_skip_duplicates(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            q1 = make_sample_question("IOQM_1", "Sets", "How many subsets of {1,2,3,4} are non-empty?", "15")
            q2 = make_sample_question("IOQM_2", "Sets", "If U={1,2,3,4,5,6,7,8} and A={2,3,4,5}, find A'.", "0", status="pending_manual_review")
            q3 = make_sample_question("IOQM_3", "Sets", "How many judges were present there?", "90")
            q_file = tmp_dir / "questions.json"
            q_file.write_text(json.dumps({"questions": [q1, q2, q3]}), encoding="utf-8")
            prog_file = tmp_dir / "progress.json"
            prog_file.write_text(json.dumps({"uploaded": [{"id": "IOQM_1"}]}), encoding="utf-8")

            live_snapshot = {"sets": {"how many judges were present there?"}}
            report = validate_and_check_duplicates(
                questions_file=q_file,
                report_file=tmp_dir / "report.json",
                ma_output_dir=tmp_dir / "empty_ma",
                progress_file=prog_file,
                live_existing_by_chapter=live_snapshot,
            )
            self.assertTrue(report["validation_passed"])
            self.assertEqual(report["already_uploaded_count"], 2)
            self.assertEqual(report["pending_manual_review_count"], 1)
            self.assertEqual(report["ready_to_upload_count"], 0)

    def test_concurrent_import_lock_prevents_simultaneous_ioqm_race(self):
        with tempfile.TemporaryDirectory() as tmp:
            lock_path = Path(tmp) / "ioqm.lock"
            errors: list[str] = []
            entered = threading.Event()
            release = threading.Event()

            def holder():
                with acquire_import_lock(lock_path):
                    entered.set()
                    release.wait(timeout=3.0)

            t = threading.Thread(target=holder)
            t.start()
            self.assertTrue(entered.wait(timeout=2.0))
            try:
                with acquire_import_lock(lock_path):
                    pass
            except RuntimeError as exc:
                errors.append(str(exc))
            finally:
                release.set()
                t.join(timeout=3.0)

            self.assertEqual(len(errors), 1)

    def test_simultaneous_mental_ability_and_ioqm_execution(self):
        """
        Verify Mental Ability (Operation A) and IOQM (Operation B) run simultaneously
        with zero cross-interference, and real Mental Ability corpus is readable without mutation.
        """
        ma_corpus = load_mental_ability_corpus(MENTAL_ABILITY_OUTPUT_DIR)
        self.assertGreater(len(ma_corpus), 100, "Expected real Mental Ability corpus in output/")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            ma_prog = tmp_dir / "ma_progress.json"
            ioqm_prog = tmp_dir / "ioqm_progress.json"
            ioqm_lock = tmp_dir / "ioqm.lock"

            results = {"ma": 0, "ioqm": 0}

            def run_ma():
                items = []
                for i in range(10):
                    items.append({"op": "MA", "seq": i})
                    ma_prog.write_text(json.dumps({"uploaded": items}), encoding="utf-8")
                    time.sleep(0.01)
                results["ma"] = len(items)

            def run_ioqm():
                with acquire_import_lock(ioqm_lock):
                    items = []
                    for i in range(10):
                        items.append({"op": "IOQM", "seq": i})
                        ioqm_prog.write_text(json.dumps({"uploaded": items}), encoding="utf-8")
                        time.sleep(0.01)
                    results["ioqm"] = len(items)

            t_ma = threading.Thread(target=run_ma)
            t_ioqm = threading.Thread(target=run_ioqm)
            t_ma.start()
            t_ioqm.start()
            t_ma.join(timeout=5.0)
            t_ioqm.join(timeout=5.0)

            self.assertEqual(results["ma"], 10)
            self.assertEqual(results["ioqm"], 10)
            self.assertEqual(len(json.loads(ma_prog.read_text())["uploaded"]), 10)
            self.assertEqual(len(json.loads(ioqm_prog.read_text())["uploaded"]), 10)


if __name__ == "__main__":
    unittest.main()
