"""Graph A: Grounded compilation async state machine."""

from __future__ import annotations

import asyncio
import json
import uuid
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from meijin.graphs.stance_graph import (
    DEFAULT_CONFLICT_SIMILARITY,
    classify_stance_relation,
)
from meijin.ingest.parser import ParsedSource
from meijin.linters.voice_linter import lint_text
from meijin.llm.client import LLMClient
from meijin.models.evidence import AtomicClaim
from meijin.models.voice import LintViolation, VoiceContract
from meijin.storage.db import Database

TargetFormat = Literal["short_post", "long_post", "carousel", "thread"]

DEFAULT_DRAFTS_DIR = Path(".meijin/drafts")
MAX_RETRIES = 3
REPETITION_SIMILARITY_THRESHOLD = 0.88

FORMAT_GUIDELINES: dict[TargetFormat, str] = {
    "short_post": (
        "150-250 words, paragraph format, no hashtags, strong opening hook, "
        "end with a sharp insight or open question."
    ),
    "long_post": (
        "400-600 words, short paragraphs separated by blank lines, "
        "concrete evidence from claims, end with a clear takeaway."
    ),
    "carousel": (
        "6 slides formatted as 'Slide N: <heading (max 6 words)>' followed by 2-3 crisp sentences. "
        "Slide 1 hooks the reader; Slide 6 delivers the key takeaway."
    ),
    "thread": (
        "5-7 numbered posts ('1/ ...', '2/ ...'), each 1-3 short sentences, "
        "progressive argument grounded strictly in the provided claims."
    ),
}


class ExtractedClaimsPayload(BaseModel):
    """Structured response schema for the EXTRACT node."""

    claims: list[AtomicClaim] = Field(default_factory=list)


class ClaimCitation(BaseModel):
    """Links a drafted statement back to a grounded AtomicClaim."""

    claim_id: str = Field(..., min_length=1)
    excerpt: str = Field(..., min_length=1)


class DraftPayload(BaseModel):
    """Structured response schema for the DRAFT node."""

    draft_text: str = Field(..., min_length=1)
    citations: list[ClaimCitation] = Field(default_factory=list)


class CriticResult(BaseModel):
    """Structured response schema for the voice rubric critic."""

    score: float = Field(..., ge=0.0, le=1.0)
    feedback: list[str] = Field(default_factory=list)


class GroundingResult(BaseModel):
    """Structured response schema for the grounding verifier."""

    passed: bool
    cited_claim_ids: list[str] = Field(default_factory=list)
    ungrounded_claims: list[str] = Field(default_factory=list)


class StanceHint(BaseModel):
    """Repetition warning or evolution hook injected from stance memory."""

    kind: Literal["repetition", "evolution_hook"]
    stance_id: str
    similarity: float = Field(..., ge=0.0, le=1.0)
    message: str


class RetryLogEntry(BaseModel):
    """Structured audit record for a single DRAFT -> LINT -> CRITIC attempt."""

    attempt: int = Field(..., ge=1)
    lint_violations: list[LintViolation] = Field(default_factory=list)
    grounding_passed: bool | None = None
    critic_score: float | None = None
    outcome: str


class CompileResult(BaseModel):
    """Final output and audit trail of a Graph A compilation run."""

    run_id: str
    status: Literal["passed", "max_retries_reached"]
    target_format: TargetFormat
    source_hash: str
    artifact_path: Path
    draft_text: str
    claims: list[AtomicClaim]
    citations: list[ClaimCitation]
    stance_hints: list[StanceHint] = Field(default_factory=list)
    lint_violations: list[LintViolation] = Field(default_factory=list)
    critic_score: float | None = None
    grounding_passed: bool | None = None
    retry_count: int = Field(default=0, ge=0)
    retry_log: list[RetryLogEntry] = Field(default_factory=list)
    token_cost_usd: float = Field(default=0.0, ge=0.0)


