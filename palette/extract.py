"""Palette extraction.

Pipeline: decode the upload -> downsample -> convert pixels to CIELAB ->
cluster with k-means -> keep the most prominent clusters that are visibly
different from each other -> order them for display.
"""
from __future__ import annotations

import io
import threading
import warnings
from dataclasses import dataclass, field

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError
from sklearn.cluster import KMeans

from .color import chroma_hue, delta_e76, lab_to_srgb, sort_order, srgb_to_lab, to_hex

# scikit-learn warns about an MKL memory leak on Windows for small inputs. It is
# harmless at these sizes and would only clutter the server log.
warnings.filterwarnings("ignore", message="KMeans is known to have a memory leak")

SAMPLE_MAX_SIDE = 200  # clustering runs on at most 200x200 = 40k pixels
EXPORT_MAX_SIZE = (2400, 4800)  # copy of the image kept for the PNG export
DISTINCT_THRESHOLDS = (10.0, 6.0, 3.0)  # minimum ΔE between swatches, relaxed in turn
CHROMA_BOOST = 100.0  # score = share * (1 + chroma / CHROMA_BOOST)
DARK_MAX_L = 25.0  # L* below this is "dark"
LIGHT_MIN_L = 60.0  # L* at or above this is "light"
MIN_BAND_SHARE = 0.02  # a band with fewer pixels than this falls back to...
FALLBACK_SHARE = 0.10  # ...the darkest / lightest 10% of the image

TONES = ("light", "medium", "dark")
SPECTRUM_RANGE = (8, 30)
TONE_RANGE = (3, 10)
DEFAULT_SPECTRUM = 18
DEFAULT_TONE = 7


class ImageError(ValueError):
    """The upload can't be used as an image. The message is safe to show to users."""


@dataclass
class Prepared:
    """An uploaded image, decoded once and ready for repeated palette extraction."""

    filename: str
    width: int
    height: int
    lab: np.ndarray  # (n, 3) CIELAB of the sampled, visible pixels
    keys: np.ndarray  # (n,) the same pixels as packed 24-bit RGB integers
    bands: dict  # "light" / "medium" / "dark" -> index array into `lab`
    export_image: Image.Image  # RGB, transparency flattened onto white
    _memo: dict = field(default_factory=dict, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)


def clamp_counts(spectrum, tone) -> tuple[int, int]:
    """Parse and clamp swatch counts coming from a request."""

    def parse(value, default, low, high):
        try:
            number = int(value)
        except (TypeError, ValueError):
            number = default
        return max(low, min(high, number))

    return (
        parse(spectrum, DEFAULT_SPECTRUM, *SPECTRUM_RANGE),
        parse(tone, DEFAULT_TONE, *TONE_RANGE),
    )


def load_image(data: bytes) -> Image.Image:
    """Decode uploaded bytes into an upright PIL image, or raise ImageError."""
    if not data:
        raise ImageError("The file is empty.")
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except Image.DecompressionBombError as exc:
        raise ImageError("That image has too many pixels to process.") from exc
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        raise ImageError(
            "That file isn't an image this tool can read. Try JPG, PNG, WebP, GIF or BMP."
        ) from exc
    try:
        return ImageOps.exif_transpose(img)
    except Exception:  # malformed EXIF should not block extraction
        return img


def prepare(img: Image.Image, filename: str = "image") -> Prepared:
    """Sample the image, convert it to Lab and split its pixels into tonal bands."""
    rgba = img.convert("RGBA")
    width, height = rgba.size

    sample = rgba.copy()
    sample.thumbnail((SAMPLE_MAX_SIDE, SAMPLE_MAX_SIDE), Image.Resampling.BOX)
    pixels = np.asarray(sample, dtype=np.uint8).reshape(-1, 4)
    pixels = pixels[pixels[:, 3] >= 128, :3]
    if len(pixels) == 0:
        raise ImageError("The image is fully transparent, so it has no colors to extract.")

    lab = srgb_to_lab(pixels)
    keys = (
        (pixels[:, 0].astype(np.int32) << 16)
        | (pixels[:, 1].astype(np.int32) << 8)
        | pixels[:, 2].astype(np.int32)
    )

    bands = split_tones(lab[:, 0])

    export_rgba = rgba.copy()
    export_rgba.thumbnail(EXPORT_MAX_SIZE, Image.Resampling.LANCZOS)
    export_image = Image.new("RGB", export_rgba.size, (255, 255, 255))
    export_image.paste(export_rgba, mask=export_rgba.getchannel("A"))

    return Prepared(
        filename=filename,
        width=width,
        height=height,
        lab=lab,
        keys=keys,
        bands=bands,
        export_image=export_image,
    )


