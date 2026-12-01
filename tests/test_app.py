import io
import json
import unittest

from PIL import Image

from app import app
from palette import extract_palette, prepare
from palette.compose import compose_png
from palette.exporters import to_css, to_json
from tests.test_extract import BLACK, RED, WHITE, blocks, noisy_image, png_bytes


class ComposeTests(unittest.TestCase):
    def test_png_width_is_clamped(self):
        for source_width, expected in ((150, 1200), (1600, 1600), (3000, 2400)):
            img = noisy_image(width=source_width, height=100)
            prepared = prepare(img)
            data = compose_png(prepared, extract_palette(prepared))
            out = Image.open(io.BytesIO(data))
            self.assertEqual(out.format, "PNG")
            self.assertEqual(out.width, expected, source_width)
            self.assertGreater(out.height, round(100 * expected / source_width))

    def test_panel_is_white_with_swatches(self):
        prepared = prepare(blocks(RED, WHITE, BLACK))
        out = Image.open(io.BytesIO(compose_png(prepared, extract_palette(prepared, 8, 3)))).convert("RGB")
        photo_height = round(50 * out.width / 150)
        panel = out.crop((0, photo_height, out.width, out.height))
        colors = {c for _, c in panel.getcolors(maxcolors=1 << 20)}
        self.assertIn((255, 255, 255), colors)
        self.assertIn(RED, colors)
        self.assertIn(BLACK, colors)


class ExporterTests(unittest.TestCase):
    def setUp(self):
        self.palette = extract_palette(prepare(noisy_image()), 18, 7)

    def test_css(self):
        css = to_css(self.palette)
        self.assertTrue(css.startswith(":root {"))
        self.assertIn("--light-1: #", css)
        self.assertIn("--spectrum-18: #", css)
        self.assertNotIn("--spectrum-19", css)

    def test_json(self):
        data = json.loads(to_json(self.palette, "photo.jpg"))
        self.assertEqual(data["source"], "photo.jpg")
        self.assertEqual(len(data["spectrum"]), 18)
        self.assertEqual(set(data["spectrum"][0]), {"hex", "rgb", "share"})


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def upload(self, data, name="photo.png", **fields):
        form = {"image": (io.BytesIO(data), name), **fields}
        return self.client.post("/api/upload", data=form, content_type="multipart/form-data")

    def test_index(self):
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"General spectrum", res.data)

    def test_upload_then_reuse(self):
        res = self.upload(png_bytes(noisy_image()), spectrum="12", tone="5")
        self.assertEqual(res.status_code, 200)
        body = res.get_json()
        self.assertEqual(len(body["palette"]["spectrum"]), 12)
        self.assertEqual(len(body["palette"]["light"]), 5)
        self.assertEqual(body["stem"], "photo")
        self.assertIn("--spectrum-12", body["css"])

        res = self.client.get(f"/api/palette/{body['id']}?spectrum=20&tone=4")
        self.assertEqual(len(res.get_json()["palette"]["spectrum"]), 20)

        res = self.client.get(f"/api/png/{body['id']}?spectrum=20&tone=4")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.mimetype, "image/png")
        self.assertIn("photo-palette.png", res.headers["Content-Disposition"])

        res = self.client.get(f"/api/json/{body['id']}")
        self.assertEqual(json.loads(res.data)["source"], "photo.png")

    def test_unknown_id_is_404(self):
        res = self.client.get("/api/palette/0000000000000000")
        self.assertEqual(res.status_code, 404)
        self.assertIn("error", res.get_json())

    def test_non_image_is_400(self):
        res = self.upload(b"hello", name="notes.txt")
        self.assertEqual(res.status_code, 400)
        self.assertIn("isn't an image", res.get_json()["error"])

    def test_missing_file_is_400(self):
        res = self.client.post("/api/upload", data={}, content_type="multipart/form-data")
        self.assertEqual(res.status_code, 400)

    def test_too_large_is_413(self):
        res = self.upload(b"0" * (26 * 1024 * 1024))
        self.assertEqual(res.status_code, 413)
        self.assertIn("25 MB", res.get_json()["error"])


if __name__ == "__main__":
    unittest.main()
