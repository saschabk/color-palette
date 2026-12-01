"""Color-space helpers: sRGB <-> CIELAB (D65), vectorized with numpy.

CIELAB is used for all palette math because distances in Lab roughly match
how different two colors look to a person, which raw RGB distances do not.
"""
from __future__ import annotations

import numpy as np

# D65 reference white and the sRGB -> XYZ matrix (IEC 61966-2-1).
_WHITE_D65 = np.array([0.95047, 1.00000, 1.08883])
_RGB_TO_XYZ = np.array(
    [
        [0.4124564, 0.3575761, 0.1804375],
        [0.2126729, 0.7151522, 0.0721750],
        [0.0193339, 0.1191920, 0.9503041],
    ]
)
_XYZ_TO_RGB = np.linalg.inv(_RGB_TO_XYZ)
_EPSILON = 216 / 24389
_KAPPA = 24389 / 27

# Colors with chroma below this are treated as neutrals (grays, near-whites, near-blacks).
NEUTRAL_CHROMA = 10.0


def srgb_to_lab(rgb) -> np.ndarray:
    """Convert sRGB values in 0..255, shape (..., 3), to CIELAB, shape (..., 3)."""
    c = np.asarray(rgb, dtype=np.float64) / 255.0
    linear = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    xyz = (linear @ _RGB_TO_XYZ.T) / _WHITE_D65
    f = np.where(xyz > _EPSILON, np.cbrt(xyz), (_KAPPA * xyz + 16) / 116)
    lightness = 116 * f[..., 1] - 16
    a = 500 * (f[..., 0] - f[..., 1])
    b = 200 * (f[..., 1] - f[..., 2])
    return np.stack([lightness, a, b], axis=-1)


def lab_to_srgb(lab) -> np.ndarray:
    """Convert CIELAB, shape (..., 3), to sRGB uint8, clamping out-of-gamut values."""
    lab = np.asarray(lab, dtype=np.float64)
    fy = (lab[..., 0] + 16) / 116
    fx = fy + lab[..., 1] / 500
    fz = fy - lab[..., 2] / 200
    f = np.stack([fx, fy, fz], axis=-1)
    f3 = f**3
    xyz = np.where(f3 > _EPSILON, f3, (116 * f - 16) / _KAPPA) * _WHITE_D65
    linear = np.clip(xyz @ _XYZ_TO_RGB.T, 0.0, 1.0)
    c = np.where(linear <= 0.0031308, linear * 12.92, 1.055 * linear ** (1 / 2.4) - 0.055)
    return np.clip(np.round(c * 255), 0, 255).astype(np.uint8)


def delta_e76(lab1, lab2) -> np.ndarray:
    """CIE76 color difference (Euclidean distance in Lab). Broadcasts."""
    diff = np.asarray(lab1, dtype=np.float64) - np.asarray(lab2, dtype=np.float64)
    return np.sqrt(np.sum(diff * diff, axis=-1))


def chroma_hue(lab) -> tuple[np.ndarray, np.ndarray]:
    """Return (chroma, hue angle in degrees 0..360) for Lab colors."""
    lab = np.asarray(lab, dtype=np.float64)
    chroma = np.hypot(lab[..., 1], lab[..., 2])
    hue = np.degrees(np.arctan2(lab[..., 2], lab[..., 1])) % 360
    return chroma, hue


def to_hex(rgb) -> str:
    r, g, b = (int(v) for v in rgb)
    return f"#{r:02x}{g:02x}{b:02x}"


def hex_to_rgb(value: str) -> tuple[int, int, int]:
    value = value.lstrip("#")
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


def sort_order(labs) -> list[int]:
    """Indices that order colors for display.

    Neutrals come first, from light to dark; chromatic colors follow by hue
    angle (reds, oranges/browns, yellows, greens, blues, purples), and within a
    near-identical hue from light to dark.
    """
    labs = np.asarray(labs, dtype=np.float64).reshape(-1, 3)
    if len(labs) == 0:
        return []
    chroma, hue = chroma_hue(labs)
    neutral = chroma < NEUTRAL_CHROMA
    neutrals = sorted(np.flatnonzero(neutral), key=lambda i: -labs[i, 0])
    colorful = sorted(np.flatnonzero(~neutral), key=lambda i: (round(hue[i] / 5), -labs[i, 0]))
    return [int(i) for i in neutrals + colorful]
