"""Deterministic reference-image loader and multi-style editorial cover generator (v0.2)."""

from __future__ import annotations

import base64
import hashlib
import os
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from meijin.llm.client import LLMClient

DEFAULT_REFS_DIR = Path(".meijin/sources/substack/images")
DEFAULT_EYEBROW = "FIELD NOTES"


def default_eyebrow() -> str:
    """Resolve cover eyebrow label from MEIJIN_PUBLICATION_EYEBROW or generic default."""
    return os.getenv("MEIJIN_PUBLICATION_EYEBROW", DEFAULT_EYEBROW)
DEFAULT_IMAGES_DIR = Path(".meijin/images")

PaletteName = Literal["auto", "parchment", "indigo", "terracotta", "sage", "ochre"]
ArchetypeName = Literal[
    "auto",
    "botanical",
    "nautical_map",
    "diorama",
    "craft_box",
    "human_hands",
    "editorial_object",
]

COVER_PALETTES: dict[str, str] = {
    "indigo": (
        "Deep textured slate-indigo linen background across the full canvas with crisp "
        "warm-cream serif typography on the left."
    ),
    "terracotta": (
        "Rich warm terracotta / burnt-rust textured paper background across the full canvas "
        "with warm-cream serif typography on the left."
    ),
    "sage": (
        "Muted sage-moss botanical textured paper background across the full canvas with "
        "dark olive-charcoal serif typography on the left."
    ),
    "ochre": (
        "Sunlit warm ochre-honey plaster/paper background with soft dappled window shadows "
        "and dark espresso serif typography on the left."
    ),
    "parchment": (
        "Warm antique cream parchment background with dark espresso serif typography on the left."
    ),
}

SCENE_ARCHETYPES: dict[str, str] = {
    "botanical": (
        "Botanical & organic editorial still life (living plants, fruit branches, ceramic pots, "
        "pruning, roots, or garden craft in natural dappled sunlight). "
        "Strictly NO gears, NO clockwork, NO study desk, NO bookshelves."
    ),
    "nautical_map": (
        "Tactile cartographic or maritime surrealism (folded vintage maps, paper boats vs. real "
        "wooden vessels, water ripples, lighthouses, or hand-held navigation over sea/terrain). "
        "Strictly NO study desk, NO bookshelves, NO gears."
    ),
    "diorama": (
        "Miniature architectural or cutaway diorama (tiered wooden rooms, bridges crossing into "
        "messy physical terrain, glass cloches, or small sunlit workshops). "
        "Strictly NO giant gears or repetitive brass scales."
    ),
    "craft_box": (
        "Overhead or 3/4 tactile craft composition (wooden sorting boxes, ceramic vessels, "
        "hand-carved blocks, paper origami vs. solid stone/wood, woven thread, or workshop tools "
        "arranged cleanly on textured colored linen). Strictly NO study desk or bookshelves."
    ),
    "human_hands": (
        "Expressive painterly human hands entering from frame edges collaborating, sorting, "
        "passing tangible objects, or connecting handwritten field notes with golden thread "
        "from an overhead editorial perspective. Strictly NO clockwork machines."
    ),
    "editorial_object": (
        "Single restrained sculptural metaphor object on a clean minimalist surface with warm "
        "studio lighting. Avoid repeating gears, magnifying glasses, or cluttered library shelves."
    ),
}

_PALETTE_CYCLE = ("indigo", "terracotta", "sage", "ochre", "parchment")
_ARCHETYPE_CYCLE = ("botanical", "nautical_map", "diorama", "craft_box", "human_hands")

_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
_MIME_TO_EXT = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
}


class ReferenceImage(BaseModel):
    """A validated local reference image encoded for multimodal style guidance."""

    path: Path
    mime_type: str
    data_b64: str


class GeneratedImageResult(BaseModel):
    """Metadata and file path for a generated editorial cover image."""

    output_path: Path
    model: str
    mime_type: str
    bytes_written: int = Field(..., ge=1)
    palette: str
    archetype: str
    reference_files: list[str] = Field(default_factory=list)
    prompt: str


