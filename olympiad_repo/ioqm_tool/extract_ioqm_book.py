#!/usr/bin/env python3
"""
Isolated PDF extractor for IOQM Class 10 Olympiad (Operation ID: IOQM_2026_BOOK_01).

Extracts all 11 book sections (Chapters 1-8 Assignments, Mock Tests 1-4,
PRMO 2018 & 2019, IOQM 2020-2023) from IOQM Book_Final.pdf (167 pages):
- Preserves exact question wording, mathematical notation (KaTeX-friendly),
  section/chapter structure, PDF page numbers, and original question numbers.
- Crops vector diagrams at 300 DPI PNG using PyMuPDF bboxlog clustering.
- Extracts printed answer keys from each section's ANSWERS / ANSWER KEYS pages.
- Never invents missing options or answers; routes proofs, '*', '**', 'Bonus',
  and ambiguous/complex answers to `pending_manual_review`.
- Supports incremental checkpoints and resume without clobbering manual edits.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import logging
import re
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

import fitz  # PyMuPDF
from PIL import Image, ImageOps

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import (  # noqa: E402
    BOOK_SECTIONS,
    DEFAULT_PDF_PATH,
    IOQM_CHECKPOINTS_DIR,
    IOQM_IMAGES_DIR,
    IOQM_LOGS_DIR,
    IOQM_OUTPUT_DIR,
    OPERATION_ID,
    OPERATION_NAME,
    BookSection,
    norm_text,
)

DEFAULT_DPI = 300

UNICODE_MATH_MAP = {
    "∈": r"\in ",
    "∉": r"\notin ",
    "∪": r"\cup ",
    "∩": r"\cap ",
    "⊆": r"\subseteq ",
    "⊂": r"\subset ",
    "⊄": r"\not\subset ",
    "ϕ": r"\phi ",
    "∅": r"\emptyset ",
    "Δ": r"\Delta ",
    "△": r"\triangle ",
    "∠": r"\angle ",
    "∘": r"^\circ",
    "°": r"^\circ",
    "≤": r"\le ",
    "≥": r"\ge ",
    "≠": r"\neq ",
    "≡": r"\equiv ",
    "⋅": r"\cdot ",
    "×": r"\times ",
    "÷": r"\div ",
    "∥": r"\parallel ",
    "⊥": r"\perp ",
    "≅": r"\cong ",
    "∼": r"\sim ",
    "⇒": r"\Rightarrow ",
    "⇔": r"\Leftrightarrow ",
    "∀": r"\forall ",
    "∃": r"\exists ",
    "∞": r"\infty ",
    "π": r"\pi ",
    "θ": r"\theta ",
    "α": r"\alpha ",
    "β": r"\beta ",
    "γ": r"\gamma ",
    "λ": r"\lambda ",
    "σ": r"\sigma ",
    "ϵ": r"\epsilon ",
    "ε": r"\epsilon ",
    "ω": r"\omega ",
    "Ω": r"\Omega ",
    "Γ": r"\Gamma ",
    "∑": r"\sum ",
    "∏": r"\prod ",
    "√": r"\sqrt",
    "−": "-",
    "–": "-",
    "—": "-",
    "′": "'",
    "…": r"\dots ",
    "∣": r"\mid ",
    "ℤ": r"\mathbb{Z}",
    "ℕ": r"\mathbb{N}",
    "ℝ": r"\mathbb{R}",
    "ℚ": r"\mathbb{Q}",
}

# Normalize italic Unicode Mathematical Alphanumeric Symbols (U+1D400..U+1D7FF)
def normalize_unicode_math_chars(text: str) -> str:
    out: list[str] = []
    for ch in text:
        cp = ord(ch)
        if 0x1D434 <= cp <= 0x1D44D:  # Mathematical Italic Capital A-Z
            out.append(chr(ord("A") + (cp - 0x1D434)))
        elif 0x1D44E <= cp <= 0x1D467:  # Mathematical Italic Small a-z
            if cp == 0x1D455:
                out.append("h")
            else:
                out.append(chr(ord("a") + (cp - 0x1D44E)))
        elif cp == 0x210E:  # Planck constant h
            out.append("h")
        elif 0x1D6FC <= cp <= 0x1D714:  # Math italic Greek lowercase
            greek = "αβγδεζηθικλμνξοπρςστψφχψω"
            idx = cp - 0x1D6FC
            out.append(greek[idx] if idx < len(greek) else ch)
        elif cp == 0x1D716:
            out.append("ϵ")
        elif cp == 0x1D6E4:
            out.append("Γ")
        elif cp == 0x1D6FA:
            out.append("Ω")
        elif cp == 0x1D6AB:
            out.append("Δ")
        else:
            out.append(ch)
    return "".join(out)


@dataclass
class SpanItem:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    origin_y: float
    size: float
    font: str
    is_bold: bool
    is_math: bool


def setup_logger() -> logging.Logger:
    IOQM_LOGS_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("ioqm_extract")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    fh = logging.FileHandler(IOQM_LOGS_DIR / "extract.log", encoding="utf-8")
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


def compute_content_hash(chapter_name: str, question_text: str) -> str:
    payload = f"{norm_text(chapter_name)}||{norm_text(question_text)}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def extract_page_spans(page: fitz.Page) -> list[SpanItem]:
    spans: list[SpanItem] = []
    d = page.get_text("dict")
    for block in d.get("blocks", []):
        for line in block.get("lines", []):
            for sp in line.get("spans", []):
                raw = normalize_unicode_math_chars(sp.get("text", ""))
                if not raw:
                    continue
                x0, y0, x1, y1 = sp["bbox"]
                # Skip running footer/header bar outside main content area
                if y0 > 742 or y1 < 35:
                    continue
                font = sp.get("font", "")
                spans.append(
                    SpanItem(
                        text=raw,
                        x0=x0,
                        y0=y0,
                        x1=x1,
                        y1=y1,
                        origin_y=sp["origin"][1],
                        size=sp["size"],
                        font=font,
                        is_bold=("Bold" in font or "Black" in font),
                        is_math=("Math" in font),
                    )
                )
    return spans


def find_fraction_bars(page: fitz.Page) -> list[tuple[float, float, float]]:
    """Return horizontal rule segments (x0, x1, y) that act as fraction bars."""
    bars: list[tuple[float, float, float]] = []
    for dr in page.get_drawings():
        rect = dr.get("rect")
        if not rect:
            continue
        w = rect.width
        h = rect.height
        if 3.0 <= w <= 320.0 and h <= 2.5 and 40.0 < rect.y0 < 735.0:
            bars.append((rect.x0, rect.x1, (rect.y0 + rect.y1) / 2.0))
    return bars


def render_spans_to_text(spans: list[SpanItem], frac_bars: list[tuple[float, float, float]]) -> str:
    """
    Reconstruct readable mathematical text from PyMuPDF spans, handling
    bar-verified vertical fractions, superscripts, subscripts, and spacing.
    """
    if not spans:
        return ""

    spans_sorted = sorted(spans, key=lambda s: (s.origin_y, s.x0))
    used_indices: set[int] = set()
    fraction_tokens: list[SpanItem] = []

    # Group numerator & denominator spans strictly around actual drawn fraction bars
    for bx0, bx1, by in sorted(frac_bars, key=lambda b: (b[2], b[0])):
        num_idx: list[int] = []
        den_idx: list[int] = []
        for idx, sp in enumerate(spans_sorted):
            if idx in used_indices or not sp.text.strip():
                continue
            cx = (sp.x0 + sp.x1) / 2.0
            if not (bx0 - 3.5 <= cx <= bx1 + 3.5):
                continue
            # Also reject wide prose spans that extend far outside the bar
            if sp.x0 < bx0 - 12.0 or sp.x1 > bx1 + 12.0:
                continue
            if by - 18.0 <= sp.origin_y <= by - 0.5:
                num_idx.append(idx)
            elif by + 1.0 <= sp.origin_y <= by + 18.0:
                den_idx.append(idx)
        if num_idx and den_idx:
            num_spans = [spans_sorted[i] for i in num_idx]
            den_spans = [spans_sorted[i] for i in den_idx]
            used_indices.update(num_idx)
            used_indices.update(den_idx)
            num_str = render_spans_to_text(num_spans, [])
            den_str = render_spans_to_text(den_spans, [])
            frac_text = f"({num_str})/({den_str})" if (len(num_str) > 2 or len(den_str) > 2) else f"{num_str}/{den_str}"
            fraction_tokens.append(
                SpanItem(
                    text=frac_text,
                    x0=min(bx0, min(s.x0 for s in num_spans + den_spans)),
                    y0=min(s.y0 for s in num_spans),
                    x1=max(bx1, max(s.x1 for s in num_spans + den_spans)),
                    y1=max(s.y1 for s in den_spans),
                    origin_y=by + 3.0,
                    size=11.0,
                    font="Fraction",
                    is_bold=False,
                    is_math=True,
                )
            )

    remaining = [s for idx, s in enumerate(spans_sorted) if idx not in used_indices] + fraction_tokens
    if not remaining:
        return ""

    # Cluster remaining spans into text lines by origin_y
    remaining.sort(key=lambda s: (s.origin_y, s.x0))
    lines: list[list[SpanItem]] = []
    for sp in remaining:
        if not sp.text.strip():
            continue
        placed = False
        for line in reversed(lines):
            # Compare against dominant 11pt baseline in line if available
            ref_ys = [x.origin_y for x in line if x.size >= 9.5] or [line[0].origin_y]
            ref_y = sum(ref_ys) / len(ref_ys)
            if abs(sp.origin_y - ref_y) <= 7.0:
                line.append(sp)
                placed = True
                break
        if not placed:
            lines.append([sp])

    lines.sort(key=lambda ln: min(s.origin_y for s in ln))
    out_lines: list[str] = []
    for ln in lines:
        ln.sort(key=lambda s: s.x0)
        max_sz = max(s.size for s in ln)
        ref_ys = [x.origin_y for x in ln if x.size >= max_sz - 1.0] or [ln[0].origin_y]
        base_y = sum(ref_ys) / len(ref_ys)
        parts: list[str] = []
        prev_x1: Optional[float] = None
        for sp in ln:
            txt = sp.text
            if prev_x1 is not None and sp.x0 - prev_x1 > 2.2:
                if not parts[-1].endswith(" ") and not txt.startswith(" "):
                    parts.append(" ")
            stripped = txt.strip()
            if sp.size <= max_sz - 1.5 and sp.font != "Fraction":
                dy = sp.origin_y - base_y
                if dy < -1.8:
                    # Superscript
                    parts.append(f"^{{{stripped}}}" if len(stripped) > 1 else f"^{stripped}")
                elif dy > 1.8:
                    # Subscript
                    parts.append(f"_{{{stripped}}}" if len(stripped) > 1 else f"_{stripped}")
                else:
                    parts.append(txt)
            else:
                parts.append(txt)
            prev_x1 = sp.x1
        line_str = "".join(parts).strip()
        line_str = re.sub(r"[ \t]+", " ", line_str)
        if line_str:
            out_lines.append(line_str)

    text = " ".join(out_lines)
    text = re.sub(r"\s+([,.;:?])", r"\1", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def detect_diagram_boxes(page: fitz.Page) -> list[fitz.Rect]:
    """
    Cluster vector drawing bounding boxes on a page into individual figure boxes.
    Only runs on pages that actually contain embedded diagram Form XObjects,
    excluding header/footer rules and tall square-root / bracket paths.
    """
    if not page.get_xobjects():
        return []

    raw_boxes: list[fitz.Rect] = []
    for tag, rect_tuple in page.get_bboxlog():
        if tag not in ("fill-path", "stroke-path"):
            continue
        r = fitz.Rect(rect_tuple)
        # Skip header/footer bars and tiny dots/lines that span full page width
        if r.y0 > 735 or r.y1 < 42:
            continue
        if r.width > 420 and r.height < 6:
            continue
        if r.width < 1.5 and r.height < 1.5:
            continue
        raw_boxes.append(r)

    if not raw_boxes:
        return []

    # Iteratively merge boxes within 18pt proximity
    merged = list(raw_boxes)
    changed = True
    while changed:
        changed = False
        next_merged: list[fitz.Rect] = []
        used = [False] * len(merged)
        for i in range(len(merged)):
            if used[i]:
                continue
            cur = fitz.Rect(merged[i])
            used[i] = True
            expanded = True
            while expanded:
                expanded = False
                for j in range(len(merged)):
                    if used[j]:
                        continue
                    pad_cur = fitz.Rect(cur.x0 - 18, cur.y0 - 18, cur.x1 + 18, cur.y1 + 18)
                    if pad_cur.intersects(merged[j]):
                        cur |= merged[j]
                        used[j] = True
                        expanded = True
                        changed = True
            next_merged.append(cur)
        merged = next_merged

    # Keep genuine diagrams (at least 25x25 pt) and expand tightly for figure labels only
    figures = [r for r in merged if r.width >= 25.0 and r.height >= 25.0]
    prose_spans = [s for s in extract_page_spans(page) if s.x0 <= 85.0 and len(s.text.strip()) > 4]
    result: list[fitz.Rect] = []
    for fig in figures:
        # Include short label spans (e.g. A, B, C, Fig. 1, 2 cm) near the figure, but stop before prose lines
        label_box = fitz.Rect(fig)
        for sp in extract_page_spans(page):
            if len(sp.text.strip()) <= 16 and (fig.x0 - 20.0 <= sp.x0 <= fig.x1 + 20.0) and (fig.y0 - 18.0 <= sp.y0 <= fig.y1 + 18.0):
                if not re.match(r"^\d{1,2}\.$", sp.text.strip()):
                    label_box |= fitz.Rect(sp.x0, sp.y0, sp.x1, sp.y1)
        top_prose_y = max([s.y1 + 1.5 for s in prose_spans if s.y1 <= label_box.y0 + 1.0] or [40.0])
        bot_prose_y = min([s.y0 - 1.5 for s in prose_spans if s.y0 >= label_box.y1 - 1.0] or [740.0])
        padded = fitz.Rect(
            max(20.0, label_box.x0 - 6.0),
            max(top_prose_y, label_box.y0 - 5.0),
            min(page.rect.width - 20.0, label_box.x1 + 6.0),
            min(bot_prose_y, label_box.y1 + 5.0),
        )
        result.append(padded)
    result.sort(key=lambda r: r.y0)
    return result


def crop_figure_png(page: fitz.Page, rect: fitz.Rect, dest: Path, dpi: int = DEFAULT_DPI) -> None:
    pix = page.get_pixmap(matrix=fitz.Matrix(dpi / 72.0, dpi / 72.0), clip=rect, alpha=False)
    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    gray = ImageOps.grayscale(img)
    mask = gray.point(lambda p: 255 if p < 248 else 0)
    bbox = mask.getbbox()
    if bbox:
        l, t, r, b = bbox
        pad = max(14, int(dpi * 0.04))
        img = img.crop((max(0, l - pad), max(0, t - pad), min(img.width, r + pad), min(img.height, b + pad)))
    dest.parent.mkdir(parents=True, exist_ok=True)
    img.save(dest, "PNG", optimize=True)


def parse_chapter_answers(doc: fitz.Document, sec: BookSection) -> dict[int, str]:
    """Parse numbered answers from a chapter's ANSWERS block."""
    answers: dict[int, str] = {}
    in_answers = False
    for pno in range(sec.answer_start_page, sec.answer_end_page + 1):
        page = doc[pno - 1]
        spans = extract_page_spans(page)
        frac_bars = find_fraction_bars(page)
        # Group into lines by origin_y
        spans.sort(key=lambda s: (s.origin_y, s.x0))
        # Identify answer start rows: bold number `1.`..`60.` near left edge or multi-column on Ch6
        lines_by_y: list[list[SpanItem]] = []
        for sp in spans:
            if not sp.text.strip():
                continue
            if not lines_by_y or abs(sp.origin_y - lines_by_y[-1][0].origin_y) > 6.5:
                lines_by_y.append([sp])
            else:
                lines_by_y[-1].append(sp)

        ans_y_start = 0.0
        for ln in lines_by_y:
            txt = " ".join(s.text.strip() for s in ln)
            if txt.strip().upper() == "ANSWERS":
                in_answers = True
                ans_y_start = ln[0].y1
                break

        if not in_answers and pno > sec.answer_start_page:
            in_answers = True
            ans_y_start = 0.0

        if not in_answers:
            continue

        # Collect answer-zone spans
        zone_spans = [s for s in spans if s.y0 >= ans_y_start]
        # Ch6 (p.129) has 3 columns of answers! Handle column-aware extraction.
        # Detect `N.` tokens as answer anchors (font may be Cambria or Cambria-Bold).
        anchors: list[tuple[int, float, float, float]] = []  # (num, x0, origin_y, x1)
        for sp in zone_spans:
            m = re.match(r"^(\d{1,2})\.$", sp.text.strip())
            if m and sp.size >= 9.5:
                qn = int(m.group(1))
                if 1 <= qn <= sec.expected_questions:
                    # Single-column anchors sit at x0 <= 62; multi-column (Ch6) can sit further right
                    if sp.x0 <= 62.0 or sec.section_code == "CH06":
                        anchors.append((qn, sp.x0, sp.origin_y, sp.x1))

        # Check if multi-column (distinct x0 clusters > 100pt apart)
        col_xs = sorted({round(a[1] / 60.0) * 60 for a in anchors})
        if len(col_xs) >= 2:
            # Multi-column answers (e.g. Combinatorics p.129 has 3 columns)
            # Assign each anchor a column boundary
            x_cuts = sorted({round(a[1]) for a in anchors})
            # Group anchors into columns by x gap > 80pt
            cols: list[float] = []
            for x in x_cuts:
                if not cols or x - cols[-1] > 80:
                    cols.append(float(x))
            for idx, (qn, ax0, ay, ax1) in enumerate(anchors):
                col_idx = max(c for c in range(len(cols)) if ax0 >= cols[c] - 10)
                col_right = cols[col_idx + 1] - 5.0 if col_idx + 1 < len(cols) else page.rect.width - 20.0
                row_spans = [
                    s for s in zone_spans
                    if s.x0 > ax1 + 1.0 and s.x1 <= col_right and abs(s.origin_y - ay) <= 9.5
                ]
                answers[qn] = render_spans_to_text(row_spans, frac_bars)
        else:
            anchors.sort(key=lambda a: a[2])
            for idx, (qn, ax0, ay, ax1) in enumerate(anchors):
                next_y = anchors[idx + 1][2] - 10.5 if idx + 1 < len(anchors) else 742.0
                row_spans = [
                    s for s in zone_spans
                    if s.x0 > ax1 + 1.0 and (ay - 10.5) <= s.origin_y < next_y
                ]
                answers[qn] = render_spans_to_text(row_spans, frac_bars)
    return answers


