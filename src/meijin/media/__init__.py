"""Reference-guided editorial image generation utilities."""

from meijin.media.image_gen import (
    DEFAULT_IMAGES_DIR,
    DEFAULT_REFS_DIR,
    GeneratedImageResult,
    ReferenceImage,
    build_editorial_cover_prompt,
    detect_image_mime,
    extract_article_title_and_summary,
    generate_article_image,
    load_reference_images,
)

__all__ = [
    "DEFAULT_IMAGES_DIR",
    "DEFAULT_REFS_DIR",
    "GeneratedImageResult",
    "ReferenceImage",
    "build_editorial_cover_prompt",
    "detect_image_mime",
    "extract_article_title_and_summary",
    "generate_article_image",
    "load_reference_images",
]
