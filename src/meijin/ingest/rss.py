"""Deterministic RSS 2.0 / Atom feed parser and stance-overlap harvester (0 LLM calls)."""

from __future__ import annotations

import email.utils
import html
import re
import xml.etree.ElementTree as ET
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
from pydantic import BaseModel, Field

from meijin.storage.db import Database

_TAG_BLOCK_RE = re.compile(r"<(?:br|p|div|h[1-6]|li|tr)[^>]*>", flags=re.IGNORECASE)
_TAG_ANY_RE = re.compile(r"<[^>]+>")
_SPACE_RE = re.compile(r"[ \t]+")
_MULTI_NL_RE = re.compile(r"\n{3,}")
_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9]{3,}")

_STOPWORDS = {
    "this",
    "that",
    "with",
    "from",
    "your",
    "what",
    "when",
    "where",
    "which",
    "about",
    "into",
    "more",
    "than",
    "they",
    "them",
    "their",
    "have",
    "been",
    "will",
    "would",
    "could",
    "should",
    "just",
    "like",
    "some",
    "very",
    "make",
    "does",
    "dont",
    "over",
    "after",
    "before",
    "actually",
    "really",
    "looks",
}

FetchBytesFn = Callable[[str], Awaitable[bytes]]


class FeedArticle(BaseModel):
    """Normalized article entry fetched from an RSS or Atom feed."""

    title: str
    link: str
    feed_title: str
    author: str = ""
    published_at: str = ""
    excerpt: str = ""
    matched_stances: list[dict[str, Any]] = Field(default_factory=list)


def html_to_clean_text(raw_html: str) -> str:
    """Strip HTML tags and normalize whitespace deterministically."""
    text = _TAG_BLOCK_RE.sub("\n", raw_html)
    text = _TAG_ANY_RE.sub("", text)
    text = html.unescape(text)
    lines = [_SPACE_RE.sub(" ", ln).strip() for ln in text.splitlines()]
    return _MULTI_NL_RE.sub("\n\n", "\n".join(lines)).strip()


def _normalize_pubdate(raw: str) -> str:
    cleaned = raw.strip()
    if not cleaned:
        return ""
    try:
        return email.utils.parsedate_to_datetime(cleaned).isoformat()
    except Exception:
        return cleaned


def parse_feed_xml(
    xml_bytes: bytes,
    *,
    feed_title: str = "",
    limit: int = 8,
) -> list[FeedArticle]:
    """Parse RSS 2.0 or Atom XML bytes into normalized FeedArticle records."""
    root = ET.fromstring(xml_bytes)
    ns = {
        "content": "http://purl.org/rss/1.0/modules/content/",
        "dc": "http://purl.org/dc/elements/1.1/",
        "atom": "http://www.w3.org/2005/Atom",
    }

    articles: list[FeedArticle] = []

    # RSS 2.0
    channel = root.find("channel")
    if channel is not None:
        resolved_title = feed_title or (channel.findtext("title") or "RSS Feed").strip()
        for item in channel.findall("item")[:limit]:
            title = (item.findtext("title") or "Untitled").strip()
            link = (item.findtext("link") or "").strip()
            author = (
                item.findtext("dc:creator", namespaces=ns)
                or item.findtext("author")
                or ""
            ).strip()
            pub = _normalize_pubdate(item.findtext("pubDate") or "")
            raw_body = (
                item.findtext("content:encoded", namespaces=ns)
                or item.findtext("description")
                or ""
            )
            clean_body = html_to_clean_text(raw_body)
            excerpt = clean_body[:520].rstrip() + ("..." if len(clean_body) > 520 else "")
            articles.append(
                FeedArticle(
                    title=title,
                    link=link,
                    feed_title=resolved_title,
                    author=author,
                    published_at=pub,
                    excerpt=excerpt,
                )
            )
        return articles

    # Atom
    atom_title = (root.findtext("atom:title", namespaces=ns) or "Atom Feed").strip()
    resolved_title = feed_title or atom_title
    for entry in root.findall("atom:entry", namespaces=ns)[:limit]:
        title = (entry.findtext("atom:title", namespaces=ns) or "Untitled").strip()
        link_el = entry.find("atom:link", namespaces=ns)
        link = link_el.attrib.get("href", "").strip() if link_el is not None else ""
        author = (entry.findtext("atom:author/atom:name", namespaces=ns) or "").strip()
        pub = (
            entry.findtext("atom:published", namespaces=ns)
            or entry.findtext("atom:updated", namespaces=ns)
            or ""
        ).strip()
        raw_body = (
            entry.findtext("atom:content", namespaces=ns)
            or entry.findtext("atom:summary", namespaces=ns)
            or ""
        )
        clean_body = html_to_clean_text(raw_body)
        excerpt = clean_body[:520].rstrip() + ("..." if len(clean_body) > 520 else "")
        articles.append(
            FeedArticle(
                title=title,
                link=link,
                feed_title=resolved_title,
                author=author,
                published_at=pub,
                excerpt=excerpt,
            )
        )
    return articles


def attach_stance_matches(
    articles: list[FeedArticle],
    db: Database,
    *,
    max_matches: int = 2,
) -> list[FeedArticle]:
    """Deterministically tag each feed article with overlapping stances from SQLite FTS5."""
    enriched: list[FeedArticle] = []
    for article in articles:
        keywords = [
            tok.lower()
            for tok in _TOKEN_RE.findall(f"{article.title} {article.excerpt[:200]}")
            if tok.lower() not in _STOPWORDS
        ]
        # Deduplicate while preserving order; cap query terms to keep FTS5 fast & selective.
        unique_terms = list(dict.fromkeys(keywords))[:8]
        matched: list[dict[str, Any]] = []
        if unique_terms:
            fts_query = " OR ".join(unique_terms)
            for row in db.search_stances_fts(fts_query, limit=max_matches):
                matched.append(
                    {
                        "id": row["id"],
                        "topic_cluster": row["topic_cluster"],
                        "position_summary": row["position_summary"],
                        "status": row["status"],
                    }
                )
        enriched.append(article.model_copy(update={"matched_stances": matched}))
    return enriched


async def _default_fetch_bytes(url: str) -> bytes:
    async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as http:
        resp = await http.get(url, headers={"User-Agent": "meijin-core/0.3"})
        resp.raise_for_status()
        return resp.content


async def fetch_feed_articles(
    *,
    url: str,
    feed_title: str = "",
    limit: int = 8,
    fetch_fn: FetchBytesFn | None = None,
) -> list[FeedArticle]:
    """Fetch and parse an RSS/Atom feed URL deterministically."""
    fetcher = fetch_fn or _default_fetch_bytes
    xml_bytes = await fetcher(url)
    return parse_feed_xml(xml_bytes, feed_title=feed_title, limit=limit)
