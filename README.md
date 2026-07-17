# CT-200 QA Traceability System

Task 1 scaffold for the CT-200 QA traceability assignment.

## Setup

1. Create a virtual environment with Python 3.11+.
2. Install dependencies with `pip install -r requirements.txt`.
3. Copy `.env.example` to `.env` and adjust local paths if needed.

## External tools

The PDF pipeline depends on system packages that are not pip-installable:

- `tesseract-ocr`
- `poppler-utils`

These are documented here so later Task 1 parsing work can fail gracefully if they are missing.

## Runtime config

Configuration comes from `.env` via `app/config.py`.

- `DATABASE_URL`
- `DATA_DIR`
- `LLM_PROVIDER`
- `LLM_API_KEY`

Task 5/7 generation records are stored as JSON files under `storage/generations/`.
