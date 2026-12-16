"""Zero-network unit tests for the human-labeled Stance Memory benchmark."""

from __future__ import annotations

import asyncio
from pathlib import Path

from typer.testing import CliRunner

from evals.stance_eval import DEFAULT_STANCE_BENCHMARK_PATH, run_stance_benchmark
from meijin.cli import app

runner = CliRunner()


def test_stance_benchmark_mock_mode_and_cli() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    bench_path = repo_root / DEFAULT_STANCE_BENCHMARK_PATH
    assert bench_path.exists()

    summary, table = asyncio.run(run_stance_benchmark(benchmark_path=bench_path, mode="mock"))
    assert summary.pair_cases == 10
    assert summary.completed_cases == 10
    assert summary.relation_accuracy_pct == 100.0
    assert summary.evolution_transition_accuracy_pct == 100.0
    assert summary.context_scoped_false_contradiction_pct == 0.0
    assert summary.double_evolution_pass_pct == 100.0
    assert "Context-Scoped False Contradictions (%)" in table
    assert "Double-Evolution Integrity (%)" in table

    cli_res = runner.invoke(app, ["eval-stances", "--mode", "mock"])
    assert cli_res.exit_code == 0, cli_res.stdout
    assert "Relation Accuracy (%)" in cli_res.stdout
