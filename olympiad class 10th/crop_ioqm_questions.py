#!/usr/bin/env python3
"""
IOQM / PRMO book question cropper.

Input:
    IOQM Book_Final.pdf (or PDFs placed in mental_pdfs/)

Output:
    output/images/<pdf-stem>_<section>_Q<number>_<page>.png
    output/questions.json
    output/preview.html

Uses PyMuPDF text coordinates first and Tesseract OCR as a fallback for scanned pages.
No AI, cloud service, or paid API is used.

The book has multiple numbering domains (chapter assignments, mock tests,
PRMO papers, IOQM papers). Therefore IDs include a section/page component so
that Q1 in one test cannot overwrite Q1 in another test.

IMPORTANT:
This is a semi-automatic extraction tool. It flags uncertain detections and
requires visual review. Mathematical PDFs can have multi-line equations,
diagram-only questions, and questions that continue across pages; no generic
number detector can guarantee perfect boundaries.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import logging
import re
import shutil
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import fitz
from PIL import Image, ImageOps
import pytesseract
from pytesseract import Output

LOG = logging.getLogger("ioqm_cropper")
DEFAULT_DPI = 300

# Chapter boundaries from the uploaded IOQM book's contents page (printed pages).
# These are PDF page indices converted to 1-based PDF pages; the script also
# uses visible headings to refine section names.
CHAPTERS = [
    (4, 12, "01_Sets"),
    (13, 47, "02_Number_Theory"),
    (48, 65, "03_Polynomials"),
    (66, 96, "04_Geometry"),
    (97, 109, "05_Trigonometry"),
    (110, 129, "06_Combinatorics"),
    (130, 140, "07_Sequences_Series"),
    (141, 145, "08_Probability"),
    (146, 154, "09_Mock_Tests"),
    (155, 159, "10_PRMO_Papers"),
    (160, 167, "11_IOQM_Papers"),
]

QUESTION_LINE = re.compile(r"^\s*(\d{1,3})\s*[\.\)]\s*(.*)$")
Q_TOKEN = re.compile(r"^\d{1,3}[.)]?$")
SKIP_HEADINGS = re.compile(
    r"^(chapter contents|contents|answers|solution|solved examples?|knowledge cloud|fact file)$",
    re.I,
)


@dataclass
class Word:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    source: str = "text"


@dataclass
class QStart:
    number: int
    page: int                 # 0-based
    x: float
    y: float
    column: int
    section: str
    source: str
    line_text: str


@dataclass
class CropPart:
    page: int
    rect: fitz.Rect


def safe_slug(value: str) -> str:
    value = re.sub(r"[^A-Za-z0-9_-]+", "_", value.strip())
    return re.sub(r"_+", "_", value).strip("_") or "section"


def chapter_for_page(pdf_page: int) -> str:
    for first, last, name in CHAPTERS:
        if first <= pdf_page <= last:
            return name
    return "Unclassified"


def page_section(page: fitz.Page, pdf_page: int) -> str:
    text = page.get_text("text")
    upper = text.upper()
    # Use explicit section markers for the back-of-book practice papers.
    if "MOCK TEST" in upper or 146 <= pdf_page <= 154:
        return "09_Mock_Tests"
    if "PRMO" in upper or 155 <= pdf_page <= 159:
        return "10_PRMO_Papers"
    if "IOQM" in upper or 160 <= pdf_page <= 167:
        return "11_IOQM_Papers"
    # Assignment pages are the intended exercise questions within each chapter.
    if "ASSIGNMENT" in upper:
        return chapter_for_page(pdf_page) + "_Assignment"
    return chapter_for_page(pdf_page)


def extract_words(page: fitz.Page) -> list[Word]:
    result = []
    for item in page.get_text("words", sort=True):
        x0, y0, x1, y1, text = item[:5]
        if text.strip():
            result.append(Word(text.strip(), x0, y0, x1, y1))
    return result


def ocr_page(page: fitz.Page, dpi: int, lang: str) -> list[Word]:
    pix = page.get_pixmap(matrix=fitz.Matrix(dpi / 72, dpi / 72), alpha=False)
    image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    data = pytesseract.image_to_data(
        image, lang=lang, config="--psm 11", output_type=Output.DICT
    )
    scale = 72.0 / dpi
    words = []
    for i, raw in enumerate(data["text"]):
        raw = raw.strip()
        if not raw:
            continue
        try:
            confidence = float(data["conf"][i])
        except (TypeError, ValueError):
            confidence = -1
        if confidence < 25:
            continue
        x, y = data["left"][i], data["top"][i]
        w, h = data["width"][i], data["height"][i]
        words.append(Word(raw, x * scale, y * scale,
                          (x + w) * scale, (y + h) * scale, "ocr"))
    return words


def get_page_words(page: fitz.Page, dpi: int, lang: str):
    words = extract_words(page)
    meaningful = [w for w in words if re.search(r"[A-Za-z0-9]", w.text)]
    if len(meaningful) < 10:
        try:
            scanned = ocr_page(page, dpi, lang)
            if len(scanned) > len(words):
                return scanned, True
        except pytesseract.TesseractNotFoundError:
            LOG.warning("Tesseract is not installed; OCR unavailable for PDF page %s", page.number + 1)
        except Exception as exc:
            LOG.warning("OCR error on page %s: %s", page.number + 1, exc)
    return words, False


def group_lines(words: list[Word], tolerance: float = 3.0):
    """Group words by vertical center, then order each line left-to-right."""
    buckets = defaultdict(list)
    for w in words:
        key = round(((w.y0 + w.y1) / 2) / tolerance)
        buckets[key].append(w)
    lines = []
    for vals in buckets.values():
        vals.sort(key=lambda z: z.x0)
        lines.append(vals)
    return sorted(lines, key=lambda vals: min(w.y0 for w in vals))


def find_column_split(words: list[Word], page_width: float):
    if len(words) < 25:
        return None
    # Estimate central gutter by counting word centers in 2%-wide bins.
    bins = 100
    counts = [0] * bins
    for w in words:
        center = (w.x0 + w.x1) / 2
        idx = max(0, min(bins - 1, int(center / page_width * bins)))
        counts[idx] += 1
    lo, hi = 35, 65
    idx = min(range(lo, hi), key=lambda k: counts[k])
    split = page_width * idx / bins
    left = sum(1 for w in words if (w.x0 + w.x1) / 2 < split)
    right = sum(1 for w in words if (w.x0 + w.x1) / 2 > split)
    local = sum(counts[max(0, idx - 2):min(bins, idx + 3)])
    if left >= 15 and right >= 15 and local <= max(8, len(words) * 0.04):
        return split
    return None


def parse_question_starts(words: list[Word], page: fitz.Page, page_index: int,
                          section: str, used_ocr: bool):
    split = find_column_split(words, page.rect.width)
    starts = []
    for line_words in group_lines(words):
        line = " ".join(w.text for w in line_words).strip()
        if SKIP_HEADINGS.match(line):
            continue

        match = QUESTION_LINE.match(line)
        first = line_words[0]
        if match:
            number = int(match.group(1))
        elif len(line_words) >= 2 and Q_TOKEN.match(line_words[0].text) and line_words[1].text in {".", ")"}:
            number = int(re.sub(r"\D", "", line_words[0].text))
        else:
            continue

        if not (1 <= number <= 150):
            continue

        x = first.x0
        if split is None:
            col = 0
            col_left, col_right = 0, page.rect.width
        else:
            col = 0 if x < split else 1
            col_left, col_right = (0, split) if col == 0 else (split, page.rect.width)

        # Question numbering should begin close to the left edge of its column.
        # Allow indentation for printed exercise layouts.
        if x - col_left > (col_right - col_left) * 0.27:
            continue

        # Reject isolated references such as "10." in ordinary prose when no
        # substantial text follows the number on that line.
        remainder = match.group(2).strip() if match else " ".join(w.text for w in line_words[1:])
        if not remainder and len(line_words) < 3:
            continue

        starts.append(QStart(
            number=number, page=page_index, x=x,
            y=min(w.y0 for w in line_words), column=col,
            section=section, source="ocr" if used_ocr else "text",
            line_text=line
        ))

    # Remove duplicate detections on same page/column/number at nearly same y.
    dedup = []
    for q in sorted(starts, key=lambda z: (z.column, z.y, z.x)):
        if dedup and q.number == dedup[-1].number and q.column == dedup[-1].column and abs(q.y - dedup[-1].y) < 10:
            continue
        dedup.append(q)
    return dedup, split


def make_crop_rect(page: fitz.Page, q: QStart, next_q: Optional[QStart],
                   split: Optional[float], margin: float):
    width, height = page.rect.width, page.rect.height
    if split is None:
        x0, x1 = margin, width - margin
    elif q.column == 0:
        x0, x1 = margin, split - margin / 2
    else:
        x0, x1 = split + margin / 2, width - margin
    y0 = max(0, q.y - 4)
    y1 = height - margin
    if next_q is not None:
        y1 = max(y0 + 24, next_q.y - 4)
    return fitz.Rect(x0, y0, x1, y1)


def render_crop(doc: fitz.Document, parts: list[CropPart], dpi: int):
    images = []
    for part in parts:
        pix = doc[part.page].get_pixmap(
            matrix=fitz.Matrix(dpi / 72, dpi / 72),
            clip=part.rect, alpha=False
        )
        images.append(Image.frombytes("RGB", (pix.width, pix.height), pix.samples))
    if not images:
        return Image.new("RGB", (20, 20), "white")
    if len(images) == 1:
        combined = images[0]
    else:
        width = max(im.width for im in images)
        total_h = sum(im.height for im in images)
        combined = Image.new("RGB", (width, total_h), "white")
        y = 0
        for im in images:
            combined.paste(im, (0, y))
            y += im.height
    # Trim outer white space while retaining a small safety border around diagrams.
    gray = ImageOps.grayscale(combined)
    mask = gray.point(lambda p: 255 if p < 248 else 0)
    bbox = mask.getbbox()
    if bbox:
        l, t, r, b = bbox
        pad = max(16, int(dpi * 0.04))
        combined = combined.crop((
            max(0, l - pad), max(0, t - pad),
            min(combined.width, r + pad), min(combined.height, b + pad)
        ))
    return combined


def build_question_records(doc: fitz.Document, dpi: int, lang: str, margin: float):
    page_data = {}
    starts_by_page = {}
    ocr_pages = []
    for pidx, page in enumerate(doc):
        pdf_page = pidx + 1
        words, used_ocr = get_page_words(page, dpi, lang)
        if used_ocr:
            ocr_pages.append(pdf_page)
        section = page_section(page, pdf_page)
        starts, split = parse_question_starts(words, page, pidx, section, used_ocr)
        page_data[pidx] = (split, section, words)
        starts_by_page[pidx] = starts

    # Group questions by detected section and page/column sequence.
    all_starts = []
    for pidx in range(len(doc)):
        all_starts.extend(sorted(starts_by_page[pidx], key=lambda q: (q.column, q.y)))

    # Build same-page crop boundaries. Page-break continuations are flagged for
    # manual review rather than automatically attaching unrelated next-page text.
    records = []
    for pidx, starts in starts_by_page.items():
        split, section, _ = page_data[pidx]
        by_col = defaultdict(list)
        for q in starts:
            by_col[q.column].append(q)
        for col, qs in by_col.items():
            qs.sort(key=lambda q: q.y)
            for i, q in enumerate(qs):
                next_q = qs[i + 1] if i + 1 < len(qs) else None
                rect = make_crop_rect(doc[pidx], q, next_q, split, margin)
                flags = []
                if q.source == "ocr":
                    flags.append("question_number_detected_by_ocr")
                if pidx + 1 in ocr_pages:
                    flags.append("page_used_ocr")
                if next_q is None:
                    flags.append("last_question_in_column_check_bottom_boundary")
                records.append((q, [CropPart(pidx, rect)], flags))

    # Stable order and collision-safe IDs: chapter/section + page + printed number.
    records.sort(key=lambda item: (item[0].page, item[0].column, item[0].y))
    return records, ocr_pages


def load_existing(path: Path):
    if not path.exists():
        return {"questions": [], "processed_pdfs": []}
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, list):
        return {"questions": data, "processed_pdfs": []}
    data.setdefault("questions", [])
    data.setdefault("processed_pdfs", [])
    return data


def stable_id(pdf_stem: str, q: QStart):
    section = safe_slug(q.section)
    # Include page number because question numbering restarts in assignments/tests.
    return f"{safe_slug(pdf_stem)}_{section}_P{q.page + 1:03d}_Q{q.number:03d}"


def process_pdf(pdf_path: Path, image_dir: Path, dpi: int, lang: str,
                margin: float, force: bool):
    doc = fitz.open(pdf_path)
    records, ocr_pages = build_question_records(doc, dpi, lang, margin)
    if not records:
        LOG.warning("No numbered question starts detected in %s", pdf_path.name)
        doc.close()
        return []

    output = []
    for q, parts, flags in records:
        qid = stable_id(pdf_path.stem, q)
        filename = qid + ".png"
        image_path = image_dir / filename
        if force or not image_path.exists():
            img = render_crop(doc, parts, dpi)
            if img.width < dpi * 0.65 or img.height < dpi * 0.35:
                flags.append("unusually_small_crop")
            if img.height > dpi * 8:
                flags.append("unusually_large_crop")
            img.save(image_path, "PNG", optimize=True)
        try:
            with Image.open(image_path) as im:
                if im.width < dpi * 0.65 or im.height < dpi * 0.35:
                    flags.append("unusually_small_crop")
                if im.height > dpi * 8:
                    flags.append("unusually_large_crop")
        except Exception:
            flags.append("image_missing_or_unreadable")

        output.append({
            "id": qid,
            "operation_id": "IOQM_2026_BOOK_01",
            "source_pdf": pdf_path.name,
            "source_chapter_or_section": q.section,
            "source_pdf_page": q.page + 1,
            "original_question_number": q.number,
            "source_detection": q.source,
            "image": (Path("output") / "images" / filename).as_posix(),
            "question_text_hint": q.line_text,
            "options": {"A": "", "B": "", "C": "", "D": ""},
            "correct": "",
            "solution": "",
            "flags": sorted(set(flags)),
            "status": "extracted_pending_review"
        })
    doc.close()
    return output


def write_preview(questions: list[dict], path: Path):
    cards = []
    for q in questions:
        image = html.escape(q.get("image", ""))
        qid = html.escape(q.get("id", ""))
        source = html.escape(q.get("source_chapter_or_section", ""))
        flags = html.escape(", ".join(q.get("flags", [])) or "none")
        page = q.get("source_pdf_page", "?")
        cards.append(
            f'<article><h3>{qid}</h3><p>{source} · PDF page {page}</p>'
            f'<p class="flags">Flags: {flags}</p><img src="../{image}" alt="{qid}"></article>'
        )
    doc_html = """<!doctype html><html><head><meta charset="utf-8">
