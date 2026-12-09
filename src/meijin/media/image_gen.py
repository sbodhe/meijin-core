"""Deterministic reference-image loader and editorial cover generator (v0.2)."""

from __future__ import annotations

import base64
import re
from pathlib import Path

from pydantic import BaseModel, Field

from meijin.llm.client import LLMClient

DEFAULT_REFS_DIR = Path(".meijin/sources/substack/images")
DEFAULT_IMAGES_DIR = Path(".meijin/images")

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


def load_reference_images(
    refs_dir: Path | str,
    *,
    max_refs: int = 3,
) -> list[ReferenceImage]:
    """Load up to max_refs local reference images, prioritizing *-cover.* files."""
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
        candidates = covers + others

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
    eyebrow: str = "AI FROM THE TRENCHES",
    series_label: str = "",
    metaphor_notes: str = "",
) -> str:
    """Build a style-consistent prompt matching the attached reference cover cards."""
    series_block = (
        f'- Below the title, print the small uppercase sans-serif label "{series_label}" '
        "with a thin delicate antique-gold horizontal accent rule beneath it.\n"
        if series_label
        else "- Below the title, place a thin delicate antique-gold horizontal accent rule.\n"
    )
    metaphor_block = (
        f"Visual metaphor to illustrate on the right side: {metaphor_notes}\n"
        if metaphor_notes
        else (
            "Invent one clever, restrained vintage mechanical or editorial physical metaphor "
            "on the right side that visually captures the core tension of the article.\n"
        )
    )
    return (
        "Create a new landscape editorial cover illustration matching the EXACT visual style, "
        "color palette, lighting, texture, and layout of the attached reference cover images.\n\n"
        "LAYOUT AND TYPOGRAPHY (LEFT 40%):\n"
        "- Warm antique parchment paper background fading smoothly into the right-side scene.\n"
        f'- Top eyebrow in small uppercase dark-brown sans-serif: "{eyebrow}".\n'
        f'- Main headline in large classic dark-espresso serif type, left-aligned: "{title}".\n'
        f"{series_block}\n"
        "ILLUSTRATION STYLE (RIGHT 60%):\n"
        "- Painterly vintage editorial illustration resting on a warm wooden workbench with "
        "softly blurred classic books in the background.\n"
        "- Signature materials: aged antique brass/gold and rich cobalt-blue enamel.\n"
        "- Crisp, uncrowded composition; no extra text, watermarks, or logos on the objects.\n"
        f"{metaphor_block}\n"
        f"ARTICLE CONTEXT:\n{summary}"
    )


async def generate_article_image(
    *,
    draft_path: Path | str,
    llm_client: LLMClient,
    refs_dir: Path | str = DEFAULT_REFS_DIR,
    output_path: Path | str | None = None,
    eyebrow: str = "AI FROM THE TRENCHES",
    series_label: str = "",
    metaphor_notes: str = "",
    aspect_ratio: str = "3:2",
    max_refs: int = 3,
) -> GeneratedImageResult:
    """Generate a style-matched cover image for a draft using reference images."""
    source = Path(draft_path)
    raw_bytes = source.read_bytes()
    try:
        draft_text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        draft_text = raw_bytes.decode("cp1252")

    title, summary = extract_article_title_and_summary(draft_text)
    refs = load_reference_images(refs_dir, max_refs=max_refs)
    prompt = build_editorial_cover_prompt(
        title=title,
        summary=summary,
        eyebrow=eyebrow,
        series_label=series_label,
        metaphor_notes=metaphor_notes,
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
        reference_files=[r.path.name for r in refs],
        prompt=prompt,
    )
