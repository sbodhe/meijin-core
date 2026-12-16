# Meijin (`meijin-core`)

[![License: Apache-2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB.svg)](pyproject.toml)

**An AI writing system that remembers what you believe, notices when you change your mind, and checks its work against your evidence.**

I built Meijin as both my daily editorial engine and an experimental platform for studying three core problems in applied AI:
1. **Voice preservation:** How do you keep an individual author's voice intact across hundreds of generations without prompt bloat?
2. **Verifiable grounding:** How do you ground generated claims in exact source evidence and catch numeric hallucinations, not just valid citation IDs?
3. **Longitudinal belief memory:** How should an AI system remember that a user's thinking has evolved over time while distinguishing real contradictions from context-dependent nuance?

Every checkable operation (schemas, SQLite `sqlite-vec` + `FTS5` storage, regex/cadence linting, numeric entailment, and attribution lift math) executes deterministically in pure Python. Every probabilistic model call (LLM completions, embeddings, transcription, and image generation) is strictly isolated behind [`src/meijin/llm/client.py`](src/meijin/llm/client.py) with structured Pydantic validation, cumulative USD cost tracking, and automatic failover on `503`/`429` spikes or truncated JSON.

For deep invariants, schema details, and failure-mode mitigations, see [docs/architecture.md](docs/architecture.md).

## Meijin Studio (Local-First Editorial OS)

![Meijin Editorial Studio with Live Voice Gate, Review Comments, and Embedded Cover](docs/images/editorial_studio.png)

![Meijin Stance Graph and Attribution Observatory](docs/images/stance_observatory.png)

## Architecture

```mermaid
flowchart LR
    Src["Source (.md / .txt / .pdf)"] --> Parse["ingest/parser.py (SHA-256 + PyMuPDF)"]
    Parse --> Extract["Graph A: EXTRACT (fast_model)"]
    Extract --> StanceCheck["STANCE_CHECK (sqlite-vec, unified 0.80 threshold)"]
    StanceCheck --> Draft["DRAFT (frontier_model + failover, 16k budget)"]
    Draft --> Lint["LINT (voice_linter.py, 0 LLM calls)"]
    Lint -->|"violations > 0"| Retry["RETRY_GATE (max_retries=3)"]
    Lint -->|"violations == 0"| Critic["CRITIC_AND_VERIFY (parallel rubric + grounding)"]
    Critic --> Retry
    Retry -->|"retry < 3"| Draft
    Retry -->|"passed or cap hit"| Checkpoint["CHECKPOINT (.meijin/store.db + .meijin/drafts/)"]

    Checkpoint -->|"meijin publish / Studio Mark Published"| GraphB["Graph B: stance_graph.py (compute-then-commit atomic tx)"]
    GraphB --> DB[(".meijin/store.db (sqlite-vec + FTS5)")]
    StanceCheck --> DB

    CSV["metrics.csv"] -->|"meijin sync-metrics"| GraphC["Graph C: attribution_graph.py (signal_score + lift)"]
    GraphC --> DB

    DB --> MCP["FastMCP Server (query_stances, get_voice_contract, lint_draft)"]
    DB --> StudioAPI["Local FastAPI Bridge (meijin studio)"]
    StudioAPI --> StudioUI["Meijin Studio React UI"]
    Contract["voice_contract.yaml"] --> Lint
    Contract --> MCP
    Contract --> StudioAPI
```

## Eval Benchmark Table

### 1. Graph B: Longitudinal Stance Memory Benchmark (Live Gemini 3+)
Human-labeled benchmark ([`evals/datasets/stance_benchmark.yaml`](evals/datasets/stance_benchmark.yaml)) testing `supports`, `refines`, `contradicts`, **context-scoped non-contradictions** (same topic in different operating contexts), and **double-evolution chains (`A -> B -> C`)** via `uv run meijin eval-stances --mode live`:

| Mode | Completed | Relation Accuracy (%) | Evolution Transition Accuracy (%) | Context-Scoped False Contradictions (%) | Double-Evolution Integrity (%) | Total Cost ($) |
|---|---:|---:|---:|---:|---:|---:|
| live (Gemini 3+) | 10/10 | 90.0% | 100.0% | 0.0% | 100.0% | $0.0040 |

