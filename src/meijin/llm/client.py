"""Thin LiteLLM wrapper isolating all LLM calls, routing, and cost accounting."""

from __future__ import annotations

import base64
import json
import os
import re
from collections.abc import Awaitable, Callable
from typing import Any, Literal, TypeVar

os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")

import httpx  # noqa: E402
import litellm  # noqa: E402
from dotenv import load_dotenv  # noqa: E402
from pydantic import BaseModel, Field, ValidationError  # noqa: E402

litellm.drop_params = True

ModelTier = Literal["fast", "frontier"]
T = TypeVar("T", bound=BaseModel)

DEFAULT_FAST_MODEL = "anthropic/claude-3-5-haiku-latest"
DEFAULT_FRONTIER_MODEL = "anthropic/claude-sonnet-4-6"
DEFAULT_EMBEDDING_MODEL = "openai/text-embedding-3-small"
DEFAULT_IMAGE_MODEL = "gemini-3.1-flash-image"
DEFAULT_TRANSCRIBE_MODEL = "gemini-3.5-transcribe"
GEMINI_DEFAULT_FALLBACKS = (
    "gemini/gemini-3.5-flash-lite",
    "gemini/gemini-3.1-flash-lite",
    "gemini/gemini-3-flash-preview",
)


def _is_transient_provider_error(exc: Exception) -> bool:
    """Return True for transient availability / rate-limit errors worth failing over."""
    transient_types = (
        litellm.ServiceUnavailableError,
        litellm.RateLimitError,
        litellm.InternalServerError,
        litellm.Timeout,
        litellm.APIConnectionError,
    )
    if isinstance(exc, transient_types):
        return True
    msg = str(exc).lower()
    return any(
        marker in msg
        for marker in ("503", "429", "unavailable", "resource_exhausted", "high demand")
    )

_CODE_FENCE_RE = re.compile(r"```(?:json)?\s*", flags=re.IGNORECASE)
_TRAILING_COMMA_RE = re.compile(r",\s*([}\]])")


class RunCostTracker(BaseModel):
    """Cumulative token and USD cost accounting for a single pipeline run."""

    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)
    total_cost_usd: float = Field(default=0.0, ge=0.0)
    call_count: int = Field(default=0, ge=0)


def extract_json_payload(raw_text: str) -> str:
    """Strip markdown fences, normalize Unicode quotes, and isolate the first JSON value."""
    cleaned = raw_text.lstrip("\ufeff")
    cleaned = _CODE_FENCE_RE.sub("", cleaned).replace("```", "").strip()
    cleaned = cleaned.replace("\u201c", '"').replace("\u201d", '"')
    cleaned = cleaned.replace("\u2018", "'").replace("\u2019", "'")

    obj_start = cleaned.find("{")
    arr_start = cleaned.find("[")
    starts = [idx for idx in (obj_start, arr_start) if idx != -1]
    if not starts:
        return cleaned

    start = min(starts)
    open_char = cleaned[start]
    close_char = "}" if open_char == "{" else "]"

    depth = 0
    in_string = False
    escaped = False
    for idx in range(start, len(cleaned)):
        char = cleaned[idx]
        if escaped:
            escaped = False
            continue
        if char == "\\":
            escaped = True
            continue
        if char == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if char == open_char:
            depth += 1
        elif char == close_char:
            depth -= 1
            if depth == 0:
                candidate = cleaned[start : idx + 1]
                return _TRAILING_COMMA_RE.sub(r"\1", candidate).strip()

    return _TRAILING_COMMA_RE.sub(r"\1", cleaned[start:]).strip()


def _extract_response_text(response: Any) -> str:
    """Extract text content from either a LiteLLM response object or a dict."""
    choices = response["choices"] if isinstance(response, dict) else response.choices
    first = choices[0]
    message = first["message"] if isinstance(first, dict) else first.message
    content = message["content"] if isinstance(message, dict) else message.content
    if not isinstance(content, str) or not content.strip():
        raise ValueError("LLM returned empty content.")
    return content


