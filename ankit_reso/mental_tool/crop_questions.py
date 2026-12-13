#!/usr/bin/env python3
"""
Mental Ability PDF question cropper.

- Reads mental_pdfs/*.pdf
- Uses PyMuPDF text word positions; falls back to Tesseract OCR on scanned pages.
- Detects numbered question starts, estimates two-column layout, crops each question
  (including content/figures up to the next question in the same column).
- Writes output/images/<pdfname>_Q<number>.png, output/questions.json, preview.html.
- Preserves manually filled options/correct answers when rerun.

This is a heuristic cropper. Always review preview.html, especially unusual layouts,
multi-page questions, roman-numeral subquestions, and diagrams spanning columns.
"""
from __future__ import annotations

import argparse
import json
import logging
import re
import shutil
import statistics
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import fitz  # PyMuPDF
from PIL import Image, ImageChops, ImageOps
import pytesseract
from pytesseract import Output

LOG = logging.getLogger("mental_pdf_cropper")
DPI = 300
RENDER_SCALE = DPI / 72.0
QUESTION_RE = re.compile(r"^\s*(\d{1,3})\s*[\.\)]\s*$")
INLINE_Q_RE = re.compile(r"^\s*(\d{1,3})[\.\)]\s+")
OPTION_RE = re.compile(r"^\s*\(?\s*([A-D])\s*\)?[\.\)]?\s+", re.I)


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
    page_index: int
    x: float
    y: float
    column: int
    source: str


@dataclass
class Segment:
    page_index: int
    rect: fitz.Rect
    column: int


