"""Unit tests for the isolated LiteLLM client wrapper (zero network calls)."""

from __future__ import annotations

import asyncio
from typing import Any

from pydantic import BaseModel

from meijin.llm.client import LLMClient, extract_json_payload


class SampleOutput(BaseModel):
    title: str
    score: float


def test_extract_json_payload_handles_fences_smart_quotes_and_trailing_commas() -> None:
    raw = 'Here is the result:\n```json\n{\u201ctitle\u201d: \u201cHello\u201d, "score": 0.9,}\n```'
    cleaned = extract_json_payload(raw)
    parsed = SampleOutput.model_validate_json(cleaned)
    assert parsed.title == "Hello"
    assert parsed.score == 0.9


def test_llm_client_routes_models_and_accumulates_cost() -> None:
    recorded_models: list[str] = []

    async def fake_completion(**kwargs: Any) -> dict[str, Any]:
        recorded_models.append(kwargs["model"])
        return {
            "choices": [{"message": {"content": '{"title": "Routed", "score": 0.95}'}}],
            "usage": {"prompt_tokens": 120, "completion_tokens": 30, "total_tokens": 150},
            "cost_usd": 0.0025,
        }

    client = LLMClient(
        fast_model="test/fast-model",
        frontier_model="test/frontier-model",
        completion_fn=fake_completion,
    )

    first = asyncio.run(
        client.complete_structured(
            tier="fast",
            system_prompt="Extract data.",
            user_prompt="Input",
            response_model=SampleOutput,
        )
    )
    second = asyncio.run(
        client.complete_structured(
            tier="frontier",
            system_prompt="Draft output.",
            user_prompt="Input",
            response_model=SampleOutput,
        )
    )

    assert first.title == "Routed"
    assert second.score == 0.95
    assert recorded_models == ["test/fast-model", "test/frontier-model"]
    assert client.cost_tracker.call_count == 2
    assert client.cost_tracker.prompt_tokens == 240
    assert client.cost_tracker.completion_tokens == 60
    assert client.cost_tracker.total_tokens == 300
    assert client.cost_tracker.total_cost_usd == 0.005


def test_llm_client_fails_over_on_truncated_json_output() -> None:
    attempted: list[str] = []

    async def flaky_json(**kwargs: Any) -> dict[str, Any]:
        model = str(kwargs["model"])
        attempted.append(model)
        if model == "test/frontier-model":
            # Simulate thinking-model truncation mid-string
            return {
                "choices": [{"message": {"content": '{"title": "Truncated...'}}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 200, "total_tokens": 300},
                "cost_usd": 0.001,
            }
        return {
            "choices": [{"message": {"content": '{"title": "Recovered", "score": 0.88}'}}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 30, "total_tokens": 130},
            "cost_usd": 0.0004,
        }

    client = LLMClient(
        fast_model="test/fast-model",
        frontier_model="test/frontier-model",
        completion_fn=flaky_json,
    )
    out = asyncio.run(
        client.complete_structured(
            tier="frontier",
            system_prompt="Draft output.",
            user_prompt="Input",
            response_model=SampleOutput,
        )
    )
    assert attempted == ["test/frontier-model", "test/fast-model"]
    assert out.title == "Recovered"
    assert client.last_model_used == "test/fast-model"
