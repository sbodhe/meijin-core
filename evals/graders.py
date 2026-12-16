"""Deterministic graders and benchmark aggregation for Graph A evaluation runs."""

from __future__ import annotations

import re

from pydantic import BaseModel, Field, model_validator

from meijin.graphs.compile_graph import CompileResult
from meijin.linters.voice_linter import lint_text
from meijin.models.voice import VoiceContract

# Matches percentages, currency figures, latency/size/multiplier units, and multi-digit figures
# so numeric hallucinations like "10%" -> "100%" or "14ms" -> "140ms" are caught deterministically.
_QUANT_TOKEN_RE = re.compile(
    r"(?:\$[\d,]+(?:\.\d+)?[kKmMbB]?"
    r"|\b\d+(?:,\d{3})*(?:\.\d+)?%"
    r"|\b\d+(?:,\d{3})*(?:\.\d+)?(?:ms|us|ns|s|x|kb|mb|gb|tb)\b"
    r"|\b\d{2,}(?:,\d{3})*(?:\.\d+)?\b)",
    flags=re.IGNORECASE,
)


def _normalize_quant(token: str) -> str:
    return token.replace(",", "").strip().lower()


def extract_quantitative_tokens(text: str) -> list[str]:
    """Extract normalized quantitative tokens (percentages, currencies, units, multi-digit figs)."""
    return [_normalize_quant(m.group(0)) for m in _QUANT_TOKEN_RE.finditer(text)]


class CaseEvalResult(BaseModel):
    """Graded metrics for a single (contract, source_input) evaluation run."""

    profile_name: str
    input_name: str
    completed: bool = True
    error: str | None = None
    grounding_precision: float = Field(default=0.0, ge=0.0, le=1.0)
    citation_validity: float | None = Field(default=None, ge=0.0, le=1.0)
    claim_entailment_accuracy: float = Field(default=1.0, ge=0.0, le=1.0)
    factual_claim_coverage: float = Field(default=1.0, ge=0.0, le=1.0)
    unsupported_claim_rate: float = Field(default=0.0, ge=0.0, le=1.0)
    first_pass_lint_ok: bool
    final_pass_ok: bool
    retry_count: int = Field(..., ge=0)
    token_cost_usd: float = Field(..., ge=0.0)

    @model_validator(mode="after")
    def _sync_citation_validity(self) -> CaseEvalResult:
        if self.citation_validity is None:
            self.citation_validity = self.grounding_precision
        elif self.grounding_precision == 0.0 and self.citation_validity > 0.0:
            self.grounding_precision = self.citation_validity
        return self


class ProfileEvalSummary(BaseModel):
    """Aggregated benchmark metrics for a single VoiceContract profile."""

    profile_name: str
    case_count: int = Field(..., ge=1)
    completed_count: int = Field(..., ge=0)
    grounding_precision_pct: float = Field(..., ge=0.0, le=100.0)
    citation_validity_pct: float = Field(..., ge=0.0, le=100.0)
    claim_entailment_accuracy_pct: float = Field(..., ge=0.0, le=100.0)
    factual_claim_coverage_pct: float = Field(..., ge=0.0, le=100.0)
    unsupported_claim_rate_pct: float = Field(..., ge=0.0, le=100.0)
    first_pass_lint_rate_pct: float = Field(..., ge=0.0, le=100.0)
    final_pass_rate_pct: float = Field(..., ge=0.0, le=100.0)
    conditional_pass_rate_pct: float = Field(..., ge=0.0, le=100.0)
    avg_retries: float = Field(..., ge=0.0)
    avg_cost_usd: float = Field(..., ge=0.0)


def grade_citation_validity(result: CompileResult, source_text: str) -> float:
    """Compute fraction of cited claims whose exact_quote appears verbatim in source_text."""
    if not result.citations:
        return 0.0

    claims_by_id = {claim.id: claim for claim in result.claims}
    source_lower = source_text.lower()
    verified = 0

    for citation in result.citations:
        claim = claims_by_id.get(citation.claim_id)
        if claim is None:
            continue
        quote = claim.exact_quote.strip()
        if quote and (quote in source_text or quote.lower() in source_lower):
            verified += 1

    return verified / len(result.citations)