<title>IOQM question crop review</title>
<style>
body{font:15px Arial,sans-serif;background:#f4f5f7;margin:24px;color:#222}
article{background:#fff;border:1px solid #ddd;border-radius:8px;padding:16px;margin:16px 0}
img{display:block;max-width:100%;height:auto;border:1px solid #ddd;margin-top:12px}
.flags{color:#995400;font-size:13px}h3{overflow-wrap:anywhere}
</style></head><body><h1>IOQM Question Crop Review</h1>
<p>Review every crop before importing it into the main question bank.</p>""" + "\n".join(cards) + "</body></html>"
    path.write_text(doc_html, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="Extract question crops from the IOQM book.")
    parser.add_argument("--input", default="IOQM Book_Final.pdf")
    parser.add_argument("--output", default="output")
    parser.add_argument("--dpi", type=int, default=DEFAULT_DPI)
    parser.add_argument("--tesseract-lang", default="eng")
    parser.add_argument("--margin", type=float, default=12.0, help="Crop margin in PDF points")
    parser.add_argument("--force", action="store_true", help="Regenerate images for this PDF")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    pdf = Path(args.input)
    if not pdf.exists():
        raise SystemExit(f"Input PDF not found: {pdf.resolve()}")

    out = Path(args.output)
    image_dir = out / "images"
    image_dir.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    json_path = out / "questions.json"

    data = load_existing(json_path)
    processed = set(data.get("processed_pdfs", []))
    if pdf.name in processed and not args.force:
        LOG.info("%s is already marked processed. Skipping. Use --force to regenerate.", pdf.name)
        write_preview(data.get("questions", []), out / "preview.html")
        return

    new_questions = process_pdf(pdf, image_dir, args.dpi, args.tesseract_lang, args.margin, args.force)

    # Merge by stable ID. Preserve any manually completed fields from previous runs.
    existing_by_id = {q.get("id"): q for q in data.get("questions", []) if isinstance(q, dict)}
    for new in new_questions:
        old = existing_by_id.get(new["id"])
        if old:
            merged = dict(new)
            merged.update(old)
            merged["image"] = new["image"]
            merged["flags"] = sorted(set(old.get("flags", []) + new.get("flags", [])))
            existing_by_id[new["id"]] = merged
        else:
            existing_by_id[new["id"]] = new

    all_questions = list(existing_by_id.values())
    all_questions.sort(key=lambda q: (
        q.get("source_pdf", ""),
        q.get("source_chapter_or_section", ""),
        int(q.get("source_pdf_page", 0)),
        int(q.get("original_question_number", 0))
    ))
    processed.add(pdf.name)
    payload = {
        "questions": all_questions,
        "processed_pdfs": sorted(processed),
        "settings": {
            "dpi": args.dpi,
            "ocr": "Tesseract fallback",
            "source": pdf.name,
            "operation_id": "IOQM_2026_BOOK_01"
        }
    }
    tmp = json_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(json_path)
    write_preview(all_questions, out / "preview.html")

    LOG.info("Detected %d question crops in this run.", len(new_questions))
    LOG.info("Total records in JSON: %d", len(all_questions))
    LOG.info("Review: %s", (out / "preview.html").resolve())
    LOG.info("JSON: %s", json_path.resolve())
    LOG.info("NOTE: crop boundaries are heuristic; manually inspect figures, two-column pages and page breaks.")


if __name__ == "__main__":
    main()
