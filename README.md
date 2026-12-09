# meijin-core

Deterministic-first Python engine for grounded content compilation, voice contract enforcement, stance memory, and post-publication attribution.

All schemas, SQLite storage (`sqlite-vec` + `FTS5`), regex/cadence linting, and attribution math execute deterministically in pure Python. Every LLM and embedding call is strictly isolated behind `src/meijin/llm/client.py`.

## Architecture

```mermaid
flowchart LR
    Src["Source (.md / .txt / .pdf)"] --> Parse["ingest/parser.py (SHA-256 + PyMuPDF)"]
    Parse --> Extract["Graph A: EXTRACT (fast_model)"]
    Extract --> StanceCheck["STANCE_CHECK (sqlite-vec)"]
    StanceCheck --> Draft["DRAFT (frontier_model)"]
    Draft --> Lint["LINT (voice_linter.py, 0 LLM calls)"]
    Lint -->|"violations > 0"| Retry["RETRY_GATE (max_retries=3)"]
    Lint -->|"violations == 0"| Critic["CRITIC_AND_VERIFY (parallel)"]
    Critic --> Retry
    Retry -->|"retry < 3"| Draft
    Retry -->|"passed or cap hit"| Checkpoint["CHECKPOINT (.meijin/store.db + .meijin/drafts/)"]

    Checkpoint -->|"meijin publish"| GraphB["Graph B: stance_graph.py (extract + cosine > 0.85 conflict)"]
    GraphB --> DB[(".meijin/store.db (sqlite-vec + FTS5)")]
    StanceCheck --> DB

    CSV["metrics.csv"] -->|"meijin sync-metrics"| GraphC["Graph C: attribution_graph.py (signal_score + lift)"]
    GraphC --> DB

    DB --> MCP["FastMCP Server (query_stances, get_voice_contract, lint_draft)"]
    Contract["voice_contract.yaml"] --> Lint
    Contract --> MCP
```

## Eval Benchmark Table

Generated with `uv run meijin eval --dataset evals/datasets/ --mode mock` across 10 messy real-world inputs (`evals/datasets/inputs/`) and 2 distinct `VoiceContract` profiles (`evals/datasets/contracts/`). Run with `--mode live` once a provider API key (`ANTHROPIC_API_KEY` or `OPENAI_API_KEY`) is set in your environment to measure live model behavior.

| Voice Profile | Cases | Grounding Precision (%) | Deterministic Linter First-Pass Rate (%) | Final Pass Rate (%) | Avg Retries | Avg Cost per Artifact ($) |
|---|---:|---:|---:|---:|---:|---:|
| analytical_engineer | 10 | 100.0% | 60.0% | 100.0% | 0.40 | $0.0050 |
| direct_operator | 10 | 100.0% | 60.0% | 100.0% | 0.40 | $0.0050 |

## 60-Second Quickstart

Prerequisites: Python 3.12+ and `uv`.

```bash
# 1. Install dependencies
uv sync

# 2. Initialize local SQLite store (.meijin/store.db) and default voice_contract.yaml
uv run meijin init

# 3. Run deterministic voice linter (0 LLM calls; exits with code 1 on violations)
uv run meijin lint path/to/draft.md --contract voice_contract.yaml

# 4. Run Graph A grounded compilation (requires LLM API key in env, e.g. ANTHROPIC_API_KEY)
uv run meijin compile evals/datasets/inputs/01_sqlite_vec_migration.md --format short_post --contract voice_contract.yaml

# 5. Mark a compiled run published and update Graph B stance memory
uv run meijin publish <run_id>

# 6. Ingest post telemetry CSV and print rolling lift tables (0 LLM calls)
uv run meijin sync-metrics path/to/metrics.csv

# 7. Run automated eval harness (use --mode live for real API runs)
uv run meijin eval --dataset evals/datasets/ --mode mock

# 8. Start the FastMCP stdio server (exposes query_stances, get_voice_contract, lint_draft)
uv run python -m meijin.mcp_server
```

Verify locally with zero network or LLM calls:

```bash
uv run ruff check .
uv run pytest
```

## Design Decisions & Trade-offs

- **Local-first SQLite (`sqlite-vec` + `FTS5`) over Postgres/Docker:** Single-file storage at `.meijin/store.db` gives sub-20ms hybrid lexical and vector retrieval with zero container startup overhead and trivial file-copy backups. Trade-off: single-writer locking makes this unsuitable for high-concurrency multi-tenant SaaS backends without migrating storage later.
- **Deterministic pre-linting before LLM critics:** `voice_linter.py` catches em dashes, banned buzzwords, contrastive pivots, filler openers, paragraph overflow, and sentence cadence drift in under a millisecond and skips LLM critics when deterministic checks fail. Trade-off: regex rules can miss subtle rhetorical issues, which remain the job of the bounded LLM rubric critic.
- **Strict LLM isolation behind `src/meijin/llm/client.py`:** No other module imports `litellm`. Per-node tier routing (`fast_model` vs `frontier_model`), structured Pydantic decoding, and cumulative USD cost tracking live in one testable boundary. Trade-off: adding provider-specific features requires extending one wrapper instead of calling SDKs ad hoc.
- **Hard retry cap (`max_retries = 3`) with checkpointing:** Unbounded self-correction loops burn tokens and stall pipelines. Capping retries at 3 and checkpointing the artifact plus violation log ensures bounded spend and human-recoverable output.
- **CSV telemetry import over live OAuth scraping:** Importing a standard metrics CSV keeps attribution math (`signal_score = (saves * 3 + substantive_comments * 2 + profile_visits) / max(impressions, 1)`) reproducible and immune to breaking platform DOM or API changes. Trade-off: requires manual CSV export from LinkedIn or Substack.
- **Narrow 3-tool FastMCP surface:** Exposing only deterministic read and verification tools (`query_stances`, `get_voice_contract`, `lint_draft`) minimizes tool-schema token overhead and avoids stateful side effects during editor sessions.
