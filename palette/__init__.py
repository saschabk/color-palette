"""Extract the main color palette of an image."""
from .extract import (
    DEFAULT_SPECTRUM,
    DEFAULT_TONE,
    SPECTRUM_RANGE,
    TONE_RANGE,
    TONES,
    ImageError,
    Prepared,
    clamp_counts,
    extract_palette,
    load_image,
    prepare,
)

__all__ = [
    "DEFAULT_SPECTRUM",
    "DEFAULT_TONE",
    "SPECTRUM_RANGE",
    "TONE_RANGE",
    "TONES",
    "ImageError",
    "Prepared",
    "clamp_counts",
    "extract_palette",
    "load_image",
    "prepare",
]
