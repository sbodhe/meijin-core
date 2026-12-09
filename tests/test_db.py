"""Unit tests for local SQLite storage with sqlite-vec and FTS5."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from meijin.models.telemetry import PostTelemetry, StructuralTags
from meijin.storage.db import Database


def test_migrate_is_idempotent_and_loads_sqlite_vec(tmp_path: Path) -> None:
    db = Database(tmp_path / ".meijin" / "store.db")
    db.migrate()
    db.migrate()  # idempotent second run

    assert db.db_path.exists()
    assert db.vec_version().startswith("v")


def test_stances_crud_fts5_and_vector_similarity(tmp_path: Path) -> None:
    db = Database(tmp_path / "store.db")
    db.migrate()

    s1 = db.upsert_stance(
        stance_id="st-1",
        topic_cluster="rag-architecture",
        position_summary=(
            "Local SQLite with sqlite-vec beats managed vector DBs for personal tools."
        ),
        embedding=[1.0, 0.0, 0.0],
        status="active",
    )
    s2 = db.upsert_stance(
        stance_id="st-2",
        topic_cluster="prompt-engineering",
        position_summary="Deterministic regex linting should run before LLM critics.",
        embedding=[0.0, 1.0, 0.0],
        status="active",
    )
    assert s1["id"] == "st-1"
    assert s2["status"] == "active"

    fetched = db.get_stance("st-1")
    assert fetched is not None
    assert fetched["topic_cluster"] == "rag-architecture"

    # FTS5 full-text search
    fts_hits = db.search_stances_fts("SQLite")
    assert len(fts_hits) == 1
    assert fts_hits[0]["id"] == "st-1"

    # sqlite-vec cosine similarity search
    vec_hits = db.search_stances_vector([0.99, 0.05, 0.0], status="active", limit=2)
    assert vec_hits[0]["id"] == "st-1"
    assert vec_hits[0]["similarity"] > 0.99

    # Status update & filtering
    assert db.update_stance_status("st-1", "evolved") is True
    active_stances = db.list_stances(status="active")
    assert [row["id"] for row in active_stances] == ["st-2"]

    # Stance edges CRUD
    edge = db.add_stance_edge(
        source_stance_id="st-2",
        target_stance_id="st-1",
        relation="refines",
        post_id="post-42",
    )
    assert edge["relation"] == "refines"
    edges = db.list_stance_edges(stance_id="st-1")
    assert len(edges) == 1
    assert edges[0]["post_id"] == "post-42"


def test_draft_runs_crud(tmp_path: Path) -> None:
    db = Database(tmp_path / "store.db")
    db.migrate()

    saved = db.save_draft_run(
        run_id="run-001",
        source_hash="sha256-aaa",
        status="checkpointed",
        draft_text="Deterministic checks make content pipelines reliable.",
        citations=[{"claim_id": "clm-1", "exact_quote": "Deterministic checks"}],
        critic_score=0.91,
        retry_count=1,
        token_cost_usd=0.0042,
    )
    assert saved["run_id"] == "run-001"
    assert saved["retry_count"] == 1

    fetched = db.get_draft_run("run-001")
    assert fetched is not None
    assert fetched["critic_score"] == 0.91

    assert db.update_draft_run_status("run-001", "published") is True
    published = db.list_draft_runs(status="published")
    assert len(published) == 1
    assert published[0]["run_id"] == "run-001"


def test_telemetry_crud(tmp_path: Path) -> None:
    db = Database(tmp_path / "store.db")
    db.migrate()

    record = PostTelemetry(
        post_id="post-100",
        published_at=datetime(2026, 4, 20, 12, 0, tzinfo=UTC),
        tags=StructuralTags(
            hook_pattern="contrarian_take",
            format="short_post",
            content_pillar="ai-systems",
            word_count=195,
            has_code_or_diagram=False,
        ),
        impressions=2000,
        saves=40,
        substantive_comments=15,
        profile_visits=30,
        signal_score=0.09,
    )
    db.upsert_telemetry(record)

    loaded = db.get_telemetry("post-100")
    assert loaded is not None
    assert loaded.post_id == "post-100"
    assert loaded.tags.hook_pattern == "contrarian_take"
    assert loaded.signal_score == 0.09

    all_rows = db.list_telemetry()
    assert len(all_rows) == 1
