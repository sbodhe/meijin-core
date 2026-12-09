"""FastMCP server exposing deterministic stance lookup, voice contract, and draft linting."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from fastmcp import FastMCP

from meijin.linters.voice_linter import DEFAULT_CONTRACT_PATH, lint_text, load_voice_contract
from meijin.storage.db import DEFAULT_DB_PATH, Database

mcp = FastMCP("meijin-core")

_FTS_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")


def _resolve_db_path(db_path: str | Path | None = None) -> Path:
    if db_path is not None:
        return Path(db_path)
    return Path(os.getenv("MEIJIN_DB_PATH", str(DEFAULT_DB_PATH)))


def _sanitize_stance_row(row: dict[str, Any]) -> dict[str, Any]:
    """Strip binary embedding blobs so stance records are cleanly JSON-serializable."""
    cleaned = dict(row)
    cleaned.pop("embedding", None)
    return cleaned


def query_stances(
    topic: str,
    limit: int = 5,
    db_path: str | None = None,
) -> list[dict[str, Any]]:
    """Query local SQLite stance memory by topic using FTS5 with substring fallback."""
    db = Database(_resolve_db_path(db_path))
    db.migrate()

    tokens = _FTS_TOKEN_RE.findall(topic)
    if tokens:
        fts_query = " OR ".join(tokens)
        matches = db.search_stances_fts(fts_query, limit=limit)
        if matches:
            return [_sanitize_stance_row(row) for row in matches]

    needle = topic.strip().lower()
    all_rows = db.list_stances()
    filtered = [
        _sanitize_stance_row(row)
        for row in all_rows
        if not needle
        or needle in str(row.get("topic_cluster", "")).lower()
        or needle in str(row.get("position_summary", "")).lower()
    ]
    return filtered[:limit]


def get_voice_contract(path: str = str(DEFAULT_CONTRACT_PATH)) -> dict[str, Any]:
    """Load and return the validated VoiceContract YAML as a JSON-compatible dictionary."""
    contract = load_voice_contract(Path(path))
    return contract.model_dump(mode="json")


def lint_draft(
    text: str,
    contract_path: str = str(DEFAULT_CONTRACT_PATH),
) -> list[dict[str, Any]]:
    """Run deterministic voice linter against draft text and return structured violations."""
    contract = load_voice_contract(Path(contract_path))
    violations = lint_text(text, contract)
    return [violation.model_dump(mode="json") for violation in violations]


mcp.tool(query_stances)
mcp.tool(get_voice_contract)
mcp.tool(lint_draft)


if __name__ == "__main__":
    mcp.run()
