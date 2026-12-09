"""Unit tests for the Typer CLI commands (meijin init and meijin lint)."""

from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from meijin.cli import app

runner = CliRunner()


def test_cli_init_creates_db_and_contract(tmp_path: Path) -> None:
    db_path = tmp_path / ".meijin" / "store.db"
    contract_path = tmp_path / "voice_contract.yaml"

    result = runner.invoke(
        app,
        ["init", "--db-path", str(db_path), "--contract", str(contract_path)],
    )
    assert result.exit_code == 0
    assert db_path.exists()
    assert contract_path.exists()
    assert "Wrote default voice contract" in result.stdout

    # Second run without --force preserves existing contract
    second = runner.invoke(
        app,
        ["init", "--db-path", str(db_path), "--contract", str(contract_path)],
    )
    assert second.exit_code == 0
    assert "already exists" in second.stdout


def test_cli_lint_passes_on_clean_draft_and_fails_on_violations(tmp_path: Path) -> None:
    contract_path = tmp_path / "voice_contract.yaml"
    runner.invoke(
        app,
        ["init", "--db-path", str(tmp_path / "store.db"), "--contract", str(contract_path)],
    )

    clean_draft = tmp_path / "clean.md"
    clean_draft.write_text(
        "Most engineering teams skip deterministic linting and rely on slow prompt loops.\n"
        "Running local regex rules catches drift in milliseconds without spending tokens.\n",
        encoding="utf-8",
    )
    clean_result = runner.invoke(
        app,
        ["lint", str(clean_draft), "--contract", str(contract_path)],
    )
    assert clean_result.exit_code == 0
    assert "0 voice violations" in clean_result.stdout

    bad_draft = tmp_path / "bad.md"
    bad_draft.write_text(
        "In today's world, teams leverage robust tools — seamlessly improving output.\n",
        encoding="utf-8",
    )
    bad_result = runner.invoke(
        app,
        ["lint", str(bad_draft), "--contract", str(contract_path)],
    )
    assert bad_result.exit_code == 1
    assert "no_em_dash" in bad_result.stdout
    assert "banned_phrase" in bad_result.stdout
    assert "no_filler_opener" in bad_result.stdout
