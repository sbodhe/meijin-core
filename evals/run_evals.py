"""Automated evaluation runner for Graph A across evals/datasets/."""

from __future__ import annotations

import asyncio
import json
import re
import tempfile
from pathlib import Path
from typing import Any, Literal

from evals.graders import (
    CaseEvalResult,
    ProfileEvalSummary,
    aggregate_profile_summary,
    grade_compile_case,
    grade_failed_case,
    render_benchmark_table,
)
from meijin.graphs.compile_graph import TargetFormat, run_compile_graph
from meijin.ingest.parser import ParsedSource, parse_source_file
from meijin.linters.voice_linter import load_voice_contract
from meijin.llm.client import LLMClient
from meijin.storage.db import Database

EvalMode = Literal["live", "mock"]

_SUPPORTED_INPUT_SUFFIXES = {".md", ".markdown", ".txt", ".pdf"}
_LINE_CLEAN_RE = re.compile(r"^[#*\-\d.\s\[]+")


def discover_dataset(dataset_dir: Path | str) -> tuple[list[Path], list[Path]]:
    """Return sorted (input_files, contract_files) from a dataset directory."""
    root = Path(dataset_dir)
    inputs_dir = root / "inputs"
    contracts_dir = root / "contracts"

    if not inputs_dir.exists():
        raise FileNotFoundError(f"Dataset inputs directory not found: {inputs_dir}")
    if not contracts_dir.exists():
        raise FileNotFoundError(f"Dataset contracts directory not found: {contracts_dir}")

    input_files = sorted(
        path
        for path in inputs_dir.iterdir()
        if path.is_file() and path.suffix.lower() in _SUPPORTED_INPUT_SUFFIXES
    )
    contract_files = sorted(
        path
        for path in contracts_dir.iterdir()
        if path.is_file() and path.suffix.lower() in {".yaml", ".yml"}
    )
    if not input_files:
        raise ValueError(f"No supported input files found in {inputs_dir}")
    if not contract_files:
        raise ValueError(f"No YAML voice contracts found in {contracts_dir}")
    return input_files, contract_files


def _pick_verbatim_quotes(raw_text: str, max_quotes: int = 2) -> list[tuple[str, int]]:
    quotes: list[tuple[str, int]] = []
    for line in raw_text.splitlines():
        stripped = line.strip()
        if len(stripped) < 25 or stripped.startswith("#") or stripped.startswith("[Page"):
            continue
        words = stripped.split()
        quote = " ".join(words[:24])
        offset = raw_text.find(quote)
        if offset != -1:
            quotes.append((quote, offset))
        if len(quotes) >= max_quotes:
            break
    if not quotes:
        snippet = " ".join(raw_text.split()[:16])
        quotes.append((snippet, max(raw_text.find(snippet), 0)))
    return quotes


def _build_mock_llm_client(
    source: ParsedSource,
    *,
    simulate_first_pass_lint_fail: bool,
) -> LLMClient:
    """Create a deterministic zero-network LLMClient simulating realistic Graph A runs."""
    quotes = _pick_verbatim_quotes(source.raw_text, max_quotes=2)
    draft_attempt = 0

    async def fake_completion(**kwargs: Any) -> dict[str, Any]:
        nonlocal draft_attempt
        system = kwargs["messages"][0]["content"].lower()

        if "extract verifiable atomic claims" in system:
            claims = [
                {
                    "id": f"clm-{idx}",
                    "source_id": source.artifact.id,
                    "claim_text": _LINE_CLEAN_RE.sub("", quote).strip() or quote,
                    "exact_quote": quote,
                    "char_offset": offset,
                    "confidence": 0.96,
                }
                for idx, (quote, offset) in enumerate(quotes, start=1)
            ]
            return {
                "choices": [{"message": {"content": json.dumps({"claims": claims})}}],
                "usage": {"prompt_tokens": 320, "completion_tokens": 110, "total_tokens": 430},
                "cost_usd": 0.0008,
            }

        if "drafting publishable content" in system:
            draft_attempt += 1
            first_quote = _LINE_CLEAN_RE.sub("", quotes[0][0]).strip().rstrip(".")
            if simulate_first_pass_lint_fail and draft_attempt == 1:
                draft_text = (
                    "In today's engineering teams, we leverage robust tooling — "
                    f"noting that {first_quote}.\n"
                )
            else:
                draft_text = (
                    "We measured this workflow in production instead of guessing with prompts.\n"
                    f"Our notes recorded a clear result: {first_quote}.\n\n"
                    "Deterministic checks catch style drift before any model critic runs.\n"
                    "Local SQLite checkpoints keep every revision auditable and reproducible.\n"
                )
            citations = [{"claim_id": "clm-1", "excerpt": first_quote[:80]}]
            return {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {"draft_text": draft_text, "citations": citations}
                            )
                        }
                    }
                ],
                "usage": {"prompt_tokens": 450, "completion_tokens": 160, "total_tokens": 610},
                "cost_usd": 0.0024,
            }

        if "voice rubric critic" in system:
            return {
                "choices": [
                    {"message": {"content": json.dumps({"score": 0.91, "feedback": []})}}
                ],
                "usage": {"prompt_tokens": 220, "completion_tokens": 40, "total_tokens": 260},
                "cost_usd": 0.0004,
            }

        return {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "passed": True,
                                "cited_claim_ids": ["clm-1"],
                                "ungrounded_claims": [],
                            }
                        )
                    }
                }
            ],
            "usage": {"prompt_tokens": 240, "completion_tokens": 45, "total_tokens": 285},
            "cost_usd": 0.0004,
        }

    return LLMClient(completion_fn=fake_completion)


