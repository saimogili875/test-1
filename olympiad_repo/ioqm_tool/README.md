# IOQM Class 10 Olympiad Extraction & Upload Pipeline (`IOQM_2026_BOOK_01`)

Isolated parallel operation for **Class 10 -> Olympiad** (`Foundation - Class X`) using `IOQM Book_Final.pdf` (167 pages).

## Isolation Guarantees
- Runs on dedicated Git branch `feat/ioqm-olympiad-tools` (separate worktree `olympiad_repo/`).
- Uses isolated runtime paths in `F:\guhatech labs\adept eduverse\olympiad class 10th\`:
  - `ioqm_output/` (extracted questions, figures, validation reports, upload progress)
  - `logs/` (structured run logs)
  - `checkpoints/` (extraction/upload checkpoints & concurrency lock)
  - `.browser_profile_ioqm/` (dedicated Playwright Chrome/Edge profile)
- Never writes to or modifies Mental Ability (`mental tool/`, `ankit_reso/mental_tool/`, `output/`, `.browser_profile/`).
- Strictly asserts `Class 10` + `Olympiad` (and rejects `Mental Ability` / `Dropper`) before every save.

## Usage
```powershell
# 1. Extract questions, diagrams, and printed answer keys
& "..\mental tool\.venv\Scripts\python.exe" ioqm_tool\extract_ioqm_book.py

# 2. Validate extracted questions & run 3-layer duplicate detection
& "..\mental tool\.venv\Scripts\python.exe" ioqm_tool\validate_and_dedup.py

# 3. Run parallel + duplicate-detection tests
& "..\mental tool\.venv\Scripts\python.exe" -m unittest ioqm_tool\tests\test_parallel_and_dedup.py -v

# 4. Dry-run uploader (or probe live Class 10 -> Olympiad tree)
& "..\mental tool\.venv\Scripts\python.exe" ioqm_tool\upload_ioqm_questions.py --mode dry-run
```
