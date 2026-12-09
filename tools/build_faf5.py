#!/usr/bin/env python3
"""Builder for transport/faf5_zones, transport/faf5_flows, transport/faf5_network.

One builder makes three collections. All three come from the Freight
Analysis Framework, version 5 (FAF5), and share its zone codes.

Sources. Each line gives where the fact was read.

- ORNL program page, https://faf.ornl.gov/faf5/. It links the regional
  database zip, FAF5_metadata.xlsx and the CFS-area-to-zone key. It
  states: "The FAF is produced by the Bureau of Transportation
  Statistics (BTS) with support from the Federal Highway Administration
  (FHWA)."
- Regional database zip. `current_release()` reads its link from the
  program page. The CSV holds one row for each origin, destination,
  commodity, mode, trade type and distance band. It has `tons_YYYY`,
  `value_YYYY` and `tmiles_YYYY` columns for each year in ALL_YEARS and
  `current_value_YYYY` columns for CURRENT_VALUE_YEARS only.
- FAF5_metadata.xlsx. The "Data Dictionary" sheet defines each CSV
  field and its unit. The other sheets hold the code tables for zones,
  commodities, modes, trade types and distance bands. This builder
  reads the tables at build time.
- NTAD ArcGIS items for Regions, Network Links and Highway Network
  Assignments (ITEM_RECORD gives the record URL). The records hold the
  descriptions and the license text that the metadata.yaml files quote.
- BTS data dictionary for the Network Links layer,
  NETWORK_DICTIONARY_URL. It defines each field and its codes.
- Assignment results zip, ASSIGNMENT_DATA_URL. It holds the folders
  2017, 2022 and 2050. The 2050 folder holds two total-truck-flow CSVs:
  "... Commodity 2050.csv" and "..._2050Base.csv". This builder reads
  the "_2050Base" file. The data dictionary PDF in the zip names the
  year suffixes "(17, 22, 30, 50Base)".
- County crosswalk. `build_county_crosswalk()` joins the Census Bureau
  county list (CENSUS_CFS_AREAS_XLSX_URL) to the ORNL key
  (CFS_FAF_ZONE_XLSX_URL). A county with no row in the list gets the
  zone polygon that covers most of its area. The function returns the
  counts that the docs show.

The docs state only values that this builder measures from the built
files, or text that a source above gives. `docs()` regenerates all
generated text with no rebuild of the data.

Probe type in tools/sources.yaml is "manual". `probe()` reads the
release label from the zip link on the program page and compares it
with versions.json.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import pandas as pd

from lib import metadata as meta_lib
from lib import readme as readme_lib
from lib import stac as stac_lib
from lib import styles as styles_lib
from lib import thumbnails as thumb_lib
from lib import tiger_join as tiger_lib
from lib import tiles as tiles_lib
from lib import versions as versions_lib
from lib.fedcommon import (
    HOST_PROVIDER, PUBLIC_BASE, S3_BASE, STAGING, checksum, log, now_iso,
)

SUB_CATALOG = "transport"
ZONES_ID = "faf5_zones"
FLOWS_ID = "faf5_flows"
NETWORK_ID = "faf5_network"

STAGE = STAGING / "faf5"
ZONES_DIR = stac_lib.CATALOG / SUB_CATALOG / ZONES_ID
FLOWS_DIR = stac_lib.CATALOG / SUB_CATALOG / FLOWS_ID
NETWORK_DIR = stac_lib.CATALOG / SUB_CATALOG / NETWORK_ID

ORNL_HOME = "https://faf.ornl.gov/faf5/"
METADATA_XLSX_URL = "https://faf.ornl.gov/faf5/data/FAF5_metadata.xlsx"
REGIONS_SERVICE = (
    "https://services.arcgis.com/xOi1kZaI0eWDREZv/arcgis/rest/services/"
    "NTAD_Freight_Analysis_Framework_Regions/FeatureServer/0"
)
NETWORK_SERVICE = (
    "https://services.arcgis.com/xOi1kZaI0eWDREZv/arcgis/rest/services/"
    "NTAD_Freight_Analysis_Framework_Network_Links/FeatureServer/0"
)
ASSIGNMENT_DATA_URL = (
    "https://www.arcgis.com/sharing/rest/content/items/"
    "9343414b46794fb8be9867db2d1ccb75/data"
)
USER_AGENT = (
    "portolan-mirrors-us-federal-data "
    "(+https://github.com/portolan-mirrors/us-federal-data)"
)
VERSION_PAGE = f"{ORNL_HOME}VersionDescription.aspx"
SCTG_PAGE = (
    "https://www.census.gov/programs-surveys/cfs/technical-documentation/"
    "commodity-codes.2012.html"
)
# NTAD ArcGIS items. ITEM_PAGE is the page for a person. ITEM_RECORD is
# the JSON record that holds the description and the license text.
ITEM_PAGE = "https://www.arcgis.com/home/item.html?id={}"
ITEM_RECORD = "https://www.arcgis.com/sharing/rest/content/items/{}?f=json"
REGIONS_ITEM = "539fdab88ee74e38b28959494965ace2"
NETWORK_ITEM = "b33d6a096bb94ca6b5cf5d96bf68a682"
ASSIGNMENT_ITEM = "9343414b46794fb8be9867db2d1ccb75"
# BTS data dictionary workbook for the Network Links layer. The DOI
# redirects to the workbook.
NETWORK_DICTIONARY_URL = "https://doi.org/10.21949/1529027"
NETWORK_DICTIONARY_FILE = "Freight_Analysis_Framework_Network_Links.xlsx"

ANNUAL_YEARS = list(range(2017, 2025))
FORECAST_YEARS = [2030, 2035, 2040, 2045, 2050]
ALL_YEARS = ANNUAL_YEARS + FORECAST_YEARS
LATEST_ANNUAL_YEAR = ANNUAL_YEARS[-1]
LATEST_FORECAST_YEAR = FORECAST_YEARS[-1]
CURRENT_VALUE_YEARS = set(range(2018, 2025))

# Network assignment: which model years this download carries, and the
# column-name suffix each one uses ("17", "22", "50Base" -- measured from
# the CSV headers directly; see module docstring).
ASSIGNMENT_YEAR_SUFFIX = {2017: "17", 2022: "22", 2050: "50Base"}

NETWORK_FIELDS = [
    "ID", "LENGTH", "DIR", "Road_Name", "Sign_Rte", "Class",
    "Class_Description", "STATE", "STFIPS", "County_Name", "CTFIPS",
    "FAFZONE", "F_Class", "Facility_Type", "NHS", "STRAHNET", "Truck",
    "AB_Lanes", "BA_Lanes", "Speed_Limit", "Toll_Type",
]

FLOWS_COLUMN_ORDER = [
    "dms_orig", "dms_dest", "fr_orig", "fr_dest",
    "sctg2", "sctg2_description",
    "dms_mode", "dms_mode_description",
    "fr_inmode", "fr_inmode_description",
    "fr_outmode", "fr_outmode_description",
    "trade_type", "trade_type_description",
    "dist_band", "dist_band_description",
    "year", "tons", "value", "current_value", "tmiles",
]

# Mode colors: Truck (the dominant mode on most corridors) gets this
# catalog's signature plum/magenta; the other seven modes each need a
# visually distinct hue to read as a categorical legend, the same
# precedent economy/qcew_county's SECTOR_COLORS and energy/eia860m's
# tech_colors set (a fixed, hand-picked palette, not measured).
MODE_COLORS = [
    (1, "#c9184a"),  # Truck
    (2, "#4361ee"),  # Rail
    (3, "#0f9b8e"),  # Water
    (4, "#f9c74f"),  # Air (incl. truck-air)
    (5, "#7b5e57"),  # Multiple modes & mail
    (6, "#8e0b3d"),  # Pipeline
    (7, "#9aa0a6"),  # Other and unknown
    (8, "#d9d9d9"),  # No domestic mode
]

# Zero-anchored diverging ramp for every "growth to 2050" style in this
# builder (zones and network): plum/magenta for shrinking, teal for
# growing -- distinct from economy/qcew_county's red/blue diverging ramp,
# so the two collection families never share a diverging color story.
GROWTH_NEG_COLORS = ["#4a0a3d", "#8c3b78", "#c98fc2"]
GROWTH_POS_COLORS = ["#c7f0e8", "#5fc9b8", "#0b6e5f"]

# Sequential plum-to-teal ramp for the 2050 growth style of faf5_zones.
# The ramp uses five of the six growth colors. `_zones_style_specs`
# states the measured range of growth_pct_2050.
GROWTH_SEQUENTIAL_COLORS = ["#4a0a3d", "#8c3b78", "#c98fc2", "#5fc9b8", "#0b6e5f"]

# Hand-picked categorical palette for "dominant outbound commodity by
# zone", kept inside the plum/magenta/purple family (unlike qcew's
# rainbow SECTOR_COLORS) since this catalog's identifying hue is meant to
# read as one family even in a categorical legend. Extended as needed by
# the measured set of commodities that actually win a zone.
COMMODITY_PALETTE = [
    "#c9184a", "#7b2d8e", "#4a0a3d", "#b5179e", "#f72585", "#560bad",
    "#3a0ca3", "#7209b7", "#f15bb5", "#9b5de5", "#480ca8", "#e0aaff",
    "#ff006e", "#d81159", "#8f2d56", "#6a4c93", "#a4133c", "#c71f8a",
]


# --- line_layer: not in tools/lib/styles.py (frozen; it ships
# circle_layer/fill_layer only), needed here for the first two
# line-geometry collections in this catalog. Not a lib change: a plain
# local helper matching the same shape. ------------------------------
def line_layer(
    layer_id: str, source_id: str, source_layer: str, *,
    color, width=1.5, opacity=0.85, filter_=None,
) -> dict:
    layer: dict = {
        "id": layer_id, "type": "line", "source": source_id,
        "source-layer": source_layer,
        "paint": {
            "line-color": color, "line-width": width, "line-opacity": opacity,
        },
    }
    if filter_ is not None:
        layer["filter"] = filter_
    return layer


# --- Fetching --------------------------------------------------------
def _fetch(url: str, *, data: bytes | None = None) -> bytes:
    headers = {"User-Agent": USER_AGENT}
    if data is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    req = Request(url, data=data, headers=headers)
    with urlopen(req, timeout=180) as resp:  # noqa: S310 - fixed https URLs
        return resp.read()


def _download(url: str, dest: Path) -> Path:
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    part.write_bytes(_fetch(url))
    part.rename(dest)
    return dest


def current_release() -> tuple[str, str]:
    """(release label, URL of the regional database CSV zip).

    The label is the text between "FAF5." and ".zip" in the link on the
    program page, for example "7.1" for FAF5.7.1.zip. The pattern
    matches only a link with no text between the version and ".zip".
    The other downloads on the page have a suffix there.
    """
    html = _fetch(ORNL_HOME).decode("utf-8", errors="replace")
    match = re.search(r'href="(Data/Download_Files/FAF5\.(\d+\.\d+)\.zip)"', html)
    if not match:
        raise SystemExit(
            f"could not find the live FAF5 regional database zip link on {ORNL_HOME}"
        )
    href, version = match.groups()
    return version, f"{ORNL_HOME}{href}"


# --- probe -------------------------------------------------------------
def probe() -> bool:
    """True when the live FAF5 release is not yet in faf5_zones' versions.json.

    All three collections are built from one release and versioned
    together (see build()); faf5_zones' own versions.json is the
    representative record.
    """
    version, _url = current_release()
    recorded = {v["label"] for v in versions_lib.read_versions(ZONES_DIR)}
    due = version not in recorded
    log("faf5", f"live FAF5 release {version}; recorded: "
        f"{sorted(recorded) or 'none'}; due={due}")
    return due


# --- Code decoding ------------------------------------------------------
def _clean(text) -> str | None:
    if text is None:
        return None
    return re.sub(r"_x000D_", "", str(text)).strip()


def load_decode_tables(xlsx_path: Path) -> dict:
    """Every official FAF5 code -> description table, read straight from
    ORNL's own FAF5_metadata.xlsx (cited in the module docstring)."""
    import openpyxl

    wb = openpyxl.load_workbook(xlsx_path, read_only=True, data_only=True)

    def rows(sheet_name: str) -> list:
        return [
            r for r in wb[sheet_name].iter_rows(values_only=True)
            if any(c is not None for c in r)
        ][1:]

    domestic_short, domestic_long = {}, {}
    for code, short, long_ in rows("FAF Zone (Domestic)"):
        code = str(code)
        domestic_short[code] = _clean(short)
        domestic_long[code] = _clean(long_)

    foreign_zone = {str(code): _clean(name) for code, name in rows("FAF Zone (Foreign)")}
    sctg2 = {str(code): _clean(desc) for code, desc in rows("Commodity (SCTG2)")}
    mode = {int(code): _clean(desc) for code, desc in rows("Mode")}
    trade_type = {int(code): _clean(desc) for code, desc in rows("Trade Type")}
    dist_band = {int(code): _clean(desc) for code, desc in rows("Distance Band")}

    return {
        "domestic_zone_short": domestic_short,
        "domestic_zone_long": domestic_long,
        "foreign_zone": foreign_zone,
        "sctg2": sctg2,
        "mode": mode,
        "trade_type": trade_type,
        "dist_band": dist_band,
    }


def decode_zone_name(code, decode: dict) -> str | None:
    """A zone code decoded to its official name, domestic (011-560) or
    foreign (801-808), whichever table has it."""
    if code is None:
        return None
    code = str(code)
    if code in decode["domestic_zone_long"]:
        return decode["domestic_zone_long"][code]
    return decode["foreign_zone"].get(code)


def load_flow_dictionary(xlsx_path: Path) -> dict[str, list]:
    """``{field: [line, ...]}`` from the "Data Dictionary" sheet of
    FAF5_metadata.xlsx. The first line of a description is the
    definition of the field."""
    import openpyxl

    wb = openpyxl.load_workbook(xlsx_path, read_only=True, data_only=True)
    out = {}
    for row in wb["Data Dictionary"].iter_rows(values_only=True):
        field, text = (list(row) + [None, None])[:2]
        if field and text and str(field).strip() != "Field":
            lines = [re.sub(r"\s+", " ", line).strip() for line in _clean(text).splitlines()]
            out[str(field).strip()] = [line for line in lines if line]
    return out


def load_network_dictionary() -> dict:
    """``{NTAD field: {"definition", "unit", "codes": {value: text}}}``
    from the BTS data dictionary workbook for the Network Links layer."""
    import openpyxl

    path = _download(NETWORK_DICTIONARY_URL, STAGE / NETWORK_DICTIONARY_FILE)
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    rows = list(wb["FAF_Network_Links"].iter_rows(values_only=True))
    idx = {name: i for i, name in enumerate(rows[0]) if name}
    out: dict = {}
    field = None
    for row in rows[1:]:
        if row[idx["ATTRLABL"]]:
            field = str(row[idx["ATTRLABL"]]).strip()
            out[field] = {
                "definition": _clean(row[idx["ATTRDEF"]]),
                "unit": _clean(row[idx["ATTRUNIT"]]), "codes": {},
            }
        value, text = row[idx["EDOMV"]], row[idx["EDOMVD"]]
        if field and value is not None and text:
            out[field]["codes"][_code(value)] = _clean(text)
    return out


# --- Doc helpers --------------------------------------------------------
def _doc_sql_rows(con, sql: str) -> list:
    """Run a published query on the local copy of the catalog. The docs
    print the rows as the result of that query."""
    return con.execute(sql.replace(PUBLIC_BASE, stac_lib.CATALOG.as_posix())).fetchall()


def _md_table(header: list, rows: list, align: str | None = None) -> str:
    """A markdown table. `align` holds one character for each column:
    "l" for left or "r" for right."""
    align = align or "l" * len(header)
    rule = "|" + "|".join("---:" if a == "r" else "---" for a in align) + "|"
    lines = ["| " + " | ".join(str(h) for h in header) + " |", rule]
    lines += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return "\n".join(lines)


def _count(n: int, noun: str) -> str:
    """"1 row" or "2 rows", with a thousands separator."""
    return f"{n:,} {noun}" + ("" if n == 1 else "s")


def _code(value) -> str:
    """A code value as the data dictionary writes it: 1.0 becomes "1"."""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _join_words(items: list) -> str:
    """"a", "a and b" or "a, b and c"."""
    items = [str(i) for i in items]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def _refresh_collection_json(collection_id: str, text: dict, extra_fields: dict | None = None) -> None:
    """Write the generated text and the metadata.yaml facts into an
    existing collection.json. The data fields stay as they are: sizes,
    checksums, row counts, extent and `updated`.

    `text` has the shape that the `_<collection>_text` functions return.
    The asset and link order is the order that
    ``lib.stac.write_collection`` gives a full build.
    """
    meta = meta_lib.load_metadata(SUB_CATALOG, collection_id)
    path = stac_lib.CATALOG / SUB_CATALOG / collection_id / "collection.json"
    doc = json.loads(path.read_text())

    doc["description"] = text["description"]
    doc["license"] = meta["license"]
    doc["attribution"] = meta["attribution"]
    doc["providers"] = [*meta["providers"], HOST_PROVIDER]
    doc["table:columns"] = text["columns"]
    if "partition_keys" in text:
        doc["partition:keys"] = text["partition_keys"]
    doc.update(extra_fields or {})

    asset_text = dict(text["assets"])
    for style in text.get("styles", []):
        asset_text["style-" + Path(style["file"]).stem] = {
            "title": style["title"], "description": style["description"],
        }
    old = {k: a for k, a in doc["assets"].items() if not k.startswith("source-")}
    for key, fields in asset_text.items():
        old[key].update(fields)
    source_assets, source_links = stac_lib.source_asset_links(meta)
    first = [k for k in old if k in ("data", "pmtiles", "thumbnail") or k.startswith("style-")]
    doc["assets"] = {
        **{k: old[k] for k in first},
        **source_assets,
        **{k: a for k, a in old.items() if k not in first},
    }

    by_rel: dict = {}
    for link in doc["links"]:
        by_rel.setdefault(link["rel"], []).append(link)
    pmtiles_links = by_rel.get("pmtiles", [])
    for link in pmtiles_links:
        link["title"] = doc["assets"]["pmtiles"]["title"]
    doc["links"] = [
        *by_rel["root"], *by_rel["parent"], *by_rel["describedby"], *by_rel["agents"],
        {"rel": "via", "href": meta["source_page"], "type": "text/html",
         "title": f"{meta['source_name']} (original source)"},
        {"rel": "license", "href": meta["license_url"], "type": "text/html",
         "title": meta["license_title"]},
        *stac_lib.nav_contract_links(f"{SUB_CATALOG}/{collection_id}/collection.json"),
        *source_links, *meta.get("links", []), *pmtiles_links,
    ]
    path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")


# ======================================================================
# faf5_zones
# ======================================================================
def download_zones_geojson() -> Path:
    dest = STAGE / "faf5_zones_raw.geojson"
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    url = f"{REGIONS_SERVICE}/query?" + urlencode({
        "where": "1=1", "outFields": "*", "f": "geojson",
        "resultRecordCount": "2000",
    })
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(_fetch(url))
    return dest


def build_zone_table(decode: dict):
    import geopandas as gpd

    raw = gpd.read_file(download_zones_geojson())
    faf_zone = raw["FAF_Zone"].astype(str)
    gdf = gpd.GeoDataFrame(
        {
            "faf_zone": faf_zone,
            "faf_zone_name": faf_zone.map(decode["domestic_zone_long"]),
            "faf_zone_name_short": faf_zone.map(decode["domestic_zone_short"]),
            "cfs_area_name": raw["CFS17_NAME"],
            "sample_county_geoid": raw["GEOID"],
            "land_area_sqm": raw["ALAND"].astype("int64"),
            "water_area_sqm": raw["AWATER"].astype("int64"),
            "intptlat": raw["INTPTLAT"].astype(float),
            "intptlon": raw["INTPTLON"].astype(float),
        },
        geometry=raw.geometry.values, crs=raw.crs,
    )
    return gdf.sort_values("faf_zone").reset_index(drop=True)


def build_foreign_zone_table(decode: dict) -> pd.DataFrame:
    rows = sorted(decode["foreign_zone"].items())
    return pd.DataFrame(rows, columns=["faf_zone", "faf_zone_name"])


CFS_FAF_ZONE_XLSX_URL = "https://faf.ornl.gov/faf5/data/CFS%20area%20code%20-%20FAF5%20zone%20id.xlsx"
CENSUS_CFS_AREAS_XLSX_URL = (
    "https://www2.census.gov/programs-surveys/cfs/technical-documentation/"
    "geographies/list2022.xlsx"
)


def _load_cfs_zone_table(xlsx_path: Path) -> dict[str, str]:
    """``{"STFIPS-CFSMA": faf_zone}``, ORNL's own CFS-area-code-to-FAF5-
    zone-id key (linked directly from the live FAF5 page as "CFS area
    code - FAF5 zone id.xlsx"). `STFIPS` zero-padded to 2 digits,
    `CFSMA` the bare integer (99999 for "Remainder of <state>") -- the
    same key shape as `ST_MA` already carries in this workbook, verified
    identical to it for every one of its 132 rows.
    """
    import openpyxl

    wb = openpyxl.load_workbook(xlsx_path, read_only=True, data_only=True)
    rows = [r for r in wb["Sheet1"].iter_rows(values_only=True) if any(c is not None for c in r)]
    header, body = rows[0], rows[1:]
    idx = {name: i for i, name in enumerate(header)}
    return {
        f"{str(r[idx['STFIPS']]).zfill(2)}-{int(r[idx['CFSMA']])}": str(r[idx["FAF"]])
        for r in body
    }