**Empirical retrieval ablation caught by this benchmark:**
- *Pure vector recall (`cosine > 0.80` only):* `Double-Evolution Integrity` scored `0.0%` on `A -> B -> C` (`"single LLM prompt"` -> `"regex linter + critic"` -> `"deterministic pre-linting + parallel verifiers"`). Measuring exact `gemini-embedding-001` embeddings showed why: when an author's architecture shifts, vocabulary evolves too, dropping cosine similarity to `0.7248` and `0.7447`, while unconstrained extraction drifted cluster labels (`llm-prompting` vs. `voice-linting`).
- *Taxonomy-grounded hybrid recall (`cosine > 0.80` OR shared `topic_cluster` token with `cosine >= 0.65` + passing active cluster taxonomy to `extract_stances`):* `Double-Evolution Integrity` jumped from `0.0%` to `100.0%` while preserving `0.0%` false contradictions on context-scoped pairs.
- *Single nuanced miss (`90.0%` relation accuracy):* One conditional reversal (*"PR volume stops measuring AI ROI once output becomes cheap"*) was classified as `refines` rather than `contradicts`, while still triggering the correct `evolved` state transition (`100.0%` transition accuracy).
- *Production archive seeding (17 essays, 20,900+ words, `gemini-embedding-001` 3,072-dim):* 44 atomic stances extracted and embedded in `.meijin/store.db` for `$0.0766` total, surfacing 5 `refines` evolution edges.

### 2. Graph A: Grounded Compilation Benchmark (Live Gemini 3+ & 4-Metric Graders)
Executed live across 10 real-world messy inputs (`evals/datasets/inputs/`) against `analytical_engineer.yaml` (`rubric_threshold = 0.85`, `max_retries = 3`). Failed runs are isolated per case and counted honestly in the **End-to-End Pass** denominator (`5/10 = 50.0%`) alongside **Conditional Pass** among completed runs (`5/9 = 55.6%`):

| Voice Profile | Completed | Citation Validity (%) | 1st-Pass Lint (%) | End-to-End Pass (%) | Conditional Pass (%) | Avg Retries | Avg Cost ($) |
|---|---:|---:|---:|---:|---:|---:|---:|
| analytical_engineer (live Gemini 3+) | 9/10 | 100.0% | 90.0% (9/10) | 50.0% (5/10) | 55.6% (5/9) | 2.44 | $0.0084 |

**Honest failure analysis & fixes shipped:**
- **4-metric grounding separation ([`evals/graders.py`](evals/graders.py)):** Citation-ID presence alone cannot catch numeric hallucinations (`"10%"` -> `"100%"` while citing a valid quote). The grader now evaluates four separate metrics: **Citation Validity**, **Claim Entailment Accuracy** (deterministic quantitative token entailment + semantic verifier), **Factual Claim Coverage**, and **Unsupported Claim Rate**.
- **Bounded retries under strict rubric (`0.85`):** 4/9 completed cases passed citation validity and deterministic voice linting cleanly but remained below the `0.85` rubric bar; `RETRY_GATE` capped cleanly at 3 retries for `$0.0084`/artifact.
- **Thinking-model JSON truncation (`1/10` failed case):** `01_sqlite_vec_migration.md` truncated structured JSON under `max_tokens = 8192`. Fixed by raising `_draft_node` to `max_tokens = 16384` and adding automatic failover on `json_invalid` `ValidationError` in `LLMClient.complete_structured`.

### 3. Deterministic CI Regression Suite (Mock Mode, 0 Network Calls)
Generated with `uv run meijin eval --dataset evals/datasets/ --mode mock` (injecting 30% first-pass lint leaks to exercise the retry loop offline):

| Voice Profile | Completed | Citation Validity (%) | Claim Entailment (%) | Claim Coverage (%) | Unsupported Claim Rate (%) | 1st-Pass Lint (%) | End-to-End Pass (%) | Conditional Pass (%) | Avg Retries | Avg Cost ($) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| analytical_engineer | 10/10 | 100.0% | 100.0% | 50.0% | 0.0% | 60.0% | 100.0% | 100.0% | 0.40 | $0.0050 |
| direct_operator | 10/10 | 100.0% | 100.0% | 50.0% | 0.0% | 60.0% | 100.0% | 100.0% | 0.40 | $0.0050 |

Run live benchmarks anytime on your own API key (with incremental JSON persistence via `--output`):

```bash
uv run meijin eval --dataset evals/datasets/ --mode live --limit 3 --output .meijin/eval_live.json
uv run meijin eval-stances --mode live
```

## 60-Second Quickstart

Prerequisites: Python 3.12+, `uv`, and Node 20+ (to build the local Meijin Studio React UI).

