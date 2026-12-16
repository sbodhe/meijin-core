"""Zero-network unit tests for the local Meijin Studio FastAPI bridge."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from meijin.api.server import create_app
from meijin.llm.client import LLMClient
from meijin.storage.db import Database

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def _make_test_app(tmp_path: Path) -> TestClient:
    async def fake_transcribe(**kwargs: Any) -> str:
        return "Voice note about measuring customer outcomes instead of pull request volume."

    async def fake_image(**kwargs: Any) -> tuple[bytes, str]:
        return PNG_BYTES, "image/png"

    async def fake_completion(**kwargs: Any) -> dict[str, Any]:
        sys_msg = kwargs["messages"][0]["content"].lower()
        if "extract verifiable atomic claims" in sys_msg:
            payload: dict[str, Any] = {
                "claims": [
                    {
                        "id": "clm-1",
                        "source_id": "src-1",
                        "claim_text": (
                            "Teams doubled quarterly launches while retention stayed flat."
                        ),
                        "exact_quote": (
                            "Teams doubled quarterly launches while customer retention stayed flat."
                        ),
                        "char_offset": 0,
                        "confidence": 0.98,
                    }
                ]
            }
        elif "drafting publishable content" in sys_msg:
            payload = {
                "draft_text": (
                    "Teams doubled quarterly launches while customer retention stayed flat "
                    "across accounts.\n\n"
                    "Leaders should measure real customer outcomes instead of counting "
                    "weekly shipments.\n"
                ),
                "citations": [{"claim_id": "clm-1", "excerpt": "doubled quarterly launches"}],
            }
        elif "voice rubric critic" in sys_msg:
            payload = {"score": 0.92, "feedback": []}
        elif "fact-grounding verifier" in sys_msg:
            payload = {"passed": True, "cited_claim_ids": ["clm-1"], "ungrounded_claims": []}
        elif "extract 1-3 clear" in sys_msg:
            payload = {
                "stances": [
                    {
                        "topic_cluster": "ai-impact-metrics",
                        "position_summary": (
                            "Measure AI teams by customer outcomes instead of shipping volume."
                        ),
                    }
                ]
            }
        else:
            payload = {
                "revised_markdown": (
                    "# Part 4\n\n"
                    "Teams doubled quarterly launches while customer retention stayed flat.\n"
                ),
                "applied_changes": ["Clarified release cadence to quarterly launches."],
            }
        return {
            "choices": [{"message": {"content": json.dumps(payload)}}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150},
            "cost_usd": 0.0005,
        }

    async def fake_embedding(**kwargs: Any) -> dict[str, Any]:
        _ = kwargs
        return {
            "data": [{"embedding": [0.1, 0.2, 0.3, 0.4]}],
            "usage": {"prompt_tokens": 10, "total_tokens": 10},
            "cost_usd": 0.0001,
        }

    refs_dir = tmp_path / "refs"
    refs_dir.mkdir()
    (refs_dir / "sample-cover.png").write_bytes(PNG_BYTES)

    async def fake_feed_fetch(url: str) -> bytes:
        _ = url
        return (
            b'<?xml version="1.0"?><rss version="2.0"><channel><title>Sample Feed</title>'
            b"<item><title>SQLite Vector Benchmarks</title><link>https://example.com/1</link>"
            b"<description>Local SQLite vector search dropped latency.</description></item>"
            b"</channel></rss>"
        )

    app = create_app(
        db_path=tmp_path / "store.db",
        contract_path=tmp_path / "voice_contract.yaml",
        drafts_dir=tmp_path / "drafts",
        images_dir=tmp_path / "images",
        refs_dir=refs_dir,
        studio_dist_dir=tmp_path / "no-dist",
        llm_client_factory=lambda: LLMClient(
            completion_fn=fake_completion,
            embedding_fn=fake_embedding,
            transcribe_fn=fake_transcribe,
            image_fn=fake_image,
        ),
        feed_fetch_fn=fake_feed_fetch,
    )
    return TestClient(app)


def test_studio_api_overview_lint_polish_and_ban_phrase(tmp_path: Path) -> None:
    client = _make_test_app(tmp_path)

    overview = client.get("/api/overview")
    assert overview.status_code == 200
    assert overview.json()["reference_images"] == 1

    # Fresh clone without studio/dist serves a clean onboarding page instead of 404 JSON
    landing = client.get("/")
    assert landing.status_code == 200
    assert "npm run build" in landing.text
    assert "/docs" in landing.text

    lint_res = client.post(
        "/api/lint",
        json={"text": "We leverage robust tools — delivering value nobody asked for."},
    )
    assert lint_res.status_code == 200
    rule_ids = {v["rule_id"] for v in lint_res.json()["violations"]}
    assert {"banned_phrase", "no_em_dash", "no_nobody_trope"}.issubset(rule_ids)

    ban_res = client.post("/api/contract/ban-phrase", json={"phrase": "paradigm shift"})
    assert ban_res.status_code == 200
    assert "paradigm shift" in ban_res.json()["banned_phrases"]

    polish_res = client.post(
        "/api/polish",
        json={
            "text": (
                "# Sample Essay\n\n"
                "Teams doubled quarterly launches after adopting AI coding tools across squads.\n\n"
                "When output becomes cheap, old proxies for impact stop working.\n\n"
                "## What Counts Next\n\n"
                "Impact starts where generation ends and customer workflows steadily improve.\n"
            ),
            "mode": "deterministic",
        },
    )
    assert polish_res.status_code == 200
    assert "*When output becomes cheap, old proxies for impact stop working.*" in (
        polish_res.json()["polished_text"]
    )


def test_studio_api_ideas_voice_transcribe_drafts_and_images(tmp_path: Path) -> None:
    client = _make_test_app(tmp_path)

    # Create, list, update, delete idea
    created = client.post(
        "/api/ideas",
        json={"title": "Voice spark", "content": "Raw thought.", "tags": ["agents"]},
    )
    assert created.status_code == 200
    idea_id = created.json()["id"]

    listed = client.get("/api/ideas")
    assert len(listed.json()) == 1

    updated = client.patch(f"/api/ideas/{idea_id}", json={"status": "drafted"})
    assert updated.status_code == 200
    assert updated.json()["status"] == "drafted"

    # Voice note transcription endpoint
    transcribed = client.post(
        "/api/ideas/transcribe",
        files={"audio": ("memo.webm", b"fake-audio-bytes", "audio/webm")},
    )
    assert transcribed.status_code == 200
    assert transcribed.json()["source_kind"] == "voice_note"
    assert "customer outcomes" in transcribed.json()["content"]

    assert client.delete(f"/api/ideas/{idea_id}").status_code == 200

    # Drafts save + load + list
    save_res = client.put(
        "/api/drafts/part4.md",
        json={"content": "# Part 4\n\nTeams doubled releases while retention stayed flat.\n"},
    )
    assert save_res.status_code == 200
    assert len(client.get("/api/drafts").json()) == 1
    assert "retention stayed flat" in client.get("/api/drafts/part4.md").json()["content"]

    # Images list + generate + serve
    gen_res = client.post(
        "/api/images/generate",
        json={
            "draft_filename": "part4.md",
            "palette": "indigo",
            "archetype": "nautical_map",
        },
    )
    assert gen_res.status_code == 200
    body = gen_res.json()
    assert body["palette"] == "indigo"
    assert body["archetype"] == "nautical_map"
    img_fetch = client.get(body["url"])
    assert img_fetch.status_code == 200
    assert img_fetch.content == PNG_BYTES

    # Stances & telemetry endpoints respond cleanly
    assert client.get("/api/stances").status_code == 200
    assert client.get("/api/telemetry").status_code == 200

    # Feeds & Inspiration Harvester endpoints
    added_feed = client.post(
        "/api/feeds",
        json={"title": "Sample Feed", "url": "https://example.com/feed"},
    )
    assert added_feed.status_code == 200
    feed_id = added_feed.json()["id"]
    assert len(client.get("/api/feeds").json()) == 1

    fetched_articles = client.get("/api/feeds/articles")
    assert fetched_articles.status_code == 200
    assert len(fetched_articles.json()["articles"]) == 1

    harvested = client.post(
        "/api/feeds/harvest",
        json={
            "title": "SQLite Vector Benchmarks",
            "quote": "Local SQLite vector search dropped latency.",
            "source_url": "https://example.com/1",
            "angle_note": "Matches our migration findings.",
        },
    )
    assert harvested.status_code == 200
    assert harvested.json()["source_kind"] == "harvest"
    assert harvested.json()["status"] == "spark"
    assert client.delete(f"/api/feeds/{feed_id}").status_code == 200


def test_studio_api_revise_and_enriched_stance_edges(tmp_path: Path) -> None:
    client = _make_test_app(tmp_path)

    # Seed two stances and a refines edge directly in SQLite
    db = Database(tmp_path / "store.db")
    db.upsert_stance(
        stance_id="st-old",
        topic_cluster="ai-roi",
        position_summary="Measure AI adoption by how many engineers use copilots weekly.",
        embedding=[0.1, 0.2, 0.3],
        status="evolved",
    )
    db.upsert_stance(
        stance_id="st-new",
        topic_cluster="ai-roi",
        position_summary="Measure AI ROI by customer outcomes, not developer output volume.",
        embedding=[0.1, 0.2, 0.31],
        status="active",
    )
    db.add_stance_edge(
        source_stance_id="st-new",
        target_stance_id="st-old",
        relation="refines",
        post_id="run-1",
    )

    stances_res = client.get("/api/stances")
    assert stances_res.status_code == 200
    edges = stances_res.json()["edges"]
    assert len(edges) == 1
    assert edges[0]["source_topic"] == "ai-roi"
    assert "customer outcomes" in edges[0]["source_summary"]
    assert "engineers use copilots" in edges[0]["target_summary"]

    revise_res = client.post(
        "/api/revise",
        json={
            "text": "# Part 4\n\nTeams doubled releases while retention stayed flat.\n",
            "comments": [
                {
                    "id": "c1",
                    "selected_text": "Teams doubled releases",
                    "comment": "Specify quarterly launches.",
                    "line_number": 3,
                }
            ],
        },
    )
    assert revise_res.status_code == 200
    body = revise_res.json()
    assert "quarterly launches" in body["revised_text"]
    assert len(body["applied_changes"]) == 1
    assert body["token_cost_usd"] == 0.0005


def test_studio_api_community_and_relationships(tmp_path: Path) -> None:
    client = _make_test_app(tmp_path)

    client.put(
        "/api/drafts/part4.md",
        json={
            "content": (
                "# When Output Is Cheap\n\n"
                "> When output becomes cheap, our old metrics stop working.\n\n"
                "Teams doubled quarterly launches while customer retention stayed flat.\n"
            )
        },
    )

    comm = client.post(
        "/api/communities",
        json={
            "name": "Code Like A Girl Chat",
            "platform": "Substack Chat",
            "url": "https://codelikeagirl.substack.com/chat",
            "ritual_name": "Rise Together Thursday",
            "cadence_day": "Thursday",
            "traffic_tier": "high",
        },
    )
    assert comm.status_code == 200
    comm_id = comm.json()["id"]

    blurb = client.post(
        "/api/communities/draft-blurb",
        json={
            "community_id": comm_id,
            "draft_filename": "part4.md",
            "mode": "deterministic",
        },
    )
    assert blurb.status_code == 200
    assert "Rise Together Thursday" in blurb.json()["blurb_text"]

    shared = client.post(
        f"/api/communities/{comm_id}/log-share",
        json={"post_title": "When Output Is Cheap", "note": "Rise Together Thursday"},
    )
    assert shared.status_code == 200
    assert shared.json()["last_shared_post"] == "When Output Is Cheap"

    rel = client.post(
        "/api/relationships",
        json={"name": "Maya AI", "publication": "She Writes AI", "status": "peer"},
    )
    assert rel.status_code == 200
    rel_id = rel.json()["id"]

    engaged = client.post(
        f"/api/relationships/{rel_id}/engage",
        json={"kind": "commented", "summary": "Commented on her evals post."},
    )
    assert engaged.status_code == 200

    hub = client.get("/api/communities")
    assert hub.status_code == 200
    assert len(hub.json()["communities"]) == 1
    assert len(hub.json()["relationships"]) == 1
    assert len(hub.json()["logs"]) == 2

    assert client.delete(f"/api/relationships/{rel_id}").status_code == 200
    assert client.delete(f"/api/communities/{comm_id}").status_code == 200


def test_studio_api_author_bio_and_auto_inspiration_picks(tmp_path: Path) -> None:
    client = _make_test_app(tmp_path)

    bio_res = client.put(
        "/api/settings/author-bio",
        json={"author_bio": "I am an applied AI leader writing about production systems."},
    )
    assert bio_res.status_code == 200
    assert "applied AI leader" in bio_res.json()["author_bio"]

    client.post(
        "/api/feeds",
        json={"title": "Code Like A Girl", "url": "https://codelikeagirl.substack.com/feed"},
    )
    client.put(
        "/api/drafts/part4.md",
        json={"content": "# When Output Is Cheap\n\n> Old metrics stop working.\n"},
    )
    comm = client.post(
        "/api/communities",
        json={
            "name": "Code Like A Girl Chat",
            "ritual_name": "Rise Together Thursday",
            "cadence_day": "Thursday",
        },
    ).json()

    picks = client.get(f"/api/communities/inspiration-picks?focus=auto&community_id={comm['id']}")
    assert picks.status_code == 200
    assert picks.json()["focus"] == "women_in_tech"
    assert len(picks.json()["picks"]) == 1

    ai_comm = client.post(
        "/api/communities",
        json={
            "name": "Applied AI Builders Chat",
            "ritual_name": "Weekly Demo Thread",
            "cadence_day": "Friday",
        },
    ).json()
    ai_picks = client.get(
        f"/api/communities/inspiration-picks?focus=auto&community_id={ai_comm['id']}"
    )
    assert ai_picks.status_code == 200
    assert ai_picks.json()["focus"] == "applied_ai"

    blurb = client.post(
        "/api/communities/draft-blurb",
        json={
            "community_id": comm["id"],
            "draft_filename": "part4.md",
            "include_inspiration": True,
            "mode": "deterministic",
        },
    )
    assert blurb.status_code == 200
    body = blurb.json()
    assert "applied AI leader" in body["blurb_text"]
    assert "SQLite Vector Benchmarks" in body["blurb_text"]
    assert body["inspiration_used"]["title"] == "SQLite Vector Benchmarks"


def test_studio_api_publish_draft_syncs_stances_and_is_idempotent(tmp_path: Path) -> None:
    client = _make_test_app(tmp_path)
    content = (
        "# When Output Is Cheap\n\n"
        "Teams doubled quarterly launches while customer retention stayed flat.\n"
    )
    client.put("/api/drafts/part4.md", json={"content": content})

    before = client.get("/api/drafts").json()
    assert before[0]["published"] is False

    pub = client.post("/api/drafts/part4.md/publish", json={"content": content})
    assert pub.status_code == 200
    body = pub.json()
    assert body["status"] == "published"
    assert body["already_published"] is False
    assert len(body["stances_created"]) == 1
    assert body["new_stances"][0]["topic_cluster"] == "ai-impact-metrics"

    after = client.get("/api/drafts").json()
    assert after[0]["published"] is True

    # Publishing the exact same content a second time is safely idempotent
    pub_again = client.post("/api/drafts/part4.md/publish", json={"content": content})
    assert pub_again.status_code == 200
    assert pub_again.json()["already_published"] is True


def test_studio_api_compile_draft_in_place_and_as_companion_note(tmp_path: Path) -> None:
    client = _make_test_app(tmp_path)
    outline = (
        "# When Output Is Cheap\n\n"
        "Teams doubled quarterly launches while customer retention stayed flat.\n"
    )
    client.put("/api/drafts/ep1.md", json={"content": outline})

    compiled = client.post(
        "/api/drafts/ep1.md/compile",
        json={"content": outline, "target_format": "long_post", "save_as_new_file": False},
    )
    assert compiled.status_code == 200
    body = compiled.json()
    assert body["filename"] == "ep1.md"
    assert body["status"] == "passed"
    assert body["citations_count"] == 1
    assert body["draft_text"].startswith("# When Output Is Cheap")

    # Companion Substack Note saves into a separate file without overwriting ep1.md
    note = client.post(
        "/api/drafts/ep1.md/compile",
        json={"content": outline, "target_format": "short_post", "save_as_new_file": True},
    )
    assert note.status_code == 200
    assert note.json()["filename"] == "ep1_note.md"
    assert client.get("/api/drafts/ep1_note.md").status_code == 200
