"""Unit tests for Weekend 4 eval datasets, graders, runner, CLI, and README hygiene."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from typer.testing import CliRunner

from evals.graders import (
    CaseEvalResult,
    aggregate_profile_summary,
    grade_citation_validity,
    grade_claim_entailment,
    grade_factual_claim_coverage,
    grade_failed_case,
    grade_first_pass_lint,
    grade_grounding_precision,
    render_benchmark_table,
)
from evals.run_evals import discover_dataset, run_eval_suite
from meijin.cli import app
from meijin.graphs.compile_graph import ClaimCitation, CompileResult, RetryLogEntry
from meijin.ingest.parser import parse_source_file
from meijin.linters.voice_linter import load_voice_contract
from meijin.models.evidence import AtomicClaim
from meijin.models.voice import LintViolation

REPO_ROOT = Path(__file__).resolve().parents[1]
DATASET_DIR = REPO_ROOT / "evals" / "datasets"
runner = CliRunner()


def test_eval_dataset_has_at_least_ten_inputs_and_two_valid_contracts() -> None:
    inputs, contracts = discover_dataset(DATASET_DIR)
    assert len(inputs) >= 10
    assert len(contracts) == 2

    for input_path in inputs:
        parsed = parse_source_file(input_path)
        assert parsed.char_count > 50

    for contract_path in contracts:
        contract = load_voice_contract(contract_path)
        assert len(contract.banned_phrases) >= 15


def test_graders_math_and_table_rendering(tmp_path: Path) -> None:
    source_text = "Local SQLite reduced p95 latency from 184ms to 14ms."
    claim = AtomicClaim(
        id="clm-1",
        source_id="src-1",
        claim_text="Latency dropped to 14ms.",
        exact_quote="reduced p95 latency from 184ms to 14ms",
        char_offset=13,
        confidence=0.98,
    )
    compile_res = CompileResult(
        run_id="run-g1",
        status="passed",
        target_format="short_post",
        source_hash="a" * 64,
        artifact_path=tmp_path / "run-g1.md",
        draft_text="Local SQLite cut our p95 latency from 184ms down to 14ms.",
        claims=[claim],
        citations=[
            ClaimCitation(claim_id="clm-1", excerpt="184ms down to 14ms"),
            ClaimCitation(claim_id="clm-missing", excerpt="unverified"),
        ],
        retry_count=1,
        retry_log=[
            RetryLogEntry(
                attempt=1,
                lint_violations=[
                    LintViolation(
                        line_number=1,
                        rule_id="no_em_dash",
                        matched_text="—",
                        message="No em dash.",
                    )
                ],
                outcome="lint_failed",
            ),
            RetryLogEntry(attempt=2, lint_violations=[], grounding_passed=True, outcome="passed"),
        ],
        token_cost_usd=0.005,
    )

    assert grade_grounding_precision(compile_res, source_text) == pytest.approx(0.5)
    assert grade_first_pass_lint(compile_res) is False

    summary = aggregate_profile_summary(
        "analytical_engineer",
        [
            CaseEvalResult(
                profile_name="analytical_engineer",
                input_name="a.md",
                grounding_precision=1.0,
                first_pass_lint_ok=True,
                final_pass_ok=True,
                retry_count=0,
                token_cost_usd=0.004,
            ),
            CaseEvalResult(
                profile_name="analytical_engineer",
                input_name="b.md",
                grounding_precision=0.5,
                first_pass_lint_ok=False,
                final_pass_ok=True,
                retry_count=2,
                token_cost_usd=0.006,
            ),
        ],
    )
    assert summary.grounding_precision_pct == pytest.approx(75.0)
    assert summary.first_pass_lint_rate_pct == pytest.approx(50.0)
    assert summary.final_pass_rate_pct == pytest.approx(100.0)
    assert summary.avg_retries == pytest.approx(1.0)
    assert summary.avg_cost_usd == pytest.approx(0.005)

    table = render_benchmark_table([summary])
    assert "Citation Validity (%)" in table
    assert "Claim Entailment (%)" in table
    assert "End-to-End Pass (%)" in table
    assert "75.0%" in table
    assert "$0.0050" in table


def test_claim_entailment_catches_numeric_hallucination_despite_valid_citation(
    tmp_path: Path,
) -> None:
    """Catch 'Revenue increased by 10%' -> 'Revenue increased by 100%' even with valid citation."""
    source_text = "Q4 revenue increased by 10% after onboarding improvements."
    claim = AtomicClaim(
        id="clm-rev",
        source_id="src-rev",
        claim_text="Revenue increased by 10%.",
        exact_quote="revenue increased by 10%",
        char_offset=3,
        confidence=0.99,
    )
    hallucinated = CompileResult(
        run_id="run-halluc",
        status="passed",
        target_format="short_post",
        source_hash="b" * 64,
        artifact_path=tmp_path / "run-halluc.md",
        draft_text="Our Q4 revenue increased by 100% after shipping onboarding fixes.",
        claims=[claim],
        citations=[ClaimCitation(claim_id="clm-rev", excerpt="revenue increased by 100%")],
        grounding_passed=True,
        retry_count=0,
        token_cost_usd=0.003,
    )

    assert grade_citation_validity(hallucinated, source_text) == pytest.approx(1.0)
    entailment, unsupported = grade_claim_entailment(hallucinated, source_text)
    assert entailment == pytest.approx(0.0)
    assert unsupported == pytest.approx(1.0)
    assert grade_factual_claim_coverage(hallucinated) == pytest.approx(1.0)


def test_failed_case_counted_in_end_to_end_denominator() -> None:
    summary = aggregate_profile_summary(
        "analytical_engineer",
        [
            CaseEvalResult(
                profile_name="analytical_engineer",
                input_name="ok.md",
                completed=True,
                grounding_precision=1.0,
                claim_entailment_accuracy=1.0,
                factual_claim_coverage=1.0,
                unsupported_claim_rate=0.0,
                first_pass_lint_ok=True,
                final_pass_ok=True,
                retry_count=0,
                token_cost_usd=0.004,
            ),
            grade_failed_case(
                profile_name="analytical_engineer",
                input_name="boom.md",
                error="Invalid JSON truncation",
                token_cost_usd=0.002,
            ),
        ],
    )
    assert summary.case_count == 2
    assert summary.completed_count == 1
    assert summary.final_pass_rate_pct == pytest.approx(50.0)
    assert summary.conditional_pass_rate_pct == pytest.approx(100.0)
    assert summary.avg_cost_usd == pytest.approx(0.003)


def test_run_eval_suite_and_cli_eval_mock_mode(tmp_path: Path) -> None:
    results_file = tmp_path / "eval_out.json"
    summaries, table = asyncio.run(
        run_eval_suite(dataset_dir=DATASET_DIR, mode="mock", results_path=results_file)
    )
    assert len(summaries) == 2
    assert results_file.exists()
    assert all(s.case_count == 10 for s in summaries)
    assert all(s.completed_count == 10 for s in summaries)
    assert all(s.citation_validity_pct == 100.0 for s in summaries)
    assert all(s.claim_entailment_accuracy_pct == 100.0 for s in summaries)
    assert all(s.final_pass_rate_pct == 100.0 for s in summaries)
    assert "analytical_engineer" in table
    assert "direct_operator" in table

    cli_res = runner.invoke(
        app,
        ["eval", "--dataset", str(DATASET_DIR), "--mode", "mock"],
    )
    assert cli_res.exit_code == 0, cli_res.stdout
    assert "Citation Validity (%)" in cli_res.stdout


def test_readme_has_required_sections_and_zero_em_dashes() -> None:
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert "\u2014" not in readme
    assert "## Architecture" in readme
    assert "## Eval Benchmark Table" in readme
    assert "## 60-Second Quickstart" in readme
    assert "## Design Decisions & Trade-offs" in readme