def norm_text(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def get_text_words(page: fitz.Page) -> list[Word]:
    words = []
    for item in page.get_text("words", sort=True):
        x0, y0, x1, y1, text = item[:5]
        if text.strip():
            words.append(Word(text.strip(), x0, y0, x1, y1, "text"))
    return words


def ocr_words(page: fitz.Page, dpi: int, tess_lang: str) -> list[Word]:
    pix = page.get_pixmap(matrix=fitz.Matrix(dpi / 72, dpi / 72), alpha=False)
    image = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
    data = pytesseract.image_to_data(
        image, lang=tess_lang, config="--psm 11", output_type=Output.DICT
    )
    scale = 72.0 / dpi
    words = []
    for i, raw in enumerate(data["text"]):
        raw = raw.strip()
        if not raw:
            continue
        try:
            conf = float(data["conf"][i])
        except (ValueError, TypeError):
            conf = -1
        if conf < 20:
            continue
        x, y = data["left"][i], data["top"][i]
        w, h = data["width"][i], data["height"][i]
        words.append(Word(raw, x * scale, y * scale,
                          (x + w) * scale, (y + h) * scale, "ocr"))
    return words


def words_for_page(page: fitz.Page, dpi: int, tess_lang: str) -> tuple[list[Word], bool]:
    words = get_text_words(page)
    # A page with very little extractable text is likely scanned.
    meaningful = [w for w in words if re.search(r"[A-Za-z0-9]", w.text)]
    if len(meaningful) < 12:
        try:
            ocr = ocr_words(page, dpi, tess_lang)
            if len(ocr) > len(words):
                return ocr, True
        except pytesseract.TesseractNotFoundError:
            LOG.warning("Tesseract not found; scanned page %s may not be detected.", page.number + 1)
        except Exception as exc:
            LOG.warning("OCR failed on page %s: %s", page.number + 1, exc)
    return words, False


def detect_columns(words: list[Word], page_width: float) -> tuple[int, Optional[float]]:
    """Return column count and split x. Use a central whitespace valley when clear."""
    if not words:
        return 1, None
    centers = [((w.x0 + w.x1) / 2) for w in words]
    bins = 80
    counts = [0] * bins
    for x in centers:
        idx = max(0, min(bins - 1, int(x / page_width * bins)))
        counts[idx] += 1
    lo, hi = int(bins * .30), int(bins * .70)
    valley = min(range(lo, hi), key=lambda i: counts[i])
    left = sum(c < page_width * .48 for c in centers)
    right = sum(c > page_width * .52 for c in centers)
    split = page_width * valley / bins
    if left >= 12 and right >= 12 and page_width * .35 < split < page_width * .65:
        # Require a reasonably clear gutter.
        local = counts[max(0, valley - 2):min(bins, valley + 3)]
        if sum(local) <= max(5, len(words) * .025):
            return 2, split
    return 1, None


def assign_column(x: float, ncols: int, split: Optional[float]) -> int:
    return 0 if ncols == 1 or split is None or x < split else 1


def candidate_starts(words: list[Word], page: fitz.Page, page_index: int,
                     ncols: int, split: Optional[float]) -> list[QStart]:
    # Group words into approximate text lines by vertical midpoint.
    line_map: dict[int, list[Word]] = defaultdict(list)
    for w in words:
        key = round(((w.y0 + w.y1) / 2) / 3.0)
        line_map[key].append(w)
    starts: list[QStart] = []
    for line_words in line_map.values():
        line_words.sort(key=lambda w: w.x0)
        line = norm_text(" ".join(w.text for w in line_words))
        match = INLINE_Q_RE.match(line)
        if not match:
            # OCR/text extraction can put number and punctuation in separate tokens.
            if len(line_words) >= 2 and re.fullmatch(r"\d{1,3}", line_words[0].text) and line_words[1].text in {".", ")"}:
                number = int(line_words[0].text)
                first = line_words[0]
            else:
                continue
        else:
            number = int(match.group(1))
            first = line_words[0]
        if not (1 <= number <= 300):
            continue
        # Avoid treating years, options, and numbered subparts as questions.
        x = (first.x0 + first.x1) / 2
        col = assign_column(x, ncols, split)
        # Question numbers normally sit near the left edge of their column.
        col_left = 0 if col == 0 else (split or 0)
        col_right = (split or page.rect.width) if col == 0 else page.rect.width
        if first.x0 - col_left > (col_right - col_left) * .24:
            continue
        y = min(w.y0 for w in line_words)
        starts.append(QStart(number, page_index, first.x0, y, col, first.source))
    # Collapse duplicate OCR/text detections close together.
    starts.sort(key=lambda q: (q.column, q.y, q.x))
    dedup = []
    for q in starts:
        if dedup and q.column == dedup[-1].column and q.number == dedup[-1].number and abs(q.y - dedup[-1].y) < 12:
            continue
        dedup.append(q)
    return dedup


def render_page(page: fitz.Page, dpi: int) -> Image.Image:
    pix = page.get_pixmap(matrix=fitz.Matrix(dpi / 72, dpi / 72), alpha=False)
    return Image.frombytes("RGB", [pix.width, pix.height], pix.samples)


def trim_whitespace(img: Image.Image, threshold: int = 245, pad: int = 18) -> Image.Image:
    gray = ImageOps.grayscale(img)
    # Treat near-white as background; retain dark text/diagrams.
    mask = gray.point(lambda p: 255 if p < threshold else 0)
    bbox = mask.getbbox()
    if not bbox:
        return img
    l, t, r, b = bbox
    l, t = max(0, l - pad), max(0, t - pad)
    r, b = min(img.width, r + pad), min(img.height, b + pad)
    return img.crop((l, t, r, b))


def crop_rect_for_question(page: fitz.Page, start: QStart, next_start: Optional[QStart],
                           ncols: int, split: Optional[float], margin: float) -> fitz.Rect:
    width, height = page.rect.width, page.rect.height
    if ncols == 1:
        x0, x1 = margin, width - margin
    elif start.column == 0:
        x0, x1 = margin, max(margin + 20, (split or width / 2) - margin / 2)
    else:
        x0, x1 = min(width - 20, (split or width / 2) + margin / 2), width - margin
    y0 = max(0, start.y - 3)
    y1 = height - margin
    if next_start:
        y1 = max(y0 + 18, next_start.y - 4)
    return fitz.Rect(x0, y0, x1, y1)


def make_segments(doc: fitz.Document, starts_by_page: dict[int, list[QStart]],
                  layouts: dict[int, tuple[int, Optional[float]]], margin: float) -> dict[int, list[Segment]]:
    result: dict[int, list[Segment]] = defaultdict(list)
    for pidx, starts in starts_by_page.items():
        page = doc[pidx]
        ncols, split = layouts[pidx]
        by_col: dict[int, list[QStart]] = defaultdict(list)
        for s in starts:
            by_col[s.column].append(s)
        for col, arr in by_col.items():
            arr.sort(key=lambda q: q.y)
            for i, s in enumerate(arr):
                nxt = arr[i + 1] if i + 1 < len(arr) else None
                rect = crop_rect_for_question(page, s, nxt, ncols, split, margin)
                result[id(s)].append(Segment(pidx, rect, col))
    return result


def crop_question(doc: fitz.Document, segments: list[Segment], dpi: int) -> Image.Image:
    pieces = []
    for seg in segments:
        page = doc[seg.page_index]
        pix = page.get_pixmap(matrix=fitz.Matrix(dpi / 72, dpi / 72),
                              clip=seg.rect, alpha=False)
        pieces.append(Image.frombytes("RGB", [pix.width, pix.height], pix.samples))
    if not pieces:
        return Image.new("RGB", (10, 10), "white")
    if len(pieces) == 1:
        return trim_whitespace(pieces[0])
    # Multi-page continuation segments are stacked in reading order.
    width = max(p.width for p in pieces)
    normalized = []
    for p in pieces:
        if p.width != width:
            canvas = Image.new("RGB", (width, p.height), "white")
            canvas.paste(p, (0, 0))
            p = canvas
        normalized.append(p)
    combined = Image.new("RGB", (width, sum(p.height for p in normalized)), "white")
    y = 0
    for p in normalized:
        combined.paste(p, (0, y))
        y += p.height
    return trim_whitespace(combined)


def detect_and_group(doc: fitz.Document, dpi: int, tess_lang: str, margin: float):
    words_by_page = {}
    layouts = {}
    starts_by_page = {}
    ocr_pages = []
    for pidx, page in enumerate(doc):
        words, used_ocr = words_for_page(page, dpi, tess_lang)
        words_by_page[pidx] = words
        if used_ocr:
            ocr_pages.append(pidx + 1)
        ncols, split = detect_columns(words, page.rect.width)
        layouts[pidx] = (ncols, split)
        starts_by_page[pidx] = candidate_starts(words, page, pidx, ncols, split)

    # Flatten starts in page reading order: page, then left column, then right column.
    all_starts = []
    for pidx in range(len(doc)):
        all_starts.extend(sorted(starts_by_page[pidx], key=lambda q: (q.column, q.y)))
    # Associate each detected start with its same-column region until next question.
    segments_by_start: dict[int, list[Segment]] = defaultdict(list)
    for pidx, starts in starts_by_page.items():
        page = doc[pidx]
        ncols, split = layouts[pidx]
        by_col = defaultdict(list)
        for s in starts:
            by_col[s.column].append(s)
        for col, arr in by_col.items():
            arr.sort(key=lambda q: q.y)
            for i, s in enumerate(arr):
                nxt = arr[i + 1] if i + 1 < len(arr) else None
                rect = crop_rect_for_question(page, s, nxt, ncols, split, margin)
                segments_by_start[id(s)].append(Segment(pidx, rect, col))

    # Page-break heuristic: append the top continuation area of the next page to the
    # last question in the final column only when that next page begins with unnumbered
    # content before its first detected question.
    for pidx in range(len(doc) - 1):
        current = starts_by_page[pidx]
        following = starts_by_page[pidx + 1]
        if not current or not following:
            continue
        last = sorted(current, key=lambda q: (q.column, q.y))[-1]
        next_first = sorted(following, key=lambda q: (q.column, q.y))[0]
        if next_first.y > 35:
            next_page = doc[pidx + 1]
            ncols, split = layouts[pidx + 1]
            x0 = margin if next_first.column == 0 else (split or next_page.rect.width / 2) + margin / 2
            x1 = (split or next_page.rect.width / 2) - margin / 2 if next_first.column == 0 and ncols == 2 else next_page.rect.width - margin
            if x1 > x0:
                segments_by_start[id(last)].append(
                    Segment(pidx + 1, fitz.Rect(x0, 0, x1, next_first.y - 3), next_first.column)
                )

    # Build ordered question records. Numbering is expected to increase but may restart per PDF.
    records = []
    seen_numbers = set()
    for s in all_starts:
        key = (s.number, s.page_index)
        if key in seen_numbers:
            continue
        seen_numbers.add(key)
        records.append((s, segments_by_start[id(s)]))
    return records, ocr_pages


def load_existing_json(path: Path) -> dict:
    if not path.exists():
        return {"questions": [], "processed_pdfs": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return {"questions": data, "processed_pdfs": []}
        data.setdefault("questions", [])
        data.setdefault("processed_pdfs", [])
        return data
    except Exception as exc:
        raise RuntimeError(f"Cannot read existing {path}: {exc}") from exc


def question_key(q: dict) -> tuple[str, str]:
    return (str(q.get("source_pdf", "")), str(q.get("id", "")))


def process_pdf(pdf: Path, out_images: Path, dpi: int, tess_lang: str,
                margin: float, force: bool) -> list[dict]:
    LOG.info("Processing %s", pdf.name)
    doc = fitz.open(pdf)
    records, ocr_pages = detect_and_group(doc, dpi, tess_lang, margin)
    if not records:
        LOG.warning("No question starts detected in %s", pdf.name)
        return []

    # Flag missing numbers within the detected sequence; numbering can start above 1.
    numbers = [s.number for s, _ in records]
    missing_between = set()
    for a, b in zip(numbers, numbers[1:]):
        if b > a + 1:
            missing_between.update(range(a + 1, min(b, a + 30)))

    results = []
    for s, segments in records:
        qid = f"{pdf.stem}_Q{s.number}"
        image_path = out_images / f"{qid}.png"
        flags = []
        if s.number in missing_between:
            flags.append("possible_missing_question_number_before")
        if s.source == "ocr":
            flags.append("number_detected_by_ocr")
        if s.page_index + 1 in ocr_pages:
            flags.append("page_used_ocr")
        if image_path.exists() and not force:
            # Preserve existing image and metadata; JSON merge happens later.
            pass
        else:
            img = crop_question(doc, segments, dpi)
            area = img.width * img.height
            if img.width < dpi * .65 or img.height < dpi * .35:
                flags.append("unusually_small_crop")
            if img.height > dpi * 8 or area > (dpi * 9) ** 2:
                flags.append("unusually_large_crop")
            img.save(image_path, "PNG", optimize=True)
        # Estimate size from the stored image too, including on skipped image writes.
        try:
            with Image.open(image_path) as check:
                if check.height < dpi * .35 or check.width < dpi * .65:
                    flags.append("unusually_small_crop")
                if check.height > dpi * 8:
                    flags.append("unusually_large_crop")
        except Exception:
            flags.append("image_missing_or_unreadable")
        results.append({
            "id": qid,
            "source_pdf": pdf.name,
            "source_page": s.page_index + 1,
            "image": image_path.as_posix(),
            "options": {"A": "", "B": "", "C": "", "D": ""},
            "correct": "",
            "flags": sorted(set(flags))
        })
    doc.close()
    return results


def write_preview(records: list[dict], path: Path):
    rows = []
    for q in records:
        img = q.get("image", "")
        flags = ", ".join(q.get("flags", [])) or "none"
        rows.append(
            f'<article><h3>{q["id"]} <small>({q.get("source_pdf","")}, p.{q.get("source_page","?")})</small></h3>'
            f'<p>Flags: {flags}</p><img src="{img}" alt="{q["id"]}"></article>'
        )
    html = """<!doctype html><html><head><meta charset="utf-8"><title>Question crop preview</title>
<style>body{font:15px Arial,sans-serif;margin:24px;background:#f5f5f5}article{background:white;padding:16px;margin:16px 0;border:1px solid #ddd}
img{max-width:100%;height:auto;border:1px solid #ccc}small{color:#666}p{color:#9a4b00}</style></head>
<body><h1>Mental Ability Question Crop Preview</h1>""" + "\n".join(rows) + "</body></html>"
    path.write_text(html, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="Crop numbered questions from mental ability PDFs.")
    parser.add_argument("--input", default="mental_pdfs", help="Folder containing PDFs (default: mental_pdfs)")
    parser.add_argument("--output", default="output", help="Output folder (default: output)")
    parser.add_argument("--dpi", type=int, default=DPI)
    parser.add_argument("--tesseract-lang", default="eng", help="Tesseract language(s), e.g. eng")
    parser.add_argument("--margin", type=float, default=14.0, help="Page margin in PDF points")
    parser.add_argument("--force", action="store_true", help="Recreate images for PDFs already processed")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    input_dir = Path(args.input)
    output_dir = Path(args.output)
    images_dir = output_dir / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "questions.json"

    existing = load_existing_json(json_path)
    existing_by_key = {question_key(q): q for q in existing["questions"] if isinstance(q, dict)}
    processed = set(existing.get("processed_pdfs", []))

    pdfs = sorted(input_dir.glob("*.pdf"))
    if not pdfs:
        LOG.warning("No PDFs found in %s", input_dir.resolve())
    changed = False
    for pdf in pdfs:
        if pdf.name in processed and not args.force:
            LOG.info("Skipping already processed PDF: %s", pdf.name)
            continue
        new_records = process_pdf(pdf, images_dir, args.dpi, args.tesseract_lang, args.margin, args.force)
        if not new_records:
            continue
        for new in new_records:
            key = question_key(new)
            old = existing_by_key.get(key)
            if old:
                # Keep manually entered options/correct/other custom fields.
                merged = dict(new)
                merged.update(old)
                merged["image"] = new.get("image", old.get("image"))
                merged["flags"] = sorted(set(old.get("flags", []) + new.get("flags", [])))
                existing_by_key[key] = merged
            else:
                existing_by_key[key] = new
        processed.add(pdf.name)
        changed = True

    # Keep deterministic ordering; do not drop prior questions from other PDFs.
    all_questions = list(existing_by_key.values())
    all_questions.sort(key=lambda q: (q.get("source_pdf", ""), int(re.search(r"_Q(\d+)$", q.get("id", "")).group(1))
                                      if re.search(r"_Q(\d+)$", q.get("id", "")) else 0))
    payload = {
        "questions": all_questions,
        "processed_pdfs": sorted(processed),
        "settings": {"dpi": args.dpi, "ocr": "Tesseract", "input_dir": str(input_dir)}
    }
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    write_preview(all_questions, output_dir / "preview.html")
    LOG.info("Done. %d question records in %s", len(all_questions), json_path)
    LOG.info("Preview: %s", (output_dir / "preview.html").resolve())
    LOG.info("To reprocess a PDF, remove its name from processed_pdfs in questions.json or run with --force.")


if __name__ == "__main__":
    main()
