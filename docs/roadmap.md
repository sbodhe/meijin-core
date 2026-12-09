# meijin-core Technical Roadmap & Spec (v0.1)

## 1. Architecture & Non-Negotiables
- **Runtime:** Python 3.12+, managed via `uv`. Linting via `ruff`, tests via `pytest`.
- **State & Storage:** Single local SQLite database at `.meijin/store.db` using `sqlite-vec` (vector search) and `FTS5` (full-text search). Zero external DBs or Docker containers.
- **Separation of Concerns:** Deterministic code handles schemas, SQLite CRUD, regex/cadence linting, and statistical attribution. LLMs are strictly isolated behind `src/meijin/llm/client.py`.
- **Source of Truth for Voice Rules:** `docs/legacy_spec.md` (extracted from `_legacy_ref/`).

---

## 2. Exact CLI & MCP Surface (v0.1)

### CLI Commands (`src/meijin/cli.py`, built with Typer)
- `meijin init` -> Initializes `.meijin/store.db` and writes default `voice_contract.yaml`.
- `meijin lint <draft_file> --contract voice_contract.yaml` -> Runs deterministic linter only (0 LLM calls). Exits with code 1 on violations.
- `meijin compile <source_file> --format [short_post|long_post|carousel|thread] --contract voice_contract.yaml` -> Runs Graph A, saves checkpoint to SQLite, outputs Markdown review artifact to `.meijin/drafts/<run_id>.md`.
- `meijin publish <run_id>` -> Marks draft published and runs Graph B (stance extraction + conflict resolution).
- `meijin sync-metrics <metrics.csv>` -> Runs Graph C (ingests CSV, computes `signal_score`, prints rolling lift table).
- `meijin eval --dataset evals/datasets/` -> Runs automated eval harness and outputs Markdown benchmark table.
- `meijin polish <draft_file> --contract voice_contract.yaml` -> Formats a draft into publication-ready Substack/editorial Markdown (section breaks `***`, conversational subheads, italicized key highlights) and validates against `VoiceContract` (v0.2).
- `meijin image <draft_file> --refs .meijin/sources/substack/images` -> Generates a style-matched editorial cover image from reference images via isolated Gemini image model in `src/meijin/llm/client.py` (v0.2).
- `meijin studio [--port 8420]` -> Starts the local FastAPI bridge serving Meijin Studio over `.meijin/store.db` and `voice_contract.yaml` (v0.3).

### MCP Server (`src/meijin/mcp_server.py`, built with FastMCP)
- `query_stances(topic: str, limit: int = 5) -> list[dict]`
- `get_voice_contract(path: str = "voice_contract.yaml") -> dict`
- `lint_draft(text: str, contract_path: str = "voice_contract.yaml") -> list[dict]`

---

## 3. Weekend-by-Weekend Execution Spec

### Weekend 1: Deterministic Core (Zero LLM Calls)
**Files to create:**
1. `pyproject.toml`: Dependencies (`pydantic>=2`, `typer`, `pyyaml`, `sqlite-vec`, `pymupdf`, `litellm`, `fastmcp`); dev dependencies (`pytest`, `ruff`).
2. `src/meijin/models/evidence.py`: `SourceArtifact` (`id`, `source_type`, `raw_content_hash`, `ingested_at`), `AtomicClaim` (`id`, `source_id`, `claim_text`, `exact_quote`, `char_offset`, `confidence`).
3. `src/meijin/models/voice.py`: `VoiceContract` (`version`, `avg_sentence_words`, `max_paragraph_lines`, `banned_patterns`, `banned_phrases`, `structural_rules`, `rubric_threshold`), `LintViolation` (`line_number`, `rule_id`, `matched_text`, `message`).
4. `src/meijin/models/telemetry.py`: `StructuralTags` (`hook_pattern`, `format`, `content_pillar`, `word_count`, `has_code_or_diagram`), `PostTelemetry` (`post_id`, `published_at`, `tags`, `impressions`, `saves`, `substantive_comments`, `profile_visits`, `signal_score`).
5. `src/meijin/storage/db.py`: SQLite connection manager + migrations creating:
   - `stances (id, topic_cluster, position_summary, embedding, status, first_published_at, last_referenced_at)`
   - `stance_edges (source_stance_id, target_stance_id, relation, post_id, created_at)`
   - `draft_runs (run_id, source_hash, status, draft_text, citations_json, critic_score, retry_count, token_cost_usd, created_at)`
   - `telemetry (post_id, published_at, tags_json, impressions, saves, substantive_comments, profile_visits, signal_score)`
6. `src/meijin/linters/voice_linter.py`: Pure Python checker enforcing `VoiceContract` rules (sentence word-count bounds, paragraph line count, regex `banned_patterns`, case-insensitive `banned_phrases`).
7. `voice_contract.yaml`: Populated from `docs/legacy_spec.md`.
8. `tests/test_linter.py` & `tests/test_db.py`: Unit tests covering all violation types and SQLite CRUD.

**Acceptance Criteria:**
- `uv run pytest` passes 100% with zero network/LLM calls.
- `uv run ruff check .` passes with 0 warnings.
- `uv run meijin init` and `uv run meijin lint` work from the terminal.

---