```bash
# 1. Install Python dependencies and initialize .meijin/store.db + voice_contract.yaml
uv sync
uv run meijin init

# 2. Verify offline with zero network or LLM calls (88 unit tests across 17 test modules)
uv run ruff check .
uv run pytest

# 3. Run deterministic voice linter (0 LLM calls; exits with code 1 on violations)
uv run meijin lint evals/datasets/inputs/01_sqlite_vec_migration.md --contract voice_contract.yaml

# 4. Run offline eval suites (Graph A compilation + Graph B stance memory)
uv run meijin eval --dataset evals/datasets/ --mode mock
uv run meijin eval-stances --mode mock

# 5. Build the local Meijin Studio React UI and launch http://127.0.0.1:8420
cd studio && npm ci && npm run build && cd ..
uv run meijin studio
# (If launched before building studio/dist, `/` serves an onboarding guide + live FastAPI /docs)

# 6. Optional: Run live Graph A compilation & Graph B stance sync (copy .env.example to .env first)
uv run meijin compile evals/datasets/inputs/01_sqlite_vec_migration.md --format short_post --contract voice_contract.yaml
uv run meijin publish <run_id>
uv run meijin sync-metrics path/to/metrics.csv

# 7. Start the FastMCP stdio server (query_stances, get_voice_contract, lint_draft)
uv run python -m meijin.mcp_server
```

## Design Decisions & Trade-offs

- **Local-first SQLite (`sqlite-vec` + `FTS5`) over Postgres/Docker:** Single-file storage at `.meijin/store.db` delivers sub-20ms hybrid lexical and vector retrieval with zero container overhead and trivial backups. Trade-off: single-writer locking makes this unsuitable for multi-tenant SaaS concurrency without swapping the backend later.
- **Compute-then-commit atomic Graph B publishing:** All LLM extraction, embedding, and conflict classification calls finish in memory before `db.commit_stance_publish(...)` commits stances, edges, `evolved` transitions, and `draft_runs.status = 'published'` in a single idempotent SQLite transaction. A mid-flight provider failure leaves zero corrupted rows and retries never duplicate stances.
- **Unified stance similarity calibration (`0.80` vector + `0.65` hybrid topic-cluster recall):** A single `DEFAULT_CONFLICT_SIMILARITY = 0.80` constant in `stance_graph.py` is shared across Graph A `STANCE_CHECK`, CLI `meijin publish`, and Meijin Studio publish, eliminating threshold drift between compilation and publishing.
- **Deterministic pre-linting before LLM critics:** `voice_linter.py` catches em dashes (without breaking numeric ranges like `2024-2026`), banned buzzwords, contrastive pivots, `"nobody ..."` cliches, filler openers, paragraph overflow, and sentence cadence drift in under 1ms, bypassing LLM critics when deterministic rules fail.
- **Strict LLM isolation behind `src/meijin/llm/client.py`:** No other module imports `litellm` or calls model APIs directly. Tier routing, `litellm.drop_params = True`, native `response_format`, `16384`-token draft budgets, automatic failover on `503`/`429` or `json_invalid` truncation, and USD cost tracking live in one mockable boundary.
- **Narrow 3-tool FastMCP surface:** Exposing only deterministic read and lint tools (`query_stances`, `get_voice_contract`, `lint_draft`) minimizes schema token overhead during IDE agent sessions while stateful generation stays behind explicit CLI/Studio actions.

## Additional Local Studio Workflows

Beyond the core compilation, grounding, and stance-memory engine, Meijin Studio (`meijin studio`) bundles the daily editorial tools I use to run my own publication:
- **Editorial Studio:** Live zero-LLM voice linting, Word-style highlighted inline AI review comments (`src/meijin/editor/reviser.py`) with local version undo, pull-quote preview, Substack-scaled HTML copy, and 1-click **Mark Published** Graph B sync.
- **Capture Inbox & Inspiration Radar:** Local voice-note transcription, RSS/Atom feed reader with live FTS5 stance-overlap alerts, and a Kanban article bank.
- **Cover Studio:** Reference-guided cover generation across 5 palettes and 6 non-desk scene archetypes with 1-click draft embedding, clipboard image copy, and download.
- **Community & Relationship Hub:** Local-first tracker for recurring community share rituals, peer writer touchpoints, and audience-aware copy-paste blurbs (strictly manual, zero automated scraping or DM sending).

## License

Licensed under the [Apache License 2.0](LICENSE).