def _load_census_cfs_areas(xlsx_path: Path) -> list[tuple[str, str, str, int | None]]:
    """``[(county_geoid, county_name, state_fips, cfs17_area_or_None), ...]``
    from the Census Bureau's own "CFSAreas" sheet (`list2022.xlsx`'s
    county-to-CFS-metro-area lookup table), one row per county or
    county-equivalent as the 2017 Commodity Flow Survey enumerates it --
    the legacy 8 Connecticut counties, not the 9 planning regions TIGER
    ships today (see faf5_zones/AGENTS.md's Connecticut quirk).
    """
    import openpyxl

    wb = openpyxl.load_workbook(xlsx_path, read_only=True, data_only=True)
    rows = [r for r in wb["CFSAreas"].iter_rows(values_only=True) if any(c is not None for c in r)]
    header, body = rows[0], rows[1:]
    idx = {name: i for i, name in enumerate(header)}
    out = []
    for r in body:
        st = str(r[idx["ST"]]).zfill(2)
        cnty = str(r[idx["CNTY"]]).zfill(3)
        area = r[idx["CFS17_AREA"]]
        out.append((f"{st}{cnty}", r[idx["CNTY_NAME"]], st, None if area is None else int(area)))
    return out


def build_official_crosswalk() -> dict[str, str]:
    """``{county_geoid: faf_zone}`` from two published tables.

    The Census Bureau county list (`CENSUS_CFS_AREAS_XLSX_URL`) gives
    the 2017 CFS area code of each county in column `CFS17_AREA`. The
    ORNL key (`CFS_FAF_ZONE_XLSX_URL`) gives the FAF5 zone of each area
    code.

    An Alaska row with no `CFS17_AREA` gets zone 020, because all Alaska
    rows of the ORNL key have zone 020. `crosswalk_report_extras`
    counts these rows.
    """
    zone_lookup = _load_cfs_zone_table(
        _download(CFS_FAF_ZONE_XLSX_URL, STAGE / "cfs_area_code_faf5_zone_id.xlsx")
    )
    census_rows = _load_census_cfs_areas(
        _download(CENSUS_CFS_AREAS_XLSX_URL, STAGE / "census_cfs_list2022.xlsx")
    )
    out: dict[str, str] = {}
    for geoid, _name, st, area in census_rows:
        if area is None:
            if st == "02":
                out[geoid] = "020"
            continue
        zone = zone_lookup.get(f"{st}-{area}")
        if zone:
            out[geoid] = zone
    return out


def build_county_crosswalk(zones_gdf) -> tuple[pd.DataFrame, dict]:
    """(crosswalk, report): one row for each TIGER/Line county that has
    a zone.

    The zone comes from `build_official_crosswalk` when that mapping has
    the county. If not, the zone is the zone polygon that covers the
    largest part of the county area. The function computes that polygon
    for each county and stores the covered percent as `coverage_pct`.
    The report counts the counties where the two methods agree and
    where they disagree.
    """
    import geopandas as gpd

    official = build_official_crosswalk()

    area_crs = "EPSG:6933"  # world equal-area (EASE-Grid 2.0)
    county_path = tiger_lib.cached_geometry_path("county")
    county = gpd.read_parquet(county_path, columns=["GEOID", "NAMELSAD", "geometry"])
    county = county.rename(columns={"GEOID": "county_geoid", "NAMELSAD": "county_name"})

    zones_a = zones_gdf[["faf_zone", "faf_zone_name", "geometry"]].to_crs(area_crs).copy()
    county_a = county.to_crs(area_crs).copy()
    zones_a["geometry"] = zones_a.buffer(0)
    county_a["geometry"] = county_a.buffer(0)

    overlay = gpd.overlay(county_a, zones_a, how="intersection", keep_geom_type=False)
    overlay["overlap_area"] = overlay.geometry.area
    idx = overlay.groupby("county_geoid")["overlap_area"].idxmax()
    best = overlay.loc[idx, ["county_geoid", "faf_zone", "overlap_area"]].copy()
    total_area = county_a.set_index("county_geoid").geometry.area.rename("county_area")
    best = best.merge(total_area, on="county_geoid", how="left")
    best["coverage_pct"] = (best["overlap_area"] / best["county_area"] * 100).round(1)
    best = best.rename(columns={"faf_zone": "faf_zone_spatial"}).drop(columns=["overlap_area", "county_area"])

    merged = county.merge(best, on="county_geoid", how="left")
    merged["faf_zone_official"] = merged["county_geoid"].map(official)
    has_official = merged["faf_zone_official"].notna()
    has_spatial = merged["faf_zone_spatial"].notna()
    agree_mask = has_official & has_spatial & (merged["faf_zone_official"] == merged["faf_zone_spatial"])
    disagree_mask = has_official & has_spatial & ~agree_mask

    merged["faf_zone"] = merged["faf_zone_official"].where(has_official, merged["faf_zone_spatial"])
    merged["crosswalk_source"] = None
    merged.loc[has_official, "crosswalk_source"] = "official"
    merged.loc[~has_official & has_spatial, "crosswalk_source"] = "spatial-fallback"
    zone_name_lookup = zones_gdf.set_index("faf_zone")["faf_zone_name"]
    merged["faf_zone_name"] = merged["faf_zone"].map(zone_name_lookup)

    keep = (has_official | has_spatial).to_numpy()
    crosswalk = merged.loc[keep, [
        "county_geoid", "county_name", "faf_zone", "faf_zone_name",
        "crosswalk_source", "coverage_pct",
    ]].sort_values("county_geoid").reset_index(drop=True)

    n_counties = len(county)
    matched = int(keep.sum())
    unmatched = sorted(merged.loc[~keep, "county_geoid"])
    unmatched_names = merged.set_index("county_geoid")["county_name"].to_dict()
    low_conf = crosswalk[crosswalk["coverage_pct"].notna() & (crosswalk["coverage_pct"] < 90)].sort_values("coverage_pct")
    report = {
        "n_counties": n_counties,
        "matched": matched,
        "unmatched_count": len(unmatched),
        "unmatched_examples": [
            f"{geoid} {unmatched_names.get(geoid, '')}".strip() for geoid in unmatched[:20]
        ],
        "official_count": int(has_official.sum()),
        "spatial_fallback_count": int(((~has_official) & has_spatial).sum()),
        "agree_count": int(agree_mask.sum()),
        "disagree_count": int(disagree_mask.sum()),
        "disagree_examples": merged.loc[disagree_mask, [
            "county_geoid", "county_name", "faf_zone_official", "faf_zone_spatial", "coverage_pct",
        ]].values.tolist()[:10],
        "low_confidence_count": int(len(low_conf)),
        "low_confidence_examples": low_conf.head(10)[
            ["county_geoid", "county_name", "faf_zone", "coverage_pct"]
        ].values.tolist(),
        "zones_used": int(crosswalk["faf_zone"].nunique()),
    }
    report.update(crosswalk_report_extras(set(crosswalk["county_geoid"])))
    return crosswalk, report


def crosswalk_report_extras(crosswalk_geoids: set) -> dict:
    """Two more entries for the crosswalk report.

    `unmatched_by_state` counts the TIGER/Line counties with no crosswalk
    row, by state FIPS code. `alaska_default_count` counts the crosswalk
    counties that get zone 020 because the county list gives no 2017
    area code.
    """
    import pyarrow.parquet as pq

    tiger = pq.read_table(
        tiger_lib.cached_geometry_path("county"), columns=["GEOID"],
    ).column("GEOID").to_pylist()
    unmatched: dict[str, int] = {}
    for geoid in tiger:
        if geoid not in crosswalk_geoids:
            unmatched[geoid[:2]] = unmatched.get(geoid[:2], 0) + 1
    census_rows = _load_census_cfs_areas(
        _download(CENSUS_CFS_AREAS_XLSX_URL, STAGE / "census_cfs_list2022.xlsx")
    )
    alaska = sum(
        1 for geoid, _name, st, area in census_rows
        if area is None and st == "02" and geoid in crosswalk_geoids
    )
    return {
        "unmatched_by_state": dict(sorted(unmatched.items())),
        "alaska_default_count": alaska,
    }


def _measure_zone_breaks(con) -> dict:
    """Measured break edges for the zones_flows_joined styles, from a
    DuckDB connection with a `z` view already registered (the joined
    copy's non-geometry columns)."""
    def quantile_edges(col: str, quantiles: tuple, colors: list, round_to: int = 0) -> tuple[list, list]:
        vals = con.execute(f"SELECT {col} FROM z WHERE {col} IS NOT NULL").df()[col]
        breaks = [round(vals.quantile(q), round_to) for q in quantiles]
        if round_to == 0:
            breaks = [int(b) for b in breaks]
        return [(None, colors[0])] + list(zip(breaks, colors[1:])), breaks

    value_edges, value_breaks = quantile_edges(
        "outbound_value_latest", (0.2, 0.4, 0.6, 0.8),
        ["#fde0ef", "#f1b6da", "#de77ae", "#c51b7d", "#8e0152"],
    )
    # The growth style uses quantile breaks and a sequential ramp. A
    # diverging ramp with its center at zero needs negative values.
    # `_zones_style_specs` states how many zones have one.
    growth_edges, growth_breaks = quantile_edges(
        "growth_pct_2050", (0.2, 0.4, 0.6, 0.8), GROWTH_SEQUENTIAL_COLORS,
    )

    commodity_codes = [
        r[0] for r in con.execute(
            "SELECT DISTINCT dominant_commodity_code FROM z "
            "WHERE dominant_commodity_code IS NOT NULL ORDER BY 1"
        ).fetchall()
    ]
    commodity_colors = [
        (code, COMMODITY_PALETTE[i % len(COMMODITY_PALETTE)])
        for i, code in enumerate(commodity_codes)
    ]

    log(ZONES_ID, f"measured breaks: outbound value={value_breaks} "
        f"growth (zero-anchored)={growth_breaks} "
        f"dominant commodities={commodity_codes}")
    return {
        "value_edges": value_edges,
        "growth_edges": growth_edges,
        "commodity_colors": commodity_colors,
    }


def _zones_style_docs(pmtiles_name: str, stats: dict) -> dict:
    fill = styles_lib.fill_layer
    source_id, layer = "zones", "zones"
    attribution = "FAF5 (BTS/FHWA/ORNL), public domain"
    portolan_collection = f"{SUB_CATALOG}/{ZONES_ID}"

    def doc(name, layers):
        return styles_lib.style_doc(
            pmtiles_name, name, layers, attribution, source_id=source_id,
            portolan_collection=portolan_collection,
        )

    value = doc("Outbound freight value", [
        fill(layer, source_id, layer,
             color=styles_lib.step("outbound_value_latest", stats["value_edges"][0][1], stats["value_edges"][1:])),
    ])
    growth = doc("Growth to 2050", [
        fill(layer, source_id, layer,
             color=styles_lib.step("growth_pct_2050", stats["growth_edges"][0][1], stats["growth_edges"][1:])),
    ])
    commodity = doc("Dominant outbound commodity", [
        fill(layer, source_id, layer,
             color=styles_lib.match("dominant_commodity_code", stats["commodity_colors"], fallback="#d9d9d9")),
    ])
    return {
        "outbound-value.json": value,
        "growth-2050.json": growth,
        "dominant-commodity.json": commodity,
    }


def _measure_zones(con, latest_year: int, report: dict) -> dict:
    """Measure the published faf5_zones files. The docs show these values.

    `con` is a DuckDB connection with the spatial extension loaded.
    """
    zones = f"read_parquet('{(ZONES_DIR / 'faf5_zones.parquet').as_posix()}')"
    joined = f"read_parquet('{(ZONES_DIR / 'faf5_zones_flows_joined.parquet').as_posix()}')"
    xwalk = f"read_parquet('{(ZONES_DIR / 'faf5_zones_county_crosswalk.parquet').as_posix()}')"
    foreign = f"read_parquet('{(ZONES_DIR / 'faf5_foreign_zones.parquet').as_posix()}')"

    (n_zones, zone_min, zone_max, n_small_area, n_point_inside, n_same_name) = con.execute(
        f"SELECT count(*), min(faf_zone), max(faf_zone), "
        f"count(*) FILTER (WHERE {ZONE_AREA_TEST}), "
        f"count(*) FILTER (WHERE {ZONE_POINT_TEST}), "
        f"count(*) FILTER (WHERE cfs_area_name = faf_zone_name) FROM {zones}"
    ).fetchone()
    n_sample_same_zone, n_sample_absent = con.execute(
        f"SELECT count(*) FILTER (WHERE c.faf_zone = z.faf_zone), "
        f"count(*) FILTER (WHERE c.county_geoid IS NULL) FROM {zones} z "
        f"LEFT JOIN {xwalk} c ON c.county_geoid = z.sample_county_geoid"
    ).fetchone()
    antimeridian = [r[0] for r in con.execute(
        f"SELECT faf_zone FROM {zones} WHERE bbox.xmin < -170 AND bbox.xmax > 170 ORDER BY 1"
    ).fetchall()]
    growth_min, growth_max, n_decline = con.execute(
        f"SELECT min(growth_pct_2050), max(growth_pct_2050), "
        f"count(*) FILTER (WHERE growth_pct_2050 < 0) FROM {joined}"
    ).fetchone()
    source_counts = dict(con.execute(
        f"SELECT crosswalk_source, count(*) FROM {xwalk} GROUP BY 1"
    ).fetchall())
    low = con.execute(
        f"SELECT crosswalk_source, substr(county_geoid, 1, 2), count(*) FROM {xwalk} "
        f"WHERE coverage_pct < 90 GROUP BY 1, 2 ORDER BY 1, 2"
    ).fetchall()
    lowest = con.execute(
        f"SELECT county_geoid, county_name, coverage_pct FROM {xwalk} ORDER BY coverage_pct LIMIT 1"
    ).fetchone()
    fallback_states = [r[0] for r in con.execute(
        f"SELECT DISTINCT substr(county_geoid, 1, 2) FROM {xwalk} "
        f"WHERE crosswalk_source = 'spatial-fallback' ORDER BY 1"
    ).fetchall()]
    foreign_rows = con.execute(f"SELECT faf_zone, faf_zone_name FROM {foreign} ORDER BY 1").fetchall()
    n_foreign_polygons = con.execute(
        f"SELECT count(*) FROM {zones} WHERE faf_zone IN (SELECT faf_zone FROM {foreign})"
    ).fetchone()[0]
    bbox = con.execute(
        f"SELECT min(bbox.xmin), min(bbox.ymin), max(bbox.xmax), max(bbox.ymax) FROM {zones}"
    ).fetchone()
    return {
        "row_count": n_zones, "latest_year": latest_year, "report": report,
        "zone_min": zone_min, "zone_max": zone_max,
        "n_small_area": n_small_area, "n_point_inside": n_point_inside,
        "n_same_name": n_same_name,
        "n_sample_same_zone": n_sample_same_zone, "n_sample_absent": n_sample_absent,
        "antimeridian": antimeridian,
        "growth_min": growth_min, "growth_max": growth_max, "n_decline": n_decline,
        "n_official": source_counts.get("official", 0),
        "n_fallback": source_counts.get("spatial-fallback", 0),
        "n_crosswalk": sum(source_counts.values()),
        "low": low, "n_low": sum(r[2] for r in low), "lowest": lowest,
        "fallback_states": fallback_states,
        "foreign_rows": foreign_rows, "n_foreign_polygons": n_foreign_polygons,
        "bbox": list(bbox),
    }


# SQL tests on the faf5_zones table. The measure function and the claim
# checks in the README use the same text.
ZONE_AREA_TEST = (
    "land_area_sqm + water_area_sqm < 0.5 * "
    "ST_Area(ST_Transform(geometry, 'EPSG:4326', 'EPSG:6933', always_xy := true))"
)
ZONE_POINT_TEST = "ST_Contains(geometry, ST_Point(intptlon, intptlat))"

# State FIPS codes of the areas that have counties in TIGER/Line and no
# FAF5 zone. The docs show a name only for a code that the build measures.
TERRITORY_NAMES = {
    "60": "American Samoa", "66": "Guam", "69": "the Northern Mariana Islands",
    "72": "Puerto Rico", "78": "the US Virgin Islands",
}

CROSSWALK_SECTION = 'README section "Zone-to-county crosswalk"'


def _crosswalk_counts(m: dict) -> str:
    """The one-line count statement that each crosswalk description uses."""
    return (
        f"{m['n_official']:,} rows from two published tables and "
        f"{m['n_fallback']:,} rows from a spatial fallback"
    )


def _foreign_list(m: dict) -> str:
    return ", ".join(f"{code} {name}" for code, name in m["foreign_rows"])


def _zones_style_specs(m: dict) -> list:
    year = m["latest_year"]
    classes = "in five classes with breaks at the 20th, 40th, 60th and 80th percentiles"
    if m["n_decline"] == 0:
        growth_sign = "No zone has a negative value."
    else:
        growth_sign = f"{m['n_decline']} zones have a negative value."
    return [
        {"file": "outbound-value.json", "title": "Outbound freight value",
         "default": True, "description": (
             f"Fill from pale pink to dark magenta by `outbound_value_latest` "
             f"({year}), {classes}."
         )},
        {"file": "growth-2050.json", "title": "Growth to 2050",
         "default": False, "description": (
             f"Fill from plum to teal by `growth_pct_2050`, the percent change in "
             f"outbound value from {year} to {LATEST_FORECAST_YEAR}, {classes}. "
             f"The values run from {m['growth_min']:+.1f} to {m['growth_max']:+.1f}. "
             f"{growth_sign}"
         )},
        {"file": "dominant-commodity.json", "title": "Dominant outbound commodity",
         "default": False, "description": (
             f"One color for each `dominant_commodity_code`, the SCTG2 commodity "
             f"with the largest outbound value in {year}."
         )},
    ]


def _zones_columns(m: dict) -> list:
    n = m["row_count"]
    return [
        {"name": "faf_zone", "type": "string", "description": f"FAF5 domestic zone code, 3 characters ({m['zone_min']} to {m['zone_max']}). Primary key."},
        {"name": "faf_zone_name", "type": "string", "description": "Long description of the zone from the \"FAF Zone (Domestic)\" sheet of FAF5_metadata.xlsx."},
        {"name": "faf_zone_name_short", "type": "string", "description": "Short description from the same sheet."},
        {"name": "cfs_area_name", "type": "string", "description": f"NTAD `CFS17_NAME`. It equals faf_zone_name for {m['n_same_name']} of {n} zones."},
        {"name": "sample_county_geoid", "type": "string", "description": f"NTAD `GEOID`. It is one value for each zone, not the list of counties in the zone. The crosswalk asset has a county with this GEOID in this zone for {m['n_sample_same_zone']} of {n} zones and no row with this GEOID for {m['n_sample_absent']}."},
        {"name": "land_area_sqm", "type": "int64", "description": f"NTAD `ALAND`, square meters. It is not the land area of the zone: land_area_sqm + water_area_sqm is less than half of the polygon area for {m['n_small_area']} of {n} zones."},
        {"name": "water_area_sqm", "type": "int64", "description": "NTAD `AWATER`, square meters. The caution on land_area_sqm applies."},
        {"name": "intptlat", "type": "double", "description": f"NTAD `INTPTLAT`, decimal degrees. The point (intptlon, intptlat) is inside the zone polygon for {m['n_point_inside']} of {n} zones. The faf5_flows line assets use it as a line end."},
        {"name": "intptlon", "type": "double", "description": "NTAD `INTPTLON`, decimal degrees."},
        {"name": "geometry", "type": "geometry", "description": "Zone polygon, OGC:CRS84, from the NTAD feature service."},
        {"name": "bbox", "type": "struct", "description": "Derived. GeoParquet 1.1 bounding-box covering column."},
    ]


def _zones_joined_columns(m: dict) -> list:
    """Columns of faf5_zones_flows_joined.parquet, in file order."""
    year = m["latest_year"]
    scope = (
        "all faf5_flows rows with `dms_orig` equal to this zone: domestic, "
        "import and export rows together"
    )
    derived = [
        {"name": "outbound_value_latest", "type": "double", "description": f"Derived. Sum of `value` for {year} over {scope}. Million 2017-constant dollars."},
        {"name": "outbound_tons_latest", "type": "double", "description": f"Derived. Sum of `tons` for {year} over the same rows. Thousand tons."},
        {"name": "outbound_value_2050", "type": "double", "description": f"Derived. Sum of `value` for {LATEST_FORECAST_YEAR} over the same rows. Million 2017-constant dollars."},
        {"name": "dominant_commodity_code", "type": "string", "description": f"Derived. The `sctg2` code with the largest {year} `value` sum in those rows."},
        {"name": "dominant_commodity_name", "type": "string", "description": "Derived. The `sctg2_description` of that code."},
        {"name": "growth_pct_2050", "type": "double", "description": "Derived. Percent change from outbound_value_latest to outbound_value_2050, one decimal."},
    ]
    base = _zones_columns(m)
    return [c for c in base if c["name"] != "bbox"] + derived + [base[-1]]