def verify_extracted_claims(
    claims: list[AtomicClaim],
    source_text: str,
    source_id: str,
) -> list[AtomicClaim]:
    """Deterministically verify exact_quote presence and normalize char_offset."""
    verified: list[AtomicClaim] = []
    for claim in claims:
        quote = claim.exact_quote.strip()
        if not quote:
            continue
        offset = source_text.find(quote)
        if offset == -1:
            # Case-insensitive fallback while preserving verbatim slice from source_text.
            lower_offset = source_text.lower().find(quote.lower())
            if lower_offset == -1:
                continue
            offset = lower_offset
            quote = source_text[offset : offset + len(quote)]
        verified.append(
            claim.model_copy(
                update={
                    "source_id": source_id,
                    "exact_quote": quote,
                    "char_offset": offset,
                }
            )
        )
    return verified


async def _extract_node(
    source: ParsedSource,
    llm_client: LLMClient,
) -> list[AtomicClaim]:
    system_prompt = (
        "You extract verifiable atomic claims from source documents. "
        "Every claim MUST include an exact_quote copied verbatim from the source "
        "(max 40 words) and its 0-based char_offset. Do not invent facts."
    )
    user_prompt = (
        f"SOURCE_ID: {source.artifact.id}\n"
        f"SOURCE_TEXT:\n{source.raw_text}\n\n"
        "Extract 3-10 high-signal atomic claims grounded verbatim in SOURCE_TEXT."
    )
    payload = await llm_client.complete_structured(
        tier="fast",
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_model=ExtractedClaimsPayload,
        max_tokens=8192,
    )
    return verify_extracted_claims(payload.claims, source.raw_text, source.artifact.id)


async def _stance_check_node(
    claims: list[AtomicClaim],
    db: Database,
    llm_client: LLMClient,
) -> list[StanceHint]:
    """Query active stances via sqlite-vec and return repetition warnings or evolution hooks."""
    if not claims or not db.list_stances(status="active"):
        return []

    query_text = " ".join(claim.claim_text for claim in claims)
    query_embedding = await llm_client.embed(query_text)
    matches = db.search_stances_vector(query_embedding, status="active", limit=5)

    hints: list[StanceHint] = []
    for match in matches:
        similarity = float(match.get("similarity", 0.0))
        if similarity <= DEFAULT_CONFLICT_SIMILARITY:
            continue

        stance_id = str(match["id"])
        existing_summary = str(match["position_summary"])
        resolution = await classify_stance_relation(
            new_position=query_text,
            existing_position=existing_summary,
            llm_client=llm_client,
        )

        if resolution.relation == "contradicts":
            hints.append(
                StanceHint(
                    kind="evolution_hook",
                    stance_id=stance_id,
                    similarity=min(max(similarity, 0.0), 1.0),
                    message=(
                        f"New claims contradict prior stance ({existing_summary}). "
                        f"Frame this explicitly as an evolution in thinking: {resolution.rationale}"
                    ),
                )
            )
        elif similarity > REPETITION_SIMILARITY_THRESHOLD:
            hints.append(
                StanceHint(
                    kind="repetition",
                    stance_id=stance_id,
                    similarity=min(max(similarity, 0.0), 1.0),
                    message=(
                        f"High overlap ({similarity:.2f}) with active stance ({existing_summary}). "
                        "Bring a fresh angle or concrete new evidence instead of repeating it."
                    ),
                )
            )

    return hints


