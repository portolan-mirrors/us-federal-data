"""MapLibre style JSON helpers, ported from aircommon.py's styling section.

``match`` and ``step`` build the paint expressions behind a categorical or
graduated legend. ``circle_layer`` and ``fill_layer`` wrap one of those
expressions in a layer, so a sparse-polygon collection (tiled with
``lib.tiles``' ``--collapse``) can pair its fill layer with a circle layer
that draws the same feature once it collapses to a point at low zoom —
required by every style per the build plan. ``polish_styles`` then gives
every match/step-coloured circle layer a contrast stroke, so pale and dark
palette ends both stay visible on light and dark basemaps. ``diverging_edges``
builds the breaks for a diverging (shrinking/growing, negative/positive)
ramp anchored at 0, rather than a plain quantile split that can paint a
positive value with a "shrinking" color.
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


def diverging_edges(
    values, neg_colors: list, pos_colors: list, round_to: int = 1,
) -> tuple[list, list]:
    """Zero-anchored diverging-ramp edges for ``step()``.

    A plain quantile-break diverging ramp (every edge a quantile of the
    whole series) paints a sign on the wrong side: whichever quantile
    bucket happens to straddle 0 gets one fixed color for its whole
    span, so a positive (growing) value under that bucket's upper edge
    is painted with a "shrinking" color, and vice versa. Measured on this
    catalog's own QCEW employment-change style before this fix: 423
    counties with positive 5-year employment growth fell in the bucket
    colored for decline.

    This pins exactly one break at 0, never a quantile, and computes the
    other breaks independently on each side: `neg_colors` (darkest/most-
    extreme first, closest to 0 last) over quantiles of the values below
    0 alone, and `pos_colors` (closest to 0 first, most-extreme last)
    over quantiles of the values at-or-above 0 alone. 0 itself lands in
    the first `pos_colors` bucket ("zero or growing", not "shrinking").

    Returns ``(edges, breaks)``: `edges` is ready for
    ``step(field, edges[0][1], edges[1:])``, matching every other
    quantile-break helper in this codebase; `breaks` is the plain list of
    measured break values, for a build log or a style description.

    When every value shares one sign (an all-positive growth series, say),
    there is no real "shrinking" or "growing" side to divide at 0, so this
    degrades to a plain sequential ramp over the populated side's own
    colors alone, dropping the empty side's colors rather than leaving them
    in the list unused. A caller that cannot tell in advance which side
    might be empty can call this unconditionally and get a sequential
    ramp back; a caller that already knows that (``faf5_zones``'
    `growth_pct_2050`, which never goes negative) should prefer its own
    plain quantile ramp instead, so the choice reads as intentional in the
    build code rather than as a fallback nobody asked for.
    """
    neg = values[values < 0]
    pos = values[values >= 0]

    def _quantile_breaks(subset, n_colors: int) -> list:
        if n_colors <= 1 or len(subset) == 0:
            return []
        qs = [(i + 1) / n_colors for i in range(n_colors - 1)]
        return [round(float(subset.quantile(q)), round_to) for q in qs]

    if len(neg) == 0:
        breaks = _quantile_breaks(pos, len(pos_colors))
        colors = list(pos_colors)
    elif len(pos) == 0:
        breaks = _quantile_breaks(neg, len(neg_colors))
        colors = list(neg_colors)
    else:
        breaks = _quantile_breaks(neg, len(neg_colors)) + [0] + _quantile_breaks(
            pos, len(pos_colors),
        )
        colors = list(neg_colors) + list(pos_colors)
    edges = [(None, colors[0])] + list(zip(breaks, colors[1:]))
    return edges, breaks


#: Matches only a feature tippecanoe's ``--collapse`` turned into a point
#: (a polygon too small to draw at the current zoom). Pass `collapsed=True`
#: to `circle_layer` whenever that circle layer is paired with a fill layer
#: over the SAME polygon source-layer, so the circle only stands in for a
#: collapsed polygon instead of marking every polygon vertex.
COLLAPSED_POINT_FILTER = ["==", ["geometry-type"], "Point"]


def and_filter(filter_, extra):
    """AND two MapLibre filter expressions, skipping whichever side is
    ``None``. Returns ``None`` if both are."""
    if filter_ is None:
        return extra
    if extra is None:
        return filter_
    return ["all", filter_, extra]


def circle_layer(
    layer_id: str,
    source_id: str,
    source_layer: str,
    *,
    color,
    radius=4,
    filter_=None,
    collapsed=False,
) -> dict:
    """A point (circle) layer. `color` is a literal or a match/step expression.

    `collapsed=True` ANDs in `COLLAPSED_POINT_FILTER`, restricting the
    layer to features ``--collapse`` turned into a point. Set it whenever
    this circle layer is paired with a fill layer over the same polygon
    source-layer (the small-polygon collapse guard); leave it False on a
    collection whose source-layer is already point geometry, where every
    feature is a point and the filter would be a no-op.
    """
    layer: dict = {
        "id": layer_id,
        "type": "circle",
        "source": source_id,
        "source-layer": source_layer,
        "paint": {"circle-color": color, "circle-radius": radius},
    }
    final_filter = and_filter(
        COLLAPSED_POINT_FILTER if collapsed else None, filter_,
    )
    if final_filter is not None:
        layer["filter"] = final_filter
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


def describe_style(path: Path, description: str) -> bool:
    """Write `description` into the style file's ``metadata.description``.

    A reader who opens the style file alone then sees what the style
    shows. Returns True when the file changed.
    """
    doc = json.loads(path.read_text())
    metadata = doc.setdefault("metadata", {})
    if not description or metadata.get("description") == description:
        return False
    metadata["description"] = description
    path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
    return True


def style_asset(
    coll_dir: Path, filename: str, title: str, default: bool, description: str
) -> dict:
    path = coll_dir / "styles" / filename
    describe_style(path, description)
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