def _extract_usage(response: Any) -> tuple[int, int, int]:
    """Return (prompt_tokens, completion_tokens, total_tokens) from a completion response."""
    usage = (
        response.get("usage")
        if isinstance(response, dict)
        else getattr(response, "usage", None)
    )
    if not usage:
        return 0, 0, 0

    def _get_int(field: str) -> int:
        val = usage.get(field, 0) if isinstance(usage, dict) else getattr(usage, field, 0)
        return int(val or 0)

    prompt = _get_int("prompt_tokens")
    completion = _get_int("completion_tokens")
    total = _get_int("total_tokens") or (prompt + completion)
    return prompt, completion, total


def _extract_cost_usd(response: Any) -> float:
    """Compute USD cost using LiteLLM pricing metadata, falling back safely to 0.0."""
    if isinstance(response, dict) and "cost_usd" in response:
        return float(response["cost_usd"] or 0.0)
    try:
        cost = litellm.completion_cost(completion_response=response)
        return float(cost or 0.0)
    except Exception:
        return 0.0


CompletionFn = Callable[..., Awaitable[Any]]
EmbeddingFn = Callable[..., Awaitable[Any]]
ImageFn = Callable[..., Awaitable[tuple[bytes, str]]]
TranscribeFn = Callable[..., Awaitable[str]]


def _extract_embedding_vector(response: Any) -> list[float]:
    """Extract float embedding vector from a LiteLLM embedding response or dict."""
    data = response["data"] if isinstance(response, dict) else response.data
    first = data[0]
    vector = first["embedding"] if isinstance(first, dict) else first.embedding
    return [float(value) for value in vector]


