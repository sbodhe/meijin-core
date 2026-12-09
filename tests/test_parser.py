"""Unit tests for deterministic .md, .txt, and .pdf source ingestion."""

from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest

from meijin.ingest.parser import parse_source_file


def test_parse_markdown_and_txt_deterministic_sha256(tmp_path: Path) -> None:
    md_file = tmp_path / "note.md"
    md_file.write_text("# Latency Note\n\nLocal SQLite cut latency by 45%.\n", encoding="utf-8")

    first = parse_source_file(md_file)
    second = parse_source_file(md_file)

    assert first.artifact.source_type == "markdown"
    assert first.sha256 == second.sha256
    assert first.truncated is False
    assert first.page_count is None
    assert "Local SQLite cut latency by 45%." in first.raw_text

    txt_file = tmp_path / "note.txt"
    txt_file.write_bytes("Windows note with smart dash — tested cleanly.\n".encode("cp1252"))
    parsed_txt = parse_source_file(txt_file)
    assert parsed_txt.artifact.source_type == "text"
    assert "smart dash" in parsed_txt.raw_text


def test_parse_pdf_via_pymupdf(tmp_path: Path) -> None:
    pdf_path = tmp_path / "report.pdf"
    doc = pymupdf.open()
    page1 = doc.new_page()
    page1.insert_text((72, 72), "Page one finding: deterministic checks caught 92% of drift.")
    page2 = doc.new_page()
    page2.insert_text((72, 72), "Page two finding: local SQLite needed zero containers.")
    doc.save(str(pdf_path))
    doc.close()

    parsed = parse_source_file(pdf_path)
    assert parsed.artifact.source_type == "pdf"
    assert parsed.page_count == 2
    assert "[Page 1]" in parsed.raw_text
    assert "[Page 2]" in parsed.raw_text
    assert "92% of drift" in parsed.raw_text


def test_parse_truncation_and_error_cases(tmp_path: Path) -> None:
    long_file = tmp_path / "long.txt"
    long_file.write_text("A" * 500, encoding="utf-8")

    parsed = parse_source_file(long_file, max_chars=100)
    assert parsed.truncated is True
    assert parsed.char_count == 100
    assert len(parsed.raw_text) == 100

    bad_ext = tmp_path / "image.png"
    bad_ext.write_bytes(b"PNG")
    with pytest.raises(ValueError, match="Unsupported file type"):
        parse_source_file(bad_ext)

    empty_file = tmp_path / "empty.md"
    empty_file.write_text("   \n  ", encoding="utf-8")
    with pytest.raises(ValueError, match="no extractable text"):
        parse_source_file(empty_file)

    with pytest.raises(FileNotFoundError):
        parse_source_file(tmp_path / "missing.md")
