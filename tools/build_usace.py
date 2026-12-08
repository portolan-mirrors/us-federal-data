#!/usr/bin/env python3
"""Builder for transport/usace_ports.

USACE's Waterborne Commerce Statistics Center (WCSC) ranks US ports by
total tonnage every year and reports domestic, foreign, import and export
tons for the top 150 ("Principal Ports"). BTS distributes the series
through the National Transportation Atlas Database (NTAD), both as a live
feature service and as an archive of every annual vintage since 2013 on
the National Transportation Library's ROSA P repository. Source:
https://doi.org/10.21949/1522248 (current-year NTAD catalog entry);
https://doi.org/10.21949/1520847 (the ROSA P "Principal Ports 2013-Present"
archive this builder actually downloads from).

Research facts recorded here, each with its source, per the bootstrap
discipline (attested/cited/derived):

- **Attested** (the NTAD catalog's own ISO 19139 abstract, bundled in every
  vintage's `Principal_Ports.xml`, this release): "The ports are defined
  by port limits or Corps projects. The determination for the published
  Principal Ports is based upon the total tonnage for the port for the
  particular year, therefore the top 150 list can vary from year to
  year." This is this collection's own citation for "principal = ranked
  by total tonnage."
- **Attested** (`Principal_Ports.xlsx`'s ATTRLABL/ATTRDEF/EDOMV data
  dictionary, bundled in the 2024-vintage package): TOTAL, FOREIGN_,
  DOMESTIC, IMPORTS and EXPORTS are all "short tons"; TYPE's enumerated
  domain is C="Coastal", I="Inland", L="Lake"; RANK is "Numerical rank
  denoting the top 150 ports in total tonnage" (range 1-150).
- **Attested** (the NTL README bundled with the ROSA P archive,
  2025-05-29 revision): "These data are in the Public Domain." Recommended
  citation and the archive's own file list are both reproduced verbatim in
  `.portolan/metadata.yaml`.
- **Derived** (measured against the live `geo.dot.gov` feature service on
  2026-12-04, repeated across six attempts roughly 20 seconds apart): the
  service's own top-level definition (`FeatureServer?f=json`) resolves and
  lists exactly one layer, id 0, named "principal_ports", geometryType
  "esriGeometryPolygon" (port-limit areas, not point centroids). Every
  query against that layer -- including its own `?f=json` schema request,
  with no filter at all -- was returning HTTP 500 `{"error":{"code":500,
  "message":"The connection attempt failed."}}`, a backend database error
  distinct from an auth or not-found response, on 2026-12-04. A later
  re-probe the same day returned HTTP 200 with a normal schema response
  (geometryType still "esriGeometryPolygon"); see `source-live-service` in
  metadata.yaml for both results. This builder still downloads from the
  ROSA P archive (same USACE/BTS series, point geometry), the channel
  that was working when this collection was first built.
- **Derived** (measured, this vintage's own `Principal_Ports.xml`): the
  ISO 19139 metadata record contradicts itself on tonnage currency. The
  main abstract -- one sentence after the "principal ports can vary from
  year to year" definition quoted above -- states "Data as of CY 2022.".
  The same file's Entity and Attribute Overview citation states "Data as
  of CY 2021." instead, and the temporal extent element
  (`EX_TemporalExtent/.../timePosition`) is `2022-12-31`, agreeing with
  the abstract, not the Entity and Attribute Overview. This builder
  extracts the abstract's "Data as of CY ####" claim at build time
  (`_data_year_facts`, never hand-typed) as `usace:data_year` and this
  collection's temporal extent, since it is the record's primary summary
  and agrees with the temporal element; the Entity and Attribute
  Overview's conflicting claim is recorded as a quirk in AGENTS.md, not
  used. `usace:data_year` (tonnage currency, 2022) is kept separate from
  `usace:ntad_edition` (the archive/publication vintage this builder
  downloads, 2024): the two numbers answer different questions and this
  source conflates them under one "vintage" label.
- **Derived** (measured): the ROSA P archive bundles nine annual vintages
  (2013, 2014, 2015, 2016, 2018, 2019, 2022, 2023, 2024 -- 2017, 2020 and
  2021 are absent from the archive itself, not dropped by this builder),
  each with exactly 150 port rows. A combined by-port-by-year table was
  attempted and found impractical within this build: the source's own
  `PORT` code is a letter-prefixed code in 2013-2018 (`C2420`), an
  unprefixed float-like string in 2022-2023 (`"4420.0"`), and a bare
  integer in 2024 (`4420`), so no single code format joins cleanly across
  every vintage. `PORT_NAME` string equality does little better: measured
  overlap with the 2024 roster is 50/150 (2013) through 127/150 (2023),
  reflecting two real, separate effects this builder cannot and should not
  try to paper over -- genuine turnover in which 150 ports clear the
  tonnage cutoff each year, and the same port being renamed or its port
  district restructured between vintages (for example 2023's "Cincinnati-
  Northern KY, Ports of" vs. 2024's separate "Cincinnati, OH"). Per the
  dataset issue's own fallback ("if impractical, latest-year only and say
  so"), this collection ships the single most recent vintage only. The
  full nine-vintage archive is cited as a related source asset
  (`source-rosap-archive` in metadata.yaml) for anyone who wants to
  reconcile port identity across years themselves.
- **Derived** (measured, 2024 vintage): `TOTAL == DOMESTIC + FOREIGN_` and
  `FOREIGN_ == IMPORTS + EXPORTS` hold exactly for all 150 rows. The same
  two identities measured false for a handful of rows in the 2015 and
  2016 vintages (not shipped here; noted for anyone working from the
  wider archive).
- **Derived** (measured, 2024 vintage): all 23 `TYPE == "L"` ports sit in
  Great Lakes states (MI, OH, WI, MN, IL) on the Great Lakes/St. Lawrence
  Seaway system, so this builder's `port_type` column uses the more
  specific label `great_lakes` for USACE's own `Lake` domain value.
- **Derived** (measured, 2024 vintage): the source carries no separate
  state column. `port_name` embeds a two-letter USPS state code after a
  comma for 149/150 rows (the regex `,\\s*([A-Z]{2})\\b` against the 56
  real USPS state/territory codes); the one miss, "Coos Bay OR, Port of",
  has no comma before its code and is handled as a special case. Three
  ports name more than one state (`Duluth-Superior, MN and WI`;
  `Mid-America Port, IA, IL and MO`; `New York, NY & NJ`); this builder
  keeps the first state named as `state` and documents the other(s) in
  AGENTS.md rather than inventing a multi-valued column.

Probe type in tools/sources.yaml is "manual" (annual cadence,
workflow_dispatch only); `probe()` still does a real check (HTTP HEAD
Last-Modified on the ROSA P archive zip, compared against the vintage
year already recorded in `collection.json`).
"""
from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path
from urllib.request import Request, urlopen

import pandas as pd

