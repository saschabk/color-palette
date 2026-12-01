# Palette

https://palette-l6l5.onrender.com/ (may take a minute to load)

Pull the main color palette out of any image. Drop in a photo or film still and
get **Light / Medium / Dark** swatch rows plus a **General spectrum** strip, then
copy hex codes, copy CSS variables, or download a PNG card or a JSON file.

The color work is done in Python (Flask, numpy, Pillow, scikit-learn). The
browser side is a small HTML/CSS/JS page that uploads the image and draws the result.

## Run it

```powershell
python -m pip install -r requirements.txt
python app.py
```

Then open <http://127.0.0.1:5000>.

Environment variables: `PORT` (default `5000`), `HOST` (default `127.0.0.1`;
use `0.0.0.0` to reach it from other devices on your network), `FLASK_DEBUG=1`.

## Tests

```powershell
python -m unittest
```

## How the palette is chosen

1. The image is downsampled to at most 200×200 pixels and converted to
   **CIELAB**, a color space where distance matches how different colors look.
2. **k-means** groups the pixels into twice as many clusters as you asked for.
3. Clusters are ranked by how much of the image they cover, with a small boost
   for saturated colors so a small vivid accent isn't drowned out by gray.
4. Colors are picked from the top of that ranking, skipping any that look too
   similar (ΔE < 10, relaxed to 6 and then 3 if needed).
5. **Light / Medium / Dark** repeat this on pixels with L\* ≥ 60, 25–60 and < 25.
   If an image has almost no pixels in a band, the row uses the image's lightest
   or darkest 10% instead.
6. Each row is ordered with neutrals first (light to dark), then colors by hue.

The tuning constants are at the top of [`palette/extract.py`](palette/extract.py).
The PNG layout constants are at the top of [`palette/compose.py`](palette/compose.py).

## Project layout

```
app.py               Flask app and API routes
palette/
  color.py           sRGB <-> CIELAB conversion, ΔE, display ordering
  extract.py         decoding, sampling, clustering, swatch selection
  compose.py         the downloadable PNG card
  exporters.py       CSS variables and JSON
  cache.py           in-memory cache of recent uploads
templates/index.html page markup
static/              styles.css and app.js (front end only)
tests/               unit and API tests
```

## API

| Method | Path | Returns |
|---|---|---|
| `POST` | `/api/upload` (form fields `image`, `spectrum`, `tone`) | `{id, filename, stem, width, height, palette, css}` |
| `GET` | `/api/palette/<id>?spectrum=18&tone=7` | Same, re-computed for new counts |
| `GET` | `/api/png/<id>?spectrum=18&tone=7` | PNG card download |
| `GET` | `/api/json/<id>?spectrum=18&tone=7` | JSON download |

`spectrum` is clamped to 8–30 and `tone` to 3–10. Uploads are limited to 25 MB.
Recent uploads are kept in memory (20 images), so the API is meant for a
single server process.

## Hosting

The app needs a host that runs Python. Static hosts like GitHub Pages won't work.
Run it with a single worker process so the upload cache is shared between requests.

### Render (free, deploys on every push)

The repo includes a [`render.yaml`](render.yaml) Blueprint.

1. Sign in at <https://render.com> with your GitHub account.
2. Choose **New → Blueprint** and pick this repository. Render reads
   `render.yaml`, installs `requirements.txt` and starts
   `gunicorn app:app --workers 1 --threads 4`.
3. Open the `https://palette-….onrender.com` URL Render gives you.

On the free plan the service sleeps after 15 minutes without visitors. The
first visit after that takes up to a minute while it wakes.

### PythonAnywhere (free, always on)

The free Beginner account gives you one web app at
`yourname.pythonanywhere.com`, limited to 100 CPU-seconds a day.

1. In a PythonAnywhere Bash console: `git clone <your repo URL>`, then
   `pip install --user -r requirements.txt`.
2. On the **Web** tab, add a new web app with **Manual configuration**. In the
   WSGI file, add the project folder to `sys.path` and
   `from app import app as application`.
3. Reload the web app. After you push changes, run `git pull` and reload again.
