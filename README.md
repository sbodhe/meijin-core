# meijin-core

[![License: Apache-2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB.svg)](pyproject.toml)

Deterministic-first Python engine and local editorial studio for grounded content compilation, voice contract enforcement, longitudinal stance memory, RSS idea harvesting, and post-publication attribution.

All schemas, SQLite storage (`sqlite-vec` + `FTS5`), regex/cadence linting, RSS parsing, editorial formatting, and attribution math execute deterministically in pure Python. Every LLM, embedding, transcription, and image call is strictly isolated behind [`src/meijin/llm/client.py`](src/meijin/llm/client.py) with structured Pydantic outputs, cumulative USD tracking, and automatic failover on transient `503`/`429` spikes or truncated JSON responses.

For deep system invariants, schema details, and failure-mode mitigations, see [docs/architecture.md](docs/architecture.md).

## Meijin Studio in Action

*Editorial Studio: live zero-LLM Voice Gate (`0` violations, `13.2w` avg cadence), embedded reference-matched cover, pull-quote preview, and Word-style inline AI review comments.*

![Meijin Editorial Studio](docs/images/editorial_studio.png)

*Stance Graph & Attribution Observatory: rolling lift by hook pattern and content pillar paired with longitudinal `refines` Stance Evolution Edges extracted from published essays.*

![Meijin Stance Graph and Attribution Observatory](docs/images/stance_observatory.png)

## Architecture

```mermaid
flowchart LR
    Src["Source (.md / .txt / .pdf)"] --> Parse["ingest/parser.py (SHA-256 + PyMuPDF)"]
    RSS["RSS / Atom Feeds"] --> Harvester["ingest/rss.py (FTS5 Stance Overlap)"]
    Parse --> Extract["Graph A: EXTRACT (fast_model)"]
    Extract --> StanceCheck["STANCE_CHECK (sqlite-vec)"]
    StanceCheck --> Draft["DRAFT (frontier_model + failover)"]
    Draft --> Lint["LINT (voice_linter.py, 0 LLM calls)"]
    Lint -->|"violations > 0"| Retry["RETRY_GATE (max_retries=3)"]
    Lint -->|"violations == 0"| Critic["CRITIC_AND_VERIFY (parallel)"]
    Critic --> Retry
    Retry -->|"retry < 3"| Draft
    Retry -->|"passed or cap hit"| Checkpoint["CHECKPOINT (.meijin/store.db + .meijin/drafts/)"]

    Checkpoint -->|"meijin publish"| GraphB["Graph B: stance_graph.py (extract + cosine conflict)"]
    GraphB --> DB[(".meijin/store.db (sqlite-vec + FTS5)")]
    StanceCheck --> DB
    Harvester --> DB

    CSV["metrics.csv"] -->|"meijin sync-metrics"| GraphC["Graph C: attribution_graph.py (signal_score + lift)"]
    GraphC --> DB

    DB --> MCP["FastMCP Server (query_stances, get_voice_contract, lint_draft)"]
    DB --> StudioAPI["Local FastAPI Bridge (meijin studio)"]
    StudioAPI --> StudioUI["Meijin Studio UI (Inbox, Radar, Inline-Comment Editor, Covers, Community, Stances)"]
    Contract["voice_contract.yaml"] --> Lint
    Contract --> MCP
    Contract --> StudioAPI
```

## Eval Benchmark Table

### 1. Live Production Benchmark (Gemini 3+ Failover Chain, 10 Messy Real-World Inputs)
Executed end-to-end across all 10 messy inputs in [`evals/datasets/inputs/`](evals/datasets/inputs/) against [`analytical_engineer.yaml`](evals/datasets/contracts/analytical_engineer.yaml) (`gemini-3.5-flash` primary with automatic failover to `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`, and `gemini-3-flash-preview`):

| Voice Profile | Cases | Grounding Precision (%) | Deterministic Linter First-Pass Rate (%) | Final Pass Rate (%) | Avg Retries | Avg Cost per Artifact ($) |
|---|---:|---:|---:|---:|---:|---:|
| analytical_engineer (live) | 10 | 100.0% | 100.0% | 70.0% | 1.40 | $0.0353 |

