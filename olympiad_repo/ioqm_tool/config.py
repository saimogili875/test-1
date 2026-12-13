"""
Configuration and safety rules for the isolated IOQM Class 10 Olympiad pipeline.

Operation: IOQM Class 10 (IOQM_2026_BOOK_01)
Source: IOQM Book_Final.pdf (167 pages)
Target website scope: Course "Foundation - Class X" -> Class 10 -> Subject "Olympiad" ONLY.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


OPERATION_NAME = "IOQM Class 10"
OPERATION_ID = "IOQM_2026_BOOK_01"
SOURCE_PDF_NAME = "IOQM Book_Final.pdf"
TOTAL_PDF_PAGES = 167

# Isolated workspace directories (completely separate from Mental Ability's output/ & .browser_profile/)
BASE_DIR = Path(r"F:\guhatech labs\adept eduverse\olympiad class 10th")
DEFAULT_PDF_PATH = BASE_DIR / SOURCE_PDF_NAME
IOQM_OUTPUT_DIR = BASE_DIR / "ioqm_output"
IOQM_IMAGES_DIR = IOQM_OUTPUT_DIR / "figures"
IOQM_LOGS_DIR = BASE_DIR / "logs"
IOQM_CHECKPOINTS_DIR = BASE_DIR / "checkpoints"
IOQM_BROWSER_PROFILE = BASE_DIR / ".browser_profile_ioqm"
IOQM_LOCK_FILE = IOQM_CHECKPOINTS_DIR / "ioqm_import.lock"

# Read-only reference to existing Mental Ability artifacts for cross-operation duplicate checks
MENTAL_ABILITY_OUTPUT_DIR = Path(r"F:\guhatech labs\adept eduverse\output")
MENTAL_ABILITY_READONLY_FILES = [
    "questions.json",
    "ch20_preview.json",
    "verbal_wave1.json",
    "verbal_pictorial_wave2.json",
    "nonverbal_wave3.json",
    "nonverbal_wave4.json",
    "upload_progress.json",
]

# Known live academic IDs (verified from admin_meta.json; refreshed dynamically at runtime)
TARGET_COURSE_TITLE = "Foundation - Class X"
TARGET_CLASS_NAME = "Class 10"
TARGET_SUBJECT_NAME = "Olympiad"
TARGET_EXAM_NAME = "Olympiad"


@dataclass(frozen=True)
class BookSection:
    order: int
    book_title: str
    website_chapter_name: str
    section_code: str
    chapter_start_page: int
    chapter_end_page: int
    question_start_page: int
    question_end_page: int
    answer_start_page: int
    answer_end_page: int
    expected_questions: int
    has_subpapers: bool = False


BOOK_SECTIONS: list[BookSection] = [
    BookSection(
        order=1,
        book_title="Sets",
        website_chapter_name="Sets",
        section_code="CH01",
        chapter_start_page=4,
        chapter_end_page=12,
        question_start_page=11,
        question_end_page=12,
        answer_start_page=12,
        answer_end_page=12,
        expected_questions=15,
    ),
    BookSection(
        order=2,
        book_title="Number Theory",
        website_chapter_name="Number Theory",
        section_code="CH02",
        chapter_start_page=13,
        chapter_end_page=47,
        question_start_page=44,
        question_end_page=46,
        answer_start_page=46,
        answer_end_page=47,
        expected_questions=60,
    ),
    BookSection(
        order=3,
        book_title="Polynomials",
        website_chapter_name="Polynomials",
        section_code="CH03",
        chapter_start_page=48,
        chapter_end_page=65,
        question_start_page=63,
        question_end_page=64,
        answer_start_page=65,
        answer_end_page=65,
        expected_questions=40,
    ),
    BookSection(
        order=4,
        book_title="Geometry",
        website_chapter_name="Geometry",
        section_code="CH04",
        chapter_start_page=66,
        chapter_end_page=96,
        question_start_page=89,
        question_end_page=95,
        answer_start_page=96,
        answer_end_page=96,
        expected_questions=40,
    ),
    BookSection(
        order=5,
        book_title="Trigonometry",
        website_chapter_name="Trigonometry",
        section_code="CH05",
        chapter_start_page=97,
        chapter_end_page=109,
        question_start_page=108,
        question_end_page=108,
        answer_start_page=109,
        answer_end_page=109,
        expected_questions=15,
    ),
    BookSection(
        order=6,
        book_title="Combinatorics",
        website_chapter_name="Combinatorics",
        section_code="CH06",
        chapter_start_page=110,
        chapter_end_page=129,
        question_start_page=127,
        question_end_page=129,
        answer_start_page=129,
        answer_end_page=129,
        expected_questions=35,
    ),
    BookSection(
        order=7,
        book_title="Sequences and Series",
        website_chapter_name="Sequence and Series",
        section_code="CH07",
        chapter_start_page=130,
        chapter_end_page=139,
        question_start_page=138,
        question_end_page=139,
        answer_start_page=139,
        answer_end_page=139,
        expected_questions=21,
    ),
    BookSection(
        order=8,
        book_title="Probability",
        website_chapter_name="Probability",
        section_code="CH08",
        chapter_start_page=140,
        chapter_end_page=145,
        question_start_page=144,
        question_end_page=144,
        answer_start_page=145,
        answer_end_page=145,
        expected_questions=10,
    ),
    BookSection(
        order=9,
        book_title="Mock Tests",
        website_chapter_name="Mock Tests",
        section_code="MT",
        chapter_start_page=146,
        chapter_end_page=154,
        question_start_page=146,
        question_end_page=153,
        answer_start_page=154,
        answer_end_page=154,
        expected_questions=120,
        has_subpapers=True,
    ),
    BookSection(
        order=10,
        book_title="PRMO Papers 2018 and 2019",
        website_chapter_name="PRMO Papers 2018 and 2019",
        section_code="PRMO",
        chapter_start_page=155,
        chapter_end_page=159,
        question_start_page=155,
        question_end_page=158,
        answer_start_page=159,
        answer_end_page=159,
        expected_questions=60,
        has_subpapers=True,
    ),
    BookSection(
        order=11,
        book_title="IOQM Papers 2020–2023",
        website_chapter_name="IOQM Papers 2020–2023",
        section_code="IOQM",
        chapter_start_page=160,
        chapter_end_page=166,
        question_start_page=160,
        question_end_page=165,
        answer_start_page=166,
        answer_end_page=166,
        expected_questions=66,
        has_subpapers=True,
    ),
]


def norm_text(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip().lower()


def is_class10(name: str) -> bool:
    n = norm_text(name)
    return "class 10" in n or n in {"10", "10th", "x", "class x"}


def is_olympiad(name: str) -> bool:
    n = norm_text(name)
    return "olympiad" in n and "mental" not in n


def is_forbidden_subject(name: str) -> bool:
    n = norm_text(name)
    return "mental ability" in n or "dropper" in n or n == "mat"


def match_chapter_name(existing_name: str, target_name: str) -> bool:
    def canonical(val: str) -> str:
        s = norm_text(val).replace("–", "-").replace("—", "-")
        s = re.sub(r"[^a-z0-9]+", " ", s).strip()
        return s

    a = canonical(existing_name)
    b = canonical(target_name)
    if a == b:
        return True
    # Handle "Sequence and Series" vs "Sequences and Series"
    a_words = [w.rstrip("s") for w in a.split()]
    b_words = [w.rstrip("s") for w in b.split()]
    if a_words == b_words:
        return True
    return False
