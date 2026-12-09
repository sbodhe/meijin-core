"""Reference-guided editorial image generation utilities."""

from meijin.media.image_gen import (
    COVER_PALETTES,
    DEFAULT_IMAGES_DIR,
    DEFAULT_REFS_DIR,
    SCENE_ARCHETYPES,
    ArchetypeName,
    GeneratedImageResult,
    PaletteName,
    ReferenceImage,
    build_editorial_cover_prompt,
    detect_image_mime,
    extract_article_title_and_summary,
    generate_article_image,
    load_reference_images,
    select_palette_and_archetype,
)

__all__ = [
    "COVER_PALETTES",
    "DEFAULT_IMAGES_DIR",
    "DEFAULT_REFS_DIR",
    "SCENE_ARCHETYPES",
    "ArchetypeName",
    "GeneratedImageResult",
    "PaletteName",
    "ReferenceImage",
    "build_editorial_cover_prompt",
    "detect_image_mime",
    "extract_article_title_and_summary",
    "generate_article_image",
    "load_reference_images",
    "select_palette_and_archetype",
]
