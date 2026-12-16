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


def test_partial_llm_failure_leaves_zero_corrupted_stances_and_retry_is_idempotent(
    tmp_path: Path,
) -> None:
    db = Database(tmp_path / "store.db")
    db.migrate()
    db.upsert_stance(
        stance_id="st-base",
        topic_cluster="evals",
        position_summary="Manual spot checks are enough for LLM prompts.",
        embedding=[1.0, 0.0, 0.0],
        status="active",
    )
    db.save_draft_run(
        run_id="run-atomic",
        source_hash="hash-atomic",
        status="passed",
        draft_text="Automated deterministic graders must run before every model release.",
        citations=[],
    )

    fail_classify = True

    async def flaky_completion(**kwargs: Any) -> dict[str, Any]:
        system = kwargs["messages"][0]["content"].lower()
        if "extract 1-3 clear" in system:
            return _json_resp(
                {
                    "stances": [
                        {
                            "topic_cluster": "evals",
                            "position_summary": (
                                "Automated deterministic graders must replace manual spot checks."
                            ),
                        },
                        {
                            "topic_cluster": "cost-tracking",
                            "position_summary": "Track per-artifact USD cost on every eval run.",
                        },
                    ]
                }
            )
        if fail_classify:
            raise RuntimeError("Simulated mid-flight provider crash")
        return _json_resp(
            {"relation": "contradicts", "rationale": "Replaces manual spot checks."}
        )

    async def fake_embedding(**kwargs: Any) -> dict[str, Any]:
        text = kwargs["input"][0]
        if "graders" in text:
            return _embed_resp([0.99, 0.05, 0.0])
        return _embed_resp([0.0, 1.0, 0.0])

    client = LLMClient(completion_fn=flaky_completion, embedding_fn=fake_embedding)

    # First attempt crashes mid-flight during conflict classification
    try:
        asyncio.run(run_stance_graph(run_id="run-atomic", db=db, llm_client=client))
        raise AssertionError("Expected RuntimeError on mid-flight LLM failure")
    except RuntimeError:
        pass

    # Verify ZERO partial mutations leaked into SQLite
    assert len(db.list_stances()) == 1
    assert db.get_stance("st-base")["status"] == "active"
    assert db.list_stance_edges() == []
    assert db.get_draft_run("run-atomic")["status"] == "passed"

    # Now provider recovers -> atomic commit succeeds cleanly
    fail_classify = False
    ok = asyncio.run(run_stance_graph(run_id="run-atomic", db=db, llm_client=client))
    assert ok.already_published is False
    assert len(ok.stances_created) == 2
    assert ok.evolved_stance_ids == ["st-base"]
    assert db.get_stance("st-base")["status"] == "evolved"
    assert db.get_draft_run("run-atomic")["status"] == "published"

    # Re-running publish on the same run_id is strictly idempotent (0 duplicates)
    again = asyncio.run(run_stance_graph(run_id="run-atomic", db=db, llm_client=client))
    assert again.already_published is True
    assert again.stances_created == []
    assert len(db.list_stances()) == 3


def test_double_evolution_marks_both_earlier_stances_evolved(tmp_path: Path) -> None:
    db = Database(tmp_path / "store.db")
    db.migrate()
    for idx, text in enumerate(
        [
            "Use pure prompts for voice checking.",
            "Use regex linting plus LLM rubric checks.",
            "Use deterministic pre-linting, parallel grounding, and bounded retries.",
        ],
        start=1,
    ):
        db.save_draft_run(
            run_id=f"run-e{idx}",
            source_hash=f"h-{idx}",
            status="passed",
            draft_text=text,
            citations=[],
        )

    async def fake_completion(**kwargs: Any) -> dict[str, Any]:
        system = kwargs["messages"][0]["content"].lower()
        user = kwargs["messages"][1]["content"]
        if "extract 1-3 clear" in system:
            summary = user.split("PUBLISHED DRAFT:\n")[1].split("\n\n")[0].strip()
            return _json_resp(
                {"stances": [{"topic_cluster": "voice-eval", "position_summary": summary}]}
            )
        return _json_resp({"relation": "refines", "rationale": "Sharpens prior stance."})

    async def fake_embedding(**kwargs: Any) -> dict[str, Any]:
        return _embed_resp([0.99, 0.1, 0.0])

    client = LLMClient(completion_fn=fake_completion, embedding_fn=fake_embedding)
    r1 = asyncio.run(run_stance_graph(run_id="run-e1", db=db, llm_client=client))
    r2 = asyncio.run(run_stance_graph(run_id="run-e2", db=db, llm_client=client))
    r3 = asyncio.run(run_stance_graph(run_id="run-e3", db=db, llm_client=client))

    s1, s2, s3 = r1.stances_created[0], r2.stances_created[0], r3.stances_created[0]
    assert db.get_stance(s1)["status"] == "evolved"
    assert db.get_stance(s2)["status"] == "evolved"
    assert db.get_stance(s3)["status"] == "active"
    assert len(db.list_stance_edges()) == 2


def test_hybrid_topic_cluster_recall_catches_paradigm_shift_below_080(tmp_path: Path) -> None:
    """When vocabulary shifts on the same topic (cos ~0.72), hybrid recall still links evolution."""
    db = Database(tmp_path / "store.db")
    db.migrate()
    db.upsert_stance(
        stance_id="st-v1",
        topic_cluster="voice-enforcement",
        position_summary="Use a single frontier prompt with style examples to preserve voice.",
        embedding=[1.0, 0.0, 0.0],
        status="active",
    )
    db.save_draft_run(
        run_id="run-v2",
        source_hash="h-v2",
        status="passed",
        draft_text="Pair a regex voice linter with an LLM rubric critic.",
        citations=[],
    )

    async def fake_completion(**kwargs: Any) -> dict[str, Any]:
        system = kwargs["messages"][0]["content"].lower()
        if "extract 1-3 clear" in system:
            return _json_resp(
                {
                    "stances": [
                        {
                            "topic_cluster": "voice-enforcement",
                            "position_summary": "Pair a regex voice linter with an LLM critic.",
                        }
                    ]
                }
            )
        return _json_resp({"relation": "refines", "rationale": "Moves from prompts to linter."})

    async def fake_embedding(**kwargs: Any) -> dict[str, Any]:
        # Cosine similarity with [1.0, 0.0, 0.0] is ~0.72 (< 0.80, >= 0.65)
        return _embed_resp([0.72, 0.694, 0.0])

    client = LLMClient(completion_fn=fake_completion, embedding_fn=fake_embedding)
    res = asyncio.run(run_stance_graph(run_id="run-v2", db=db, llm_client=client))
    assert res.evolved_stance_ids == ["st-v1"]
    assert db.get_stance("st-v1")["status"] == "evolved"
