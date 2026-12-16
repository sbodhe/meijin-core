"""Graph B: Stance extraction, sqlite-vec similarity lookup, and atomic conflict resolution."""

from __future__ import annotations

import os
import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field

from meijin.llm.client import LLMClient
from meijin.storage.db import Database

StanceRelation = Literal["supports", "refines", "contradicts"]

# Single source of truth calibrated for high-dimensional embeddings (e.g. 3,072-dim Gemini)
# across Graph A STANCE_CHECK, Graph B CLI publish, and Meijin Studio publish.
DEFAULT_CONFLICT_SIMILARITY = float(os.getenv("MEIJIN_STANCE_SIMILARITY_THRESHOLD", "0.80"))
# Secondary hybrid recall floor when candidate shares a meaningful topic_cluster token
# (catches paradigm shifts where vocabulary evolves and cosine drops to ~0.70-0.78).
TOPIC_CLUSTER_SIMILARITY_FLOOR = float(os.getenv("MEIJIN_TOPIC_CLUSTER_SIMILARITY", "0.65"))
_GENERIC_CLUSTER_TOKENS = {
    "ai",
    "llm",
    "llms",
    "ml",
    "tech",
    "software",
    "system",
    "systems",
    "engineering",
    "product",
    "strategy",
    "workflow",
    "workflows",
    "design",
    "and",
    "for",
    "the",
    "with",
}


def _topic_clusters_overlap(cluster_a: str, cluster_b: str) -> bool:
    """Return True if two kebab-case topic clusters are equal or share a specific domain token."""
    norm_a = cluster_a.strip().lower()
    norm_b = cluster_b.strip().lower()
    if not norm_a or not norm_b:
        return False
    if norm_a == norm_b:
        return True
    tokens_a = {t for t in norm_a.replace("_", "-").split("-") if len(t) >= 3}
    tokens_b = {t for t in norm_b.replace("_", "-").split("-") if len(t) >= 3}
    specific_overlap = (tokens_a & tokens_b) - _GENERIC_CLUSTER_TOKENS
    return bool(specific_overlap)


class ExtractedStance(BaseModel):
    """A single atomic stance extracted from a published draft."""

    topic_cluster: str = Field(..., min_length=1)
    position_summary: str = Field(..., min_length=1)


class ExtractedStancesPayload(BaseModel):
    """Structured output for stance extraction (1-3 stances)."""

    stances: list[ExtractedStance] = Field(..., min_length=1, max_length=3)


class ConflictResolution(BaseModel):
    """Structured output classifying how a new stance relates to an existing active stance."""

    relation: StanceRelation
    rationale: str = Field(..., min_length=1)


class PublishResult(BaseModel):
    """Summary returned after publishing a draft run and updating stance memory."""

    run_id: str
    already_published: bool = False
    stances_created: list[str] = Field(default_factory=list)
    edges_created: list[dict[str, Any]] = Field(default_factory=list)
    evolved_stance_ids: list[str] = Field(default_factory=list)
    token_cost_usd: float = Field(default=0.0, ge=0.0)


async def extract_stances(
    draft_text: str,
    llm_client: LLMClient,
    *,
    existing_clusters: list[str] | None = None,
) -> list[ExtractedStance]:
    """Extract 1-3 atomic stances from a published draft, reusing existing topic clusters."""
    cluster_hint = ""
    if existing_clusters:
        unique_clusters = ", ".join(sorted(set(existing_clusters))[:30])
        cluster_hint = (
            f"\nEXISTING TOPIC CLUSTERS (reuse one of these exact kebab-case names whenever "
            f"a stance addresses the same underlying problem, even if the proposed solution "
            f"changed): {unique_clusters}"
        )
    payload = await llm_client.complete_structured(
        tier="fast",
        system_prompt=(
            "You extract 1-3 clear, atomic technical or strategic stances from a published "
            "post. Each stance needs a short kebab-case topic_cluster naming the problem domain "
            "and a single-sentence position_summary capturing the author's concrete claim."
            f"{cluster_hint}"
        ),
        user_prompt=f"PUBLISHED DRAFT:\n{draft_text}\n\nExtract 1-3 atomic stances.",
        response_model=ExtractedStancesPayload,
        max_tokens=4096,
    )
    return payload.stances[:3]


