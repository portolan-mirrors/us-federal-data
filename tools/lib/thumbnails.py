"""Render a collection's thumbnail.png from its own default map style.

Before this module, every builder hand-picked a matplotlib colormap for
its thumbnail independently of the MapLibre style it ships — a second,
easy-to-drift color choice for the same column (``economy/bea_regional_accounts``'s
thumbnail used a plain ``YlGn`` colormap while its default style ("GDP per
capita") is a measured-quantile sequential blue ramp, so the card looked
like a near-uniform wash rather than the real map). This module reads the
collection's own default ``styles/*.json`` file, pulls out the exact field,
colors and breaks a ``step()``/``match()`` paint expression already
encodes (``tools/lib/styles.py``), and applies that same rule row-by-row
to the joined-copy (or point) GeoParquet with geopandas/matplotlib, so the
thumbnail and the map it is a thumbnail of can never show two different
color stories for the same data.
"""
from __future__ import annotations

import json
from pathlib import Path

CONUS_BBOX = (-125, 24, -66, 50)


def default_style_path(coll_dir: Path) -> Path:
    """The path of `coll_dir`'s default style file, read from its own
    ``collection.json`` (the asset with both the ``style`` and ``default``
    roles — see ``lib.stac.style_asset``), never hand-typed or guessed as
    ``styles/default.json``, since every style file here is named for what
    it shows (``average-annual-pay.json``, ``gdp-per-capita.json``), not
    for its role.
    """
    coll = json.loads((coll_dir / "collection.json").read_text())
    for asset in coll.get("assets", {}).values():
        roles = asset.get("roles", [])
        if "style" in roles and "default" in roles:
            return coll_dir / asset["href"].removeprefix("./")
    raise ValueError(f"no default style asset in {coll_dir}/collection.json")


def _color_rule(style_doc: dict):
    """``(field, color_for)`` from the first fill/circle/line layer in
    `style_doc` whose paint color is a ``step()`` or ``match()``
    expression, exactly as ``tools/lib/styles.py`` builds them.

    `color_for` maps one row's raw field value to the hex color that
    exact MapLibre expression would paint it, NULL/unmatched values to
    ``None``. Raises ``ValueError`` if no layer carries a recognized
    expression (a purely categorical style built some other way, say).

    LIB BUG FIX (transport/faf5_network, the catalog's first line-geometry
    collection to need a lib-rendered thumbnail; see AGENTS.md "Where
    facts live" discipline on tools/lib changes): originally only read
    ``fill-color``/``circle-color``, so a line style's own ``line-color``
    expression was invisible to this function and every call raised
    ValueError. Reading ``line-color`` too is additive — no existing
    fill/circle style's behavior changes — so no other collection's
    thumbnail is affected.
    """
    for layer in style_doc.get("layers", []):
        paint = layer.get("paint", {})
        color = (
            paint.get("fill-color") or paint.get("circle-color")
            or paint.get("line-color")
        )
        if not (isinstance(color, list) and len(color) > 2 and color[0] in ("step", "match")):
            continue
        field = color[1][1]  # ["get", field]

        if color[0] == "step":
            # ["step", ["get", field], base, edge1, color1, edge2, color2, ...]
            base = color[2]
            pairs = list(zip(color[3::2], color[4::2]))

            def color_for(value, base=base, pairs=pairs):
                # pandas hands a missing value over as NaN, not None.
                if value is None or value != value:
                    return None
                chosen = base
                for edge, c in pairs:
                    if value >= edge:
                        chosen = c
                    else:
                        break
                return chosen
        else:
            # ["match", ["get", field], key1, color1, key2, color2, ..., fallback]
            body = color[2:-1]
            fallback = color[-1]
            mapping = dict(zip(body[0::2], body[1::2]))

            def color_for(value, mapping=mapping, fallback=fallback):
                # pandas hands a missing value over as NaN, not None.
                if value is None or value != value:
                    return None
                return mapping.get(value, fallback)

        return field, color_for
    raise ValueError(
        "no step()/match() fill-color, circle-color or line-color layer "
        "in this style"
    )


def _circle_radius(style_doc: dict) -> float | None:
    """The numeric ``circle-radius`` of the first circle layer in
    `style_doc`, or ``None`` if it has none.

    LIB BUG FIX (defense/mirta_ranges): most range/installation boundary
    polygons are far smaller than one pixel at this module's CONUS thumbnail
    scale -- the same reason ``tools/lib/tiles.py``'s tiled output collapses
    them to points at coarse zooms (813 of 825 mirta_ranges features do, at
    tile zoom 0). A polygon that small paints no visible pixels, so the
    rendered thumbnail looked near-blank even though the data and style were
    both correct. mirta_ranges' own styles already pair each fill layer with
    a matching circle layer for exactly this collapse-to-a-point case;
    `render_thumbnail` below reads that circle layer's radius so it can draw
    the same sub-pixel polygons as a visible centroid marker instead of an
    invisible fill.
    """
    for layer in style_doc.get("layers", []):
        if layer.get("type") != "circle":
            continue
        radius = layer.get("paint", {}).get("circle-radius")
        if isinstance(radius, (int, float)):
            return float(radius)
    return None


def _radius_rule(style_doc: dict):
    """``(field, stops)`` from the first circle layer whose
    ``circle-radius`` is a linear ``interpolate`` on one field, or
    ``None``. `stops` is ``[(value, radius), ...]`` in the style's order.
    """
    for layer in style_doc.get("layers", []):
        if layer.get("type") != "circle":
            continue
        radius = layer.get("paint", {}).get("circle-radius")
        if (
            isinstance(radius, list) and len(radius) > 4
            and radius[0] == "interpolate" and radius[1] == ["linear"]
            and isinstance(radius[2], list) and radius[2][0] == "get"
        ):
            return radius[2][1], list(zip(radius[3::2], radius[4::2]))
    return None


