"""Human-labeled benchmark runner for Graph B stance memory & evolution classification."""

from __future__ import annotations

import asyncio
import json
import tempfile
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field

from meijin.graphs.stance_graph import (
    DEFAULT_CONFLICT_SIMILARITY,
    StanceRelation,
    classify_stance_relation,
    run_stance_graph,
)
from meijin.llm.client import LLMClient
from meijin.storage.db import Database

DEFAULT_STANCE_BENCHMARK_PATH = Path("evals/datasets/stance_benchmark.yaml")


class StancePairCaseResult(BaseModel):
    """Evaluation result for a single labeled stance-pair classification case."""

    case_id: str
    category: str
    predicted_relation: str | None = None
    relation_correct: bool
    prior_status_correct: bool
    false_contradiction: bool = False
    error: str | None = None


class StanceBenchmarkSummary(BaseModel):
    """Aggregated accuracy and safety metrics for Graph B stance memory."""

    mode: Literal["mock", "live"]
    pair_cases: int = Field(..., ge=1)
    completed_cases: int = Field(..., ge=0)
    relation_accuracy_pct: float = Field(..., ge=0.0, le=100.0)
    evolution_transition_accuracy_pct: float = Field(..., ge=0.0, le=100.0)
    context_scoped_false_contradiction_pct: float = Field(..., ge=0.0, le=100.0)
    double_evolution_pass_pct: float = Field(..., ge=0.0, le=100.0)
    total_cost_usd: float = Field(default=0.0, ge=0.0)
    case_results: list[StancePairCaseResult] = Field(default_factory=list)


def _mock_classify_relation(existing: str, new: str) -> StanceRelation:
    """Deterministic heuristic classifier for zero-network CI regression testing."""
    new_l = new.lower()
    if any(
        cue in new_l
        for cue in ("must be replaced", "stop measuring", "unreliable", "degrades tool selection")
    ):
        return "contradicts"
    if any(
        cue in new_l
        for cue in (
            "specifically",
            "succeeds when",
            "while strictly gating",
            "pair a regex",
            "hard-cap retries",
        )
    ):
        return "refines"
    return "supports"


def _build_mock_stance_client() -> LLMClient:
    async def fake_completion(**kwargs: Any) -> dict[str, Any]:
        system = kwargs["messages"][0]["content"].lower()
        user = kwargs["messages"][1]["content"]
        if "extract 1-3 clear" in system:
            body = user.split("PUBLISHED DRAFT:\n")[1].split("\n\n")[0].strip()
            payload: dict[str, Any] = {
                "stances": [{"topic_cluster": "voice-enforcement", "position_summary": body}]
            }
        else:
            existing = user.split("EXISTING STANCE:\n")[1].split("\n\nNEW STANCE:\n")[0].strip()
            new = user.split("NEW STANCE:\n")[1].split("\n\nClassify")[0].strip()
            rel = _mock_classify_relation(existing, new)
            payload = {"relation": rel, "rationale": f"Mock classification: {rel}."}
        return {
            "choices": [{"message": {"content": json.dumps(payload)}}],
            "usage": {"prompt_tokens": 90, "completion_tokens": 35, "total_tokens": 125},
            "cost_usd": 0.0002,
        }

    async def fake_embedding(**kwargs: Any) -> dict[str, Any]:
        _ = kwargs
        return {
            "data": [{"embedding": [0.99, 0.08, 0.0]}],
            "usage": {"prompt_tokens": 10, "total_tokens": 10},
            "cost_usd": 0.00005,
        }

    return LLMClient(completion_fn=fake_completion, embedding_fn=fake_embedding)


def render_stance_benchmark_table(summary: StanceBenchmarkSummary) -> str:
    """Render stance memory benchmark metrics as a Markdown table."""
    header = (
        "| Mode | Completed | Relation Accuracy (%) | Evolution Transition Accuracy (%) | "
        "Context-Scoped False Contradictions (%) | Double-Evolution Integrity (%) | "
        "Total Cost ($) |"
    )
    lines = [
        header,
        "|---|---:|---:|---:|---:|---:|---:|",
        (
            f"| {summary.mode} | {summary.completed_cases}/{summary.pair_cases} | "
            f"{summary.relation_accuracy_pct:.1f}% | "
            f"{summary.evolution_transition_accuracy_pct:.1f}% | "
            f"{summary.context_scoped_false_contradiction_pct:.1f}% | "
            f"{summary.double_evolution_pass_pct:.1f}% | "
            f"${summary.total_cost_usd:.4f} |"
        ),
    ]
    return "\n".join(lines)


