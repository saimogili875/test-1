# Mental Ability PDF Question Cropper

## 1. Install system OCR

Tesseract is required for scanned PDFs.

- macOS: `brew install tesseract`
- Ubuntu/Debian: `sudo apt-get update && sudo apt-get install -y tesseract-ocr`
- Windows: install the Tesseract OCR application and add its install folder to PATH.

## 2. Set up Python

```bash
python -m venv .venv
# macOS/Linux
source .venv/bin/activate
# Windows PowerShell
.venv\\Scripts\\Activate.ps1

pip install -r requirements.txt
```

## 3. Add PDFs

Put PDFs in `mental_pdfs/`.

## 4. Run

```bash
python crop_questions.py
```

Optional:

```bash
python crop_questions.py --input mental_pdfs --output output --dpi 300
python crop_questions.py --force
```

## Output

- `output/images/<pdfname>_Q<number>.png`
- `output/questions.json`
- `output/preview.html`

Open `output/preview.html` in a browser and inspect every crop.

## Important behavior

- Existing PDFs listed in `processed_pdfs` are skipped on normal reruns.
- Existing `options`, `correct`, and custom JSON fields are preserved when records are merged.
- `--force` regenerates images, but it does not erase the manually filled options/correct values.
- The detector uses page text positions first and OCR only when a page appears to be scanned.
- Two-column detection and page-break continuation are heuristic. The script flags suspicious crop sizes, but visual review is required.
- Question numbering restarts are not automatically inferred as separate sections. If one PDF contains multiple chapters that restart at Q1, rename/split the PDF or manually adjust IDs after preview.