async def _draft_node(
    *,
    claims: list[AtomicClaim],
    contract: VoiceContract,
    target_format: TargetFormat,
    stance_hints: list[StanceHint],
    prior_violations: list[LintViolation],
    prior_feedback: list[str],
    prior_ungrounded: list[str],
    llm_client: LLMClient,
) -> DraftPayload:
    banned_words = ", ".join(contract.banned_phrases)
    banned_rules = "\n".join(f"- [{p.id}] {p.message}" for p in contract.banned_patterns)
    structural = "\n".join(f"- {rule}" for rule in contract.structural_rules)
    claims_json = json.dumps([c.model_dump(mode="json") for c in claims], indent=2)

    system_prompt = (
        "You are an expert technical writer drafting publishable content strictly from "
        "verified atomic claims. Write in first person as the author. Never invent facts, "
        "metrics, or examples not present in the claims.\n\n"
        f"TARGET FORMAT ({target_format}): {FORMAT_GUIDELINES[target_format]}\n"
        f"CADENCE: average {contract.avg_sentence_words[0]:g}-{contract.avg_sentence_words[1]:g} "
        f"words/sentence; max {contract.max_paragraph_lines} lines per paragraph.\n"
        f"BANNED PHRASES: {banned_words}\n"
        f"BANNED PATTERNS:\n{banned_rules}\n"
        f"STRUCTURAL RULES:\n{structural}"
    )

    feedback_blocks: list[str] = []
    if stance_hints:
        hints_text = "\n".join(f"- [{h.kind}] {h.message}" for h in stance_hints)
        feedback_blocks.append(f"STANCE MEMORY GUIDANCE:\n{hints_text}")
    if prior_violations:
        viol_text = "\n".join(
            f"- line {v.line_number} [{v.rule_id}] {v.matched_text!r}: {v.message}"
            for v in prior_violations
        )
        feedback_blocks.append(f"FIX THESE EXACT LINTER VIOLATIONS:\n{viol_text}")
    if prior_ungrounded:
        ung_text = "\n".join(f"- {item}" for item in prior_ungrounded)
        feedback_blocks.append(f"REMOVE OR RE-GROUND THESE UNSUPPORTED CLAIMS:\n{ung_text}")
    if prior_feedback:
        fb_text = "\n".join(f"- {item}" for item in prior_feedback)
        feedback_blocks.append(f"ADDRESS THIS RUBRIC FEEDBACK:\n{fb_text}")

    extra_guidance = ("\n\n" + "\n\n".join(feedback_blocks)) if feedback_blocks else ""
    user_prompt = (
        f"VERIFIED ATOMIC CLAIMS:\n{claims_json}\n\n"
        f"Generate a {target_format} draft using ONLY these claims, and list each cited "
        f"claim_id with the corresponding draft excerpt.{extra_guidance}"
    )
    return await llm_client.complete_structured(
        tier="frontier",
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_model=DraftPayload,
        max_tokens=16384,
    )


async def _critic_and_verify_node(
    *,
    draft: DraftPayload,
    claims: list[AtomicClaim],
    contract: VoiceContract,
    llm_client: LLMClient,
) -> tuple[CriticResult, GroundingResult]:
    structural = "\n".join(f"- {rule}" for rule in contract.structural_rules)
    claims_json = json.dumps([c.model_dump(mode="json") for c in claims], indent=2)
    citations_json = json.dumps([c.model_dump(mode="json") for c in draft.citations], indent=2)

    critic_coro = llm_client.complete_structured(
        tier="fast",
        system_prompt=(
            "You are a strict voice rubric critic. Score the draft from 0.0 to 1.0 against "
            "the structural rules and provide concrete, actionable feedback."
        ),
        user_prompt=(
            f"STRUCTURAL RULES:\n{structural}\n\n"
            f"DRAFT:\n{draft.draft_text}\n\n"
            "Score adherence to the structural rules (0.0-1.0)."
        ),
        response_model=CriticResult,
        max_tokens=4096,
    )

    grounding_coro = llm_client.complete_structured(
        tier="fast",
        system_prompt=(
            "You are a strict fact-grounding verifier. Check whether every factual claim "
            "in the draft maps to a valid AtomicClaim.id from the verified claims list."
        ),
        user_prompt=(
            f"VERIFIED CLAIMS:\n{claims_json}\n\n"
            f"DRAFT:\n{draft.draft_text}\n\n"
            f"DECLARED CITATIONS:\n{citations_json}\n\n"
            "Verify grounding. Set passed=false if any factual claim lacks a matching claim_id."
        ),
        response_model=GroundingResult,
        max_tokens=4096,
    )

    critic, grounding = await asyncio.gather(critic_coro, grounding_coro)

    # Deterministic check: cited claim IDs must actually exist in extracted claims.
    valid_ids = {c.id for c in claims}
    declared_ids = {c.claim_id for c in draft.citations}
    all_cited = set(grounding.cited_claim_ids) | declared_ids
    invalid_ids = sorted(all_cited - valid_ids)
    if invalid_ids:
        grounding = grounding.model_copy(
            update={
                "passed": False,
                "ungrounded_claims": [
                    *grounding.ungrounded_claims,
                    *[f"Unknown claim_id referenced: {cid}" for cid in invalid_ids],
                ],
            }
        )
    elif valid_ids and not (all_cited & valid_ids):
        grounding = grounding.model_copy(
            update={
                "passed": False,
                "ungrounded_claims": [
                    *grounding.ungrounded_claims,
                    "Draft cited zero verified AtomicClaim IDs.",
                ],
            }
        )

    return critic, grounding