def _zones_text(m: dict) -> dict:
    """All generated text of faf5_zones/collection.json."""
    r = m["report"]
    n = m["row_count"]
    year = m["latest_year"]
    description = meta_lib.render_description(
        meta_lib.load_metadata(SUB_CATALOG, ZONES_ID),
        f"The {n} domestic zones of the [Freight Analysis Framework, version 5]"
        f"({ORNL_HOME}) (FAF5), as polygons. Three more assets ship with them. "
        f"A county crosswalk gives a zone for {m['n_crosswalk']:,} of "
        f"{r['n_counties']:,} TIGER/Line counties ({_crosswalk_counts(m)}). A "
        f"table names the {len(m['foreign_rows'])} foreign zone codes, with no "
        f"geometry. A flows-joined copy of the polygons adds outbound value and "
        f"tons for {year}, outbound value for {LATEST_FORECAST_YEAR} and the "
        f"dominant commodity, which the map styles use. The [agent guide]"
        f"(AGENTS.md) has the join keys and the quirks."
    )
    assets = {
        "data": {
            "title": "FAF5 domestic zones, GeoParquet (polygons)",
            "description": (
                f"The {n} domestic zones: code, names and the NTAD attribute "
                "columns. The flow columns are on the data-flows-joined asset."
            ),
        },
        "pmtiles": {
            "title": "FAF5 zones (flows-joined), PMTiles (layer: zones)",
            "description": (
                "Vector tiles of the data-flows-joined asset. The three map "
                "styles read their properties from these tiles."
            ),
        },
        "thumbnail": {
            "description": "The zones in the default style, outbound freight value.",
        },
        "foreign-zones": {
            "title": "FAF5 foreign zone codes (no geometry)",
            "description": (
                f"The {len(m['foreign_rows'])} foreign zone codes in faf5_flows "
                f"`fr_orig` and `fr_dest`: {_foreign_list(m)}."
            ),
            "table:columns": [
                {"name": "faf_zone", "type": "string", "description": "FAF5 foreign zone code, 3 characters."},
                {"name": "faf_zone_name", "type": "string", "description": "Description from the \"FAF Zone (Foreign)\" sheet of FAF5_metadata.xlsx."},
            ],
        },
        "crosswalk": {
            "title": "County-to-zone crosswalk",
            "description": (
                f"One row for each TIGER/Line county that has a zone: "
                f"{_crosswalk_counts(m)}. The {CROSSWALK_SECTION} gives the method."
            ),
            "table:columns": [
                {"name": "county_geoid", "type": "string", "description": "TIGER/Line county GEOID, 5 characters. One row for each value."},
                {"name": "county_name", "type": "string", "description": "TIGER/Line `NAMELSAD`."},
                {"name": "faf_zone", "type": "string", "description": "The zone of this county. Joins to `faf_zone` on the zone assets."},
                {"name": "faf_zone_name", "type": "string", "description": "Long description of that zone."},
                {"name": "crosswalk_source", "type": "string", "description": f"Derived. \"official\": the zone comes from the two published tables. \"spatial-fallback\": the zone is the polygon that covers most of the county. The {CROSSWALK_SECTION} gives the method."},
                {"name": "coverage_pct", "type": "double", "description": "Derived. Percent of the county area inside the zone polygon that covers most of the county, from EPSG:6933 areas, one decimal."},
            ],
        },
        "data-flows-joined": {
            "title": "FAF5 zones with outbound flow totals (GeoParquet)",
            "description": (
                f"The same {n} polygons with six derived columns: outbound "
                f"value and tons for {year}, outbound value for "
                f"{LATEST_FORECAST_YEAR}, percent growth and the dominant "
                "commodity. The PMTiles and the map styles come from this file."
            ),
            "table:columns": _zones_joined_columns(m),
        },
    }
    return {
        "description": description, "columns": _zones_columns(m),
        "styles": _zones_style_specs(m), "assets": assets,
    }


def build_zones(decode: dict, flow_aggregates: pd.DataFrame, latest_year: int) -> dict:
    log(ZONES_ID, "building zone polygons")
    import duckdb

    zones = build_zone_table(decode)
    ZONES_DIR.mkdir(parents=True, exist_ok=True)

    unsorted = STAGE / "faf5_zones_unsorted.parquet"
    zones.to_parquet(unsorted)
    zones_parquet = STAGE / "faf5_zones.parquet"
    check = tiles_lib.gpio_sort(unsorted, zones_parquet)
    log(ZONES_ID, f"gpio check (zones): {check}")

    foreign = build_foreign_zone_table(decode)
    foreign_parquet = STAGE / "faf5_foreign_zones.parquet"
    foreign.to_parquet(foreign_parquet, index=False)
    log(ZONES_ID, f"{len(foreign)} foreign zone reference rows")

    crosswalk, crosswalk_report = build_county_crosswalk(zones)
    crosswalk_parquet = STAGE / "faf5_zones_county_crosswalk.parquet"
    crosswalk.to_parquet(crosswalk_parquet, index=False)
    log(ZONES_ID, f"county crosswalk: {crosswalk_report['matched']}/{crosswalk_report['n_counties']} "
        f"counties have a zone; {crosswalk_report['unmatched_count']} have none; "
        f"{crosswalk_report['low_confidence_count']} below 90% coverage")

    joined = zones.merge(flow_aggregates, on="faf_zone", how="left")
    joined_unsorted = STAGE / "faf5_zones_flows_joined_unsorted.parquet"
    joined.to_parquet(joined_unsorted)
    joined_parquet = STAGE / "faf5_zones_flows_joined.parquet"
    joined_check = tiles_lib.gpio_sort(joined_unsorted, joined_parquet)
    log(ZONES_ID, f"gpio check (flows-joined): {joined_check}")

    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    con.execute(f"CREATE VIEW z AS SELECT * FROM read_parquet('{joined_parquet.as_posix()}')")
    stats = _measure_zone_breaks(con)

    include_props = [
        "faf_zone", "faf_zone_name", "faf_zone_name_short",
        "outbound_value_latest", "outbound_tons_latest",
        "outbound_value_2050", "growth_pct_2050",
        "dominant_commodity_code", "dominant_commodity_name",
    ]
    pmtiles_path = ZONES_DIR / "faf5_zones.pmtiles"
    tile_stats = tiles_lib.tylertoo(
        joined_parquet, pmtiles_path, layer="zones",
        name="FAF5 zones (flows-joined)",
        description="FAF5 domestic zones with outbound-flow aggregates for styling",
        attribution="FAF5 (BTS/FHWA/ORNL), public domain",
        include=include_props,
        extra=["--no-collapse"],  # full-US polygon coverage, like economy/qcew_county
    )
    log(ZONES_ID, f"tylertoo: {tile_stats}")

    style_docs = _zones_style_docs(pmtiles_path.name, stats)
    styles_lib.write_style_files(ZONES_DIR, style_docs)

    import shutil
    shutil.copy2(zones_parquet, ZONES_DIR / zones_parquet.name)
    shutil.copy2(foreign_parquet, ZONES_DIR / foreign_parquet.name)
    shutil.copy2(crosswalk_parquet, ZONES_DIR / crosswalk_parquet.name)
    shutil.copy2(joined_parquet, ZONES_DIR / joined_parquet.name)
    data_path = ZONES_DIR / zones_parquet.name
    foreign_path = ZONES_DIR / foreign_parquet.name
    crosswalk_path = ZONES_DIR / crosswalk_parquet.name
    joined_path = ZONES_DIR / joined_parquet.name

    # The measure step reads the files that the copy step above put in
    # the collection directory.
    m = _measure_zones(con, latest_year, crosswalk_report)
    text = _zones_text(m)
    style_specs = text["styles"]

    default_spec = next(s for s in style_specs if s["default"])
    thumb_path = ZONES_DIR / "thumbnail.png"
    thumb_lib.render_thumbnail(ZONES_DIR / "styles" / default_spec["file"], joined_path, thumb_path)
    log(ZONES_ID, f"thumbnail rendered from {default_spec['file']}")

    row_count = len(zones)
    bbox = list(zones.total_bounds)

    def extra(key: str, path: Path, rows: int, geometry: str | None) -> dict:
        asset = stac_lib.data_asset(
            path, text["assets"][key]["title"], row_count=rows,
            primary_geometry=geometry, key=key,
            description=text["assets"][key]["description"],
        )[1]
        asset["table:columns"] = text["assets"][key]["table:columns"]
        return asset

    extra_assets = {
        "foreign-zones": extra("foreign-zones", foreign_path, len(foreign), None),
        "crosswalk": extra("crosswalk", crosswalk_path, len(crosswalk), None),
        "data-flows-joined": extra("data-flows-joined", joined_path, row_count, "geometry"),
    }

    stac_lib.write_collection(
        sub_catalog=SUB_CATALOG, collection_id=ZONES_ID,
        title="FAF5 zones",
        description=text["description"],
        keywords=["freight", "FAF5", "zones", "CFS areas", "transportation", "logistics", "crosswalk"],
        bbox=bbox,
        temporal=("2017-01-01T00:00:00Z", None),
        row_count=row_count,
        columns=text["columns"],
        data_path=data_path,
        data_title=text["assets"]["data"]["title"],
        data_description=text["assets"]["data"]["description"],
        pmtiles_path=pmtiles_path,
        pmtiles_title=text["assets"]["pmtiles"]["title"],
        pmtiles_description=text["assets"]["pmtiles"]["description"],
        thumbnail_description=text["assets"]["thumbnail"]["description"],
        styles=style_specs,
        extra_assets=extra_assets,
        extra_fields={
            "faf5:zones_crosswalk": crosswalk_report,
            "faf5:latest_year": latest_year,
        },
    )

    readme_lib.write_readme(SUB_CATALOG, ZONES_ID, _zones_readme_body(m))
    _write_zones_agents_md(m, con)
    con.close()
    log(ZONES_ID, "build complete: zones + crosswalk + foreign reference + flows-joined + 3 styles + docs")
    return {
        "zones_gdf": zones, "zones_path": data_path, "joined_path": joined_path,
        "crosswalk_report": crosswalk_report,
    }


def _zones_readme_body(m: dict) -> str:
    r = m["report"]
    n = m["row_count"]
    data_url = f"{PUBLIC_BASE}/{SUB_CATALOG}/{ZONES_ID}"
    crosswalk_url = f"{data_url}/faf5_zones_county_crosswalk.parquet"
    zones_url = f"{data_url}/faf5_zones.parquet"
    item_record = ITEM_RECORD.format(REGIONS_ITEM)

    matched_check = readme_lib.claim_check(
        "faf5-zones-crosswalk-matched",
        f"SELECT count(*) AS n FROM read_parquet('{crosswalk_url}') "
        f"HAVING n != {m['n_crosswalk']};",
    )
    source_check = readme_lib.claim_check(
        "faf5-zones-crosswalk-source-split",
        "SELECT crosswalk_source, count(*) AS n FROM "
        f"read_parquet('{crosswalk_url}') GROUP BY crosswalk_source "
        f"HAVING (crosswalk_source = 'official' AND n != {m['n_official']}) "
        f"OR (crosswalk_source = 'spatial-fallback' AND n != {m['n_fallback']});",
    )
    low_check = readme_lib.claim_check(
        "faf5-zones-crosswalk-low-coverage",
        f"SELECT count(*) AS n FROM read_parquet('{crosswalk_url}') "
        f"WHERE coverage_pct < 90 HAVING n != {m['n_low']};",
    )
    area_check = readme_lib.claim_check(
        "faf5-zones-area-and-point-columns",
        "INSTALL spatial; LOAD spatial; "
        f"SELECT count(*) FILTER (WHERE {ZONE_AREA_TEST}) AS small, "
        f"count(*) FILTER (WHERE {ZONE_POINT_TEST}) AS inside "
        f"FROM read_parquet('{zones_url}') "
        f"HAVING small != {m['n_small_area']} OR inside != {m['n_point_inside']};",
    )

    fallback_where = (
        f"All {m['n_fallback']} have state FIPS code {_join_words(m['fallback_states'])}."
        if m["n_fallback"] else ""
    )
    alaska = (
        f" For {_count(r['alaska_default_count'], 'Alaska row')} the county "
        "list gives no 2017 area code. The builder gives zone 020 and the "
        "`official` label."
        if r.get("alaska_default_count") else ""
    )
    low_parts = _join_words([
        f"{_count(count, 'row')} with `{source}` and state FIPS code {state}"
        for source, state, count in m["low"]
    ])
    lowest_geoid, lowest_name, lowest_pct = m["lowest"]
    unmatched_parts = _join_words([
        f"{count} in {TERRITORY_NAMES.get(state, 'state FIPS ' + state)}"
        for state, count in sorted(r.get("unmatched_by_state", {}).items())
    ])
    unmatched_where = f": {unmatched_parts}" if unmatched_parts else ""
    if m["n_foreign_polygons"] == 0:
        foreign_geometry = (
            "The NTAD Regions layer has no polygon for these codes, so the "
            "`foreign-zones` asset is a table with no geometry."
        )
    else:
        foreign_geometry = "The `foreign-zones` asset is a table with no geometry."
    antimeridian = (
        f" Zone {_join_words(m['antimeridian'])} has vertices on both sides of the "
        "antimeridian, so the box covers almost all longitudes."
        if m["antimeridian"] else ""
    )
    bbox = m["bbox"]

    return f"""
The {n} domestic zones of the [Freight Analysis Framework, version
5]({ORNL_HOME}) (FAF5), with a county crosswalk, a table of the foreign
zone codes and a copy that adds outbound flow totals. The [NTAD item
record]({item_record}) for the layer states: "The 2017 Commodity Flow
Survey (CFS) contains 132 zones for U.S. domestic regions, which are
directly carried over to the geography definitions for the FAF
(Version 5) Regions." `faf_zone` is the join key for `faf5_flows`. The
`faf5_network` guide gives the join for that collection. The [agent
guide](AGENTS.md) has the keys, the quirks and tested queries.

## Zone-to-county crosswalk

The `crosswalk` asset gives one zone for each of {m['n_crosswalk']:,}
TIGER/Line counties. `crosswalk_source` tells how the builder found the
zone.

- `official`, {m['n_official']:,} rows. The builder joins two published
  tables. The Census Bureau [county list]({CENSUS_CFS_AREAS_XLSX_URL})
  (sheet `CFSAreas`, column `CFS17_AREA`) gives the 2017 CFS area code
  of each county. The ORNL [CFS area to FAF5 zone
  key]({CFS_FAF_ZONE_XLSX_URL}) gives the zone of each area code.{alaska}
- `spatial-fallback`, {m['n_fallback']:,} rows. The county list has no
  row for the county. The builder takes the zone polygon that covers
  the largest part of the county area. {fallback_where} No published
  table supports these rows.

`coverage_pct` is the percent of the county area inside that polygon.
During the build, the builder also found the largest-overlap polygon
for each `official` row. It was the same zone for {r['agree_count']:,}
rows and a different zone for {r['disagree_count']:,}. {m['n_low']}
rows have a `coverage_pct` below 90: {low_parts}. The lowest is
{lowest_pct}% ({lowest_name}, {lowest_geoid}). For an `official` row
the value is a check only, because the zone comes from the tables.

{r['unmatched_count']} of the {r['n_counties']:,} TIGER/Line counties
have no row{unmatched_where}. They have no row in the county list and
overlap no zone polygon.
{matched_check}
{source_check}
{low_check}

## Foreign zones

`faf5_flows` uses {len(m['foreign_rows'])} foreign zone codes in
`fr_orig` and `fr_dest`: {_foreign_list(m)}. {foreign_geometry}

## Quick Start

```sql
INSTALL spatial; LOAD spatial;
SELECT faf_zone, faf_zone_name, outbound_value_latest, growth_pct_2050
FROM read_parquet('{data_url}/faf5_zones_flows_joined.parquet')
ORDER BY outbound_value_latest DESC LIMIT 10;
```

## Suggested uses

- Draw `faf5_flows` origins and destinations on a map: join `dms_orig`
  or `dms_dest` to `faf_zone`.
- Sum county data to zones with the `crosswalk` asset. In this catalog,
  `economy/qcew_county` has a `geoid` column that its schema joins to
  the TIGER/Line county GEOID.

## Limitations

- The flow columns on the flows-joined asset are FAF5 estimates. See
  `faf5_flows`.
- `land_area_sqm` and `water_area_sqm` are not zone areas. Their sum is
  less than half of the polygon area for {m['n_small_area']} of {n}
  zones. Compute an area from `geometry`.
- (`intptlon`, `intptlat`) is inside the zone polygon for
  {m['n_point_inside']} of {n} zones.
- The collection bbox is [{bbox[0]:.4f}, {bbox[1]:.4f}, {bbox[2]:.4f},
  {bbox[3]:.4f}] (lon/lat).{antimeridian}
{area_check}
""".strip()


def _write_zones_agents_md(m: dict, con) -> None:
    r = m["report"]
    n = m["row_count"]
    year = m["latest_year"]
    data_url = f"{PUBLIC_BASE}/{SUB_CATALOG}/{ZONES_ID}"

    top_sql = (
        "INSTALL spatial; LOAD spatial;\n"
        "SELECT faf_zone, faf_zone_name, round(outbound_value_latest) AS value_m\n"
        f"FROM read_parquet('{data_url}/faf5_zones_flows_joined.parquet')\n"
        "ORDER BY outbound_value_latest DESC LIMIT 5;"
    )
    top_table = _md_table(
        ["faf_zone", "faf_zone_name", "value_m"],
        [(z, name, f"{v:,.0f}") for z, name, v in _doc_sql_rows(con, top_sql)], "llr",
    )
    example_zone = con.execute(
        f"SELECT faf_zone FROM read_parquet('{(ZONES_DIR / 'faf5_zones_county_crosswalk.parquet').as_posix()}') "
        "GROUP BY 1 ORDER BY count(*) DESC, 1 LIMIT 1"
    ).fetchone()[0]
    county_sql = (
        "SELECT county_geoid, county_name, crosswalk_source, coverage_pct\n"
        f"FROM read_parquet('{data_url}/faf5_zones_county_crosswalk.parquet')\n"
        f"WHERE faf_zone = '{example_zone}'\n"
        "ORDER BY county_geoid LIMIT 5;"
    )
    join_sql = (
        "INSTALL spatial; LOAD spatial;\n"
        "SELECT c.county_geoid, c.faf_zone, z.outbound_value_latest\n"
        f"FROM read_parquet('{data_url}/faf5_zones_county_crosswalk.parquet') c\n"
        f"JOIN read_parquet('{data_url}/faf5_zones_flows_joined.parquet') z\n"
        "  ON c.faf_zone = z.faf_zone\n"
        "ORDER BY c.county_geoid LIMIT 10;"
    )
    derived = [c for c in _zones_joined_columns(m) if c["description"].startswith("Derived.") and c["name"] != "bbox"]
    derived_table = _md_table(
        ["Column", "Meaning"],
        [(f"`{c['name']}`", c["description"].removeprefix("Derived. ")) for c in derived],
    )

    text = f"""# Agent guide: FAF5 zones

| Asset | File |
|---|---|
| Zones (polygons) | `{data_url}/faf5_zones.parquet` |
| Zones with flow totals (polygons) | `{data_url}/faf5_zones_flows_joined.parquet` |
| County crosswalk (table) | `{data_url}/faf5_zones_county_crosswalk.parquet` |
| Foreign zone codes (table) | `{data_url}/faf5_foreign_zones.parquet` |

The polygon files are GeoParquet 1.1 in OGC:CRS84.

## Keys

| Column | Use |
|---|---|
| `faf_zone` | Zone code, 3 characters. Primary key of both polygon files. `faf5_flows.dms_orig` and `dms_dest` join to it. `faf5_network.faf_zone` names the same zones. See that guide for the join. |
| `county_geoid` (crosswalk) | TIGER/Line county GEOID. One row for each county, many counties for each zone. The README section "Zone-to-county crosswalk" gives the method: {_crosswalk_counts(m)}. |

## Derived columns on the flows-joined file

{derived_table}

## Quirks a query will hit

- The flow columns are on `faf5_zones_flows_joined.parquet` only.
  `faf5_zones.parquet` does not have them.
- The outbound totals include import and export rows. For an import,
  `dms_orig` is the zone where the goods enter the United States (see
  the `faf5_flows` guide).
- `crosswalk_source = 'spatial-fallback'` marks the {m['n_fallback']}
  rows with no published table behind them.
- {r['unmatched_count']} TIGER/Line counties have no crosswalk row. The
  README section "Zone-to-county crosswalk" lists them by area.
- `land_area_sqm` and `water_area_sqm` are not zone areas. The README
  section "Limitations" gives the measured counts.
- The foreign zone codes are not in the polygon files.

## Recipes

Top zones by outbound freight value, {year}, million 2017-constant
dollars:

```sql
{top_sql}
```

Result:

{top_table}

The counties of one zone:

```sql
{county_sql}
```

Outbound value of the zone of each county:

```sql
{join_sql}
```

## How the files are built

`tools/build_faf5.py` reads all {n} features from the NTAD Regions
feature service in one GeoJSON request. It takes the zone names from
the "FAF Zone (Domestic)" sheet of FAF5_metadata.xlsx. It makes the
crosswalk as the README section "Zone-to-county crosswalk" describes.
It joins the polygons to sums over the FAF5 regional database CSV for
the flows-joined file. `gpio sort hilbert --add-bbox
--geoparquet-version 1.1 --compression zstd` writes each polygon file.

## Related collections

- `transport/faf5_flows`: the flow table that uses these zone codes.
- `transport/faf5_network`: the highway network, with a `faf_zone`
  column.
- [us-census-tiger]({tiger_lib.tiger_base_url()}/catalog.json): the
  `county` layer that gives `county_geoid` and `county_name`.
"""
    (ZONES_DIR / "AGENTS.md").write_text(text.strip() + "\n")


