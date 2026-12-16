"""SQLite connection manager, idempotent migrations, and CRUD for .meijin/store.db."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import sqlite_vec

from meijin.models.telemetry import PostTelemetry, StructuralTags

DEFAULT_DB_PATH = Path(".meijin/store.db")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS stances (
    id TEXT PRIMARY KEY,
    topic_cluster TEXT NOT NULL,
    position_summary TEXT NOT NULL,
    embedding BLOB,
    status TEXT NOT NULL DEFAULT 'active',
    first_published_at TEXT NOT NULL,
    last_referenced_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS stance_edges (
    source_stance_id TEXT NOT NULL,
    target_stance_id TEXT NOT NULL,
    relation TEXT NOT NULL,
    post_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (source_stance_id) REFERENCES stances(id) ON DELETE CASCADE,
    FOREIGN KEY (target_stance_id) REFERENCES stances(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS draft_runs (
    run_id TEXT PRIMARY KEY,
    source_hash TEXT NOT NULL,
    status TEXT NOT NULL,
    draft_text TEXT NOT NULL,
    citations_json TEXT NOT NULL,
    critic_score REAL,
    retry_count INTEGER NOT NULL DEFAULT 0,
    token_cost_usd REAL NOT NULL DEFAULT 0.0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS telemetry (
    post_id TEXT PRIMARY KEY,
    published_at TEXT NOT NULL,
    tags_json TEXT NOT NULL,
    impressions INTEGER NOT NULL,
    saves INTEGER NOT NULL,
    substantive_comments INTEGER NOT NULL,
    profile_visits INTEGER NOT NULL,
    signal_score REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS ideas (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    source_kind TEXT NOT NULL DEFAULT 'note',
    status TEXT NOT NULL DEFAULT 'inbox',
    tags_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS feeds (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    url TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS communities (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    platform TEXT NOT NULL DEFAULT 'Substack Chat',
    url TEXT NOT NULL DEFAULT '',
    ritual_name TEXT NOT NULL DEFAULT '',
    cadence_day TEXT NOT NULL DEFAULT 'Anytime',
    traffic_tier TEXT NOT NULL DEFAULT 'high',
    inspiration_focus TEXT NOT NULL DEFAULT 'auto',
    notes TEXT NOT NULL DEFAULT '',
    last_shared_at TEXT,
    last_shared_post TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS relationships (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    publication TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL DEFAULT '',
    community_id TEXT,
    topics TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'warming',
    notes TEXT NOT NULL DEFAULT '',
    last_engaged_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS community_logs (
    id TEXT PRIMARY KEY,
    community_id TEXT,
    relationship_id TEXT,
    kind TEXT NOT NULL,
    summary TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE VIRTUAL TABLE IF NOT EXISTS stances_fts USING fts5(
    id UNINDEXED,
    topic_cluster,
    position_summary,
    content='stances',
    content_rowid='rowid'
);

CREATE TRIGGER IF NOT EXISTS stances_ai AFTER INSERT ON stances BEGIN
    INSERT INTO stances_fts(rowid, id, topic_cluster, position_summary)
    VALUES (new.rowid, new.id, new.topic_cluster, new.position_summary);
END;

CREATE TRIGGER IF NOT EXISTS stances_ad AFTER DELETE ON stances BEGIN
    INSERT INTO stances_fts(stances_fts, rowid, id, topic_cluster, position_summary)
    VALUES ('delete', old.rowid, old.id, old.topic_cluster, old.position_summary);
END;

CREATE TRIGGER IF NOT EXISTS stances_au AFTER UPDATE ON stances BEGIN
    INSERT INTO stances_fts(stances_fts, rowid, id, topic_cluster, position_summary)
    VALUES ('delete', old.rowid, old.id, old.topic_cluster, old.position_summary);
    INSERT INTO stances_fts(rowid, id, topic_cluster, position_summary)
    VALUES (new.rowid, new.id, new.topic_cluster, new.position_summary);
END;
"""


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def serialize_embedding(vector: list[float]) -> bytes:
    """Serialize a float vector into sqlite-vec compact float32 bytes."""
    return sqlite_vec.serialize_float32(vector)