def parse_tabular_answer_keys(doc: fitz.Document, page_no: int) -> dict[str, dict[int, str]]:
    """
    Parse Mock Tests (p.154), PRMO (p.159), and IOQM (p.166) answer key tables.
    Returns {section_heading: {qno: answer_str}}.
    """
    page = doc[page_no - 1]
    spans = extract_page_spans(page)
    # Headings like "Mock Test – 1", "PRMO 2018", "IOQM 2020-21", "IOQM 2021-22 (Part-A)"
    headings: list[tuple[str, float]] = []
    for sp in spans:
        t = sp.text.strip()
        if re.match(r"^(Mock Test|PRMO 201[89]|IOQM 202\d)", t, re.I):
            headings.append((t, sp.y0))
    headings.sort(key=lambda h: h[1])

    results: dict[str, dict[int, str]] = {}
    for idx, (title, y_start) in enumerate(headings):
        y_end = headings[idx + 1][1] - 4.0 if idx + 1 < len(headings) else 740.0
        table_spans = [s for s in spans if y_start + 10.0 < s.y0 < y_end and s.text.strip()]
        # Group into rows by origin_y
        rows: list[list[SpanItem]] = []
        for sp in sorted(table_spans, key=lambda s: (s.origin_y, s.x0)):
            if not rows or abs(sp.origin_y - rows[-1][0].origin_y) > 4.0:
                rows.append([sp])
            else:
                rows[-1].append(sp)
        ans_map: dict[int, str] = {}
        for row in rows:
            row.sort(key=lambda s: s.x0)
            tokens = [s.text.strip() for s in row if s.text.strip()]
            if not tokens or tokens[0].lower() in {"q.no", "ans."}:
                continue
            # Tokens alternate Q.no, Ans., Q.no, Ans., ...
            i = 0
            while i + 1 < len(tokens):
                if re.fullmatch(r"\d{1,2}", tokens[i]):
                    qn = int(tokens[i])
                    ans_map[qn] = tokens[i + 1]
                    i += 2
                else:
                    i += 1
        results[title] = ans_map
    return results