# ======================================================================
# faf5_flows
# ======================================================================
def _faf5_partition_list_expr(base_url: str, years: list, filename: str) -> str:
    """The ``read_parquet(list_transform(...), hive_partitioning = true)``
    expression of ``lib.readme.partition_list_expr``, for a list of years.

    The FAF5 years are not consecutive, and ``generate_series`` gives a
    year with no file. This function writes the years as a list.
    """
    years_literal = "[" + ", ".join(str(y) for y in years) + "]"
    return (
        f"read_parquet(list_transform({years_literal}, "
        f"lambda y: '{base_url}' || '/year=' || y || '/{filename}'), hive_partitioning = true)"
    )


def _faf5_partition_glob_query(
    base_url: str, years: list, filename: str, *,
    select: str = "year, count(*) AS rows", group_by: str = "year ORDER BY year",
) -> str:
    """The query of ``lib.readme.partition_glob_query``, for a list of
    years."""
    years_literal = "[" + ", ".join(str(y) for y in years) + "]"
    return (
        f"SELECT {select}\n"
        "FROM read_parquet(\n"
        "  list_transform(\n"
        f"    {years_literal},\n"
        f"    lambda y: '{base_url}' || '/year=' || y || '/{filename}'\n"
        "  ),\n"
        "  hive_partitioning = true\n"
        ")\n"
        f"GROUP BY {group_by};"
    )


def load_flows_duckdb(csv_path: Path):
    import duckdb

    con = duckdb.connect()
    zone_cols = {"fr_orig": "VARCHAR", "dms_orig": "VARCHAR", "dms_dest": "VARCHAR", "fr_dest": "VARCHAR"}
    code_cols = {
        "sctg2": "VARCHAR", "fr_inmode": "INTEGER", "dms_mode": "INTEGER",
        "fr_outmode": "INTEGER", "trade_type": "INTEGER", "dist_band": "INTEGER",
    }
    types = {**zone_cols, **code_cols}
    type_map = "{" + ", ".join(f"'{k}': '{v}'" for k, v in types.items()) + "}"
    con.execute(
        f"CREATE TABLE raw AS SELECT * FROM read_csv("
        f"'{csv_path.as_posix()}', header=true, types={type_map})"
    )
    n = con.execute("SELECT count(*) FROM raw").fetchone()[0]
    log(FLOWS_ID, f"loaded {n} rows from {csv_path.name} into DuckDB")
    return con


def compute_zone_flow_aggregates(con, decode: dict, latest_year: int, forecast_year: int) -> pd.DataFrame:
    """One row per domestic zone (`dms_orig`): outbound value/tons for
    `latest_year`, the `forecast_year` forecast, derived percent growth,
    and the dominant outbound SCTG2 commodity by value. See faf5_zones'
    own README for the "outbound = everything with dms_orig here"
    convention this implements."""
    outbound_latest = con.execute(
        f'SELECT dms_orig AS faf_zone, sum("value_{latest_year}") AS outbound_value_latest, '
        f'sum("tons_{latest_year}") AS outbound_tons_latest FROM raw GROUP BY 1'
    ).df()
    outbound_forecast = con.execute(
        f'SELECT dms_orig AS faf_zone, sum("value_{forecast_year}") AS outbound_value_2050 '
        f'FROM raw GROUP BY 1'
    ).df()
    by_commodity = con.execute(
        f'SELECT dms_orig AS faf_zone, sctg2, sum("value_{latest_year}") AS v '
        f'FROM raw GROUP BY 1, 2'
    ).df()
    by_commodity["rank"] = by_commodity.groupby("faf_zone")["v"].rank(method="first", ascending=False)
    dominant = by_commodity[by_commodity["rank"] == 1][["faf_zone", "sctg2"]].rename(
        columns={"sctg2": "dominant_commodity_code"}
    )
    dominant["dominant_commodity_name"] = dominant["dominant_commodity_code"].map(decode["sctg2"])

    out = outbound_latest.merge(outbound_forecast, on="faf_zone", how="outer")
    out = out.merge(dominant, on="faf_zone", how="left")
    out["growth_pct_2050"] = (
        (out["outbound_value_2050"] - out["outbound_value_latest"]) / out["outbound_value_latest"] * 100
    ).round(1)
    return out


def write_flow_partitions(con, decode: dict) -> list[dict]:
    partitions = []
    for year in ALL_YEARS:
        current_value_expr = f'"current_value_{year}"' if year in CURRENT_VALUE_YEARS else "CAST(NULL AS DOUBLE)"
        sql = f'''
            SELECT dms_orig, dms_dest, fr_orig, fr_dest,
                   sctg2, fr_inmode, dms_mode, fr_outmode, trade_type, dist_band,
                   {year} AS year,
                   "tons_{year}" AS tons, "value_{year}" AS value,
                   {current_value_expr} AS current_value,
                   "tmiles_{year}" AS tmiles
            FROM raw
        '''
        df = con.execute(sql).df()
        for col in ("fr_orig", "fr_dest"):
            df[col] = df[col].replace({"": None})
        df["sctg2_description"] = df["sctg2"].map(decode["sctg2"])
        df["dms_mode_description"] = df["dms_mode"].map(decode["mode"])
        df["fr_inmode_description"] = df["fr_inmode"].map(decode["mode"])
        df["fr_outmode_description"] = df["fr_outmode"].map(decode["mode"])
        df["trade_type_description"] = df["trade_type"].map(decode["trade_type"])
        df["dist_band_description"] = df["dist_band"].map(decode["dist_band"])
        df = df[FLOWS_COLUMN_ORDER]

        part_dir = FLOWS_DIR / f"year={year}"
        part_dir.mkdir(parents=True, exist_ok=True)
        out = part_dir / f"{FLOWS_ID}.parquet"
        con.register("part_df", df)
        con.execute(
            f"COPY (SELECT * FROM part_df ORDER BY dms_orig, dms_dest, sctg2, dms_mode) "
            f"TO '{out.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD, ROW_GROUP_SIZE 100000)"
        )
        con.unregister("part_df")
        row_count = len(df)
        size = out.stat().st_size
        partitions.append({"year": year, "path": out, "row_count": row_count, "size": size})
        log(FLOWS_ID, f"wrote year={year} partition: {row_count} rows, {size / 1e6:.1f} MB")
    return partitions


def build_flow_lines(con, decode: dict, zones_gdf, year: int, *, limit: int | None, extra_where: str = ""):
    """Lines between zone points for `year`, for domestic flows
    (trade_type 1) between two different zones.

    The foreign zones have no point, so import and export rows have no
    line. A pair with the same origin and destination zone has no line.
    Each row is one zone pair with the mode of the largest value.
    """
    import geopandas as gpd
    from shapely.geometry import LineString

    where = "trade_type = 1 AND dms_orig != dms_dest"
    if extra_where:
        where += f" AND {extra_where}"
    sql = f'''
        WITH by_mode AS (
            SELECT dms_orig, dms_dest, dms_mode,
                   sum("value_{year}") AS mode_value, sum("tons_{year}") AS mode_tons
            FROM raw WHERE {where} GROUP BY 1, 2, 3
        ),
        totals AS (
            SELECT dms_orig, dms_dest, sum(mode_value) AS value, sum(mode_tons) AS tons
            FROM by_mode GROUP BY 1, 2
        ),
        ranked AS (
            SELECT *, row_number() OVER (
                PARTITION BY dms_orig, dms_dest ORDER BY mode_value DESC
            ) AS rn FROM by_mode
        )
        SELECT t.dms_orig, t.dms_dest, t.value, t.tons, r.dms_mode AS dominant_mode
        FROM totals t JOIN ranked r
          ON t.dms_orig = r.dms_orig AND t.dms_dest = r.dms_dest AND r.rn = 1
        WHERE t.value > 0
        ORDER BY t.value DESC
        {f"LIMIT {limit}" if limit else ""}
    '''
    df = con.execute(sql).df()
    points = zones_gdf.set_index("faf_zone")[["intptlat", "intptlon"]]

    def make_line(row):
        try:
            o = points.loc[row["dms_orig"]]
            d = points.loc[row["dms_dest"]]
        except KeyError:
            return None
        return LineString([(o["intptlon"], o["intptlat"]), (d["intptlon"], d["intptlat"])])

    df["geometry"] = df.apply(make_line, axis=1)
    df = df[df["geometry"].notna()].copy()
    df["dominant_mode_description"] = df["dominant_mode"].map(decode["mode"])
    df["orig_zone_name"] = df["dms_orig"].map(decode["domestic_zone_long"])
    df["dest_zone_name"] = df["dms_dest"].map(decode["domestic_zone_long"])
    df["year"] = year
    gdf = gpd.GeoDataFrame(df, geometry="geometry", crs="EPSG:4326")
    return gdf


def _flows_style_docs(top_flows_pmtiles: str, pipeline_pmtiles: str, mode_codes) -> dict:
    source_id, layer = "top_flows", "top_flows"
    attribution = "FAF5 (BTS/FHWA/ORNL), public domain"
    portolan_collection = f"{SUB_CATALOG}/{FLOWS_ID}"
    width = ["interpolate", ["linear"], ["get", "value"], 0, 0.4, 1000, 1.5, 20000, 4, 100000, 10]

    top_flows = styles_lib.style_doc(
        top_flows_pmtiles, "Top flows by mode", [
            line_layer(layer, source_id, layer,
                       # The legend lists only the modes in the tiled file.
                       color=styles_lib.match(
                           "dominant_mode",
                           [(c, col) for c, col in MODE_COLORS if c in set(mode_codes)],
                           fallback="#9aa0a6",
                       ),
                       width=width),
        ], attribution, source_id=source_id, portolan_collection=portolan_collection,
    )

    pipe_source_id, pipe_layer = "pipeline_crude", "pipeline_crude"
    pipe_width = ["interpolate", ["linear"], ["get", "value"], 0, 0.5, 200, 2, 2000, 6]
    pipeline = styles_lib.style_doc(
        pipeline_pmtiles, "Crude petroleum by pipeline", [
            line_layer(pipe_layer, pipe_source_id, pipe_layer, color="#8e0b3d", width=pipe_width),
        ], attribution, source_id=pipe_source_id, portolan_collection=portolan_collection,
    )
    return {"top-flows.json": top_flows, "pipeline-crude.json": pipeline}


def _year_span(years: list) -> str:
    """"2018 to 2024" for a run of consecutive years, or a word list."""
    years = sorted(years)
    if len(years) > 2 and years[-1] - years[0] == len(years) - 1:
        return f"{years[0]} to {years[-1]}"
    return _join_words(years)


def _years_text(years: list) -> str:
    """The year list of the flow table, with the forecast step measured
    from the list."""
    annual = [y for y in years if y <= LATEST_ANNUAL_YEAR]
    forecast = [y for y in years if y > LATEST_ANNUAL_YEAR]
    steps = {b - a for a, b in zip(forecast, forecast[1:])}
    if len(steps) == 1:
        return (
            f"{_year_span(annual)}, then {forecast[0]} to {forecast[-1]} in "
            f"{steps.pop()}-year steps"
        )
    return _join_words(years)


# Quotes from https://faf.ornl.gov/faf5/VersionDescription.aspx, one
# entry for each release label that `current_release()` returns. The
# docs show a quote only for the release that the collection holds.
VERSION_QUOTES = {
    "7.1": {
        "heading": "Version 5.7.1 (Aug 15, 2025)",
        "estimates": (
            "Revised version of the 2024 preliminary annual estimates and "
            "final annual estimates for 2018 through 2023."
        ),
        "gravel": (
            "Reassigns foreign flows of gravel (SCTG 12) from pipeline to "
            "Other/Unknown or Truck mode; previously, small amounts of "
            "foreign gravel flows appeared as pipeline shipments based on "
            "how they were originally coded in administrative records."
        ),
    },
}

# SQL filter of the crude petroleum pipeline line asset.
PIPELINE_FILTER = "sctg2 = '16' AND dms_mode = 6"


def _pair_counts_sql(source: str, extra_where: str, top_n: int) -> str:
    """Count the domestic zone pairs with a value above 0: all pairs,
    same-zone pairs, and same-zone pairs in the `top_n` largest."""
    where = "trade_type = 1" + (f" AND {extra_where}" if extra_where else "")
    return (
        "WITH pairs AS (SELECT dms_orig, dms_dest, sum(value) AS v "
        f"FROM {source} WHERE {where} GROUP BY 1, 2 HAVING sum(value) > 0), "
        "ranked AS (SELECT *, row_number() OVER (ORDER BY v DESC) AS rn FROM pairs) "
        "SELECT count(*) AS pairs, "
        "count(*) FILTER (WHERE dms_orig = dms_dest) AS same_zone, "
        f"count(*) FILTER (WHERE dms_orig = dms_dest AND rn <= {top_n}) AS same_zone_top "
        "FROM ranked"
    )


def _measure_flows(con) -> dict:
    """Measure the published faf5_flows files. The docs show these values."""
    import pyarrow.parquet as pq

    parts = sorted(
        (int(p.parent.name.split("=", 1)[1]), p)
        for p in FLOWS_DIR.glob(f"year=*/{FLOWS_ID}.parquet")
    )
    years = [y for y, _ in parts]
    files = "[" + ", ".join(f"'{p.as_posix()}'" for _, p in parts) + "]"
    all_parts = f"read_parquet({files}, hive_partitioning = true)"
    by_year = con.execute(
        f"SELECT year, count(*), count(current_value) FROM {all_parts} GROUP BY 1 ORDER BY 1"
    ).fetchall()
    latest_path = dict(parts)[LATEST_ANNUAL_YEAR]
    latest = f"read_parquet('{latest_path.as_posix()}')"
    top = f"read_parquet('{(FLOWS_DIR / 'faf5_top_flows.parquet').as_posix()}')"
    pipe = f"read_parquet('{(FLOWS_DIR / 'faf5_pipeline_crude.parquet').as_posix()}')"

    n_top, top_same_zone = con.execute(
        f"SELECT count(*), count(*) FILTER (WHERE dms_orig = dms_dest) FROM {top}"
    ).fetchone()
    top_year, n_line_years = con.execute(
        f"SELECT max(year), count(DISTINCT year) FROM "
        f"(SELECT year FROM {top} UNION ALL SELECT year FROM {pipe})"
    ).fetchone()
    n_pipe, pipe_same_zone = con.execute(
        f"SELECT count(*), count(*) FILTER (WHERE dms_orig = dms_dest) FROM {pipe}"
    ).fetchone()
    pipe_modes = [r[0] for r in con.execute(
        f"SELECT DISTINCT dominant_mode FROM {pipe} ORDER BY 1"
    ).fetchall()]
    pairs = con.execute(_pair_counts_sql(latest, "", n_top)).fetchone()
    pipe_pairs = con.execute(_pair_counts_sql(latest, PIPELINE_FILTER, n_top)).fetchone()
    (n_latest, n_value_zero, n_tons_zero, n_measure_null, n_sctg2, band_min, band_max) = con.execute(
        f"SELECT count(*), count(*) FILTER (WHERE value = 0), "
        f"count(*) FILTER (WHERE tons = 0), "
        f"count(*) FILTER (WHERE tons IS NULL OR value IS NULL OR tmiles IS NULL), "
        f"count(DISTINCT sctg2), min(dist_band), max(dist_band) FROM {latest}"
    ).fetchone()
    # A foreign column follows its trade type when the column is not NULL
    # on all rows of that type and NULL on all other rows.
    foreign = {}
    for column, trade_type in (("fr_orig", 2), ("fr_inmode", 2), ("fr_dest", 3), ("fr_outmode", 3)):
        foreign[column] = (trade_type, con.execute(
            f"SELECT count(*) FILTER (WHERE ({column} IS NOT NULL) != (trade_type = {trade_type})) "
            f"FROM {latest}"
        ).fetchone()[0] == 0)
    trade_rows = dict(con.execute(
        f"SELECT trade_type, count(*) FROM {latest} GROUP BY 1"
    ).fetchall())
    n_bad_zone = con.execute(
        f"SELECT count(*) FROM {latest} f WHERE "
        f"dms_orig NOT IN (SELECT faf_zone FROM read_parquet('{(ZONES_DIR / 'faf5_zones.parquet').as_posix()}')) "
        f"OR dms_dest NOT IN (SELECT faf_zone FROM read_parquet('{(ZONES_DIR / 'faf5_zones.parquet').as_posix()}'))"
    ).fetchone()[0]
    return {
        "years": years,
        "partitions": [{"year": y, "row_count": n, "path": dict(parts)[y]} for y, n, _ in by_year],
        "total_rows": sum(n for _, n, _ in by_year),
        "rows_each": sorted({n for _, n, _ in by_year}),
        "cv_full": [y for y, n, cv in by_year if cv == n],
        "cv_empty": [y for y, n, cv in by_year if cv == 0],
        "year_file_type": str(pq.read_schema(latest_path).field("year").type),
        "year_duckdb_type": con.execute(
            f"SELECT typeof(year) FROM read_parquet('{latest_path.as_posix()}', "
            "hive_partitioning = true) LIMIT 1"
        ).fetchone()[0],
        "line_year_type": str(pq.read_schema(FLOWS_DIR / "faf5_top_flows.parquet").field("year").type),
        "n_top": n_top, "top_same_zone": top_same_zone, "line_year": top_year,
        "n_line_years": n_line_years,
        "n_pipe": n_pipe, "pipe_same_zone": pipe_same_zone, "pipe_modes": pipe_modes,
        "n_pairs": pairs[0], "n_pairs_same_zone": pairs[1], "n_same_zone_in_top": pairs[2],
        "n_pipe_pairs": pipe_pairs[0], "n_pipe_pairs_same_zone": pipe_pairs[1],
        "n_latest": n_latest, "n_value_zero": n_value_zero, "n_tons_zero": n_tons_zero,
        "n_measure_null": n_measure_null, "n_sctg2": n_sctg2,
        "band_min": band_min, "band_max": band_max,
        "foreign": foreign, "trade_rows": trade_rows, "n_bad_zone": n_bad_zone,
    }


def _flows_columns(m: dict, dictionary: dict, decode: dict) -> list:
    year = LATEST_ANNUAL_YEAR

    def quote(field: str, lines: int = 1) -> str:
        return f'FAF5 data dictionary: "{" ".join(dictionary[field][:lines])}"'

    def foreign(column: str) -> str:
        trade_type, holds = m["foreign"][column]
        if not holds:
            return ""
        return (
            f" In the {year} partition it is not NULL on all rows with "
            f"trade_type {trade_type} and NULL on all other rows."
        )

    mode_codes = ", ".join(f"{k} {v}" for k, v in sorted(decode["mode"].items()))
    trade_codes = ", ".join(
        f"{k} {v.split(' (')[0]}" for k, v in sorted(decode["trade_type"].items())
    )
    band_codes = ", ".join(f'{k} "{v}"' for k, v in sorted(decode["dist_band"].items()))
    sheet = "sheet of FAF5_metadata.xlsx"
    current_value = quote("current_value") + "."
    if m["cv_full"] and m["cv_empty"]:
        current_value += (
            f" Not NULL on all rows of {_year_span(m['cv_full'])}. NULL on all "
            f"rows of {_join_words(m['cv_empty'])}."
        )
    descriptions = {
        "dms_orig": quote("dms_orig", 2) + " Joins to `faf_zone` in faf5_zones.",
        "dms_dest": quote("dms_dest", 2) + " Joins to `faf_zone` in faf5_zones.",
        "fr_orig": quote("fr_orig") + "." + foreign("fr_orig") + " The codes are in the foreign-zones asset of faf5_zones.",
        "fr_dest": quote("fr_dest") + "." + foreign("fr_dest"),
        "sctg2": quote("sctg2") + f". {m['n_sctg2']} codes in the {year} partition.",
        "sctg2_description": f'Derived. Text for sctg2 from the "Commodity (SCTG2)" {sheet}.',
        "dms_mode": quote("dms_mode") + f". Codes from the \"Mode\" {sheet}: {mode_codes}.",
        "dms_mode_description": f'Derived. Text for dms_mode from the "Mode" {sheet}.',
        "fr_inmode": quote("fr_inmode") + ". Same codes as dms_mode." + foreign("fr_inmode"),
        "fr_inmode_description": "Derived. Text for fr_inmode from the same sheet.",
        "fr_outmode": quote("fr_outmode") + ". Same codes as dms_mode." + foreign("fr_outmode"),
        "fr_outmode_description": "Derived. Text for fr_outmode from the same sheet.",
        "trade_type": quote("trade_type") + f". Codes: {trade_codes}.",
        "trade_type_description": f'Derived. Text for trade_type from the "Trade Type" {sheet}.',
        "dist_band": quote("dist_band") + f' Codes from the "Distance Band" {sheet}: {band_codes}.',
        "dist_band_description": "Derived. Text for dist_band from the same sheet.",
        "year": (
            f"Partition key, equal to the `year=` directory name. Each file "
            f"stores it as {m['year_file_type']}. DuckDB returns "
            f"{m['year_duckdb_type']} when `hive_partitioning` is on."
        ),
        "tons": quote("tons") + ".",
        "value": quote("value") + ".",
        "current_value": current_value,
        "tmiles": quote("tmiles") + ". " + f'"{dictionary["tmiles"][1].split(". ")[0]}."',
    }
    type_map = {name: "string" for name in FLOWS_COLUMN_ORDER}
    type_map.update({name: "int32" for name in ("dms_mode", "fr_inmode", "fr_outmode", "trade_type", "dist_band")})
    type_map.update({name: "double" for name in ("tons", "value", "current_value", "tmiles")})
    type_map["year"] = m["year_file_type"]
    return [
        {"name": name, "type": type_map[name], "description": descriptions[name]}
        for name in FLOWS_COLUMN_ORDER
    ]


