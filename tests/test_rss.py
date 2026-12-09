"""Zero-network unit tests for deterministic RSS/Atom parsing and stance overlap matching."""

from __future__ import annotations

from pathlib import Path

from meijin.ingest.rss import attach_stance_matches, parse_feed_xml
from meijin.storage.db import Database

RSS_SAMPLE = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/">
  <channel>
    <title>Systems Notes</title>
    <item>
      <title>Why Local SQLite Beats Managed Vector Stores</title>
      <link>https://example.com/sqlite</link>
      <pubDate>Wed, 02 Dec 2026 17:00:00 GMT</pubDate>
      <content:encoded><![CDATA[
        <p>Local <em>SQLite</em> with sqlite-vec cuts latency cleanly.</p>
      ]]></content:encoded>
    </item>
  </channel>
</rss>
"""

ATOM_SAMPLE = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>Engineering Feed</title>
  <entry>
    <title>Deterministic Linting Before Agent Critics</title>
    <link href="https://example.com/linting" />
    <published>2026-12-05T12:00:00Z</published>
    <summary>Regex linters catch drift in milliseconds before calling an LLM.</summary>
  </entry>
</feed>
"""


def test_parse_rss_and_atom_feeds_and_attach_stance_matches(tmp_path: Path) -> None:
    rss_items = parse_feed_xml(RSS_SAMPLE)
    assert len(rss_items) == 1
    assert rss_items[0].feed_title == "Systems Notes"
    assert "sqlite-vec" in rss_items[0].excerpt
    assert "<p>" not in rss_items[0].excerpt

    atom_items = parse_feed_xml(ATOM_SAMPLE)
    assert len(atom_items) == 1
    assert atom_items[0].link == "https://example.com/linting"

    db = Database(tmp_path / "store.db")
    db.migrate()
    db.upsert_stance(
        stance_id="st-1",
        topic_cluster="local-sqlite",
        position_summary="Local SQLite with sqlite-vec removes Docker overhead.",
        embedding=[1.0, 0.0, 0.0],
        status="active",
    )

    enriched = attach_stance_matches(rss_items, db)
    assert len(enriched[0].matched_stances) == 1
    assert enriched[0].matched_stances[0]["id"] == "st-1"
