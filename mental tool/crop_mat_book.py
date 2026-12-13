#!/usr/bin/env python3
"""
Chapter-aware exercise question cropper for scanned Mental Ability books (MAT X.pdf).

Improvements over naive cropping:
- Processes ONLY the Exercise section of each chapter (skips theory, examples, answers).
- Deskews scanned pages up to +-6 degrees before cropping.
- Strips running page headers, bottom footer bars, and outer scanner shadows.
- Finds the exact 2-column whitespace gutter via pixel ink projection (no clipped edges).
- Detects `Directions (Q.X to Y)` blocks separately so previous questions don't swallow them.
- Uses dual-pass OCR (column + left-margin strip) + DP monotonic alignment (1..N)
  + ink-block layout gap filling for diagram-heavy Non-Verbal pages.
- Saves unique images `output/images/Ch{ch:02d}_Q{num:02d}.png` (zero overwrites/repetitions).
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import html
import json
import logging
from pathlib import Path
import re
import shutil
from typing import Optional

import fitz  # PyMuPDF
import numpy as np
from PIL import Image, ImageOps
import pytesseract
from pytesseract import Output

LOG = logging.getLogger("crop_mat_book")
DPI = 300

# Verified from MAT X.pdf Table of Contents & Answer Key (pp. 139-144)
# (chapter_num, chapter_name, expected_questions, ex_start_pdf_page, ex_end_pdf_page, ex_start_hint)
CHAPTERS: list[tuple[int, str, int, int, int, str]] = [
    (1, "Number Series", 55, 8, 10, "EXERCISE"),
    (2, "Alphabetical and Alphanumeric Series", 50, 12, 14, "TOP"),
    (3, "Analogy (Verbal)", 55, 17, 19, "EXERCISE"),
    (4, "Classification (Verbal)", 40, 21, 22, "EXERCISE"),
    (5, "Direction Test", 27, 25, 27, "EXERCISE"),
    (6, "Coding-Decoding", 75, 30, 34, "EXERCISE"),
    (7, "Blood Relation", 24, 38, 39, "EXERCISE"),
    (8, "Venn Diagram", 50, 42, 45, "EXERCISE"),
    (9, "Syllogism", 27, 48, 51, "EXERCISE"),
    (10, "Mathematical Operations", 25, 53, 54, "EXERCISE"),
    (11, "Ranking Test", 15, 56, 56, "EXERCISE"),
    (12, "Number and Alphabet Test", 28, 58, 60, "EXERCISE"),
    (13, "Analytical Reasoning", 80, 62, 68, "EXERCISE"),
    (14, "Calendar, Clock and Time", 25, 72, 74, "EXERCISE"),
    (15, "Miscellaneous (Verbal)", 40, 75, 79, "CHAPTER_DIRECT"),
    (16, "Series (Non-Verbal)", 25, 82, 85, "EXERCISE"),
    (17, "Analogy (Non-Verbal)", 24, 87, 91, "EXERCISE"),
    (18, "Classification (Non-Verbal)", 40, 93, 95, "EXERCISE"),
    (19, "Diagrammatic Puzzles", 15, 97, 99, "EXERCISE"),
    (20, "Cubes and Dice", 25, 102, 104, "EXERCISE"),
    (21, "Water Images", 30, 106, 109, "EXERCISE"),
    (22, "Mirror Images", 30, 111, 114, "EXERCISE"),
    (23, "Incomplete Figures", 30, 116, 121, "EXERCISE"),
    (24, "Embedded Figures", 25, 122, 126, "EXERCISE"),
    (25, "Transparent Paper Folding", 20, 128, 130, "EXERCISE"),
    (26, "Paper Folding and Cutting", 20, 132, 134, "EXERCISE"),
    (27, "Miscellaneous (Non-Verbal)", 25, 135, 138, "EXERCISE"),
]


@dataclass
class OcrToken:
    text: str
    x0: int
    y0: int
    x1: int
    y1: int
    conf: float


@dataclass
class OcrLine:
    text: str
    x0: int
    y0: int
    x1: int
    y1: int
    tokens: list[OcrToken] = field(default_factory=list)


@dataclass
class Marker:
    kind: str  # "DIRECTIONS" or "QUESTION"
    col: int
    y: int
    x: int
    page_idx: int
    qnum: Optional[int] = None
    dir_range: Optional[tuple[int, int]] = None
    text: str = ""
    source: str = "ocr"
    alts: list[int] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)


def render_deskewed_page(page: fitz.Page, dpi: int = DPI) -> Image.Image:
    pix = page.get_pixmap(matrix=fitz.Matrix(dpi / 72.0, dpi / 72.0), alpha=False)
    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
    gray = np.asarray(ImageOps.grayscale(img))
    small = gray[::4, ::4]
    h, w = small.shape
    mx, my = int(w * 0.04), int(h * 0.04)
    core = (small[my : h - my, mx : w - mx] < 180).astype(np.float32)
    core_pil = Image.fromarray((core * 255).astype(np.uint8))

    def score_angle(angle: float) -> float:
        rot = np.asarray(core_pil.rotate(angle, resample=Image.BILINEAR, fillcolor=0))
        return float(np.var(rot.sum(axis=1)))

    best_a, best_s = 0.0, -1.0
    for a in np.arange(-6.0, 6.01, 0.5):
        s = score_angle(float(a))
        if s > best_s:
            best_s, best_a = s, float(a)
    for a in np.arange(best_a - 0.5, best_a + 0.51, 0.1):
        s = score_angle(float(a))
        if s > best_s:
            best_s, best_a = s, float(a)

    if abs(best_a) >= 0.15:
        img = img.rotate(best_a, resample=Image.BICUBIC, fillcolor=(255, 255, 255))
    return img


def find_content_bounds(gray: np.ndarray) -> tuple[int, int, int, int, int]:
    h, w = gray.shape
    ink = gray < 185
    bx0, bx1 = int(w * 0.025), int(w * 0.975)
    row_ink = ink[:, bx0:bx1].mean(axis=1)

    # 1. Top header cutoff
    y_top = int(h * 0.075)
    y_scan_lo, y_scan_hi = int(h * 0.03), int(h * 0.105)
    rule_rows = np.where(row_ink[y_scan_lo:y_scan_hi] > 0.35)[0]
    if len(rule_rows) > 0:
        y_top = y_scan_lo + int(rule_rows[-1]) + 10
    else:
        quiet = row_ink[int(h * 0.04) : int(h * 0.10)] < 0.008
        run = 0
        last_quiet_end = None
        for idx, q in enumerate(quiet):
            run = run + 1 if q else 0
            if run >= 10:
                last_quiet_end = int(h * 0.04) + idx
        if last_quiet_end is not None:
            y_top = last_quiet_end - 2

    # 2. Bottom footer cutoff
    y_bottom = int(h * 0.945)
    f_lo, f_hi = int(h * 0.89), int(h * 0.975)
    has_footer_ink = np.where(row_ink[int(h * 0.925) : f_hi] > 0.015)[0]
    if len(has_footer_ink) > 0:
        footer_start = int(h * 0.925) + int(has_footer_ink[0])
        gap_top = footer_start
        while gap_top > f_lo and row_ink[gap_top - 1] < 0.01:
            gap_top -= 1
        if footer_start - gap_top >= 8:
            y_bottom = max(int(h * 0.88), gap_top + 4)
        else:
            y_bottom = max(int(h * 0.88), footer_start - 6)

    # 3. Left and right content margins (only strip continuous full-edge scan borders >65% height)
    col_ink_full = ink[y_top:y_bottom, :].mean(axis=0)
    x_left = int(w * 0.008)
    for x in range(int(w * 0.03), 0, -1):
        if col_ink_full[x] > 0.65:
            x_left = x + 4
            break
    x_right = int(w * 0.992)
    for x in range(int(w * 0.97), w):
        if col_ink_full[x] > 0.65:
            x_right = x - 4
            break

    # 4. Exact 2-column gutter split_x
    y_gut_lo = y_top + int((y_bottom - y_top) * 0.22)
    gut_ink = ink[y_gut_lo:y_bottom, :].mean(axis=0)
    gx0, gx1 = int(w * 0.42), int(w * 0.58)
    valley_mask = gut_ink[gx0:gx1] <= 0.012
    best_len, best_mid = 0, w // 2
    cur_start = None
    for i, ok in enumerate(valley_mask):
        if ok and cur_start is None:
            cur_start = i
        elif not ok and cur_start is not None:
            if i - cur_start > best_len:
                best_len = i - cur_start
                best_mid = gx0 + (cur_start + i - 1) // 2
            cur_start = None
    if cur_start is not None:
        i = len(valley_mask)
        if i - cur_start > best_len:
            best_len = i - cur_start
            best_mid = gx0 + (cur_start + i - 1) // 2

    if best_len < 10:
        kernel = np.ones(15) / 15.0
        smoothed = np.convolve(gut_ink[gx0:gx1], kernel, mode="same")
        best_mid = gx0 + int(np.argmin(smoothed))

    return x_left, x_right, y_top, y_bottom, best_mid


def ocr_column_lines(col_img: Image.Image, psm: int = 6) -> list[OcrLine]:
    data = pytesseract.image_to_data(
        col_img, lang="eng", config=f"--psm {psm}", output_type=Output.DICT
    )
    tokens_by_line: dict[tuple[int, int, int], list[OcrToken]] = {}
    for i, raw in enumerate(data["text"]):
        t = raw.strip()
        if not t:
            continue
        try:
            conf = float(data["conf"][i])
        except (ValueError, TypeError):
            conf = -1.0
        if conf < 12:
            continue
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        x, y, bw, bh = data["left"][i], data["top"][i], data["width"][i], data["height"][i]
        tokens_by_line.setdefault(key, []).append(OcrToken(t, x, y, x + bw, y + bh, conf))
    lines: list[OcrLine] = []
    for toks in tokens_by_line.values():
        toks.sort(key=lambda tk: tk.x0)
        text = " ".join(tk.text for tk in toks)
        lines.append(
            OcrLine(
                text=text,
                x0=min(tk.x0 for tk in toks),
                y0=min(tk.y0 for tk in toks),
                x1=max(tk.x1 for tk in toks),
                y1=max(tk.y1 for tk in toks),
                tokens=toks,
            )
        )
    lines.sort(key=lambda ln: (ln.y0, ln.x0))
    return lines


def estimate_col_text_left(lines: list[OcrLine], col_width: int) -> int:
    xs = [ln.x0 for ln in lines if 12 < ln.x0 < col_width * 0.35 and len(ln.text.strip()) >= 3]
    if not xs:
        return 40
    return int(np.percentile(xs, 10))


def ocr_left_margin_numbers(col_img: Image.Image, text_left: int) -> list[tuple[int, int, int, str]]:
    """OCR narrow margin around text_left to catch small Q numbers."""
    w, h = col_img.size
    rx0 = max(0, text_left - 55)
    rx1 = min(w, text_left + 130)
    strip = col_img.crop((rx0, 0, rx1, h))
    strip_up = strip.resize((int(strip.width * 1.5), int(strip.height * 1.5)), Image.BICUBIC)
    data = pytesseract.image_to_data(
        strip_up, lang="eng", config="--psm 11", output_type=Output.DICT
    )
    found: list[tuple[int, int, int, str]] = []
    for i, raw in enumerate(data["text"]):
        t = raw.strip()
        if not t or "(" in t or ")" in t:
            continue
        m = re.match(r"^(\d{1,2})[\.,:%]?$", t)
        if not m:
            continue
        x = rx0 + int(data["left"][i] / 1.5)
        y = int(data["top"][i] / 1.5)
        num = int(m.group(1))
        if 1 <= num <= 99 and abs(x - text_left) < 95:
            found.append((y, x, num, t))
    found.sort()
    return found


def parse_dir_range(text: str) -> Optional[tuple[int, int]]:
    nums = [int(x) for x in re.findall(r"(?:Q\.?\s*)?(\d{1,2})", text, re.I)]
    nums = [n for n in nums if 1 <= n <= 99]
    if len(nums) >= 2 and nums[0] <= nums[1]:
        return (nums[0], nums[1])
    return None


def parse_q_start_from_line(line: OcrLine, text_left: int, col_width: int) -> Optional[int]:
    txt = line.text.strip()
    if not txt:
        return None
    if re.match(r"^\(\s*\d", txt) or re.match(r"^\d\s*\)", txt):
        return None
    if re.match(r"^(Directions?|Example|Solution|Ans\.?|Note|Hint)\b", txt, re.I):
        return None
    if line.x0 > max(col_width * 0.28, text_left + 115):
        return None
    # Allow ".", ",", ":", "%" (common OCR error for "."), or dropped dot before question text
    m = re.match(r"^(\d{1,2})\s*[\.,:%]\s*(.*)$", txt)
    if m:
        num = int(m.group(1))
        rest = m.group(2).strip()
        if rest.startswith("0") and not re.match(r"^0\s", rest):
            return None
        return num if 1 <= num <= 99 else None
    # Dropped punctuation: require real question text (>=10 chars) and alignment near text_left (not edge noise)
    m2 = re.match(r"^(\d{1,2})\s+([A-Za-z]{2,}.*|\d+,\s*\d+.*)$", txt)
    if m2:
        num = int(m2.group(1))
        rest = m2.group(2).strip()
        if 1 <= num <= 99 and len(rest) >= 10 and line.x0 >= 20 and abs(line.x0 - text_left) <= 50:
            return num
    return None


def is_directions_line(line: OcrLine, text_left: int, col_width: int) -> bool:
    if line.x0 > max(col_width * 0.35, text_left + 130):
        return False
    t = line.text.strip()
    if re.match(r"^[Dp]irecti?ons?\b", t, re.I):
        return True
    # Catch clipped/OCR-garbled Directions headers like "(for Q. 15 & 16) : A cube..."
    if re.search(r"\b(?:for\s+)?Q\.?\s*\d+\s*(?:to|&|-)\s*(?:Q\.?\s*)?\d+\)?\s*:", t, re.I):
        return True
    return False


def is_exercise_line(line: OcrLine) -> bool:
    t = re.sub(r"[^A-Za-z]", "", line.text).upper()
    return t in {"EXERCISE", "EXERCISES"} or "EXERCISE" in t


def find_ink_blocks(col_gray: np.ndarray, min_gap: int = 16) -> list[tuple[int, int]]:
    h, w = col_gray.shape
    # Ignore edge scan borders when detecting horizontal ink rows
    x0, x1 = int(w * 0.03), int(w * 0.97)
    ink = (col_gray[:, x0:x1] < 195).sum(axis=1) > 3
    blocks: list[tuple[int, int]] = []
    in_blk = False
    start = 0
    gap = 0
    for y in range(h):
        if ink[y]:
            if not in_blk:
                in_blk = True
                start = y
            gap = 0
        else:
            if in_blk:
                gap += 1
                if gap >= min_gap:
                    blocks.append((start, y - gap + 1))
                    in_blk = False
    if in_blk:
        blocks.append((start, h))
    return blocks


def probe_block_top_left_ocr(col_img: Image.Image, col_gray: np.ndarray, y0: int, y1: int) -> str:
    """Isolated OCR on the small token to the left of a diagram box near block top/upper-mid."""
    bh = y1 - y0
    if bh < 30:
        return ""
    w = col_img.width
    # Locate the main diagram/text body x-start in the block (skipping outermost edge)
    band = col_gray[y0 + min(30, bh // 4) : y1, :] < 185
    scan_x0 = max(75, int(w * 0.075))
    col_ink_h = band.sum(axis=0)
    body_cols = np.where(col_ink_h[scan_x0:] > min(65, bh * 0.35))[0]
    fig_x = (scan_x0 + int(body_cols[0])) if len(body_cols) else 130
    rx1 = min(w, max(75, fig_x - 3))
    patch = col_img.crop((0, max(0, y0 - 4), rx1, min(col_img.height, y0 + min(bh, 210))))
    pg = np.asarray(ImageOps.grayscale(patch))
    ys, xs = np.where(pg < 185)
    if len(ys) == 0:
        return ""
    sub = patch.crop((
        max(0, int(xs.min()) - 4),
        max(0, int(ys.min()) - 4),
        min(patch.width, int(xs.max()) + 5),
        min(patch.height, int(ys.max()) + 5),
    ))
    if sub.width < 6 or sub.height < 8 or sub.width > 160 or sub.height > 120:
        return ""
    padded = ImageOps.expand(sub, border=24, fill="white")
    padded = padded.resize((padded.width * 2, padded.height * 2), Image.BICUBIC)
    return pytesseract.image_to_string(
        padded, lang="eng", config="--psm 7 -c tessedit_char_whitelist=0123456789.()"
    ).strip()


def trim_image(img: Image.Image, pad: int = 14) -> Image.Image:
    gray = np.asarray(ImageOps.grayscale(img))
    mask = gray < 225
    ys = np.where(mask.sum(axis=1) >= 2)[0]
    xs = np.where(mask.sum(axis=0) >= 2)[0]
    if len(ys) == 0 or len(xs) == 0:
        return img
    x0 = max(0, int(xs[0]) - pad)
    y0 = max(0, int(ys[0]) - pad)
    x1 = min(img.width, int(xs[-1]) + 1 + pad)
    y1 = min(img.height, int(ys[-1]) + 1 + pad)
    return img.crop((x0, y0, x1, y1))


def stack_pieces(pieces: list[Image.Image]) -> Image.Image:
    cleaned = [trim_image(p, pad=10) for p in pieces]
    cleaned = [p for p in cleaned if p.width > 12 and p.height > 12]
    if not cleaned:
        return Image.new("RGB", (20, 20), "white")
    if len(cleaned) == 1:
        return cleaned[0]
    w = max(p.width for p in cleaned)
    gap = 12
    total_h = sum(p.height for p in cleaned) + gap * (len(cleaned) - 1)
    out = Image.new("RGB", (w, total_h), "white")
    y = 0
    for p in cleaned:
        out.paste(p, (0, y))
        y += p.height + gap
    return out


def select_monotonic_sequence(raw_markers: list[Marker], expected_n: int) -> list[Marker]:
    """
    Use weighted Longest Increasing Subsequence over QUESTION markers (considering
    alternate OCR numbers at the same position!) so a single misread like '4' instead
    of '1' doesn't discard '2, 3, 4'. Preserve DIRECTIONS markers in stream order.
    """
    q_entries: list[tuple[int, int, int]] = []  # (raw_idx, chosen_q, bonus)
    for idx, m in enumerate(raw_markers):
        if m.kind != "QUESTION":
            continue
        candidates = []
        if m.qnum is not None and 1 <= m.qnum <= expected_n:
            candidates.append((m.qnum, 2 if m.source == "line" else 1))
        for alt in m.alts:
            if 1 <= alt <= expected_n and all(c[0] != alt for c in candidates):
                candidates.append((alt, 1))
        for cq, bonus in candidates:
            q_entries.append((idx, cq, bonus))

    if not q_entries:
        return [m for m in raw_markers if m.kind == "DIRECTIONS"]

    m_len = len(q_entries)
    dp = [e[2] for e in q_entries]
    parent = [-1] * m_len
    for i in range(m_len):
        ri, qi, bi = q_entries[i]
        for j in range(i):
            rj, qj, _ = q_entries[j]
            if rj == ri or qj >= qi:
                continue
            # Prefer tight sequential steps and penalize unexplained jumps
            step = qi - qj
            step_score = 12 - min(10, (step - 1) * 2)
            cand_score = dp[j] + step_score + bi
            if cand_score > dp[i]:
                dp[i] = cand_score
                parent[i] = j

    best_i = max(range(m_len), key=lambda i: dp[i])
    chosen_by_idx: dict[int, int] = {}
    cur = best_i
    while cur != -1:
        ri, qi, _ = q_entries[cur]
        chosen_by_idx[ri] = qi
        cur = parent[cur]

    out: list[Marker] = []
    for idx, m in enumerate(raw_markers):
        if m.kind == "DIRECTIONS":
            out.append(m)
        elif idx in chosen_by_idx:
            chosen_q = chosen_by_idx[idx]
            if m.qnum != chosen_q:
                m.qnum = chosen_q
                m.flags.append("disambiguated_by_sequence")
            out.append(m)
    return out


def find_verbal_gap_starts(
    lines: list[OcrLine], tl: int, cw: int, lo: int, hi: int,
    dir_ys: list[int],
) -> list[int]:
    """
    Find missed question-start y positions in a text-rich gap using:
    1) OCR-misread question starts with dot/colon (e.g. '47.', '2.', 'i4.', '1).')
    2) Left-margin stem lines immediately following a '(3)...' / '(4)...' option line.
    """
    explicit_cands: list[int] = []
    opt_cands: list[int] = []
    saw_option = False
    for ln in lines:
        if ln.y0 < lo or ln.y0 >= hi:
            continue
        if any(abs(ln.y0 - dy) < 40 for dy in dir_ys):
            saw_option = False
            continue
        t = ln.text.strip()
        if not t:
            continue
        if re.search(r"\([34]\)|\b[34]\)", t):
            saw_option = True
            continue
        if re.match(r"^\(?[12]\)", t):
            continue
        near_left = ln.x0 <= max(cw * 0.25, tl + 105)
        if not near_left:
            continue
        if re.match(r"^(Directions?|Example|Solution|Ans\.?|Note|Hint)\b", t, re.I):
            continue
        if re.match(r"^[0-9iIl|]{1,2}\s*[\.:%\)](\s+|$)", t):
            explicit_cands.append(max(0, ln.y0 - 6))
            saw_option = False
        elif saw_option:
            opt_cands.append(max(0, ln.y0 - 6))
            saw_option = False

    chosen = explicit_cands if explicit_cands else opt_cands
    dedup: list[int] = []
    for y in sorted(chosen):
        if not dedup or y - dedup[-1] > 45:
            dedup.append(y)
    return dedup


def snap_markers_to_ink_blocks(
    accepted: list[Marker],
    page_cols: list[tuple[int, int, Image.Image, np.ndarray, list[OcrLine], list[tuple[int, int, int, str]]]],
) -> list[Marker]:
    """
    In Non-Verbal / diagram questions, the Q# sits vertically centered beside the figure box.
    Snap marker.y up to the top of its enclosing ink block (if no prior marker sits inside
    that block) so the top border of the diagram box is never clipped.
    """
    blocks_by_col: dict[int, list[tuple[int, int]]] = {}
    for idx, (_, _, _, c_gray, _, _) in enumerate(page_cols):
        blocks_by_col[idx] = find_ink_blocks(c_gray, min_gap=10)

    for i, m in enumerate(accepted):
        blks = blocks_by_col.get(m.col, [])
        prev_same_col_y = accepted[i - 1].y if (i > 0 and accepted[i - 1].col == m.col) else -1
        for by0, by1 in blks:
            if by0 - 12 <= m.y <= by1 and m.y - by0 <= 240:
                if by0 > prev_same_col_y + 10:
                    m.y = max(0, by0 - 6)
                break
    return accepted


def trim_trailing_directions(piece: Image.Image) -> Image.Image:
    """If the bottom of a question piece accidentally ends with a clipped 'Directions...' text band, trim it."""
    if piece.height < 200:
        return piece
    lines = ocr_column_lines(piece, psm=6) + ocr_column_lines(piece, psm=11)
    best_y = None
    for ln in lines:
        if ln.y0 > piece.height * 0.50 and (
            re.match(r"^[Dp]irecti?ons?\b", ln.text.strip(), re.I)
            or re.search(r"\b(?:for\s+)?Q\.?\s*\d+\s*(?:to|&|-)\s*(?:Q\.?\s*)?\d+\)?\s*:", ln.text, re.I)
            or re.search(r"cube is painted|all faces|smaller cubes|given below\s*:", ln.text, re.I)
        ):
            best_y = ln.y0 if best_y is None else min(best_y, ln.y0)
    if best_y is not None:
        return piece.crop((0, 0, piece.width, max(50, best_y - 8)))
    return piece


def fill_layout_gaps(
    accepted: list[Marker],
    page_cols: list[tuple[int, int, Image.Image, np.ndarray, list[OcrLine], list[tuple[int, int, int, str]]]],
    start_stream_idx: int,
    start_y: int,
    expected_n: int,
) -> list[Marker]:
    """
    For any missing question numbers between two accepted markers (or before Q1 / after last Q),
    inspect both OCR lines (after option rows / misread prefixes) and ink blocks inside that
    exact stream slice to recover missed question starts cleanly.
    """
    q_markers = [m for m in accepted if m.kind == "QUESTION"]
    present = {m.qnum for m in q_markers if m.qnum is not None}
    if len(present) == expected_n:
        return accepted

    spans: list[tuple[int, int, int, int, int, int]] = []
    if not q_markers:
        spans.append((0, start_stream_idx, start_y, expected_n + 1, len(page_cols) - 1, page_cols[-1][2].height))
    else:
        if q_markers[0].qnum and q_markers[0].qnum > 1:
            spans.append((0, start_stream_idx, start_y, q_markers[0].qnum, q_markers[0].col, q_markers[0].y))
        for a, b in zip(q_markers, q_markers[1:]):
            assert a.qnum is not None and b.qnum is not None
            if b.qnum - a.qnum > 1:
                spans.append((a.qnum, a.col, a.y + 40, b.qnum, b.col, b.y))
        last = q_markers[-1]
        if last.qnum and last.qnum < expected_n:
            spans.append((last.qnum, last.col, last.y + 40, expected_n + 1, len(page_cols) - 1, page_cols[-1][2].height))

    added: list[Marker] = []
    dir_markers = [m for m in accepted if m.kind == "DIRECTIONS"]

    for prev_q, sc0, sy0, next_q, sc1, sy1 in spans:
        need = next_q - prev_q - 1
        if need <= 0:
            continue

        # Strategy 1: Verbal OCR-line gap starts (misread Q# or stem after options)
        verbal_cands: list[tuple[int, int]] = []
        for s_idx in range(sc0, sc1 + 1):
            _, _, c_img, _, lines, _ = page_cols[s_idx]
            lo = sy0 if s_idx == sc0 else 0
            hi = sy1 if s_idx == sc1 else c_img.height
            # Skip prev_q's own body/options right after sy0
            if prev_q > 0 and s_idx == sc0:
                lo = min(hi, lo + 90)
            if hi - lo < 60:
                continue
            tl = estimate_col_text_left(lines, c_img.width)
            dir_ys = [d.y for d in dir_markers if d.col == s_idx]
            for cy in find_verbal_gap_starts(lines, tl, c_img.width, lo, hi, dir_ys):
                verbal_cands.append((s_idx, cy))

        if len(verbal_cands) == need:
            for k, (u_col, u_y) in enumerate(verbal_cands, start=1):
                added.append(
                    Marker(
                        kind="QUESTION",
                        col=u_col,
                        y=u_y,
                        x=0,
                        page_idx=page_cols[u_col][0],
                        qnum=prev_q + k,
                        source="verbal_gap",
                        flags=["inferred_from_option_gap"],
                    )
                )
            continue

        # Strategy 2: Non-Verbal / Diagram ink-block grouping
        cand_units: list[tuple[int, int, int, str]] = []
        for s_idx in range(sc0, sc1 + 1):
            pdf_p, _, c_img, c_gray, _, _ = page_cols[s_idx]
            lo = sy0 if s_idx == sc0 else 0
            hi = sy1 if s_idx == sc1 else c_img.height
            if hi - lo < 120:
                continue
            sub_gray = c_gray[lo:hi, :]
            blks = find_ink_blocks(sub_gray, min_gap=10)

            units: list[tuple[int, int, str]] = []
            prev_was_opt = True if prev_q == 0 else False
            for by0, by1 in blks:
                ay0, ay1 = lo + by0, lo + by1
                bh = ay1 - ay0
                if bh < 35:
                    continue
                if any(d.col == s_idx and abs(d.y - ay0) < 40 for d in dir_markers):
                    continue
                ocr_tl = probe_block_top_left_ocr(c_img, c_gray, ay0, ay1)
                is_opt = bool(re.match(r"^\(?[1-4]\)", ocr_tl)) or (
                    units and 130 <= bh <= 295 and not re.match(r"^\d{1,2}\.$", ocr_tl)
                )
                if not units and prev_q > 0 and s_idx == sc0:
                    if ay0 - (sy0 - 40) < 550 or is_opt:
                        prev_was_opt = is_opt
                        continue
                if is_opt and units:
                    prev_was_opt = True
                    continue
                if not is_opt and (prev_was_opt or bh >= 280 or re.match(r"^\d{1,2}\.?$", ocr_tl)):
                    units.append((ay0, bh, ocr_tl))
                    prev_was_opt = False

            for uy0, uh, uocr in units:
                cand_units.append((s_idx, uy0, uh, uocr))

        if len(cand_units) == need:
            for k, (u_col, u_y, _, u_ocr) in enumerate(cand_units, start=1):
                added.append(
                    Marker(
                        kind="QUESTION",
                        col=u_col,
                        y=max(0, u_y - 6),
                        x=0,
                        page_idx=page_cols[u_col][0],
                        qnum=prev_q + k,
                        text=u_ocr,
                        source="layout_gap",
                        flags=["inferred_from_layout_block"],
                    )
                )

    if not added:
        return accepted
    combined = accepted + added
    combined.sort(key=lambda m: (m.col, m.y))
    return combined


def crop_chapter(
    doc: fitz.Document,
    ch_num: int,
    ch_name: str,
    expected_n: int,
    p_start: int,
    p_end: int,
    start_hint: str,
    out_images: Path,
    out_dirs: Path,
) -> tuple[list[dict], list[dict]]:
    LOG.info("Chapter %02d: %s (pp.%d-%d, expected N=%d)", ch_num, ch_name, p_start, p_end, expected_n)

    page_cols: list[tuple[int, int, Image.Image, np.ndarray, list[OcrLine], list[tuple[int, int, int, str]]]] = []
    for pdf_p in range(p_start, p_end + 1):
        page_img = render_deskewed_page(doc[pdf_p - 1], DPI)
        gray = np.asarray(ImageOps.grayscale(page_img))
        x_left, x_right, y_top, y_bottom, split_x = find_content_bounds(gray)
        if pdf_p in (75, 135):
            y_top = max(y_top, int(page_img.height * 0.21))

        c0_img = page_img.crop((x_left, y_top, split_x - 2, y_bottom))
        c1_img = page_img.crop((split_x + 2, y_top, x_right, y_bottom))

        for col_idx, c_img in ((0, c0_img), (1, c1_img)):
            lines6 = ocr_column_lines(c_img, psm=6)
            lines11 = ocr_column_lines(c_img, psm=11)
            merged = list(lines6)
            for l11 in lines11:
                if not any(abs(l11.y0 - l6.y0) < 16 and abs(l11.x0 - l6.x0) < 40 for l6 in merged):
                    merged.append(l11)
            merged.sort(key=lambda ln: (ln.y0, ln.x0))
            text_left = estimate_col_text_left(merged, c_img.width)
            margin_nums = ocr_left_margin_numbers(c_img, text_left)
            # Always probe tall diagram blocks (>= 240px) regardless of text line count
            c_gray = np.asarray(ImageOps.grayscale(c_img))
            for by0, by1 in find_ink_blocks(c_gray, min_gap=10):
                if by1 - by0 >= 240:
                    tl_txt = probe_block_top_left_ocr(c_img, c_gray, by0, by1)
                    m_tl = re.match(r"^(\d{1,2})\.?$", tl_txt)
                    if m_tl:
                        qval = int(m_tl.group(1))
                        if 1 <= qval <= expected_n and not any(abs(my - by0) < 160 and mn == qval for my, _, mn, _ in margin_nums):
                            margin_nums.append((by0, max(25, text_left), qval, tl_txt if "." in tl_txt else f"{qval}."))
            margin_nums.sort()
            page_cols.append((pdf_p, col_idx, c_img, c_gray, merged, margin_nums))

    start_stream_idx = 0
    start_y = 0
    if start_hint == "EXERCISE":
        found_ex = False
        for idx, (pdf_p, _, c_img, _, lines, _) in enumerate(page_cols):
            if pdf_p != p_start:
                break
            for ln in lines:
                if is_exercise_line(ln):
                    start_stream_idx = idx
                    start_y = ln.y1 + 4
                    found_ex = True
                    break
            if found_ex:
                break
        if not found_ex:
            for idx, (pdf_p, _, c_img, _, lines, _) in enumerate(page_cols):
                if pdf_p != p_start:
                    break
                tl = estimate_col_text_left(lines, c_img.width)
                for ln in lines:
                    if is_directions_line(ln, tl, c_img.width) or parse_q_start_from_line(ln, tl, c_img.width) == 1:
                        start_stream_idx = idx
                        start_y = max(0, ln.y0 - 6)
                        found_ex = True
                        break
                if found_ex:
                    break

    raw_markers: list[Marker] = []
    for s_idx in range(start_stream_idx, len(page_cols)):
        pdf_p, _, c_img, c_gray, lines, margin_nums = page_cols[s_idx]
        min_y = start_y if s_idx == start_stream_idx else 0
        cw = c_img.width
        tl = estimate_col_text_left(lines, cw)

        col_markers: list[Marker] = []
        for ln in lines:
            if ln.y0 < min_y:
                continue
            if is_directions_line(ln, tl, cw):
                col_markers.append(
                    Marker(
                        kind="DIRECTIONS",
                        col=s_idx,
                        y=max(0, ln.y0 - 4),
                        x=ln.x0,
                        page_idx=pdf_p,
                        dir_range=parse_dir_range(ln.text),
                        text=ln.text,
                    )
                )
                continue
            qnum = parse_q_start_from_line(ln, tl, cw)
            if qnum is not None and 1 <= qnum <= expected_n:
                col_markers.append(
                    Marker(
                        kind="QUESTION",
                        col=s_idx,
                        y=max(0, ln.y0 - 6),
                        x=ln.x0,
                        page_idx=pdf_p,
                        qnum=qnum,
                        text=ln.text,
                        source="line",
                    )
                )

        # Merge margin_nums: require punctuation '.'/','/':' on margin-only numbers so stray '7' inside figures isn't promoted
        for my, mx, mnum, mtxt in margin_nums:
            if my < min_y or not (1 <= mnum <= expected_n):
                continue
            nearby = [m for m in col_markers if m.kind == "QUESTION" and abs(m.y - my) < 28]
            if nearby:
                if mnum != nearby[0].qnum and mnum not in nearby[0].alts:
                    nearby[0].alts.append(mnum)
            elif (any(ch in mtxt for ch in ".,:") or (mx >= 20 and abs(mx - tl) <= 40)) and not any(m.kind == "DIRECTIONS" and abs(m.y - my) < 28 for m in col_markers):
                col_markers.append(
                    Marker(
                        kind="QUESTION",
                        col=s_idx,
                        y=max(0, my - 6),
                        x=mx,
                        page_idx=pdf_p,
                        qnum=mnum,
                        text=mtxt,
                        source="margin",
                    )
                )
        col_markers.sort(key=lambda m: m.y)
        raw_markers.extend(col_markers)

    accepted = select_monotonic_sequence(raw_markers, expected_n)
    accepted = fill_layout_gaps(accepted, page_cols, start_stream_idx, start_y, expected_n)
    accepted = snap_markers_to_ink_blocks(accepted, page_cols)

    question_records: list[dict] = []
    dir_records: list[dict] = []
    seen_qnums: set[int] = set()

    for i, m in enumerate(accepted):
        nxt = accepted[i + 1] if i + 1 < len(accepted) else None
        end_col = nxt.col if nxt else len(page_cols) - 1
        end_y = nxt.y if nxt else page_cols[-1][2].height

        pieces: list[Image.Image] = []
        for s_idx in range(m.col, end_col + 1):
            c_img = page_cols[s_idx][2]
            y0 = m.y if s_idx == m.col else 0
            y1 = end_y if s_idx == end_col else c_img.height
            if y1 - y0 > 18:
                piece = c_img.crop((0, y0, c_img.width, y1))
                pg = np.asarray(ImageOps.grayscale(piece))
                if (pg < 210).sum() > 25:
                    pieces.append(piece)

        if m.kind != "DIRECTIONS" and pieces:
            pieces[-1] = trim_trailing_directions(pieces[-1])

        if m.kind == "DIRECTIONS":
            if not pieces:
                continue
            d_img = stack_pieces(pieces)
            dr = m.dir_range
            d_tag = f"Q{dr[0]}_Q{dr[1]}" if dr else f"p{m.page_idx}_i{i}"
            d_id = f"Ch{ch_num:02d}_dir_{d_tag}"
            d_path = out_dirs / f"{d_id}.png"
            d_img.save(d_path, "PNG", optimize=True)
            dir_records.append({
                "id": d_id,
                "chapter": ch_num,
                "chapter_name": ch_name,
                "range": list(dr) if dr else None,
                "source_page": m.page_idx,
                "image": d_path.as_posix(),
                "text": m.text,
            })
            continue

        qnum = m.qnum
        assert qnum is not None
        if qnum in seen_qnums:
            continue
        seen_qnums.add(qnum)

        q_img = stack_pieces(pieces)
        qid = f"Ch{ch_num:02d}_Q{qnum:02d}"
        q_path = out_images / f"{qid}.png"
        q_img.save(q_path, "PNG", optimize=True)

        flags = list(m.flags)
        if q_img.height < 90 or q_img.width < 180:
            flags.append("unusually_small_crop")
        if q_img.height > 2200:
            flags.append("unusually_large_crop")

        linked_dir = None
        for d in reversed(dir_records):
            if d["range"] and d["range"][0] <= qnum <= d["range"][1]:
                linked_dir = d["id"]
                break

        question_records.append({
            "id": qid,
            "chapter": ch_num,
            "chapter_name": ch_name,
            "question_number": qnum,
            "source_pdf": "MAT X.pdf",
            "source_page": m.page_idx,
            "image": q_path.as_posix(),
            "directions_id": linked_dir,
            "options": {"A": "", "B": "", "C": "", "D": ""},
            "correct": "",
            "flags": sorted(set(flags)),
        })

    missing = sorted(set(range(1, expected_n + 1)) - seen_qnums)
    LOG.info(
        "Chapter %02d done: cropped %d / %d (missing: %s)",
        ch_num, len(question_records), expected_n, missing or "none"
    )
    return question_records, dir_records


def write_preview(questions: list[dict], directions: list[dict], stats: list[dict], out_path: Path):
    dir_map = {d["id"]: d for d in directions}
    shown_dirs: set[str] = set()

    nav_links = " | ".join(
        f'<a href="#ch{s["chapter"]:02d}">Ch{s["chapter"]:02d} ({s["cropped"]}/{s["expected"]})</a>'
        for s in stats
    )
    summary_rows = "".join(
        f'<tr><td>Ch {s["chapter"]:02d}: {html.escape(s["chapter_name"])}</td>'
        f'<td>{s["expected"]}</td><td>{s["cropped"]}</td>'
        f'<td class="{"ok" if not s["missing"] else "warn"}">{", ".join(map(str, s["missing"])) or "None"}</td></tr>'
        for s in stats
    )

    body_parts: list[str] = []
    cur_ch = None
    for q in questions:
        if q["chapter"] != cur_ch:
            cur_ch = q["chapter"]
            body_parts.append(
                f'<h2 id="ch{cur_ch:02d}">Chapter {cur_ch:02d}: {html.escape(q["chapter_name"])}</h2>'
            )
        did = q.get("directions_id")
        if did and did in dir_map and did not in shown_dirs:
            shown_dirs.add(did)
            d = dir_map[did]
            rel_d = Path(d["image"]).relative_to(out_path.parent).as_posix()
            body_parts.append(
                f'<div class="dir-box"><strong>Directions ({html.escape(did)}, p.{d["source_page"]})</strong><br>'
                f'<img src="{rel_d}" alt="{html.escape(did)}"></div>'
            )
        rel_q = Path(q["image"]).relative_to(out_path.parent).as_posix()
        flags = ", ".join(q.get("flags", [])) or "none"
        flag_cls = "flag-warn" if q.get("flags") else "flag-ok"
        body_parts.append(
            f'<article><h3>{html.escape(q["id"])} <small>(p.{q["source_page"]})</small></h3>'
            f'<p class="{flag_cls}">Flags: {html.escape(flags)}</p>'
            f'<img src="{rel_q}" alt="{html.escape(q["id"])}"></article>'
        )

    doc_html = f"""<!doctype html>