def _flow_line_columns(m: dict, pipeline: bool) -> list:
    """Columns of the two line assets, in file order."""
    year = m["line_year"]
    rows = "the crude petroleum pipeline rows" if pipeline else "the domestic rows"
    mode = f"The `dms_mode` with the largest {year} value for the pair in {rows}."
    if pipeline and len(m["pipe_modes"]) == 1:
        mode += f" All rows hold {m['pipe_modes'][0]}."
    return [
        {"name": "dms_orig", "type": "string", "description": "Origin zone. Joins to `faf_zone` in faf5_zones."},
        {"name": "dms_dest", "type": "string", "description": "Destination zone." + (
            " It is not equal to dms_orig on any row."
            if m["top_same_zone"] == 0 and m["pipe_same_zone"] == 0 else "")},
        {"name": "value", "type": "double", "description": f"Derived. Sum of `value` over {rows} of the pair, {year}. Million 2017-constant dollars."},
        {"name": "tons", "type": "double", "description": "Derived. Sum of `tons` over the same rows. Thousand tons."},
        {"name": "dominant_mode", "type": "int32", "description": "Derived. " + mode},
        {"name": "geometry", "type": "geometry", "description": "Derived. LineString from the (intptlon, intptlat) point of the origin zone to that of the destination zone. It is not a route. OGC:CRS84."},
        {"name": "dominant_mode_description", "type": "string", "description": "Derived. Text for dominant_mode."},
        {"name": "orig_zone_name", "type": "string", "description": "Derived. `faf_zone_name` of dms_orig."},
        {"name": "dest_zone_name", "type": "string", "description": "Derived. `faf_zone_name` of dms_dest."},
        {"name": "year", "type": m["line_year_type"], "description": "Year of the flow rows." + (
            f" {year} on all rows." if m["n_line_years"] == 1 else "")},
        {"name": "bbox", "type": "struct", "description": "Derived. GeoParquet 1.1 bounding-box covering column."},
    ]


def _line_scope(m: dict, pipeline: bool) -> str:
    """One sentence that says which zone pairs a line asset holds."""
    year = m["line_year"]
    if pipeline:
        return (
            f"All {m['n_pipe']:,} pairs of different zones with a domestic "
            f"crude petroleum (`sctg2` 16) pipeline (`dms_mode` 6) value "
            f"above 0 in {year}. The {m['n_pipe_pairs_same_zone']} pairs "
            "with the same origin and destination zone have no line."
        )
    n_other = m["n_pairs"] - m["n_pairs_same_zone"]
    return (
        f"The {m['n_top']} pairs of different zones with the largest domestic "
        f"value in {year}, out of {n_other:,}. A pair with the same origin "
        f"and destination zone has no line: {m['n_same_zone_in_top']} of the "
        f"{m['n_top']} largest domestic pairs are such pairs."
    )


def _flows_text(m: dict, release: str, dictionary: dict, decode: dict) -> dict:
    """All generated text of faf5_flows/collection.json."""
    year = m["line_year"]
    n_years = len(m["years"])
    description = meta_lib.render_description(
        meta_lib.load_metadata(SUB_CATALOG, FLOWS_ID),
        f"The regional database of the [Freight Analysis Framework, version 5]"
        f"({ORNL_HOME}) (FAF5), release FAF5.{release}: {m['total_rows']:,} "
        f"rows of estimated freight tons, value and ton-miles between zones, "
        f"by SCTG2 commodity, mode, trade type and distance band. One Hive "
        f"`year=YYYY` partition for each of {n_years} years: "
        f"{_years_text(m['years'])}. Two GeoParquet line assets show the "
        f"{m['n_top']} largest domestic flows between different zones and the "
        f"crude petroleum pipeline flows of {year}. The [agent guide]"
        f"(AGENTS.md) has the query that reads all years, the keys and the "
        f"quirks."
    )
    styles = [
        {"file": "top-flows.json", "title": "Top flows by mode", "default": True,
         "description": (
             f"Lines between zone points for the {m['n_top']} pairs of "
             f"different zones with the largest domestic value in {year}. "
             "Color is the dominant mode. Width is the value."
         )},
        {"file": "pipeline-crude.json", "title": "Crude petroleum by pipeline", "default": False,
         "description": (
             f"Lines for the {m['n_pipe']:,} pairs of different zones with a "
             f"domestic crude petroleum pipeline value above 0 in {year}. "
             "Width is the value."
         )},
    ]
    all_years = "The agent guide has the query that reads all years."
    assets = {
        "data": {
            "title": f"FAF5 flows, year={LATEST_ANNUAL_YEAR} partition, Parquet (no geometry)",
            "description": (
                f"The partition of the latest annual year, {LATEST_ANNUAL_YEAR}. "
                f"The data-<year> assets list all {n_years} partitions. {all_years}"
            ),
        },
        "pmtiles": {
            "title": "FAF5 top flows, PMTiles (layer: top_flows)",
            "description": "Vector tiles of the data-top-flows asset, for the default style.",
        },
        "thumbnail": {
            "description": (
                f"The {m['n_top']} largest domestic flows between different "
                f"zones by value, {year}, colored by dominant mode."
            ),
        },
        "data-top-flows": {
            "title": f"Top {m['n_top']} flows between different zones, lines (GeoParquet)",
            "description": _line_scope(m, pipeline=False),
            "table:columns": _flow_line_columns(m, pipeline=False),
        },
        "data-pipeline-crude": {
            "title": "Crude petroleum by pipeline between different zones, lines (GeoParquet)",
            "description": _line_scope(m, pipeline=True),
            "table:columns": _flow_line_columns(m, pipeline=True),
        },
        "pmtiles-pipeline-crude": {
            "title": "FAF5 crude petroleum by pipeline, PMTiles (layer: pipeline_crude)",
            "description": "Vector tiles of the data-pipeline-crude asset, for the pipeline-crude style.",
        },
    }
    for part in m["partitions"]:
        assets[f"data-{part['year']}"] = {
            "title": f"FAF5 flows, year={part['year']} partition",
            "description": f"The flow rows of {part['year']}: {part['row_count']:,} rows.",
        }
    partition_keys = [{
        "name": "year", "type": m["year_file_type"],
        "description": f"Year of the flow estimate: {_years_text(m['years'])}.",
    }]
    return {
        "description": description, "columns": _flows_columns(m, dictionary, decode),
        "styles": styles, "assets": assets, "partition_keys": partition_keys,
    }


def build_flows(con, decode: dict, zones_gdf, release: str) -> dict:
    log(FLOWS_ID, "building year partitions")
    FLOWS_DIR.mkdir(parents=True, exist_ok=True)
    partitions = write_flow_partitions(con, decode)
    total_rows = sum(p["row_count"] for p in partitions)
    total_size = sum(p["size"] for p in partitions)

    log(FLOWS_ID, "building top-flows and crude-petroleum-pipeline line assets")
    top_flows = build_flow_lines(con, decode, zones_gdf, LATEST_ANNUAL_YEAR, limit=500)
    top_flows_unsorted = STAGE / "faf5_top_flows_unsorted.parquet"
    top_flows.to_parquet(top_flows_unsorted)
    top_flows_parquet = STAGE / "faf5_top_flows.parquet"
    check1 = tiles_lib.gpio_sort(top_flows_unsorted, top_flows_parquet)
    log(FLOWS_ID, f"gpio check (top-flows): {check1}")

    pipeline = build_flow_lines(
        con, decode, zones_gdf, LATEST_ANNUAL_YEAR, limit=None,
        extra_where="sctg2 = '16' AND dms_mode = 6",
    )
    pipeline_unsorted = STAGE / "faf5_pipeline_crude_unsorted.parquet"
    pipeline.to_parquet(pipeline_unsorted)
    pipeline_parquet = STAGE / "faf5_pipeline_crude.parquet"
    check2 = tiles_lib.gpio_sort(pipeline_unsorted, pipeline_parquet)
    log(FLOWS_ID, f"gpio check (pipeline-crude): {check2}")
    log(FLOWS_ID, f"{len(top_flows)} top-flow lines, {len(pipeline)} crude-petroleum-pipeline lines")

    top_pmtiles = FLOWS_DIR / "faf5_top_flows.pmtiles"
    tile_stats1 = tiles_lib.tylertoo(
        top_flows_parquet, top_pmtiles, layer="top_flows",
        name="FAF5 top flows by mode",
        description=f"Top 500 FAF5 domestic flows between different zones by value, {LATEST_ANNUAL_YEAR}",
        attribution="FAF5 (BTS/FHWA/ORNL), public domain",
        include=["dms_orig", "dms_dest", "orig_zone_name", "dest_zone_name",
                 "dominant_mode", "dominant_mode_description", "value", "tons", "year"],
    )
    log(FLOWS_ID, f"tylertoo (top-flows): {tile_stats1}")

    pipe_pmtiles = FLOWS_DIR / "faf5_pipeline_crude.pmtiles"
    tile_stats2 = tiles_lib.tylertoo(
        pipeline_parquet, pipe_pmtiles, layer="pipeline_crude",
        name="FAF5 crude petroleum by pipeline",
        description=f"FAF5 domestic crude petroleum (SCTG2 16) pipeline flows between different zones, {LATEST_ANNUAL_YEAR}",
        attribution="FAF5 (BTS/FHWA/ORNL), public domain",
        include=["dms_orig", "dms_dest", "orig_zone_name", "dest_zone_name", "value", "tons", "year"],
    )
    log(FLOWS_ID, f"tylertoo (pipeline-crude): {tile_stats2}")

    top_modes = pd.read_parquet(top_flows_parquet, columns=["dominant_mode"])
    style_docs = _flows_style_docs(
        top_pmtiles.name, pipe_pmtiles.name,
        sorted(int(m) for m in top_modes["dominant_mode"].dropna().unique()),
    )
    styles_lib.write_style_files(FLOWS_DIR, style_docs)

    import shutil
    latest_part = next(p for p in partitions if p["year"] == LATEST_ANNUAL_YEAR)
    shutil.copy2(top_flows_parquet, FLOWS_DIR / top_flows_parquet.name)
    shutil.copy2(pipeline_parquet, FLOWS_DIR / pipeline_parquet.name)

    # The measure step reads the partitions and the line files in the
    # collection directory.
    m = _measure_flows(con)
    text = _flows_text(m, release, load_flow_dictionary(_metadata_workbook()), decode)
    style_specs = text["styles"]

    default_spec = next(s for s in style_specs if s["default"])
    thumb_path = FLOWS_DIR / "thumbnail.png"
    thumb_lib.render_thumbnail(
        FLOWS_DIR / "styles" / default_spec["file"], FLOWS_DIR / top_flows_parquet.name, thumb_path,
    )
    log(FLOWS_ID, f"thumbnail rendered from {default_spec['file']}")

    extra_assets = _flows_partition_assets(partitions, text)
    for key, path, rows in (
        ("data-top-flows", FLOWS_DIR / top_flows_parquet.name, len(top_flows)),
        ("data-pipeline-crude", FLOWS_DIR / pipeline_parquet.name, len(pipeline)),
    ):
        asset = stac_lib.data_asset(
            path, text["assets"][key]["title"], row_count=rows,
            description=text["assets"][key]["description"],
        )[1]
        asset["table:columns"] = text["assets"][key]["table:columns"]
        extra_assets[key] = asset
    # write_collection registers one PMTiles asset. The pipeline style
    # reads a second PMTiles file, so this builder registers it here.
    # The "data" role puts the file in the Files table of the README.
    pipe_layers = tiles_lib.pmtiles_layers(pipe_pmtiles)
    extra_assets["pmtiles-pipeline-crude"] = {
        "href": f"./{pipe_pmtiles.name}",
        "type": "application/vnd.pmtiles",
        **text["assets"]["pmtiles-pipeline-crude"],
        "roles": ["visual", "data"],
        "file:size": pipe_pmtiles.stat().st_size,
        "file:checksum": checksum(pipe_pmtiles),
        "pmtiles:layers": list(pipe_layers),
    }

    stac_lib.write_collection(
        sub_catalog=SUB_CATALOG, collection_id=FLOWS_ID,
        title="FAF5 flows",
        description=text["description"],
        keywords=["freight", "FAF5", "commodity flows", "SCTG2", "mode", "transportation", "logistics", "forecast"],
        bbox=list(top_flows.total_bounds),
        temporal=(f"{ALL_YEARS[0]}-01-01T00:00:00Z", f"{ALL_YEARS[-1]}-12-31T00:00:00Z"),
        row_count=total_rows,
        columns=text["columns"],
        data_path=latest_part["path"],
        data_title=text["assets"]["data"]["title"],
        data_description=text["assets"]["data"]["description"],
        pmtiles_path=top_pmtiles,
        pmtiles_title=text["assets"]["pmtiles"]["title"],
        pmtiles_description=text["assets"]["pmtiles"]["description"],
        thumbnail_description=text["assets"]["thumbnail"]["description"],
        styles=style_specs,
        extra_assets=extra_assets,
        primary_geometry=None,
        partition={
            "scheme": "hive",
            "keys": text["partition_keys"],
            "glob": f"{S3_BASE}/{SUB_CATALOG}/{FLOWS_ID}/year=*/{FLOWS_ID}.parquet",
        },
        extra_fields={
            "faf5:release": release,
            "faf5:extracted": now_iso(),
            "faf5:first_year": ALL_YEARS[0],
            "faf5:latest_annual_year": LATEST_ANNUAL_YEAR,
            "faf5:latest_forecast_year": LATEST_FORECAST_YEAR,
        },
    )

    readme_lib.write_readme(SUB_CATALOG, FLOWS_ID, _flows_readme_body(m, release))
    _write_flows_agents_md(m, release, con)
    log(FLOWS_ID, f"build complete: {len(partitions)} year partitions ({total_rows} rows, "
        f"{total_size / 1e9:.2f} GB), 2 derived line assets, 2 styles, docs")
    return {
        "partitions": partitions, "total_rows": total_rows, "total_size": total_size,
        "top_flows_rows": len(top_flows), "pipeline_rows": len(pipeline),
    }


def _flows_partition_href(path: Path) -> str:
    return f"./{path.relative_to(FLOWS_DIR).as_posix()}"


def _flows_partition_assets(partitions: list[dict], text: dict) -> dict:
    """One `data-<year>` asset for each year, with the role
    `year-partition`, and the `data` asset.

    ``lib.stac.data_asset`` makes the href from the file name only. All
    partitions have the same file name, so this function sets each href
    to the path below the collection directory.
    """
    assets = {}
    for part in partitions:
        key = f"data-{part['year']}"
        _, asset = stac_lib.data_asset(
            part["path"], text["assets"][key]["title"],
            row_count=part["row_count"], primary_geometry=None, key=key,
            description=text["assets"][key]["description"],
        )
        asset["href"] = _flows_partition_href(part["path"])
        asset["roles"] = ["year-partition"]
        assets[key] = asset
    latest = next(p for p in partitions if p["year"] == LATEST_ANNUAL_YEAR)
    _, asset = stac_lib.data_asset(
        latest["path"], text["assets"]["data"]["title"],
        row_count=latest["row_count"], primary_geometry=None, key="data",
        description=text["assets"]["data"]["description"],
    )
    asset["href"] = _flows_partition_href(latest["path"])
    assets["data"] = asset
    return assets


def _rows_each(m: dict) -> str:
    rows = m["rows_each"]
    if len(rows) == 1:
        return f"Each partition has {rows[0]:,} rows."
    return f"A partition has between {rows[0]:,} and {rows[-1]:,} rows."


def _flows_readme_body(m: dict, release: str) -> str:
    base_url = f"{PUBLIC_BASE}/{SUB_CATALOG}/{FLOWS_ID}"
    part_url = f"{base_url}/year={LATEST_ANNUAL_YEAR}/{FLOWS_ID}.parquet"
    glob_query = _faf5_partition_glob_query(base_url, m["years"], f"{FLOWS_ID}.parquet")
    row_count_check = readme_lib.claim_check(
        "faf5-flows-row-count",
        f"WITH t AS (SELECT count(*) AS n FROM "
        f"{_faf5_partition_list_expr(base_url, m['years'], f'{FLOWS_ID}.parquet')})"
        f" SELECT n FROM t WHERE n != {m['total_rows']};",
    )
    line_check = readme_lib.claim_check(
        "faf5-flows-line-asset-rows",
        "SELECT * FROM (SELECT "
        f"(SELECT count(*) FROM read_parquet('{base_url}/faf5_top_flows.parquet')) AS top_rows, "
        f"(SELECT count(*) FROM read_parquet('{base_url}/faf5_top_flows.parquet') "
        "WHERE dms_orig = dms_dest) AS top_same_zone, "
        f"(SELECT count(*) FROM read_parquet('{base_url}/faf5_pipeline_crude.parquet')) AS pipe_rows, "
        f"(SELECT count(*) FROM read_parquet('{base_url}/faf5_pipeline_crude.parquet') "
        "WHERE dms_orig = dms_dest) AS pipe_same_zone) "
        f"WHERE top_rows != {m['n_top']} OR top_same_zone != {m['top_same_zone']} "
        f"OR pipe_rows != {m['n_pipe']} OR pipe_same_zone != {m['pipe_same_zone']};",
    )
    pair_check = readme_lib.claim_check(
        "faf5-flows-domestic-pairs",
        _pair_counts_sql(f"read_parquet('{part_url}')", "", m["n_top"])
        + f" HAVING pairs != {m['n_pairs']} OR same_zone != {m['n_pairs_same_zone']} "
        f"OR same_zone_top != {m['n_same_zone_in_top']};",
    )
    pipe_pair_check = readme_lib.claim_check(
        "faf5-flows-crude-pipeline-pairs",
        _pair_counts_sql(f"read_parquet('{part_url}')", PIPELINE_FILTER, m["n_top"])
        + f" HAVING pairs != {m['n_pipe_pairs']} OR same_zone != {m['n_pipe_pairs_same_zone']};",
    )
    version = VERSION_QUOTES.get(release)
    version_note = (
        f"\n- The [version history]({VERSION_PAGE}) describes this release under "
        f"\"{version['heading']}\": \"{version['estimates']}\""
        if version else ""
    )
    current_value = (
        f"\n- `current_value` is NULL on all rows of {_join_words(m['cv_empty'])}."
        if m["cv_empty"] else ""
    )
    return f"""
The regional database of the [Freight Analysis Framework, version
5]({ORNL_HOME}) (FAF5), release FAF5.{release}. The [program
page]({ORNL_HOME}) states that FAF5 "provides estimates for tonnage
(unit: thousand tons), value (unit: million dollars), and ton-miles
(unit: million ton-miles) by origin-destination pair of FAF regions,
commodity type, and mode". The table has {m['total_rows']:,} rows and
no geometry, in {len(m['years'])} Hive `year` partitions:
{_years_text(m['years'])}. {_rows_each(m)} The [agent guide](AGENTS.md)
has the keys, the quirks and tested queries.
{row_count_check}

## What a row is

One row gives the tons, value and ton-miles for one year and one
combination of the zone, [SCTG2]({SCTG_PAGE}) commodity, mode, trade
type and distance band columns.

## Line assets

Two GeoParquet files hold lines for the domestic flows (`trade_type`
1) of {m['line_year']}. Each line joins the (`intptlon`, `intptlat`)
points of two zones in `faf5_zones`. A line is not a route.

- `faf5_top_flows.parquet`. {_line_scope(m, pipeline=False)}
- `faf5_pipeline_crude.parquet`. {_line_scope(m, pipeline=True)}
{line_check}
{pair_check}
{pipe_pair_check}

## Quick Start

```sql
SELECT dms_orig, dms_dest, sctg2_description, dms_mode_description, value
FROM read_parquet('{part_url}')
ORDER BY value DESC LIMIT 10;
```

## All years in one query

HTTPS cannot expand a `year=*` path, so the query lists the files.

```sql
{glob_query}
```

## Suggested uses

{meta_lib.render_suggested_uses(meta_lib.load_metadata(SUB_CATALOG, FLOWS_ID))}
- Map a flow: join `dms_orig` or `dms_dest` to `faf_zone` in
  `faf5_zones`.
- Compare a commodity or a mode between {LATEST_ANNUAL_YEAR} and
  {LATEST_FORECAST_YEAR}.

## Limitations

- The values are estimates. The [program page]({ORNL_HOME}) states:
  "The FAF integrates data from a variety of sources. Starting with
  data from the Commodity Flow Survey (CFS) and international trade
  data from the Census Bureau, FAF incorporates data from agriculture,
  extraction, utility, construction, service, and other sectors."{version_note}
- A row has an origin zone and a destination zone. It has no route.
- On an import row, `dms_orig` is the zone where the goods enter the
  United States. On an export row, `dms_dest` is the zone where they
  leave. The Schema table quotes the definitions.{current_value}
""".strip()


