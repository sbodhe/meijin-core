"""Unit tests for deterministic and LLM-assisted editorial Markdown formatting."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from meijin.editor.formatter import polish_article_deterministic, polish_article_llm
from meijin.linters.voice_linter import default_voice_contract
from meijin.llm.client import LLMClient


def test_deterministic_polish_adds_breaks_italicizes_highlights_and_stays_lint_clean() -> None:
    contract = default_voice_contract()
    draft = (
        "# When Output Is Cheap\n\n"
        "Teams shipped twice as many launches after adopting AI tools this quarter.\n\n"
        "When output becomes cheap, our old proxies for impact stop working.\n\n"
        "## Why Effort Proxies Break First\n\n"
        "Visible artifacts used to carry a strong signal of careful thought.\n"
        "Today an agent can draft a twelve-page memo in ten minutes before morning standup.\n\n"
        "---\n\n"
        "## What Counts Next\n\n"
        "Impact starts where generation ends and real customer workflows improve steadily.\n\n"
        "This is Part 4 of The 42 Problem on building real engineering impact.\n\n"
        "Previously, Your AI's Answer Makes Sense. But Is It Right?\n"
    )

    result = polish_article_deterministic(draft, contract)
    assert result.mode == "deterministic"
    assert result.lint_violations == []
    assert result.section_breaks >= 2
    assert "---" not in result.polished_text
    assert "***" in result.polished_text
    assert "*When output becomes cheap, our old proxies for impact stop working.*" in (
        result.polished_text
    )
    assert "*This is Part 4 of The 42 Problem on building real engineering impact.*" in (
        result.polished_text
    )
    assert "*Previously, Your AI's Answer Makes Sense. But Is It Right?*" in result.polished_text


def test_deterministic_polish_splits_dense_paragraphs() -> None:
    contract = default_voice_contract()
    dense = (
        "# Dense Draft\n\n"
        "Sentence one explains how teams measure activity on quarterly slides.\n"
        "Sentence two notes that delivery volume doubled after adopting AI tools.\n"
        "Sentence three shows customer complaints remained flat across support queues.\n"
        "Sentence four asks what leaders should measure instead of raw volume.\n"
    )
    result = polish_article_deterministic(dense, contract)
    assert result.lint_violations == []
    assert "\n\n" in result.polished_text.split("# Dense Draft\n\n", 1)[1]


def test_llm_polish_normalizes_breaks_and_tracks_cost() -> None:
    contract = default_voice_contract()

    async def fake_completion(**kwargs: Any) -> dict[str, Any]:
        payload = {
            "polished_markdown": (
                "# When Output Is Cheap\n\n"
                "Delivery metrics doubled this quarter while customer retention stayed flat "
                "across enterprise accounts.\n\n"
                "---\n\n"
                "## What actually counts\n\n"
                "*Speed only compounds when teams stay pointed at a real customer bottleneck.*\n"
            ),
            "highlights_applied": [
                "Speed only compounds when teams stay pointed at a real customer bottleneck."
            ],
        }
        return {
            "choices": [{"message": {"content": json.dumps(payload)}}],
            "usage": {"prompt_tokens": 90, "completion_tokens": 60, "total_tokens": 150},
            "cost_usd": 0.0005,
        }

    client = LLMClient(completion_fn=fake_completion)
    result = asyncio.run(polish_article_llm("Raw draft text.", contract, client))
    assert result.mode == "llm"
    assert result.lint_violations == []
    assert "---" not in result.polished_text
    assert "***" in result.polished_text
    assert result.section_breaks == 1
    assert result.token_cost_usd == 0.0005
