"""Render the shareable PNG: the image with its palette laid out underneath.

The layout copies the classic "film still + palette" card: LIGHT, MEDIUM and
DARK rows side by side, then a wider GENERAL SPECTRUM strip, all on white.
Every size is expressed in units of the canvas width so it scales cleanly.
"""
from __future__ import annotations

import io

from PIL import Image, ImageDraw, ImageFont

from .extract import TONES, Prepared

MIN_WIDTH, MAX_WIDTH = 1200, 2400
PANEL_BG = (255, 255, 255)
LABEL_COLOR = (24, 24, 24)

# Bold sans-serif fonts commonly installed on Windows, macOS and Linux.
# Pillow searches the system font folders for bare file names.
FONT_CANDIDATES = (
    "arialbd.ttf",
    "Arial Bold.ttf",
    "DejaVuSans-Bold.ttf",
    "LiberationSans-Bold.ttf",
)

# Layout in units of 1/875 of the canvas width (the reference card was 875px wide).
UNIT_BASE = 875
SIDE_MARGIN = 16
COLUMN_GAP = 46
LABEL_TOP = 15
LABEL_SIZE = 14
LABEL_TRACKING = 1.1
LABEL_TO_SWATCH = 18
TONE_HEIGHT = 28
ROW_GAP = 26
SPECTRUM_WIDTH = 686
SPECTRUM_HEIGHT = 29
BOTTOM_MARGIN = 20
SWATCH_GAP = 1.6

_fonts: dict[int, ImageFont.ImageFont] = {}


def _font(size: int):
    if size not in _fonts:
        for name in FONT_CANDIDATES:
            try:
                _fonts[size] = ImageFont.truetype(name, size)
                break
            except OSError:
                continue
        else:
            _fonts[size] = ImageFont.load_default()
    return _fonts[size]


def _label(draw: ImageDraw.ImageDraw, x: float, top: float, text: str, size: int, tracking: float):
    font = _font(size)
    if not isinstance(font, ImageFont.FreeTypeFont):  # bitmap fallback: no tracking or anchors
        draw.text((round(x), round(top)), text, font=font, fill=LABEL_COLOR)
        return
    baseline = top + size * 0.74
    for char in text:
        draw.text((round(x), round(baseline)), char, font=font, fill=LABEL_COLOR, anchor="ls")
        x += font.getlength(char) + tracking


def _swatch_row(draw, x: float, top: float, width: float, height: float, swatches, slots: int, gap: float):
    slots = max(slots, 1)
    size = (width - gap * (slots - 1)) / slots
    for i, swatch in enumerate(swatches):
        left = x + i * (size + gap)
        draw.rectangle(
            (round(left), round(top), round(left + size) - 1, round(top + height) - 1),
            fill=tuple(swatch["rgb"]),
        )


def compose_png(prepared: Prepared, palette: dict) -> bytes:
    """Return PNG bytes of the image with its palette card underneath."""
    width = max(MIN_WIDTH, min(MAX_WIDTH, prepared.width))
    photo = prepared.export_image
    if photo.width != width:
        height = max(1, round(photo.height * width / photo.width))
        photo = photo.resize((width, height), Image.Resampling.LANCZOS)

    u = width / UNIT_BASE
    panel_height = round(
        (LABEL_TOP + LABEL_TO_SWATCH + TONE_HEIGHT + ROW_GAP + LABEL_TO_SWATCH + SPECTRUM_HEIGHT + BOTTOM_MARGIN) * u
    )
    canvas = Image.new("RGB", (width, photo.height + panel_height), PANEL_BG)
    canvas.paste(photo, (0, 0))
    draw = ImageDraw.Draw(canvas)

    label_size = max(10, round(LABEL_SIZE * u))
    tracking = LABEL_TRACKING * u
    gap = max(1.0, SWATCH_GAP * u)

    # LIGHT / MEDIUM / DARK, side by side.
    top = photo.height + LABEL_TOP * u
    column_width = (width - 2 * SIDE_MARGIN * u - 2 * COLUMN_GAP * u) / 3
    slots = max((len(palette.get(tone, [])) for tone in TONES), default=1)
    for column, tone in enumerate(TONES):
        x = SIDE_MARGIN * u + column * (column_width + COLUMN_GAP * u)
        _label(draw, x, top, tone.upper(), label_size, tracking)
        _swatch_row(
            draw, x, top + LABEL_TO_SWATCH * u, column_width, TONE_HEIGHT * u,
            palette.get(tone, []), slots, gap,
        )

    # GENERAL SPECTRUM, centered underneath.
    top += (LABEL_TO_SWATCH + TONE_HEIGHT + ROW_GAP) * u
    spectrum = palette.get("spectrum", [])
    spectrum_width = SPECTRUM_WIDTH * u
    x = (width - spectrum_width) / 2
    _label(draw, x, top, "GENERAL SPECTRUM", label_size, tracking)
    _swatch_row(
        draw, x, top + LABEL_TO_SWATCH * u, spectrum_width, SPECTRUM_HEIGHT * u,
        spectrum, len(spectrum), gap,
    )

    buffer = io.BytesIO()
    canvas.save(buffer, "PNG")
    return buffer.getvalue()