def _write_flows_agents_md(m: dict, release: str, con) -> None:
    base_url = f"{PUBLIC_BASE}/{SUB_CATALOG}/{FLOWS_ID}"
    s3_base = f"{S3_BASE}/{SUB_CATALOG}/{FLOWS_ID}"
    part_url = f"{base_url}/year={LATEST_ANNUAL_YEAR}/{FLOWS_ID}.parquet"
    year = LATEST_ANNUAL_YEAR
    partition_expr = _faf5_partition_list_expr(base_url, m["years"], f"{FLOWS_ID}.parquet")

    all_years_sql = f"SELECT year, count(*) AS rows FROM {partition_expr} GROUP BY year ORDER BY year;"
    all_years = _doc_sql_rows(con, all_years_sql)
    counts = sorted({n for _, n in all_years})
    all_years_result = (
        f"{len(all_years)} rows, one for each year. `rows` is "
        + (f"{counts[0]:,} for each year." if len(counts) == 1
           else f"between {counts[0]:,} and {counts[-1]:,}.")
    )
    commodity_sql = (
        "SELECT sctg2, sctg2_description, round(sum(value)) AS value_m, round(sum(tons)) AS tons_k\n"
        f"FROM read_parquet('{part_url}')\n"
        "GROUP BY 1, 2 ORDER BY value_m DESC LIMIT 5;"
    )
    commodity_table = _md_table(
        ["sctg2", "sctg2_description", "value_m", "tons_k"],
        [(c, d, f"{v:,.0f}", f"{t:,.0f}") for c, d, v, t in _doc_sql_rows(con, commodity_sql)], "llrr",
    )
    mode_sql = (
        "SELECT dms_mode, dms_mode_description, round(sum(value)) AS value_m\n"
        f"FROM read_parquet('{part_url}')\n"
        "WHERE trade_type = 1\n"
        "GROUP BY 1, 2 ORDER BY value_m DESC;"
    )
    mode_table = _md_table(
        ["dms_mode", "dms_mode_description", "value_m"],
        [(c, d, f"{v:,.0f}") for c, d, v in _doc_sql_rows(con, mode_sql)], "llr",
    )
    growth_sql = (
        "SELECT year, round(sum(value)) AS value_m\n"
        "FROM read_parquet([\n"
        f"  '{base_url}/year={year}/{FLOWS_ID}.parquet',\n"
        f"  '{base_url}/year={LATEST_FORECAST_YEAR}/{FLOWS_ID}.parquet'\n"
        "], hive_partitioning = true)\n"
        "WHERE sctg2 = '16'\n"
        "GROUP BY 1 ORDER BY 1;"
    )
    growth_table = _md_table(
        ["year", "value_m"],
        [(y, f"{v:,.0f}") for y, v in _doc_sql_rows(con, growth_sql)], "lr",
    )
    top_sql = (
        "INSTALL spatial; LOAD spatial;\n"
        "SELECT orig_zone_name, dest_zone_name, dominant_mode_description, round(value) AS value_m\n"
        f"FROM read_parquet('{base_url}/faf5_top_flows.parquet')\n"
        "ORDER BY value DESC LIMIT 5;"
    )
    top_table = _md_table(
        ["orig_zone_name", "dest_zone_name", "dominant_mode_description", "value_m"],
        [(o, d, mode, f"{v:,.0f}") for o, d, mode, v in _doc_sql_rows(con, top_sql)], "lllr",
    )

    trade_rows = _join_words([
        f"{count:,} rows with `trade_type` {code}" for code, count in sorted(m["trade_rows"].items())
    ])
    zone_join = (
        f" All codes in the {year} partition are in `faf5_zones`."
        if m["n_bad_zone"] == 0 else ""
    )
    no_null = (
        " No row has a NULL `tons`, `value` or `tmiles`."
        if m["n_measure_null"] == 0 else ""
    )
    current_value = (
        f"\n- `current_value` is NULL on all rows of {_join_words(m['cv_empty'])}. "
        f"It is not NULL on all rows of {_year_span(m['cv_full'])}."
        if m["cv_empty"] and m["cv_full"] else ""
    )
    version = VERSION_QUOTES.get(release)
    gravel = (
        f"\n- The [version history]({VERSION_PAGE}) states for this release: "
        f"\"{version['gravel']}\""
        if version else ""
    )

    text = f"""# Agent guide: FAF5 flows

A Parquet table with no geometry, one file for each year:

`{base_url}/year=YYYY/{FLOWS_ID}.parquet`

The years are {_years_text(m['years'])}. {_rows_each(m)}

## Read all years

HTTPS cannot expand a `year=*` path, so the query lists the files:

```sql
{all_years_sql}
```

Result: {all_years_result}

On object storage the `partition:glob` pattern expands. This bucket
needs the Source Cooperative endpoint:

```sql
SET s3_endpoint = 'data.source.coop';
SET s3_url_style = 'path';
SELECT year, count(*) AS rows
FROM read_parquet('{s3_base}/year=*/{FLOWS_ID}.parquet')
GROUP BY year ORDER BY year;
```

## Keys

| Column | Use |
|---|---|
| `dms_orig`, `dms_dest` | Domestic zone codes. Join to `faf_zone` in `faf5_zones`.{zone_join} |
| `fr_orig`, `fr_dest` | Foreign zone codes. The `foreign-zones` asset of `faf5_zones` names them. It has no geometry. |
| `sctg2`, `dms_mode`, `trade_type`, `dist_band` | Codes. Each has a `_description` column with the text. |
| `year` | Partition key. Each file stores it as {m['year_file_type']}. DuckDB returns {m['year_duckdb_type']} when `hive_partitioning` is on. |

## Quirks a query will hit

- The {year} partition has {trade_rows}. A sum that does not filter
  `trade_type` mixes domestic, import and export rows.
- On an import row, `dms_orig` is the zone where the goods enter the
  United States. On an export row, `dms_dest` is the zone where they
  leave. The README Schema table quotes the definitions.
- Zero is a common value. In the {year} partition, `value` is 0 on
  {m['n_value_zero']:,} of {m['n_latest']:,} rows and `tons` is 0 on
  {m['n_tons_zero']:,} rows.{no_null}{current_value}{gravel}
- The line assets hold pairs of different zones only. The README
  section "Line assets" gives the counts.

## Recipes

Commodity totals for {year}, million 2017-constant dollars and
thousand tons:

```sql
{commodity_sql}
```

Result:

{commodity_table}

Value by mode for {year}, domestic rows only:

```sql
{mode_sql}
```

Result:

{mode_table}

Crude petroleum value in {year} and {LATEST_FORECAST_YEAR}:

```sql
{growth_sql}
```

Result:

{growth_table}

The largest rows of the top-flows line asset:

```sql
{top_sql}
```

Result:

{top_table}

## How the files are built

`tools/build_faf5.py` reads the FAF5.{release} regional database CSV
with DuckDB. It reads each zone code column as text, so a code keeps
its leading zero. It writes one row for each CSV row and year and adds
the `_description` columns from FAF5_metadata.xlsx. Each
`year=YYYY/{FLOWS_ID}.parquet` file has the row order `dms_orig,
dms_dest, sctg2, dms_mode`. For a line asset the builder sums the
domestic rows by zone pair, removes the pairs with the same origin and
destination zone, and makes a LineString between the two zone points.
`gpio sort hilbert --add-bbox --geoparquet-version 1.1 --compression
zstd` writes each line file.

## Related collections

- `transport/faf5_zones`: the zone polygons and the zone points.
- `transport/faf5_network`: the highway network with assigned truck
  tonnage.
"""
    (FLOWS_DIR / "AGENTS.md").write_text(text.strip() + "\n")


# ======================================================================
# faf5_network
# ======================================================================
def download_network_chunks() -> Path:
    chunk_dir = STAGE / "network_chunks"
    chunk_dir.mkdir(parents=True, exist_ok=True)
    ids_url = f"{NETWORK_SERVICE}/query?" + urlencode({
        "where": "1=1", "returnIdsOnly": "true", "f": "json",
    })
    ids = json.loads(_fetch(ids_url))["objectIds"]
    log(NETWORK_ID, f"{len(ids)} network link object ids")
    chunk_size = 1000
    fields = ",".join(NETWORK_FIELDS)
    for i in range(0, len(ids), chunk_size):
        out = chunk_dir / f"chunk_{i // chunk_size:04d}.geojson"
        if out.exists() and out.stat().st_size > 0:
            continue
        body = urlencode({
            "objectIds": ",".join(str(x) for x in ids[i:i + chunk_size]),
            "outFields": fields, "f": "geojson", "geometryPrecision": "5",
        }).encode()
        for attempt in range(4):
            try:
                raw = _fetch(NETWORK_SERVICE + "/query", data=body)
                json.loads(raw)  # validate before writing
                out.write_bytes(raw)
                break
            except Exception as exc:  # noqa: BLE001 - retry on a transient ArcGIS 504/timeout
                log(NETWORK_ID, f"  chunk {i // chunk_size} attempt {attempt} failed: {exc}")
        if not out.exists():
            raise SystemExit(f"network chunk {i // chunk_size} failed after retries")
    return chunk_dir


def load_network_geometry() -> "object":
    import geopandas as gpd

    chunk_dir = download_network_chunks()
    frames = [gpd.read_file(p) for p in sorted(chunk_dir.glob("chunk_*.geojson"))]
    gdf = gpd.GeoDataFrame(pd.concat(frames, ignore_index=True), geometry="geometry", crs=frames[0].crs)
    log(NETWORK_ID, f"merged {len(frames)} chunks: {len(gdf)} network links")
    return gdf


def assignment_csv_path(year: int) -> Path:
    """The on-disk filename suffix is the full year ("...2017.csv",
    "...2022.csv"), except 2050, which is "...2050Base.csv" (see module
    docstring on the two "2050" files) -- a different suffix than the
    column-name suffix in ASSIGNMENT_YEAR_SUFFIX ("17", "22", "50Base")."""
    filename_suffix = "2050Base" if year == 2050 else str(year)
    filename = f"FAF5 Total Truck Flows by Commodity_{filename_suffix}.csv"
    candidates = list((STAGE / "assignment").rglob(filename))
    if not candidates:
        raise SystemExit(f"assignment CSV for {year} not found under {STAGE / 'assignment'}")
    return candidates[0]


def download_assignment_results() -> Path:
    dest_dir = STAGE / "assignment"
    marker = dest_dir / ".extracted"
    if marker.exists():
        return dest_dir
    zip_path = _download(ASSIGNMENT_DATA_URL, STAGE / "FAF5_Highway_Assignment_Results.zip")
    import zipfile

    wanted_suffixes = {
        2017: "FAF5 Total Truck Flows by Commodity_2017.csv",
        2022: "FAF5 Total Truck Flows by Commodity_2022.csv",
        2050: "FAF5 Total Truck Flows by Commodity_2050Base.csv",
    }
    with zipfile.ZipFile(zip_path) as zf:
        names = [n for n in zf.namelist() if Path(n).name in wanted_suffixes.values()]
        if len(names) != 3:
            raise SystemExit(f"expected 3 assignment CSVs, found {len(names)}: {names}")
        zf.extractall(dest_dir, members=names)
    marker.write_text("ok\n")
    zip_path.unlink(missing_ok=True)
    return dest_dir


def load_truck_tonnage(con) -> pd.DataFrame:
    download_assignment_results()
    frames = []
    for year, suffix in ASSIGNMENT_YEAR_SUFFIX.items():
        path = assignment_csv_path(year)
        cols = [
            "ID", f"AB Tons_{suffix} All", f"BA Tons_{suffix} All", f"TOT Tons_{suffix} All",
            f"AB Trips_{suffix} All", f"BA Trips_{suffix} All", f"TOT Trips_{suffix} All",
        ]
        quoted = ", ".join(f'"{c}"' for c in cols)
        df = con.execute(f"SELECT {quoted} FROM read_csv('{path.as_posix()}', header=true)").df()
        df.columns = [
            "link_id", f"ab_tons_{year}", f"ba_tons_{year}", f"tot_tons_{year}",
            f"ab_trips_{year}", f"ba_trips_{year}", f"tot_trips_{year}",
        ]
        frames.append(df.set_index("link_id"))
        log(NETWORK_ID, f"loaded {len(df)} link tonnage rows for {year}")
    merged = pd.concat(frames, axis=1, join="outer").reset_index()
    return merged


def _measure_network_breaks(con) -> dict:
    def quantile_edges(col: str, quantiles: tuple, colors: list) -> tuple[list, list]:
        vals = con.execute(f"SELECT {col} FROM n WHERE {col} IS NOT NULL AND {col} > 0").df()[col]
        breaks = [round(vals.quantile(q)) for q in quantiles]
        return [(None, colors[0])] + list(zip(breaks, colors[1:])), breaks

    tons_edges, tons_breaks = quantile_edges(
        f"tot_tons_{2022}", (0.5, 0.75, 0.9, 0.98),
        ["#f1b6da", "#de77ae", "#c51b7d", "#8e0152", "#4a0a3d"],
    )
    diverging_vals = con.execute(
        f"SELECT tot_tons_{2050} - tot_tons_2017 AS d FROM n "
        f"WHERE tot_tons_{2050} IS NOT NULL AND tot_tons_2017 IS NOT NULL"
    ).df()["d"]
    growth_edges, growth_breaks = styles_lib.diverging_edges(
        diverging_vals, GROWTH_NEG_COLORS, GROWTH_POS_COLORS, round_to=0,
    )
    log(NETWORK_ID, f"measured breaks: tot_tons_2022={tons_breaks} "
        f"growth 2017->2050 (zero-anchored)={growth_breaks}")
    return {"tons_edges": tons_edges, "growth_edges": growth_edges}


def _network_style_docs(pmtiles_name: str, stats: dict) -> dict:
    source_id, layer = "network", "network"
    attribution = "FAF5 (BTS/FHWA/ORNL), public domain"
    portolan_collection = f"{SUB_CATALOG}/{NETWORK_ID}"
    tonnage_width = ["interpolate", ["linear"], ["get", "tot_tons_2022"], 0, 0.3, 5000, 1.5, 50000, 5, 200000, 12]

    tonnage = styles_lib.style_doc(
        pmtiles_name, "Truck tonnage (2022)", [
            line_layer(layer, source_id, layer, color="#c9b8c4", width=0.4,
                       filter_=["!", ["has", "tot_tons_2022"]]),
            line_layer(f"{layer}-tonnage", source_id, layer,
                       color=styles_lib.step("tot_tons_2022", stats["tons_edges"][0][1], stats["tons_edges"][1:]),
                       width=tonnage_width,
                       filter_=["has", "tot_tons_2022"]),
        ], attribution, source_id=source_id, portolan_collection=portolan_collection,
    )

    growth_width = ["interpolate", ["linear"], ["abs", ["-", ["get", "tot_tons_2050"], ["get", "tot_tons_2017"]]], 0, 0.3, 50000, 5]
    growth = styles_lib.style_doc(
        pmtiles_name, "Truck tonnage growth 2017-2050", [
            line_layer(f"{layer}-growth", source_id, layer,
                       color=styles_lib.step(
                           "tonnage_growth_2017_2050", stats["growth_edges"][0][1], stats["growth_edges"][1:],
                       ),
                       width=growth_width,
                       filter_=["all", ["has", "tot_tons_2017"], ["has", "tot_tons_2050"]]),
        ], attribution, source_id=source_id, portolan_collection=portolan_collection,
    )
    return {"truck-tonnage.json": tonnage, "tonnage-growth.json": growth}


def build_network(decode: dict) -> dict:
    log(NETWORK_ID, "building network links")
    import duckdb

    NETWORK_DIR.mkdir(parents=True, exist_ok=True)
    gdf = load_network_geometry()
    gdf["link_id"] = gdf["ID"].astype("int64")

    con = duckdb.connect()
    tonnage = load_truck_tonnage(con)
    merged = gdf.merge(tonnage, on="link_id", how="left")
    # FAFZONE is a number in the source. The zone code has 3 characters,
    # so the builder adds the leading zeros.
    zone_number = merged["FAFZONE"].astype("Int64")
    merged["faf_zone"] = zone_number.astype(str).str.zfill(3).where(zone_number.notna(), None)
    merged["faf_zone_name"] = merged["faf_zone"].map(lambda c: decode_zone_name(c, decode))
    merged["tonnage_growth_2017_2050"] = merged["tot_tons_2050"] - merged["tot_tons_2017"]

    out = merged.rename(columns={
        "ID": "source_id", "LENGTH": "length_miles", "DIR": "direction",
        "Road_Name": "road_name", "Sign_Rte": "sign_route", "Class": "class_code",
        "Class_Description": "class_description", "STATE": "state",
        "STFIPS": "state_fips", "County_Name": "county_name", "CTFIPS": "county_fips",
        "F_Class": "functional_class", "Facility_Type": "facility_type",
        "NHS": "nhs_code", "STRAHNET": "strahnet_code", "Truck": "truck_restriction",
        "AB_Lanes": "ab_lanes", "BA_Lanes": "ba_lanes", "Speed_Limit": "speed_limit",
        "Toll_Type": "toll_type",
    })
    cols = NETWORK_COLUMN_ORDER
    out = out[[c for c in cols if c != "geometry"] + ["geometry"]]

    unsorted = STAGE / "faf5_network_unsorted.parquet"
    out.to_parquet(unsorted)
    network_parquet = STAGE / "faf5_network.parquet"
    check = tiles_lib.gpio_sort(unsorted, network_parquet)
    log(NETWORK_ID, f"gpio check (network): {check}")

    con.execute(f"CREATE VIEW n AS SELECT * FROM read_parquet('{network_parquet.as_posix()}')")
    stats = _measure_network_breaks(con)
    include_props = [
        "link_id", "road_name", "class_description", "state", "county_name",
        "faf_zone", "faf_zone_name", "nhs_code",
        "ab_tons_2017", "ba_tons_2017", "tot_tons_2017",
        "ab_tons_2022", "ba_tons_2022", "tot_tons_2022",
        "ab_tons_2050", "ba_tons_2050", "tot_tons_2050",
        "tonnage_growth_2017_2050",
    ]
    pmtiles_path = NETWORK_DIR / "faf5_network.pmtiles"
    tile_stats = tiles_lib.tylertoo(
        network_parquet, pmtiles_path, layer="network",
        name="FAF5 highway network",
        description="FAF5 highway network with assigned truck tonnage, 2017/2022/2050",
        attribution="FAF5 (BTS/FHWA/ORNL), public domain",
        include=include_props,
    )
    log(NETWORK_ID, f"tylertoo: {tile_stats}")

    style_docs = _network_style_docs(pmtiles_path.name, stats)
    styles_lib.write_style_files(NETWORK_DIR, style_docs)

    import shutil
    shutil.copy2(network_parquet, NETWORK_DIR / network_parquet.name)
    data_path = NETWORK_DIR / network_parquet.name

    m = _measure_network(con)
    text = _network_text(m, load_network_dictionary())
    style_specs = text["styles"]
    row_count, n_with_tonnage = m["row_count"], m["n_with_tonnage"]

    default_spec = next(s for s in style_specs if s["default"])
    thumb_path = NETWORK_DIR / "thumbnail.png"
    thumb_lib.render_thumbnail(NETWORK_DIR / "styles" / default_spec["file"], data_path, thumb_path)
    log(NETWORK_ID, f"thumbnail rendered from {default_spec['file']}")

    stac_lib.write_collection(
        sub_catalog=SUB_CATALOG, collection_id=NETWORK_ID,
        title="FAF5 network",
        description=text["description"],
        keywords=["freight", "FAF5", "highway network", "truck flows", "NHS", "transportation", "logistics"],
        bbox=list(out.total_bounds),
        temporal=("2017-01-01T00:00:00Z", "2050-01-01T00:00:00Z"),
        row_count=row_count,
        columns=text["columns"],
        data_path=data_path,
        data_title=text["assets"]["data"]["title"],
        data_description=text["assets"]["data"]["description"],
        pmtiles_path=pmtiles_path,
        pmtiles_title=text["assets"]["pmtiles"]["title"],
        pmtiles_description=text["assets"]["pmtiles"]["description"],
        thumbnail_description=text["assets"]["thumbnail"]["description"],
        styles=style_specs,
        extra_fields={
            "faf5:assignment_years": sorted(ASSIGNMENT_YEAR_SUFFIX),
            "faf5:links_with_tonnage": n_with_tonnage,
            "faf5:extracted": now_iso(),
        },
    )

    readme_lib.write_readme(SUB_CATALOG, NETWORK_ID, _network_readme_body(m, con))
    _write_network_agents_md(m, con)
    con.close()
    log(NETWORK_ID, f"build complete: {row_count} links ({n_with_tonnage} with assigned tonnage), 2 styles, docs")
    return {"row_count": row_count, "data_path": data_path, "pmtiles_path": pmtiles_path}


