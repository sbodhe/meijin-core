"""Unit tests for Weekend 4 eval datasets, graders, runner, CLI, and README hygiene."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from typer.testing import CliRunner

from evals.graders import (
    CaseEvalResult,
    aggregate_profile_summary,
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
    assert "Grounding Precision (%)" in table
    assert "75.0%" in table
    assert "$0.0050" in table


def test_run_eval_suite_and_cli_eval_mock_mode() -> None:
    summaries, table = asyncio.run(run_eval_suite(dataset_dir=DATASET_DIR, mode="mock"))
    assert len(summaries) == 2
    assert all(s.case_count == 10 for s in summaries)
    assert all(s.grounding_precision_pct == 100.0 for s in summaries)
    assert all(s.final_pass_rate_pct == 100.0 for s in summaries)
    assert "analytical_engineer" in table
    assert "direct_operator" in table

    cli_res = runner.invoke(
        app,
        ["eval", "--dataset", str(DATASET_DIR), "--mode", "mock"],
    )
    assert cli_res.exit_code == 0, cli_res.stdout
    assert "Grounding Precision (%)" in cli_res.stdout


def test_readme_has_required_sections_and_zero_em_dashes() -> None:
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert "\u2014" not in readme
    assert "## Architecture" in readme
    assert "## Eval Benchmark Table" in readme
    assert "## 60-Second Quickstart" in readme
    assert "## Design Decisions & Trade-offs" in readme