async def run_stance_benchmark(
    *,
    benchmark_path: Path | str = DEFAULT_STANCE_BENCHMARK_PATH,
    mode: Literal["mock", "live"] = "mock",
    fast_model: str | None = None,
) -> tuple[StanceBenchmarkSummary, str]:
    """Run labeled stance-memory classification + double-evolution benchmark."""
    raw = yaml.safe_load(Path(benchmark_path).read_text(encoding="utf-8"))
    pair_specs: list[dict[str, Any]] = raw.get("cases", [])
    chain_specs: list[dict[str, Any]] = raw.get("double_evolution_chains", [])

    llm_client = (
        _build_mock_stance_client()
        if mode == "mock"
        else LLMClient(fast_model=fast_model)
    )

    pair_results: list[StancePairCaseResult] = []
    for spec in pair_specs:
        case_id = str(spec["id"])
        category = str(spec["category"])
        try:
            res = await classify_stance_relation(
                new_position=str(spec["new_position"]),
                existing_position=str(spec["existing_position"]),
                llm_client=llm_client,
            )
            pred = res.relation
            if "allowed_relations" in spec:
                allowed = set(spec["allowed_relations"])
                forbidden = set(spec.get("forbidden_relations", []))
                rel_ok = pred in allowed and pred not in forbidden
                false_contra = pred in forbidden
                prior_ok = not false_contra
            else:
                expected_rel = str(spec["expected_relation"])
                expected_status = str(spec["expected_prior_status"])
                rel_ok = pred == expected_rel
                pred_prior_status = "evolved" if pred in {"refines", "contradicts"} else "active"
                prior_ok = pred_prior_status == expected_status
                false_contra = False

            pair_results.append(
                StancePairCaseResult(
                    case_id=case_id,
                    category=category,
                    predicted_relation=pred,
                    relation_correct=rel_ok,
                    prior_status_correct=prior_ok,
                    false_contradiction=false_contra,
                )
            )
        except Exception as exc:
            pair_results.append(
                StancePairCaseResult(
                    case_id=case_id,
                    category=category,
                    predicted_relation=None,
                    relation_correct=False,
                    prior_status_correct=False,
                    false_contradiction=False,
                    error=str(exc),
                )
            )

    # Evaluate double-evolution chains (A -> B -> C) end-to-end against SQLite Graph B.
    chains_passed = 0
    with tempfile.TemporaryDirectory(prefix="meijin-stance-eval-") as tmp_dir:
        for chain in chain_specs:
            db = Database(Path(tmp_dir) / f"{chain['id']}.db")
            db.migrate()
            created_ids: list[str] = []
            chain_ok = True
            try:
                for step_idx, step_text in enumerate(chain["steps"], start=1):
                    run_id = f"chain-{chain['id']}-{step_idx}"
                    db.save_draft_run(
                        run_id=run_id,
                        source_hash=f"hash-{chain['id']}-{step_idx}",
                        status="passed",
                        draft_text=str(step_text),
                        citations=[],
                    )
                    pub = await run_stance_graph(
                        run_id=run_id,
                        db=db,
                        llm_client=llm_client,
                        similarity_threshold=DEFAULT_CONFLICT_SIMILARITY,
                    )
                    if not pub.stances_created:
                        chain_ok = False
                        break
                    created_ids.append(pub.stances_created[0])

                if chain_ok and len(created_ids) == len(chain["expected_final_statuses"]):
                    actual_statuses = [
                        (db.get_stance(sid) or {}).get("status") for sid in created_ids
                    ]
                    if actual_statuses != list(chain["expected_final_statuses"]):
                        chain_ok = False
                else:
                    chain_ok = False
            except Exception:
                chain_ok = False

            if chain_ok:
                chains_passed += 1

    total_pairs = len(pair_results)
    completed = sum(1 for r in pair_results if r.error is None)
    rel_acc = (sum(1 for r in pair_results if r.relation_correct) / total_pairs) * 100.0
    evo_acc = (sum(1 for r in pair_results if r.prior_status_correct) / total_pairs) * 100.0
    context_cases = [r for r in pair_results if r.category == "context_scoped"]
    false_contra_pct = (
        (sum(1 for r in context_cases if r.false_contradiction) / len(context_cases)) * 100.0
        if context_cases
        else 0.0
    )
    double_evo_pct = (chains_passed / len(chain_specs)) * 100.0 if chain_specs else 100.0

    summary = StanceBenchmarkSummary(
        mode=mode,
        pair_cases=total_pairs,
        completed_cases=completed,
        relation_accuracy_pct=rel_acc,
        evolution_transition_accuracy_pct=evo_acc,
        context_scoped_false_contradiction_pct=false_contra_pct,
        double_evolution_pass_pct=double_evo_pct,
        total_cost_usd=llm_client.cost_tracker.total_cost_usd,
        case_results=pair_results,
    )
    return summary, render_stance_benchmark_table(summary)


if __name__ == "__main__":
    _, tbl = asyncio.run(run_stance_benchmark(mode="mock"))
    print(tbl)
