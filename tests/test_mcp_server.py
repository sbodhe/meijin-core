"""Unit tests for the FastMCP server tools (0 LLM calls)."""

from __future__ import annotations

import asyncio
from pathlib import Path

from meijin.linters.voice_linter import write_default_voice_contract
from meijin.mcp_server import get_voice_contract, lint_draft, mcp, query_stances
from meijin.storage.db import Database


def test_mcp_server_registers_three_roadmap_tools() -> None:
    tools = asyncio.run(mcp.list_tools())
    names = {tool.name for tool in tools}
    assert {"query_stances", "get_voice_contract", "lint_draft"}.issubset(names)


def test_mcp_tools_execute_deterministically(tmp_path: Path) -> None:
    db_path = tmp_path / "store.db"
    db = Database(db_path)
    db.migrate()
    db.upsert_stance(
        stance_id="st-mcp-1",
        topic_cluster="sqlite-storage",
        position_summary="Local SQLite with FTS5 and sqlite-vec avoids Docker complexity.",
        embedding=[1.0, 0.0, 0.0],
        status="active",
    )

    hits = query_stances(topic="SQLite", limit=5, db_path=str(db_path))
    assert len(hits) == 1
    assert hits[0]["id"] == "st-mcp-1"
    assert "embedding" not in hits[0]

    contract_path = tmp_path / "voice_contract.yaml"
    write_default_voice_contract(contract_path)
    contract_dict = get_voice_contract(str(contract_path))
    assert contract_dict["version"] == "0.1"
    assert "leverage" in contract_dict["banned_phrases"]

    violations = lint_draft(
        "We leverage robust local tools — keeping latency low across every run.",
        contract_path=str(contract_path),
    )
    rule_ids = {item["rule_id"] for item in violations}
    assert "banned_phrase" in rule_ids
    assert "no_em_dash" in rule_ids