### Weekend 2: Graph A — Grounded Compilation Pipeline
**Files to create:**
1. `src/meijin/llm/client.py`: Thin wrapper over `litellm` supporting per-node model routing (`fast_model` vs `frontier_model`), structured Pydantic outputs, and cumulative token/cost tracking per run.
2. `src/meijin/ingest/parser.py`: Deterministic text extraction for `.md`, `.txt`, and `.pdf` (via `pymupdf`), returning raw text + SHA-256 hash.
3. `src/meijin/graphs/compile_graph.py`: Explicit async state machine with states:
   - `EXTRACT`: LLM extracts `list[AtomicClaim]` with verbatim `exact_quote` and `char_offset`.
   - `STANCE_CHECK`: Queries `stances` table (stubbed to return empty list until Week 3).
   - `DRAFT`: LLM generates target format using only `AtomicClaim[]` and `VoiceContract`.
   - `LINT`: Runs `voice_linter.py`. If `len(violations) > 0`, routes back to `DRAFT` with exact violation list.
   - `CRITIC_AND_VERIFY`: Two parallel LLM checks: (a) Voice rubric score `0.0-1.0` against `structural_rules`; (b) Grounding check ensuring every factual claim maps to an `AtomicClaim.id`.
   - `RETRY_GATE`: If linter failed, grounding failed, or `score < rubric_threshold`, increment `retry_count` and loop to `DRAFT`. Hard stop at `max_retries = 3`.
   - `CHECKPOINT`: Save final state to `draft_runs` and write review Markdown file (draft, inline citation map, critic score, retry log, total USD cost).
4. `tests/test_compile_graph.py`: Mocked LLM tests verifying retry capping at 3 and deterministic linter routing.

**Acceptance Criteria:**
- `uv run meijin compile sample_note.md --format short_post` produces a cited, lint-clean draft artifact in `.meijin/drafts/` with cost and retry metadata.

---

### Weekend 3: Stance Memory, Attribution Loop & MCP Server
**Files to create:**
1. `src/meijin/graphs/stance_graph.py` (Graph B):
   - Extracts 1-3 atomic stances from a published draft.
   - Generates embeddings and runs cosine similarity against `active` rows in `stances` via `sqlite-vec`.
   - If similarity > 0.85, calls conflict resolver to classify relation (`supports`, `refines`, `contradicts`). Writes to `stances` and `stance_edges`, marking superseded stances as `evolved`.
2. Wire `STANCE_CHECK` in `compile_graph.py` to query `stances` and inject repetition warnings (>0.88 similarity) or evolution hooks (contradictions) into `DRAFT`.
3. `src/meijin/graphs/attribution_graph.py` (Graph C):
   - Parses a standard CSV (`post_id, published_at, hook_pattern, format, content_pillar, impressions, saves, substantive_comments, profile_visits`).
   - Computes `signal_score = (saves * 3 + substantive_comments * 2 + profile_visits) / max(impressions, 1)`.
   - Groups by `hook_pattern` and `content_pillar` to print rolling lift over baseline.
4. `src/meijin/mcp_server.py`: Exposes `query_stances`, `get_voice_contract`, and `lint_draft` via `FastMCP`.
5. `tests/test_stance_graph.py` & `tests/test_attribution.py`.

**Acceptance Criteria:**
- Publishing two conflicting notes triggers an `evolved` status and a `contradicts` edge in SQLite.
- `meijin sync-metrics sample.csv` prints a clean lift table.
- MCP server connects and responds to tool calls inside Antigravity.

---

### Weekend 4: Eval Harness, CI & Public Ship
**Files to create:**
1. `evals/datasets/`: 10-12 messy real-world inputs (notes, PDF excerpts, article dumps) + 2 distinct `voice_contract.yaml` profiles.
2. `evals/graders.py` & `evals/run_evals.py`: Runs Graph A across all inputs and outputs a Markdown table:
   - Grounding Precision (%)
   - Deterministic Linter First-Pass Rate (%)
   - Final Pass Rate (%)
   - Avg Retries
   - Avg Cost per Artifact ($)
3. `.github/workflows/ci.yml`: Runs `uv run ruff check .` and `uv run pytest` on push/PR.
4. `README.md`: Architecture diagram, eval benchmark table, 60-second quickstart, and "Design Decisions & Trade-offs" section.

**Acceptance Criteria:**
- GitHub Actions CI is green.
- `v0.1.0` tagged and repository flipped to Public.

---

## 4. v0.2 & v0.3 Editorial, Media & Local Studio Layer (Monorepo)
- **v0.2 Editorial & Media CLI Utilities:**
  - `src/meijin/editor/formatter.py` (`meijin polish`): Deterministic Markdown editorial formatter (`***` breaks, conversational subheads, italicized key highlights) plus optional LLM-assisted polish gated by `voice_linter.py`.
  - `src/meijin/media/image_gen.py` (`meijin image`): Deterministic multi-palette / multi-archetype reference-guided editorial cover generator backed by `LLMClient.generate_image(...)`.
- **v0.3 Meijin Studio (Phase 1 — Local-First Monorepo UI):**
  - `src/meijin/api/server.py` (`meijin studio`): Thin local FastAPI bridge (`127.0.0.1:8420`) exposing live voice linting, `ideas` capture & voice-note transcription, draft editing/polishing, cover generation, stance memory, and attribution telemetry over `.meijin/store.db`.
  - `studio/`: Warm-parchment React + Vite + Tailwind local editorial UI (Capture Inbox + Voice Recorder, Live-Linted Editorial Studio + Substack HTML export, Cover Studio, and Stance & Telemetry browser).
- Unit tests in `tests/test_editor.py`, `tests/test_image_gen.py`, and `tests/test_api.py` (zero network/LLM calls).

---

## 5. Explicit Non-Goals
- No cloud multi-tenant SaaS hosting, Postgres, or Docker containers.
- No live LinkedIn/Substack OAuth scraping (RSS/CSV import only).
- No automated DM/outreach sending.