**Key live evaluation observations:**
- **100.0% verbatim grounding precision** across all 10 messy inputs (every cited `AtomicClaim.exact_quote` matched the source text at verified character offsets).
- **100.0% deterministic Voice Gate first-pass compliance** (`0` em dashes, banned buzzwords, filler openers, or cadence violations on pass 1).
- **70.0% strict final pass rate (`1.40` avg retries, `$0.0353`/artifact):** The remaining 30% hit the hard `max_retries = 3` cap because the parallel LLM grounding/rubric verifier flagged subtle unsupported extrapolations rather than silently passing weak drafts, demonstrating bounded-cost failure containment.
- **Zero pipeline crashes across 10/10 runs:** Automatic failover in `LLMClient.complete_structured` transparently recovered from mid-run `503`/`429` spikes and thinking-model JSON truncations.
- **Live Graph B stance seeding (17 essays, 20,900+ words, `gemini-embedding-001` 3,072-dim):** 44 atomic stances extracted and embedded in `.meijin/store.db` for `$0.0766` total; cosine calibration at `0.80` surfaced 5 `refines` stance-evolution edges.

### 2. Deterministic CI Eval Suite (Mock Mode, 0 Network Calls)
Verified on every push across all 10 inputs x 2 `VoiceContract` profiles via `uv run meijin eval --dataset evals/datasets/ --mode mock` (injecting simulated first-pass lint failures on 40% of cases to exercise the retry state machine):

| Voice Profile | Cases | Grounding Precision (%) | Deterministic Linter First-Pass Rate (%) | Final Pass Rate (%) | Avg Retries | Avg Cost per Artifact ($) |
|---|---:|---:|---:|---:|---:|---:|
| analytical_engineer (mock) | 10 | 100.0% | 60.0% | 100.0% | 0.40 | $0.0050 |
| direct_operator (mock) | 10 | 100.0% | 60.0% | 100.0% | 0.40 | $0.0050 |

Run a live benchmark on your own API key anytime:

```bash
uv run meijin eval --dataset evals/datasets/ --mode live --limit 3
```

## Key Capabilities

- **Deterministic Voice Gate (`src/meijin/linters/voice_linter.py`):** Sub-millisecond checks for sentence cadence bounds, paragraph line limits, banned buzzwords, em dashes, contrastive pivots, filler openers, and AI cliches with zero LLM calls.
- **Grounded Compilation & Stance Memory (`compile_graph.py`, `stance_graph.py`):** Extracts verbatim `AtomicClaim` evidence with exact character offsets, caps retries at 3, and tracks how published positions evolve (`supports`, `refines`, `contradicts`) in SQLite `sqlite-vec` + `FTS5`.
- **Meijin Studio (`meijin studio` -> `http://127.0.0.1:8420`):**
  - **Editorial Studio:** Live zero-LLM voice linting, Word-style highlighted inline AI review comments (`src/meijin/editor/reviser.py`) with local version undo, pull-quote preview, cover embedding, and Substack-scaled HTML export.
  - **Capture Inbox & Inspiration Radar:** Voice-note transcription, RSS/Atom feed reader with live FTS5 stance-overlap alerts, and Kanban article bank.
  - **Cover Studio:** Reference-guided cover generation across 5 palettes and 6 non-desk scene archetypes with 1-click draft embedding, clipboard image copy, and download.
  - **Community & Relationship Hub:** Local-first tracker for recurring community share rituals, peer writer touchpoints, and voice-checked copy-paste blurbs (strictly manual, zero automated scraping or DM sending).
  - **Stances & Attribution Observatory:** Readable before/after Stance Evolution cards, FTS5 belief search, and rolling lift tables by hook pattern and content pillar.

## 60-Second Quickstart

Prerequisites: Python 3.12+, `uv`, and Node 20+ (only if rebuilding the optional local Studio UI).

