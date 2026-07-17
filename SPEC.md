# SPEC.md — CT-200 QA Traceability System

This is the single source of truth for architecture, data model, and conventions.
Any code (yours, mine, or Copilot's) must conform to this file. If a later task
needs to deviate from something here, update this file in the same commit —
don't let code and spec drift apart.

Scope of this doc: the FULL system (Tasks 1–7 from the assignment), but written
so that **Task 1 (Ingestion & Structuring) can be built and tested in complete
isolation** without guessing at what Tasks 2–7 need. Sections marked
`[FUTURE — do not implement yet]` exist only so Task 1's schema doesn't box us
into a corner later.

---

## 1. Tech Stack (pinned)

| Layer | Choice |
|---|---|
| Language | Python 3.11+ |
| API framework | FastAPI |
| Validation | Pydantic v2 |
| Relational DB | SQLite (via SQLAlchemy 2.0, ORM mode) |
| Doc/version store for LLM output | JSON-file store initially (`storage/generations/`), swappable for MongoDB later — see §7 |
| Migrations | Alembic (optional for Task 1; add once schema stabilizes) |
| Testing | pytest |
| PDF text extraction | `PyMuPDF` (`fitz`) — gives per-span font size/weight/position, which is what heading detection needs. `pdfplumber` used specifically for table extraction (better table detection than PyMuPDF). |
| OCR fallback | `pytesseract` + `pdf2image` (needs system `tesseract-ocr` + `poppler-utils` installed) — only invoked per-page when native extraction yields near-empty text (see §4) |
| Package/env mgmt | `venv` + `requirements.txt` (keep it boring) |

**System dependencies (not pip-installable, document in README):** `tesseract-ocr`,
`poppler-utils`. If these aren't available in your environment/CI, degrade
gracefully — see §4 "Mixed native+scanned handling."

No other libraries get added without a one-line justification in `DECISIONS.md`.

---

## 2. Project Structure (do not deviate without updating this file)

```
ct200-qa-system/
├── SPEC.md
├── PIPELINE.md
├── DECISIONS.md              # running log: every "I chose X over Y because Z"
├── README.md
├── requirements.txt
├── .env.example
├── .gitignore
├── data/
│   ├── ct200_manual.md
│   └── ct200_manual_v2.md
├── storage/
│   └── generations/          # NoSQL-ish JSON store, Task 5+ only
├── app/
│   ├── __init__.py
│   ├── main.py                # FastAPI app instantiation + router includes ONLY
│   ├── config.py              # Settings via pydantic-settings, reads .env
│   ├── db.py                  # engine, SessionLocal, Base, get_db dependency
│   ├── models/
│   │   ├── __init__.py
│   │   ├── document.py        # DocumentVersion, Node  (Task 1)
│   │   ├── selection.py        # [FUTURE] Task 4
│   │   └── generation.py       # [FUTURE] Task 5/6, or lives in storage/ instead
│   ├── schemas/                # Pydantic request/response models, mirrors models/
│   │   ├── __init__.py
│   │   └── document.py
│   ├── parsing/
│   │   ├── __init__.py
│   │   ├── pdf_extract.py      # low-level: PDF -> list of "blocks" (text+font+bbox+page), native + OCR
│   │   ├── heading_detect.py   # block list -> heading-level classification (font-size clustering etc.)
│   │   ├── tree_builder.py     # classified blocks -> Node tree (mirrors old markdown_tree.py's job)
│   │   ├── table_extract.py    # pdfplumber-based table extraction, invoked per-page when tables detected
│   │   └── irregularities.py   # named handlers/constants for each edge case found
│   ├── services/
│   │   ├── __init__.py
│   │   ├── ingestion.py        # orchestrates parse -> persist for a given file+version
│   │   ├── diffing.py          # [FUTURE] Task 2/3
│   │   ├── selection.py        # [FUTURE] Task 4
│   │   └── llm.py              # [FUTURE] Task 5
│   ├── routers/
│   │   ├── __init__.py
│   │   ├── documents.py        # Task 1/3 browse endpoints
│   │   ├── selections.py       # [FUTURE]
│   │   └── generations.py      # [FUTURE]
│   └── utils/
│       ├── __init__.py
│       └── hashing.py          # content_hash() single source of truth
└── tests/
    ├── __init__.py
    ├── fixtures/
    │   └── (small synthetic .md snippets for edge cases, NOT full manual)
    ├── test_parsing.py         # Task 1: the 3+ required irregularity tests live here
    └── test_ingestion_api.py   # Task 1: API-level tests
```

**Rule:** `app/main.py` never contains business logic — only app setup and
`include_router(...)` calls. Business logic lives in `services/`. Routers only
translate HTTP <-> service calls. This matters because Tasks 4–7 will each add
a router + service pair and must not need to touch Task 1's files.

---

## 3. Data Model — Task 1 scope

### `DocumentVersion`
| field | type | notes |
|---|---|---|
| id | int, PK | |
| document_slug | str | e.g. `"ct200_manual"` — groups versions of "the same doc" |
| version_number | int | 1, 2, 3... monotonic per `document_slug` |
| source_filename | str | e.g. `ct200_manual_v2.md` |
| ingested_at | datetime (UTC) | |
| raw_text | text | full original markdown, stored verbatim for audit |

Uniqueness: `(document_slug, version_number)` unique.

### `Node`
| field | type | notes |
|---|---|---|
| id | int, PK | globally unique, NOT reused across re-parses |
| document_version_id | int, FK -> DocumentVersion.id | a node belongs to exactly one version |
| parent_id | int, FK -> Node.id, nullable | null = top-level (H1/H2, see §4) |
| heading | str | verbatim heading text, trimmed |
| level | int | markdown heading level (1-6) |
| order_index | int | sibling order, 0-based, as it appears in source |
| body_text | text | text directly under this heading, EXCLUDING child sections' text |
| content_hash | str (sha256 hex) | hash of `(heading + level + body_text)` — see `utils/hashing.py`. Deliberately excludes children so a parent's hash doesn't change just because a child changed. |
| path | str | slash-joined heading trail for human debugging/logging only, e.g. `"Alarms/Overpressure/E3 Condition"`. **Never used as an identity key** — see PIPELINE.md §3 on why headings alone are unsafe for matching. |

**Node identity across re-parses of the SAME file**: a fresh `id` every ingestion.
Cross-version "is this the same logical node" matching is explicitly a Task 2
concern (`services/diffing.py`), NOT something Task 1's parser decides. Task 1's
job is only to produce a correct, faithful tree for one version. Keep these
concerns separate — resist the temptation to make the parser "version-aware."

### `[FUTURE] Selection`, `SelectionNode` — Task 4
Not implemented in Task 1. Only noted here so `Node.id` is understood to be
the thing a `Selection` will pin against (`node_id + document_version_id` pair,
per assignment's version-pinning requirement).

### `[FUTURE] Generation` — Task 5/6
Not a SQL table — lives in `storage/generations/` as JSON, keyed by generation
id, referencing `selection_id` and the exact `node_id + content_hash` pairs it
was built from (this is how staleness detection in Task 6 will work: compare
stored `content_hash` to the live `Node.content_hash` at retrieval time).

---

## 4. Parsing Rules (Task 1 core — read/view `data/ct200_manual.pdf` before coding this)

**Updated per assignment change:** source is now a PDF, and it is confirmed to
contain **both native (selectable) text pages and scanned/image pages** — you
do not get to assume one or the other, and you don't get to know in advance
which pages are which. The pipeline must detect this per-page and route
accordingly. This is a materially harder problem than markdown parsing —
budget for it honestly.

**Do not write the parser from assumptions. Open the actual PDF first** (view
it page by page — `view` tool renders PDF pages as images, or open in a PDF
viewer). Confirm with your own eyes which pages are native text vs scans
before writing detection logic. Then:

1. Note down, per page: native or scanned, and any structural oddity (same
   irregularity-hunting discipline as before — duplicate headings, weird
   nesting, tables, etc. — now compounded by extraction artifacts).
2. For each irregularity or extraction failure mode, decide the rule and write
   a unit test in `tests/test_parsing.py`.
3. Log everything in `DECISIONS.md` as you go.

### Stage 1 — Per-page routing (`pdf_extract.py`)
For each page:
- Attempt native extraction via PyMuPDF (`page.get_text("dict")`), which
  returns text spans with font size, font weight (bold flag), and bounding box.
- **Native/scanned decision rule:** if extracted text for the page is empty or
  below a length threshold (e.g. < ~20 characters after stripping whitespace)
  while the page clearly has visual content, treat it as scanned and route to
  OCR. Document the exact threshold chosen and why — this is a real heuristic
  with real failure modes (e.g. a page that's 95% a diagram with one native
  caption might false-positive as "scanned"). State this limitation explicitly
  in `DECISIONS.md` rather than pretending the heuristic is exact.
- Scanned pages: rasterize via `pdf2image`, run `pytesseract.image_to_data`
  (not just `image_to_string` — you need per-block bounding boxes and
  confidence scores, not just a flat text blob, to approximate heading
  detection on OCR'd pages).
- Output of this stage, regardless of path: a normalized list of `Block`
  objects — `{text, font_size, is_bold, page_number, bbox, source: "native"|"ocr", ocr_confidence: float|None}`.
  Everything downstream operates on `Block`, not on PyMuPDF or Tesseract types
  directly — this is what keeps `tree_builder.py` from needing to know which
  extraction path produced a given block.

### Stage 2 — Heading detection (`heading_detect.py`)
Unlike markdown, there is no explicit `#` marker — heading-ness must be
inferred:
- Compute the distribution of font sizes across all native blocks in the doc.
  Cluster into levels (largest few distinct sizes = H1/H2/etc.), body text =
  the most common/modal size.
- Bold + size-above-body is a strong heading signal even at borderline sizes.
- Numbered-heading patterns in the actual text (e.g. `"4.2 Error Codes"`,
  `"2.1.1.1 Battery Life Under Typical Use"`) are a second, independent signal
  — use the numbering depth (count of numeric segments) as a cross-check
  against the font-size-derived level, and flag (don't silently resolve)
  cases where the two signals disagree.
- **For OCR'd pages**, font size is unreliable/unavailable — fall back
  primarily to the numbering-pattern signal and relative text size from
  `image_to_data` bounding-box heights. State plainly in `DECISIONS.md` that
  heading detection on scanned pages is lower-confidence than on native pages,
  and consider surfacing `ocr_confidence` on affected `Node`s (extend the
  model with an optional field if you have time; not required for Task 1
  DoD, but flag it as a known gap if you skip it).

### Stage 3 — Tree building (`tree_builder.py`)
Same conceptual algorithm as before, now over `Block`s instead of markdown
lines: classified heading-blocks form nodes; parent = nearest preceding block
with a shallower level; everything between two heading-blocks is body_text.

### Irregularities actually present in this document (confirmed from the
provided manual text — verify these survive PDF/OCR extraction, and expect
extraction to introduce *new* ones on top of these):
- **Out-of-order section numbers**: `3.4 Auto Shutoff` appears in the source
  *before* `3.3 Result Display and Classification`. Decide: does tree order
  follow document/reading order (recommended — matches "as it appears in
  source") or numeric order? Pick one, write a test, document the choice.
- **Deep/irregular numbering depth**: `2.1.1.1 Battery Life Under Typical Use`
  is a 4-level-deep numbered heading nested under `2.1`, which itself has no
  intervening `2.1.1`. Don't assume numbering depth is contiguous.
- **A numbered list inside body text that looks like heading numbering**: the
  classification list under 3.3 (`1. Normal: ...`, `2. Elevated: ...` etc.)
  uses the exact same `N. Text` pattern as top-level section headings (`1.
  Device Overview`, `2. Physical and Electrical Specifications`). A
  numbering-pattern heuristic alone will misfire here — this is the clearest
  real example of why font-size/bold must be the primary signal and numbering
  only a cross-check, not the other way around.
- **A table that changes shape between v1 and v2** (§4.2 Error Codes): v1 has
  rows E1–E6, v2 has only E1–E5 (E6/Bluetooth-sync-failure row removed).
  Table extraction must handle a table node whose row-count itself changed —
  this is a Task 2 concern for diffing, but Task 1's table extraction needs to
  produce a structure that makes that diff possible (e.g. table body_text or
  structured rows, not one opaque blob).
- **A body-text attribution that reads as an error but is verbatim in the
  source**: §6.2 "Anthropic recommends professional recalibration..." — this
  is literal manual text, not something to "fix"; the parser must preserve it
  faithfully even though it looks like a mistake. (Don't let an LLM step or
  manual cleanup quietly correct source text — traceability requires
  preserving what the document actually says.)
- **Section 5 gains/loses a subsection between versions**: v1 has `5.3 Data
  Export`; v2 does not. A whole subtree removed, not just edited — make sure
  your tree builder and later diffing treat "subsection removed" distinctly
  from "subsection body edited."

### Hard requirement (unchanged)
If the pipeline hits a page/block it can't classify with confidence, it must
either (a) apply a documented fallback rule, or (b) flag the block/page
loudly (e.g. attach it under a synthetic `"UNCLASSIFIED — page N"` node rather
than dropping it) — never silently drop or mis-parent content. This matters
more, not less, with OCR in the mix, since OCR failure is silent by nature
(it just produces garbage text with no error) unless you explicitly check
`ocr_confidence` and act on low scores.

---

## 5. Hashing (`utils/hashing.py`)

```python
def content_hash(heading: str, level: int, body_text: str) -> str:
    # sha256 over a normalized, unambiguous concatenation
    # normalize: strip trailing whitespace per line, collapse >2 blank lines to 1
    ...
```
Single implementation, imported everywhere hashing is needed (ingestion +
future staleness check must use the exact same function — do not reimplement).

---

## 6. API Conventions (applies to Task 1's endpoints and all future ones)

- Base path: `/api/v1`
- All responses are Pydantic schemas from `app/schemas/`, never raw ORM objects.
- Errors: FastAPI `HTTPException` with a consistent JSON shape:
  `{"detail": str}` — no custom error envelope beyond FastAPI's default.
- Pagination: not required for Task 1 (data is small); if added later, use
  `?limit=&offset=` query params, never a body param on GET.
- IDs in URLs are always the internal integer PK, never headings/slugs.
- `document_slug` + optional `?version=` query param (default: latest) is how
  callers pick a document version — per assignment requirement in Task 3.

### Task 1 endpoints (minimum to prove ingestion works)
- `POST /api/v1/documents/{document_slug}/ingest` — body: `{"filename": "ct200_manual.md"}`
  or raw text; reads from `data/`, parses, persists as next `version_number`.
  Returns the created `DocumentVersion` + root node count.
- `GET /api/v1/documents/{document_slug}/versions` — list versions (id, number, ingested_at).
- `GET /api/v1/documents/{document_slug}/tree?version=` — full tree for that version
  (nested JSON, not flat list) — this satisfies "list top-level sections" from
  Task 3 early, which is fine, but full Task 3 (search/diff) is not required yet.
- `GET /api/v1/nodes/{node_id}` — single node with children + content_hash.

Keep Task 1's router (`documents.py`) to just these. Search, diff, selections,
generation endpoints get added in later routers/tasks, not bolted onto this one.

---

## 7. Config & Environment

`.env` (never committed; `.env.example` documented and committed):
```
DATABASE_URL=sqlite:///./ct200.db
LLM_PROVIDER=groq        # [FUTURE, Task 5]
LLM_API_KEY=              # [FUTURE, Task 5]
DATA_DIR=./data
```
`app/config.py` uses `pydantic-settings.BaseSettings` to load these. Nothing
reads `os.environ` directly outside `config.py`.

---

## 8. Conventions (apply from commit #1)

- Type hints on every function signature.
- `black` + `ruff` (or just `black` if time is short) — but be consistent, don't
  half-format the codebase.
- Commit messages: `task1: <what>`, `task2: <what>`, etc., so graders can map
  commits to assignment tasks. Small, real, incremental commits — not one
  giant commit at the end (the assignment explicitly checks this).
- No commented-out dead code committed.
- Every new SQLAlchemy model needs a matching Pydantic schema in the same PR/commit.

---

## 9. Task 1 — Definition of Done

- [ ] `data/ct200_manual.pdf` has been viewed page-by-page manually (not just
      fed to the extractor blind) — confirm which pages are native vs scanned.
- [ ] Pipeline (`pdf_extract.py` -> `heading_detect.py` -> `tree_builder.py`)
      builds a correct tree for the real file, across BOTH native and OCR'd pages.
- [ ] At least 3 unit tests in `tests/test_parsing.py`, each targeting a *specific*
      irregularity actually found in the real file (not hypothetical ones) —
      e.g. the out-of-order 3.4-before-3.3 case, the classification-list
      numbering collision, or a duplicate-heading case if one exists — each
      producing correct distinct node IDs with correct parents.
- [ ] At least one test exercises the native-vs-scanned routing decision
      (can be a synthetic fixture — a tiny image-only PDF page — rather than
      needing to slice the real manual).
- [ ] `content_hash` implemented and populated on every node.
- [ ] Ingestion persists `DocumentVersion` + `Node` rows via SQLAlchemy/SQLite.
- [ ] The 4 endpoints in §6 work end-to-end against the real file (manual curl
      or pytest + `TestClient`, either is fine for Task 1).
- [ ] Every irregularity found — including ones not in this doc's checklist —
      is written up in `DECISIONS.md` with: what it was, how it was found,
      and what rule was applied.

**Explicitly NOT part of Task 1** (do not build yet, even partially):
versioning/diffing (Task 2), search (Task 3), selections (Task 4), LLM calls
(Task 5), staleness (Task 6), retrieval-by-selection (Task 7). Building any of
these early risks locking in assumptions before their real requirements are
worked through — resist scope creep even if it feels efficient right now.