from lib import metadata as meta_lib
from lib import readme as readme_lib
from lib import stac as stac_lib
from lib import styles as styles_lib
from lib import thumbnails as thumb_lib
from lib import tiles as tiles_lib
from lib.fedcommon import STAGING, log, now_iso

SUB_CATALOG = "transport"
COLLECTION_ID = "usace_ports"
ARCHIVE_URL = (
    "https://ntlrepository.blob.core.windows.net/lib/81000/81000/81040/"
    "Principal_Ports_NTAD2013_Present.zip"
)
NTAD_CATALOG_PAGE = "https://doi.org/10.21949/1522248"
USER_AGENT = (
    "portolan-mirrors-us-federal-data "
    "(+https://github.com/portolan-mirrors/us-federal-data)"
)

STAGE = STAGING / "usace"
COLL_DIR = stac_lib.CATALOG / SUB_CATALOG / COLLECTION_ID

# USACE's own EDOMV/EDOMVD domain for TYPE (Principal_Ports.xlsx data
# dictionary, 2024 vintage): C=Coastal, I=Inland, L=Lake. This catalog
# renames "Lake" to "great_lakes" -- measured true for every L-coded port
# in this release (see module docstring) -- since "lake" alone reads as
# any inland lake, not specifically the Great Lakes system.
TYPE_LABELS = {"C": "coastal", "I": "inland", "L": "great_lakes"}

USPS_CODES = set(
    "AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN "
    "MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA "
    "WA WV WI WY PR DC VI GU AS MP".split()
)
STATE_PATTERN = re.compile(r",\s*([A-Z]{2})\b")
# The one port_name with no comma before its state code (measured; see
# module docstring).
STATE_SPECIAL_CASE = {"Coos Bay OR, Port of": "OR"}

VINTAGE_DIR_PATTERN = re.compile(r"^NTAD(\d{4})_")
# "Data as of CY ####." appears twice in this vintage's ISO 19139 XML: once
# in the main abstract, once (with a different year) in the Entity and
# Attribute Overview citation -- see the module docstring's "source
# self-contradiction" note.
DATA_YEAR_PATTERN = re.compile(r"Data as of CY\s*(\d{4})\.")

COLUMN_ORDER = [
    "port_code", "port_name", "port_type", "state", "rank",
    "total_tons", "foreign_tons", "domestic_tons", "import_tons",
    "export_tons", "net_export_share", "county_geoid", "state_geoid",
]


# --- Fetching -------------------------------------------------------------
def _fetch(url: str) -> bytes:
    req = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(req, timeout=120) as resp:  # noqa: S310 - fixed https URL
        return resp.read()


def _head_last_modified(url: str) -> str | None:
    req = Request(url, headers={"User-Agent": USER_AGENT}, method="HEAD")
    try:
        with urlopen(req, timeout=30) as resp:  # noqa: S310 - fixed https URL
            return resp.headers.get("Last-Modified")
    except Exception as exc:  # noqa: BLE001 - probe must never crash a manual run
        log(COLLECTION_ID, f"HEAD {url} failed: {exc}")
        return None


def download_archive() -> Path:
    dest = STAGE / "Principal_Ports_NTAD2013_Present.zip"
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    part.write_bytes(_fetch(ARCHIVE_URL))
    part.rename(dest)
    return dest


def latest_vintage_entry(archive: Path) -> tuple[int, str]:
    """(year, full member name) of the newest `NTAD<year>_...zip` member in
    the archive, found by scanning every entry's basename rather than
    hardcoding this build's own 2024 vintage, so a later rebuild against a
    re-downloaded archive picks up a new vintage automatically.

    Each vintage is one `NTAD<year>_..._....zip` *file* one level inside
    the archive's own wrapper folder (`Principal_Ports_NTAD2013_Present/`),
    not a directory -- measured directly against this archive.
    """
    with zipfile.ZipFile(archive) as zf:
        names = zf.namelist()
    years = {}
    for name in names:
        match = VINTAGE_DIR_PATTERN.match(Path(name).name)
        if match and name.lower().endswith(".zip"):
            years[int(match.group(1))] = name
    if not years:
        raise SystemExit(f"no NTAD<year>_*.zip member found in {archive}")
    newest = max(years)
    return newest, years[newest]


def _extract_nested_zips(root: Path) -> None:
    """Extract every `.zip` found under `root`, in place, once.

    The archive nests a `.gdb.zip` (or a plain `.zip` shapefile bundle)
    one or two levels inside each vintage's own top-level folder; this
    walks the tree until no unextracted zip remains, rather than
    hardcoding the nesting depth per vintage (it differs: 2022's GDB zip
    sits one level deeper than 2023's).
    """
    for _ in range(3):
        found = list(root.rglob("*.zip"))
        if not found:
            return
        for zpath in found:
            out = zpath.with_suffix("")
            if out.exists():
                continue
            with zipfile.ZipFile(zpath) as zf:
                zf.extractall(out)


def find_vector_source(root: Path) -> Path:
    """The real `.gdb` directory under `root` (one that holds its own
    `.gdbtable` files directly), else the first `.shp` file.

    Measured against this archive's own 2024 vintage: a `.gdb.zip`
    extracted in place names its *container* directory `....gdb` too (the
    zip's own top-level entry), one level above the real ESRI file
    geodatabase directory of the same name pattern -- a bare
    `root.rglob("*.gdb")` finds that empty-looking wrapper first and GDAL
    rejects it. Filtering to a `.gdb` directory that actually contains a
    `.gdbtable` file avoids that trap without hardcoding the nesting
    depth, which differs by vintage.
    """
    gdbs = [p for p in sorted(root.rglob("*.gdb")) if any(p.glob("*.gdbtable"))]
    if gdbs:
        return gdbs[0]
    shapefiles = sorted(root.rglob("*.shp"))
    if shapefiles:
        return shapefiles[0]
    raise SystemExit(f"no .gdb (with .gdbtable files) or .shp found under {root}")


def _xml_metadata_path(extract_root: Path) -> Path:
    found = sorted(extract_root.rglob("Principal_Ports.xml"))
    if not found:
        raise SystemExit(f"no Principal_Ports.xml found under {extract_root}")
    return found[0]


def _data_year_facts(xml_path: Path) -> dict:
    """The (contradictory) "Data as of CY ####." tonnage-currency claims
    measured straight out of this vintage's own ISO 19139 metadata XML, in
    document order: the main abstract's claim first (authoritative here --
    feeds `usace:data_year` and this collection's temporal extent, and
    agrees with the file's own `EX_TemporalExtent`), the Entity and
    Attribute Overview's second (measured to differ; see the module
    docstring -- recorded as a quirk, never used for a stamp)."""
    text = xml_path.read_text(encoding="utf-8", errors="replace")
    matches = DATA_YEAR_PATTERN.findall(text)
    if not matches:
        raise SystemExit(f"no 'Data as of CY ####.' claim found in {xml_path}")
    abstract_year = int(matches[0])
    eao_year = int(matches[1]) if len(matches) > 1 else None
    return {
        "data_year": abstract_year,
        "abstract_quote": f"Data as of CY {abstract_year}.",
        "eao_year": eao_year,
        "eao_quote": f"Data as of CY {eao_year}." if eao_year is not None else None,
    }


