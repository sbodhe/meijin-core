"""Deterministic graders and benchmark aggregation for Graph A evaluation runs."""

from __future__ import annotations

from pydantic import BaseModel, Field

from meijin.graphs.compile_graph import CompileResult
from meijin.linters.voice_linter import lint_text
from meijin.models.voice import VoiceContract


class CaseEvalResult(BaseModel):
    """Graded metrics for a single (contract, source_input) evaluation run."""

    profile_name: str
    input_name: str
    grounding_precision: float = Field(..., ge=0.0, le=1.0)
    first_pass_lint_ok: bool
    final_pass_ok: bool
    retry_count: int = Field(..., ge=0)
    token_cost_usd: float = Field(..., ge=0.0)


class ProfileEvalSummary(BaseModel):
    """Aggregated benchmark metrics for a single VoiceContract profile."""

    profile_name: str
    case_count: int = Field(..., ge=1)
    grounding_precision_pct: float = Field(..., ge=0.0, le=100.0)
    first_pass_lint_rate_pct: float = Field(..., ge=0.0, le=100.0)
    final_pass_rate_pct: float = Field(..., ge=0.0, le=100.0)
    avg_retries: float = Field(..., ge=0.0)
    avg_cost_usd: float = Field(..., ge=0.0)


def grade_grounding_precision(result: CompileResult, source_text: str) -> float:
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
    """Grade one Graph A compilation output deterministically."""
    return CaseEvalResult(
        profile_name=profile_name,
        input_name=input_name,
        grounding_precision=grade_grounding_precision(result, source_text),
        first_pass_lint_ok=grade_first_pass_lint(result),
        final_pass_ok=grade_final_pass(result, contract),
        retry_count=result.retry_count,
        token_cost_usd=result.token_cost_usd,
    )


def aggregate_profile_summary(
    profile_name: str,
    cases: list[CaseEvalResult],
) -> ProfileEvalSummary:
    """Aggregate case-level eval results into the roadmap benchmark metrics."""
    if not cases:
        raise ValueError(f"Cannot aggregate empty case list for profile '{profile_name}'.")

    count = len(cases)
    grounding_pct = (sum(c.grounding_precision for c in cases) / count) * 100.0
    first_pass_pct = (sum(1 for c in cases if c.first_pass_lint_ok) / count) * 100.0
    final_pass_pct = (sum(1 for c in cases if c.final_pass_ok) / count) * 100.0
    avg_retries = sum(c.retry_count for c in cases) / count
    avg_cost = sum(c.token_cost_usd for c in cases) / count

    return ProfileEvalSummary(
        profile_name=profile_name,
        case_count=count,
        grounding_precision_pct=grounding_pct,
        first_pass_lint_rate_pct=first_pass_pct,
        final_pass_rate_pct=final_pass_pct,
        avg_retries=avg_retries,
        avg_cost_usd=avg_cost,
    )


def render_benchmark_table(summaries: list[ProfileEvalSummary]) -> str:
    """Render aggregated benchmark metrics as a Markdown table."""
    header = (
        "| Voice Profile | Cases | Grounding Precision (%) | "
        "Deterministic Linter First-Pass Rate (%) | Final Pass Rate (%) | "
        "Avg Retries | Avg Cost per Artifact ($) |"
    )
    lines = [
        header,
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for item in summaries:
        lines.append(
            f"| {item.profile_name} | {item.case_count} | "
            f"{item.grounding_precision_pct:.1f}% | "
            f"{item.first_pass_lint_rate_pct:.1f}% | "
            f"{item.final_pass_rate_pct:.1f}% | "
            f"{item.avg_retries:.2f} | "
            f"${item.avg_cost_usd:.4f} |"
        )
    return "\n".join(lines)
