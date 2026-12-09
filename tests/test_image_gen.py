"""Unit tests for reference-guided editorial image generation (zero network calls)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from meijin.llm.client import LLMClient
from meijin.media.image_gen import (
    COVER_PALETTES,
    SCENE_ARCHETYPES,
    build_editorial_cover_prompt,
    detect_image_mime,
    extract_article_title_and_summary,
    generate_article_image,
    load_reference_images,
    select_palette_and_archetype,
)

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPG_BYTES = b"\xff\xd8\xff\xe0" + b"\x00" * 32


def test_detect_mime_and_load_reference_images_diversifies_covers(tmp_path: Path) -> None:
    assert detect_image_mime(PNG_BYTES) == "image/png"
    assert detect_image_mime(JPG_BYTES, fallback_ext=".png") == "image/jpeg"

    (tmp_path / "post-inline-1.png").write_bytes(PNG_BYTES)
    (tmp_path / "a-post-cover.png").write_bytes(JPG_BYTES)  # jpeg bytes in .png file
    (tmp_path / "b-post-cover.jpg").write_bytes(JPG_BYTES)
    (tmp_path / "c-post-cover.png").write_bytes(PNG_BYTES)
    (tmp_path / "d-post-cover.png").write_bytes(PNG_BYTES)
    (tmp_path / "notes.txt").write_text("ignored", encoding="utf-8")

    # Spreads evenly across covers (first and last) instead of clustering on adjacent files.
    refs = load_reference_images(tmp_path, max_refs=2, diversify=True)
    assert len(refs) == 2
    assert [r.path.name for r in refs] == ["a-post-cover.png", "d-post-cover.png"]
    assert refs[0].mime_type == "image/jpeg"


def test_select_palette_and_archetype_rotates_outside_brass_desk() -> None:
    palettes = set()
    archetypes = set()
    for idx in range(12):
        pal, arch = select_palette_and_archetype(f"Article Title Variant {idx}")
        assert pal in COVER_PALETTES
        assert arch in SCENE_ARCHETYPES
        assert arch != "editorial_object"  # auto mode avoids defaulting back to brass desk
        palettes.add(pal)
        archetypes.add(arch)
    assert len(palettes) >= 3
    assert len(archetypes) >= 3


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
        palette="terracotta",
        archetype="botanical",
        metaphor_notes="A hand pruning away dozens of paper leaves so one real citrus fruit grows.",
    )
    assert "THE 42 PROBLEM / PART 4" in prompt
    assert "terracotta" in prompt.lower()
    assert "NO gears" in prompt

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
            palette="indigo",
            archetype="craft_box",
        )
    )
    assert res.output_path == out_file
    assert out_file.exists()
    assert res.palette == "indigo"
    assert res.archetype == "craft_box"
    assert res.bytes_written == len(PNG_BYTES)
    assert res.reference_files == ["part3-cover.png"]
    assert len(captured["reference_images"]) == 1
    assert captured["aspect_ratio"] == "3:2"