def detect_image_mime(raw_bytes: bytes, fallback_ext: str = ".png") -> str:
    """Detect image MIME type deterministically from file magic bytes."""
    if raw_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw_bytes.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if raw_bytes[:4] == b"RIFF" and raw_bytes[8:12] == b"WEBP":
        return "image/webp"
    ext = fallback_ext.lower()
    if ext in {".jpg", ".jpeg"}:
        return "image/jpeg"
    if ext == ".webp":
        return "image/webp"
    return "image/png"


def select_palette_and_archetype(
    title: str,
    *,
    palette: PaletteName = "auto",
    archetype: ArchetypeName = "auto",
) -> tuple[str, str]:
    """Deterministically pick a diverse palette and non-desk scene archetype from title hash."""
    digest = hashlib.sha256(title.strip().lower().encode("utf-8")).digest()
    chosen_palette = (
        _PALETTE_CYCLE[digest[0] % len(_PALETTE_CYCLE)] if palette == "auto" else palette
    )
    chosen_archetype = (
        _ARCHETYPE_CYCLE[digest[1] % len(_ARCHETYPE_CYCLE)] if archetype == "auto" else archetype
    )
    return chosen_palette, chosen_archetype


def load_reference_images(
    refs_dir: Path | str,
    *,
    max_refs: int = 3,
    diversify: bool = True,
) -> list[ReferenceImage]:
    """Load up to max_refs local reference images, sampling across archive covers for variety."""
    root = Path(refs_dir)
    if not root.exists():
        return []

    if root.is_file():
        candidates = [root] if root.suffix.lower() in _IMAGE_EXTENSIONS else []
    else:
        all_imgs = [
            p for p in root.iterdir() if p.is_file() and p.suffix.lower() in _IMAGE_EXTENSIONS
        ]
        covers = sorted(p for p in all_imgs if "cover" in p.stem.lower())
        others = sorted(p for p in all_imgs if "cover" not in p.stem.lower())
        pool = covers if covers else others

        if diversify and len(pool) > max_refs and max_refs > 1:
            # Spread picks evenly across the sorted cover pool instead of clustering on one series.
            step = (len(pool) - 1) / (max_refs - 1)
            indices = sorted({round(i * step) for i in range(max_refs)})
            candidates = [pool[idx] for idx in indices]
        else:
            candidates = pool[:max_refs]

    loaded: list[ReferenceImage] = []
    for img_path in candidates[:max_refs]:
        raw = img_path.read_bytes()
        if not raw:
            continue
        mime = detect_image_mime(raw, fallback_ext=img_path.suffix)
        loaded.append(
            ReferenceImage(
                path=img_path,
                mime_type=mime,
                data_b64=base64.b64encode(raw).decode("ascii"),
            )
        )
    return loaded


def extract_article_title_and_summary(draft_text: str) -> tuple[str, str]:
    """Extract the '# Title' and first concise prose sentences from a Markdown draft."""
    title = "Untitled Article"
    body_lines: list[str] = []
    for line in draft_text.replace("\r\n", "\n").splitlines():
        stripped = line.strip()
        if not stripped or stripped == "***" or stripped.startswith("---"):
            continue
        if stripped.startswith("# ") and title == "Untitled Article":
            title = stripped[2:].strip()
            continue
        if stripped.startswith("#"):
            continue
        body_lines.append(stripped.strip("*"))

    joined = " ".join(body_lines)
    summary = " ".join(joined.split()[:70])
    return title, summary


