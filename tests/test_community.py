"""Zero-network unit tests for local Community & Relationship Hub + blurb helpers."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from meijin.editor.community_blurb import (
    InspirationPiece,
    build_community_blurb_deterministic,
    build_community_blurb_llm,
)
from meijin.linters.voice_linter import default_voice_contract
from meijin.llm.client import LLMClient
from meijin.storage.db import Database


def test_community_and_relationship_sqlite_crud(tmp_path: Path) -> None:
    db = Database(tmp_path / "store.db")
    db.migrate()

    comm = db.save_community(
        community_id="comm-clag",
        name="Code Like A Girl Chat",
        platform="Substack Chat",
        url="https://codelikeagirl.substack.com/chat",
        ritual_name="Rise Together Thursday",
        cadence_day="Thursday",
        traffic_tier="high",
        notes="Always brings strong reader traffic.",
    )
    assert comm["name"] == "Code Like A Girl Chat"
    assert len(db.list_communities()) == 1

    shared = db.record_community_share(
        community_id="comm-clag",
        post_title="When Output Is Cheap",
        log_id="log-1",
        note="Rise Together Thursday",
    )
    assert shared is not None
    assert shared["last_shared_post"] == "When Output Is Cheap"
    assert shared["last_shared_at"] is not None

    rel = db.save_relationship(
        relationship_id="rel-1",
        name="Jane Writer",
        publication="She Writes AI",
        topics="applied AI, evals",
        status="peer",
    )
    assert rel["name"] == "Jane Writer"
    assert len(db.list_relationships()) == 1

    engaged = db.record_relationship_engagement(
        relationship_id="rel-1",
        kind="commented",
        summary="Left a detailed note on her evals essay.",
        log_id="log-2",
    )
    assert engaged is not None
    assert engaged["last_engaged_at"] is not None

    logs = db.list_community_logs()
    assert len(logs) == 2
    assert {item["kind"] for item in logs} == {"shared_post", "commented"}

    assert db.delete_relationship("rel-1") is True
    assert db.delete_community("comm-clag") is True


def test_deterministic_and_llm_community_blurbs() -> None:
    contract = default_voice_contract()
    draft = (
        "# When Output Is Cheap, What Counts as Impact?\n\n"
        "> When output becomes cheap, **our old metrics stop working.**\n\n"
        "Teams doubled launches while customer retention stayed flat.\n"
    )

    det = build_community_blurb_deterministic(
        community_name="Code Like A Girl Chat",
        ritual_name="Rise Together Thursday",
        draft_text=draft,
        post_url="https://aifromthetrenches.substack.com/p/when-output-is-cheap",
        contract=contract,
    )
    assert det.mode == "deterministic"
    assert "Rise Together Thursday" in det.blurb_text
    assert "When Output Is Cheap, What Counts as Impact?" in det.blurb_text
    assert "https://aifromthetrenches.substack.com/p/when-output-is-cheap" in det.blurb_text
    assert det.token_cost_usd == 0.0

    async def fake_completion(**kwargs: Any) -> dict[str, Any]:
        payload = {
            "blurb_text": (
                "Happy Rise Together Thursday! I just shared Part 4 of The 42 Problem on "
                "why AI shipping speed stops measuring business impact. "
                "https://aifromthetrenches.substack.com/p/when-output-is-cheap "
                "Which customer metric does your team trust most right now?"
            ),
            "conversation_question": "Which customer metric does your team trust most right now?",
        }
        return {
            "choices": [{"message": {"content": json.dumps(payload)}}],
            "usage": {"prompt_tokens": 120, "completion_tokens": 60, "total_tokens": 180},
            "cost_usd": 0.0002,
        }

    client = LLMClient(fast_model="mock/fast", completion_fn=fake_completion)
    llm_res = asyncio.run(
        build_community_blurb_llm(
            community_name="Code Like A Girl Chat",
            ritual_name="Rise Together Thursday",
            community_notes="Warm peer chat",
            draft_text=draft,
            post_url="https://aifromthetrenches.substack.com/p/when-output-is-cheap",
            angle_hint="women in tech leadership",
            contract=contract,
            llm_client=client,
        )
    )
    assert llm_res.mode == "llm"
    assert llm_res.lint_violations == []
    assert llm_res.token_cost_usd == 0.0002


def test_deterministic_three_part_rise_together_blurb_includes_bio_and_inspiration() -> None:
    contract = default_voice_contract()
    draft = (
        "# When Output Is Cheap, What Counts as Impact?\n\n"
        "> When output becomes cheap, **our old metrics stop working.**\n\n"
        "Teams doubled launches while customer retention stayed flat.\n"
    )
    insp = InspirationPiece(
        title="Let Her Work Speak. That Is All She Asks.",
        author="Shamim Rajani",
        publication="Code Like A Girl",
        url="https://codelikeagirl.substack.com/p/women-in-tech-backhanded-compliments",
        excerpt="Every woman in tech deserves to be seen for what she builds and not her gender.",
    )
    res = build_community_blurb_deterministic(
        community_name="Code Like A Girl Chat",
        ritual_name="Rise Together Thursday",
        draft_text=draft,
        post_url="https://yourpublication.substack.com/p/when-output-is-cheap",
        contract=contract,
        author_bio="I am an applied AI leader writing about engineering judgment.",
        inspiration=insp,
    )
    assert "Rise Together Thursday" in res.blurb_text
    assert "applied AI leader" in res.blurb_text
    assert "Let Her Work Speak. That Is All She Asks." in res.blurb_text
    assert "Shamim Rajani" in res.blurb_text
    assert (
        "https://codelikeagirl.substack.com/p/women-in-tech-backhanded-compliments"
        in res.blurb_text
    )
    assert "When Output Is Cheap, What Counts as Impact?" in res.blurb_text
    assert res.inspiration_used is not None
    assert res.inspiration_used.author == "Shamim Rajani"
