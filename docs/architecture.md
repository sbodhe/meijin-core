# meijin-core Operating Rules

- **Source of Truth:** Always read `docs/roadmap.md` and `docs/legacy_spec.md` (once generated) before planning or writing code. Follow the exact file paths, schemas, CLI commands, and acceptance criteria in `docs/roadmap.md`.
- **Stack:** Python 3.12+, managed via `uv`. Use `pydantic>=2`, `typer`, `pyyaml`, `sqlite-vec`, `pymupdf`, `litellm`, `fastmcp`. Dev tools: `pytest`, `ruff`.
- **Storage:** Local-first SQLite at `.meijin/store.db` (`sqlite-vec` + `FTS5`). No Docker, Postgres, or external vector DBs.
- **Strict Separation:** Deterministic code handles schemas, SQLite CRUD, regex/cadence linting, and attribution math. LLMs are strictly isolated behind `src/meijin/llm/client.py`. Never use an LLM for checks deterministic code can do.
- **Legacy Reference:** `_legacy_ref/` is strictly read-only. Never modify files in `_legacy_ref/` or copy old web/UI boilerplate.
- **Self-Audit Gate:** Before finalizing any `/plan` or `/goal`, verify: (1) zero out-of-scope features from Section 4 of `docs/roadmap.md` were added, (2) every new module has unit tests in `tests/`, (3) `uv run pytest` and `uv run ruff check .` pass with 0 errors.
