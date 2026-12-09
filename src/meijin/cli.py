"""Typer CLI entry point for meijin-core."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from meijin.linters.voice_linter import (
    DEFAULT_CONTRACT_PATH,
    lint_file,
    load_voice_contract,
    write_default_voice_contract,
)
from meijin.storage.db import DEFAULT_DB_PATH, Database

app = typer.Typer(
    name="meijin",
    help="Deterministic voice linting, grounded compilation, stance memory, and attribution.",
    no_args_is_help=True,
)


@app.command()
def init(
    db_path: Annotated[
        Path,
        typer.Option("--db-path", help="Path to local SQLite store."),
    ] = DEFAULT_DB_PATH,
    contract: Annotated[
        Path,
        typer.Option("--contract", help="Path to write default voice_contract.yaml."),
    ] = DEFAULT_CONTRACT_PATH,
    force: Annotated[
        bool,
        typer.Option("--force", help="Overwrite existing voice_contract.yaml if present."),
    ] = False,
) -> None:
    """Initialize .meijin/store.db and write default voice_contract.yaml."""
    db = Database(db_path)
    db.migrate()
    typer.echo(f"Initialized SQLite store at {db_path}")

    wrote_contract = write_default_voice_contract(contract, force=force)
    if wrote_contract:
        typer.echo(f"Wrote default voice contract to {contract}")
    else:
        typer.echo(f"Voice contract already exists at {contract} (use --force to overwrite)")


@app.command()
def lint(
    draft_file: Annotated[
        Path,
        typer.Argument(exists=True, file_okay=True, dir_okay=False, readable=True),
    ],
    contract: Annotated[
        Path,
        typer.Option(
            "--contract",
            exists=True,
            file_okay=True,
            dir_okay=False,
            readable=True,
            help="Path to voice_contract.yaml.",
        ),
    ] = DEFAULT_CONTRACT_PATH,
) -> None:
    """Run deterministic voice linter on a draft file (0 LLM calls)."""
    voice_contract = load_voice_contract(contract)
    violations = lint_file(draft_file, voice_contract)

    if not violations:
        typer.echo(f"OK: 0 voice violations in {draft_file}")
        raise typer.Exit(code=0)

    typer.echo(f"FAIL: {len(violations)} voice violation(s) in {draft_file}:")
    for violation in violations:
        typer.echo(
            f"  line {violation.line_number} [{violation.rule_id}] "
            f"{violation.matched_text!r}: {violation.message}"
        )
    raise typer.Exit(code=1)


if __name__ == "__main__":
    app()