def split_tones(lightness: np.ndarray) -> dict:
    """Split pixel indices into light / medium / dark bands by CIELAB L*.

    Fixed cut-offs keep the labels honest ("dark" really is dark). When a band
    would be nearly empty (a foggy photo with no real shadows), it falls back to
    the image's own extremes, so every row still shows something useful.
    """
    total = len(lightness)
    by_lightness = np.argsort(lightness, kind="stable")
    sorted_l = lightness[by_lightness]
    n_dark = int(np.searchsorted(sorted_l, DARK_MAX_L, side="left"))
    n_light = total - int(np.searchsorted(sorted_l, LIGHT_MIN_L, side="left"))
    minimum = max(1, int(total * MIN_BAND_SHARE))
    fallback = max(1, int(total * FALLBACK_SHARE))

    if n_dark < minimum:
        n_dark = min(fallback, total)
    if n_light < minimum:
        n_light = min(fallback, total)
    dark = by_lightness[:n_dark]
    light = by_lightness[total - n_light :]
    medium = by_lightness[n_dark : total - n_light]
    if len(medium) < minimum:
        medium = np.array_split(by_lightness, 3)[1]
    return {"light": light, "medium": medium, "dark": dark}


def pick_distinct(centers: np.ndarray, weights: np.ndarray, n: int) -> list[int]:
    """Choose up to n cluster indices: most prominent first, skipping look-alikes.

    Prominence is the cluster's pixel share with a small boost for saturated
    colors, so a small vivid accent can beat a slightly larger patch of gray.
    """
    weights = np.asarray(weights, dtype=np.float64)
    valid = np.flatnonzero(weights > 0)
    if n <= 0 or len(valid) == 0:
        return []
    share = weights / weights.sum()
    chroma, _ = chroma_hue(centers)
    score = share * (1 + chroma / CHROMA_BOOST)
    order = valid[np.argsort(-score[valid], kind="stable")]

    picked: list[int] = []
    for threshold in DISTINCT_THRESHOLDS:
        for i in order:
            if len(picked) >= n:
                return picked
            if i in picked:
                continue
            if not picked or delta_e76(centers[picked], centers[i]).min() >= threshold:
                picked.append(int(i))
    return picked


def main_colors(lab: np.ndarray, keys: np.ndarray, n: int) -> list[dict]:
    """The n main colors of a set of Lab pixels, ordered for display."""
    if n <= 0 or len(lab) == 0:
        return []

    unique_keys, first_index, counts = np.unique(keys, return_index=True, return_counts=True)
    unique_lab = lab[first_index]
    k = min(2 * n, len(unique_keys))  # over-cluster, then keep the best n
    if len(unique_keys) <= k:
        centers, weights = unique_lab, counts
    else:
        km = KMeans(n_clusters=k, init="k-means++", n_init=2, max_iter=100, random_state=0)
        labels = km.fit_predict(unique_lab, sample_weight=counts)
        centers = km.cluster_centers_
        weights = np.bincount(labels, weights=counts, minlength=k)

    chosen = centers[pick_distinct(centers, weights, n)]

    # Report each swatch's share as the fraction of pixels closest to it.
    dist = (
        np.sum(lab * lab, axis=1)[:, None]
        - 2 * lab @ chosen.T
        + np.sum(chosen * chosen, axis=1)[None, :]
    )
    share = np.bincount(np.argmin(dist, axis=1), minlength=len(chosen)) / len(lab)

    rgb = lab_to_srgb(chosen)
    return [
        {
            "hex": to_hex(rgb[i]),
            "rgb": [int(v) for v in rgb[i]],
            "share": round(float(share[i]), 4),
        }
        for i in sort_order(chosen)
    ]


def _row(prepared: Prepared, band: str, n: int) -> list[dict]:
    key = (band, n)
    with prepared._lock:
        cached = prepared._memo.get(key)
    if cached is None:
        index = slice(None) if band == "spectrum" else prepared.bands[band]
        cached = main_colors(prepared.lab[index], prepared.keys[index], n)
        with prepared._lock:
            prepared._memo[key] = cached
    return [dict(swatch, rgb=list(swatch["rgb"])) for swatch in cached]


def extract_palette(
    prepared: Prepared,
    spectrum_count: int = DEFAULT_SPECTRUM,
    tone_count: int = DEFAULT_TONE,
) -> dict:
    """Return {"light", "medium", "dark", "spectrum"}, each a list of swatches.

    A swatch is {"hex": "#8c6d2a", "rgb": [140, 109, 42], "share": 0.071}.
    Rows can hold fewer swatches than asked when the image has few distinct colors.
    """
    palette = {tone: _row(prepared, tone, tone_count) for tone in TONES}
    palette["spectrum"] = _row(prepared, "spectrum", spectrum_count)
    return palette