async def run_eval_suite(
    *,
    dataset_dir: Path | str = Path("evals/datasets"),
    target_format: TargetFormat = "short_post",
    mode: EvalMode = "mock",
    fast_model: str | None = None,
    frontier_model: str | None = None,
    limit: int | None = None,
    results_path: Path | str | None = None,
) -> tuple[list[ProfileEvalSummary], str]:
    """Run Graph A across all dataset inputs and contracts, isolating per-case errors."""
    input_files, contract_files = discover_dataset(dataset_dir)
    if limit is not None and limit > 0:
        input_files = input_files[:limit]
    summaries: list[ProfileEvalSummary] = []
    all_case_records: list[dict[str, Any]] = []
    out_file = Path(results_path) if results_path is not None else None

    def _persist_incremental() -> None:
        if out_file is None:
            return
        out_file.parent.mkdir(parents=True, exist_ok=True)
        out_file.write_text(
            json.dumps(
                {
                    "mode": mode,
                    "summaries": [s.model_dump(mode="json") for s in summaries],
                    "cases": all_case_records,
                },
                indent=2,
            ),
            encoding="utf-8",
        )

    with tempfile.TemporaryDirectory(prefix="meijin-eval-") as tmp_dir:
        tmp_root = Path(tmp_dir)
        for contract_path in contract_files:
            profile_name = contract_path.stem
            contract = load_voice_contract(contract_path)
            db = Database(tmp_root / f"{profile_name}.db")
            db.migrate()
            drafts_dir = tmp_root / "drafts" / profile_name

            cases: list[CaseEvalResult] = []
            for idx, input_path in enumerate(input_files):
                parsed = parse_source_file(input_path)
                if mode == "mock":
                    # Simulate realistic first-pass lint leaks on 30% of cases so retry loop is
                    # exercised end-to-end across the benchmark suite.
                    llm_client = _build_mock_llm_client(
                        parsed,
                        simulate_first_pass_lint_fail=(idx % 3 == 0),
                    )
                else:
                    llm_client = LLMClient(
                        fast_model=fast_model,
                        frontier_model=frontier_model,
                    )

                try:
                    result = await run_compile_graph(
                        source=parsed,
                        contract=contract,
                        target_format=target_format,
                        db=db,
                        llm_client=llm_client,
                        drafts_dir=drafts_dir,
                    )
                    graded = grade_compile_case(
                        profile_name=profile_name,
                        input_name=input_path.name,
                        result=result,
                        source_text=parsed.raw_text,
                        contract=contract,
                    )
                except Exception as exc:
                    graded = grade_failed_case(
                        profile_name=profile_name,
                        input_name=input_path.name,
                        error=str(exc),
                        token_cost_usd=llm_client.cost_tracker.total_cost_usd,
                    )

                cases.append(graded)
                all_case_records.append(graded.model_dump(mode="json"))
                _persist_incremental()

            summaries.append(aggregate_profile_summary(profile_name, cases))
            _persist_incremental()

    table = render_benchmark_table(summaries)
    return summaries, table


def main() -> None:
    """CLI entry point for standalone `python -m evals.run_evals` runs."""
    _, table = asyncio.run(run_eval_suite(mode="mock"))
    print(table)


if __name__ == "__main__":
    main()
