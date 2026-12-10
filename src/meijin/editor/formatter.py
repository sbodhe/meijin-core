"""Editorial formatter crafting drafts into Substack-ready articles with breaks and highlights."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

from meijin.linters.voice_linter import lint_text
from meijin.llm.client import LLMClient
from meijin.models.voice import LintViolation, VoiceContract

_HR_RE = re.compile(r"^\s*(?:[-*_]\s*){3,}$")
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+)$")
_SERIES_META_RE = re.compile(
    r"^(?:This is Part \d+\b|Previously[,:]|Next[,:])", flags=re.IGNORECASE
)
_ALREADY_STYLED_RE = re.compile(r"^(?:\*.*\*|_.*_|\*\*.*\*\*|>|[-*+]\s|\d+\.\s|#)")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
_WORD_RE = re.compile(r"\b[\w'-]+\b")


class PolishedArticlePayload(BaseModel):
    """Structured LLM output for editorial formatting polish."""

    polished_markdown: str = Field(..., min_length=1)
    highlights_applied: list[str] = Field(default_factory=list)


class PolishResult(BaseModel):
    """Result returned by deterministic or LLM-assisted editorial formatting."""

    polished_text: str
    lint_violations: list[LintViolation] = Field(default_factory=list)
    section_breaks: int = Field(default=0, ge=0)
    italicized_highlights: list[str] = Field(default_factory=list)
    mode: Literal["deterministic", "llm"]
    token_cost_usd: float = Field(default=0.0, ge=0.0)


def _normalize_breaks(text: str) -> str:
    """Convert Markdown horizontal rules (--- / ___) to '***' so they never trip '--' lint rules."""
    out_lines: list[str] = []
    for line in text.replace("\r\n", "\n").splitlines():
        if _HR_RE.match(line):
            out_lines.append("***")
        else:
            out_lines.append(line.rstrip())
    return "\n".join(out_lines)


def _split_blocks(text: str) -> list[str]:
    """Split normalized Markdown text into non-empty paragraph/heading/break blocks."""
    blocks: list[str] = []
    current: list[str] = []
    for line in text.splitlines():
        if line.strip():
            current.append(line.rstrip())
        elif current:
            blocks.append("\n".join(current))
            current = []
    if current:
        blocks.append("\n".join(current))
    return blocks


def _split_dense_block(block: str, max_lines: int) -> list[str]:
    """Split paragraphs exceeding max_lines into crisp sub-paragraphs on sentence boundaries."""
    lines = block.splitlines()
    if len(lines) <= max_lines or _HEADING_RE.match(lines[0]) or lines[0].strip() == "***":
        return [block]

    joined = " ".join(line.strip() for line in lines)
    sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(joined) if s.strip()]
    if len(sentences) <= 1:
        return [block]

    chunks: list[str] = []
    step = max(1, min(2, max_lines))
    for idx in range(0, len(sentences), step):
        chunks.append(" ".join(sentences[idx : idx + step]))
    return chunks


def _is_highlight_candidate(block: str) -> bool:
    """Detect concise, single-line punchline or thesis sentences suitable for italic emphasis."""
    if "\n" in block:
        return False
    stripped = block.strip()
    if not stripped or _ALREADY_STYLED_RE.match(stripped) or stripped == "***":
        return False
    if stripped.lower().startswith(
        (
            "hit reply",
            "thanks for reading",
            "thank you for reading",
            "subscribe",
            "best,",
            "warmly,",
        )
    ):
        return False
    # Single sentence between 6 and 16 words ending with terminal punctuation.
    if not stripped.endswith((".", "?")):
        return False
    if len(_SENTENCE_SPLIT_RE.split(stripped)) != 1:
        return False
    word_count = len(_WORD_RE.findall(stripped))
    return 6 <= word_count <= 16


def polish_article_deterministic(
    text: str,
    contract: VoiceContract,
    *,
    max_highlights: int = 4,
) -> PolishResult:
    """Format a Markdown draft into a publication-ready Substack article (0 LLM calls)."""
    normalized = _normalize_breaks(text)
    raw_blocks = _split_blocks(normalized)

    expanded_blocks: list[str] = []
    for block in raw_blocks:
        expanded_blocks.extend(_split_dense_block(block, contract.max_paragraph_lines))

    polished_blocks: list[str] = []
    highlights: list[str] = []
    section_breaks = 0
    seen_first_h2 = False

    for idx, block in enumerate(expanded_blocks):
        stripped = block.strip()
        next_block = expanded_blocks[idx + 1].strip() if idx + 1 < len(expanded_blocks) else ""
        prev_out = polished_blocks[-1] if polished_blocks else ""

        # Insert '***' section break before major H2 sections (after intro) and before series footer
        if stripped.startswith("## "):
            if seen_first_h2 and prev_out and prev_out != "***":
                polished_blocks.append("***")
                section_breaks += 1
            seen_first_h2 = True
            polished_blocks.append(stripped)
            continue

        if _SERIES_META_RE.match(stripped):
            if (
                prev_out
                and prev_out != "***"
                and not _SERIES_META_RE.match(prev_out.strip("*"))
            ):
                polished_blocks.append("***")
                section_breaks += 1
            if not (stripped.startswith("*") and stripped.endswith("*")):
                polished_blocks.append(f"*{stripped}*")
            else:
                polished_blocks.append(stripped)
            continue

        if stripped == "***":
            if prev_out != "***":
                polished_blocks.append("***")
                section_breaks += 1
            continue

        # Italicize high-signal standalone punchlines right before a section transition or closing
        is_transition_line = next_block.startswith("## ") or next_block.lower().startswith(
            ("hit reply", "this is part")
        )
        if (
            is_transition_line
            and len(highlights) < max_highlights
            and _is_highlight_candidate(stripped)
        ):
            highlights.append(stripped)
            polished_blocks.append(f"*{stripped}*")
            continue

        polished_blocks.append(block)

    polished_text = "\n\n".join(polished_blocks).rstrip() + "\n"
    violations = lint_text(polished_text, contract)
    return PolishResult(
        polished_text=polished_text,
        lint_violations=violations,
        section_breaks=section_breaks,
        italicized_highlights=highlights,
        mode="deterministic",
        token_cost_usd=0.0,
    )


async def polish_article_llm(
    text: str,
    contract: VoiceContract,
    llm_client: LLMClient,
) -> PolishResult:
    """Use LLMClient to polish headlines, '***' breaks, and italics, gated by voice_linter."""
    banned_words = ", ".join(contract.banned_phrases)
    banned_rules = "\n".join(f"- [{p.id}] {p.message}" for p in contract.banned_patterns)

    min_w, max_w = contract.avg_sentence_words
    system_prompt = (
        "You are a Substack copy editor formatting a draft into a publication-ready essay. "
        "Preserve 100% of the author's meaning, facts, and first-person voice.\n\n"
        "EDITORIAL FORMATTING RULES:\n"
        "- Use '#' for the article title, conversational sentence-case '##' section headlines, "
        "and '###' only for numbered sub-points.\n"
        "- Insert '***' on its own line (NEVER '---') as visual section breaks between major "
        "shifts and before the series footer.\n"
        "- Italicize (*like this*) 2-4 key thesis punchlines, coined terms, or wry asides, plus "
        "the closing series footer lines.\n"
        "- Keep paragraphs short (1-3 lines) with blank lines between them.\n"
        f"- Maintain cadence: {min_w:g}-{max_w:g} words/sentence average.\n"
        f"- NEVER use these banned words: {banned_words}\n"
        f"- OBEY these banned pattern rules:\n{banned_rules}"
    )
    user_prompt = f"DRAFT TO POLISH:\n{text}\n\nReturn the polished Markdown and highlights list."

    payload = await llm_client.complete_structured(
        tier="fast",
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_model=PolishedArticlePayload,
        max_tokens=8192,
    )
    normalized = _normalize_breaks(payload.polished_markdown).rstrip() + "\n"
    section_breaks = sum(1 for line in normalized.splitlines() if line.strip() == "***")
    violations = lint_text(normalized, contract)

    return PolishResult(
        polished_text=normalized,
        lint_violations=violations,
        section_breaks=section_breaks,
        italicized_highlights=payload.highlights_applied,
        mode="llm",
        token_cost_usd=llm_client.cost_tracker.total_cost_usd,
    )