def classify_answer(raw_ans: str) -> tuple[str, dict[str, Any], str, list[str]]:
    """
    Classify raw answer string into website schema fields without inventing answers.
    Returns (question_type, answer_fields, status, flags).
    """
    raw = (raw_ans or "").strip()
    if not raw:
        return "NUMERICAL", {}, "pending_manual_review", ["missing_answer_key"]

    low = raw.lower()
    if "proof" in low or "verified" in low:
        return "symbolic_numerical", {"book_answer_raw": raw}, "pending_manual_review", ["proof_question_no_auto_answer"]

    if raw in {"*", "**"} or "bonus" in low:
        return "NUMERICAL", {"book_answer_raw": raw}, "pending_manual_review", ["bonus_or_star_answer_key"]

    if "official" in low and "gives" in low:
        return "NUMERICAL", {"book_answer_raw": raw}, "pending_manual_review", ["conflicting_official_key"]

    # Pure integer or decimal (including leading zero like "08", or percentage like "12%", or units like "36 cm²", "15 cm", "44°", "6 units")
    m_num = re.fullmatch(r"([+-]?\d+(?:\.\d+)?)\s*(%|cm²|cm2|cm|sq\.?\s*units|sq\.?\s*cm|units|days|°)?(?:\s*\(only one possible value\))?", raw, re.I)
    if m_num:
        val_str = str(int(m_num.group(1))) if "." not in m_num.group(1) else m_num.group(1)
        flags = []
        if m_num.group(2):
            flags.append(f"answer_has_unit:{m_num.group(2).strip()}")
        return (
            "NUMERICAL",
            {
                "numerical_lower_bound": val_str,
                "numerical_upper_bound": val_str,
                "book_answer_raw": raw,
            },
            "extracted_verified_key",
            flags,
        )

    # Multi-part purely numeric like "(i) 12 (ii) 200" or "(i) 64 (ii) 50 (iii) 5"
    parts = re.findall(r"\(([ivx]+)\)\s*([+-]?\d+(?:\.\d+)?)(?=\s*\(|$)", raw, re.I)
    if parts and len(parts) >= 2:
        reconstructed = " ".join(f"({k}) {v}" for k, v in parts)
        if norm_text(reconstructed) == norm_text(raw):
            mp = {k.lower(): (int(v) if "." not in v else float(v)) for k, v in parts}
            return (
                "multi_part_numerical",
                {"multi_part_answers": mp, "book_answer_raw": raw},
                "extracted_verified_key",
                [],
            )

    # Variable assignment like "y = 160" -> pure numerical 160? Better flag or store symbolic!
    # Pure fraction like "25/2" or "(16)/(5525)" -> symbolic_numerical
    m_frac = re.fullmatch(r"\(?([+-]?\d+)\)?/\(?(\d+)\)?", raw)
    if m_frac:
        latex = rf"\frac{{{m_frac.group(1)}}}{{{m_frac.group(2)}}}"
        return (
            "symbolic_numerical",
            {"symbolic_answer": latex, "book_answer_raw": raw},
            "extracted_verified_key",
            ["fractional_answer"],
        )

    # Symbolic / set / inequality / multi-tuple answers -> keep for review or symbolic_numerical
    # Flag complex multi-part sets or multi-value answers so reviewer confirms exact representation
    return (
        "symbolic_numerical",
        {"symbolic_answer": raw, "book_answer_raw": raw},
        "pending_manual_review",
        ["complex_or_symbolic_answer_review"],
    )