class Database:
    """Local SQLite store with sqlite-vec extension and FTS5 full-text search."""

    def __init__(self, db_path: Path | str = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        """Yield a configured SQLite connection with sqlite-vec loaded."""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        conn.enable_load_extension(True)
        try:
            sqlite_vec.load(conn)
        finally:
            conn.enable_load_extension(False)
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def migrate(self) -> None:
        """Create all tables, triggers, and FTS5 index idempotently."""
        with self.connect() as conn:
            conn.executescript(SCHEMA_SQL)
            comm_cols = {
                row["name"] for row in conn.execute("PRAGMA table_info(communities)").fetchall()
            }
            if "inspiration_focus" not in comm_cols:
                conn.execute(
                    "ALTER TABLE communities "
                    "ADD COLUMN inspiration_focus TEXT NOT NULL DEFAULT 'auto'"
                )

    def vec_version(self) -> str:
        """Return the loaded sqlite-vec version string."""
        with self.connect() as conn:
            row = conn.execute("SELECT vec_version() AS version").fetchone()
            return str(row["version"])

    # ------------------------------------------------------------------
    # Stances CRUD + FTS5 / Vector queries
    # ------------------------------------------------------------------
    def upsert_stance(
        self,
        *,
        stance_id: str,
        topic_cluster: str,
        position_summary: str,
        embedding: list[float] | bytes | None = None,
        status: str = "active",
        first_published_at: str | None = None,
        last_referenced_at: str | None = None,
    ) -> dict[str, Any]:
        """Insert or update a stance record."""
        now = _utc_now_iso()
        first_ts = first_published_at or now
        last_ts = last_referenced_at or now
        blob = serialize_embedding(embedding) if isinstance(embedding, list) else embedding

        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO stances (
                    id, topic_cluster, position_summary, embedding,
                    status, first_published_at, last_referenced_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    topic_cluster = excluded.topic_cluster,
                    position_summary = excluded.position_summary,
                    embedding = COALESCE(excluded.embedding, stances.embedding),
                    status = excluded.status,
                    last_referenced_at = excluded.last_referenced_at
                """,
                (stance_id, topic_cluster, position_summary, blob, status, first_ts, last_ts),
            )
            row = conn.execute("SELECT * FROM stances WHERE id = ?", (stance_id,)).fetchone()
            return dict(row)

    def get_stance(self, stance_id: str) -> dict[str, Any] | None:
        """Fetch a single stance by id."""
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM stances WHERE id = ?", (stance_id,)).fetchone()
            return dict(row) if row else None

    def list_stances(self, status: str | None = None) -> list[dict[str, Any]]:
        """List stances optionally filtered by status."""
        with self.connect() as conn:
            if status is not None:
                rows = conn.execute(
                    "SELECT * FROM stances WHERE status = ? ORDER BY last_referenced_at DESC",
                    (status,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM stances ORDER BY last_referenced_at DESC"
                ).fetchall()
            return [dict(r) for r in rows]

    def update_stance_status(
        self,
        stance_id: str,
        status: str,
        last_referenced_at: str | None = None,
    ) -> bool:
        """Update a stance's status and last_referenced_at timestamp."""
        ts = last_referenced_at or _utc_now_iso()
        with self.connect() as conn:
            cursor = conn.execute(
                "UPDATE stances SET status = ?, last_referenced_at = ? WHERE id = ?",
                (status, ts, stance_id),
            )
            return cursor.rowcount > 0

    def search_stances_fts(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        """Search stances via FTS5 full-text index."""
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT s.*, bm25(stances_fts) AS rank
                FROM stances_fts
                JOIN stances s ON s.rowid = stances_fts.rowid
                WHERE stances_fts MATCH ?
                ORDER BY rank
                LIMIT ?
                """,
                (query, limit),
            ).fetchall()
            return [dict(r) for r in rows]

    def search_stances_vector(
        self,
        query_embedding: list[float],
        *,
        status: str = "active",
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        """Search stances by cosine similarity using sqlite-vec."""
        query_blob = serialize_embedding(query_embedding)
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    *,
                    (1.0 - vec_distance_cosine(embedding, ?)) AS similarity
                FROM stances
                WHERE status = ? AND embedding IS NOT NULL
                ORDER BY vec_distance_cosine(embedding, ?) ASC
                LIMIT ?
                """,
                (query_blob, status, query_blob, limit),
            ).fetchall()
            return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # Stance Edges CRUD
    # ------------------------------------------------------------------
    def add_stance_edge(
        self,
        *,
        source_stance_id: str,
        target_stance_id: str,
        relation: str,
        post_id: str,
        created_at: str | None = None,
    ) -> dict[str, Any]:
        """Insert a directed relation edge between two stances."""
        ts = created_at or _utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO stance_edges (
                    source_stance_id, target_stance_id, relation, post_id, created_at
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (source_stance_id, target_stance_id, relation, post_id, ts),
            )
        return {
            "source_stance_id": source_stance_id,
            "target_stance_id": target_stance_id,
            "relation": relation,
            "post_id": post_id,
            "created_at": ts,
        }

    def list_stance_edges(self, stance_id: str | None = None) -> list[dict[str, Any]]:
        """List stance edges, optionally filtered to edges touching stance_id."""
        with self.connect() as conn:
            if stance_id is not None:
                rows = conn.execute(
                    """
                    SELECT * FROM stance_edges
                    WHERE source_stance_id = ? OR target_stance_id = ?
                    ORDER BY created_at DESC
                    """,
                    (stance_id, stance_id),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM stance_edges ORDER BY created_at DESC"
                ).fetchall()
            return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # Draft Runs CRUD
    # ------------------------------------------------------------------
    def save_draft_run(
        self,
        *,
        run_id: str,
        source_hash: str,
        status: str,
        draft_text: str,
        citations: list[dict[str, Any]] | str,
        critic_score: float | None = None,
        retry_count: int = 0,
        token_cost_usd: float = 0.0,
        created_at: str | None = None,
    ) -> dict[str, Any]:
        """Insert or update a draft compilation run checkpoint."""
        ts = created_at or _utc_now_iso()
        citations_json = citations if isinstance(citations, str) else json.dumps(citations)
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO draft_runs (
                    run_id, source_hash, status, draft_text, citations_json,
                    critic_score, retry_count, token_cost_usd, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id) DO UPDATE SET
                    source_hash = excluded.source_hash,
                    status = excluded.status,
                    draft_text = excluded.draft_text,
                    citations_json = excluded.citations_json,
                    critic_score = excluded.critic_score,
                    retry_count = excluded.retry_count,
                    token_cost_usd = excluded.token_cost_usd
                """,
                (
                    run_id,
                    source_hash,
                    status,
                    draft_text,
                    citations_json,
                    critic_score,
                    retry_count,
                    token_cost_usd,
                    ts,
                ),
            )
            row = conn.execute(
                "SELECT * FROM draft_runs WHERE run_id = ?", (run_id,)
            ).fetchone()
            return dict(row)

    def get_draft_run(self, run_id: str) -> dict[str, Any] | None:
        """Fetch a draft run by run_id."""
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM draft_runs WHERE run_id = ?", (run_id,)
            ).fetchone()
            return dict(row) if row else None

    def list_draft_runs(self, status: str | None = None) -> list[dict[str, Any]]:
        """List draft runs optionally filtered by status."""
        with self.connect() as conn:
            if status is not None:
                rows = conn.execute(
                    "SELECT * FROM draft_runs WHERE status = ? ORDER BY created_at DESC",
                    (status,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM draft_runs ORDER BY created_at DESC"
                ).fetchall()
            return [dict(r) for r in rows]

    def update_draft_run_status(self, run_id: str, status: str) -> bool:
        """Update status of an existing draft run."""
        with self.connect() as conn:
            cursor = conn.execute(
                "UPDATE draft_runs SET status = ? WHERE run_id = ?",
                (status, run_id),
            )
            return cursor.rowcount > 0

    def commit_stance_publish(
        self,
        *,
        run_id: str,
        new_stances: list[dict[str, Any]],
        edges: list[dict[str, Any]],
        evolved_stance_ids: list[str],
    ) -> tuple[bool, list[dict[str, Any]]]:
        """Atomically commit stances, edges, status transitions, and published flag in one tx.

        Returns (committed, created_edges). If the draft_run was already marked published,
        performs zero writes and returns (False, []).
        """
        now = _utc_now_iso()
        with self.connect() as conn:
            row = conn.execute(
                "SELECT status FROM draft_runs WHERE run_id = ?", (run_id,)
            ).fetchone()
            if row is None:
                raise ValueError(f"Draft run not found: {run_id}")
            if str(row["status"]) == "published":
                return False, []

            for st in new_stances:
                embedding = st["embedding"]
                emb_bytes = (
                    embedding if isinstance(embedding, bytes) else serialize_embedding(embedding)
                )
                conn.execute(
                    """
                    INSERT INTO stances (
                        id, topic_cluster, position_summary, embedding,
                        status, first_published_at, last_referenced_at
                    )
                    VALUES (?, ?, ?, ?, 'active', ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        topic_cluster = excluded.topic_cluster,
                        position_summary = excluded.position_summary,
                        embedding = excluded.embedding,
                        status = excluded.status,
                        last_referenced_at = excluded.last_referenced_at
                    """,
                    (
                        st["id"],
                        st["topic_cluster"],
                        st["position_summary"],
                        emb_bytes,
                        now,
                        now,
                    ),
                )

            created_edges: list[dict[str, Any]] = []
            for edge in edges:
                conn.execute(
                    """
                    INSERT INTO stance_edges (
                        source_stance_id, target_stance_id, relation, post_id, created_at
                    )
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        edge["source_stance_id"],
                        edge["target_stance_id"],
                        edge["relation"],
                        run_id,
                        now,
                    ),
                )
                created_edges.append(
                    {
                        "source_stance_id": edge["source_stance_id"],
                        "target_stance_id": edge["target_stance_id"],
                        "relation": edge["relation"],
                        "post_id": run_id,
                        "created_at": now,
                    }
                )

            for prior_id in evolved_stance_ids:
                conn.execute(
                    """
                    UPDATE stances
                    SET status = 'evolved', last_referenced_at = ?
                    WHERE id = ?
                    """,
                    (now, prior_id),
                )

            conn.execute(
                "UPDATE draft_runs SET status = 'published' WHERE run_id = ?",
                (run_id,),
            )
            return True, created_edges

    # ------------------------------------------------------------------
    # Telemetry CRUD
    # ------------------------------------------------------------------
    def upsert_telemetry(self, record: PostTelemetry) -> PostTelemetry:
        """Insert or update a post telemetry record."""
        tags_json = record.tags.model_dump_json()
        published_iso = record.published_at.isoformat()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO telemetry (
                    post_id, published_at, tags_json, impressions, saves,
                    substantive_comments, profile_visits, signal_score
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(post_id) DO UPDATE SET
                    published_at = excluded.published_at,
                    tags_json = excluded.tags_json,
                    impressions = excluded.impressions,
                    saves = excluded.saves,
                    substantive_comments = excluded.substantive_comments,
                    profile_visits = excluded.profile_visits,
                    signal_score = excluded.signal_score
                """,
                (
                    record.post_id,
                    published_iso,
                    tags_json,
                    record.impressions,
                    record.saves,
                    record.substantive_comments,
                    record.profile_visits,
                    record.signal_score,
                ),
            )
        return record

    def get_telemetry(self, post_id: str) -> PostTelemetry | None:
        """Fetch a post telemetry record by post_id."""
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM telemetry WHERE post_id = ?", (post_id,)
            ).fetchone()
            if not row:
                return None
            return self._row_to_telemetry(row)

    def list_telemetry(self) -> list[PostTelemetry]:
        """List all telemetry records ordered by published_at descending."""
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM telemetry ORDER BY published_at DESC"
            ).fetchall()
            return [self._row_to_telemetry(row) for row in rows]

    @staticmethod
    def _row_to_telemetry(row: sqlite3.Row) -> PostTelemetry:
        tags = StructuralTags.model_validate_json(row["tags_json"])
        return PostTelemetry(
            post_id=row["post_id"],
            published_at=datetime.fromisoformat(row["published_at"]),
            tags=tags,
            impressions=row["impressions"],
            saves=row["saves"],
            substantive_comments=row["substantive_comments"],
            profile_visits=row["profile_visits"],
            signal_score=row["signal_score"],
        )

    # ------------------------------------------------------------------
    # Ideas Inbox CRUD (v0.3 Studio)
    # ------------------------------------------------------------------
    def save_idea(
        self,
        *,
        idea_id: str,
        title: str,
        content: str,
        source_kind: str = "note",
        status: str = "inbox",
        tags: list[str] | None = None,
        created_at: str | None = None,
    ) -> dict[str, Any]:
        """Insert or update an idea card in the Capture Inbox."""
        now = _utc_now_iso()
        ts = created_at or now
        tags_json = json.dumps(tags or [])
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO ideas (
                    id, title, content, source_kind, status, tags_json, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    title = excluded.title,
                    content = excluded.content,
                    source_kind = excluded.source_kind,
                    status = excluded.status,
                    tags_json = excluded.tags_json,
                    updated_at = excluded.updated_at
                """,
                (idea_id, title, content, source_kind, status, tags_json, ts, now),
            )
            row = conn.execute("SELECT * FROM ideas WHERE id = ?", (idea_id,)).fetchone()
            return self._row_to_idea(row)

    def list_ideas(self, status: str | None = None) -> list[dict[str, Any]]:
        """List captured ideas ordered newest first."""
        with self.connect() as conn:
            if status is not None:
                rows = conn.execute(
                    "SELECT * FROM ideas WHERE status = ? ORDER BY updated_at DESC",
                    (status,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM ideas ORDER BY updated_at DESC"
                ).fetchall()
            return [self._row_to_idea(row) for row in rows]

    def get_idea(self, idea_id: str) -> dict[str, Any] | None:
        """Fetch a single idea card by id."""
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM ideas WHERE id = ?", (idea_id,)).fetchone()
            return self._row_to_idea(row) if row else None

    def delete_idea(self, idea_id: str) -> bool:
        """Delete an idea card by id."""
        with self.connect() as conn:
            cursor = conn.execute("DELETE FROM ideas WHERE id = ?", (idea_id,))
            return cursor.rowcount > 0

    @staticmethod
    def _row_to_idea(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["tags"] = json.loads(item.pop("tags_json", "[]") or "[]")
        return item

    # ------------------------------------------------------------------
    # Inspiration RSS Feeds CRUD (v0.3 Phase 2)
    # ------------------------------------------------------------------
    def add_feed(self, *, feed_id: str, title: str, url: str) -> dict[str, Any]:
        """Insert or update an RSS/Atom subscription."""
        now = _utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO feeds (id, title, url, created_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(url) DO UPDATE SET title = excluded.title
                """,
                (feed_id, title, url, now),
            )
            row = conn.execute("SELECT * FROM feeds WHERE url = ?", (url,)).fetchone()
            return dict(row)

    def list_feeds(self) -> list[dict[str, Any]]:
        """List subscribed RSS/Atom feeds."""
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM feeds ORDER BY created_at DESC").fetchall()
            return [dict(row) for row in rows]

    def delete_feed(self, feed_id: str) -> bool:
        """Delete a subscribed feed by id."""
        with self.connect() as conn:
            cursor = conn.execute("DELETE FROM feeds WHERE id = ?", (feed_id,))
            return cursor.rowcount > 0

    # ------------------------------------------------------------------
    # Community Networking & Relationship Hub (local-first, manual-only)
    # ------------------------------------------------------------------
    def save_community(
        self,
        *,
        community_id: str,
        name: str,
        platform: str = "Substack Chat",
        url: str = "",
        ritual_name: str = "",
        cadence_day: str = "Anytime",
        traffic_tier: str = "high",
        inspiration_focus: str = "auto",
        notes: str = "",
        last_shared_at: str | None = None,
        last_shared_post: str = "",
        created_at: str | None = None,
    ) -> dict[str, Any]:
        """Insert or update a community / recurring share thread."""
        now = _utc_now_iso()
        created = created_at or now
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO communities (
                    id, name, platform, url, ritual_name, cadence_day,
                    traffic_tier, inspiration_focus, notes,
                    last_shared_at, last_shared_post, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name = excluded.name,
                    platform = excluded.platform,
                    url = excluded.url,
                    ritual_name = excluded.ritual_name,
                    cadence_day = excluded.cadence_day,
                    traffic_tier = excluded.traffic_tier,
                    inspiration_focus = excluded.inspiration_focus,
                    notes = excluded.notes,
                    last_shared_at = COALESCE(excluded.last_shared_at, communities.last_shared_at),
                    last_shared_post = CASE
                        WHEN excluded.last_shared_post != '' THEN excluded.last_shared_post
                        ELSE communities.last_shared_post
                    END
                """,
                (
                    community_id,
                    name,
                    platform,
                    url,
                    ritual_name,
                    cadence_day,
                    traffic_tier,
                    inspiration_focus,
                    notes,
                    last_shared_at,
                    last_shared_post,
                    created,
                ),
            )
            row = conn.execute("SELECT * FROM communities WHERE id = ?", (community_id,)).fetchone()
            return dict(row)

    def list_communities(self) -> list[dict[str, Any]]:
        """List all tracked communities ordered by traffic tier and creation."""
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM communities
                ORDER BY CASE traffic_tier WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END,
                         created_at ASC
                """
            ).fetchall()
            return [dict(row) for row in rows]

    def get_community(self, community_id: str) -> dict[str, Any] | None:
        """Fetch a single community by id."""
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM communities WHERE id = ?", (community_id,)).fetchone()
            return dict(row) if row else None

    def delete_community(self, community_id: str) -> bool:
        """Delete a tracked community by id."""
        with self.connect() as conn:
            cursor = conn.execute("DELETE FROM communities WHERE id = ?", (community_id,))
            return cursor.rowcount > 0

    def record_community_share(
        self,
        *,
        community_id: str,
        post_title: str,
        log_id: str,
        note: str = "",
    ) -> dict[str, Any] | None:
        """Record a manual share in a community and append an activity log entry."""
        now = _utc_now_iso()
        summary = f"Shared '{post_title}'" + (f" ({note})" if note else "")
        with self.connect() as conn:
            cursor = conn.execute(
                """
                UPDATE communities
                SET last_shared_at = ?, last_shared_post = ?
                WHERE id = ?
                """,
                (now, post_title, community_id),
            )
            if cursor.rowcount == 0:
                return None
            conn.execute(
                """
                INSERT INTO community_logs (
                    id, community_id, relationship_id, kind, summary, created_at
                )
                VALUES (?, ?, NULL, 'shared_post', ?, ?)
                """,
                (log_id, community_id, summary, now),
            )
            row = conn.execute("SELECT * FROM communities WHERE id = ?", (community_id,)).fetchone()
            return dict(row)

    def save_relationship(
        self,
        *,
        relationship_id: str,
        name: str,
        publication: str = "",
        url: str = "",
        community_id: str | None = None,
        topics: str = "",
        status: str = "warming",
        notes: str = "",
        last_engaged_at: str | None = None,
        created_at: str | None = None,
    ) -> dict[str, Any]:
        """Insert or update a peer writer / relationship contact."""
        now = _utc_now_iso()
        created = created_at or now
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO relationships (
                    id, name, publication, url, community_id, topics,
                    status, notes, last_engaged_at, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name = excluded.name,
                    publication = excluded.publication,
                    url = excluded.url,
                    community_id = excluded.community_id,
                    topics = excluded.topics,
                    status = excluded.status,
                    notes = excluded.notes,
                    last_engaged_at = COALESCE(
                        excluded.last_engaged_at, relationships.last_engaged_at
                    )
                """,
                (
                    relationship_id,
                    name,
                    publication,
                    url,
                    community_id,
                    topics,
                    status,
                    notes,
                    last_engaged_at,
                    created,
                ),
            )
            row = conn.execute(
                "SELECT * FROM relationships WHERE id = ?", (relationship_id,)
            ).fetchone()
            return dict(row)

    def list_relationships(self) -> list[dict[str, Any]]:
        """List all tracked peer writers ordered by most recent engagement."""
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM relationships ORDER BY COALESCE(last_engaged_at, created_at) DESC"
            ).fetchall()
            return [dict(row) for row in rows]

    def get_relationship(self, relationship_id: str) -> dict[str, Any] | None:
        """Fetch a single relationship by id."""
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM relationships WHERE id = ?", (relationship_id,)
            ).fetchone()
            return dict(row) if row else None

    def delete_relationship(self, relationship_id: str) -> bool:
        """Delete a tracked relationship by id."""
        with self.connect() as conn:
            cursor = conn.execute("DELETE FROM relationships WHERE id = ?", (relationship_id,))
            return cursor.rowcount > 0

    def record_relationship_engagement(
        self,
        *,
        relationship_id: str,
        kind: str,
        summary: str,
        log_id: str,
    ) -> dict[str, Any] | None:
        """Log a genuine human engagement (comment, recommendation, shoutout, collab)."""
        now = _utc_now_iso()
        with self.connect() as conn:
            cursor = conn.execute(
                "UPDATE relationships SET last_engaged_at = ? WHERE id = ?",
                (now, relationship_id),
            )
            if cursor.rowcount == 0:
                return None
            conn.execute(
                """
                INSERT INTO community_logs (
                    id, community_id, relationship_id, kind, summary, created_at
                )
                VALUES (?, NULL, ?, ?, ?, ?)
                """,
                (log_id, relationship_id, kind, summary, now),
            )
            row = conn.execute(
                "SELECT * FROM relationships WHERE id = ?", (relationship_id,)
            ).fetchone()
            return dict(row)

    def list_community_logs(self, limit: int = 25) -> list[dict[str, Any]]:
        """List recent community shares and relationship touchpoints."""
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM community_logs ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(row) for row in rows]

    # ------------------------------------------------------------------
    # Local Studio Settings (author bio, reusable defaults)
    # ------------------------------------------------------------------
    def get_setting(self, key: str, default: str = "") -> str:
        """Read a persisted local studio setting."""
        with self.connect() as conn:
            row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
            return str(row["value"]) if row else default

    def set_setting(self, key: str, value: str) -> str:
        """Upsert a persisted local studio setting."""
        now = _utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO app_settings (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    updated_at = excluded.updated_at
                """,
                (key, value, now),
            )
        return value
