"""Zero-network unit tests for Word-style inline comment draft revision."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from meijin.editor.reviser import InlineComment, revise_draft_with_comments
from meijin.linters.voice_linter import default_voice_contract
from meijin.llm.client import LLMClient


def test_revise_empty_comments_makes_zero_llm_calls() -> None:
    called = False

    async def should_not_call(**kwargs: Any) -> dict[str, Any]:
        nonlocal called
        called = True
        return {}

    client = LLMClient(completion_fn=should_not_call)
    contract = default_voice_contract()

    result = asyncio.run(
        revise_draft_with_comments(
            draft_text="# Title\n\n---\n\nTeams shipped features faster this quarter.\n",
            comments=[],
            contract=contract,
            llm_client=client,
        )
    )

    assert called is False
    assert "***" in result.revised_text
    assert "---" not in result.revised_text
    assert result.applied_changes == []
    assert result.token_cost_usd == 0.0


def test_revise_applies_inline_comments_normalizes_breaks_and_lints() -> None:
    captured_prompts: list[dict[str, Any]] = []

    async def fake_completion(**kwargs: Any) -> dict[str, Any]:
        captured_prompts.append(kwargs)
        payload = {
            "revised_markdown": (
                "# When Output Gets Cheap\n\n"
                "---\n\n"
                "Teams doubled quarterly product launches, yet annual customer retention "
                "barely budged.\n\n"
                "Ask which concrete customer bottleneck actually shrank after that software "
                "release landed.\n"
            ),
            "applied_changes": [
                "Replaced dev-centric review metric question with a customer bottleneck question."
            ],
        }
        return {
            "choices": [{"message": {"content": json.dumps(payload)}}],
            "usage": {"prompt_tokens": 300, "completion_tokens": 120, "total_tokens": 420},
            "cost_usd": 0.0015,
        }

    client = LLMClient(
        frontier_model="mock/frontier",
        completion_fn=fake_completion,
    )
    contract = default_voice_contract()

    result = asyncio.run(
        revise_draft_with_comments(
            draft_text=(
                "# When Output Gets Cheap\n\n"
                "***\n\n"
                "Teams doubled quarterly launches, yet customer retention barely budged.\n\n"
                "How much review friction did we add, and how much complexity did we remove?\n"
            ),
            comments=[
                InlineComment(
                    id="c-1",
                    selected_text=(
                        "How much review friction did we add, "
                        "and how much complexity did we remove?"
                    ),
                    comment="Make this more business-outcome driven.",
                    line_number=7,
                )
            ],
            contract=contract,
            llm_client=client,
        )
    )

    assert len(captured_prompts) == 1
    assert captured_prompts[0]["model"] == "mock/frontier"
    user_msg = captured_prompts[0]["messages"][1]["content"]
    assert "Make this more business-outcome driven." in user_msg
    assert "line 7" in user_msg
    assert "***" in result.revised_text
    assert "---" not in result.revised_text
    assert "customer bottleneck" in result.revised_text
    assert len(result.applied_changes) == 1
    assert result.lint_violations == []
    assert result.token_cost_usd == 0.0015
