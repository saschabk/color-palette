import io
import itertools
import unittest

import numpy as np
from PIL import Image

from palette import ImageError, clamp_counts, extract_palette, load_image, prepare
from palette.color import delta_e76, hex_to_rgb, lab_to_srgb, srgb_to_lab

RED, WHITE, BLACK = (220, 30, 40), (255, 255, 255), (0, 0, 0)


def blocks(*colors, size=50):
    """An image made of side-by-side solid blocks (small enough not to be resampled)."""
    img = Image.new("RGB", (size * len(colors), size))
    for i, color in enumerate(colors):
        img.paste(color, (i * size, 0, (i + 1) * size, size))
    return img


def noisy_image(seed=1, width=240, height=160):
    rng = np.random.default_rng(seed)
    x, y = np.meshgrid(np.linspace(0, 1, width), np.linspace(0, 1, height))
    base = np.stack([x * 255, y * 200 + 30, (1 - x) * 180 + 40], axis=2)
    noise = rng.normal(0, 18, size=(height, width, 3))
    return Image.fromarray(np.clip(base + noise, 0, 255).astype(np.uint8), "RGB")


def lab_of(hex_value):
    return srgb_to_lab(np.array(hex_to_rgb(hex_value)))


def contains_color(swatches, rgb, tolerance=3.0):
    target = srgb_to_lab(np.array(rgb))
    return any(delta_e76(lab_of(s["hex"]), target) < tolerance for s in swatches)


def png_bytes(img):
    buffer = io.BytesIO()
    img.save(buffer, "PNG")
    return buffer.getvalue()


class ColorMathTests(unittest.TestCase):
    def test_lab_round_trip(self):
        rgb = np.array([[0, 0, 0], [255, 255, 255], [220, 30, 40], [12, 200, 90], [140, 109, 42]])
        np.testing.assert_array_equal(lab_to_srgb(srgb_to_lab(rgb)), rgb)

    def test_white_is_l100(self):
        lab = srgb_to_lab(np.array(WHITE))
        self.assertAlmostEqual(lab[0], 100.0, places=2)
        self.assertAlmostEqual(lab[1], 0.0, places=2)
        self.assertAlmostEqual(lab[2], 0.0, places=2)


class ExtractionTests(unittest.TestCase):
    def test_three_blocks_found_in_spectrum(self):
        palette = extract_palette(prepare(blocks(RED, WHITE, BLACK)), spectrum_count=8, tone_count=3)
        self.assertEqual(len(palette["spectrum"]), 3)
        for color in (RED, WHITE, BLACK):
            self.assertTrue(contains_color(palette["spectrum"], color), color)

    def test_tones_land_in_the_right_rows(self):
        palette = extract_palette(prepare(blocks(RED, WHITE, BLACK)), spectrum_count=8, tone_count=3)
        self.assertTrue(contains_color(palette["light"], WHITE))
        self.assertTrue(contains_color(palette["medium"], RED))
        self.assertTrue(contains_color(palette["dark"], BLACK))
        self.assertFalse(contains_color(palette["light"], BLACK))
        self.assertFalse(contains_color(palette["dark"], WHITE))

    def test_same_input_same_output(self):
        first = extract_palette(prepare(noisy_image()), 18, 7)
        second = extract_palette(prepare(noisy_image()), 18, 7)
        self.assertEqual(first, second)

    def test_single_color_image(self):
        palette = extract_palette(prepare(Image.new("RGB", (64, 64), (90, 120, 160))), 18, 7)
        self.assertEqual(len(palette["spectrum"]), 1)
        self.assertEqual(palette["spectrum"][0]["hex"], "#5a78a0")
        self.assertEqual(palette["spectrum"][0]["share"], 1.0)
        for tone in ("light", "medium", "dark"):
            self.assertLessEqual(len(palette[tone]), 1)

    def test_requested_counts_and_distinct_swatches(self):
        palette = extract_palette(prepare(noisy_image()), 24, 9)
        self.assertEqual(len(palette["spectrum"]), 24)
        for tone in ("light", "medium", "dark"):
            self.assertEqual(len(palette[tone]), 9)
        labs = [lab_of(s["hex"]) for s in palette["spectrum"]]
        for a, b in itertools.combinations(labs, 2):
            self.assertGreaterEqual(delta_e76(a, b), 3.0 - 1.0)  # small slack for 8-bit rounding

    def test_shares_sum_to_one(self):
        palette = extract_palette(prepare(noisy_image()), 18, 7)
        for row in palette.values():
            self.assertAlmostEqual(sum(s["share"] for s in row), 1.0, places=2)

    def test_small_accent_is_kept(self):
        img = Image.new("RGB", (200, 200), (128, 128, 128))
        img.paste((230, 20, 20), (0, 0, 20, 20))  # 1% of the image
        palette = extract_palette(prepare(img), 8, 3)
        self.assertTrue(contains_color(palette["spectrum"], (230, 20, 20)))

    def test_transparent_pixels_are_ignored(self):
        img = Image.new("RGBA", (40, 40), (0, 255, 0, 0))
        img.paste((10, 20, 200, 255), (0, 0, 40, 20))
        palette = extract_palette(prepare(img), 8, 3)
        self.assertEqual([s["hex"] for s in palette["spectrum"]], ["#0a14c8"])

    def test_fully_transparent_image_is_rejected(self):
        with self.assertRaises(ImageError):
            prepare(Image.new("RGBA", (10, 10), (0, 0, 0, 0)))

    def test_large_image_is_sampled(self):
        prepared = prepare(Image.new("RGB", (3000, 1000), (40, 40, 40)))
        self.assertLessEqual(len(prepared.lab), 200 * 200)
        self.assertEqual((prepared.width, prepared.height), (3000, 1000))
        self.assertEqual(prepared.export_image.width, 2400)


class LoadingTests(unittest.TestCase):
    def test_garbage_bytes_are_rejected(self):
        with self.assertRaises(ImageError):
            load_image(b"definitely not an image")

    def test_empty_upload_is_rejected(self):
        with self.assertRaises(ImageError):
            load_image(b"")

    def test_png_round_trip(self):
        img = load_image(png_bytes(blocks(RED, WHITE)))
        self.assertEqual(img.size, (100, 50))

    def test_clamp_counts(self):
        self.assertEqual(clamp_counts("18", "7"), (18, 7))
        self.assertEqual(clamp_counts("999", "-4"), (30, 3))
        self.assertEqual(clamp_counts(None, "abc"), (18, 7))


if __name__ == "__main__":
    unittest.main()
