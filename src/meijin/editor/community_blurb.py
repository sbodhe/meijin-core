"""Human-in-the-loop community share blurb helpers (deterministic + isolated LLM)."""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from meijin.linters.voice_linter import lint_text
from meijin.llm.client import LLMClient
from meijin.models.voice import LintViolation, VoiceContract

_IMAGE_LINE_RE = re.compile(r"^!\[[^\]]*\]\([^)]+\)\s*$")


class CommunityBlurbPayload(BaseModel):
    """Structured LLM output for a tailored community share blurb."""

    blurb_text: str = Field(..., min_length=1)
    conversation_question: str = Field(default="")


class CommunityBlurbResult(BaseModel):
    """Copy-paste ready blurb for manual sharing in a community thread."""

    blurb_text: str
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
) -> CommunityBlurbResult:
    """Build an authentic, zero-LLM share blurb ready for manual copy-paste."""
    title, first_para, pullquote = _extract_title_and_hook(draft_text)
    opener = (
        f"Happy {ritual_name}, everyone!"
        if ritual_name
        else f"Sharing my latest piece with the {community_name} community."
    )
    core_line = pullquote or first_para or f"I just published {title}."
    link_line = post_url.strip() or "[Paste your Substack post link here]"
    closing = (
        "Would love to hear how your team handles this, and I am reading through "
        "everyone else's posts in this thread too."
    )
    blurb = f"{opener}\n\nI just published \"{title}\". {core_line}\n\n{link_line}\n\n{closing}"
    return CommunityBlurbResult(
        blurb_text=blurb,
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
) -> CommunityBlurbResult:
    """Draft a warm, non-salesy community share blurb via isolated LLMClient."""
    banned_words = ", ".join(contract.banned_phrases)
    banned_rules = "\n".join(f"- [{p.id}] {p.message}" for p in contract.banned_patterns)
    min_w, max_w = contract.avg_sentence_words

    system_prompt = (
        "You are helping a Substack writer craft a short, warm, genuine share message to post "
        "manually in a peer writer community thread (e.g., Rise Together Thursday in Code Like A "
        "Girl Chat or She Writes AI).\n\n"
        "STRICT RULES:\n"
        "- Sound like a real peer contributor who gives back to the community, NEVER like a "
        "marketer or growth hacker.\n"
        "- Keep it to 3-4 short sentences (under 85 words total).\n"
        "- Include the post title, the core tension/takeaway from the draft, a placeholder or "
        "the provided post link, and a genuine question that invites discussion.\n"
        f"- Target sentence cadence: {min_w:g}-{max_w:g} words/sentence.\n"
        f"- NEVER use these banned words: {banned_words}\n"
        f"- OBEY these banned pattern rules:\n{banned_rules}"
    )

    user_prompt = (
        f"COMMUNITY: {community_name}\n"
        f"RITUAL / THREAD: {ritual_name or 'Community share thread'}\n"
        f"COMMUNITY NOTES: {community_notes or 'Supportive peer writers'}\n"
        f"POST URL: {post_url or '[Paste your Substack link here]'}\n"
        f"EXTRA ANGLE HINT: {angle_hint or 'None'}\n\n"
        f"DRAFT EXCERPT:\n{draft_text[:2400]}\n\n"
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
        lint_violations=lint_text(blurb, contract),
        mode="llm",
        token_cost_usd=llm_client.cost_tracker.total_cost_usd,
    )
