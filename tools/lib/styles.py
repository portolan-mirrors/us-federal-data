"""MapLibre style JSON helpers, ported from aircommon.py's styling section.

``match`` and ``step`` build the paint expressions behind a categorical or
graduated legend. ``circle_layer`` and ``fill_layer`` wrap one of those
expressions in a layer, so a sparse-polygon collection (tiled with
``lib.tiles``' ``--collapse``) can pair its fill layer with a circle layer
that draws the same feature once it collapses to a point at low zoom —
required by every style per the build plan. ``polish_styles`` then gives
every match/step-coloured circle layer a contrast stroke, so pale and dark
palette ends both stay visible on light and dark basemaps.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .fedcommon import GLYPHS, STYLE_TYPE, checksum


def match(field: str, pairs: list, fallback: str = "#d9d9d9") -> list:
    """A MapLibre ``match`` expression: `field`'s value selects a color."""
    expr = ["match", ["get", field]]
    for key, value in pairs:
        expr += [key, value]
    return expr + [fallback]


def step(field: str, base, edges: list) -> list:
    """A MapLibre ``step`` expression: `field`'s value picked a bucket."""
    expr = ["step", ["get", field], base]
    for edge, color in edges:
        expr += [edge, color]
    return expr


def circle_layer(
    layer_id: str,
    source_id: str,
    source_layer: str,
    *,
    color,
    radius=4,
    filter_=None,
) -> dict:
    """A point (circle) layer. `color` is a literal or a match/step expression."""
    layer: dict = {
        "id": layer_id,
        "type": "circle",
        "source": source_id,
        "source-layer": source_layer,
        "paint": {"circle-color": color, "circle-radius": radius},
    }
    if filter_ is not None:
        layer["filter"] = filter_
    return layer


def fill_layer(
    layer_id: str,
    source_id: str,
    source_layer: str,
    *,
    color,
    opacity=0.75,
    outline_color: str = "rgba(20,20,20,0.4)",
    filter_=None,
) -> dict:
    """A polygon fill layer. `color` is a literal or a match/step expression."""
    layer: dict = {
        "id": layer_id,
        "type": "fill",
        "source": source_id,
        "source-layer": source_layer,
        "paint": {
            "fill-color": color,
            "fill-opacity": opacity,
            "fill-outline-color": outline_color,
        },
    }
    if filter_ is not None:
        layer["filter"] = filter_
    return layer


def style_doc(
    pmtiles_name: str,
    name: str,
    layers: list,
    attribution: str,
    *,
    source_id: str,
    portolan_collection: str,
    labels: bool = False,
) -> dict:
    """A complete MapLibre style document for one collection's PMTiles."""
    style: dict = {
        "version": 8,
        "name": name,
        "metadata": {"portolan:collection": portolan_collection},
        "sources": {
            source_id: {
                "type": "vector",
                "url": f"pmtiles://../{pmtiles_name}",
                "attribution": attribution,
            }
        },
        "layers": layers,
    }
    if labels:
        style["glyphs"] = GLYPHS
    return style


def write_style_files(coll_dir: Path, styles: dict) -> None:
    """Write `styles` (filename -> document) under ``<coll_dir>/styles/``.

    Removes any existing style file not named in `styles`, so a renamed or
    dropped style does not linger on disk.
    """
    style_dir = coll_dir / "styles"
    style_dir.mkdir(parents=True, exist_ok=True)
    for old in style_dir.glob("*.json"):
        if old.name not in styles:
            old.unlink()
    for filename, doc in styles.items():
        (style_dir / filename).write_text(
            json.dumps(doc, indent=2, ensure_ascii=False) + "\n"
        )


def style_asset(
    coll_dir: Path, filename: str, title: str, default: bool, description: str
) -> dict:
    path = coll_dir / "styles" / filename
    return {
        "href": f"./styles/{filename}",
        "type": STYLE_TYPE,
        "title": title,
        "description": description,
        "roles": ["style", "default"] if default else ["style"],
        "file:size": path.stat().st_size,
        "file:checksum": checksum(path),
    }


# --- Contrast stroke on circle layers --------------------------------------
def _luminance(hex_colour: str) -> float | None:
    if not (isinstance(hex_colour, str)
            and re.fullmatch(r"#[0-9a-fA-F]{6}", hex_colour)):
        return None
    r, g, b = (int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5))
    lin = [
        c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
        for c in (r, g, b)
    ]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast(colour) -> str:
    lum = _luminance(colour)
    if lum is None:
        return "rgba(20,20,20,0.55)"
    return "rgba(20,20,20,0.6)" if lum > 0.18 else "rgba(255,255,255,0.85)"


def _mirror(expr):
    if isinstance(expr, str):
        return _contrast(expr)
    if not isinstance(expr, list) or not expr:
        return "rgba(20,20,20,0.55)"
    if expr[0] == "match":
        out = ["match", expr[1]]
        pairs = expr[2:-1]
        for i in range(0, len(pairs), 2):
            out += [pairs[i], _mirror(pairs[i + 1])]
        return out + [_mirror(expr[-1])]
    if expr[0] == "step":
        out = ["step", expr[1], _mirror(expr[2])]
        for i in range(3, len(expr) - 1, 2):
            out += [expr[i], _mirror(expr[i + 1])]
        return out
    return "rgba(20,20,20,0.55)"


def polish_styles(coll_dir: Path) -> None:
    """Give every match/step-coloured circle layer a per-class contrast stroke.

    Idempotent; call it right before computing style checksums, the way
    ``lib.stac.write_collection`` does, so the checksum covers the final
    bytes.
    """
    for path in sorted((coll_dir / "styles").glob("*.json")):
        style = json.loads(path.read_text())
        changed = False
        for layer in style.get("layers", []):
            if layer.get("type") != "circle":
                continue
            paint = layer.setdefault("paint", {})
            colour = paint.get("circle-color")
            if not (isinstance(colour, list) and colour
                    and colour[0] in ("match", "step")):
                continue
            if layer.get("metadata", {}).get("keep-stroke"):
                continue
            stroke = _mirror(colour)
            if paint.get("circle-stroke-color") != stroke:
                paint["circle-stroke-color"] = stroke
                changed = True
            width = ["interpolate", ["linear"], ["zoom"],
                     0, 0.3, 6, 0.5, 10, 0.9, 14, 1.2]
            if paint.get("circle-stroke-width") != width:
                paint["circle-stroke-width"] = width
                changed = True
            paint.pop("circle-stroke-opacity", None)
        if changed:
            path.write_text(json.dumps(style, indent=2, ensure_ascii=False) + "\n")
