# meijin-core

Deterministic-first Python engine and local editorial studio for grounded content compilation, voice contract enforcement, stance memory, RSS idea harvesting, and post-publication attribution.

All schemas, SQLite storage (`sqlite-vec` + `FTS5`), regex/cadence linting, RSS parsing, editorial formatting, and attribution math execute deterministically in pure Python. Every LLM, embedding, transcription, and image call is strictly isolated behind `src/meijin/llm/client.py`.

## Architecture

```mermaid
flowchart LR
    Src["Source (.md / .txt / .pdf)"] --> Parse["ingest/parser.py (SHA-256 + PyMuPDF)"]
    RSS["RSS / Atom Feeds"] --> Harvester["ingest/rss.py (FTS5 Stance Overlap)"]
    Parse --> Extract["Graph A: EXTRACT (fast_model)"]
    Extract --> StanceCheck["STANCE_CHECK (sqlite-vec)"]
    StanceCheck --> Draft["DRAFT (frontier_model)"]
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
    StudioAPI --> StudioUI["Meijin Studio UI (Inbox, Inspiration Radar, Live Editor, Cover Studio)"]
    Contract["voice_contract.yaml"] --> Lint
    Contract --> MCP
    Contract --> StudioAPI
```

## Eval Benchmark Table

Automated suite across 10 real-world inputs (`evals/datasets/inputs/`) and 2 distinct `VoiceContract` profiles (`evals/datasets/contracts/`) generated with `uv run meijin eval --dataset evals/datasets/ --mode mock`:

| Voice Profile | Cases | Grounding Precision (%) | Deterministic Linter First-Pass Rate (%) | Final Pass Rate (%) | Avg Retries | Avg Cost per Artifact ($) |
|---|---:|---:|---:|---:|---:|---:|
| analytical_engineer | 10 | 100.0% | 60.0% | 100.0% | 0.40 | $0.0050 |
| direct_operator | 10 | 100.0% | 60.0% | 100.0% | 0.40 | $0.0050 |

Verified live Gemini production runs (using `.env` with `GEMINI_API_KEY`):
- **Graph A live compile (`gemini-3.5-flash-lite` + `gemini-3.5-flash`):** 6/6 verbatim claims verified with exact character offsets (100% grounding precision), 0 deterministic lint violations, `critic_score = 0.85`, `retries = 0`, cost `$0.0236`.
- **Graph B live stance seeding (17 essays, 20,900+ words, `gemini-embedding-001` 3,072-dim):** 44 atomic stances extracted and embedded in `.meijin/store.db` for `$0.0766` total; cosine calibration at `0.80` surfaced 5 `refines` stance-evolution edges.

Run a live benchmark on your own API key anytime:

```bash
uv run meijin eval --dataset evals/datasets/ --mode live --limit 3
```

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

# 9. Launch Meijin Studio locally (Inbox, Inspiration Radar, Live Editor, Cover Studio, Stances)
uv run meijin studio
# Open http://127.0.0.1:8420 (Windows one-click launcher: ./start-studio.ps1)

# 10. Start the FastMCP stdio server (query_stances, get_voice_contract, lint_draft)
uv run python -m meijin.mcp_server
```

Verify locally with zero network or LLM calls:

```bash
uv run ruff check .
uv run pytest
```

## Design Decisions & Trade-offs

- **Local-first SQLite (`sqlite-vec` + `FTS5`) over Postgres/Docker:** Single-file storage at `.meijin/store.db` delivers sub-20ms hybrid lexical and vector retrieval with zero container overhead and trivial file-copy backups. Trade-off: single-writer locking makes this unsuitable for multi-tenant SaaS concurrency without swapping the storage backend later.
- **Deterministic pre-linting before LLM critics:** `voice_linter.py` catches em dashes (without breaking numeric en-dash ranges like `2024-2026`), banned buzzwords, contrastive pivots, `"nobody ..."` cliches, filler openers, paragraph overflow, and sentence cadence drift in under 1ms, bypassing LLM critics when deterministic rules fail. Trade-off: regex checks cannot judge rhetorical subtlety, which stays with the bounded LLM rubric critic.
- **Strict LLM isolation behind `src/meijin/llm/client.py`:** No other module imports `litellm` or calls external AI HTTP endpoints. Per-node model routing, `litellm.drop_params = True`, native structured `response_format`, transient retry handling, and cumulative USD tracking live in one mockable boundary.
- **Real production lessons engineered into the codebase:**
  - *Thinking-model token truncation:* Reasoning models share `max_tokens` between thinking tokens and JSON output; raising structured call budgets to `4096-8192` with native `response_format` prevented mid-string JSON truncation.
  - *Heading skew in cadence metrics:* Markdown `#` / `##` headings and `***` breaks initially pulled down average sentence word counts until excluded from `_extract_sentences`.
  - *Embedding threshold calibration:* High-dimensional `gemini-embedding-001` (3,072-dim) clusters semantically evolving essays around `0.80-0.84` cosine similarity rather than `0.85+`, making `similarity_threshold` configurable per embedding model.
  - *Safe section dividers:* Using `***` instead of `---` renders clean `<hr>` breaks in Substack without false-triggering the `--` em-dash lint rule.
- **CSV telemetry import over live OAuth scraping:** Importing a standard metrics CSV keeps attribution math (`signal_score = (saves * 3 + substantive_comments * 2 + profile_visits) / max(impressions, 1)`) reproducible and immune to breaking platform DOM changes.
- **Narrow 3-tool FastMCP surface:** Exposing only deterministic read and lint tools (`query_stances`, `get_voice_contract`, `lint_draft`) minimizes schema token overhead during IDE agent sessions while stateful generation stays behind explicit CLI/Studio actions.
