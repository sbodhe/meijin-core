"""Typer CLI entry point for meijin-core."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Annotated, Literal, cast

import typer

from evals.run_evals import EvalMode, run_eval_suite
from evals.stance_eval import DEFAULT_STANCE_BENCHMARK_PATH, run_stance_benchmark
from meijin.editor.formatter import polish_article_deterministic, polish_article_llm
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
from meijin.media.image_gen import (
    DEFAULT_REFS_DIR,
    ArchetypeName,
    PaletteName,
    generate_article_image,
)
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
    limit: Annotated[
        int | None,
        typer.Option("--limit", help="Optional max number of dataset inputs per contract."),
    ] = None,
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Optional JSON path to persist per-case results."),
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
            limit=limit,
            results_path=output,
        )
    )
    typer.echo(table)


@app.command("eval-stances")
def eval_stances(
    benchmark: Annotated[
        Path,
        typer.Option(
            "--benchmark",
            exists=True,
            file_okay=True,
            dir_okay=False,
            help="Path to labeled stance_benchmark.yaml.",
        ),
    ] = DEFAULT_STANCE_BENCHMARK_PATH,
    mode: Annotated[
        str,
        typer.Option("--mode", help="Evaluation mode: mock (offline) or live (LiteLLM API)."),
    ] = "mock",
    fast_model: Annotated[
        str | None,
        typer.Option("--fast-model", help="Override fast LiteLLM model for live eval."),
    ] = None,
) -> None:
    """Run labeled stance-memory classification and double-evolution benchmark."""
    if mode not in ("mock", "live"):
        typer.echo("Error: Invalid --mode. Choose 'mock' or 'live'.", err=True)
        raise typer.Exit(code=2)

    _, table = asyncio.run(
        run_stance_benchmark(
            benchmark_path=benchmark,
            mode=cast(EvalMode, mode),
            fast_model=fast_model,
        )
    )
    typer.echo(table)


@app.command()
def polish(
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
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Output path (defaults to <stem>_polished.md)."),
    ] = None,
    use_llm: Annotated[
        bool,
        typer.Option("--llm/--deterministic", help="Use LLM polish pass or pure deterministic."),
    ] = False,
    fast_model: Annotated[
        str | None,
        typer.Option("--fast-model", help="Override fast model when using --llm."),
    ] = None,
) -> None:
    """Format a draft into a publication-ready article with breaks, headlines, and italics."""
    voice_contract = load_voice_contract(contract)
    raw_bytes = draft_file.read_bytes()
    try:
        raw_text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        raw_text = raw_bytes.decode("cp1252")

    if use_llm:
        llm_client = LLMClient(fast_model=fast_model)
        result = asyncio.run(polish_article_llm(raw_text, voice_contract, llm_client))
    else:
        result = polish_article_deterministic(raw_text, voice_contract)

    target = output or draft_file.with_name(f"{draft_file.stem}_polished{draft_file.suffix}")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(result.polished_text, encoding="utf-8")

    typer.echo(
        f"Polished ({result.mode}) -> {target} | breaks={result.section_breaks} "
        f"highlights={len(result.italicized_highlights)} "
        f"violations={len(result.lint_violations)}"
    )
    if result.lint_violations:
        for violation in result.lint_violations:
            typer.echo(
                f"  line {violation.line_number} [{violation.rule_id}] "
                f"{violation.matched_text!r}: {violation.message}"
            )
        raise typer.Exit(code=1)


@app.command()
def image(
    draft_file: Annotated[
        Path,
        typer.Argument(exists=True, file_okay=True, dir_okay=False, readable=True),
    ],
    refs: Annotated[
        Path,
        typer.Option("--refs", help="Directory or file with reference style images."),
    ] = DEFAULT_REFS_DIR,
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Output image path (defaults to .meijin/images/)."),
    ] = None,
    eyebrow: Annotated[
        str | None,
        typer.Option(
            "--eyebrow",
            help="Small uppercase label above headline (defaults to MEIJIN_PUBLICATION_EYEBROW).",
        ),
    ] = None,
    series: Annotated[
        str,
        typer.Option("--series", help="Optional series subtitle (e.g. 'SERIES / PART 1')."),
    ] = "",
    metaphor: Annotated[
        str,
        typer.Option("--metaphor", help="Optional visual metaphor direction for the illustration."),
    ] = "",
    palette: Annotated[
        str,
        typer.Option(
            "--palette",
            help="Color palette: auto | indigo | terracotta | sage | ochre | parchment.",
        ),
    ] = "auto",
    archetype: Annotated[
        str,
        typer.Option(
            "--archetype",
            help=(
                "Scene world: auto | botanical | nautical_map | diorama | "
                "craft_box | human_hands | editorial_object."
            ),
        ),
    ] = "auto",
    aspect_ratio: Annotated[
        str,
        typer.Option("--aspect-ratio", help="Image aspect ratio (e.g. 3:2, 16:9, 1:1)."),
    ] = "3:2",
    image_model: Annotated[
        str | None,
        typer.Option("--image-model", help="Override Gemini image generation model."),
    ] = None,
    max_refs: Annotated[
        int,
        typer.Option("--max-refs", help="Maximum number of reference images to attach."),
    ] = 3,
) -> None:
    """Generate a style-matched, visually varied editorial cover image from reference images."""
    llm_client = LLMClient(image_model=image_model)
    result = asyncio.run(
        generate_article_image(
            draft_path=draft_file,
            llm_client=llm_client,
            refs_dir=refs,
            output_path=output,
            eyebrow=eyebrow,
            series_label=series,
            metaphor_notes=metaphor,
            palette=cast(PaletteName, palette),
            archetype=cast(ArchetypeName, archetype),
            aspect_ratio=aspect_ratio,
            max_refs=max_refs,
        )
    )
    typer.echo(
        f"Generated cover ({result.model}, {result.palette}/{result.archetype}) -> "
        f"{result.output_path} | {result.bytes_written // 1024} KB | "
        f"refs={len(result.reference_files)}"
    )


@app.command()
def studio(
    host: Annotated[str, typer.Option("--host", help="Bind host address.")] = "127.0.0.1",
    port: Annotated[int, typer.Option("--port", help="Port for Meijin Studio server.")] = 8420,
    db_path: Annotated[
        Path,
        typer.Option("--db-path", help="Path to local SQLite store."),
    ] = DEFAULT_DB_PATH,
    contract: Annotated[
        Path,
        typer.Option("--contract", help="Path to voice_contract.yaml."),
    ] = DEFAULT_CONTRACT_PATH,
) -> None:
    """Launch the local Meijin Studio API & web UI server."""
    import uvicorn

    from meijin.api.server import create_app

    if not (Path("studio/dist/index.html")).exists():
        typer.echo(
            "Note: studio/dist/index.html is not built yet. "
            "Run `cd studio && npm ci && npm run build` for the web UI, "
            f"or browse the live API at http://{host}:{port}/docs"
        )
    typer.echo(f"Starting Meijin Studio at http://{host}:{port}")
    uvicorn.run(create_app(db_path=db_path, contract_path=contract), host=host, port=port)


if __name__ == "__main__":
    app()
