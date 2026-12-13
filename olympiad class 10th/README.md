# IOQM Book Question Cropper

## Files
- `crop_ioqm_questions.py`: local question cropper
- `requirements.txt`: Python dependencies

## Install
```bash
python -m venv .venv
# macOS/Linux
source .venv/bin/activate
# Windows PowerShell
.venv\\Scripts\\Activate.ps1
pip install -r requirements.txt
```

Tesseract OCR is only needed for scanned pages:
- macOS: `brew install tesseract`
- Ubuntu/Debian: `sudo apt-get install tesseract-ocr`
- Windows: install Tesseract and add it to PATH.

## Run
Place `IOQM Book_Final.pdf` in the same folder as the script:
```bash
python crop_ioqm_questions.py
```

Or provide another path:
```bash
python crop_ioqm_questions.py --input "books/IOQM Book_Final.pdf" --output "ioqm_output"
```

Regenerate images:
```bash
python crop_ioqm_questions.py --force
```

## Output
- `output/images/*.png`
- `output/questions.json`
- `output/preview.html`

## Important
The IOQM book includes chapter assignments, mock tests, PRMO papers and IOQM papers. Question numbering restarts in different sections, so generated IDs include section and PDF page to prevent overwrites.

The cropper uses text positions and a two-column heuristic, with OCR fallback for scanned pages. It flags suspicious crops. It is not a perfect mathematical-layout parser: inspect `preview.html`, particularly multi-page questions, diagrams, questions at the bottom of pages and pages where OCR was used.

The script does not fill answer options or correct answers. It preserves manually entered options, answers and solutions on reruns.
