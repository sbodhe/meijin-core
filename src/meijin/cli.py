"""Typer CLI entry point for meijin-core."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Annotated, Literal, cast

import typer

from evals.run_evals import EvalMode, run_eval_suite
from meijin.graphs.attribution_graph import format_lift_table, run_attribution_graph
from meijin.graphs.compile_graph import DEFAULT_DRAFTS_DIR, TargetFormat, run_compile_graph
from meijin.graphs.stance_graph import run_stance_graph
from meijin.ingest.parser import parse_source_file
from meijin.linters.voice_linter import (
    DEFAULT_CONTRACT_PATH,
    lint_file,
    load_voice_contract,
    write_default_voice_contract,
)
from meijin.llm.client import LLMClient
from meijin.storage.db import DEFAULT_DB_PATH, Database

_VALID_FORMATS = ("short_post", "long_post", "carousel", "thread")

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


@app.command(name="compile")
def compile_draft(
    source_file: Annotated[
        Path,
        typer.Argument(exists=True, file_okay=True, dir_okay=False, readable=True),
    ],
    format_: Annotated[
        str,
        typer.Option(
            "--format",
            help="Target format: short_post | long_post | carousel | thread.",
        ),
    ] = "short_post",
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
    db_path: Annotated[
        Path,
        typer.Option("--db-path", help="Path to local SQLite store."),
    ] = DEFAULT_DB_PATH,
    drafts_dir: Annotated[
        Path,
        typer.Option("--drafts-dir", help="Directory for Markdown review artifacts."),
    ] = DEFAULT_DRAFTS_DIR,
    fast_model: Annotated[
        str | None,
        typer.Option("--fast-model", help="Override fast LiteLLM model."),
    ] = None,
    frontier_model: Annotated[
        str | None,
        typer.Option("--frontier-model", help="Override frontier LiteLLM model."),
    ] = None,
) -> None:
    """Run Graph A grounded compilation pipeline and checkpoint to SQLite."""
    if format_ not in _VALID_FORMATS:
        valid_str = ", ".join(_VALID_FORMATS)
        typer.echo(f"Error: Invalid --format '{format_}'. Choose from: {valid_str}", err=True)
        raise typer.Exit(code=2)

    target_format = cast(Literal["short_post", "long_post", "carousel", "thread"], format_)
    parsed = parse_source_file(source_file)
    voice_contract = load_voice_contract(contract)
    db = Database(db_path)
    db.migrate()
    llm_client = LLMClient(fast_model=fast_model, frontier_model=frontier_model)

    result = asyncio.run(
        run_compile_graph(
            source=parsed,
            contract=voice_contract,
            target_format=cast(TargetFormat, target_format),
            db=db,
            llm_client=llm_client,
            drafts_dir=drafts_dir,
        )
    )
    typer.echo(
        f"Compiled {result.run_id} ({result.status}) -> {result.artifact_path} | "
        f"critic={result.critic_score} retries={result.retry_count} "
        f"cost=${result.token_cost_usd:.6f}"
    )


@app.command()
def publish(
    run_id: Annotated[str, typer.Argument(help="Draft run_id to mark published.")],
    db_path: Annotated[
        Path,
        typer.Option("--db-path", help="Path to local SQLite store."),
    ] = DEFAULT_DB_PATH,
    fast_model: Annotated[
        str | None,
        typer.Option("--fast-model", help="Override fast LiteLLM model."),
    ] = None,
    embedding_model: Annotated[
        str | None,
        typer.Option("--embedding-model", help="Override embedding model."),
    ] = None,
) -> None:
    """Mark a draft run published and run Graph B stance extraction + conflict resolution."""
    db = Database(db_path)
    db.migrate()
    llm_client = LLMClient(fast_model=fast_model, embedding_model=embedding_model)
    try:
        result = asyncio.run(run_stance_graph(run_id=run_id, db=db, llm_client=llm_client))
    except ValueError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc

    typer.echo(
        f"Published {result.run_id} | stances={len(result.stances_created)} "
        f"edges={len(result.edges_created)} evolved={len(result.evolved_stance_ids)} "
        f"cost=${result.token_cost_usd:.6f}"
    )


@app.command(name="sync-metrics")
def sync_metrics(
    metrics_csv: Annotated[
        Path,
        typer.Argument(exists=True, file_okay=True, dir_okay=False, readable=True),
    ],
    db_path: Annotated[
        Path,
        typer.Option("--db-path", help="Path to local SQLite store."),
    ] = DEFAULT_DB_PATH,
) -> None:
    """Ingest telemetry CSV, compute signal_score, and print rolling lift tables."""
    db = Database(db_path)
    db.migrate()
    report = run_attribution_graph(metrics_csv, db)
    typer.echo(format_lift_table(report))


@app.command(name="eval")
def run_eval(
    dataset: Annotated[
        Path,
        typer.Option("--dataset", exists=True, file_okay=False, dir_okay=True),
    ] = Path("evals/datasets"),
    format_: Annotated[
        str,
        typer.Option("--format", help="Target format for Graph A eval runs."),
    ] = "short_post",
    mode: Annotated[
        str,
        typer.Option("--mode", help="Evaluation mode: mock (offline) or live (LiteLLM API)."),
    ] = "mock",
    fast_model: Annotated[
        str | None,
        typer.Option("--fast-model", help="Override fast LiteLLM model for live eval."),
    ] = None,
    frontier_model: Annotated[
        str | None,
        typer.Option("--frontier-model", help="Override frontier LiteLLM model for live eval."),
    ] = None,
) -> None:
    """Run automated eval harness over evals/datasets/ and print Markdown benchmark table."""
    if format_ not in _VALID_FORMATS:
        valid_str = ", ".join(_VALID_FORMATS)
        typer.echo(f"Error: Invalid --format '{format_}'. Choose from: {valid_str}", err=True)
        raise typer.Exit(code=2)
    if mode not in ("mock", "live"):
        typer.echo("Error: Invalid --mode. Choose 'mock' or 'live'.", err=True)
        raise typer.Exit(code=2)

    _, table = asyncio.run(
        run_eval_suite(
            dataset_dir=dataset,
            target_format=cast(TargetFormat, format_),
            mode=cast(EvalMode, mode),
            fast_model=fast_model,
            frontier_model=frontier_model,
        )
    )
    typer.echo(table)


if __name__ == "__main__":
    app()