def build_editorial_cover_prompt(
    *,
    title: str,
    summary: str,
    eyebrow: str | None = None,
    series_label: str = "",
    metaphor_notes: str = "",
    palette: str = "indigo",
    archetype: str = "craft_box",
) -> str:
    """Build a style-consistent yet visually varied prompt across palettes and scene worlds."""
    active_eyebrow = eyebrow if eyebrow is not None else default_eyebrow()
    palette_desc = COVER_PALETTES.get(palette, COVER_PALETTES["indigo"])
    archetype_desc = SCENE_ARCHETYPES.get(archetype, SCENE_ARCHETYPES["craft_box"])

    series_block = (
        f'- Below the title, print the small uppercase sans-serif label "{series_label}" '
        "with a subtle thin accent line beneath it.\n"
        if series_label
        else "- Below the title, place a subtle thin horizontal accent line.\n"
    )
    metaphor_block = (
        f"- Specific visual metaphor on the right side: {metaphor_notes}\n"
        if metaphor_notes
        else (
            "- Invent one fresh, tactile, storybook-surreal physical metaphor on the right side "
            "that captures the core tension of the article without repeating past motifs.\n"
        )
    )
    return (
        "Create a new 3:2 landscape hand-painted tactile editorial cover illustration sharing "
        "the craft quality, painterly brushwork, and serif typography layout of the attached "
        "reference images, while intentionally varying the color palette and setting.\n\n"
        "COLOR PALETTE & BACKGROUND:\n"
        f"- {palette_desc}\n\n"
        "TYPOGRAPHY (LEFT 40%):\n"
        f'- Top eyebrow in small uppercase sans-serif: "{active_eyebrow}".\n'
        f'- Main headline in large classic serif type, left-aligned: "{title}".\n'
        f"{series_block}\n"
        "SCENE WORLD & VISUAL METAPHOR (RIGHT 60%):\n"
        f"- Scene direction: {archetype_desc}\n"
        f"{metaphor_block}"
        "- Keep composition uncluttered with natural depth, tactile grain, zero watermarks, "
        "and zero stray text printed on objects.\n\n"
        f"ARTICLE CONTEXT:\n{summary}"
    )


async def generate_article_image(
    *,
    draft_path: Path | str,
    llm_client: LLMClient,
    refs_dir: Path | str = DEFAULT_REFS_DIR,
    output_path: Path | str | None = None,
    eyebrow: str | None = None,
    series_label: str = "",
    metaphor_notes: str = "",
    palette: PaletteName = "auto",
    archetype: ArchetypeName = "auto",
    aspect_ratio: str = "3:2",
    max_refs: int = 3,
) -> GeneratedImageResult:
    """Generate a style-matched, visually varied cover image for a draft."""
    source = Path(draft_path)
    raw_bytes = source.read_bytes()
    try:
        draft_text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        draft_text = raw_bytes.decode("cp1252")

    title, summary = extract_article_title_and_summary(draft_text)
    chosen_palette, chosen_archetype = select_palette_and_archetype(
        title, palette=palette, archetype=archetype
    )
    refs = load_reference_images(refs_dir, max_refs=max_refs, diversify=True)
    prompt = build_editorial_cover_prompt(
        title=title,
        summary=summary,
        eyebrow=eyebrow,
        series_label=series_label,
        metaphor_notes=metaphor_notes,
        palette=chosen_palette,
        archetype=chosen_archetype,
    )

    image_bytes, mime_type = await llm_client.generate_image(
        prompt=prompt,
        reference_images=[(r.mime_type, r.data_b64) for r in refs],
        aspect_ratio=aspect_ratio,
    )

    ext = _MIME_TO_EXT.get(mime_type, ".png")
    if output_path is not None:
        target = Path(output_path)
    else:
        slug = re.sub(r"[^a-z0-9]+", "-", source.stem.lower()).strip("-") or "cover"
        target = DEFAULT_IMAGES_DIR / f"{slug}{ext}"

    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(image_bytes)

    return GeneratedImageResult(
        output_path=target,
        model=llm_client.image_model,
        mime_type=mime_type,
        bytes_written=len(image_bytes),
        palette=chosen_palette,
        archetype=chosen_archetype,
        reference_files=[r.path.name for r in refs],
        prompt=prompt,
    )
