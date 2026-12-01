"""Text exports of a palette: CSS custom properties and JSON."""
from __future__ import annotations

import json

ROWS = (("light", "Light"), ("medium", "Medium"), ("dark", "Dark"), ("spectrum", "General spectrum"))


def to_css(palette: dict) -> str:
    """`:root { --light-1: #c9c3c2; ... --spectrum-18: #152d3a; }`"""
    lines = [":root {"]
    for key, title in ROWS:
        swatches = palette.get(key, [])
        if not swatches:
            continue
        lines.append(f"  /* {title} */")
        lines.extend(f"  --{key}-{i}: {s['hex']};" for i, s in enumerate(swatches, 1))
    lines.append("}")
    return "\n".join(lines) + "\n"


def to_json(palette: dict, source: str) -> str:
    data = {"source": source}
    data.update({key: palette.get(key, []) for key, _ in ROWS})
    return json.dumps(data, indent=2) + "\n"
