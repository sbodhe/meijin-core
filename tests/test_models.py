"""Unit tests for Pydantic v2 domain models."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from meijin.models.evidence import AtomicClaim, SourceArtifact
from meijin.models.telemetry import PostTelemetry, StructuralTags
from meijin.models.voice import BannedPattern, LintViolation, VoiceContract


def test_source_artifact_and_atomic_claim_valid() -> None:
    artifact = SourceArtifact(
        id="src-1",
        source_type="markdown",
        raw_content_hash="abc123",
    )
    assert artifact.ingested_at.tzinfo is not None

    claim = AtomicClaim(
        id="clm-1",
        source_id=artifact.id,
        claim_text="SQLite handles local vector search without Docker.",
        exact_quote="Single local SQLite database at .meijin/store.db using sqlite-vec",
        char_offset=42,
        confidence=0.95,
    )
    assert claim.char_offset == 42
    assert claim.confidence == 0.95


def test_atomic_claim_rejects_invalid_bounds() -> None:
    with pytest.raises(ValidationError):
        AtomicClaim(
            id="clm-bad",
            source_id="src-1",
            claim_text="Bad offset",
            exact_quote="Quote",
            char_offset=-1,
            confidence=0.5,
        )

    with pytest.raises(ValidationError):
        AtomicClaim(
            id="clm-bad-conf",
            source_id="src-1",
            claim_text="Bad confidence",
            exact_quote="Quote",
            char_offset=0,
            confidence=1.5,
        )


def test_voice_contract_validation_and_shorthand_patterns() -> None:
    contract = VoiceContract(
        version="0.1",
        avg_sentence_words=(8.0, 20.0),
        max_paragraph_lines=3,
        banned_patterns=["--", BannedPattern(id="no_em", pattern=r"\u2014", message="No em dash")],
        banned_phrases=[" leverage ", "", "synergy"],
        structural_rules=["Write in first person."],
        rubric_threshold=0.85,
    )
    assert len(contract.banned_patterns) == 2
    assert contract.banned_patterns[0].id == "banned_pattern_1"
    assert contract.banned_phrases == ["leverage", "synergy"]


def test_voice_contract_rejects_bad_regex_and_bounds() -> None:
    with pytest.raises(ValidationError):
        BannedPattern(id="bad", pattern="[unclosed", message="broken")

    with pytest.raises(ValidationError):
        VoiceContract(avg_sentence_words=(25.0, 10.0))

    with pytest.raises(ValidationError):
        VoiceContract(rubric_threshold=1.2)


def test_lint_violation_and_telemetry_models() -> None:
    violation = LintViolation(
        line_number=2,
        rule_id="no_em_dash",
        matched_text="—",
        message="Em dashes are banned.",
    )
    assert violation.line_number == 2

    tags = StructuralTags(
        hook_pattern="contrarian_metric",
        format="short_post",
        content_pillar="engineering",
        word_count=180,
        has_code_or_diagram=True,
    )
    telemetry = PostTelemetry(
        post_id="post-1",
        published_at=datetime(2026, 4, 21, tzinfo=UTC),
        tags=tags,
        impressions=1000,
        saves=25,
        substantive_comments=10,
        profile_visits=15,
        signal_score=0.11,
    )
    assert telemetry.tags.has_code_or_diagram is True
    assert telemetry.signal_score == 0.11
