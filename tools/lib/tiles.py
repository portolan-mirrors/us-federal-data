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
import subprocess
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


def gpio_sort(
    unsorted: Path, out: Path, row_group_size: int = 16384
) -> str:
    """Hilbert-sort `unsorted`, add the 1.1 bbox covering column, zstd.

    Ported from aircommon.py. Row groups of about 16k rows let a reader
    skip most of a file on a bbox filter. Returns the one-line ``gpio check
    all`` summary, for a build log or a docstring in a collection's
    AGENTS.md "how this file was built" section.
    """
    run([
        BIN / "gpio", "sort", "hilbert", "--add-bbox",
        "--geoparquet-version", "1.1", "--compression", "zstd",
        "--row-group-size", str(row_group_size), "--overwrite",
        unsorted, out,
    ])
    check = subprocess.run(
        [str(BIN / "gpio"), "check", "all", str(out)],
        capture_output=True, text=True,
    )
    return " | ".join(
        line.strip() for line in check.stdout.splitlines() if line.strip()
    )[:600]


def hilbert_resort(path: Path, row_group_size: int | None = None) -> str:
    """Rewrite `path` in place, rows reordered along a Hilbert curve measured
    over the file's own geometry extent, computed with DuckDB's spatial
    extension (``ST_Hilbert``) rather than ``gpio_sort``.

    ``gpio_sort``'s own post-write stats pass runs inside a DuckDB
    connection with a hardcoded 256 MB ``memory_limit``
    (``geoparquet_io.core.geo_metadata``), not configurable from this
    catalog's call site (see ``lib.tiger_join._write_geoparquet``'s
    docstring, which found this building the county-joined BEA copy). A
    plain ``ORDER BY ST_Hilbert(...)`` runs no such pass, so this function
    is what a joined copy or other file too big for that 256 MB ceiling
    uses to still ship in Hilbert order.

    Every column, including any existing per-row ``bbox`` covering column,
    is permuted together (``pyarrow.Table.take``), so the schema and every
    Parquet/GeoParquet key-value metadata entry (``geo``, CRS, covering
    column) survive byte for byte except row order; nothing is
    recomputed, because reordering rows changes none of it. Rows whose
    geometry is NULL sort last, after every row with a real geometry.

    `row_group_size` defaults to one row group holding every row,
    matching this catalog's existing single-row-group convention for a
    joined copy or point conversion at this scale (inspect a sibling
    asset's own Parquet metadata before overriding this). Returns a
    one-line summary for a build log or an AGENTS.md "how this file was
    built" note.
    """
    import duckdb
    import pyarrow as pa
    import pyarrow.parquet as pq

    table = pq.read_table(path)
    n = table.num_rows

    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    con.execute("PRAGMA threads=1")
    con.execute(f"""
        CREATE TEMP TABLE t AS
        SELECT row_number() OVER () - 1 AS _rowid, geometry
        FROM read_parquet({str(path)!r})
    """)
    xmin, ymin, xmax, ymax = con.execute("""
        SELECT min(ST_XMin(geometry)), min(ST_YMin(geometry)),
               max(ST_XMax(geometry)), max(ST_YMax(geometry))
        FROM t WHERE geometry IS NOT NULL
    """).fetchone()
    bounds = (
        f"{{'min_x': {xmin}, 'min_y': {ymin}, "
        f"'max_x': {xmax}, 'max_y': {ymax}}}::BOX_2D"
    )
    order = [
        row[0] for row in con.execute(f"""
            SELECT _rowid FROM t
            ORDER BY CASE WHEN geometry IS NULL THEN 1 ELSE 0 END,
                     ST_Hilbert(geometry, {bounds})
        """).fetchall()
    ]
    con.close()

    if sorted(order) != list(range(n)):
        raise ValueError(
            f"{path}: Hilbert order is not a permutation of all {n} rows"
        )

    reordered = table.take(pa.array(order, type=pa.int64()))
    if reordered.num_rows != n or not reordered.schema.equals(table.schema):
        raise ValueError(f"{path}: reorder changed row count or schema")

    tmp = path.with_suffix(path.suffix + ".tmp")
    pq.write_table(
        reordered, tmp,
        compression="zstd",
        compression_level=15,
        row_group_size=row_group_size or n,
    )
    tmp.replace(path)
    return (
        f"{n} rows re-sorted along a Hilbert curve over extent "
        f"[{xmin:.4f}, {ymin:.4f}, {xmax:.4f}, {ymax:.4f}] "
        f"(DuckDB ST_Hilbert, lib.tiles.hilbert_resort)"
    )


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