NETWORK_COLUMN_ORDER = [
    "link_id", "source_id", "length_miles", "direction", "road_name",
    "sign_route", "class_code", "class_description", "state", "state_fips",
    "county_name", "county_fips", "faf_zone", "faf_zone_name",
    "functional_class", "facility_type", "nhs_code", "strahnet_code",
    "truck_restriction", "ab_lanes", "ba_lanes", "speed_limit", "toll_type",
    "ab_tons_2017", "ba_tons_2017", "tot_tons_2017",
    "ab_trips_2017", "ba_trips_2017", "tot_trips_2017",
    "ab_tons_2022", "ba_tons_2022", "tot_tons_2022",
    "ab_trips_2022", "ba_trips_2022", "tot_trips_2022",
    "ab_tons_2050", "ba_tons_2050", "tot_tons_2050",
    "ab_trips_2050", "ba_trips_2050", "tot_trips_2050",
    "tonnage_growth_2017_2050", "geometry",
]


# Quotes from "FAF5 Assignment Flow Tables Data Dictionary.pdf". The PDF
# is in the assignment results zip (ASSIGNMENT_DATA_URL) and has no URL
# of its own.
ASSIGNMENT_DICTIONARY = {
    "package": (
        "This data package includes files with results from FAF5 2017, "
        "2022, 2030, and 2050 baseline assignments"
    ),
    "units": (
        "Note that all tons are in annual thousands of units and all trips "
        "are daily total truck trips."
    ),
    "year_suffixes": "(17, 22, 30, 50Base)",
    "fields": {
        ("ab", "tons"): ("AB Tons_{year} {type}", "Annual Truck KTons Flow in the AB Topology Direction, All commodities"),
        ("ba", "tons"): ("BA Tons_{year} {type}", "Annual Truck KTons Flow in the BA Topology Direction, All commodities"),
        ("tot", "tons"): ("TOT Tons_{year} {type}", "Annual Truck KTons Flow in the Both Directions, All commodities"),
        ("ab", "trips"): ("AB Trips_{year} {type}", "Daily Truck Trips Flow in the AB Topology Direction, All commodities"),
        ("ba", "trips"): ("BA Trips_{year} {type}", "Daily Truck Trips Flow in the BA Topology Direction, All commodities"),
        ("tot", "trips"): ("TOT Trips_{year} {type}", "Daily Truck Trips Flow in the Both Directions, All commodities"),
    },
}
# Sentence from the NTAD item record of the assignment results.
ASSIGNMENT_ITEM_QUOTE = (
    "Each data table can be linked to the FAF5 network geography to display "
    "truck flows by link."
)
# File names in the 2050 folder of the assignment results zip.
ASSIGNMENT_2050_FILES = (
    "FAF5 Total Truck Flows by Commodity 2050.csv",
    "FAF5 Total Truck Flows by Commodity_2050Base.csv",
)

# Columns with a code table in the BTS data dictionary: column, NTAD field.
NETWORK_CODED = {
    "direction": "DIR", "class_code": "Class", "functional_class": "F_Class",
    "facility_type": "Facility_Type", "nhs_code": "NHS",
    "strahnet_code": "STRAHNET", "truck_restriction": "Truck",
    "toll_type": "Toll_Type",
}

ZONE_JOIN_SECTION = 'README section "Join to the zones"'


def _class_text_facts(con) -> dict:
    """Compare `class_description` with the dictionary text of `class_code`.

    `con` has the view `n` on the file. A pair differs when the text of a
    row is not the text that the BTS data dictionary gives for its code.
    """
    table = load_network_dictionary()[NETWORK_CODED["class_code"]]["codes"]
    pairs = con.execute(
        "SELECT class_code, class_description, count(*) FROM n "
        "WHERE class_code IS NOT NULL GROUP BY 1, 2 ORDER BY 3 DESC, 1, 2"
    ).fetchall()
    differs = [
        (code, text, n) for code, text, n in pairs
        if (text or "") != (table.get(_code(code)) or "")
    ]
    texts_of: dict = {}
    for code, text, _ in pairs:
        texts_of.setdefault(code, []).append(text)
    most_code = max(texts_of, key=lambda code: (len(texts_of[code]), -code))
    return {
        "table": table,
        "n_differs": sum(n for _, _, n in differs),
        "n_pairs_differ": len(differs),
        "examples": differs[:3],
        "n_codes": len(texts_of),
        "n_texts": len({text for _, text, _ in pairs if text is not None}),
        "most_code": most_code,
        "most_code_texts": len(texts_of[most_code]),
        "most_code_example": next(
            (text for code, text, _ in differs if code == most_code), None
        ),
    }


def _network_crs_facts(con) -> dict:
    """Read the CRS state of the geometry column and the bbox range.

    A GeoParquet file with no `crs` key for a column is in OGC:CRS84.
    """
    path = (NETWORK_DIR / "faf5_network.parquet").as_posix()
    no_crs_key = con.execute(
        f"SELECT count(*) FROM parquet_kv_metadata('{path}') WHERE "
        "decode(key) = 'geo' AND json_extract(decode(value), "
        "'$.columns.geometry.crs') IS NULL"
    ).fetchone()[0] == 1
    n_outside = con.execute(
        "SELECT count(*) FROM n WHERE bbox.xmin < -180 OR bbox.xmax > 180 "
        "OR bbox.ymin < -90 OR bbox.ymax > 90"
    ).fetchone()[0]
    return {"no_crs_key": no_crs_key, "n_outside_degrees": n_outside}


def _measure_network(con) -> dict:
    """Measure the published faf5_network file. The docs show these
    values. `con` has the view `n` on the file."""
    zones = f"(SELECT faf_zone FROM read_parquet('{(ZONES_DIR / 'faf5_zones.parquet').as_posix()}'))"
    years = sorted(ASSIGNMENT_YEAR_SUFFIX)
    any_year = " OR ".join(f"tot_tons_{y} IS NOT NULL" for y in years)
    no_year = " AND ".join(f"tot_tons_{y} IS NULL" for y in years)
    (row_count, n_with_tonnage, n_distinct_id, n_id_differs, n_connector,
     n_null_zone, n_short, n_short_codes, short_example, n_name_null,
     n_name_null_short, n_join_direct, n_join_padded, n_county_null) = con.execute(
        f"SELECT count(*), count(*) FILTER (WHERE {any_year}), count(DISTINCT link_id), "
        "count(*) FILTER (WHERE link_id != source_id), "
        "count(*) FILTER (WHERE class_code = 50), "
        "count(*) FILTER (WHERE faf_zone IS NULL), "
        "count(*) FILTER (WHERE length(faf_zone) < 3), "
        "count(DISTINCT faf_zone) FILTER (WHERE length(faf_zone) < 3), "
        "min(faf_zone) FILTER (WHERE length(faf_zone) < 3), "
        "count(*) FILTER (WHERE faf_zone_name IS NULL), "
        "count(*) FILTER (WHERE faf_zone_name IS NULL AND length(faf_zone) < 3), "
        f"count(*) FILTER (WHERE faf_zone IN {zones}), "
        f"count(*) FILTER (WHERE lpad(faf_zone, 3, '0') IN {zones}), "
        "count(*) FILTER (WHERE county_fips IS NULL) FROM n"
    ).fetchone()
    null_zone_states = con.execute(
        "SELECT state, count(*) FROM n WHERE faf_zone IS NULL GROUP BY 1 ORDER BY 2 DESC, 1"
    ).fetchall()
    n_null_zone_with_fips = con.execute(
        "SELECT count(*) FROM n WHERE faf_zone IS NULL AND state_fips IS NOT NULL"
    ).fetchone()[0]
    per_column = {}
    for year in years:
        for d in ("ab", "ba", "tot"):
            for unit in ("tons", "trips"):
                col = f"{d}_{unit}_{year}"
                per_column[col] = con.execute(
                    f"SELECT count(*) FILTER (WHERE {col} IS NULL), "
                    f"count(*) FILTER (WHERE {col} = 0) FROM n"
                ).fetchone()
    n_sum_differs = con.execute(
        "SELECT count(*) FROM n WHERE " + " OR ".join(
            f"abs(tot_tons_{y} - ab_tons_{y} - ba_tons_{y}) > 0.01" for y in years
        )
    ).fetchone()[0]
    codes = {
        column: con.execute(
            f"SELECT {column}, count(*) FROM n GROUP BY 1 ORDER BY 1 NULLS LAST"
        ).fetchall()
        for column in NETWORK_CODED
    }
    growth = con.execute(
        "SELECT count(*) FILTER (WHERE tonnage_growth_2017_2050 < 0), "
        "count(*) FILTER (WHERE tonnage_growth_2017_2050 = 0), "
        "count(*) FILTER (WHERE tonnage_growth_2017_2050 > 0) FROM n"
    ).fetchone()
    bbox = con.execute(
        "SELECT min(bbox.xmin), min(bbox.ymin), max(bbox.xmax), max(bbox.ymax) FROM n"
    ).fetchone()
    n_connector_top = con.execute(
        "SELECT count(*) FILTER (WHERE class_code = 50) FROM "
        "(SELECT class_code FROM n ORDER BY tot_tons_2022 DESC NULLS LAST LIMIT 10)"
    ).fetchone()[0]
    return {
        "row_count": row_count, "n_with_tonnage": n_with_tonnage, "years": years,
        "id_unique": n_distinct_id == row_count, "n_id_differs": n_id_differs,
        "n_connector": n_connector, "n_connector_top": n_connector_top,
        "n_null_zone": n_null_zone,
        "null_zone_states": null_zone_states,
        "n_null_zone_with_fips": n_null_zone_with_fips,
        "n_short": n_short, "n_short_codes": n_short_codes,
        "short_example": short_example, "n_name_null": n_name_null,
        "n_name_null_short": n_name_null_short,
        "n_join_direct": n_join_direct, "n_join_padded": n_join_padded,
        "n_county_null": n_county_null, "per_column": per_column,
        "n_sum_differs": n_sum_differs, "codes": codes, "growth": growth,
        "no_year": no_year, "bbox": list(bbox),
        "class_text": _class_text_facts(con),
        "crs": _network_crs_facts(con),
    }


def _zone_join_expr(m: dict, alias: str = "") -> str:
    """The SQL expression that joins `faf_zone` to faf5_zones. lpad has no
    effect on a code that has 3 characters."""
    return f"lpad({alias}faf_zone, 3, '0')" if m["n_short"] else f"{alias}faf_zone"


def _network_columns(m: dict, nd: dict) -> list:
    def quote(field: str) -> str:
        unit = f" Unit: {nd[field]['unit']}." if nd[field].get("unit") else ""
        return f'NTAD `{field}`. BTS data dictionary: "{nd[field]["definition"]}".{unit}'

    def coded(column: str) -> str:
        field = NETWORK_CODED[column]
        table = nd[field]["codes"]
        text = quote(field) + " Codes: " + ", ".join(f"{k} = {v}" for k, v in table.items()) + "."
        extra = [(v, n) for v, n in m["codes"][column] if v is not None and _code(v) not in table]
        if extra:
            text += (
                " The file also holds "
                + _join_words([f"{_code(v)} on {_count(n, 'row')}" for v, n in extra])
                + ", with no entry in the dictionary."
            )
        nulls = sum(n for v, n in m["codes"][column] if v is None)
        if nulls:
            text += f" NULL on {_count(nulls, 'row')}."
        return text

    link_id = quote("ID").replace("NTAD `ID`.", "NTAD `ID` as int64.")
    if m["id_unique"]:
        link_id += " Primary key: each row has a different value."
    source_id = "NTAD `ID` as the feature service returns it."
    if m["n_id_differs"] == 0:
        source_id += " Equal to link_id on all rows."
    faf_zone = 'Derived. NTAD `FAFZONE` as text. BTS data dictionary: "' + nd["FAFZONE"]["definition"] + '".'
    if m["n_short"]:
        example = m["short_example"]
        faf_zone += (
            f" In this release {m['n_short']:,} rows hold a code with fewer "
            f"than 3 characters, for example '{example}' for zone "
            f"'{example.zfill(3)}'. Join with lpad(faf_zone, 3, '0')."
        )
    else:
        faf_zone += " Joins to `faf_zone` in faf5_zones."
    if m["n_null_zone"]:
        faf_zone += f" NULL on {m['n_null_zone']:,} rows."
    zone_name = "Derived. `faf_zone_name` of the zone, from FAF5_metadata.xlsx."
    if m["n_name_null"]:
        zone_name += f" NULL on {m['n_name_null']:,} rows"
        if m["n_short"] and m["n_name_null"] == m["n_null_zone"] + m["n_short"] == m["n_null_zone"] + m["n_name_null_short"]:
            zone_name += ": the rows with a NULL faf_zone or a short code"
        zone_name += "."

    descriptions = {
        "link_id": link_id,
        "source_id": source_id,
        "length_miles": quote("LENGTH"),
        "direction": coded("direction"),
        "road_name": quote("Road_Name"),
        "sign_route": quote("Sign_Rte"),
        "class_code": coded("class_code"),
        "class_description": quote("Class_Description") + (
            " Free text. It does not always equal the dictionary text of "
            "class_code: group on class_code. The agent guide has the counts."
            if m["class_text"]["n_differs"] else ""
        ),
        "state": quote("STATE"),
        "state_fips": quote("STFIPS"),
        "county_name": quote("County_Name"),
        "county_fips": quote("CTFIPS") + (f" NULL on {m['n_county_null']:,} rows." if m["n_county_null"] else ""),
        "faf_zone": faf_zone,
        "faf_zone_name": zone_name,
        "functional_class": coded("functional_class"),
        "facility_type": coded("facility_type"),
        "nhs_code": coded("nhs_code"),
        "strahnet_code": coded("strahnet_code"),
        "truck_restriction": coded("truck_restriction"),
        "ab_lanes": quote("AB_Lanes"),
        "ba_lanes": quote("BA_Lanes"),
        "speed_limit": quote("Speed_Limit"),
        "toll_type": coded("toll_type"),
    }
    # The types are the types in the published Parquet file. A source
    # integer column with a NULL value is a double in the file.
    type_map = {
        "link_id": "int64", "source_id": "int32", "length_miles": "double",
        "direction": "int32", "road_name": "string", "sign_route": "string",
        "class_code": "double", "class_description": "string", "state": "string",
        "state_fips": "string", "county_name": "string", "county_fips": "string",
        "faf_zone": "string", "faf_zone_name": "string", "functional_class": "double",
        "facility_type": "double", "nhs_code": "double", "strahnet_code": "double",
        "truck_restriction": "string", "ab_lanes": "double", "ba_lanes": "double",
        "speed_limit": "double", "toll_type": "double",
    }
    for year, suffix in ASSIGNMENT_YEAR_SUFFIX.items():
        for d in ("ab", "ba", "tot"):
            for unit in ("tons", "trips"):
                col = f"{d}_{unit}_{year}"
                field, definition = ASSIGNMENT_DICTIONARY["fields"][(d, unit)]
                nulls, zeros = m["per_column"][col]
                csv_column = f"{d.upper()} {unit.capitalize()}_{suffix} All"
                descriptions[col] = (
                    f'Assignment column "{csv_column}". Assignment data '
                    f'dictionary, field "{field}": "{definition}". '
                    f"NULL on {nulls:,} rows, 0 on {zeros:,} rows."
                )
                type_map[col] = "double"
    negative, zero, positive = m["growth"]
    descriptions["tonnage_growth_2017_2050"] = (
        "Derived. tot_tons_2050 minus tot_tons_2017. NULL when one of the two "
        f"is NULL. Negative on {negative:,} rows, 0 on {zero:,} rows and "
        f"positive on {positive:,} rows."
    )
    type_map["tonnage_growth_2017_2050"] = "double"

    cols = [
        {"name": name, "type": type_map[name], "description": descriptions[name]}
        for name in NETWORK_COLUMN_ORDER if name != "geometry"
    ]
    cols.append({"name": "geometry", "type": "geometry", "description": "Link geometry from the NTAD feature service, OGC:CRS84."})
    cols.append({"name": "bbox", "type": "struct", "description": "Derived. GeoParquet 1.1 bounding-box covering column."})
    return cols


def _network_text(m: dict, nd: dict) -> dict:
    """All generated text of faf5_network/collection.json."""
    years = _join_words(m["years"])
    description = meta_lib.render_description(
        meta_lib.load_metadata(SUB_CATALOG, NETWORK_ID),
        f"The highway network of the [Freight Analysis Framework, version 5]"
        f"({ORNL_HOME}) (FAF5): {m['row_count']:,} links from the NTAD Network "
        f"Links layer. The total truck tons and trips of the FAF5 highway "
        f"assignment for {years} are joined to each link by link ID. "
        f"{m['n_with_tonnage']:,} links have a tonnage value for at least one "
        f"of those years. The [agent guide](AGENTS.md) has the keys, the "
        f"quirks and tested queries."
    )
    styles = [
        {"file": "truck-tonnage.json", "title": "Truck tonnage (2022)", "default": True,
         "description": (
             "Line color and width by `tot_tons_2022`. A thin pale line "
             "shows a link with a NULL value."
         )},
        {"file": "tonnage-growth.json", "title": "Truck tonnage growth 2017-2050", "default": False,
         "description": (
             "Line color by `tonnage_growth_2017_2050`: plum for a negative "
             "value, teal for a positive value. Width by the size of the "
             "change. Links with a NULL value for 2017 or 2050 are not drawn."
         )},
    ]
    assets = {
        "data": {
            "title": "FAF5 highway network, GeoParquet (lines)",
            "description": (
                f"One row for each network link, with the total truck tons "
                f"and trips of the assignment for {years}."
            ),
        },
        "pmtiles": {
            "title": "FAF5 network, PMTiles (layer: network)",
            "description": "Vector tiles of the links, with the properties that the two map styles use.",
        },
        "thumbnail": {
            "description": "The network in the default style, 2022 truck tonnage.",
        },
    }
    return {
        "description": description, "columns": _network_columns(m, nd),
        "styles": styles, "assets": assets,
    }


def _null_text(value) -> str:
    return "NULL" if value is None else str(value)