# Preserve legacy symbol name for backwards compatibility.
grade_grounding_precision = grade_citation_validity


def grade_claim_entailment(
    result: CompileResult,
    source_text: str,
) -> tuple[float, float]:
    """Deterministically verify quantitative entailment & unsupported claim rate.

    Returns (claim_entailment_accuracy, unsupported_claim_rate).
    Catches numeric hallucinations (e.g. source '10%' altered to draft '100%') even when the
    draft attaches a valid citation ID.
    """
    draft_quants = extract_quantitative_tokens(result.draft_text)
    source_quants = set(extract_quantitative_tokens(source_text))
    # Also allow normalized numbers from verified claim exact quotes
    for claim in result.claims:
        source_quants.update(extract_quantitative_tokens(claim.exact_quote))

    if draft_quants:
        supported = sum(1 for tok in draft_quants if tok in source_quants)
        numeric_entailment = supported / len(draft_quants)
        unsupported_rate = 1.0 - numeric_entailment
    else:
        numeric_entailment = 1.0 if result.citations else 0.0
        unsupported_rate = 0.0 if result.citations else 1.0

    # Combine with Graph A's semantic grounding verifier if it explicitly failed.
    if result.grounding_passed is False:
        numeric_entailment = min(numeric_entailment, 0.5)
        unsupported_rate = max(unsupported_rate, 0.5)

    return numeric_entailment, unsupported_rate


def grade_factual_claim_coverage(result: CompileResult) -> float:
    """Compute fraction of verified extracted claims actually cited in the final draft."""
    if not result.claims:
        return 0.0
    valid_ids = {claim.id for claim in result.claims}
    cited_valid = {cit.claim_id for cit in result.citations if cit.claim_id in valid_ids}
    return len(cited_valid) / len(valid_ids)


def grade_first_pass_lint(result: CompileResult) -> bool:
    """Return True if attempt 1 passed deterministic voice linting with 0 violations."""
    if not result.retry_log:
        return len(result.lint_violations) == 0
    return len(result.retry_log[0].lint_violations) == 0


def grade_final_pass(result: CompileResult, contract: VoiceContract) -> bool:
    """Return True if final status is passed and final draft has 0 deterministic lint violations."""
    if result.status != "passed":
        return False
    return len(lint_text(result.draft_text, contract)) == 0


def grade_compile_case(
    *,
    profile_name: str,
    input_name: str,
    result: CompileResult,
    source_text: str,
    contract: VoiceContract,
) -> CaseEvalResult:
    """Grade one Graph A compilation output across all 4 grounding metrics + voice gate."""
    citation_validity = grade_citation_validity(result, source_text)
    entailment_acc, unsupported_rate = grade_claim_entailment(result, source_text)
    coverage = grade_factual_claim_coverage(result)

    return CaseEvalResult(
        profile_name=profile_name,
        input_name=input_name,
        completed=True,
        error=None,
        grounding_precision=citation_validity,
        citation_validity=citation_validity,
        claim_entailment_accuracy=entailment_acc,
        factual_claim_coverage=coverage,
        unsupported_claim_rate=unsupported_rate,
        first_pass_lint_ok=grade_first_pass_lint(result),
        final_pass_ok=grade_final_pass(result, contract),
        retry_count=result.retry_count,
        token_cost_usd=result.token_cost_usd,
    )


