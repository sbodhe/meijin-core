"""Unit tests for Graph B stance memory, conflict resolution, and STANCE_CHECK wiring."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from meijin.graphs.compile_graph import run_compile_graph
from meijin.graphs.stance_graph import run_stance_graph
from meijin.ingest.parser import parse_source_file
from meijin.linters.voice_linter import default_voice_contract
from meijin.llm.client import LLMClient
from meijin.storage.db import Database


def _json_resp(payload: dict[str, Any], cost: float = 0.0005) -> dict[str, Any]:
    return {
        "choices": [{"message": {"content": json.dumps(payload)}}],
        "usage": {"prompt_tokens": 60, "completion_tokens": 30, "total_tokens": 90},
        "cost_usd": cost,
    }


def _embed_resp(vector: list[float]) -> dict[str, Any]:
    return {
        "data": [{"embedding": vector}],
        "usage": {"prompt_tokens": 12, "total_tokens": 12},
        "cost_usd": 0.0001,
    }


def test_publishing_conflicting_drafts_marks_prior_evolved_with_contradicts_edge(
    tmp_path: Path,
) -> None:
    db = Database(tmp_path / "store.db")
    db.migrate()

    db.save_draft_run(
        run_id="run-1",
        source_hash="hash-1",
        status="passed",
        draft_text="Prompt-only critics are sufficient for catching AI writing patterns.",
        citations=[],
    )
    db.save_draft_run(
        run_id="run-2",
        source_hash="hash-2",
        status="passed",
        draft_text="Deterministic regex linters must run before any LLM critic.",
        citations=[],
    )

    async def fake_completion(**kwargs: Any) -> dict[str, Any]:
        system = kwargs["messages"][0]["content"].lower()
        user = kwargs["messages"][1]["content"]
        if "extract 1-3 clear" in system:
            if "Prompt-only critics" in user:
                return _json_resp(
                    {
                        "stances": [
                            {
                                "topic_cluster": "voice-linting",
                                "position_summary": (
                                    "Prompt-only critics are sufficient to catch AI phrasing."
                                ),
                            }
                        ]
                    }
                )
            return _json_resp(
                {
                    "stances": [
                        {
                            "topic_cluster": "voice-linting",
                            "position_summary": (
                                "Deterministic Python linters must replace prompt-only checks."
                            ),
                        }
                    ]
                }
            )
        if "compare two author stances" in system:
            return _json_resp(
                {
                    "relation": "contradicts",
                    "rationale": "Shifts from prompt-only critics to deterministic Python linters.",
                }
            )
        raise AssertionError(f"Unexpected prompt: {system}")

    async def fake_embedding(**kwargs: Any) -> dict[str, Any]:
        # Near-identical unit vectors -> cosine similarity > 0.99 (> 0.85 threshold)
        text = kwargs["input"][0]
        if "Prompt-only" in text:
            return _embed_resp([1.0, 0.0, 0.0])
        return _embed_resp([0.99, 0.05, 0.0])

    client = LLMClient(completion_fn=fake_completion, embedding_fn=fake_embedding)

    first = asyncio.run(run_stance_graph(run_id="run-1", db=db, llm_client=client))
    assert len(first.stances_created) == 1
    assert first.edges_created == []
    assert first.evolved_stance_ids == []
    first_id = first.stances_created[0]

    second = asyncio.run(run_stance_graph(run_id="run-2", db=db, llm_client=client))
    assert len(second.stances_created) == 1
    assert second.evolved_stance_ids == [first_id]
    assert len(second.edges_created) == 1
    assert second.edges_created[0]["relation"] == "contradicts"
    assert second.edges_created[0]["target_stance_id"] == first_id

    prior_row = db.get_stance(first_id)
    assert prior_row is not None
    assert prior_row["status"] == "evolved"

    edges = db.list_stance_edges(stance_id=first_id)
    assert len(edges) == 1
    assert edges[0]["relation"] == "contradicts"
    assert edges[0]["post_id"] == "run-2"


def test_supporting_stance_keeps_prior_active(tmp_path: Path) -> None:
    db = Database(tmp_path / "store.db")
    db.migrate()

    db.upsert_stance(
        stance_id="st-existing",
        topic_cluster="local-storage",
        position_summary="Local SQLite removes Docker overhead for single-user tools.",
        embedding=[0.0, 1.0, 0.0],
        status="active",
    )
    db.save_draft_run(
        run_id="run-support",
        source_hash="hash-sup",
        status="passed",
        draft_text="SQLite with sqlite-vec runs cleanly without containers.",
        citations=[],
    )

    async def fake_completion(**kwargs: Any) -> dict[str, Any]:
        system = kwargs["messages"][0]["content"].lower()
        if "extract 1-3 clear" in system:
            return _json_resp(
                {
                    "stances": [
                        {
                            "topic_cluster": "local-storage",
                            "position_summary": (
                                "SQLite with sqlite-vec eliminates Docker for local workflows."
                            ),
                        }
                    ]
                }
            )
        return _json_resp({"relation": "supports", "rationale": "Reinforces local-first SQLite."})

    async def fake_embedding(**kwargs: Any) -> dict[str, Any]:
        return _embed_resp([0.05, 0.99, 0.0])

    client = LLMClient(completion_fn=fake_completion, embedding_fn=fake_embedding)
    res = asyncio.run(run_stance_graph(run_id="run-support", db=db, llm_client=client))
    assert res.evolved_stance_ids == []
    assert res.edges_created[0]["relation"] == "supports"
    prior = db.get_stance("st-existing")
    assert prior is not None
    assert prior["status"] == "active"


def test_compile_graph_stance_check_injects_repetition_and_evolution_hooks(
    tmp_path: Path,
) -> None:
    db = Database(tmp_path / "store.db")
    db.migrate()
    db.upsert_stance(
        stance_id="st-repeat",
        topic_cluster="storage",
        position_summary="SQLite eliminates Docker overhead for local tools.",
        embedding=[1.0, 0.0, 0.0],
        status="active",
    )
    db.upsert_stance(
        stance_id="st-contra",
        topic_cluster="storage",
        position_summary="External Postgres is mandatory for personal note indexes.",
        embedding=[0.96, 0.25, 0.0],
        status="active",
    )

    note = tmp_path / "note.md"
    note.write_text(
        "SQLite with sqlite-vec handled our entire personal note index in 12ms.\n",
        encoding="utf-8",
    )
    source = parse_source_file(note)
    draft_prompts: list[str] = []

    async def fake_completion(**kwargs: Any) -> dict[str, Any]:
        system = kwargs["messages"][0]["content"].lower()
        user = kwargs["messages"][1]["content"]
        if "extract verifiable atomic claims" in system:
            return _json_resp(
                {
                    "claims": [
                        {
                            "id": "clm-1",
                            "source_id": source.artifact.id,
                            "claim_text": "SQLite handled our personal note index in 12ms.",
                            "exact_quote": "handled our entire personal note index in 12ms",
                            "char_offset": 0,
                            "confidence": 0.98,
                        }
                    ]
                }
            )
        if "compare two author stances" in system:
            if "External Postgres" in user:
                return _json_resp(
                    {"relation": "contradicts", "rationale": "Moved away from external Postgres."}
                )
            return _json_resp({"relation": "supports", "rationale": "Same SQLite takeaway."})
        if "drafting publishable content" in system:
            draft_prompts.append(user)
            return _json_resp(
                {
                    "draft_text": (
                        "I previously argued that external Postgres was required for note search.\n"
                        "Testing SQLite with sqlite-vec changed my mind after queries hit 12ms.\n"
                    ),
                    "citations": [{"claim_id": "clm-1", "excerpt": "queries ran in 12ms"}],
                }
            )
        if "voice rubric critic" in system:
            return _json_resp({"score": 0.93, "feedback": []})
        return _json_resp({"passed": True, "cited_claim_ids": ["clm-1"], "ungrounded_claims": []})

    async def fake_embedding(**kwargs: Any) -> dict[str, Any]:
        return _embed_resp([0.995, 0.08, 0.0])

    client = LLMClient(completion_fn=fake_completion, embedding_fn=fake_embedding)
    result = asyncio.run(
        run_compile_graph(
            source=source,
            contract=default_voice_contract(),
            target_format="short_post",
            db=db,
            llm_client=client,
            drafts_dir=tmp_path / "drafts",
        )
    )

    assert result.status == "passed"
    kinds = {h.kind for h in result.stance_hints}
    assert "repetition" in kinds
    assert "evolution_hook" in kinds
    assert "STANCE MEMORY GUIDANCE" in draft_prompts[0]
