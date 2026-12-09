"""Deterministic source ingestion for Markdown, text, PDF, and RSS/Atom feeds."""

from meijin.ingest.parser import DEFAULT_MAX_SOURCE_CHARS, ParsedSource, parse_source_file
from meijin.ingest.rss import (
    FeedArticle,
    attach_stance_matches,
    fetch_feed_articles,
    html_to_clean_text,
    parse_feed_xml,
)

__all__ = [
    "DEFAULT_MAX_SOURCE_CHARS",
    "FeedArticle",
    "ParsedSource",
    "attach_stance_matches",
    "fetch_feed_articles",
    "html_to_clean_text",
    "parse_feed_xml",
    "parse_source_file",
]