```bash
# 1. Install Python dependencies
uv sync

# 2. Initialize local SQLite store (.meijin/store.db) and default voice_contract.yaml
uv run meijin init

# 3. Run deterministic voice linter (0 LLM calls; exits with code 1 on violations)
uv run meijin lint path/to/draft.md --contract voice_contract.yaml

# 4. Polish a draft into Substack-ready Markdown (*** breaks, headlines, sparse italics)
uv run meijin polish path/to/draft.md --contract voice_contract.yaml --deterministic

# 5. Run Graph A grounded compilation (copy .env.example to .env and add API key first)
uv run meijin compile evals/datasets/inputs/01_sqlite_vec_migration.md --format short_post --contract voice_contract.yaml

# 6. Mark a compiled run published and update Graph B stance memory
uv run meijin publish <run_id>

# 7. Ingest post telemetry CSV and print rolling lift tables (0 LLM calls)
uv run meijin sync-metrics path/to/metrics.csv

# 8. Generate a style-matched editorial cover across 5 palettes and 6 scene archetypes
uv run meijin image path/to/draft.md --palette indigo --archetype nautical_map

# 9. Launch Meijin Studio locally (http://127.0.0.1:8420)
uv run meijin studio

# 10. Start the FastMCP stdio server (query_stances, get_voice_contract, lint_draft)
uv run python -m meijin.mcp_server
```

Verify locally with zero network or LLM calls (79 unit tests across 16 test modules):

```bash
uv run ruff check .
uv run pytest
```

## Design Decisions & Trade-offs

- **Local-first SQLite (`sqlite-vec` + `FTS5`) over Postgres/Docker:** Single-file storage at `.meijin/store.db` delivers sub-20ms hybrid lexical and vector retrieval with zero container overhead and trivial file-copy backups. Trade-off: single-writer locking makes this unsuitable for multi-tenant SaaS concurrency without swapping the storage backend later.
- **Deterministic pre-linting before LLM critics:** `voice_linter.py` catches em dashes (without breaking numeric en-dash ranges like `2024-2026`), banned buzzwords, contrastive pivots, `"nobody ..."` cliches, filler openers, paragraph overflow, and sentence cadence drift in under 1ms, bypassing LLM critics when deterministic rules fail. Trade-off: regex checks cannot judge rhetorical subtlety, which stays with the bounded LLM rubric critic.
- **Strict LLM isolation behind `src/meijin/llm/client.py`:** No other module imports `litellm` or calls external AI HTTP endpoints. Per-node model routing, `litellm.drop_params = True`, native structured `response_format`, automatic failover across `MEIJIN_FALLBACK_MODELS` on transient `503`/`429` spikes or truncated JSON, and cumulative USD tracking live in one mockable boundary.
- **Real production lessons engineered into the codebase:**
  - *Thinking-model token truncation:* Reasoning models share `max_tokens` between thinking tokens and JSON output; raising structured call budgets to `4096-8192`, passing native `response_format`, and failing over cleanly on `json_invalid` truncation eliminated mid-string JSON crashes during live 10-case evals.
  - *Transient endpoint spikes:* Automatic failover across `frontier -> fast -> fallback` models prevents demand-spike `503` failures from interrupting live inline editorial revisions or batch evals.
  - *Structural Markdown skew in cadence metrics:* `#` headings, `***` breaks, and embedded `![cover](...)` image lines initially pulled down average sentence word counts until excluded from `_extract_sentences`.
  - *Embedding threshold calibration:* High-dimensional `gemini-embedding-001` (3,072-dim) clusters semantically evolving essays around `0.80-0.84` cosine similarity rather than `0.85+`, making `similarity_threshold` configurable per embedding model.
  - *Safe section dividers:* Using `***` instead of `---` renders clean `<hr>` breaks in Substack without false-triggering the `--` em-dash lint rule.
- **CSV telemetry import and manual community sharing over OAuth scraping:** Importing standard metrics CSVs and keeping community sharing strictly copy-paste human-in-the-loop keeps attribution math reproducible and fully compliant with platform terms.
- **Narrow 3-tool FastMCP surface:** Exposing only deterministic read and lint tools (`query_stances`, `get_voice_contract`, `lint_draft`) minimizes schema token overhead during IDE agent sessions while stateful generation stays behind explicit CLI/Studio actions.

## License

Licensed under the [Apache License 2.0](LICENSE).