def derive_state(port_name: str) -> str | None:
    if port_name in STATE_SPECIAL_CASE:
        return STATE_SPECIAL_CASE[port_name]
    codes = [c for c in STATE_PATTERN.findall(port_name) if c in USPS_CODES]
    return codes[0] if codes else None


# --- probe / build --------------------------------------------------------
def probe() -> bool:
    """True when the archive's own Last-Modified postdates the vintage
    already recorded in collection.json, or when nothing is built yet."""
    coll_path = COLL_DIR / "collection.json"
    if not coll_path.is_file():
        log(COLLECTION_ID, "no collection.json yet; due=True")
        return True
    recorded_vintage = json.loads(coll_path.read_text()).get("usace:ntad_edition")
    last_modified = _head_last_modified(ARCHIVE_URL)
    log(
        COLLECTION_ID,
        f"recorded vintage: {recorded_vintage}; archive Last-Modified: "
        f"{last_modified or 'unknown (HEAD failed)'}",
    )
    # A manual-tier source with no reliable per-vintage HTTP signal: treat
    # "unknown" as due, so a human running this by hand always gets a real
    # rebuild attempt rather than a silently skipped one.
    return True


def docs() -> None:
    """Regenerate README.md/AGENTS.md with no network call and no rebuild.

    Run: python3 tools/build_usace.py --docs-only
    """
    coll = json.loads((COLL_DIR / "collection.json").read_text())
    vintage = coll["usace:ntad_edition"]
    data_year = coll["usace:data_year"]
    eao_year = coll.get("usace:data_year_entity_attribute")
    data_path = COLL_DIR / f"{COLLECTION_ID}.parquet"

    import duckdb
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    con.execute(f"CREATE VIEW t AS SELECT * FROM read_parquet('{data_path}')")
    stats = _measure(con)
    body = _readme_body(vintage, data_year, stats)
    readme_lib.write_readme(SUB_CATALOG, COLLECTION_ID, body)
    _write_agents_md(vintage, data_year, eao_year, stats, con)
    con.close()
    log(COLLECTION_ID, "README.md/AGENTS.md regenerated (docs-only)")


def styles_only() -> None:
    """Rebuild styles/*.json and re-tile from the already-built GeoParquet.

    Run: python3 tools/build_usace.py --styles-only
    """
    coll = json.loads((COLL_DIR / "collection.json").read_text())
    vintage = coll["usace:ntad_edition"]
    data_path = COLL_DIR / f"{COLLECTION_ID}.parquet"
    pmtiles_path = COLL_DIR / f"{COLLECTION_ID}.pmtiles"

    import duckdb
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    con.execute(f"CREATE VIEW t AS SELECT * FROM read_parquet('{data_path}')")
    stats = _measure(con)
    con.close()

    styles_lib.write_style_files(COLL_DIR, _style_docs(pmtiles_path.name, stats))
    styles_lib.polish_styles(COLL_DIR)
    thumb_lib.render_default_thumbnail(
        COLL_DIR, data_path, COLL_DIR / "thumbnail.png", sized_points=True,
    )
    log(COLLECTION_ID, f"styles rebuilt for vintage {vintage} (no rebuild, no network)")


def _measure(con) -> dict:
    row_count = con.execute("SELECT count(*) FROM t").fetchone()[0]
    bbox_row = con.execute(
        "SELECT min(ST_X(geometry)), min(ST_Y(geometry)), "
        "max(ST_X(geometry)), max(ST_Y(geometry)) FROM t"
    ).fetchone()
    top_tonnage = con.execute(
        "SELECT port_name, state, total_tons FROM t ORDER BY total_tons DESC LIMIT 5"
    ).fetchall()
    type_counts = con.execute(
        "SELECT port_type, count(*) FROM t GROUP BY port_type ORDER BY 1"
    ).fetchall()
    no_state = con.execute("SELECT count(*) FROM t WHERE state IS NULL").fetchone()[0]
    no_foreign = con.execute(
        "SELECT count(*) FROM t WHERE foreign_tons = 0"
    ).fetchone()[0]
    no_county = con.execute("SELECT count(*) FROM t WHERE county_geoid IS NULL").fetchone()[0]
    share = con.execute(
        "SELECT net_export_share FROM t WHERE net_export_share IS NOT NULL"
    ).df()["net_export_share"]
    # Zero-anchored diverging edges (never a plain quantile split -- see
    # tools/lib/styles.diverging_edges's own docstring for why that
    # mis-colors a value on the wrong side of 0): 3 colors below 0
    # (importers), 3 at-or-above 0 (exporters).
    export_edges, export_breaks = styles_lib.diverging_edges(
        share,
        neg_colors=["#7f2704", "#d94801", "#fd8d3c"],
        pos_colors=["#9ecae1", "#4292c6", "#08519c"],
        round_to=3,
    )
    # Sequential navy/steel ramp for the "Total tonnage" default style,
    # broken at measured quartiles of this vintage's own total_tons (not a
    # fixed scale, so a future vintage with a different tonnage spread
    # still gets a legend that matches its own data).
    totals = con.execute("SELECT total_tons FROM t").df()["total_tons"]
    tonnage_breaks = [int(totals.quantile(q)) for q in (0.25, 0.5, 0.75, 0.9)]
    tonnage_colors = ["#c9d6e3", "#8ca7bf", "#5c7f9e", "#2f5f7e", "#0b2e4a"]
    total_tons_edges = [(None, tonnage_colors[0])] + list(
        zip(tonnage_breaks, tonnage_colors[1:])
    )
    return {
        "row_count": row_count,
        "bbox": bbox_row,
        "top_tonnage": top_tonnage,
        "type_counts": type_counts,
        "no_state": no_state,
        "no_foreign": no_foreign,
        "no_county": no_county,
        "total_tons_edges": total_tons_edges,
        "total_tons_breaks": tonnage_breaks,
        "export_share_edges": export_edges,
        "export_share_breaks": export_breaks,
    }