def render_thumbnail(
    style_path: Path,
    data_path: Path,
    out_path: Path,
    *,
    conus: bool = True,
    point_size: float | None = None,
    sized_points: bool = False,
    figsize: tuple = (9, 6),
    dpi: int = 100,
    background: str = "#0b1020",
    missing_color: str = "#30363f",
) -> None:
    """Render `out_path` from `data_path`, colored exactly as `style_path`
    (one of this collection's own ``styles/*.json`` files) would paint it.

    `data_path` is the joined-copy or point GeoParquet the style's PMTiles
    was tiled from — same column names, so the style's field name resolves
    directly. 3:2 by default (``figsize=(9, 6)``), matching every
    thumbnail card already in this catalog. `conus` crops to the
    continental US bbox before plotting (Alaska/Hawaii/territory rows
    stay in the data, just outside the crop), the same "show data, not
    emptiness" choice every hand-written thumbnail in this catalog made
    before this helper existed. `point_size` draws point data as markers
    of that area (matplotlib ``s``), for a dense point layer whose
    default marker would merge into one blot. `sized_points` sizes each
    point by the style's own ``circle-radius`` rule and gives it a pale
    outline, for a sparse point layer whose style shows a quantity by size.
    """
    import geopandas as gpd
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    style_doc = json.loads(Path(style_path).read_text())
    field, color_for = _color_rule(style_doc)
    circle_radius = _circle_radius(style_doc)

    gdf = gpd.read_parquet(data_path, columns=[field, "geometry"])
    gdf = gdf[gdf.geometry.notna()]
    if conus:
        minx, miny, maxx, maxy = CONUS_BBOX
        gdf = gdf.cx[minx:maxx, miny:maxy]
    else:
        minx, miny, maxx, maxy = gdf.total_bounds

    colors = gdf[field].map(color_for).fillna(missing_color)

    fig, ax = plt.subplots(figsize=figsize, dpi=dpi)
    fig.patch.set_facecolor(background)
    ax.set_facecolor(background)
    # LIB BUG FIX (see _color_rule above): a line GeoDataFrame has no
    # fill, so `edgecolor` (meant for a polygon's outline) does not apply,
    # and the polygon/point default linewidth of 0.1 is too faint to read
    # as a highway network. geopandas dispatches `.plot()` by geometry
    # type on its own; this only widens the one kwarg set a line geometry
    # actually uses.
    is_line = len(gdf) > 0 and gdf.geometry.iloc[0].geom_type in (
        "LineString", "MultiLineString",
    )
    is_polygon = len(gdf) > 0 and gdf.geometry.iloc[0].geom_type in (
        "Polygon", "MultiPolygon",
    )
    if is_line:
        gdf.plot(ax=ax, color=colors, linewidth=0.6)
    elif is_polygon and circle_radius:
        # LIB BUG FIX (see _circle_radius above): draw polygons smaller
        # than ~2px at this figure's scale as a centroid marker, sized
        # like the style's own circle layer, instead of an invisible fill.
        bounds = gdf.geometry.bounds
        px_w = (maxx - minx) / (figsize[0] * dpi)
        px_h = (maxy - miny) / (figsize[1] * dpi)
        tiny = ((bounds["maxx"] - bounds["minx"]) < px_w * 2) & (
            (bounds["maxy"] - bounds["miny"]) < px_h * 2
        )
        if (~tiny).any():
            gdf[~tiny].plot(
                ax=ax, color=colors[~tiny], linewidth=0.1, edgecolor=background,
            )
        if tiny.any():
            centroids = gdf.loc[tiny].geometry.centroid
            ax.scatter(
                centroids.x, centroids.y, color=colors[tiny],
                s=circle_radius ** 2, linewidths=0,
            )
    elif (
        sized_points and len(gdf) > 0
        and gdf.geometry.iloc[0].geom_type == "Point"
        and _radius_rule(style_doc)
    ):
        import numpy as np

        size_field, stops = _radius_rule(style_doc)
        import pandas as pd

        values = pd.read_parquet(data_path, columns=[size_field])[size_field]
        values = values.loc[gdf.index].astype(float).fillna(stops[0][0])
        radius = np.interp(values, [v for v, _ in stops], [r for _, r in stops])
        # Draw the large markers first. A small port then stays visible.
        order = np.argsort(-radius)
        ax.scatter(
            gdf.geometry.x.to_numpy()[order], gdf.geometry.y.to_numpy()[order],
            color=colors.to_numpy()[order], s=(radius[order] * 0.9) ** 2,
            edgecolors="#e6eef5", linewidths=0.5,
        )
    elif point_size and len(gdf) > 0 and gdf.geometry.iloc[0].geom_type == "Point":
        ax.scatter(
            gdf.geometry.x, gdf.geometry.y, color=colors,
            s=point_size, linewidths=0,
        )
    else:
        gdf.plot(ax=ax, color=colors, linewidth=0.1, edgecolor=background)
    if conus:
        ax.set_xlim(minx, maxx)
        ax.set_ylim(miny, maxy)
        ax.set_aspect(1.3)
    ax.axis("off")
    fig.tight_layout(pad=0)
    fig.savefig(out_path, facecolor=fig.get_facecolor())
    plt.close(fig)


def render_default_thumbnail(coll_dir: Path, data_path: Path, out_path: Path, **kwargs) -> Path:
    """``render_thumbnail`` using `coll_dir`'s own default style. Returns
    the style path used, so a build log can cite exactly which file drove
    the thumbnail's colors."""
    style_path = default_style_path(coll_dir)
    render_thumbnail(style_path, data_path, out_path, **kwargs)
    return style_path
