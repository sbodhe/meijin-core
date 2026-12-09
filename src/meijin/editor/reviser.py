"""Targeted Word-style comment-driven draft revision isolated behind LLMClient."""

from __future__ import annotations

from pydantic import BaseModel, Field

from meijin.editor.formatter import _normalize_breaks
from meijin.linters.voice_linter import lint_text
from meijin.llm.client import LLMClient
from meijin.models.voice import LintViolation, VoiceContract


class InlineComment(BaseModel):
    """A single author review comment anchored to a highlighted passage in a draft."""

    id: str = Field(..., min_length=1)
    selected_text: str = Field(..., min_length=1)
    comment: str = Field(..., min_length=1)
    line_number: int | None = Field(default=None, ge=1)


class RevisedDraftPayload(BaseModel):
    """Structured LLM response for comment-driven revision."""

    revised_markdown: str = Field(..., min_length=1)
    applied_changes: list[str] = Field(default_factory=list)


class RevisionResult(BaseModel):
    """Final output of applying author inline comments to a draft."""

    revised_text: str
    applied_changes: list[str] = Field(default_factory=list)
    lint_violations: list[LintViolation] = Field(default_factory=list)
    token_cost_usd: float = Field(default=0.0, ge=0.0)


async def revise_draft_with_comments(
    *,
    draft_text: str,
    comments: list[InlineComment],
    contract: VoiceContract,
    llm_client: LLMClient,
) -> RevisionResult:
    """Apply author inline comments to a draft while keeping uncommented sections verbatim."""
    if not comments:
        normalized = _normalize_breaks(draft_text)
        return RevisionResult(
            revised_text=normalized,
            applied_changes=[],
            lint_violations=lint_text(normalized, contract),
            token_cost_usd=0.0,
        )

    banned_words = ", ".join(contract.banned_phrases)
    banned_rules = "\n".join(f"- [{p.id}] {p.message}" for p in contract.banned_patterns)
    min_w, max_w = contract.avg_sentence_words

    formatted_comments = "\n".join(
        f'{idx}. PASSAGE (line {c.line_number or "?"}): "{c.selected_text}"\n'
        f"   AUTHOR COMMENT: {c.comment}"
        for idx, c in enumerate(comments, start=1)
    )

    system_prompt = (
        "You are a surgical copy editor revising an author's draft strictly according to their "
        "inline review comments (like Word / Google Docs comments).\n\n"
        "STRICT REVISION RULES:\n"
        "- Apply ONLY the changes requested in the author's comments.\n"
        "- Keep EVERY uncommented paragraph and heading VERBATIM.\n"
        "- Preserve the author's first-person voice and factual accuracy; never invent metrics.\n"
        "- Use '***' for horizontal breaks (NEVER '---').\n"
        f"- Target sentence cadence: {min_w:g}-{max_w:g} words/sentence; "
        f"max {contract.max_paragraph_lines} lines per paragraph.\n"
        f"- NEVER use these banned words: {banned_words}\n"
        f"- OBEY these banned pattern rules:\n{banned_rules}"
    )

    user_prompt = (
        f"CURRENT DRAFT:\n{draft_text}\n\n"
        f"INLINE AUTHOR COMMENTS TO APPLY:\n{formatted_comments}\n\n"
        "Return the complete revised_markdown (with uncommented parts preserved verbatim) and "
        "a concise list of applied_changes."
    )

    payload = await llm_client.complete_structured(
        tier="frontier",
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_model=RevisedDraftPayload,
        max_tokens=8192,
    )

    revised = _normalize_breaks(payload.revised_markdown).rstrip() + "\n"
    violations = lint_text(revised, contract)

    return RevisionResult(
        revised_text=revised,
        applied_changes=payload.applied_changes,
        lint_violations=violations,
        token_cost_usd=llm_client.cost_tracker.total_cost_usd,
    )