def extract_section_questions(
    doc: fitz.Document,
    sec: BookSection,
    answer_maps: dict[str, dict[int, str]],
    dpi: int,
    force: bool,
    logger: logging.Logger,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []

    # Determine subpaper boundaries for sections 9, 10, 11
    current_subpaper = "Assignment" if not sec.has_subpapers else ""
    q_starts: list[dict[str, Any]] = []

    for pno in range(sec.question_start_page, sec.question_end_page + 1):
        page = doc[pno - 1]
        spans = extract_page_spans(page)
        frac_bars = find_fraction_bars(page)
        diagrams = detect_diagram_boxes(page)

        # Find subpaper headers and question starts (bold `N.` at left margin x0 < 62)
        # Also detect "ASSIGNMENT" / "ANSWERS" markers to bound question area
        assign_y = 0.0
        answers_y = 742.0
        subpaper_markers: list[tuple[str, float]] = []
        raw_anchors: list[tuple[int, float, float, float]] = []

        for sp in spans:
            t = sp.text.strip()
            if not sec.has_subpapers and t.upper() == "ASSIGNMENT":
                assign_y = sp.y1
            elif not sec.has_subpapers and t.upper() == "ANSWERS":
                answers_y = min(answers_y, sp.y0)
            elif sec.has_subpapers and re.match(r"^(MOCK TEST\s*[–-]\s*\d+|PRMO 201[89]|IOQM 202\d(?:\s*-\s*\d+)?(?:\s*\(PART-A\))?)$", t, re.I):
                subpaper_markers.append((t, sp.y0))

        subpaper_markers.sort(key=lambda m: m[1])
        # Question anchors: `N.` at left margin (x0 between 38 and 60, size >= 9.5) within [assign_y, answers_y]
        # Note: Ch02 and Ch04 use regular Cambria (not Bold) for question numbers.
        for sp in spans:
            if sp.y0 < assign_y or sp.y0 >= answers_y:
                continue
            m = re.match(r"^(\d{1,2})\.$", sp.text.strip())
            if m and sp.size >= 9.5 and 38.0 <= sp.x0 <= 56.0:
                qn = int(m.group(1))
                if 1 <= qn <= 60:
                    raw_anchors.append((qn, sp.x0, sp.origin_y, sp.x1))

        raw_anchors.sort(key=lambda a: a[2])
        anchors: list[tuple[int, float, float, float]] = []
        for a in raw_anchors:
            if anchors and a[0] == anchors[-1][0] and abs(a[2] - anchors[-1][2]) < 8.0:
                continue
            anchors.append(a)

        # Assign each anchor to its subpaper and extract spans down to the next anchor (or answers_y)
        for idx, (qn, ax0, ay, ax1) in enumerate(anchors):
            if sec.has_subpapers:
                for sp_title, sp_y in subpaper_markers:
                    if sp_y < ay:
                        current_subpaper = sp_title
            subpaper_name = current_subpaper or sec.book_title

            # Determine y bounds for this question on this page (leave 14pt room for tall numerators/superscripts)
            y_top = ay - 14.0
            if idx + 1 < len(anchors):
                y_bot = anchors[idx + 1][2] - 14.0
            else:
                y_bot = answers_y - 4.0
            # Also clip before next subpaper marker if one occurs between ay and y_bot
            if sec.has_subpapers:
                for _, sp_y in subpaper_markers:
                    if ay < sp_y < y_bot:
                        y_bot = sp_y - 4.0

            q_spans = [
                s for s in spans
                if y_top <= s.origin_y < y_bot and not (
                    s.x0 <= ax1 + 0.5
                    and abs(s.origin_y - ay) < 4.0
                    and re.match(r"^\d{1,2}\.$", s.text.strip())
                )
            ]
            q_text = render_spans_to_text(q_spans, frac_bars)

            # Check for diagrams inside [y_top - 10, y_bot + 10]
            matched_figs = [
                fig for fig in diagrams
                if (fig.y0 + fig.y1) / 2.0 >= y_top - 12.0 and (fig.y0 + fig.y1) / 2.0 <= y_bot + 12.0
            ]
            # Wait: some figures sit right below the question text before the next question!
            # Check if a question continues onto next page (when this is the last anchor on page and next page starts before next Q1)
            q_starts.append({
                "section": sec,
                "subpaper": subpaper_name,
                "page": pno,
                "number": qn,
                "y_top": y_top,
                "y_bot": y_bot,
                "text": q_text,
                "figs": matched_figs,
                "is_last_on_page": (idx == len(anchors) - 1),
            })

    # Post-process: handle any page-top continuation text or top-of-next-page figure (e.g., Ch4 P90 top figure belongs to P89 Q2, P93 top figure belongs to P92 Q22!)
    for i, item in enumerate(q_starts):
        pno = item["page"]
        if item["is_last_on_page"] and pno < sec.question_end_page:
            next_page = doc[pno]  # 0-based index for pno+1
            next_spans = extract_page_spans(next_page)
            next_fracs = find_fraction_bars(next_page)
            next_diagrams = detect_diagram_boxes(next_page)
            # Find first bold Q# or subpaper marker on next_page
            first_q_y = 742.0
            for sp in next_spans:
                t = sp.text.strip()
                if (re.match(r"^\d{1,2}\.$", t) and sp.size >= 9.5 and 38.0 <= sp.x0 <= 56.0) or re.match(r"^(MOCK TEST|PRMO|IOQM|ANSWERS)", t, re.I):
                    first_q_y = min(first_q_y, sp.origin_y - 14.0)
            if first_q_y > 50.0:
                cont_spans = [s for s in next_spans if s.origin_y < first_q_y]
                cont_text = render_spans_to_text(cont_spans, next_fracs)
                if cont_text:
                    item["text"] = (item["text"] + " " + cont_text).strip()
                top_figs = [f for f in next_diagrams if (f.y0 + f.y1) / 2.0 < first_q_y + 5.0]
                if top_figs:
                    item["figs"].extend([(pno + 1, f) for f in top_figs])

    # Normalize figs list to (page_no, fitz.Rect) and extract answer + crop image
    for item in q_starts:
        sub = item["subpaper"]
        qn = item["number"]
        pno = item["page"]

        # Find matching answer map
        ans_map = answer_maps.get(sub)
        if ans_map is None:
            # Fuzzy lookup on subpaper key
            sub_norm = re.sub(r"[^a-z0-9]+", "", sub.lower())
            for k, v in answer_maps.items():
                if re.sub(r"[^a-z0-9]+", "", k.lower()) == sub_norm:
                    ans_map = v
                    break
        raw_ans = (ans_map or {}).get(qn, "")
        qtype, ans_fields, status, flags = classify_answer(raw_ans)

        # Build stable ID
        sub_slug = re.sub(r"[^A-Za-z0-9]+", "_", sub).strip("_").upper()
        if not sec.has_subpapers:
            stable_id = f"{OPERATION_ID}_{sec.section_code}_P{pno:03d}_Q{qn:03d}"
        else:
            stable_id = f"{OPERATION_ID}_{sec.section_code}_{sub_slug}_P{pno:03d}_Q{qn:03d}"

        # Normalize figs to (page_no, rect)
        norm_figs: list[tuple[int, fitz.Rect]] = []
        for f in item["figs"]:
            if isinstance(f, tuple):
                norm_figs.append(f)
            else:
                norm_figs.append((pno, f))

        question_image_rel = ""
        if norm_figs:
            # If multiple figures (rare, e.g. two small squares side-by-side on P92 Q20), merge bbox per page!
            by_page: dict[int, fitz.Rect] = {}
            for fp, fr in norm_figs:
                by_page[fp] = fr if fp not in by_page else (by_page[fp] | fr)
            # Use first page's merged figure (or stack if multiple pages)
            fig_path = IOQM_IMAGES_DIR / f"{stable_id}_fig.png"
            if force or not fig_path.exists():
                first_fp = sorted(by_page.keys())[0]
                crop_figure_png(doc[first_fp - 1], by_page[first_fp], fig_path, dpi=dpi)
            question_image_rel = str(fig_path)
            if len(norm_figs) > 1:
                flags.append("merged_multiple_diagram_boxes")

        # Check for "in the figure" / "as shown" without detected diagram (ignoring "draw a Venn diagram")
        if not question_image_rel and re.search(r"\b(given figure|as shown|in the figure|see figure)\b", item["text"], re.I):
            flags.append("mentions_figure_none_detected")
            status = "pending_manual_review"

        # PYQ metadata detection from bracket tag e.g. [Pre-RMO 2015] or section PRMO/IOQM
        pyq_info = None
        m_tag = re.search(r"\[([^\]]*(?:PRMO|Pre.?RMO|IOQM|RMO|INMO|KVS|NSEJS|AIME)[^\]]*)\]\s*$", item["text"], re.I)
        if m_tag:
            tag_str = m_tag.group(1).strip()
            m_yr = re.search(r"(19\d{2}|20\d{2})", tag_str)
            if m_yr:
                pyq_info = {"exam_name": "Olympiad", "year": int(m_yr.group(1)), "shift_or_paper": tag_str}
        elif sec.section_code in {"PRMO", "IOQM"}:
            m_yr = re.search(r"(20\d{2})", sub)
            if m_yr:
                pyq_info = {"exam_name": "Olympiad", "year": int(m_yr.group(1)), "shift_or_paper": sub}

        rec: dict[str, Any] = {
            "id": stable_id,
            "operation_id": OPERATION_ID,
            "operation_name": OPERATION_NAME,
            "source_pdf": DEFAULT_PDF_PATH.name,
            "chapter_order": sec.order,
            "book_chapter": sec.book_title,
            "website_chapter": sec.website_chapter_name,
            "source_chapter_or_section": f"{sec.book_title} / {sub}",
            "subpaper": sub,
            "source_pdf_page": pno,
            "original_question_number": qn,
            "question_type": qtype,
            "difficulty": "HARD" if sec.section_code in {"PRMO", "IOQM"} else "MEDIUM",
            "question_text": item["text"],
            "question_image": question_image_rel,
            "solution_text": "",
            "flags": sorted(set(flags)),
            "status": status,
            "content_hash": compute_content_hash(sec.website_chapter_name, item["text"]),
        }
        rec.update(ans_fields)
        if pyq_info:
            rec["pyq_info"] = pyq_info

        records.append(rec)

    logger.info(
        "Section %02d (%s): extracted %d/%d questions (diagrams=%d, pending_review=%d)",
        sec.order,
        sec.book_title,
        len(records),
        sec.expected_questions,
        sum(1 for r in records if r["question_image"]),
        sum(1 for r in records if r["status"] == "pending_manual_review"),
    )
    return records


def write_preview_html(records: list[dict[str, Any]], dest: Path) -> None:
    cards: list[str] = []
    for r in records:
        qid = html.escape(r["id"])
        sec = html.escape(r["source_chapter_or_section"])
        pno = r["source_pdf_page"]
        qn = r["original_question_number"]
        qtype = html.escape(r["question_type"])
        status = html.escape(r["status"])
        qtxt = html.escape(r["question_text"])
        ans = html.escape(str(r.get("book_answer_raw", "")))
        flags = html.escape(", ".join(r.get("flags", [])) or "none")
        img_html = ""
        if r.get("question_image"):
            rel = Path("figures") / Path(r["question_image"]).name
            img_html = f'<div><img src="{html.escape(rel.as_posix())}" alt="{qid}"></div>'
        badge_cls = "ok" if r["status"] != "pending_manual_review" else "warn"
        cards.append(
            f'<article class="{badge_cls}">'
            f'<h3>{qid} — Q.{qn} (PDF p.{pno})</h3>'
            f'<p class="meta">{sec} | Type: <b>{qtype}</b> | Status: <b>{status}</b> | Flags: {flags}</p>'
            f'<p class="qtext">{qtxt}</p>'
            f'{img_html}'
            f'<p class="ans">Book Answer: <code>{ans}</code></p>'
            f'</article>'
        )

    doc_html = (
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<title>IOQM Book Extraction Review</title>"
        "<style>"
        "body{font:14px/1.5 system-ui,sans-serif;background:#f3f4f6;margin:24px;color:#111}"
        "article{background:#fff;border:1px solid #d1d5db;border-radius:8px;padding:14px 18px;margin:14px 0}"
        "article.warn{border-left:5px solid #d97706}"
        "article.ok{border-left:5px solid #059669}"
        ".meta{color:#4b5563;font-size:12px}.qtext{font-size:15px}"
        ".ans{background:#f9fafb;padding:6px 10px;border-radius:6px}"
        "img{max-width:420px;border:1px solid #e5e7eb;border-radius:6px;margin:8px 0}"
        "</style></head><body>"
        f"<h1>IOQM Class 10 Olympiad Extraction ({len(records)} questions)</h1>"
        + "\n".join(cards)
        + "</body></html>"
    )
    dest.write_text(doc_html, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract IOQM Book_Final.pdf into isolated JSON + figures.")
    parser.add_argument("--pdf", default=str(DEFAULT_PDF_PATH))
    parser.add_argument("--chapter", type=int, default=0, help="Extract only 1..11 (0 = all)")
    parser.add_argument("--dpi", type=int, default=DEFAULT_DPI)
    parser.add_argument("--force", action="store_true", help="Re-extract even if checkpoint exists")
    args = parser.parse_args()

    logger = setup_logger()
    pdf_path = Path(args.pdf)
    if not pdf_path.exists():
        raise SystemExit(f"PDF not found: {pdf_path}")

    IOQM_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    IOQM_IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    IOQM_CHECKPOINTS_DIR.mkdir(parents=True, exist_ok=True)

    ckpt_path = IOQM_CHECKPOINTS_DIR / "extraction_checkpoint.json"
    ckpt = json.loads(ckpt_path.read_text(encoding="utf-8")) if ckpt_path.exists() else {"sections": {}}

    questions_path = IOQM_OUTPUT_DIR / "questions.json"
    existing_by_id: dict[str, dict[str, Any]] = {}
    if questions_path.exists():
        prev = json.loads(questions_path.read_text(encoding="utf-8"))
        for q in prev.get("questions", []):
            existing_by_id[q["id"]] = q

    doc = fitz.open(pdf_path)
    if len(doc) != 167:
        logger.warning("Expected 167 pages in %s, got %d", pdf_path.name, len(doc))

    target_sections = [s for s in BOOK_SECTIONS if args.chapter in (0, s.order)]
    for sec in target_sections:
        sec_key = str(sec.order)
        if not args.force and sec_key in ckpt["sections"] and ckpt["sections"][sec_key].get("completed"):
            logger.info("Skipping Section %02d (%s) — already checkpointed.", sec.order, sec.book_title)
            continue

        if not sec.has_subpapers:
            ans_maps = {"Assignment": parse_chapter_answers(doc, sec)}
        else:
            ans_maps = parse_tabular_answer_keys(doc, sec.answer_start_page)

        sec_records = extract_section_questions(doc, sec, ans_maps, args.dpi, args.force, logger)
        for rec in sec_records:
            old = existing_by_id.get(rec["id"])
            if old and not args.force:
                # Preserve manually curated solution_text or manually fixed answers/status
                if old.get("solution_text"):
                    rec["solution_text"] = old["solution_text"]
                if old.get("status") == "manually_verified":
                    for k in (
                        "question_type", "question_text", "numerical_lower_bound",
                        "numerical_upper_bound", "multi_part_answers", "symbolic_answer",
                        "options", "status", "flags",
                    ):
                        if k in old:
                            rec[k] = old[k]
            existing_by_id[rec["id"]] = rec

        ckpt["sections"][sec_key] = {
            "completed": True,
            "book_title": sec.book_title,
            "extracted": len(sec_records),
            "expected": sec.expected_questions,
        }
        atomic_write_json(ckpt_path, ckpt)

    doc.close()

    all_questions = sorted(
        existing_by_id.values(),
        key=lambda q: (int(q["chapter_order"]), int(q["source_pdf_page"]), int(q["original_question_number"])),
    )
    seen_hashes: dict[str, str] = {}
    for q in all_questions:
        chash = q.get("content_hash", "")
        if chash and chash in seen_hashes:
            q["status"] = "skipped_duplicate_in_source_book"
            q["duplicate_of"] = seen_hashes[chash]
            if "duplicate_in_source_book" not in q["flags"]:
                q["flags"].append("duplicate_in_source_book")
        elif chash:
            seen_hashes[chash] = q["id"]

    pending = [q for q in all_questions if q["status"] == "pending_manual_review"]
    skipped_dups = [q for q in all_questions if q["status"] == "skipped_duplicate_in_source_book"]

    payload = {
        "operation_id": OPERATION_ID,
        "operation_name": OPERATION_NAME,
        "source_pdf": pdf_path.name,
        "total_extracted": len(all_questions),
        "ready_count": len(all_questions) - len(pending) - len(skipped_dups),
        "pending_manual_review_count": len(pending),
        "skipped_duplicate_in_source_book_count": len(skipped_dups),
        "questions": all_questions,
    }
    atomic_write_json(questions_path, payload)
    atomic_write_json(IOQM_OUTPUT_DIR / "pending_review.json", {"count": len(pending), "questions": pending})
    write_preview_html(all_questions, IOQM_OUTPUT_DIR / "preview.html")

    logger.info(
        "Extraction complete: %d total questions (%d ready, %d pending_manual_review). Output: %s",
        len(all_questions),
        len(all_questions) - len(pending),
        len(pending),
        questions_path,
    )


if __name__ == "__main__":
    main()