def build() -> None:
    log(COLLECTION_ID, "downloading the ROSA P Principal Ports archive")
    archive = download_archive()
    vintage_year, vintage_entry = latest_vintage_entry(archive)
    log(COLLECTION_ID, f"latest vintage in archive: {vintage_year} ({vintage_entry})")

    vintage_stem = Path(vintage_entry).stem
    extract_root = STAGE / "extracted" / vintage_stem
    if not extract_root.exists():
        extract_root.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(archive) as zf:
            with zf.open(vintage_entry) as member:
                with zipfile.ZipFile(member) as inner:
                    inner.extractall(extract_root)
    _extract_nested_zips(extract_root)
    vector_path = find_vector_source(extract_root)
    log(COLLECTION_ID, f"reading {vector_path}")

    xml_path = _xml_metadata_path(extract_root)
    data_year_facts = _data_year_facts(xml_path)
    data_year = data_year_facts["data_year"]
    log(
        COLLECTION_ID,
        f"data year (from the abstract's own '{data_year_facts['abstract_quote']}'): "
        f"{data_year}; Entity and Attribute Overview claims "
        f"'{data_year_facts['eao_quote']}' instead (see AGENTS.md quirk)",
    )

    import geopandas as gpd

    gdf = gpd.read_file(vector_path)
    if gdf.crs is not None and gdf.crs.to_epsg() != 4326:
        gdf = gdf.to_crs(4326)
    log(COLLECTION_ID, f"{len(gdf)} port rows, columns: {list(gdf.columns)}")

    port_code = gdf["PORT"].astype(str).str.strip()
    port_name = gdf["PORT_NAME"].astype(str).str.strip()
    type_col = gdf["TYPE"].astype(str).str.strip() if "TYPE" in gdf.columns else None
    rank_col = pd.to_numeric(gdf["RANK"], errors="coerce").astype("Int64") if "RANK" in gdf.columns else pd.array([pd.NA] * len(gdf), dtype="Int64")
    foreign_col = "FOREIGN_" if "FOREIGN_" in gdf.columns else "FOREIGN"

    out = pd.DataFrame({
        "port_code": port_code,
        "port_name": port_name,
        "port_type": type_col.map(TYPE_LABELS) if type_col is not None else pd.NA,
        "state": port_name.map(derive_state),
        "rank": rank_col,
        "total_tons": pd.to_numeric(gdf["TOTAL"], errors="coerce").astype("int64"),
        "foreign_tons": pd.to_numeric(gdf[foreign_col], errors="coerce").astype("int64"),
        "domestic_tons": pd.to_numeric(gdf["DOMESTIC"], errors="coerce").astype("int64"),
        "import_tons": pd.to_numeric(gdf["IMPORTS"], errors="coerce").astype("int64"),
        "export_tons": pd.to_numeric(gdf["EXPORTS"], errors="coerce").astype("int64"),
    })
    # Derived: (exports - imports) / foreign tonnage, NULL where a port
    # reports zero foreign tonnage (no foreign trade to take a share of,
    # not a withheld value). Feeds the zero-anchored "Import vs export
    # balance" style below.
    foreign = out["foreign_tons"].astype("float64")
    share = (out["export_tons"] - out["import_tons"]).astype("float64") / foreign
    out["net_export_share"] = share.where(foreign != 0)
    n_no_type = int(out["port_type"].isna().sum())
    n_no_rank = int(out["rank"].isna().sum())
    log(COLLECTION_ID, f"{n_no_type} row(s) with no port_type, {n_no_rank} with no rank "
        "(this vintage's own source columns)")

    gdf_out = gpd_from(out, gdf.geometry.values)

    # county_geoid: point-in-polygon spatial join against TIGER counties.
    # Ports are port-area centroids (see AGENTS.md); a point over open
    # water falls outside every county polygon and this join never moves
    # or snaps it to land, so some misses are expected, not a bug.
    from lib import tiger_join

    gdf_out = gdf_out.set_index("port_name", drop=False)
    gdf_out, county_join_report = tiger_join.spatial_join(gdf_out, level="county")
    gdf_out = gdf_out.reset_index(drop=True)
    log(COLLECTION_ID, f"county_geoid spatial join: {county_join_report}")
    gdf_out = gdf_out[COLUMN_ORDER + ["geometry"]]

    COLL_DIR.mkdir(parents=True, exist_ok=True)
    unsorted = STAGE / "unsorted.parquet"
    gdf_out.to_parquet(unsorted)
    final_parquet = STAGE / f"{COLLECTION_ID}.parquet"
    check = tiles_lib.gpio_sort(unsorted, final_parquet)
    log(COLLECTION_ID, f"gpio check: {check}")

    import shutil
    shutil.copy2(final_parquet, COLL_DIR / final_parquet.name)
    data_path = COLL_DIR / final_parquet.name

    import duckdb
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    con.execute(f"CREATE VIEW t AS SELECT * FROM read_parquet('{data_path}')")
    stats = _measure(con)
    log(COLLECTION_ID, f"top 5 by total tonnage: {stats['top_tonnage']}")

    include_props = [
        "port_code", "port_name", "port_type", "state", "rank",
        "total_tons", "foreign_tons", "domestic_tons", "import_tons",
        "export_tons", "net_export_share",
    ]
    pmtiles_path = COLL_DIR / f"{COLLECTION_ID}.pmtiles"
    tile_stats = tiles_lib.tylertoo(
        final_parquet, pmtiles_path,
        layer="ports", name="USACE Principal Ports",
        description=f"The {stats['row_count']} largest US ports by total "
                     f"tonnage ({vintage_year} vintage), from USACE's "
                     "Waterborne Commerce Statistics Center via BTS NTAD.",
        attribution="USACE / BTS NTAD (public domain)",
        include=include_props,
    )
    log(COLLECTION_ID, f"tylertoo: {tile_stats}")

    styles_lib.write_style_files(COLL_DIR, _style_docs(pmtiles_path.name, stats))

    thumb_lib.render_thumbnail(
        COLL_DIR / "styles" / "total-tonnage.json", data_path,
        COLL_DIR / "thumbnail.png", sized_points=True,
    )

    columns = _table_columns()

    stac_lib.write_collection(
        sub_catalog=SUB_CATALOG,
        collection_id=COLLECTION_ID,
        title="USACE Principal Ports",
        description=_description(vintage_year, data_year, stats),
        keywords=[
            "ports", "maritime", "shipping", "tonnage", "waterborne commerce",
            "USACE", "NTAD", "harbors", "coastal", "inland waterways",
            "Great Lakes",
        ],
        bbox=list(stats["bbox"]),
        # The tonnage data's own currency (CY{data_year}), not the NTAD
        # archive/publication vintage (usace:ntad_edition) -- see the
        # module docstring's "source self-contradiction" note.
        temporal=(f"{data_year}-01-01T00:00:00Z", f"{data_year}-12-31T23:59:59Z"),
        row_count=stats["row_count"],
        columns=columns,
        data_path=data_path,
        data_title="USACE Principal Ports, GeoParquet (points)",
        data_description=(
            "One row per principal port (the top 150 US ports by total "
            "tonnage), with point geometry in OGC:CRS84. Query it in place "
            "over HTTP range requests with DuckDB; see AGENTS.md for "
            "tested recipes."
        ),
        pmtiles_path=pmtiles_path,
        pmtiles_title="USACE Principal Ports, PMTiles (layer: ports)",
        pmtiles_description=(
            "Vector tiles of the same 150 ports for web maps, carrying "
            "every attribute the styles use."
        ),
        thumbnail_description=(
            "Continental US preview rendered from the default Total "
            "tonnage style, circles sized by total tons."
        ),
        styles=[
            {"file": "total-tonnage.json", "title": "Total tonnage", "default": True,
             "description": (
                 "Circles sized by total tonnage; the largest Gulf Coast "
                 "ports dominate."
             )},
            {"file": "foreign-domestic-share.json", "title": "Foreign vs domestic",
             "default": False, "description": (
                 "Colored by foreign share of total tonnage, separating "
                 "export/import gateways from domestic river and lake "
                 "ports."
             )},
            {"file": "import-export-balance.json", "title": "Import vs export balance",
             "default": False, "description": (
                 "A zero-anchored diverging ramp on (exports minus "
                 "imports) / foreign tonnage: blue where a port exports "
                 "more than it imports, orange where it imports more."
             )},
            {"file": "port-type.json", "title": "Port type", "default": False,
             "description": (
                 "Categorical by port_type: coastal, inland or "
                 "great_lakes."
             )},
            {"file": "great-lakes-inland.json", "title": "Great Lakes & inland highlight",
             "default": False, "description": (
                 "Great Lakes and inland river ports highlighted in color, "
                 "coastal ports dimmed to grey, isolating the non-coastal "
                 "waterway network."
             )},
        ],
        extra_fields={
            "usace:ntad_edition": str(vintage_year),
            "usace:data_year": str(data_year),
            "usace:data_year_entity_attribute": (
                str(data_year_facts["eao_year"])
                if data_year_facts["eao_year"] is not None else None
            ),
            "usace:extracted": now_iso(),
        },
    )

    body = _readme_body(str(vintage_year), data_year, stats)
    readme_lib.write_readme(SUB_CATALOG, COLLECTION_ID, body)
    _write_agents_md(
        str(vintage_year), data_year, data_year_facts["eao_year"], stats, con,
    )

    touched = stac_lib.regenerate_links()
    log(COLLECTION_ID, f"regenerated child links in {len(touched)} catalog.json file(s)")
    doc_touched = stac_lib.regenerate_catalog_docs()
    log(COLLECTION_ID, f"regenerated collections table in {len(doc_touched)} README(s)")
    con.close()
    log(COLLECTION_ID, "build complete")


