"""Deterministic source ingestion for Markdown, text, and PDF documents."""

from meijin.ingest.parser import DEFAULT_MAX_SOURCE_CHARS, ParsedSource, parse_source_file

__all__ = ["DEFAULT_MAX_SOURCE_CHARS", "ParsedSource", "parse_source_file"]
