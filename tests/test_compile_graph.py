"""Mocked unit tests for Graph A compilation pipeline, linter routing, and retry capping."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from meijin.graphs.compile_graph import run_compile_graph, verify_extracted_claims
from meijin.ingest.parser import parse_source_file
from meijin.linters.voice_linter import default_voice_contract
from meijin.llm.client import LLMClient
from meijin.models.evidence import AtomicClaim
from meijin.storage.db import Database


def _make_response(payload: dict[str, Any], cost: float = 0.001) -> dict[str, Any]:
    return {
        "choices": [{"message": {"content": json.dumps(payload)}}],
        "usage": {"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150},
        "cost_usd": cost,
    }


def _create_source(tmp_path: Path) -> Path:
    src = tmp_path / "sample_note.md"
    src.write_text(
        "We moved our local index to SQLite with sqlite-vec in March 2026.\n"
        "Median query latency dropped from 180ms to 14ms with zero external containers.\n",
        encoding="utf-8",
    )
    return src


def _extract_payload(source_id: str) -> dict[str, Any]:
    return {
        "claims": [
            {
                "id": "clm-1",
                "source_id": source_id,
                "claim_text": (
                    "Moving to SQLite with sqlite-vec cut median latency from 180ms to 14ms."
                ),
                "exact_quote": "Median query latency dropped from 180ms to 14ms",
                "char_offset": 0,  # intentionally wrong to verify deterministic offset repair
                "confidence": 0.98,
            },
            {
                "id": "clm-hallucinated",
                "source_id": source_id,
                "claim_text": "Fabricated claim not in source.",
                "exact_quote": "This quote does not appear anywhere in the document.",
                "char_offset": 0,
                "confidence": 0.9,
            },
        ]
    }


def test_verify_extracted_claims_repairs_offset_and_drops_fabricated_quotes() -> None:
    text = "Prefix text. Median query latency dropped from 180ms to 14ms."
    claims = [
        AtomicClaim(
            id="clm-1",
            source_id="wrong",
            claim_text="Latency dropped",
            exact_quote="Median query latency dropped from 180ms to 14ms",
            char_offset=0,
            confidence=0.95,
        ),
        AtomicClaim(
            id="clm-fake",
            source_id="wrong",
            claim_text="Fake",
            exact_quote="Nonexistent sentence",
            char_offset=0,
            confidence=0.9,
        ),
    ]
    verified = verify_extracted_claims(claims, text, "src-real")
    assert len(verified) == 1
    assert verified[0].id == "clm-1"
    assert verified[0].source_id == "src-real"
    assert verified[0].char_offset == text.find("Median query latency dropped")


def test_compile_graph_deterministic_linter_routing_skips_critic_and_recovers(
    tmp_path: Path,
) -> None:
    source = parse_source_file(_create_source(tmp_path))
    contract = default_voice_contract()
    db = Database(tmp_path / "store.db")
    db.migrate()

    draft_prompts: list[str] = []
    critic_calls = 0

    clean_text = (
        "We moved our local index from remote services into SQLite with sqlite-vec this spring.\n"
        "Median query latency dropped from 180ms to 14ms with zero external containers running.\n"
    )
    bad_text = (
        "In today's market, we leverage sqlite-vec — cutting latency from 180ms to 14ms.\n"
    )

    async def fake_completion(**kwargs: Any) -> dict[str, Any]:
        nonlocal critic_calls
        system = kwargs["messages"][0]["content"]
        user = kwargs["messages"][1]["content"]

        if "extract verifiable atomic claims" in system.lower():
            return _make_response(_extract_payload(source.artifact.id), cost=0.001)
        if "drafting publishable content" in system.lower():
            draft_prompts.append(user)
            if len(draft_prompts) == 1:
                return _make_response(
                    {
                        "draft_text": bad_text,
                        "citations": [{"claim_id": "clm-1", "excerpt": "180ms to 14ms"}],
                    },
                    cost=0.003,
                )
            return _make_response(
                {
                    "draft_text": clean_text,
                    "citations": [{"claim_id": "clm-1", "excerpt": "dropped from 180ms to 14ms"}],
                },
                cost=0.003,
            )
        if "voice rubric critic" in system.lower():
            critic_calls += 1
            return _make_response({"score": 0.92, "feedback": []}, cost=0.0005)
        if "fact-grounding verifier" in system.lower():
            return _make_response(
                {"passed": True, "cited_claim_ids": ["clm-1"], "ungrounded_claims": []},
                cost=0.0005,
            )
        raise AssertionError(f"Unexpected prompt: {system}")

    client = LLMClient(completion_fn=fake_completion)
    result = asyncio.run(
        run_compile_graph(
            source=source,
            contract=contract,
            target_format="short_post",
            db=db,
            llm_client=client,
            drafts_dir=tmp_path / "drafts",
        )
    )

    assert result.status == "passed"
    assert result.retry_count == 1
    assert len(draft_prompts) == 2
    # Exact deterministic linter violations were injected into retry DRAFT prompt
    assert "no_em_dash" in draft_prompts[1]
    assert "banned_phrase" in draft_prompts[1]
    # Critic was skipped on attempt 1 (lint failed) and ran only once on attempt 2
    assert critic_calls == 1
    assert result.retry_log[0].outcome == "lint_failed"
    assert result.retry_log[0].critic_score is None
    assert result.retry_log[1].outcome == "passed"
    assert result.critic_score == 0.92
    # Fabricated claim was dropped deterministically during EXTRACT
    assert [c.id for c in result.claims] == ["clm-1"]

    # SQLite checkpoint and Markdown artifact persisted
    saved = db.get_draft_run(result.run_id)
    assert saved is not None
    assert saved["status"] == "passed"
    assert saved["retry_count"] == 1
    assert result.artifact_path.exists()
    md = result.artifact_path.read_text(encoding="utf-8")
    assert "## Inline Citation Map" in md
    assert "clm-1" in md
    assert "## Retry Log" in md


def test_compile_graph_caps_retries_at_three_on_persistent_lint_failure(tmp_path: Path) -> None:
    source = parse_source_file(_create_source(tmp_path))
    contract = default_voice_contract()
    db = Database(tmp_path / "store.db")
    db.migrate()

    draft_calls = 0

    async def fake_completion(**kwargs: Any) -> dict[str, Any]:
        nonlocal draft_calls
        system = kwargs["messages"][0]["content"]
        if "extract verifiable atomic claims" in system.lower():
            return _make_response(_extract_payload(source.artifact.id))
        if "drafting publishable content" in system.lower():
            draft_calls += 1
            return _make_response(
                {
                    "draft_text": "We leverage robust SQLite tools — cutting latency cleanly.",
                    "citations": [{"claim_id": "clm-1", "excerpt": "cutting latency"}],
                }
            )
        raise AssertionError("Critic should never run when lint fails every attempt")

    client = LLMClient(completion_fn=fake_completion)
    result = asyncio.run(
        run_compile_graph(
            source=source,
            contract=contract,
            target_format="short_post",
            db=db,
            llm_client=client,
            drafts_dir=tmp_path / "drafts",
        )
    )

    assert result.status == "max_retries_reached"
    assert result.retry_count == 3
    assert draft_calls == 4  # initial attempt + 3 retries
    assert len(result.retry_log) == 4
    assert all(entry.outcome == "lint_failed" for entry in result.retry_log)
    assert db.get_draft_run(result.run_id) is not None
    assert result.artifact_path.exists()


def test_compile_graph_caps_retries_at_three_on_low_critic_or_bad_grounding(
    tmp_path: Path,
) -> None:
    source = parse_source_file(_create_source(tmp_path))
    contract = default_voice_contract()
    db = Database(tmp_path / "store.db")
    db.migrate()

    draft_calls = 0
    clean_text = (
        "We moved our local index from remote services into SQLite with sqlite-vec this spring.\n"
        "Median query latency dropped from 180ms to 14ms with zero external containers running.\n"
    )

    async def fake_completion(**kwargs: Any) -> dict[str, Any]:
        nonlocal draft_calls
        system = kwargs["messages"][0]["content"]
        if "extract verifiable atomic claims" in system.lower():
            return _make_response(_extract_payload(source.artifact.id))
        if "drafting publishable content" in system.lower():
            draft_calls += 1
            return _make_response(
                {
                    "draft_text": clean_text,
                    "citations": [{"claim_id": "clm-1", "excerpt": "180ms to 14ms"}],
                }
            )
        if "voice rubric critic" in system.lower():
            return _make_response({"score": 0.55, "feedback": ["Needs sharper opening hook."]})
        if "fact-grounding verifier" in system.lower():
            return _make_response(
                {"passed": True, "cited_claim_ids": ["clm-1"], "ungrounded_claims": []}
            )
        raise AssertionError(f"Unexpected prompt: {system}")

    client = LLMClient(completion_fn=fake_completion)
    result = asyncio.run(
        run_compile_graph(
            source=source,
            contract=contract,
            target_format="thread",
            db=db,
            llm_client=client,
            drafts_dir=tmp_path / "drafts",
        )
    )

    assert result.status == "max_retries_reached"
    assert result.retry_count == 3
    assert draft_calls == 4
    assert result.critic_score == 0.55
    assert all(entry.outcome == "critic_below_threshold" for entry in result.retry_log)
