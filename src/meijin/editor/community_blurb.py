"""Human-in-the-loop community share blurb helpers (deterministic + isolated LLM)."""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from meijin.linters.voice_linter import lint_text
from meijin.llm.client import LLMClient
from meijin.models.voice import LintViolation, VoiceContract

_IMAGE_LINE_RE = re.compile(r"^!\[[^\]]*\]\([^)]+\)\s*$")


class InspirationPiece(BaseModel):
    """A real recent article from subscribed feeds to shout out alongside your post."""

    title: str = Field(..., min_length=1)
    author: str = ""
    publication: str = ""
    url: str = ""
    excerpt: str = ""


class CommunityBlurbPayload(BaseModel):
    """Structured LLM output for a tailored community share blurb."""

    blurb_text: str = Field(..., min_length=1)
    conversation_question: str = Field(default="")


class CommunityBlurbResult(BaseModel):
    """Copy-paste ready blurb for manual sharing in a community thread."""

    blurb_text: str
    inspiration_used: InspirationPiece | None = None
    lint_violations: list[LintViolation] = Field(default_factory=list)
    mode: str = "deterministic"
    token_cost_usd: float = Field(default=0.0, ge=0.0)


def _extract_title_and_hook(draft_text: str) -> tuple[str, str, str]:
    """Extract the draft title, first prose paragraph, and first pullquote or question."""
    lines = [ln.strip() for ln in draft_text.splitlines()]
    title = next((ln[2:].strip() for ln in lines if ln.startswith("# ")), "New essay")

    pullquote = ""
    first_para = ""
    for ln in lines:
        if not ln or ln.startswith("#") or _IMAGE_LINE_RE.match(ln) or ln == "***":
            continue
        if ln.startswith("> ") and not pullquote:
            pullquote = ln[2:].replace("**", "").replace("*", "").strip()
            continue
        if not first_para:
            first_para = ln.replace("**", "").replace("*", "").strip()

    return title, first_para, pullquote


def build_community_blurb_deterministic(
    *,
    community_name: str,
    ritual_name: str,
    draft_text: str,
    post_url: str,
    contract: VoiceContract,
    author_bio: str = "",
    inspiration: InspirationPiece | None = None,
) -> CommunityBlurbResult:
    """Assemble a complete 3-part community post (bio + inspiration + latest article, 0 LLM)."""
    title, first_para, pullquote = _extract_title_and_hook(draft_text)
    opener = (
        f"Happy {ritual_name}, everyone!"
        if ritual_name
        else f"Hi everyone in {community_name}!"
    )

    sections: list[str] = [opener]

    if author_bio.strip():
        sections.append(author_bio.strip())

    if inspiration is not None:
        byline = f" by {inspiration.author}" if inspiration.author.strip() else ""
        pub = f" ({inspiration.publication})" if inspiration.publication.strip() else ""
        excerpt_bit = ""
        if inspiration.excerpt.strip():
            first_sent = inspiration.excerpt.strip().split(".")[0].strip()
            if 12 <= len(first_sent) <= 140:
                excerpt_bit = f" {first_sent}."
        link_part = f"\n{inspiration.url.strip()}" if inspiration.url.strip() else ""
        sections.append(
            f'Inspiration piece this week: "{inspiration.title}"{byline}{pub}.{excerpt_bit}'
            f"{link_part}"
        )

    core_line = pullquote or first_para or f"I just published {title}."
    link_line = post_url.strip() or "[Paste your Substack post link here]"
    sections.append(f'My latest piece: "{title}"\n{core_line}\n{link_line}')

    sections.append(
        "Would love to hear how your team handles this, and I am reading through "
        "everyone else's posts in this thread too."
    )

    blurb = "\n\n".join(sections)
    return CommunityBlurbResult(
        blurb_text=blurb,
        inspiration_used=inspiration,
        lint_violations=lint_text(blurb, contract),
        mode="deterministic",
        token_cost_usd=0.0,
    )


async def build_community_blurb_llm(
    *,
    community_name: str,
    ritual_name: str,
    community_notes: str,
    draft_text: str,
    post_url: str,
    angle_hint: str,
    contract: VoiceContract,
    llm_client: LLMClient,
    author_bio: str = "",
    inspiration: InspirationPiece | None = None,
) -> CommunityBlurbResult:
    """Draft a warm, non-salesy 3-part community post via isolated LLMClient."""
    banned_words = ", ".join(contract.banned_phrases)
    banned_rules = "\n".join(f"- [{p.id}] {p.message}" for p in contract.banned_patterns)
    min_w, max_w = contract.avg_sentence_words

    system_prompt = (
        "You are helping a Substack writer craft a warm, genuine share post to paste manually "
        "in a peer writer or practitioner community thread.\n\n"
        "STRICT RULES:\n"
        "- Match the exact audience of COMMUNITY (do NOT assume a gender-specific group unless "
        "COMMUNITY itself is explicitly one).\n"
        "- Sound like a real peer contributor who lifts up other writers, NEVER like a marketer.\n"
        "- Include ALL provided ingredients cleanly in 3 short paragraphs "
        "(under 150 words total):\n"
        "  1) A brief, human 1-sentence intro about the author (using AUTHOR BIO if provided).\n"
        "  2) A genuine shoutout to the INSPIRATION PIECE (exact title, author, and URL; NEVER "
        "invent or alter the URL or author). Skip this paragraph if INSPIRATION PIECE is None.\n"
        "  3) A punchy 1-2 sentence intro to the author's latest article + its link + one "
        "authentic discussion question.\n"
        f"- Target sentence cadence: {min_w:g}-{max_w:g} words/sentence.\n"
        f"- NEVER use these banned words: {banned_words}\n"
        f"- OBEY these banned pattern rules:\n{banned_rules}"
    )

    insp_block = "None"
    if inspiration is not None:
        insp_block = (
            f"Title: {inspiration.title}\n"
            f"Author: {inspiration.author or 'Unknown'}\n"
            f"Publication: {inspiration.publication}\n"
            f"URL: {inspiration.url}\n"
            f"Excerpt: {inspiration.excerpt[:300]}"
        )

    user_prompt = (
        f"COMMUNITY: {community_name}\n"
        f"RITUAL / THREAD: {ritual_name or 'Community share thread'}\n"
        f"COMMUNITY NOTES: {community_notes or 'Supportive peer writers'}\n"
        f"AUTHOR BIO: {author_bio or 'Not provided'}\n"
        f"INSPIRATION PIECE TO SHOUT OUT:\n{insp_block}\n\n"
        f"AUTHOR LATEST POST URL: {post_url or '[Paste your Substack link here]'}\n"
        f"EXTRA ANGLE HINT: {angle_hint or 'None'}\n\n"
        f"AUTHOR LATEST DRAFT EXCERPT:\n{draft_text[:2400]}\n\n"
        "Return blurb_text ready to copy-paste manually."
    )

    payload = await llm_client.complete_structured(
        tier="fast",
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_model=CommunityBlurbPayload,
        max_tokens=2048,
    )
    blurb = payload.blurb_text.strip()
    return CommunityBlurbResult(
        blurb_text=blurb,
        inspiration_used=inspiration,
        lint_violations=lint_text(blurb, contract),
        mode="llm",
        token_cost_usd=llm_client.cost_tracker.total_cost_usd,
    )
