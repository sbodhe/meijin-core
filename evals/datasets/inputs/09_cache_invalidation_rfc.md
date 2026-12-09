# RFC-014: Content-Addressed Source Hashing

Problem: re-running compilation on slightly edited notes produced duplicate source rows and ambiguous citation provenance.
Decision: hash normalized UTF-8 extracted text with SHA-256 (`raw_content_hash`) and derive deterministic `source_id = src-<sha256[:12]>`.
Impact:
- Identical inputs resolve to the exact same `source_hash` across `.md`, `.txt`, and `.pdf` pipelines.
- Explicit `max_chars = 40000` cap sets `truncated = True` instead of silently dropping tail pages.
- Zero external object store required; checkpoint rows in SQLite link every draft back to `source_hash`.
