"""Unit tests for reference-guided editorial image generation (zero network calls)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from meijin.llm.client import LLMClient
from meijin.media.image_gen import (
    build_editorial_cover_prompt,
    detect_image_mime,
    extract_article_title_and_summary,
    generate_article_image,
    load_reference_images,
)

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPG_BYTES = b"\xff\xd8\xff\xe0" + b"\x00" * 32


def test_detect_mime_and_load_reference_images_prioritizes_covers(tmp_path: Path) -> None:
    assert detect_image_mime(PNG_BYTES) == "image/png"
    assert detect_image_mime(JPG_BYTES, fallback_ext=".png") == "image/jpeg"

    (tmp_path / "post-inline-1.png").write_bytes(PNG_BYTES)
    (tmp_path / "a-post-cover.png").write_bytes(JPG_BYTES)  # jpeg bytes in .png file
    (tmp_path / "b-post-cover.jpg").write_bytes(JPG_BYTES)
    (tmp_path / "notes.txt").write_text("ignored", encoding="utf-8")

    refs = load_reference_images(tmp_path, max_refs=2)
    assert len(refs) == 2
    assert [r.path.name for r in refs] == ["a-post-cover.png", "b-post-cover.jpg"]
    assert refs[0].mime_type == "image/jpeg"


def test_extract_title_summary_and_generate_article_image_mocked(tmp_path: Path) -> None:
    draft = tmp_path / "part4.md"
    draft.write_text(
        "# When Output Is Cheap, What Counts as Impact?\n\n"
        "Teams doubled launches after adopting AI tools while retention stayed flat.\n",
        encoding="utf-8",
    )
    refs_dir = tmp_path / "refs"
    refs_dir.mkdir()
    (refs_dir / "part3-cover.png").write_bytes(PNG_BYTES)

    title, summary = extract_article_title_and_summary(draft.read_text(encoding="utf-8"))
    assert title == "When Output Is Cheap, What Counts as Impact?"
    assert "retention stayed flat" in summary

    prompt = build_editorial_cover_prompt(
        title=title,
        summary=summary,
        series_label="THE 42 PROBLEM / PART 4",
        metaphor_notes="Brass balance scale weighing stamped gears against one cobalt keystone.",
    )
    assert "THE 42 PROBLEM / PART 4" in prompt
    assert "Brass balance scale" in prompt

    captured: dict[str, Any] = {}

    async def fake_image_fn(**kwargs: Any) -> tuple[bytes, str]:
        captured.update(kwargs)
        return PNG_BYTES, "image/png"

    client = LLMClient(image_model="gemini-3.1-flash-image", image_fn=fake_image_fn)
    out_file = tmp_path / "out" / "part4_cover.png"

    res = asyncio.run(
        generate_article_image(
            draft_path=draft,
            llm_client=client,
            refs_dir=refs_dir,
            output_path=out_file,
            series_label="THE 42 PROBLEM / PART 4",
        )
    )
    assert res.output_path == out_file
    assert out_file.exists()
    assert res.bytes_written == len(PNG_BYTES)
    assert res.reference_files == ["part3-cover.png"]
    assert len(captured["reference_images"]) == 1
    assert captured["aspect_ratio"] == "3:2"
