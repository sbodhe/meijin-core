"""Voice contract and deterministic lint violation models."""

from __future__ import annotations

import re

from pydantic import BaseModel, Field, field_validator


class BannedPattern(BaseModel):
    """A named regex rule that triggers a lint violation when matched."""

    id: str = Field(..., min_length=1)
    pattern: str = Field(..., min_length=1)
    message: str = Field(..., min_length=1)

    @field_validator("pattern")
    @classmethod
    def validate_regex(cls, value: str) -> str:
        """Ensure the regex compiles cleanly at contract load time."""
        try:
            re.compile(value)
        except re.error as exc:
            raise ValueError(f"Invalid regex pattern {value!r}: {exc}") from exc
        return value


class VoiceContract(BaseModel):
    """Deterministic + rubric voice contract loaded from voice_contract.yaml."""

    version: str = Field(default="0.1", min_length=1)
    avg_sentence_words: tuple[float, float] = Field(default=(8.0, 22.0))
    max_paragraph_lines: int = Field(default=3, ge=1)
    banned_patterns: list[BannedPattern] = Field(default_factory=list)
    banned_phrases: list[str] = Field(default_factory=list)
    structural_rules: list[str] = Field(default_factory=list)
    rubric_threshold: float = Field(default=0.8, ge=0.0, le=1.0)

    @field_validator("avg_sentence_words")
    @classmethod
    def validate_sentence_bounds(cls, value: tuple[float, float]) -> tuple[float, float]:
        """Validate min <= max and both strictly positive."""
        min_words, max_words = value
        if min_words <= 0 or max_words <= 0:
            raise ValueError("avg_sentence_words bounds must be > 0")
        if min_words > max_words:
            raise ValueError(
                f"avg_sentence_words min ({min_words}) must be <= max ({max_words})"
            )
        return value

    @field_validator("banned_patterns", mode="before")
    @classmethod
    def normalize_banned_patterns(cls, value: object) -> object:
        """Allow raw regex strings in YAML as shorthand for BannedPattern objects."""
        if not isinstance(value, list):
            return value
        normalized: list[object] = []
        for idx, item in enumerate(value, start=1):
            if isinstance(item, str):
                normalized.append(
                    {
                        "id": f"banned_pattern_{idx}",
                        "pattern": item,
                        "message": f"Matched banned pattern: {item}",
                    }
                )
            else:
                normalized.append(item)
        return normalized

    @field_validator("banned_phrases")
    @classmethod
    def validate_banned_phrases(cls, value: list[str]) -> list[str]:
        """Strip whitespace and drop empty entries."""
        return [phrase.strip() for phrase in value if phrase.strip()]


class LintViolation(BaseModel):
    """A single deterministic violation detected in a draft."""

    line_number: int = Field(..., ge=1)
    rule_id: str = Field(..., min_length=1)
    matched_text: str
    message: str = Field(..., min_length=1)
