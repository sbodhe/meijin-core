# meijin-core Technical Architecture

`meijin-core` is a deterministic-first, local-first editorial AI engine and workbench. Its core architectural thesis is simple: **use pure Python for everything checkable, isolate every probabilistic model call behind a single mockable boundary, and persist all memory in one portable SQLite file.**

---

## 1. Core Architectural Invariants

1. **Deterministic Gate Before LLM Critics:** Regex/lexicon rules (`banned_patterns`, `banned_phrases`), paragraph length limits, sentence cadence bounds, SHA-256 ingestion hashes, RSS parsing, and attribution lift math run in pure Python with zero network calls (`< 1 ms`). In Graph A, an LLM critic is never invoked until the draft passes `voice_linter.py`.
2. **Single LLM Isolation Boundary (`src/meijin/llm/client.py`):** No other module imports `litellm` or calls model APIs directly. `LLMClient` centralizes:
   - Per-node tier routing (`fast` vs. `frontier`),
   - Structured Pydantic schema enforcement (`response_format` + resilient JSON extraction),
   - Automatic failover across configured fallback models on transient `503` / `429` provider spikes,
   - Cumulative token and USD cost accounting per run (`RunCostTracker`),
   - Dependency-injected hooks (`completion_fn`, `embedding_fn`, `image_fn`, `transcribe_fn`) so the entire 88-test suite executes offline with zero network calls.
3. **Bounded Retries & Explicit Checkpointing:** All stateful compilation loops hard-cap at `max_retries = 3` and persist run state (`draft_runs`) plus a human-auditable Markdown artifact containing inline citation maps, retry logs, critic scores, and USD cost.
4. **Local-First Hybrid Storage (`.meijin/store.db`):** One SQLite database combining `FTS5` (fast lexical search with automatic insert/update/delete triggers) and `sqlite-vec` (float32 vector cosine similarity) avoids Docker, Postgres, and external vector stores while staying trivially portable.

---

## 2. Three-Graph Execution Model

| Graph | Module | Trigger | State Flow | Output |
|---|---|---|---|---|
| **Graph A** (Grounded Compile) | `src/meijin/graphs/compile_graph.py` | `meijin compile` | `EXTRACT -> STANCE_CHECK -> DRAFT -> LINT -> CRITIC_AND_VERIFY -> RETRY_GATE (<=3) -> CHECKPOINT` | Cited Markdown draft + `draft_runs` row |
| **Graph B** (Stance Memory) | `src/meijin/graphs/stance_graph.py` | `meijin publish` | Compute-then-commit: extract 1-3 beliefs -> embed -> hybrid recall (`cosine > 0.80` or shared `topic_cluster` token with `cosine >= 0.65`) -> classify `supports / refines / contradicts` -> atomic SQLite transaction marking superseded stances `evolved` | `stances` + `stance_edges` rows |
| **Graph C** (Attribution Loop) | `src/meijin/graphs/attribution_graph.py` | `meijin sync-metrics` | Parse CSV -> compute `signal_score = (saves*3 + substantive_comments*2 + profile_visits) / max(impressions, 1)` -> group rolling lift by `hook_pattern` and `content_pillar` | `telemetry` rows + Markdown lift table |

---

## 3. Editorial, Media & Local Studio Layer

- **Deterministic + LLM Editorial Utilities (`src/meijin/editor/`):**
  - `formatter.py` (`meijin polish`): Normalizes breaks to `***` (avoiding `--` em-dash false positives), splits dense paragraphs, and surfaces sparse italicized thesis lines.
  - `reviser.py` (`POST /api/revise`): Word/Google-Docs-style inline comment revision that edits only commented passages while preserving uncommented sections verbatim and re-running `voice_linter.py`.
  - `community_blurb.py`: Human-in-the-loop share blurb helper (deterministic 0-LLM template + optional voice-checked AI tailoring; never auto-posts or sends DMs).
- **Reference-Guided Cover Generation (`src/meijin/media/image_gen.py`):** Rotates across 5 publication palettes and 6 non-desk scene archetypes while anchoring style consistency against local reference covers.
- **Thin API & Narrow MCP Surfaces:**
  - `src/meijin/api/server.py` (`meijin studio`): Local FastAPI bridge serving the React/Vite/Tailwind UI in `studio/` on `127.0.0.1:8420`.
  - `src/meijin/mcp_server.py`: Deliberately narrow 3-tool FastMCP stdio server (`query_stances`, `get_voice_contract`, `lint_draft`) to minimize schema token bloat in IDE agent sessions.

---

## 4. Storage Schema (`.meijin/store.db`)

- `stances` + `stances_fts` (FTS5 virtual table synced via SQLite triggers) + `stance_edges`: Longitudinal belief graph and evolution edges (`supports`, `refines`, `contradicts`).
- `draft_runs`: Full compile provenance (`source_hash`, `status`, `citations_json`, `critic_score`, `retry_count`, `token_cost_usd`).
- `telemetry`: Post performance snapshots and computed `signal_score`.
- `ideas`, `feeds`, `communities`, `relationships`, `community_logs`: Local-first capture inbox, RSS inspiration radar, and human-in-the-loop community networking state.

---

## 5. Failure Modes & Mitigations

| Failure Mode | Observed Cause | Mitigation in Code |
|---|---|---|
| Truncated structured JSON | Reasoning/thinking models share `max_tokens` between internal thinking and output | Structured calls allocate `4096-16384` tokens, pass native `response_format`, use brace-balanced JSON extraction, and automatically fail over to the next candidate model on `json_invalid` truncation |
| Provider `503` / `429` spikes | Demand spikes or free-tier quota saturation on a single model endpoint | `LLMClient.complete_structured` fails over automatically across `frontier -> fast -> MEIJIN_FALLBACK_MODELS` |
| Partial failure during Graph B publish | Mid-flight LLM/embedding crash between SQLite writes leaves orphan stances and duplicate retries | Compute-then-commit: all extraction, embedding, and relation classification finish in memory first, then `db.commit_stance_publish(...)` commits stances, edges, `evolved` transitions, and `draft_runs.status = 'published'` in one atomic idempotent SQLite transaction |
| False cadence or lint alerts on Markdown syntax | `#` headings, `***` breaks, and `![cover](...)` image lines skew word averages | `_extract_sentences` and pattern/phrase checks explicitly exclude structural Markdown syntax |
| Windows `cp1252` file read errors | Smart quotes or em dashes in locally saved drafts | UTF-8-sig decoding with safe `cp1252` fallback across parser, linter, CLI, and API |
