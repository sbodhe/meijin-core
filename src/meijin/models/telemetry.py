"""Telemetry models for published posts and structural attribution."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class StructuralTags(BaseModel):
    """Structural metadata describing a published post."""

    hook_pattern: str = Field(..., min_length=1)
    format: str = Field(..., min_length=1)
    content_pillar: str = Field(..., min_length=1)
    word_count: int = Field(..., ge=0)
    has_code_or_diagram: bool = False


class PostTelemetry(BaseModel):
    """Performance metrics and computed signal score for a published post."""

    post_id: str = Field(..., min_length=1)
    published_at: datetime
    tags: StructuralTags
    impressions: int = Field(..., ge=0)
    saves: int = Field(..., ge=0)
    substantive_comments: int = Field(..., ge=0)
    profile_visits: int = Field(..., ge=0)
    signal_score: float = Field(..., ge=0.0)