class LLMClient:
    """Isolated async LLM client with per-node model routing and cost tracking."""

    def __init__(
        self,
        *,
        fast_model: str | None = None,
        frontier_model: str | None = None,
        embedding_model: str | None = None,
        image_model: str | None = None,
        transcribe_model: str | None = None,
        fallback_models: list[str] | None = None,
        temperature: float = 0.2,
        completion_fn: CompletionFn | None = None,
        embedding_fn: EmbeddingFn | None = None,
        image_fn: ImageFn | None = None,
        transcribe_fn: TranscribeFn | None = None,
    ) -> None:
        load_dotenv(override=False)
        self.fast_model = fast_model or os.getenv("MEIJIN_FAST_MODEL", DEFAULT_FAST_MODEL)
        self.frontier_model = frontier_model or os.getenv(
            "MEIJIN_FRONTIER_MODEL", DEFAULT_FRONTIER_MODEL
        )
        self.embedding_model = embedding_model or os.getenv(
            "MEIJIN_EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL
        )
        self.image_model = image_model or os.getenv("MEIJIN_IMAGE_MODEL", DEFAULT_IMAGE_MODEL)
        self.transcribe_model = transcribe_model or os.getenv(
            "MEIJIN_TRANSCRIBE_MODEL", DEFAULT_TRANSCRIBE_MODEL
        )
        if fallback_models is not None:
            self.fallback_models = [m.strip() for m in fallback_models if m.strip()]
        else:
            raw_fb = os.getenv("MEIJIN_FALLBACK_MODELS", "")
            self.fallback_models = [m.strip() for m in raw_fb.split(",") if m.strip()]
        self.temperature = temperature
        self._completion_fn: CompletionFn = completion_fn or litellm.acompletion
        self._embedding_fn: EmbeddingFn = embedding_fn or litellm.aembedding
        self._image_fn: ImageFn | None = image_fn
        self._transcribe_fn: TranscribeFn | None = transcribe_fn
        self.cost_tracker = RunCostTracker()
        self.last_model_used: str | None = None

    def model_for_tier(self, tier: ModelTier) -> str:
        """Resolve the configured model name for a routing tier."""
        return self.fast_model if tier == "fast" else self.frontier_model

    def _candidate_models(self, tier: ModelTier) -> list[str]:
        """Build deduplicated primary + fallback model chain for transient error failover."""
        primary = self.model_for_tier(tier)
        chain: list[str] = [primary]
        if tier == "frontier" and self.fast_model not in chain:
            chain.append(self.fast_model)
        for fb in self.fallback_models:
            if fb not in chain:
                chain.append(fb)
        if not self.fallback_models and primary.startswith("gemini/"):
            for fb in GEMINI_DEFAULT_FALLBACKS:
                if fb not in chain:
                    chain.append(fb)
        return chain

    async def complete_structured(
        self,
        *,
        tier: ModelTier,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
        max_tokens: int = 8192,
    ) -> T:
        """Invoke LiteLLM and validate the structured JSON response against a Pydantic model."""
        candidates = self._candidate_models(tier)
        schema_json = json.dumps(response_model.model_json_schema(), indent=2)
        structured_system = (
            f"{system_prompt}\n\n"
            "Return ONLY a single valid JSON object matching this JSON Schema "
            "(no markdown fences, no commentary):\n"
            f"{schema_json}"
        )

        last_exc: Exception | None = None
        for idx, model in enumerate(candidates):
            call_kwargs: dict[str, Any] = {
                "model": model,
                "messages": [
                    {"role": "system", "content": structured_system},
                    {"role": "user", "content": user_prompt},
                ],
                "temperature": self.temperature,
                "max_tokens": max_tokens,
            }
            if self._completion_fn is litellm.acompletion:
                call_kwargs["response_format"] = response_model
                call_kwargs["num_retries"] = 2

            try:
                response = await self._completion_fn(**call_kwargs)
                self.last_model_used = model

                prompt_tokens, completion_tokens, total_tokens = _extract_usage(response)
                cost_usd = _extract_cost_usd(response)
                self.cost_tracker.prompt_tokens += prompt_tokens
                self.cost_tracker.completion_tokens += completion_tokens
                self.cost_tracker.total_tokens += total_tokens
                self.cost_tracker.total_cost_usd = round(
                    self.cost_tracker.total_cost_usd + cost_usd, 8
                )
                self.cost_tracker.call_count += 1

                raw_text = _extract_response_text(response)
                json_text = extract_json_payload(raw_text)
                return response_model.model_validate_json(json_text)
            except ValidationError as exc:
                last_exc = exc
                has_next = idx + 1 < len(candidates)
                if has_next and "json_invalid" in str(exc):
                    continue
                raise
            except Exception as exc:
                last_exc = exc
                has_next = idx + 1 < len(candidates)
                if has_next and _is_transient_provider_error(exc):
                    continue
                raise

        if last_exc is not None:
            raise last_exc
        raise RuntimeError("No candidate models configured for LLMClient.")

    async def embed(self, text: str, *, model: str | None = None) -> list[float]:
        """Generate a dense float embedding vector via LiteLLM."""
        active_model = model or self.embedding_model
        embed_kwargs: dict[str, Any] = {"model": active_model, "input": [text]}
        if self._embedding_fn is litellm.aembedding:
            embed_kwargs["num_retries"] = 3
        response = await self._embedding_fn(**embed_kwargs)
        prompt_tokens, completion_tokens, total_tokens = _extract_usage(response)
        cost_usd = _extract_cost_usd(response)
        self.cost_tracker.prompt_tokens += prompt_tokens
        self.cost_tracker.completion_tokens += completion_tokens
        self.cost_tracker.total_tokens += total_tokens
        self.cost_tracker.total_cost_usd = round(self.cost_tracker.total_cost_usd + cost_usd, 8)
        self.cost_tracker.call_count += 1
        return _extract_embedding_vector(response)

    async def generate_image(
        self,
        *,
        prompt: str,
        reference_images: list[tuple[str, str]] | None = None,
        aspect_ratio: str = "3:2",
        model: str | None = None,
    ) -> tuple[bytes, str]:
        """Generate an editorial image using Gemini multimodal image API (isolated in LLMClient)."""
        active_model = (model or self.image_model).removeprefix("gemini/").removeprefix("models/")

        if self._image_fn is not None:
            image_bytes, mime = await self._image_fn(
                prompt=prompt,
                reference_images=reference_images or [],
                aspect_ratio=aspect_ratio,
                model=active_model,
            )
            self.cost_tracker.call_count += 1
            return image_bytes, mime

        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            raise ValueError(
                "GEMINI_API_KEY must be set in environment or .env to generate images."
            )

        parts: list[dict[str, Any]] = []
        for mime_type, data_b64 in reference_images or []:
            parts.append({"inlineData": {"mimeType": mime_type, "data": data_b64}})
        parts.append({"text": prompt})

        payload: dict[str, Any] = {
            "contents": [{"parts": parts}],
            "generationConfig": {
                "responseModalities": ["IMAGE", "TEXT"],
                "imageConfig": {"aspectRatio": aspect_ratio},
            },
        }
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{active_model}:generateContent"
        )

        async with httpx.AsyncClient(timeout=120.0) as http:
            resp = await http.post(url, json=payload, headers={"x-goog-api-key": api_key})
            if resp.status_code >= 400:
                raise RuntimeError(
                    f"Gemini image API error {resp.status_code}: {resp.text[:400]}"
                )
            data = resp.json()

        self.cost_tracker.call_count += 1
        for candidate in data.get("candidates", []):
            content = candidate.get("content", {})
            for part in content.get("parts", []):
                inline = part.get("inlineData") or part.get("inline_data")
                if inline and inline.get("data"):
                    mime = str(inline.get("mimeType") or inline.get("mime_type") or "image/png")
                    return base64.b64decode(inline["data"]), mime

        raise RuntimeError("Gemini image API returned no image payload in response.")

    async def transcribe_audio(
        self,
        *,
        audio_bytes: bytes,
        mime_type: str = "audio/webm",
        model: str | None = None,
    ) -> str:
        """Transcribe a voice note using Gemini multimodal audio API (isolated in LLMClient)."""
        active_model = (
            (model or self.transcribe_model).removeprefix("gemini/").removeprefix("models/")
        )

        if self._transcribe_fn is not None:
            transcript = await self._transcribe_fn(
                audio_bytes=audio_bytes,
                mime_type=mime_type,
                model=active_model,
            )
            self.cost_tracker.call_count += 1
            return transcript

        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            raise ValueError(
                "GEMINI_API_KEY must be set in environment or .env to transcribe voice notes."
            )

        data_b64 = base64.b64encode(audio_bytes).decode("ascii")
        payload = {
            "contents": [
                {
                    "parts": [
                        {"inlineData": {"mimeType": mime_type, "data": data_b64}},
                        {
                            "text": (
                                "Transcribe this voice note accurately into clean, plain text "
                                "paragraphs. Preserve the speaker's exact phrasing and ideas "
                                "without adding commentary or filler."
                            )
                        },
                    ]
                }
            ]
        }
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{active_model}:generateContent"
        )

        async with httpx.AsyncClient(timeout=120.0) as http:
            resp = await http.post(url, json=payload, headers={"x-goog-api-key": api_key})
            if resp.status_code >= 400:
                raise RuntimeError(
                    f"Gemini transcription API error {resp.status_code}: {resp.text[:400]}"
                )
            data = resp.json()

        self.cost_tracker.call_count += 1
        chunks: list[str] = []
        for candidate in data.get("candidates", []):
            for part in candidate.get("content", {}).get("parts", []):
                if isinstance(part.get("text"), str):
                    chunks.append(part["text"].strip())
        transcript = "\n\n".join(c for c in chunks if c).strip()
        if not transcript:
            raise RuntimeError("Gemini transcription API returned empty text.")
        return transcript
