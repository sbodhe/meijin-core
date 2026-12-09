"""Zero-network unit tests for the local Meijin Studio FastAPI bridge."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from meijin.api.server import create_app
from meijin.llm.client import LLMClient

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def _make_test_app(tmp_path: Path) -> TestClient:
    async def fake_transcribe(**kwargs: Any) -> str:
        return "Voice note about measuring customer outcomes instead of pull request volume."

    async def fake_image(**kwargs: Any) -> tuple[bytes, str]:
        return PNG_BYTES, "image/png"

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
