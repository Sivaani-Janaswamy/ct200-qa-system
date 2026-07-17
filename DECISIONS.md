# DECISIONS

- Task 1 scaffold uses FastAPI, Pydantic v2, SQLAlchemy 2.0, SQLite, and pytest to match SPEC.md.
- The project structure is created first so later Task 1 work can fill in parsing, ingestion, and API behavior without reorganizing the repository.
- The 2.1 General Specifications table and the 4.2 Error Codes table were initially suspected to be image-based, but manual text selection/copy verification showed both are native/selectable text in the PDFs.
- Because both tables are native, Task 1's table extractor uses pdfplumber's `extract_tables()` only and keeps the structured JSON path for these tables without any OCR fallback.
- We initially expected the v1 4.2 error table to include E1-E6 based on an earlier draft of the manual text, investigated a suspected extraction bug when only E1-E5 appeared, and then confirmed via direct page render that the actual v1 PDF only contains E1-E5, while v2 adds E6 (Bluetooth sync failure). This is the reverse of what the earlier draft of the manual text suggested; thus, it was a stale assumption in the draft, not a parsing defect.
- `content_hash` lives in `app/utils/hashing.py` to match SPEC.md's project structure, and all ingestion code imports that single implementation instead of duplicating hashing logic elsewhere.
- OCR blocks now carry an `ocr_confidence` value, and image-only pages are routed to OCR when native text is below threshold and the page has visible image content. This keeps the mixed native/scanned pipeline aligned with SPEC.md's per-page routing requirement.
- Task 1 parsing tests were added under `tests/test_parsing.py` for the real manual's out-of-order sections, the classification-list numbering collision, the non-contiguous 2.1.1.1 nesting case, and a synthetic image-only OCR-routing page.