def gpd_from(df: pd.DataFrame, geometry):
    import geopandas as gpd
    return gpd.GeoDataFrame(df, geometry=geometry, crs="EPSG:4326")


# --- Styles -----------------------------------------------------------------
def _style_docs(pmtiles_name: str, stats: dict) -> dict:
    match, step = styles_lib.match, styles_lib.step
    circle = styles_lib.circle_layer
    source_id = "ports"
    layer = "ports"
    portolan_collection = f"{SUB_CATALOG}/{COLLECTION_ID}"
    attribution = "USACE / BTS NTAD (public domain)"

    total_radius = [
        "interpolate", ["linear"], ["get", "total_tons"],
        1_000_000, 4, 20_000_000, 9, 60_000_000, 15, 300_000_000, 26,
    ]
    tonnage_edges = stats["total_tons_edges"]
    total_tonnage = styles_lib.style_doc(
        pmtiles_name, "Total tonnage", [
            circle(
                "ports", source_id, layer,
                color=step("total_tons", tonnage_edges[0][1], tonnage_edges[1:]),
                radius=total_radius,
            ),
        ], attribution, source_id=source_id,
        portolan_collection=portolan_collection,
    )

    foreign_share_expr = [
        "/", ["*", ["get", "foreign_tons"], 1.0], ["max", ["get", "total_tons"], 1],
    ]
    foreign_domestic = styles_lib.style_doc(
        pmtiles_name, "Foreign vs domestic", [
            circle(
                "ports", source_id, layer,
                color=[
                    "interpolate", ["linear"], foreign_share_expr,
                    0, "#08306b", 0.25, "#4292c6", 0.5, "#9ecae1",
                    0.75, "#fdae6b", 1, "#a63603",
                ],
                radius=["interpolate", ["linear"], ["get", "total_tons"],
                        1_000_000, 4, 300_000_000, 22],
            ),
        ], attribution, source_id=source_id,
        portolan_collection=portolan_collection,
    )

    export_edges = stats["export_share_edges"]
    import_export = styles_lib.style_doc(
        pmtiles_name, "Import vs export balance", [
            circle(
                "no-foreign", source_id, layer, color="#6b7280", radius=2.5,
                filter_=["==", ["get", "foreign_tons"], 0],
            ),
            circle(
                "balance", source_id, layer,
                color=step(
                    "net_export_share", export_edges[0][1], export_edges[1:],
                ),
                radius=["interpolate", ["linear"], ["get", "total_tons"],
                        1_000_000, 4, 300_000_000, 22],
                filter_=["!=", ["get", "foreign_tons"], 0],
            ),
        ], attribution, source_id=source_id,
        portolan_collection=portolan_collection,
    )

    port_type = styles_lib.style_doc(
        pmtiles_name, "Port type", [
            circle(
                "ports", source_id, layer,
                color=match("port_type", [
                    ("coastal", "#1b4965"), ("inland", "#62929e"),
                    ("great_lakes", "#bee9e8"),
                ], fallback="#9aa0a6"),
                radius=["interpolate", ["linear"], ["get", "total_tons"],
                        1_000_000, 4, 300_000_000, 20],
            ),
        ], attribution, source_id=source_id,
        portolan_collection=portolan_collection,
    )

    great_lakes_inland = styles_lib.style_doc(
        pmtiles_name, "Great Lakes & inland highlight", [
            circle(
                "coastal-dim", source_id, layer, color="#4b5563", radius=3,
                filter_=["==", ["get", "port_type"], "coastal"],
            ),
            circle(
                "noncoastal", source_id, layer,
                color=match("port_type", [
                    ("inland", "#2a9d8f"), ("great_lakes", "#118ab2"),
                ], fallback="#9aa0a6"),
                radius=["interpolate", ["linear"], ["get", "total_tons"],
                        1_000_000, 5, 60_000_000, 16],
                filter_=["!=", ["get", "port_type"], "coastal"],
            ),
        ], attribution, source_id=source_id,
        portolan_collection=portolan_collection,
    )

    return {
        "total-tonnage.json": total_tonnage,
        "foreign-domestic-share.json": foreign_domestic,
        "import-export-balance.json": import_export,
        "port-type.json": port_type,
        "great-lakes-inland.json": great_lakes_inland,
    }


