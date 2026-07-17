# CT200 QA System

A backend system for parsing, versioning, and generating QA test cases from a medical device technical manual.

Built as part of the **Tri9T AI Engineering Internship Assignment**, this project converts a structured technical document into a hierarchical knowledge tree, supports document versioning, tracks requirement changes across versions, and generates traceable QA test case ideas using an LLM.

---

## Features

### Task 1 — Document Ingestion & Structuring
- Parse CT200 technical manual into a hierarchical tree
- Support mixed native PDF text and OCR pages
- Preserve:
  - heading
  - level
  - body text
  - parent-child hierarchy
  - content hash
- Store document versions and nodes in SQLite

### Task 2 — Document Versioning
- Re-ingest updated manuals without overwriting previous versions
- Preserve version history
- Detect:
  - unchanged sections
  - modified sections
  - newly added sections
  - removed sections

### Task 3 — Browse API
- Browse document hierarchy
- Search headings and content
- Retrieve nodes by ID
- View lightweight version differences

### Task 4 — Selection API
- Create named selections of document nodes
- Version-pinned selections
- Stable references across document updates

### Task 5 — LLM Test Case Generation
- Generate QA test cases from selected document sections
- Structured JSON validation
- Retry strategy for malformed responses
- Persist generated outputs

### Task 6 — Staleness Detection
- Detect whether generated test cases are outdated
- Compare stored content hashes against latest document version

### Task 7 — Retrieval API
- Retrieve generated QA test cases
- Query by selection or node
- Display staleness information

---

# Tech Stack

| Component | Technology |
|------------|------------|
| Backend | FastAPI |
| Validation | Pydantic |
| ORM | SQLAlchemy |
| Database | SQLite |
| LLM Storage | JSON Store |
| PDF Parsing | pdfplumber |
| OCR | pytesseract |
| Image Rendering | pdf2image |
| Testing | pytest |
| Version Control | Git |

---

# Project Structure

```
app/
├── config.py
├── db.py
├── main.py
├── models/
├── parsing/
├── routers/
├── schemas/
├── services/
└── utils/

data/
storage/
tests/

README.md
SPEC.md
PIPELINE.md
DECISIONS.md
```

---

# Installation

## Clone

```bash
git clone <repository-url>
cd ct200-qa-system
```

## Create Virtual Environment

```bash
python -m venv .venv
```

Windows

```bash
.venv\Scripts\activate
```

Linux / macOS

```bash
source .venv/bin/activate
```

## Install Dependencies

```bash
pip install -r requirements.txt
```

---

# System Requirements

Install the following system tools.

### Tesseract OCR

Windows

https://github.com/UB-Mannheim/tesseract/wiki

Ubuntu

```bash
sudo apt install tesseract-ocr
```

---

### Poppler

Windows

https://github.com/oschwartz10612/poppler-windows/releases

Ubuntu

```bash
sudo apt install poppler-utils
```

---

# Environment Variables

Create a `.env` file.

```env
DATABASE_URL=sqlite:///./ct200.db

DATA_DIR=data

LLM_PROVIDER=gemini

LLM_API_KEY=YOUR_API_KEY
```

---

# Running the Application

```bash
uvicorn app.main:app --reload
```

Swagger UI

```
http://127.0.0.1:8000/docs
```

---

# Running Tests

```bash
pytest
```

Expected output

```
19 passed
```

---

# API Overview

## Documents

```
POST   /api/v1/documents/{slug}/ingest

GET    /api/v1/documents/{slug}/versions

GET    /api/v1/documents/{slug}/tree

GET    /api/v1/nodes/{node_id}
```

---

## Versioning

```
GET /api/v1/documents/{slug}/diff
```

---

## Selections

```
POST /api/v1/selections

GET /api/v1/selections/{id}
```

---

## Generations

```
POST /api/v1/generations

GET /api/v1/generations/{id}

GET /api/v1/generations/node/{node_id}
```

---

# Versioning Workflow

```
ct200_manual.pdf
        │
        ▼
 Version 1
        │
        ▼
ct200_manual_v2.pdf
        │
        ▼
 Version 2
        │
        ▼
Document Matching
        │
        ▼
Changed / Unchanged / New / Removed
```

---

# Architecture

```
PDF
 │
 ▼
PDF Extraction
 │
 ▼
Heading Detection
 │
 ▼
Tree Builder
 │
 ▼
SQLite
 │
 ├── Browse API
 ├── Versioning
 ├── Selections
 └── LLM Generation
          │
          ▼
 JSON Storage
```

---

# Engineering Decisions

Detailed implementation decisions, parser heuristics, version matching strategy, OCR routing, and known limitations are documented in:

- `DECISIONS.md`

---

# Testing

The project includes:

- Parser unit tests
- OCR routing tests
- Versioning tests
- API integration tests
- Selection and generation tests

Current Status

```
19 tests passing
```

---

# Future Improvements

- Semantic node matching using embeddings
- Improved diff visualization
- MongoDB generation storage
- Automatic regeneration of stale outputs
- Authentication
- Frontend dashboard

---

# Author

**Sivaani Janaswamy**

B.Tech Artificial Intelligence & Data Science

CMR Institute of Technology

GitHub: https://github.com/Sivaani-Janaswamy
