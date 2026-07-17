# PIPELINE.md — System Flow & Task Sequencing

Companion to `SPEC.md`. SPEC.md says *what* each piece is; this doc says *how
data moves through the system* and *in what order to build things* so that
Task 1 doesn't have to be redone when Task 2+ arrive.

---

## 1. End-to-end flow (all 7 tasks, for orientation)

```
data/ct200_manual.pdf ─┐  (mixed native + scanned pages)
                        │  [TASK 1: per-page route -> native extract OR OCR
                        │            -> heading detect -> tree build -> persist]
                        ▼
              DocumentVersion(v1) + Node tree (SQLite)
                        │
data/ct200_manual_v2.pdf│
       │  [TASK 1 pipeline, reused as-is] ──► DocumentVersion(v2) + Node tree
       │                                          │
       │                       [TASK 2: match v1 nodes <-> v2 nodes,
       │                        flag changed/unchanged/new]
       ▼                                          ▼
              [TASK 3: Browse API — list/get/search/diff-by-node]
                        │
                        ▼
        user picks node IDs ──► [TASK 4: Selection, version-pinned]
                        │
                        ▼
        [TASK 5: reconstruct text -> LLM -> 3-5 test cases]
                        │
                        ▼
        stored in storage/generations/, linked to
        (selection_id, node_id, content_hash_at_generation_time)
                        │
        ... time passes, doc re-ingested (back to top) ...
                        │
                        ▼
        [TASK 6: at retrieval, compare stored content_hash vs
         live Node.content_hash for same node_id -> stale or not]
                        │
                        ▼
        [TASK 7: Retrieval API — surfaces test cases + staleness flag,
         queryable by selection_id or node_id]
```

**The one thing every later task depends on from Task 1:** a `Node.id` that is
stable *within* a version and a `content_hash` computed identically every time
via `utils/hashing.py`. Get those two things right and Tasks 2–7 have a solid
floor to build on. Everything else in Task 1 (routes, exact JSON shape) can be
adjusted later without breaking downstream work.

---

## 2. Why this build order (not just "task 1, 2, 3..." blindly)

1. **Task 1 first, in total isolation.** No version-matching logic, no
   selection concept, no LLM code should leak into the parser. If Copilot (or
   any assistant) suggests adding a `matched_node_id` column to `Node` while
   doing Task 1, that's scope creep — push back. Task 2 will decide matching
   strategy with full information from both v1 and v2; deciding it mid-parser
   means guessing.
2. Task 2 (versioning/matching) can only be *designed* once Task 1's tree for
   BOTH `ct200_manual.md` and `ct200_manual_v2.md` actually exists and you can
   look at real diffs between them — not before.
3. Task 3 (browse/search/diff API) is mostly a thin read layer over Tasks 1+2.
4. Task 4 (selections) only needs `Node.id + DocumentVersion.id` pairs — it
   does not care how matching (Task 2) works internally, only that IDs are stable.
5. Task 5 (LLM generation) only needs Task 4's selection to resolve to text.
6. Task 6 (staleness) is a pure comparison: hash stored at generation time vs
   current hash for that `node_id`. This is *why* Task 1's `content_hash` must
   be deterministic and reused, never recomputed differently in different places.
7. Task 7 is just exposing Task 6's comparison over an API — last, deliberately.

---

## 3. A note for Task 2 (write this down now so future-you doesn't relitigate it)

Heading text alone (`path` field in `Node`) is **not safe** as a cross-version
identity key:
- Headings can be reworded between v1 and v2 (that's literally the "body
  changed" case, but a heading edit specifically breaks path-matching).
- Duplicate headings (see SPEC.md §4) mean path isn't even unique *within* one
  version, let alone stable across two.

Candidate strategies to evaluate when Task 2 starts (don't decide yet — this
is a placeholder so the option space is visible):
- Structural position (same path index under same parent) — breaks if sections
  are reordered or inserted.
- Content similarity/fuzzy match on `body_text` — handles reordering, breaks
  on heavily rewritten sections (may falsely call a rewrite "new").
- Hybrid: try exact `content_hash` match first (unchanged), then heading+level
  match within same parent (moved-or-edited), then flag anything left over as
  ambiguous rather than silently guessing.

Whatever is chosen must be justified in `DECISIONS.md`, including where it
breaks — the assignment explicitly asks for known failure modes, not a
strategy presented as bulletproof.

---

## 4. Git commit plan (so history reads as real incremental work)

Suggested granularity for Task 1 alone — each is a separate commit:
1. `task1: project scaffold, config, db setup (no logic yet)`
2. `task1: read manual, document irregularities found (DECISIONS.md)`
3. `task1: baseline parser, happy path only`
4. `task1: parser fix — duplicate headings + test`
5. `task1: parser fix — heading level skip + test`
6. `task1: parser fix — <whatever else you actually found> + test`
7. `task1: content_hash util`
8. `task1: SQLAlchemy models + ingestion service`
9. `task1: ingestion + browse endpoints`
10. `task1: API-level tests against real manual`

Don't squash these before pushing — the assignment says commit history is
reviewed, not just the final diff.

---

## 5. Handoff checklist before starting Task 2

Before writing any Task 2 code, confirm:
- [ ] `ct200_manual.md` AND `ct200_manual_v2.md` both ingest cleanly as
      separate `DocumentVersion` rows under the same `document_slug`.
- [ ] You've manually diffed the two files yourself (read them, or `diff` them)
      and have at least 3 concrete real examples of: an unchanged section, a
      body-text-edited section, and a genuinely new/removed section. Design
      Task 2 against these real examples, not hypotheticals.