def _render_review_markdown(result: CompileResult) -> str:
    claim_map = {c.id: c for c in result.claims}
    critic_display = result.critic_score if result.critic_score is not None else "n/a"
    lines = [
        f"# Draft Review: {result.run_id}",
        "",
        f"- **Status:** `{result.status}`",
        f"- **Format:** `{result.target_format}`",
        f"- **Source SHA-256:** `{result.source_hash}`",
        f"- **Critic Score:** `{critic_display}`",
        f"- **Grounding Passed:** `{result.grounding_passed}`",
        f"- **Retries:** `{result.retry_count}`",
        f"- **Total Cost (USD):** `${result.token_cost_usd:.6f}`",
        "",
        "## Draft",
        "",
        result.draft_text,
        "",
        "## Inline Citation Map",
        "",
    ]

    if result.citations:
        for citation in result.citations:
            claim = claim_map.get(citation.claim_id)
            if claim:
                lines.append(
                    f"- **`{citation.claim_id}`** (offset {claim.char_offset}): "
                    f'"{claim.exact_quote}" -> {citation.excerpt}'
                )
            else:
                lines.append(f"- **`{citation.claim_id}`**: {citation.excerpt}")
    else:
        lines.append("- No citations recorded.")

    if result.stance_hints:
        lines.extend(["", "## Stance Memory Notes", ""])
        for hint in result.stance_hints:
            lines.append(
                f"- **[{hint.kind}]** `{hint.stance_id}` "
                f"(sim={hint.similarity:.2f}): {hint.message}"
            )

    lines.extend(["", "## Retry Log", ""])
    for entry in result.retry_log:
        lines.append(
            f"- Attempt {entry.attempt}: outcome=`{entry.outcome}`, "
            f"lint_violations={len(entry.lint_violations)}, "
            f"grounding_passed={entry.grounding_passed}, "
            f"critic_score={entry.critic_score}"
        )

    return "\n".join(lines).rstrip() + "\n"


