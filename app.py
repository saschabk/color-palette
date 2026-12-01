"""Palette: pull the main colors out of an image.

Run with `python app.py`, then open http://127.0.0.1:5000
"""
from __future__ import annotations

import hashlib
import io
import os
from pathlib import Path

from flask import Flask, jsonify, render_template, request, send_file
from werkzeug.utils import secure_filename

from palette import (
    DEFAULT_SPECTRUM,
    DEFAULT_TONE,
    SPECTRUM_RANGE,
    TONE_RANGE,
    ImageError,
    clamp_counts,
    extract_palette,
    load_image,
    prepare,
)
from palette.cache import PreparedCache
from palette.compose import compose_png
from palette.exporters import to_css, to_json

MAX_UPLOAD_MB = 25

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_MB * 1024 * 1024
cache = PreparedCache(capacity=20)


def _error(message: str, status: int):
    return jsonify(error=message), status


def _stem(filename: str) -> str:
    return secure_filename(Path(filename).stem) or "image"


def _counts(source) -> tuple[int, int]:
    return clamp_counts(source.get("spectrum"), source.get("tone"))


def _payload(image_id: str, prepared, spectrum: int, tone: int) -> dict:
    palette = extract_palette(prepared, spectrum, tone)
    return {
        "id": image_id,
        "filename": prepared.filename,
        "stem": _stem(prepared.filename),
        "width": prepared.width,
        "height": prepared.height,
        "spectrum": spectrum,
        "tone": tone,
        "palette": palette,
        "css": to_css(palette),
    }


@app.get("/")
def index():
    return render_template(
        "index.html",
        spectrum_range=SPECTRUM_RANGE,
        tone_range=TONE_RANGE,
        default_spectrum=DEFAULT_SPECTRUM,
        default_tone=DEFAULT_TONE,
        max_upload_mb=MAX_UPLOAD_MB,
    )


@app.post("/api/upload")
def upload():
    file = request.files.get("image")
    if file is None:
        return _error("No image was sent.", 400)
    data = file.read()
    try:
        image_id = hashlib.sha1(data).hexdigest()[:16]
        prepared = cache.get(image_id)
        if prepared is None:
            prepared = prepare(load_image(data), Path(file.filename or "image").name)
            cache.put(image_id, prepared)
    except ImageError as exc:
        return _error(str(exc), 400)
    return jsonify(_payload(image_id, prepared, *_counts(request.form)))


def _cached_or_404(image_id: str):
    prepared = cache.get(image_id)
    if prepared is None:
        return None, _error("This image is no longer loaded. Please upload it again.", 404)
    return prepared, None


@app.get("/api/palette/<image_id>")
def palette(image_id: str):
    prepared, error = _cached_or_404(image_id)
    if error:
        return error
    return jsonify(_payload(image_id, prepared, *_counts(request.args)))


@app.get("/api/png/<image_id>")
def png(image_id: str):
    prepared, error = _cached_or_404(image_id)
    if error:
        return error
    data = compose_png(prepared, extract_palette(prepared, *_counts(request.args)))
    return send_file(
        io.BytesIO(data),
        mimetype="image/png",
        as_attachment=request.args.get("inline") != "1",
        download_name=f"{_stem(prepared.filename)}-palette.png",
    )


@app.get("/api/json/<image_id>")
def json_export(image_id: str):
    prepared, error = _cached_or_404(image_id)
    if error:
        return error
    text = to_json(extract_palette(prepared, *_counts(request.args)), prepared.filename)
    return send_file(
        io.BytesIO(text.encode("utf-8")),
        mimetype="application/json",
        as_attachment=True,
        download_name=f"{_stem(prepared.filename)}-palette.json",
    )


@app.errorhandler(413)
def too_large(_error_obj):
    return _error(f"That file is over {MAX_UPLOAD_MB} MB. Try a smaller image.", 413)


if __name__ == "__main__":
    app.run(
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "5000")),
        debug=os.environ.get("FLASK_DEBUG") == "1",
    )
