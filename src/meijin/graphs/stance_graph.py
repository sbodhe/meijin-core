"""Graph B: Stance extraction, sqlite-vec similarity lookup, and conflict resolution."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field

from meijin.llm.client import LLMClient
from meijin.storage.db import Database

StanceRelation = Literal["supports", "refines", "contradicts"]

DEFAULT_CONFLICT_SIMILARITY = 0.85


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
    stances_created: list[str] = Field(default_factory=list)
    edges_created: list[dict[str, Any]] = Field(default_factory=list)
    evolved_stance_ids: list[str] = Field(default_factory=list)
    token_cost_usd: float = Field(default=0.0, ge=0.0)


async def extract_stances(draft_text: str, llm_client: LLMClient) -> list[ExtractedStance]:
    """Extract 1-3 atomic stances from a published draft."""
    payload = await llm_client.complete_structured(
        tier="fast",
        system_prompt=(
            "You extract 1-3 clear, atomic technical or strategic stances from a published "
            "post. Each stance needs a short kebab-case topic_cluster and a single-sentence "
            "position_summary capturing the author's concrete claim."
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
            "'supports', 'refines', or 'contradicts'."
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
    """Execute Graph B: mark draft published, extract stances, resolve conflicts in SQLite."""
    draft_run = db.get_draft_run(run_id)
    if draft_run is None:
        raise ValueError(f"Draft run not found: {run_id}")

    extracted = await extract_stances(draft_run["draft_text"], llm_client)
    stances_created: list[str] = []
    edges_created: list[dict[str, Any]] = []
    evolved_stance_ids: list[str] = []

    for item in extracted:
        embedding = await llm_client.embed(item.position_summary)
        similar_active = db.search_stances_vector(embedding, status="active", limit=5)
        conflicts = [
            row
            for row in similar_active
            if float(row.get("similarity", 0.0)) > similarity_threshold
        ]

        new_stance_id = f"st-{uuid.uuid4().hex[:10]}"
        db.upsert_stance(
            stance_id=new_stance_id,
            topic_cluster=item.topic_cluster,
            position_summary=item.position_summary,
            embedding=embedding,
            status="active",
        )
        stances_created.append(new_stance_id)

        for prior in conflicts:
            prior_id = str(prior["id"])
            resolution = await classify_stance_relation(
                new_position=item.position_summary,
                existing_position=str(prior["position_summary"]),
                llm_client=llm_client,
            )
            edge = db.add_stance_edge(
                source_stance_id=new_stance_id,
                target_stance_id=prior_id,
                relation=resolution.relation,
                post_id=run_id,
            )
            edges_created.append(edge)

            if resolution.relation in {"contradicts", "refines"}:
                db.update_stance_status(prior_id, "evolved")
                if prior_id not in evolved_stance_ids:
                    evolved_stance_ids.append(prior_id)

    db.update_draft_run_status(run_id, "published")

    return PublishResult(
        run_id=run_id,
        stances_created=stances_created,
        edges_created=edges_created,
        evolved_stance_ids=evolved_stance_ids,
        token_cost_usd=llm_client.cost_tracker.total_cost_usd,
    )
