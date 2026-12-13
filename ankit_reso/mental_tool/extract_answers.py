#!/usr/bin/env python3
"""
Extract and verify all 925 exercise answer keys (Chapters 1-27) from MAT X.pdf pp. 139-144.
Outputs output/answers.json.
"""
from __future__ import annotations

import json
from pathlib import Path
import re

import fitz
import numpy as np
from PIL import Image, ImageOps
import pytesseract

EXPECTED_COUNTS = {
    1: ("Number Series", 55),
    2: ("Alphabetical and Alphanumeric Series", 50),
    3: ("Analogy (Verbal)", 55),
    4: ("Classification (Verbal)", 40),
    5: ("Direction Test", 27),
    6: ("Coding-Decoding", 75),
    7: ("Blood Relation", 24),
    8: ("Venn Diagram", 50),
    9: ("Syllogism", 27),
    10: ("Mathematical Operations", 25),
    11: ("Ranking Test", 15),
    12: ("Number and Alphabet Test", 28),
    13: ("Analytical Reasoning", 80),
    14: ("Calendar, Clock and Time", 25),
    15: ("Miscellaneous (Verbal)", 40),
    16: ("Series (Non-Verbal)", 25),
    17: ("Analogy (Non-Verbal)", 24),
    18: ("Classification (Non-Verbal)", 40),
    19: ("Diagrammatic Puzzles", 15),
    20: ("Cubes and Dice", 25),
    21: ("Water Images", 30),
    22: ("Mirror Images", 30),
    23: ("Incomplete Figures", 30),
    24: ("Embedded Figures", 25),
    25: ("Transparent Paper Folding", 20),
    26: ("Paper Folding and Cutting", 20),
    27: ("Miscellaneous (Non-Verbal)", 25),
}

OPT_MAP = {"1": "A", "2": "B", "3": "C", "4": "D"}


def deskew_300(page: fitz.Page) -> Image.Image:
    pix = page.get_pixmap(matrix=fitz.Matrix(300 / 72.0, 300 / 72.0), alpha=False)
    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
    gray = np.asarray(ImageOps.grayscale(img))
    small = gray[::4, ::4]
    h, w = small.shape
    core = (small[int(h * 0.05) : int(h * 0.92), int(w * 0.05) : int(w * 0.95)] < 180).astype(np.float32)
    core_pil = Image.fromarray((core * 255).astype(np.uint8))
    best_a, best_s = 0.0, -1.0
    for a in np.arange(-4.0, 4.01, 0.25):
        rot = np.asarray(core_pil.rotate(float(a), resample=Image.BILINEAR, fillcolor=0))
        s = float(np.var(rot.sum(axis=1)))
        if s > best_s:
            best_s, best_a = s, float(a)
    if abs(best_a) >= 0.15:
        img = img.rotate(best_a, resample=Image.BICUBIC, fillcolor=(255, 255, 255))
    return img


def main():
    doc = fitz.open("mental_pdfs/MAT X.pdf")
    full_lines: list[str] = []
    for pdf_p in range(139, 145):
        img = deskew_300(doc[pdf_p - 1])
        # Crop out top header & bottom footer
        w, h = img.size
        body = img.crop((0, int(h * 0.065), w, int(h * 0.93)))
        txt = pytesseract.image_to_string(body, lang="eng", config="--psm 6")
        full_lines.extend(txt.splitlines())
    doc.close()

    chapters_ans: dict[int, dict[int, str]] = {}
    cur_ch: int | None = None
    for raw in full_lines:
        line = raw.strip()
        if not line:
            continue
        m_ch = re.search(r"Chapter\s+(\d{1,2})\b", line, re.I)
        if m_ch:
            cur_ch = int(m_ch.group(1))
            chapters_ans.setdefault(cur_ch, {})
            continue
        if cur_ch is None:
            continue
        # Parse pairs like "1. (4)", "14, (4)", "1. 2)"
        for m in re.finditer(r"(\d{1,2})\s*[\.,]?\s*\(?\s*([1-4])\s*\)", line):
            qn = int(m.group(1))
            ans = m.group(2)
            max_n = EXPECTED_COUNTS.get(cur_ch, ("", 99))[1]
            if 1 <= qn <= max_n:
                chapters_ans[cur_ch].setdefault(qn, ans)

    out: dict[str, dict] = {}
    total_found = 0
    for ch_num, (ch_name, exp_n) in EXPECTED_COUNTS.items():
        got = chapters_ans.get(ch_num, {})
        missing = sorted(set(range(1, exp_n + 1)) - set(got.keys()))
        total_found += len(got)
        out[str(ch_num)] = {
            "chapter": ch_num,
            "chapter_name": ch_name,
            "expected": exp_n,
            "found": len(got),
            "missing": missing,
            "answers": {str(k): {"num": int(got[k]), "letter": OPT_MAP[got[k]]} for k in sorted(got)},
        }
        print(f"Ch{ch_num:02d} ({ch_name:36s}): {len(got):2d}/{exp_n:2d} missing={missing}")

    Path("output").mkdir(exist_ok=True)
    Path("output/answers.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"Total extracted answers: {total_found} / 925")


if __name__ == "__main__":
    main()