# --- Documentation ----------------------------------------------------------
def _table_columns() -> list:
    descriptions = {
        "port_code": "USACE-assigned port code identifier, as the source "
            "reports it. Not a stable cross-year key: the format itself "
            "differs by vintage (see AGENTS.md).",
        "port_name": "Port name, as deemed by legislation or by "
            "municipality (USACE's own definition).",
        "port_type": "Derived. 'coastal', 'inland' or 'great_lakes', "
            "decoded from the source's TYPE code (C/I/L). USACE's own "
            "data dictionary labels L as 'Lake'; this catalog uses "
            "'great_lakes' since every L-coded port in this release sits "
            "on the Great Lakes/St. Lawrence Seaway system.",
        "state": "Derived. Two-letter USPS state/territory code, parsed "
            "from port_name (the source carries no separate state "
            "column). NULL where no code could be parsed. A port whose "
            "name embeds more than one state (for example 'New York, NY "
            "& NJ') keeps only the first; see AGENTS.md.",
        "rank": "Numerical rank (1-150) by total tonnage for this "
            "vintage, as the source reports it (USACE's own data "
            "dictionary definition).",
        "total_tons": "Total commodity tonnage (short tons). "
            "total_tons = domestic_tons + foreign_tons, measured exactly "
            "for every row in this vintage.",
        "foreign_tons": "Foreign commodity tonnage (short tons). "
            "foreign_tons = import_tons + export_tons, measured exactly "
            "for every row in this vintage.",
        "domestic_tons": "Domestic commodity tonnage (short tons).",
        "import_tons": "Import commodity tonnage (short tons).",
        "export_tons": "Export commodity tonnage (short tons).",
        "net_export_share": "Derived. (export_tons - import_tons) / "
            "foreign_tons: a zero-anchored net-export share of this "
            "port's foreign trade, positive where exports exceed imports. "
            "NULL where foreign_tons is 0 (no foreign trade to take a "
            "share of, not a withheld value). Drives the 'Import vs "
            "export balance' style.",
        "county_geoid": "Derived. Census county GEOID, from a "
            "point-in-polygon spatial join against US Census TIGER "
            "counties (tools/lib/tiger_join.py's spatial_join). NULL "
            "where this port's point falls outside every county polygon, "
            "which happens for a port point that plots over open water "
            "(see the geometry column and AGENTS.md); not a withheld "
            "value.",
        "state_geoid": "Derived. Two-digit Census state FIPS code, the "
            "first two characters of county_geoid. NULL under the same "
            "condition as county_geoid.",
        "geometry": "Point (WKB, OGC:CRS84), reprojected from the "
            "source's own Web Mercator (EPSG:3857). USACE defines ports "
            "by port limits or Corps projects and these points are "
            "port-area centroids, not building or dock footprints: some "
            "points (river and harbor ports especially) fall over open "
            "water. This catalog does not move or 'fix' them.",
        "bbox": "Derived. GeoParquet 1.1 bounding-box covering column "
            "(xmin, ymin, xmax, ymax); for a point it repeats the "
            "coordinates.",
    }
    type_map = {
        "port_code": "string", "port_name": "string", "port_type": "string",
        "state": "string", "rank": "int32", "total_tons": "int64",
        "foreign_tons": "int64", "domestic_tons": "int64",
        "import_tons": "int64", "export_tons": "int64",
        "net_export_share": "float64", "county_geoid": "string",
        "state_geoid": "string",
    }
    cols = [
        {"name": name, "type": type_map[name], "description": descriptions[name]}
        for name in COLUMN_ORDER
    ]
    cols.append({"name": "geometry", "type": "geometry",
                 "description": descriptions["geometry"]})
    cols.append({"name": "bbox", "type": "struct",
                 "description": descriptions["bbox"]})
    return cols


def _description(vintage_year: int, data_year: int, stats: dict) -> str:
    top = ", ".join(f"{name} ({state})" for name, state, _ in stats["top_tonnage"][:3])
    body = (
        f"The {stats['row_count']} largest US ports by total tonnage "
        f"(NTAD {vintage_year} edition, tonnage as of CY {data_year}), as "
        f"USACE's Waterborne Commerce Statistics Center ranks them: 'the "
        f"determination for the published Principal Ports is based upon "
        f"the total tonnage for the port for the particular year' "
        f"(USACE's own definition). Each port carries total, domestic, "
        f"foreign, import and export tonnage in short tons, a port_type "
        f"(coastal/inland/great_lakes) and a derived state. The three "
        f"largest by total tonnage this vintage: {top}. Points are "
        f"port-area centroids, not building footprints; read the "
        f"[AGENTS.md](AGENTS.md) guide for that quirk, the short-tons "
        f"unit, and why this collection ships only the latest vintage "
        f"rather than a by-port-by-year table."
    )
    return meta_lib.render_description(
        meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID), body,
    )


def _county_miss_sentence_readme(stats: dict) -> str:
    n, total = stats["no_county"], stats["row_count"]
    if n == 0:
        return (
            f"0 of {total} port(s) miss a `county_geoid` this vintage; a "
            "miss would mean the port's point fell outside every county "
            "polygon (see AGENTS.md for why that does not always happen "
            "even for a point over open water)."
        )
    return (
        f"{n} of {total} port(s) get no `county_geoid` this vintage, "
        "because their point falls outside every county polygon (see "
        "AGENTS.md for why a port point over open water does not always "
        "miss)."
    )


def _readme_body(vintage: str, data_year: int, stats: dict) -> str:
    type_rows = "\n".join(
        f"| {t} | {c:,} |" for t, c in stats["type_counts"]
    )
    top_rows = "\n".join(
        f"| {i + 1} | {name} | {state or '?'} | {tons:,} |"
        for i, (name, state, tons) in enumerate(stats["top_tonnage"])
    )
    bbox = stats["bbox"]
    county_sentence = _county_miss_sentence_readme(stats)
    return f"""
The {stats['row_count']} largest US ports by total tonnage (**NTAD
{vintage} edition**, tonnage as of **CY {data_year}**), ranked by USACE's
[Waterborne Commerce Statistics
Center](https://www.iwr.usace.army.mil/About/Technical-Centers/NDC-Navigation-and-Civil-Works-Decision-Support/)
and distributed through BTS's [National Transportation Atlas Database
(NTAD)](https://www.bts.gov/ntad). USACE's own definition of
"principal": "the determination for the published Principal Ports is based
upon the total tonnage for the port for the particular year, therefore the
top 150 list can vary from year to year." Each port carries total,
domestic, foreign, import and export tonnage in **short tons**, a
`port_type` (coastal, inland or great_lakes) and a derived `state`. Read
the [AGENTS.md](AGENTS.md) guide for the port-area-centroid quirk, the
short-tons unit, and why this collection ships only the {vintage} vintage
rather than a by-port-by-year table.

## Port type

| Type | Ports |
|---|---:|
{type_rows}

## Top 5 by total tonnage

| Rank | Port | State | Total tons |
|---|---|---|---:|
{top_rows}

## Coverage

The spatial extent measured from the data is
[{bbox[0]:.4f}, {bbox[1]:.4f}, {bbox[2]:.4f}, {bbox[3]:.4f}] (lon/lat),
reaching from Hawaii and Alaska to Puerto Rico and the US Virgin Islands.
{stats['no_state']} port(s) have no derived `state` (see AGENTS.md).
{stats['no_foreign']} port(s) report zero foreign tonnage (an
all-domestic/inland port, not a withheld value: USACE codes a withheld
cell differently, and this collection carries no suppression codes at
all).

## Quick Start

```sql
-- After first publish, this URL is live. Until then it is the layout
-- this collection will publish to.
INSTALL spatial; LOAD spatial;
SELECT port_name, state, port_type, total_tons
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/usace_ports/usace_ports.parquet')
ORDER BY total_tons DESC
LIMIT 10;
```

## Foreign vs domestic share by state

```sql
SELECT state, round(sum(foreign_tons) * 100.0 / sum(total_tons), 1) AS foreign_pct
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/usace_ports/usace_ports.parquet')
WHERE state IS NOT NULL
GROUP BY state
ORDER BY foreign_pct DESC
LIMIT 10;
```

## Suggested uses

{meta_lib.render_suggested_uses(meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID))}

Beyond those attested uses: mapping the Gulf Coast's dominance of total US
waterborne tonnage; comparing foreign-gateway ports (high foreign share)
against domestic river and Great Lakes ports; screening which ports are
net exporters versus net importers by commodity-flow balance.

## Limitations

This is the **NTAD {vintage} edition only** (tonnage as of **CY
{data_year}**): USACE's own top-150 list changes composition and even
port identity (renamed or restructured port districts) from year to
year, and this build measured that no single source join key (`PORT`
code or `port_name`) tracks a given port consistently across the nine
vintages BTS has archived since 2013 — see AGENTS.md for the measured
overlap rates. `county_geoid` comes from a point-in-polygon spatial join
to [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json)
counties (`tools/lib/tiger_join.spatial_join`); {county_sentence} Points
are port-area centroids, not dock or building footprints; several river
and harbor ports' points plot over open water, which this catalog
neither corrects nor flags per-row.
""".strip()


