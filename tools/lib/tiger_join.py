"""GEOID join against US Census TIGER/Line boundaries, pinned to one vintage.

Phase 2 of the build plan (``economy/qcew_county`` and
``economy/bea_regional_accounts``) implements the real join here, replacing
the ``NotImplementedError`` stub. Every builder that joins a GEOID-keyed
table to TIGER geometry (QCEW, BEA, and later PLACES/FEMA) goes through this
module so the join logic, the caching, and the measured unmatched-row
report are written once.

The vintage every GEOID join must use is pinned in ``tools/sources.yaml``
under the top-level ``tiger_vintage`` key, not in this module, so bumping it
is one deliberate edit that every dependent collection re-gates against
together (see the plan's "TIGER vintage drift" risk). The base URL
(``tiger_base_url``) names the root of the us-census-tiger STAC catalog;
this module discovers the exact collection and its data/PMTiles asset URLs
by walking that catalog's own STAC tree (root -> sub-catalog -> collection),
never by guessing a path from the vintage number. A sub-catalog in that
catalog is named ``tiger-<vintage>-<group>`` (for example
``tiger-2026-substategeo``); the group a given geography level lives under
is not pinned here either, since discovery finds it by scanning every
``tiger-<vintage>-*`` sub-catalog's children for a collection whose id
matches `level`.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.request import Request, urlopen

from .fedcommon import STAGING, log

ROOT = Path(__file__).resolve().parent.parent.parent
SOURCES = ROOT / "tools" / "sources.yaml"
TIGER_STAGE = STAGING / "tiger"

USER_AGENT = (
    "portolan-mirrors-us-federal-data "
    "(+https://github.com/portolan-mirrors/us-federal-data)"
)

# Geography level -> the TIGER collection id this module looks for while
# walking the catalog. Most levels share their STAC collection id with the
# level name itself (see the discovery note above); this map exists only for
# the handful that do not.
LEVEL_COLLECTION_ID = {
    "county": "county",
    "state": "state",
    "cbsa": "cbsa",
    "tract": "tract",
    "zcta": "zcta520",
    "place": "place",
}


def _fetch(url: str) -> bytes:
    req = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(req, timeout=120) as resp:  # noqa: S310 - fixed https catalog URL
        return resp.read()


def _fetch_json(url: str) -> dict:
    return json.loads(_fetch(url).decode("utf-8"))


def tiger_vintage() -> int:
    """The TIGER/Line year every GEOID join must use.

    Reads ``tiger_vintage`` from ``tools/sources.yaml``. A builder that
    wants the pinned year without joining anything yet (for a README
    sentence, say) can call this alone.
    """
    import yaml

    config = yaml.safe_load(SOURCES.read_text())
    return config["tiger_vintage"]


def tiger_base_url() -> str:
    """The base URL of the pinned us-census-tiger catalog, from sources.yaml."""
    import yaml

    config = yaml.safe_load(SOURCES.read_text())
    return config["tiger_base_url"]


def _child_links(catalog_json: dict) -> list[dict]:
    return [link for link in catalog_json.get("links", []) if link.get("rel") == "child"]


def discover_collection_url(level: str) -> str:
    """The absolute ``collection.json`` URL for `level`, found by walking the
    pinned us-census-tiger catalog's own STAC tree.

    `level` is one of ``LEVEL_COLLECTION_ID``'s keys ('county', 'state',
    'cbsa', 'tract', 'zcta', 'place'). Walks root -> every
    ``tiger-<vintage>-*`` sub-catalog -> that sub-catalog's children,
    looking for a collection whose id equals ``LEVEL_COLLECTION_ID[level]``.
    Raises ``ValueError`` if `level` is unknown or if no matching collection
    is found (for example the pinned vintage dropped that geography, or the
    catalog's STAC tree changed shape) rather than guessing a URL.
    """
    if level not in LEVEL_COLLECTION_ID:
        raise ValueError(
            f"unknown TIGER geography level {level!r}; known levels: "
            f"{sorted(LEVEL_COLLECTION_ID)}"
        )
    target_id = LEVEL_COLLECTION_ID[level]
    base = tiger_base_url().rstrip("/")
    vintage = tiger_vintage()
    root = _fetch_json(f"{base}/catalog.json")
    prefix = f"tiger-{vintage}-"
    sub_links = [
        link for link in _child_links(root)
        if Path(link["href"]).parent.name.startswith(prefix)
    ]
    if not sub_links:
        raise ValueError(
            f"no {prefix}* sub-catalog found under {base}/catalog.json "
            f"for pinned vintage {vintage}"
        )
    for link in sub_links:
        sub_url = f"{base}/{link['href'].lstrip('./')}"
        sub_doc = _fetch_json(sub_url)
        for child in _child_links(sub_doc):
            if Path(child["href"]).parent.name == target_id or child["href"].rstrip("/").endswith(f"/{target_id}/collection.json"):
                return f"{base}/{Path(link['href']).parent.name}/{child['href'].lstrip('./')}"
    raise ValueError(
        f"no collection id {target_id!r} found under any {prefix}* "
        f"sub-catalog of {base}/catalog.json; TIGER catalog's STAC tree may "
        "have changed shape"
    )


def _cached_download(url: str, dest: Path) -> Path:
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    part.write_bytes(_fetch(url))
    part.rename(dest)
    return dest


def level_assets(level: str) -> dict:
    """``{"data": url, "pmtiles": url, "collection": url}`` for `level`,
    discovered from that level's TIGER collection.json."""
    coll_url = discover_collection_url(level)
    coll = _fetch_json(coll_url)
    assets = coll["assets"]
    return {
        "collection": coll_url,
        "data": assets["data"]["href"],
        "pmtiles": assets.get("pmtiles", {}).get("href"),
        "row_count": coll.get("table:row_count"),
    }


def cached_geometry_path(level: str) -> Path:
    """Download (once) and cache `level`'s TIGER GeoParquet under
    ``staging/tiger/<vintage>/<level>.parquet``, returning the local path.

    Every builder that joins to the same level within one run reuses this
    file instead of re-downloading; ``staging/`` is gitignored, so the
    cache does not survive into a commit.
    """
    vintage = tiger_vintage()
    dest = TIGER_STAGE / str(vintage) / f"{level}.parquet"
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    url = level_assets(level)["data"]
    log("tiger_join", f"downloading {level} geometry (vintage {vintage}) from {url}")
    return _cached_download(url, dest)


def join_geoid(df, geoid_column: str, level: str):
    """Left-join `df` onto TIGER/Line geometry for `level` on `geoid_column`.

    Returns ``(joined_gdf, report)``:

    - `joined_gdf`: a ``geopandas.GeoDataFrame`` with every row of `df`
      (left join: a `df` row whose geoid does not match TIGER is kept, with
      NULL geometry) plus TIGER's own ``NAME``/``NAMELSAD`` columns (dropped
      duplicate ``GEOID``) and geometry in TIGER's own CRS (the pinned
      2026 files declare NAD83, EPSG:4269). This function does not reproject.
    - `report`: a measured dict — ``tiger_vintage``, ``level``,
      ``df_rows``, ``tiger_rows``, ``matched`` (rows of `df` whose geoid
      matched), ``unmatched_df`` (count + up to 20 example geoids in `df`
      with no TIGER match), ``unmatched_tiger`` (count + up to 20 example
      TIGER features that no row of `df` referenced, as (geoid, name)
      pairs). Both directions are measured, never estimated, so a
      collection's AGENTS.md can cite this report verbatim.
    """
    import geopandas as gpd
    import pyarrow.parquet as pq

    geo_path = cached_geometry_path(level)
    # Not every TIGER layer carries NAMELSAD (the state layer, for one,
    # has only NAME): read what exists rather than hardcoding a column
    # list no layer is guaranteed to match.
    available = set(pq.ParquetFile(geo_path).schema_arrow.names)
    # LIB BUG, minimally patched here (found building health/places_zcta,
    # flagged loudly per project convention rather than worked around in a
    # builder): every substategeo layer (county, tract, place, state)
    # carries plain "GEOID" and at least "NAME" columns, but the nationgeo
    # zcta520 layer uses TIGER's per-vintage-suffixed names instead
    # ("GEOID20", no "NAME"/"NAMELSAD" at all — a ZCTA has no name beyond
    # its own code). The original code hardcoded "GEOID" and assumed "NAME"
    # always exists, so join_geoid(..., level="zcta") raised a pyarrow
    # column-not-found error for every caller, not just this one. Both
    # fallbacks below read whichever column this layer actually has, or
    # fall back to the geoid itself as the "name" when the layer has none.
    name_col = "NAMELSAD" if "NAMELSAD" in available else (
        "NAME" if "NAME" in available else None
    )
    geoid_col = "GEOID" if "GEOID" in available else next(
        (c for c in available if re.fullmatch(r"GEOID\d+", c)), None
    )
    if geoid_col is None:
        raise ValueError(
            f"{geo_path} has neither a GEOID nor a GEOIDnn column; "
            f"available columns: {sorted(available)}"
        )
    if name_col is None:
        tiger = gpd.read_parquet(geo_path, columns=[geoid_col, "geometry"])
        tiger["NAMELSAD"] = tiger[geoid_col]
    else:
        tiger = gpd.read_parquet(geo_path, columns=[geoid_col, name_col, "geometry"])
        if name_col != "NAMELSAD":
            tiger = tiger.rename(columns={name_col: "NAMELSAD"})
    tiger = tiger.rename(columns={geoid_col: "_tiger_geoid"})

    left_geoids = set(df[geoid_column].dropna().unique())
    tiger_geoids = set(tiger["_tiger_geoid"].unique())

    joined = df.merge(
        tiger, how="left", left_on=geoid_column, right_on="_tiger_geoid",
    )
    joined = gpd.GeoDataFrame(joined.drop(columns=["_tiger_geoid"]), geometry="geometry", crs=tiger.crs)

    unmatched_df_geoids = sorted(left_geoids - tiger_geoids)
    unmatched_tiger_rows = tiger[~tiger["_tiger_geoid"].isin(left_geoids)]
    unmatched_tiger_pairs = list(
        zip(unmatched_tiger_rows["_tiger_geoid"], unmatched_tiger_rows["NAMELSAD"])
    )

    matched_rows = int(df[geoid_column].isin(tiger_geoids).sum())
    report = {
        "tiger_vintage": tiger_vintage(),
        "level": level,
        "df_rows": int(len(df)),
        "tiger_rows": int(len(tiger)),
        "matched": matched_rows,
        "unmatched_df": {
            "count": len(unmatched_df_geoids),
            "examples": unmatched_df_geoids[:20],
        },
        "unmatched_tiger": {
            "count": len(unmatched_tiger_pairs),
            "examples": unmatched_tiger_pairs[:20],
        },
    }
    log(
        "tiger_join",
        f"{level} vintage {report['tiger_vintage']}: {matched_rows}/{report['df_rows']} "
        f"df rows matched; {report['unmatched_df']['count']} df geoid(s) unmatched; "
        f"{report['unmatched_tiger']['count']} TIGER feature(s) unreferenced",
    )
    return joined, report


def _write_geoparquet(gdf, out: Path) -> str:
    """Write `gdf` as GeoParquet 1.1 with a bbox covering column, natively.

    Not ``lib.tiles.gpio_sort``: gpio's post-write stats pass (computing
    the file-level geometry bbox/types for a geographic CRS it cannot
    read straight from the Parquet footer) runs inside a connection
    hardcoded to a 256 MB DuckDB `memory_limit`
    (`geoparquet_io.core.geo_metadata`, the `scoped_bounded_connection`
    calls in `_file_stats_many`'s callers) -- not configurable via
    `--write-memory`, which bounds only the write connection. Measured
    directly against this collection's own county joined copy (3,224
    polygons, full TIGER vertex detail including Alaska's and the
    Aleutians' coastline complexity, ~120 MB unsorted): that stats pass
    reliably raises DuckDB `OutOfMemoryException` against that fixed 256
    MB ceiling, independent of host RAM, `--write-memory`, or retries.
    geopandas' own `to_parquet(write_covering_bbox=True)` computes the
    same bbox covering column and valid GeoParquet 1.1 metadata using
    shapely bounds directly, with no such cap, so a joined copy at this
    row count (thousands, not millions) uses it instead of gpio.

    The rows are then reordered along a Hilbert curve with
    ``lib.tiles.hilbert_resort`` (DuckDB ``ST_Hilbert``, which runs no
    such stats pass). rashid's PTL-DAT-006 measures a joined copy in file
    order, and a copy left in GEOID order fails it.
    """
    from . import tiles as tiles_lib

    gdf.to_parquet(
        out, write_covering_bbox=True, schema_version="1.1.0",
        compression="zstd", compression_level=15,
    )
    tiles_lib.hilbert_resort(out)
    return (
        f"{len(gdf)} rows written via geopandas.to_parquet "
        "(write_covering_bbox=True, schema_version=1.1.0, zstd), then "
        "reordered along a Hilbert curve (lib.tiles.hilbert_resort); no "
        "gpio stats pass (see _write_geoparquet docstring)"
    )


def spatial_join(gdf, level: str = "county"):
    """Point-in-polygon join of point GeoDataFrame `gdf` against the cached
    TIGER geometry for `level`, for a source that ships its own point
    geometry and has no GEOID of its own to join on (a mine, an
    installation, an airport) — the complement of ``join_geoid``, which
    joins a table that already carries a GEOID onto TIGER geometry.

    Reuses ``cached_geometry_path``/``level_assets``, so it shares the
    exact cached file and pinned vintage every GEOID-table join in this
    catalog uses; a second call for the same `level` within one process
    reads the same on-disk cache, no second download.

    Adds one ``<level>_geoid`` column (for example ``county_geoid``). When
    `level` is ``"county"``, also adds ``state_geoid``, derived as the
    first two characters of ``county_geoid`` — a Census county GEOID is
    always state FIPS (2 digits) + county FIPS (3 digits), so deriving it
    this way needs no second TIGER layer or download. Both columns are
    NULL for a row whose point geometry is NULL or falls outside every
    polygon in `level`.

    A point that lands exactly on a shared boundary between two polygons
    can match more than one; this function keeps the first match
    (geopandas' own sjoin order) and counts the rest as `multi_match`
    rather than duplicating the row, so the returned GeoDataFrame always
    has exactly ``len(gdf)`` rows, one in, one out.

    Returns ``(gdf_with_geoids, report)``. `report` is measured, never
    estimated: ``tiger_vintage``, ``level``, ``points`` (input row count),
    ``no_geometry`` (rows with NULL/missing point geometry, never sent to
    the join), ``matched``, ``unmatched`` (count + up to 20 example
    identifying values, taken from `gdf`'s index, for a row whose point
    geometry exists but fell outside every `level` polygon), and
    ``multi_match`` (count of input rows whose point matched more than one
    polygon).
    """
    import geopandas as gpd

    geoid_col = f"{level}_geoid"
    out = gdf.copy()
    out["_sj_row_id"] = range(len(out))

    has_geom = out.geometry.notna()
    no_geometry = int((~has_geom).sum())
    points = out[has_geom]

    tiger = gpd.read_parquet(cached_geometry_path(level), columns=["GEOID", "geometry"])
    if points.crs is not None and tiger.crs is not None and points.crs != tiger.crs:
        points = points.to_crs(tiger.crs)

    joined = gpd.sjoin(
        points[["_sj_row_id", "geometry"]], tiger, how="left", predicate="intersects",
    )
    match_counts = joined.groupby("_sj_row_id").size()
    multi_match = int((match_counts > 1).sum())
    first_match = joined.sort_index().drop_duplicates(subset="_sj_row_id", keep="first")
    geoid_by_row = dict(zip(first_match["_sj_row_id"], first_match["GEOID"]))

    out[geoid_col] = out["_sj_row_id"].map(geoid_by_row)
    out = out.drop(columns=["_sj_row_id"])
    if level == "county":
        out["state_geoid"] = out[geoid_col].str[:2]

    matched = int(out[geoid_col].notna().sum())
    unmatched_mask = has_geom & out[geoid_col].isna()
    unmatched_examples = [str(v) for v in out.index[unmatched_mask][:20]]

    report = {
        "tiger_vintage": tiger_vintage(),
        "level": level,
        "points": int(len(gdf)),
        "no_geometry": no_geometry,
        "matched": matched,
        "unmatched": {
            "count": int(unmatched_mask.sum()),
            "examples": unmatched_examples,
        },
        "multi_match": multi_match,
    }
    log(
        "tiger_join",
        f"spatial_join {level} vintage {report['tiger_vintage']}: "
        f"{matched}/{report['points']} point(s) matched; "
        f"{no_geometry} with no geometry; "
        f"{report['unmatched']['count']} outside any polygon; "
        f"{multi_match} matched more than one polygon (first match kept)",
    )
    return out, report


def write_joined_copy(df, geoid_column: str, level: str, out_path: Path):
    """Join `df` to `level` geometry and write the GeoParquet joined copy
    at `out_path` (the plan's "middle path" asset).

    Thin wrapper around ``join_geoid`` plus ``_write_geoparquet``: the
    returned GeoDataFrame is also exactly the geometry input a caller
    feeds to ``lib.tiles.tylertoo`` for PMTiles, with whatever curated
    property set that caller's style docs need (this function does not
    narrow columns itself, so the caller keeps control of which
    properties ship). Returns ``(report, write_summary)``.
    """
    joined, report = join_geoid(df, geoid_column, level)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    check = _write_geoparquet(joined, out_path)
    return report, check