def grade_failed_case(
    *,
    profile_name: str,
    input_name: str,
    error: str,
    token_cost_usd: float = 0.0,
) -> CaseEvalResult:
    """Record an errored case so failed runs are counted honestly in the overall denominator."""
    return CaseEvalResult(
        profile_name=profile_name,
        input_name=input_name,
        completed=False,
        error=error,
        grounding_precision=0.0,
        citation_validity=0.0,
        claim_entailment_accuracy=0.0,
        factual_claim_coverage=0.0,
        unsupported_claim_rate=1.0,
        first_pass_lint_ok=False,
        final_pass_ok=False,
        retry_count=0,
        token_cost_usd=token_cost_usd,
    )


def aggregate_profile_summary(
    profile_name: str,
    cases: list[CaseEvalResult],
) -> ProfileEvalSummary:
    """Aggregate case-level eval results with honest end-to-end and conditional denominators."""
    if not cases:
        raise ValueError(f"Cannot aggregate empty case list for profile '{profile_name}'.")

    total = len(cases)
    completed_cases = [c for c in cases if c.completed]
    completed_count = len(completed_cases)
    metric_pool = completed_cases or cases
    pool_len = len(metric_pool)

    cit_val_pct = (
        sum((c.citation_validity if c.citation_validity is not None else c.grounding_precision)
            for c in metric_pool)
        / pool_len
    ) * 100.0
    entail_pct = (sum(c.claim_entailment_accuracy for c in metric_pool) / pool_len) * 100.0
    cov_pct = (sum(c.factual_claim_coverage for c in metric_pool) / pool_len) * 100.0
    unsup_pct = (sum(c.unsupported_claim_rate for c in metric_pool) / pool_len) * 100.0

    # Honest end-to-end denominators include failed/errored cases; conditional uses completed only.
    first_pass_pct = (sum(1 for c in cases if c.first_pass_lint_ok) / total) * 100.0
    end_to_end_pass_pct = (sum(1 for c in cases if c.final_pass_ok) / total) * 100.0
    conditional_pass_pct = (
        (sum(1 for c in completed_cases if c.final_pass_ok) / completed_count) * 100.0
        if completed_count > 0
        else 0.0
    )
    avg_retries = sum(c.retry_count for c in metric_pool) / pool_len
    avg_cost = sum(c.token_cost_usd for c in cases) / total

    return ProfileEvalSummary(
        profile_name=profile_name,
        case_count=total,
        completed_count=completed_count,
        grounding_precision_pct=cit_val_pct,
        citation_validity_pct=cit_val_pct,
        claim_entailment_accuracy_pct=entail_pct,
        factual_claim_coverage_pct=cov_pct,
        unsupported_claim_rate_pct=unsup_pct,
        first_pass_lint_rate_pct=first_pass_pct,
        final_pass_rate_pct=end_to_end_pass_pct,
        conditional_pass_rate_pct=conditional_pass_pct,
        avg_retries=avg_retries,
        avg_cost_usd=avg_cost,
    )


def render_benchmark_table(summaries: list[ProfileEvalSummary]) -> str:
    """Render aggregated benchmark metrics as a Markdown table."""
    header = (
        "| Voice Profile | Completed | Citation Validity (%) | Claim Entailment (%) | "
        "Claim Coverage (%) | Unsupported Claim Rate (%) | 1st-Pass Lint (%) | "
        "End-to-End Pass (%) | Conditional Pass (%) | Avg Retries | Avg Cost ($) |"
    )
    lines = [
        header,
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for item in summaries:
        lines.append(
            f"| {item.profile_name} | {item.completed_count}/{item.case_count} | "
            f"{item.citation_validity_pct:.1f}% | "
            f"{item.claim_entailment_accuracy_pct:.1f}% | "
            f"{item.factual_claim_coverage_pct:.1f}% | "
            f"{item.unsupported_claim_rate_pct:.1f}% | "
            f"{item.first_pass_lint_rate_pct:.1f}% | "
            f"{item.final_pass_rate_pct:.1f}% | "
            f"{item.conditional_pass_rate_pct:.1f}% | "
            f"{item.avg_retries:.2f} | "
            f"${item.avg_cost_usd:.4f} |"
        )
    return "\n".join(lines)