<html><head><meta charset="utf-8"><title>Class 10 Mental Ability - Crop Preview</title>
<style>
body{{font:14px Arial,sans-serif;margin:24px;background:#f4f6f8;color:#1f2937}}
h1,h2{{color:#111827}}
.nav{{background:#fff;padding:12px;border:1px solid #d1d5db;margin-bottom:18px;line-height:1.8}}
.nav a{{margin-right:8px;text-decoration:none;color:#2563eb}}
table{{border-collapse:collapse;background:#fff;margin-bottom:24px;width:100%;max-width:900px}}
th,td{{border:1px solid #d1d5db;padding:6px 10px;text-align:left}}
th{{background:#f3f4f6}}
.ok{{color:#059669;font-weight:bold}} .warn{{color:#dc2626;font-weight:bold}}
.dir-box{{background:#eff6ff;border:1px solid #93c5fd;padding:12px;margin:14px 0}}
article{{background:#fff;padding:14px;margin:12px 0;border:1px solid #e5e7eb}}
img{{max-width:100%;height:auto;border:1px solid #d1d5db;display:block;margin-top:6px}}
small{{color:#6b7280}} .flag-ok{{color:#059669}} .flag-warn{{color:#b45309;font-weight:bold}}
</style></head>
<body>
<h1>Class 10 Mental Ability — Chapter-Wise Crop Preview</h1>
<p>Total cropped: <strong>{len(questions)}</strong> / {sum(s["expected"] for s in stats)}</p>
<div class="nav">{nav_links}</div>
<table><tr><th>Chapter</th><th>Expected</th><th>Cropped</th><th>Missing</th></tr>{summary_rows}</table>
{''.join(body_parts)}
</body></html>"""
    out_path.write_text(doc_html, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pdf", default="mental_pdfs/MAT X.pdf")
    parser.add_argument("--output", default="output")
    parser.add_argument("--chapters", default="", help="Comma-separated chapter numbers, e.g. 1,8,20")
    parser.add_argument("--clean", action="store_true", help="Remove old output/images and output/directions first")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    pdf_path = Path(args.pdf)
    out_dir = Path(args.output)
    out_images = out_dir / "images"
    out_dirs = out_dir / "directions"

    if args.clean:
        if out_images.exists():
            shutil.rmtree(out_images)
        if out_dirs.exists():
            shutil.rmtree(out_dirs)
    out_images.mkdir(parents=True, exist_ok=True)
    out_dirs.mkdir(parents=True, exist_ok=True)

    selected = set(int(x) for x in args.chapters.split(",") if x.strip()) if args.chapters else None

    doc = fitz.open(pdf_path)
    all_questions: list[dict] = []
    all_directions: list[dict] = []
    stats: list[dict] = []

    for ch_num, ch_name, expected_n, p_start, p_end, hint in CHAPTERS:
        if selected and ch_num not in selected:
            continue
        q_recs, d_recs = crop_chapter(
            doc, ch_num, ch_name, expected_n, p_start, p_end, hint, out_images, out_dirs
        )
        all_questions.extend(q_recs)
        all_directions.extend(d_recs)
        got = {q["question_number"] for q in q_recs}
        missing = sorted(set(range(1, expected_n + 1)) - got)
        stats.append({
            "chapter": ch_num,
            "chapter_name": ch_name,
            "expected": expected_n,
            "cropped": len(q_recs),
            "missing": missing,
        })

    doc.close()

    payload = {
        "source_pdf": pdf_path.name,
        "total_expected": sum(s["expected"] for s in stats),
        "total_cropped": len(all_questions),
        "chapter_stats": stats,
        "directions": all_directions,
        "questions": all_questions,
    }
    (out_dir / "questions.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    write_preview(all_questions, all_directions, stats, out_dir / "preview.html")
    LOG.info("Finished: %d / %d questions cropped.", len(all_questions), payload["total_expected"])


if __name__ == "__main__":
    main()