async def classify_stance_relation(
    *,
    new_position: str,
    existing_position: str,
    llm_client: LLMClient,
) -> ConflictResolution:
    """Classify whether new_position supports, refines, or contradicts existing_position."""
    return await llm_client.complete_structured(
        tier="fast",
        system_prompt=(
            "You compare two author stances on the same topic and classify the relationship "
            "of the NEW stance to the EXISTING stance as strictly one of: "
            "'supports', 'refines', or 'contradicts'.\n"
            "- Use 'contradicts' ONLY when the NEW stance directly reverses or invalidates "
            "the EXISTING stance in the SAME operating context.\n"
            "- If two stances recommend different choices for DIFFERENT contexts (for example, "
            "local single-user tools vs. multi-tenant cloud systems), classify as 'supports' or "
            "'refines', NOT 'contradicts'.\n"
            "- Use 'refines' when the NEW stance sharpens, narrows, or adds a critical condition "
            "to the EXISTING stance."
        ),
        user_prompt=(
            f"EXISTING STANCE:\n{existing_position}\n\n"
            f"NEW STANCE:\n{new_position}\n\n"
            "Classify relation (supports | refines | contradicts) and give a concise rationale."
        ),
        response_model=ConflictResolution,
        max_tokens=2048,
    )


async def run_stance_graph(
    *,
    run_id: str,
    db: Database,
    llm_client: LLMClient,
    similarity_threshold: float = DEFAULT_CONFLICT_SIMILARITY,
) -> PublishResult:
    """Execute Graph B atomically: compute all LLM/embedding work first, then commit once."""
    draft_run = db.get_draft_run(run_id)
    if draft_run is None:
        raise ValueError(f"Draft run not found: {run_id}")

    # Idempotency guard shared across CLI and Studio: never duplicate stances for published runs.
    if str(draft_run["status"]) == "published":
        return PublishResult(
            run_id=run_id,
            already_published=True,
            stances_created=[],
            edges_created=[],
            evolved_stance_ids=[],
            token_cost_usd=0.0,
        )

    # Phase 1: Pure async compute (zero SQLite writes until all model calls succeed).
    active_clusters = [
        str(row["topic_cluster"])
        for row in db.list_stances(status="active")
        if row.get("topic_cluster")
    ]
    extracted = await extract_stances(
        draft_run["draft_text"],
        llm_client,
        existing_clusters=active_clusters,
    )
    staged_stances: list[dict[str, Any]] = []
    staged_edges: list[dict[str, Any]] = []
    evolved_stance_ids: list[str] = []

    for item in extracted:
        embedding = await llm_client.embed(item.position_summary)
        similar_active = db.search_stances_vector(embedding, status="active", limit=8)
        conflicts = [
            row
            for row in similar_active
            if float(row.get("similarity", 0.0)) > similarity_threshold
            or (
                _topic_clusters_overlap(item.topic_cluster, str(row.get("topic_cluster", "")))
                and float(row.get("similarity", 0.0)) >= TOPIC_CLUSTER_SIMILARITY_FLOOR
            )
        ]

        new_stance_id = f"st-{uuid.uuid4().hex[:10]}"
        staged_stances.append(
            {
                "id": new_stance_id,
                "topic_cluster": item.topic_cluster,
                "position_summary": item.position_summary,
                "embedding": embedding,
            }
        )

        for prior in conflicts:
            prior_id = str(prior["id"])
            resolution = await classify_stance_relation(
                new_position=item.position_summary,
                existing_position=str(prior["position_summary"]),
                llm_client=llm_client,
            )
            staged_edges.append(
                {
                    "source_stance_id": new_stance_id,
                    "target_stance_id": prior_id,
                    "relation": resolution.relation,
                }
            )
            if resolution.relation in {"contradicts", "refines"} and (
                prior_id not in evolved_stance_ids
            ):
                evolved_stance_ids.append(prior_id)

    # Phase 2: Single atomic SQLite transaction (all-or-nothing memory consistency).
    committed, edges_created = db.commit_stance_publish(
        run_id=run_id,
        new_stances=staged_stances,
        edges=staged_edges,
        evolved_stance_ids=evolved_stance_ids,
    )
    if not committed:
        return PublishResult(
            run_id=run_id,
            already_published=True,
            stances_created=[],
            edges_created=[],
            evolved_stance_ids=[],
            token_cost_usd=llm_client.cost_tracker.total_cost_usd,
        )

    return PublishResult(
        run_id=run_id,
        already_published=False,
        stances_created=[s["id"] for s in staged_stances],
        edges_created=edges_created,
        evolved_stance_ids=evolved_stance_ids,
        token_cost_usd=llm_client.cost_tracker.total_cost_usd,
    )
