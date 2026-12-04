"""The tylertoo wrapper and tiling defaults, ported from aircommon.py.

tylertoo thins coarse zooms twice over: a per-level density budget, and a
cell-winner grid. Both are meant for basemap layers that must stay legible
under labels. A catalog layer is read on its own, so this catalog thins only
as far as the per-tile byte budget demands, not as far as a basemap would.

Per geoboundaries-catalog/tylertoo#947: a point layer tiled with tylertoo's
defaults can drop so many points at low zoom that the z0 tile looks almost
empty. ``TILING_DEFAULTS["point"]`` turns that thinning off. A small sparse
polygon (a mine, an airfield) is sub-pixel at low zoom and disappears
entirely once its level is dropped; ``TILING_DEFAULTS["polygon"]`` collapses
it to a point instead, and every style built with ``lib.styles`` pairs that
with a circle layer so the collapsed point still renders.
"""
from __future__ import annotations

import gzip
import json
import struct
from pathlib import Path

from .fedcommon import BIN, STAGING, run

TILING_DEFAULTS = {
    "point": {
        "flags": ["--no-density-drop", "--point-thinning", "1"],
        "overrides": (
            "--no-density-drop", "--point-thinning", "--drop-rate",
            "--verbatim",
        ),
    },
    "polygon": {
        "flags": ["--collapse", "--polygon-visibility", "0"],
        "overrides": (
            "--collapse", "--no-collapse", "--collapse-square",
            "--polygon-visibility", "--representation",
            "--coverage-fill", "--verbatim",
        ),
    },
}


def geometry_kinds(parquet: Path) -> set[str]:
    """{'point'}, {'line'}, {'polygon'} or a mix, from GeoParquet ``geo`` metadata.

    A file with no ``geo`` metadata returns an empty set, and the caller
    then adds no geometry-specific tiling flag.
    """
    import pyarrow.parquet as pq

    md = pq.read_schema(parquet).metadata or {}
    geo = json.loads(md.get(b"geo", b"{}") or b"{}")
    col = (geo.get("columns") or {}).get(geo.get("primary_column", "geometry"), {})
    out = set()
    for g in col.get("geometry_types") or []:
        g = g.lower()
        if "point" in g:
            out.add("point")
        elif "linestring" in g:
            out.add("line")
        elif "polygon" in g:
            out.add("polygon")
    return out


def pmtiles_layers(path: Path) -> dict[str, list[str]]:
    """Vector layer name -> attribute names, read from a PMTiles v3 header."""
    with path.open("rb") as fh:
        header = fh.read(127)
        if header[:7] != b"PMTiles":
            raise ValueError(f"{path} is not PMTiles v3")
        meta_off, meta_len = struct.unpack("<QQ", header[24:40])
        compression = header[97]
        fh.seek(meta_off)
        raw = fh.read(meta_len)
    if compression == 2:
        raw = gzip.decompress(raw)
    meta = json.loads(raw)
    return {
        layer["id"]: sorted(layer.get("fields", {}).keys())
        for layer in meta.get("vector_layers", [])
    }


def tylertoo(
    parquet: Path,
    pmtiles: Path,
    *,
    layer: str,
    name: str,
    description: str,
    attribution: str,
    include: list,
    extra: list | None = None,
    max_zoom: str = "auto:12",
    memory: str = "1500MB",
) -> dict:
    """Tile one GeoParquet into PMTiles with tylertoo.

    Applies ``TILING_DEFAULTS`` for every geometry kind the file holds,
    unless `extra` already passes one of that kind's override flags.
    Returns the zoom range, byte stats and the command shown in docs.
    """
    spill = STAGING / "tmp" / "spill"
    spill.mkdir(parents=True, exist_ok=True)
    cmd = [
        BIN / "tylertoo", "tiles", parquet, pmtiles,
        "--layer-name", layer, "--max-zoom", max_zoom,
        "--name", name, "--description", description,
        "--attribution", attribution, "--spill-dir", spill,
        "--memory-limit", memory, "-f",
    ]
    extra = list(extra or [])
    kinds = geometry_kinds(parquet)
    for kind, spec in TILING_DEFAULTS.items():
        if kind in kinds and not any(f in extra for f in spec["overrides"]):
            cmd += spec["flags"]
    cmd += extra
    for prop in include:
        cmd += ["--include-property", prop]
    run(cmd)
    stats = json.loads(run([BIN / "tylertoo", "stats", "--json", pmtiles]).stdout)
    zooms = [z["z"] for z in stats["per_zoom"]]
    by_zoom = {z["z"]: z for z in stats["per_zoom"]}
    shown = " ".join(
        str(c) if " " not in str(c) else f'"{c}"' for c in cmd
    )
    shown = (
        shown.replace(str(parquet), parquet.name)
        .replace(str(pmtiles), pmtiles.name)
        .replace(str(BIN) + "/", "")
        .replace(str(spill), "<tmp dir>")
    )
    return {
        "zmin": min(zooms),
        "zmax": max(zooms),
        "command": shown,
        "z0_bytes": by_zoom[min(zooms)]["max_bytes"],
        "max_tile_bytes": max(z["max_bytes"] for z in stats["per_zoom"]),
    }