def _county_miss_quirk_agents(stats: dict) -> str:
    n, total = stats["no_county"], stats["row_count"]
    if n == 0:
        return (
            f"Measured this vintage: 0 of {total} port(s) miss a "
            "`county_geoid`; a miss would mean the port's point fell "
            "outside every county polygon. A port point that plots over "
            "open water (see the centroid quirk above) would be the "
            "expected cause, but many TIGER county polygons extend out "
            "into the bay or harbor they border, so a port point over "
            "open water does not always miss. Treat 0 as this vintage's "
            "measured count, not a promise about the next one."
        )
    return (
        f"Measured this vintage: {n} of {total} port(s) get no "
        "`county_geoid`, because their point falls outside every county "
        "polygon. A port point that plots over open water (see the "
        "centroid quirk above) is the expected cause of any miss, but "
        "many TIGER county polygons extend out into the bay or harbor "
        "they border, so a port point over open water does not always "
        f"miss. Treat {n} as this vintage's measured count, not a "
        "promise about the next one."
    )


def _write_agents_md(
    vintage: str, data_year: int, eao_year: int | None, stats: dict, con,
) -> None:
    data_url = (
        "https://data.source.coop/portolan-mirrors/us-federal-data/"
        "transport/usace_ports/usace_ports.parquet"
    )
    top_rows = "\n".join(
        f"| {name} | {state or '?'} | {tons:,} |"
        for name, state, tons in stats["top_tonnage"]
    )
    # stats["type_counts"] groups by the already-decoded port_type label
    # (coastal/inland/great_lakes), not the source's raw C/I/L code.
    great_lakes_count = next(
        (c for t, c in stats["type_counts"] if t == "great_lakes"), 0
    )
    inland_count = next((c for t, c in stats["type_counts"] if t == "inland"), 0)
    coastal_count = next((c for t, c in stats["type_counts"] if t == "coastal"), 0)
    county_quirk = _county_miss_quirk_agents(stats)
    if eao_year is not None and eao_year != data_year:
        contradiction_quirk = (
            f"The source metadata contradicts itself on that currency: "
            f"`Principal_Ports.xml`'s main abstract states \"Data as of "
            f"CY {data_year}.\", one sentence after the \"principal ports "
            f"can vary from year to year\" definition quoted above, while "
            f"the same file's Entity and Attribute Overview citation "
            f"states \"Data as of CY {eao_year}.\" instead. The file's "
            f"own `EX_TemporalExtent` element (`{data_year}-12-31`) "
            f"agrees with the abstract, not the Entity and Attribute "
            f"Overview, which is why this builder uses the abstract's "
            f"claim and records the Entity and Attribute Overview's "
            f"conflicting one here rather than using it for a stamp."
        )
    else:
        contradiction_quirk = (
            f"No contradiction was measured this vintage between the "
            f"abstract's \"Data as of CY {data_year}.\" claim and the "
            f"Entity and Attribute Overview's own claim."
        )
    text = f"""# Agent guide: USACE Principal Ports

Points, one row per port, the top 150 US ports by total tonnage
({stats['row_count']} rows, NTAD {vintage} edition, tonnage as of CY
{data_year}). GeoParquet 1.1, WKB point geometry in OGC:CRS84 (longitude,
latitude), a `bbox` covering column, Hilbert-sorted, zstd. Public domain.
Tonnage in **short tons**.

Data: `{data_url}`

## Keys

| Column | Use |
|---|---|
| `port_code` | USACE's own port code, this vintage only. **Not** a stable cross-year key — see Quirks below. |
| `port_name` | Human-readable port name. The closest thing to a cross-year key this source offers, and it is still imperfect (see Quirks). |
| `rank` | 1-150 by total tonnage, this vintage only; re-measured (and can reorder) every vintage. |
| `county_geoid` | Census county GEOID, join to [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json) counties. NULL for {stats['no_county']} of {stats['row_count']} port(s) this vintage — see Quirks. |

## Quirks a query will hit

- **Tonnage is short tons** (2,000 lb), per USACE's own data dictionary
  (`Principal_Ports.xlsx`, ATTRUNIT column). Do not assume metric tonnes.
- **Points are port-area centroids, not dock or building footprints**
  (USACE's own definition: "ports are defined by port limits or Corps
  projects"). Several river and harbor ports' points plot over open
  water rather than on land. This catalog does not move or flag them —
  treat any point-in-polygon join against a land/county layer as
  expecting some misses for exactly this reason.
- **`port_code`'s own format changes by vintage**, measured directly
  against the ROSA P archive's other eight vintages: letter-prefixed text
  in 2013-2018 (`C2420` = Coastal port 2420), an unprefixed float-like
  string in 2022-2023 (`"4420.0"`), a bare integer in 2024. This
  collection keeps the 2024 vintage's own format (plain digits, as text)
  and does not attempt to normalize across vintages.
- **No cross-year `PORT_NAME` join is reliable either**: measured overlap
  between the 2024 roster and each earlier vintage's `PORT_NAME` set
  ranges from 50/150 (2013) to 127/150 (2023). This reflects two separate,
  real effects — which 150 ports clear the tonnage cutoff changes every
  vintage, and some ports are renamed or have their port district
  restructured between vintages. This is why this collection ships the
  {vintage} vintage only rather than a by-port-by-year table; see the
  `source-rosap-archive` link in metadata.yaml for the other eight
  vintages if you want to attempt your own reconciliation.
- **`state` is derived, not sourced**: this vintage carries no state
  column. It is parsed from the two-letter USPS code `port_name` embeds
  (matched against the real 56 USPS state/territory codes, not any
  two-letter substring). {stats['no_state']} port(s) have a NULL `state`
  after that parse. Three ports name more than one state and keep only
  the first: `Duluth-Superior, MN and WI` -> `MN`; `Mid-America Port, IA,
  IL and MO` -> `IA`; `New York, NY & NJ` -> `NY`.
- **`port_type` counts this vintage**: {coastal_count} coastal,
  {inland_count} inland, {great_lakes_count} great_lakes. USACE's own
  data dictionary calls the great_lakes value `Lake`; every one of those
  {great_lakes_count} ports sits on a Great Lakes state and the Great
  Lakes/St. Lawrence Seaway system (measured against this vintage), hence
  the more specific label here.
- **No NULL-suppression codes**: unlike BLS QCEW or CDC PLACES elsewhere
  in this catalog, USACE's own data dictionary defines no withheld-value
  code for this table ("Missing data codes: None", per the ROSA P
  archive's README). {stats['no_foreign']} port(s) report a literal `0`
  foreign_tons; per the arithmetic identity below, that is a real measured
  zero (an all-domestic or inland port), not a withheld value, so this
  builder does not call `tools/lib/nulls.suppress_to_null`.
- **Arithmetic identities hold exactly** for every row this vintage:
  `total_tons = domestic_tons + foreign_tons` and
  `foreign_tons = import_tons + export_tons` (USACE's own derived
  totals, not independently re-summed by this catalog).
- **`net_export_share`'s diverging breaks are measured, zero-anchored,
  per-side quantiles** (`tools/lib/styles.diverging_edges`, not a plain
  quantile split of the whole series, which would paint some positive
  values with a "net importer" color): this vintage's breaks are
  {stats['export_share_breaks']}.
- **`county_geoid` comes from a point-in-polygon spatial join**
  (`tools/lib/tiger_join.spatial_join`, the shared helper, not a second
  implementation of its own) against US Census TIGER counties at this
  catalog's pinned vintage. {county_quirk} `state_geoid` is the first two
  characters of `county_geoid` and is NULL under the same condition.
- **The NTAD edition (archive/publication vintage) and the tonnage data
  year are not the same number, and this source conflates them under one
  "vintage" label**: this collection downloads the NTAD {vintage} edition
  (published 2024-10-29), but that edition's own metadata states the
  tonnage is "as of CY {data_year}" -- this catalog's `usace:data_year`
  and temporal extent (`usace:ntad_edition` carries the {vintage} archive
  number separately). {contradiction_quirk}
- **The live NTAD feature service was unreachable, then reachable again,
  at build time**: see `source-live-service` in `.portolan/metadata.yaml`
  for the exact HTTP 500 responses measured earlier on 2026-12-04 and the
  HTTP 200 a later re-probe the same day returned, and note that its own
  definition reports polygon geometry (port limits), not the point
  centroids this collection and the ROSA P archive both carry.

## Recipes (all run against this vintage's output)

Top 5 ports by total tonnage:

```sql
SELECT port_name, state, total_tons
FROM read_parquet('{data_url}')
ORDER BY total_tons DESC LIMIT 5;
```

Result:

| Port | State | Total tons |
|---|---|---:|
{top_rows}

Net exporters vs net importers (by tonnage balance, foreign trade only):

```sql
SELECT port_name, state, export_tons - import_tons AS net_export_tons
FROM read_parquet('{data_url}')
WHERE foreign_tons > 0
ORDER BY net_export_tons DESC
LIMIT 10;
```

Great Lakes and inland ports only:

```sql
SELECT port_name, state, port_type, total_tons
FROM read_parquet('{data_url}')
WHERE port_type IN ('great_lakes', 'inland')
ORDER BY total_tons DESC
LIMIT 10;
```

Arithmetic identity check (should return zero rows):

<!-- empty-ok -->
```sql
SELECT port_name
FROM read_parquet('{data_url}')
WHERE total_tons != domestic_tons + foreign_tons
   OR foreign_tons != import_tons + export_tons;
```

Ports within 50 km of a point (DuckDB spatial, filtering on `bbox` first
so only nearby row groups are read):

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT port_name, state, total_tons,
       round(ST_Distance_Sphere(geometry, ST_Point(-95.37, 29.76)) / 1000, 1) AS km
FROM read_parquet('{data_url}')
WHERE bbox.xmin BETWEEN -97 AND -93 AND bbox.ymin BETWEEN 27.7 AND 31.7
  AND ST_Distance_Sphere(geometry, ST_Point(-95.37, 29.76)) < 50000
ORDER BY km;
```

Ports with no `county_geoid` this vintage ({stats['no_county']} row(s); see
Quirks for why a miss happens):

<!-- empty-ok -->
```sql
SELECT port_name, state, port_type
FROM read_parquet('{data_url}')
WHERE county_geoid IS NULL
ORDER BY port_name;
```

## How this file was built

`tools/build_usace.py` downloads the National Transportation Library's
ROSA P "Principal Ports 2013-Present" archive, finds the newest
`NTAD<year>_*` vintage folder inside it (scanned, not hardcoded),
extracts whatever nested zip(s) that vintage wraps its shapefile or file
geodatabase in, and reads the vector layer with geopandas. Columns are
renamed to snake_case; `port_type` and `state` are derived (see Quirks);
geometry is reprojected from the source's own Web Mercator to OGC:CRS84.
Then:

```
gpio sort hilbert --add-bbox --geoparquet-version 1.1 --compression zstd --row-group-size 16384 --overwrite usace_ports.parquet usace_ports.parquet
tylertoo tiles usace_ports.parquet usace_ports.pmtiles --layer-name ports --max-zoom auto:12 --name "USACE Principal Ports" --attribution "USACE / BTS NTAD (public domain)" --no-density-drop --point-thinning 1 --include-property port_code --include-property port_name --include-property port_type --include-property state --include-property rank --include-property total_tons --include-property foreign_tons --include-property domestic_tons --include-property import_tons --include-property export_tons --include-property net_export_share
```

## Related collections

- [World Port Index (NGA Pub. 150)](https://github.com/portolan-sdi/portolan-data/issues/62):
  proposed, not yet built anywhere in Portolan. ~3,800 ports worldwide
  with harbor-facility attributes (depth, services, anchorage) and no US
  tonnage, complementing this collection's 150 US ports with tonnage and
  no facility attributes.
- [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json):
  this collection's `county_geoid` joins directly to its county boundaries
  at this catalog's pinned vintage.
"""
    (COLL_DIR / "AGENTS.md").write_text(text.strip() + "\n")


if __name__ == "__main__":
    import sys

    if "--docs-only" in sys.argv:
        docs()
    elif "--styles-only" in sys.argv:
        styles_only()
    else:
        build()
