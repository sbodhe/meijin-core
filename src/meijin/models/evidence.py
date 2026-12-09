"""Evidence models for source artifacts and grounded atomic claims."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field

SourceType = Literal["markdown", "text", "pdf", "url", "note"]


class SourceArtifact(BaseModel):
    """Metadata for an ingested source document."""

    id: str = Field(..., min_length=1)
    source_type: SourceType
    raw_content_hash: str = Field(..., min_length=1)
    ingested_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class AtomicClaim(BaseModel):
    """A single verifiable claim grounded to an exact quote in a source artifact."""

    id: str = Field(..., min_length=1)
    source_id: str = Field(..., min_length=1)
    claim_text: str = Field(..., min_length=1)
    exact_quote: str = Field(..., min_length=1)
    char_offset: int = Field(..., ge=0)
    confidence: float = Field(..., ge=0.0, le=1.0)
