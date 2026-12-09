"""Deterministic text extraction and SHA-256 hashing for .md, .txt, and .pdf files."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pymupdf
from pydantic import BaseModel, Field

from meijin.models.evidence import SourceArtifact, SourceType

DEFAULT_MAX_SOURCE_CHARS = 40_000

_SUPPORTED_EXTENSIONS: dict[str, SourceType] = {
    ".md": "markdown",
    ".markdown": "markdown",
    ".txt": "text",
    ".pdf": "pdf",
}


class ParsedSource(BaseModel):
    """Result of deterministic source ingestion."""

    artifact: SourceArtifact
    raw_text: str = Field(..., min_length=1)
    sha256: str = Field(..., min_length=64, max_length=64)
    char_count: int = Field(..., ge=1)
    truncated: bool = False
    page_count: int | None = None


def _decode_text_bytes(raw_bytes: bytes) -> str:
    try:
        return raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw_bytes.decode("cp1252")


def _extract_pdf_text(path: Path) -> tuple[str, int]:
    pages: list[str] = []
    with pymupdf.open(str(path)) as doc:
        page_count = len(doc)
        for idx, page in enumerate(doc, start=1):
            text = page.get_text("text").strip()
            if text:
                pages.append(f"[Page {idx}]\n{text}")
    return "\n\n".join(pages), page_count


def parse_source_file(
    path: Path | str,
    *,
    max_chars: int = DEFAULT_MAX_SOURCE_CHARS,
) -> ParsedSource:
    """Extract raw text and SHA-256 hash deterministically from .md, .txt, or .pdf."""
    target = Path(path)
    if not target.exists():
        raise FileNotFoundError(f"Source file not found: {target}")
    if not target.is_file():
        raise ValueError(f"Source path is not a file: {target}")

    ext = target.suffix.lower()
    if ext not in _SUPPORTED_EXTENSIONS:
        supported = ", ".join(sorted(_SUPPORTED_EXTENSIONS))
        raise ValueError(f"Unsupported file type '{ext}'. Supported extensions: {supported}")

    source_type = _SUPPORTED_EXTENSIONS[ext]
    page_count: int | None = None

    if source_type == "pdf":
        full_text, page_count = _extract_pdf_text(target)
    else:
        full_text = _decode_text_bytes(target.read_bytes())

    normalized = full_text.replace("\r\n", "\n").strip()
    if not normalized:
        raise ValueError(f"Source file contains no extractable text: {target}")

    sha256 = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    truncated = len(normalized) > max_chars
    final_text = normalized[:max_chars] if truncated else normalized

    artifact = SourceArtifact(
        id=f"src-{sha256[:12]}",
        source_type=source_type,
        raw_content_hash=sha256,
    )
    return ParsedSource(
        artifact=artifact,
        raw_text=final_text,
        sha256=sha256,
        char_count=len(final_text),
        truncated=truncated,
        page_count=page_count,
    )