def _network_readme_body(m: dict, con) -> str:
    base_url = f"{PUBLIC_BASE}/{SUB_CATALOG}/{NETWORK_ID}"
    data_url = f"{base_url}/{NETWORK_ID}.parquet"
    zones_url = f"{PUBLIC_BASE}/{SUB_CATALOG}/{ZONES_ID}/{ZONES_ID}.parquet"
    years = _join_words(m["years"])
    any_year = " OR ".join(f"tot_tons_{y} IS NOT NULL" for y in m["years"])
    row_count_check = readme_lib.claim_check(
        "faf5-network-row-count",
        f"SELECT count(*) AS n FROM read_parquet('{data_url}') HAVING n != {m['row_count']};",
    )
    tonnage_check = readme_lib.claim_check(
        "faf5-network-with-tonnage-count",
        f"SELECT count(*) AS n FROM read_parquet('{data_url}') WHERE "
        f"{any_year} HAVING n != {m['n_with_tonnage']};",
    )
    top_sql = (
        "INSTALL spatial; LOAD spatial;\n"
        "SELECT road_name, state, class_description, round(tot_tons_2022) AS tons_k\n"
        f"FROM read_parquet('{data_url}')\n"
        "WHERE class_code != 50\n"
        "ORDER BY tot_tons_2022 DESC NULLS LAST, link_id LIMIT 10;"
    )
    top_table = _md_table(
        ["road_name", "state", "class_description", "tons_k"],
        [(_null_text(r), s, c, f"{t:,.0f}") for r, s, c, t in _doc_sql_rows(con, top_sql)], "lllr",
    )
    connector = (
        f"The query removes the {m['n_connector']:,} links with `class_code` "
        "50, which the BTS data dictionary names \"Centroid Connector\"."
    )

    zone_join = ""
    if m["n_short"] or m["n_null_zone"]:
        parts = []
        if m["n_short"]:
            example = m["short_example"]
            short_check = readme_lib.claim_check(
                "faf5-network-short-zone-codes",
                "INSTALL spatial; LOAD spatial; "
                "SELECT count(*) FILTER (WHERE length(faf_zone) < 3) AS short, "
                f"count(*) FILTER (WHERE faf_zone IN (SELECT faf_zone FROM read_parquet('{zones_url}'))) AS direct, "
                f"count(*) FILTER (WHERE lpad(faf_zone, 3, '0') IN (SELECT faf_zone FROM read_parquet('{zones_url}'))) AS padded "
                f"FROM read_parquet('{data_url}') "
                f"HAVING short != {m['n_short']} OR direct != {m['n_join_direct']} "
                f"OR padded != {m['n_join_padded']};",
            )
            parts.append(
                f"In this release, `faf_zone` has fewer than 3 characters on "
                f"{m['n_short']:,} links ({m['n_short_codes']} codes). The "
                f"leading zero is not there: the file holds '{example}' for "
                f"zone '{example.zfill(3)}'. A join on `faf_zone` equal to "
                f"`faf5_zones.faf_zone` matches {m['n_join_direct']:,} links. "
                f"A join on `lpad(faf_zone, 3, '0')` matches "
                f"{m['n_join_padded']:,} links."
                + (" `faf_zone_name` is NULL on the links with a short code."
                   if m["n_name_null_short"] == m["n_short"] else "")
                + "\n" + short_check
            )
        if m["n_null_zone"]:
            states = _join_words([f"{s} ({n:,})" for s, n in m["null_zone_states"]])
            fips = (
                " `state_fips` is NULL on all of them."
                if m["n_null_zone_with_fips"] == 0 else ""
            )
            parts.append(
                f"`faf_zone` is NULL on {m['n_null_zone']:,} links. Their "
                f"`state` values are {states}.{fips} The BTS data dictionary "
                f"defines `FAFZONE` for \"US roads only\"."
            )
        join_sql = (
            "INSTALL spatial; LOAD spatial;\n"
            "SELECT z.faf_zone, z.faf_zone_name, count(*) AS links\n"
            f"FROM read_parquet('{data_url}') n\n"
            f"JOIN read_parquet('{zones_url}') z\n"
            f"  ON z.faf_zone = {_zone_join_expr(m, 'n.')}\n"
            "GROUP BY 1, 2 ORDER BY links DESC, 1 LIMIT 5;"
        )
        join_table = _md_table(
            ["faf_zone", "faf_zone_name", "links"],
            [(z, name, f"{n:,}") for z, name, n in _doc_sql_rows(con, join_sql)], "llr",
        )
        zone_join = (
            "\n## Join to the zones\n\n" + "\n\n".join(parts)
            + f"\n\n```sql\n{join_sql}\n```\n\nResult:\n\n{join_table}\n"
        )

    bbox = m["bbox"]
    files_2050 = " and ".join(f"`{name}`" for name in ASSIGNMENT_2050_FILES)
    return f"""
The highway network of the [Freight Analysis Framework, version
5]({ORNL_HOME}) (FAF5), with assigned truck tonnage joined to each
link. The [NTAD item record]({ITEM_RECORD.format(NETWORK_ITEM)}) for
the network layer states: "The FAF (Version 5) Network contains 487,394
link features. All link features are topologically connected to permit
network pathbuilding and vehicle assignment using a variety of
assignment algorithms." The [NTAD item
record]({ITEM_RECORD.format(ASSIGNMENT_ITEM)}) for the assignment
results states: "{ASSIGNMENT_ITEM_QUOTE}"

This file has {m['row_count']:,} links. {m['n_with_tonnage']:,} of them
have a tonnage value for at least one of the model years {years}. The
[agent guide](AGENTS.md) has the keys, the quirks and tested queries.
{row_count_check}
{tonnage_check}

## Quick Start

The heaviest links in 2022:

```sql
{top_sql}
```

Result, thousand tons:

{top_table}

{connector}
{zone_join}
## Suggested uses

{meta_lib.render_suggested_uses(meta_lib.load_metadata(SUB_CATALOG, NETWORK_ID))}
- Compare `tot_tons_2017` with `tot_tons_2050` on a link, or use
  `tonnage_growth_2017_2050`.

## Limitations

- The tonnage and trip values are results of a model assignment. They
  are not traffic counts.
- The file holds the `All` columns of the `FAF5 Total Truck Flows by
  Commodity` table of each year. It does not hold the commodity group
  columns or the other tables of the assignment results.
- The data dictionary in the [assignment results
  zip]({ITEM_PAGE.format(ASSIGNMENT_ITEM)}) names four years: "{ASSIGNMENT_DICTIONARY['package']}".
  The zip has folders for {years} only.
- The 2050 folder of the zip has two total truck flow tables:
  {files_2050}. This collection uses the second. The data dictionary
  gives the year suffixes "{ASSIGNMENT_DICTIONARY['year_suffixes']}".
- The collection bbox is [{bbox[0]:.4f}, {bbox[1]:.4f}, {bbox[2]:.4f},
  {bbox[3]:.4f}] (lon/lat).
""".strip()


def _write_network_agents_md(m: dict, con) -> None:
    base_url = f"{PUBLIC_BASE}/{SUB_CATALOG}/{NETWORK_ID}"
    data_url = f"{base_url}/{NETWORK_ID}.parquet"
    zones_url = f"{PUBLIC_BASE}/{SUB_CATALOG}/{ZONES_ID}/{ZONES_ID}.parquet"
    years = _join_words(m["years"])

    year_table = _md_table(
        ["Model year", "`tot_tons` not NULL", "`tot_tons` = 0", "`ab_tons` = 0", "`ba_tons` = 0"],
        [
            (y, f"{m['row_count'] - m['per_column'][f'tot_tons_{y}'][0]:,}",
             f"{m['per_column'][f'tot_tons_{y}'][1]:,}",
             f"{m['per_column'][f'ab_tons_{y}'][1]:,}",
             f"{m['per_column'][f'ba_tons_{y}'][1]:,}")
            for y in m["years"]
        ], "lrrrr",
    )
    sum_holds = (
        "\n- `tot_tons` is equal to `ab_tons` plus `ba_tons` on all rows, "
        "within 0.01."
        if m["n_sum_differs"] == 0 else ""
    )
    if m["n_short"]:
        zone_key = (
            f"Zone code. In this release {m['n_short']:,} links hold a code "
            f"with no leading zero, so join on `lpad(faf_zone, 3, '0')`. "
            f"The {ZONE_JOIN_SECTION} gives the counts."
        )
    else:
        zone_key = "Zone code. Joins to `faf_zone` in `faf5_zones`."
    if m["n_null_zone"]:
        zone_key += f" NULL on {m['n_null_zone']:,} links."
    id_key = "NTAD `ID`." + (" Primary key." if m["id_unique"] else "")

    heavy_sql = (
        "INSTALL spatial; LOAD spatial;\n"
        "SELECT link_id, road_name, state, round(tot_tons_2022) AS tons_k\n"
        f"FROM read_parquet('{data_url}')\n"
        "WHERE class_code != 50\n"
        "ORDER BY tot_tons_2022 DESC NULLS LAST, link_id LIMIT 5;"
    )
    heavy_table = _md_table(
        ["link_id", "road_name", "state", "tons_k"],
        [(i, _null_text(r), s, f"{t:,.0f}") for i, r, s, t in _doc_sql_rows(con, heavy_sql)], "lllr",
    )
    no_tonnage_sql = (
        "INSTALL spatial; LOAD spatial;\n"
        "SELECT class_code, mode(class_description) AS usual_description, count(*) AS links\n"
        f"FROM read_parquet('{data_url}')\n"
        f"WHERE {m['no_year']}\n"
        "GROUP BY class_code ORDER BY links DESC, class_code LIMIT 5;"
    )
    no_tonnage_table = _md_table(
        ["class_code", "usual_description", "links"],
        [
            (_null_text(None if c is None else _code(c)), _null_text(d), f"{n:,}")
            for c, d, n in _doc_sql_rows(con, no_tonnage_sql)
        ], "llr",
    )
    growth_sql = (
        "INSTALL spatial; LOAD spatial;\n"
        "SELECT link_id, road_name, state, round(tonnage_growth_2017_2050) AS growth_k\n"
        f"FROM read_parquet('{data_url}')\n"
        "WHERE class_code != 50\n"
        "ORDER BY tonnage_growth_2017_2050 DESC NULLS LAST, link_id LIMIT 5;"
    )
    growth_table = _md_table(
        ["link_id", "road_name", "state", "growth_k"],
        [(i, _null_text(r), s, f"{g:,.0f}") for i, r, s, g in _doc_sql_rows(con, growth_sql)], "lllr",
    )
    example_zone = con.execute(
        f"SELECT {_zone_join_expr(m)} AS z FROM n WHERE faf_zone IS NOT NULL "
        "GROUP BY 1 ORDER BY (min(length(faf_zone)) < 3) DESC, z LIMIT 1"
    ).fetchone()[0]
    zone_sql = (
        "INSTALL spatial; LOAD spatial;\n"
        "SELECT n.link_id, n.road_name, z.faf_zone_name, round(n.tot_tons_2022) AS tons_k\n"
        f"FROM read_parquet('{data_url}') n\n"
        f"JOIN read_parquet('{zones_url}') z\n"
        f"  ON z.faf_zone = {_zone_join_expr(m, 'n.')}\n"
        f"WHERE z.faf_zone = '{example_zone}' AND n.class_code != 50\n"
        "ORDER BY n.tot_tons_2022 DESC NULLS LAST, n.link_id LIMIT 5;"
    )
    zone_table = _md_table(
        ["link_id", "road_name", "faf_zone_name", "tons_k"],
        [(i, _null_text(r), z, f"{t:,.0f}") for i, r, z, t in _doc_sql_rows(con, zone_sql)], "lllr",
    )
    coded = ", ".join(f"`{c}`" for c in NETWORK_CODED)

    crs = m["crs"]
    if not crs["no_crs_key"] or crs["n_outside_degrees"]:
        raise ValueError(
            "faf5_network: the file has a crs key or a bbox outside the "
            "degree range; read the CRS again and correct the AGENTS.md intro"
        )
    crs_check = readme_lib.claim_check(
        "faf5-network-crs84-degrees",
        "SELECT 'crs key' WHERE NOT EXISTS (\n"
        f"  SELECT 1 FROM parquet_kv_metadata('{data_url}')\n"
        "  WHERE decode(key) = 'geo' AND json_extract(decode(value), "
        "'$.columns.geometry.crs') IS NULL)\n"
        "UNION ALL\n"
        f"SELECT 'bbox outside degrees' FROM (SELECT count(*) AS n FROM read_parquet('{data_url}') "
        "WHERE bbox.xmin < -180 OR bbox.xmax > 180 OR bbox.ymin < -90 "
        "OR bbox.ymax > 90) WHERE n != 0;",
    )

    ct = m["class_text"]
    class_quirk = class_check = ""
    if ct["n_differs"]:
        def sql_text(value: str) -> str:
            return "'" + value.replace("'", "''") + "'"

        def shown(code, text, n) -> str:
            return f"'{text}' for code {_code(code)} ({_count(n, 'link')})"

        class_quirk = (
            "\n- `class_description` is free text. On "
            f"{_count(ct['n_differs'], 'link')} it is not the text that the "
            "BTS data dictionary gives for `class_code`, in "
            f"{ct['n_pairs_differ']} pairs of code and text. The largest "
            f"are {_join_words([shown(*e) for e in ct['examples']])}. "
            f"Code {_code(ct['most_code'])} has {ct['most_code_texts']} "
            f"texts, for example '{ct['most_code_example']}'. The file has "
            f"{ct['n_texts']} texts for {ct['n_codes']} codes. Group and "
            "filter on `class_code`, and read the name from the README "
            "Schema table."
        )
        dictionary = ", ".join(
            f"({code}, {sql_text(text)})" for code, text in ct["table"].items()
        )
        examples = ", ".join(
            f"({_code(code)}, {sql_text(text)}, {n})" for code, text, n in ct["examples"]
        )
        class_check = "\n" + readme_lib.claim_check(
            "faf5-network-class-description-text",
            "SELECT 'totals' FROM (\n"
            "  SELECT count(*) FILTER (WHERE coalesce(t.class_description, '') != coalesce(d.name, '')) AS differs,\n"
            "         count(DISTINCT (t.class_code, t.class_description)) FILTER (WHERE coalesce(t.class_description, '') != coalesce(d.name, '')) AS pairs,\n"
            "         count(DISTINCT t.class_description) AS texts,\n"
            "         count(DISTINCT t.class_code) AS codes,\n"
            f"         count(DISTINCT t.class_description) FILTER (WHERE t.class_code = {_code(ct['most_code'])}) AS most\n"
            f"  FROM read_parquet('{data_url}') t\n"
            f"  LEFT JOIN (VALUES {dictionary}) AS d(code, name) ON d.code = t.class_code\n"
            "  WHERE t.class_code IS NOT NULL)\n"
            f"WHERE differs != {ct['n_differs']} OR pairs != {ct['n_pairs_differ']} "
            f"OR texts != {ct['n_texts']} OR codes != {ct['n_codes']} "
            f"OR most != {ct['most_code_texts']}\n"
            "UNION ALL\n"
            "SELECT 'example' FROM (\n"
            "  SELECT doc.n AS documented, count(t.class_code) AS measured\n"
            f"  FROM (VALUES {examples}, ({_code(ct['most_code'])}, {sql_text(ct['most_code_example'])}, -1)) AS doc(code, name, n)\n"
            f"  LEFT JOIN read_parquet('{data_url}') t\n"
            "    ON t.class_code = doc.code AND t.class_description = doc.name\n"
            "  GROUP BY doc.code, doc.name, doc.n)\n"
            "WHERE measured = 0 OR (documented != -1 AND documented != measured);",
        )

    text = f"""# Agent guide: FAF5 network

`{data_url}`

GeoParquet 1.1 in OGC:CRS84, one row for each link. The coordinates are
longitude and latitude in degrees. For a length or a distance in metres,
run `SET geometry_always_xy = true;` and then use a spheroid function
such as `ST_Length_Spheroid`, or project the geometry first. DuckDB 2.0
stops with an error if the setting is absent.
{crs_check}

## Keys

| Column | Use |
|---|---|
| `link_id` | {id_key} The assignment tables join to it. |
| `faf_zone` | {zone_key} |

## Codes

The README Schema table gives the code tables of {coded}. They come
from the [BTS data dictionary]({NETWORK_DICTIONARY_URL}) for the layer.
The table also lists the values in the file that the dictionary does
not define.

## Tonnage and trips

For each model year ({years}) the file has `ab_`, `ba_` and `tot_`
columns for tons and for trips. The data dictionary in the [assignment
results zip]({ITEM_PAGE.format(ASSIGNMENT_ITEM)}) states:
"{ASSIGNMENT_DICTIONARY['units']}" It defines `ab` and `ba` as the "AB
Topology Direction" and the "BA Topology Direction".

{year_table}

## Quirks a query will hit

- NULL and 0 are different. A NULL means that the assignment table of
  that year gives no value for the link. The table above counts the
  links with a value of 0.{sum_holds}
- {m['n_connector']:,} links have `class_code` 50, which the BTS data
  dictionary names "Centroid Connector". {m['n_connector_top']} of the 10
  links with the largest `tot_tons_2022` have this class. Filter with
  `class_code != 50` to leave them out.
- `road_name` can be NULL.
- The file has no column for 2030 and no commodity detail. The README
  section "Limitations" gives the scope.{class_quirk}{class_check}

## Recipes

Heaviest links in 2022, thousand tons:

```sql
{heavy_sql}
```

Result:

{heavy_table}

Links with no tonnage value in any year, by class code. `mode` gives the
most frequent `class_description` of each code:

```sql
{no_tonnage_sql}
```

Result:

{no_tonnage_table}

Largest growth from 2017 to 2050, thousand tons:

```sql
{growth_sql}
```

Result:

{growth_table}

Heaviest links of one zone, with the zone name from `faf5_zones`:

```sql
{zone_sql}
```

Result:

{zone_table}

## How the file is built

`tools/build_faf5.py` reads the object IDs of the NTAD Network Links
feature service and requests the features by object ID. For each model
year it reads the `All` tons and trips columns of the `FAF5 Total Truck
Flows by Commodity` CSV file and joins them to the links on `ID`, with
a left join. `gpio sort hilbert --add-bbox --geoparquet-version 1.1
--compression zstd` writes the file.

## Related collections

- `transport/faf5_zones`: the zones that `faf_zone` names.
- `transport/faf5_flows`: the flows between zones, by commodity and
  mode.
"""
    (NETWORK_DIR / "AGENTS.md").write_text(text.strip() + "\n")


# ======================================================================
# docs-only / build / main
# ======================================================================
def _metadata_workbook() -> Path:
    return _download(METADATA_XLSX_URL, STAGE / "FAF5_metadata.xlsx")


def docs() -> None:
    """Regenerate the generated text of the three collections with no
    rebuild of the data: README.md, AGENTS.md and the text fields of
    collection.json.

    The function measures the published files in the catalog directory.
    It reads the source workbooks from the staging directory and
    downloads a workbook that is not there.

    Run: python3 tools/build_faf5.py --docs-only
    """
    import duckdb

    for coll_dir, sub_id in ((ZONES_DIR, ZONES_ID), (FLOWS_DIR, FLOWS_ID), (NETWORK_DIR, NETWORK_ID)):
        if not (coll_dir / "collection.json").is_file():
            log(sub_id, "no collection.json yet; run a full build first")
            return

    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    decode = load_decode_tables(_metadata_workbook())

    zones_coll = json.loads((ZONES_DIR / "collection.json").read_text())
    report = dict(zones_coll["faf5:zones_crosswalk"])
    geoids = {r[0] for r in con.execute(
        f"SELECT county_geoid FROM read_parquet('{(ZONES_DIR / 'faf5_zones_county_crosswalk.parquet').as_posix()}')"
    ).fetchall()}
    report.update(crosswalk_report_extras(geoids))
    m = _measure_zones(con, zones_coll["faf5:latest_year"], report)
    _refresh_collection_json(ZONES_ID, _zones_text(m), {"faf5:zones_crosswalk": report})
    readme_lib.write_readme(SUB_CATALOG, ZONES_ID, _zones_readme_body(m))
    _write_zones_agents_md(m, con)

    release = json.loads((FLOWS_DIR / "collection.json").read_text())["faf5:release"]
    m = _measure_flows(con)
    _refresh_collection_json(
        FLOWS_ID, _flows_text(m, release, load_flow_dictionary(_metadata_workbook()), decode),
    )
    readme_lib.write_readme(SUB_CATALOG, FLOWS_ID, _flows_readme_body(m, release))
    _write_flows_agents_md(m, release, con)

    con.execute(f"CREATE VIEW n AS SELECT * FROM read_parquet('{(NETWORK_DIR / 'faf5_network.parquet').as_posix()}')")
    m = _measure_network(con)
    _refresh_collection_json(
        NETWORK_ID, _network_text(m, load_network_dictionary()),
        {"faf5:links_with_tonnage": m["n_with_tonnage"]},
    )
    readme_lib.write_readme(SUB_CATALOG, NETWORK_ID, _network_readme_body(m, con))
    _write_network_agents_md(m, con)
    con.close()
    log("faf5", "docs-only: regenerated README.md, AGENTS.md and the collection.json text of all three collections")


def build() -> None:
    log("faf5", "probing FAF5 for the live release")
    release, csv_zip_url = current_release()
    log("faf5", f"building release {release} from {csv_zip_url}")

    STAGE.mkdir(parents=True, exist_ok=True)
    zip_path = _download(csv_zip_url, STAGE / f"FAF5.{release}.zip")
    xlsx_path = _download(METADATA_XLSX_URL, STAGE / "FAF5_metadata.xlsx")

    import zipfile
    csv_path = STAGE / f"FAF5.{release}.csv"
    if not csv_path.exists():
        with zipfile.ZipFile(zip_path) as zf:
            name = next(n for n in zf.namelist() if n.lower().endswith(".csv"))
            with zf.open(name) as src, csv_path.open("wb") as dst:
                dst.write(src.read())

    decode = load_decode_tables(xlsx_path)
    log("faf5", f"decode tables: {len(decode['domestic_zone_long'])} domestic zones, "
        f"{len(decode['foreign_zone'])} foreign zones, {len(decode['sctg2'])} SCTG2 codes, "
        f"{len(decode['mode'])} modes")

    con = load_flows_duckdb(csv_path)
    flow_aggregates = compute_zone_flow_aggregates(con, decode, LATEST_ANNUAL_YEAR, LATEST_FORECAST_YEAR)

    zones_result = build_zones(decode, flow_aggregates, LATEST_ANNUAL_YEAR)
    flows_result = build_flows(con, decode, zones_result["zones_gdf"], release)
    con.close()

    network_result = build_network(decode)

    for coll_dir, label_note in (
        (ZONES_DIR, f"{len(zones_result['zones_gdf'])} zones"),
        # Only the 2 derived line assets (top-flows, pipeline-crude) glob-
        # matched below are archived here, never the {total_rows:,}-row,
        # {n}-year partitioned flow table itself (too heavy to duplicate
        # per release, the same convention energy/eia860m_generators'
        # versions/ already uses: archive the small derived output, not
        # the raw source). Say exactly that, not a row count this
        # archive does not contain.
        (FLOWS_DIR, (
            f"{flows_result['top_flows_rows']} top-flow lines + "
            f"{flows_result['pipeline_rows']} pipeline-crude lines archived "
            f"(parquet + pmtiles each); the full "
            f"{flows_result['total_rows']:,}-row flow table across "
            f"{len(flows_result['partitions'])} years is not archived here"
        )),
        (NETWORK_DIR, f"{network_result['row_count']:,} network links"),
    ):
        versions_lib.record_version(
            coll_dir, label=release,
            files=sorted(p for p in coll_dir.glob("*.parquet")) + sorted(coll_dir.glob("*.pmtiles")),
            note=f"FAF5 release {release}, {label_note}",
        )

    touched = stac_lib.regenerate_links()
    log("faf5", f"regenerated child links in {len(touched)} catalog.json file(s)")
    log("faf5", "build complete: faf5_zones + faf5_flows + faf5_network")


if __name__ == "__main__":
    if "--docs-only" in sys.argv:
        docs()
    else:
        build()