async def run_compile_graph(
    *,
    source: ParsedSource,
    contract: VoiceContract,
    target_format: TargetFormat,
    db: Database,
    llm_client: LLMClient,
    drafts_dir: Path | str = DEFAULT_DRAFTS_DIR,
    max_retries: int = MAX_RETRIES,
    run_id: str | None = None,
) -> CompileResult:
    """Execute Graph A: EXTRACT -> STANCE_CHECK -> DRAFT -> LINT -> CRITIC -> CHECKPOINT."""
    active_run_id = run_id or f"run-{uuid.uuid4().hex[:12]}"

    # 1. EXTRACT
    claims = await _extract_node(source, llm_client)

    # 2. STANCE_CHECK
    stance_hints = await _stance_check_node(claims, db, llm_client)

    retry_count = 0
    retry_log: list[RetryLogEntry] = []
    prior_violations: list[LintViolation] = []
    prior_feedback: list[str] = []
    prior_ungrounded: list[str] = []

    latest_draft = DraftPayload(draft_text="(no draft generated)", citations=[])
    latest_violations: list[LintViolation] = []
    latest_critic: CriticResult | None = None
    latest_grounding: GroundingResult | None = None
    final_status: Literal["passed", "max_retries_reached"] = "max_retries_reached"

    while True:
        attempt = retry_count + 1

        # 3. DRAFT
        latest_draft = await _draft_node(
            claims=claims,
            contract=contract,
            target_format=target_format,
            stance_hints=stance_hints,
            prior_violations=prior_violations,
            prior_feedback=prior_feedback,
            prior_ungrounded=prior_ungrounded,
            llm_client=llm_client,
        )

        # 4. LINT (deterministic, 0 LLM calls)
        latest_violations = lint_text(latest_draft.draft_text, contract)

        if latest_violations:
            latest_critic = None
            latest_grounding = None
            retry_log.append(
                RetryLogEntry(
                    attempt=attempt,
                    lint_violations=latest_violations,
                    grounding_passed=None,
                    critic_score=None,
                    outcome="lint_failed",
                )
            )
            # 6. RETRY_GATE (bypassing CRITIC_AND_VERIFY on deterministic lint failure)
            if retry_count >= max_retries:
                final_status = "max_retries_reached"
                break
            retry_count += 1
            prior_violations = latest_violations
            prior_feedback = []
            prior_ungrounded = []
            continue

        # 5. CRITIC_AND_VERIFY (parallel LLM checks)
        latest_critic, latest_grounding = await _critic_and_verify_node(
            draft=latest_draft,
            claims=claims,
            contract=contract,
            llm_client=llm_client,
        )

        critic_ok = latest_critic.score >= contract.rubric_threshold
        grounding_ok = latest_grounding.passed

        if critic_ok and grounding_ok:
            retry_log.append(
                RetryLogEntry(
                    attempt=attempt,
                    lint_violations=[],
                    grounding_passed=True,
                    critic_score=latest_critic.score,
                    outcome="passed",
                )
            )
            final_status = "passed"
            break

        outcome = "grounding_failed" if not grounding_ok else "critic_below_threshold"
        retry_log.append(
            RetryLogEntry(
                attempt=attempt,
                lint_violations=[],
                grounding_passed=grounding_ok,
                critic_score=latest_critic.score,
                outcome=outcome,
            )
        )

        # 6. RETRY_GATE
        if retry_count >= max_retries:
            final_status = "max_retries_reached"
            break

        retry_count += 1
        prior_violations = []
        prior_feedback = latest_critic.feedback if not critic_ok else []
        prior_ungrounded = latest_grounding.ungrounded_claims if not grounding_ok else []

    # 7. CHECKPOINT
    out_dir = Path(drafts_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    artifact_path = out_dir / f"{active_run_id}.md"

    result = CompileResult(
        run_id=active_run_id,
        status=final_status,
        target_format=target_format,
        source_hash=source.sha256,
        artifact_path=artifact_path,
        draft_text=latest_draft.draft_text,
        claims=claims,
        citations=latest_draft.citations,
        stance_hints=stance_hints,
        lint_violations=latest_violations,
        critic_score=latest_critic.score if latest_critic else None,
        grounding_passed=latest_grounding.passed if latest_grounding else None,
        retry_count=retry_count,
        retry_log=retry_log,
        token_cost_usd=llm_client.cost_tracker.total_cost_usd,
    )

    citations_payload = [c.model_dump(mode="json") for c in result.citations]
    db.save_draft_run(
        run_id=result.run_id,
        source_hash=result.source_hash,
        status=result.status,
        draft_text=result.draft_text,
        citations=citations_payload,
        critic_score=result.critic_score,
        retry_count=result.retry_count,
        token_cost_usd=result.token_cost_usd,
    )
    artifact_path.write_text(_render_review_markdown(result), encoding="utf-8")
    return result
