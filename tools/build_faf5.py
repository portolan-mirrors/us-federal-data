#!/usr/bin/env python3
"""Builder for transport/faf5_zones, transport/faf5_flows, transport/faf5_network.

One builder, three collections, because all three come from one FAF5
release and share its zone geography: FHWA/BTS Freight Analysis
Framework, version 5 (FAF5), produced by Oak Ridge National Laboratory
(ORNL). Source: https://faf.ornl.gov/faf5/

Research facts recorded here, each with its source, per the bootstrap
discipline (attested/cited/derived):

- **Attested** (https://faf.ornl.gov/faf5/, fetched 2026-12-04): "The
  Freight Analysis Framework (FAF) creates a comprehensive picture of
  freight movement among states and major metropolitan areas by all
  modes of transportation." Produced by "the Bureau of Transportation
  Statistics (BTS) with support from the Federal Highway Administration
  (FHWA)."
- **Attested** (the live regional-database download link on that page,
  discovered by this builder's own `current_release()`, fetched
  2026-12-04): the release is FAF5.7.1
  (`Data/Download_Files/FAF5.7.1.zip`); the CSV inside it is dated
  2025-08-07.
- **Attested** (`FAF5.7.1.csv` itself, measured): one wide row per
  origin/destination/commodity/mode/trade-type/distance-band
  combination, with a `tons_YYYY`/`value_YYYY`/`tmiles_YYYY` column for
  2017, 2018-2024 and 2030/2035/2040/2045/2050, plus
  `current_value_YYYY` for 2018-2024 only (no `current_value` column for
  2017 or any forecast year in this release -- not a withheld value,
  the source simply does not publish a nominal-dollar figure for the
  base year or a forecast year).
- **Attested** (`FAF5_metadata.xlsx`'s own "Data Dictionary" sheet,
  ORNL's own data dictionary): "tons" is "Total weight of commodities
  shipped (unit: Thousand Tons)"; "value" is "Total value (in 2017
  constant dollar) of commodities shipped (unit: Million Dollars)";
  "tmiles" is "Total ton-miles of commodities shipped (unit: Million
  Ton-miles)"; "current_value" is "Total value (in current dollar of
  each year) of commodities shipped (unit: Million Dollars)".
- **Cited** (the same workbook's "Commodity (SCTG2)", "Mode", "Trade
  Type" and "Distance Band" sheets): the exact code -> description
  tables this builder decodes `sctg2`, `dms_mode`/`fr_inmode`/
  `fr_outmode`, `trade_type` and `dist_band` from at build time, joined
  in rather than hand-transcribed. 41 SCTG2 codes (01-41 plus 43; no 42,
  no 99) and 8 mode codes (1 Truck, 2 Rail, 3 Water, 4 Air, 5 Multiple
  modes & mail, 6 Pipeline, 7 Other and unknown, 8 No domestic mode).
- **Cited** (the same workbook's "FAF Zone (Domestic)" and "FAF Zone
  (Foreign)" sheets): 132 domestic zone codes (011-560) with a Short and
  Long Description each, and 8 foreign zone codes (801-808: Canada,
  Mexico, Rest of Americas, Europe, Africa, SW & Central Asia, Eastern
  Asia, SE Asia & Oceania). One row ("559", Wisconsin) carries a stray
  `_x000D_` carriage-return artifact in its Long Description, stripped
  by this builder's `_clean()`.
- **Attested** (the NTAD "Freight Analysis Framework (FAF5) Regions"
  ArcGIS item description, fetched 2026-12-04): "created from 2017 base
  year data... the 2017 Commodity Flow Survey (CFS) contains 132 zones...
  directly carried over to geography definitions for FAF (Version 5)."
  This is the zone geography's actual vintage; the build plan's "2023
  OMB delineations" assumption is a correction this builder makes --
  FAF5's domestic zones are 2017 CFS-area based (themselves built on
  OMB's Metropolitan/Consolidated Statistical Area definitions in effect
  for the 2017 Commodity Flow Survey), not a 2023 delineation. Confirmed
  independently against ORNL's own older `2017_CFS_Metro_Areas_with_FAF`
  shapefile (132 features, same schema, dated 2021): no FAF5 distribution
  this builder found carries any later-than-2017 zone boundary revision.
- **Derived** (measured, this builder's own `build_county_crosswalk()`):
  an exact, publisher-authored `county_geoid` crosswalk is composed from
  two official tables -- the Census Bureau's own county-to-CFS-area list
  (`list2022.xlsx`, sheet `CFSAreas`, column `CFS17_AREA`) and ORNL's
  own CFS-area-code-to-FAF5-zone-id key (`CFS area code - FAF5 zone
  id.xlsx`, both linked from the live FAF5 page) -- for 3,135 of 3,144
  counties. BTS's "FAF5 Experimental County-Level Estimates" product
  (https://www.bts.gov/faf/county) is a different product (county-level
  flow *estimates*, not a zone-membership table); its download page
  returns HTTP 403 to every automated client, a site-wide bot block,
  not evidence that no official crosswalk exists. The remaining 9
  counties -- Connecticut's planning regions, which post-date the
  2017-CFS-based official tables -- fall back to a spatial
  largest-overlap derivation (every TIGER/Line county's zone is the
  FAF5 zone polygon it overlaps most by area, in the EPSG:6933 world
  equal-area projection), also computed for every other county as a
  validation cross-check: measured, the official and spatial methods
  agree on all 3,135 counties both cover. The 91 TIGER counties with
  zero spatial overlap and no official-table row are Puerto Rico
  (72xxx, 78 municipios), the US Virgin Islands (78xxx, 3), American
  Samoa (60xxx, 5), Guam (66010) and the Northern Mariana Islands
  (69xxx, 4) -- FAF5's domestic zone geometry does not cover any US
  territory outside the 50 states and DC. See faf5_zones/AGENTS.md for
  the measured low-confidence (<90% spatial coverage) rows -- 17 of 18
  are Florida coastal counties whose TIGER polygon includes water area
  the FAF5 zone excludes, not a genuine zone ambiguity (confirmed by
  the official-table agreement above); the 18th is the one Connecticut
  spatial-fallback row below 90%.
- **Attested** (NTAD ArcGIS item JSON for the Regions, Network Links and
  Highway Assignment Results layers, fetched directly, 2026-12-04):
  licenseInfo on all three reads "This NTAD dataset is a work of the
  United States government as defined in 17 U.S.C. § 101 and as such
  are not protected by any U.S. copyrights. This work is available for
  unrestricted public use," and accessInformation asks for
  "Acknowledgment of the Federal Highway Administration (FHWA), the US
  Census Bureau, the Office Of Management and Budget (OMB), and the
  Bureau of Transportation Statistics (BTS) [distributor]." The
  regional-database CSV hosted directly on faf.ornl.gov carries no
  on-page license statement this builder found; it is treated as public
  domain by the same US-government-work basis (17 U.S.C. 105), corroborated
  by the identical statement on the two NTAD layers from the same FAF5
  program.
- **Attested** (the "FAF 5 Assignment Flow Tables Data Dictionary.pdf"
  bundled inside the highway-assignment-results download): "all tons are
  in annual thousands of units and all trips are daily total truck
  trips." Each model year's "Total Truck Flows by Commodity" CSV carries
  one row per network link `ID`, with `AB`/`BA`/`TOT` (topology-direction)
  Tons and Trips columns for "All" trucks, plus a 12-commodity-group
  breakdown this builder does not carry (SCTG2 detail lives in
  faf5_flows, not here). Measured: this builder's downloaded assignment
  package carries results for 2017, 2022 and 2050 only (the dictionary's
  generic text also names 2030, which this specific download does not
  include). For 2050, the package carries two files,
  "...Commodity 2050.csv" (file-modified 2022-03-24) and
  "...Commodity_2050Base.csv" (file-modified 2022-04-05, 12 days later);
  this builder uses the later "...2050Base" file. This catalog could not
  determine which file FHWA considers canonical.
- **Derived** (measured): the live NTAD "Network Links" feature service
  carries 487,394 link features; the "Total Truck Flows by Commodity"
  assignment tables carry fewer distinct link IDs than that (not every
  network link is part of FHWA's truck-assignable network), so a link
  absent from a given year's assignment table keeps NULL tonnage/trips
  for that year -- never a modeled zero.

Probe type in tools/sources.yaml is "manual"; `probe()` reads the live
regional-database download link off faf.ornl.gov's own homepage and
compares the release version embedded in its filename (e.g. "5.7.1")
against this collection's own versions.json.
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
from lib.fedcommon import PUBLIC_BASE, S3_BASE, STAGING, checksum, log, now_iso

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

# Sequential plum-to-teal ramp for faf5_zones' own 2050 growth style,
# whose growth_pct_2050 never goes negative (measured, this release: min
# +0.5, max +145.1) -- see _measure_zone_breaks for why this is
# sequential rather than GROWTH_NEG_COLORS/GROWTH_POS_COLORS' zero-
# anchored diverging ramp. Five of that same six-color family, dropping
# the palest teal (GROWTH_POS_COLORS[0]) to keep each step visually
# distinct.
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
    """(release label e.g. "5.7.1", absolute regional-database CSV zip URL).

    Discovered by reading the live faf.ornl.gov homepage for its own
    "Data/Download_Files/FAF5.<version>.zip" link -- the exact-match
    pattern (nothing between the version and ".zip") excludes every
    sibling download on the same page (the Access-database, state-level,
    high/low-forecast and 2018-2024-only variants all carry an extra
    "_suffix" before ".zip").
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
    """``{county_geoid: faf_zone}``, the exact whole-county mapping
    composed from two publisher-authored tables: Census's own CFSAreas
    county list (`CENSUS_CFS_AREAS_XLSX_URL`) gives each county's 2017
    CFS metro-area code (`CFS17_AREA`); ORNL's own CFS-area-code-to-FAF5-
    zone-id key (`CFS_FAF_ZONE_XLSX_URL`) gives the FAF5 zone that code
    maps to. See module docstring's "Derived" note: this replaces an
    earlier, purely spatial largest-overlap derivation, now used only as
    a fallback (and a validation cross-check) in `build_county_crosswalk`
    below.

    Composing through `CFS17_AREA` rather than reading Census's own
    `CFS07_DDESTGEO` column directly matters: measured, the two disagree
    on 264 of 3148 rows (mostly counties whose metro-area membership
    changed between the 2007 and 2017 CFS revisions, e.g. Windham County,
    CT); FAF5's own zone geometry is 2017-CFS-based (module docstring),
    so `CFS17_AREA` is the correct vintage to key through, not 2007's.

    Alaska's two newest census areas (Chugach and Copper River, split
    from Valdez-Cordova in 2019, after this county list's `CFS17_AREA`
    column was last populated) carry no `CFS17_AREA` at all; Alaska is a
    single FAF5 zone statewide (020, "Remainder of Alaska" -- there is no
    other Alaska zone to confuse them with), so both are assigned 020
    directly rather than left unmatched.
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
    """(crosswalk, report): one row per TIGER county, preferring the
    exact official zone `build_official_crosswalk` composes from Census's
    and ORNL's own published tables, and falling back to a spatial
    largest-overlap derivation only where no official row exists --
    Connecticut's 9 planning regions, which post-date the 2017-CFS-based
    official table (see module docstring and the Connecticut quirk in
    faf5_zones/AGENTS.md). The spatial overlap is still computed for
    every county (official or not) and kept as `coverage_pct`, both to
    power that fallback and to validate the official table: measured,
    every one of the 3135 counties covered by both methods agrees on the
    winning zone -- the strongest evidence this builder has that neither
    derivation is wrong.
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
    return crosswalk, report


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
    # Zone growth_pct_2050 measures zero negative zones (min +0.5, max
    # +145.1, this release) -- every zone's outbound value grows by 2050,
    # so a zero-anchored diverging ramp (`styles_lib.diverging_edges`,
    # built for a series with a real negative side -- see
    # `_measure_network_breaks` below, which does have one) would spend
    # most of its "shrinking" plum half on positive values with no zone
    # to paint "growing" teal at all below the first quantile. A plain
    # sequential ramp over this series' own measured quantiles is the
    # honest one; GROWTH_SEQUENTIAL_COLORS keeps the same plum-to-teal
    # family as the network's diverging styles even though this one
    # never diverges.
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


def _zones_style_specs(latest_year: int) -> list:
    return [
        {"file": "outbound-value.json", "title": "Outbound freight value",
         "default": True, "description": (
             f"Sequential plum/magenta fill by total outbound freight "
             f"value ({latest_year}, every mode and commodity, domestic "
             "plus import/export legs that begin their domestic portion "
             "in this zone)."
         )},
        {"file": "growth-2050.json", "title": "Growth to 2050",
         "default": False, "description": (
             "Sequential fill by percent growth in outbound freight "
             f"value, {latest_year}→2050 -- plum (least growth) to "
             "teal (most), on this release's own measured quantiles. "
             "Every zone grows by 2050 in this release (measured: no "
             "zone's value declines), so this is a sequential ramp, not "
             "a zero-anchored diverging one."
         )},
        {"file": "dominant-commodity.json", "title": "Dominant outbound commodity",
         "default": False, "description": (
             f"Categorical fill by each zone's highest-value outbound "
             f"SCTG2 commodity in {latest_year}."
         )},
    ]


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
    log(ZONES_ID, f"{len(foreign)} foreign zone reference rows (no geometry published by ORNL/FHWA)")

    crosswalk, crosswalk_report = build_county_crosswalk(zones)
    crosswalk_parquet = STAGE / "faf5_zones_county_crosswalk.parquet"
    crosswalk.to_parquet(crosswalk_parquet, index=False)
    log(ZONES_ID, f"county crosswalk: {crosswalk_report['matched']}/{crosswalk_report['n_counties']} "
        f"counties matched a zone; {crosswalk_report['unmatched_count']} unmatched "
        f"(territories); {crosswalk_report['low_confidence_count']} low-confidence (<90%)")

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
    style_specs = _zones_style_specs(latest_year)

    import shutil
    shutil.copy2(zones_parquet, ZONES_DIR / zones_parquet.name)
    shutil.copy2(foreign_parquet, ZONES_DIR / foreign_parquet.name)
    shutil.copy2(crosswalk_parquet, ZONES_DIR / crosswalk_parquet.name)
    shutil.copy2(joined_parquet, ZONES_DIR / joined_parquet.name)
    data_path = ZONES_DIR / zones_parquet.name
    foreign_path = ZONES_DIR / foreign_parquet.name
    crosswalk_path = ZONES_DIR / crosswalk_parquet.name
    joined_path = ZONES_DIR / joined_parquet.name

    default_spec = next(s for s in style_specs if s["default"])
    thumb_path = ZONES_DIR / "thumbnail.png"
    thumb_lib.render_thumbnail(ZONES_DIR / "styles" / default_spec["file"], joined_path, thumb_path)
    log(ZONES_ID, f"thumbnail rendered from {default_spec['file']}")

    row_count = len(zones)
    bbox = list(zones.total_bounds)
    n_low = crosswalk_report["low_confidence_count"]

    extra_assets = {
        "foreign-zones": stac_lib.data_asset(
            foreign_path, "FAF5 foreign zone reference (no geometry)",
            row_count=len(foreign), primary_geometry=None, key="foreign-zones",
            description=(
                "The 8 foreign region codes (801-808) FAF5 assigns "
                "import/export flows to or from. ORNL/FHWA publish no "
                "polygon for these; see README Limitations."
            ),
        )[1],
        "crosswalk": stac_lib.data_asset(
            crosswalk_path, "County-to-zone crosswalk (official, spatial fallback for Connecticut)",
            row_count=len(crosswalk), primary_geometry=None, key="crosswalk",
            description=(
                "One row per TIGER/Line county, giving the FAF5 zone it "
                "belongs to. Composed from two publisher-authored tables "
                "(Census's county-to-CFS-area list and ORNL's own "
                "CFS-area-to-FAF5-zone-id key) for every county that "
                "table covers; falls back to a spatial largest-overlap "
                "derivation, kept in `coverage_pct`, only for "
                "Connecticut's 9 planning regions, which post-date that "
                "table. See AGENTS.md."
            ),
        )[1],
        "data-flows-joined": stac_lib.data_asset(
            joined_path, "FAF5 zones joined to outbound-flow aggregates (GeoParquet)",
            row_count=row_count,
            description=(
                "The same 132 zones with outbound freight value/tons "
                f"({latest_year}), the 2050 forecast and derived growth "
                "percent, and the dominant outbound commodity -- the "
                "source this collection's PMTiles and map styles are "
                "built from."
            ),
        )[1],
    }
    extra_assets["foreign-zones"]["table:columns"] = [
        {"name": "faf_zone", "type": "string", "description": "3-digit FAF5 foreign zone code (801-808)."},
        {"name": "faf_zone_name", "type": "string", "description": "Official FAF5 foreign zone name."},
    ]
    extra_assets["crosswalk"]["table:columns"] = [
        {"name": "county_geoid", "type": "string", "description": "5-digit TIGER/Line county GEOID."},
        {"name": "county_name", "type": "string", "description": "TIGER/Line county NAMELSAD."},
        {"name": "faf_zone", "type": "string", "description": "The FAF5 domestic zone this county belongs to, per `crosswalk_source`."},
        {"name": "faf_zone_name", "type": "string", "description": "That zone's official long name."},
        {"name": "crosswalk_source", "type": "string", "description": "Derived. \"official\" (composed from Census's and ORNL's own published tables) or \"spatial-fallback\" (Connecticut's 9 planning regions only; see AGENTS.md)."},
        {"name": "coverage_pct", "type": "double", "description": "Derived. The winning zone's share of the county's own area by spatial overlap, 0-100 -- always computed, used as the zone for `spatial-fallback` rows and as a validation cross-check for `official` rows."},
    ]

    stac_lib.write_collection(
        sub_catalog=SUB_CATALOG, collection_id=ZONES_ID,
        title="FAF5 zones",
        description=_zones_description(row_count, latest_year, crosswalk_report),
        keywords=["freight", "FAF5", "zones", "CFS areas", "transportation", "logistics", "crosswalk"],
        bbox=bbox,
        temporal=("2017-01-01T00:00:00Z", None),
        row_count=row_count,
        columns=_zones_columns(n_low),
        data_path=data_path,
        data_title="FAF5 domestic zones, GeoParquet (polygons)",
        data_description=(
            "The 132 domestic zones alone: id, official name and area. "
            "No flow-derived columns; see the data-flows-joined asset for "
            "the columns the map styles use."
        ),
        pmtiles_path=pmtiles_path,
        pmtiles_title="FAF5 zones (flows-joined), PMTiles (layer: zones)",
        pmtiles_description=(
            "Vector tiles of the zones-flows-joined copy, carrying the "
            "outbound value/tons, 2050 growth and dominant-commodity "
            "properties the three named styles use."
        ),
        thumbnail_description="US zones shaded by outbound freight value, the default style.",
        styles=style_specs,
        extra_assets=extra_assets,
        extra_fields={
            "faf5:zones_crosswalk": crosswalk_report,
            "faf5:latest_year": latest_year,
        },
    )

    body = _zones_readme_body(row_count, latest_year, crosswalk_report, bbox)
    readme_lib.write_readme(SUB_CATALOG, ZONES_ID, body)
    _write_zones_agents_md(row_count, latest_year, crosswalk_report, con)
    con.close()
    log(ZONES_ID, "build complete: zones + crosswalk + foreign reference + flows-joined + 3 styles + docs")
    return {
        "zones_gdf": zones, "zones_path": data_path, "joined_path": joined_path,
        "crosswalk_report": crosswalk_report,
    }


def _zones_columns(n_low: int) -> list:
    return [
        {"name": "faf_zone", "type": "string", "description": "3-digit FAF5 domestic zone code (011-560). Primary key."},
        {"name": "faf_zone_name", "type": "string", "description": "Official FAF5 long name, decoded from ORNL's FAF5_metadata.xlsx."},
        {"name": "faf_zone_name_short", "type": "string", "description": "Official FAF5 short name, same source."},
        {"name": "cfs_area_name", "type": "string", "description": "The 2017 Commodity Flow Survey area name NTAD's own service carries (informational; faf_zone_name is the decoded official name)."},
        {"name": "sample_county_geoid", "type": "string", "description": "One representative TIGER county GEOID NTAD's own service carries per zone -- not a full membership list. See the crosswalk asset for every county in this zone."},
        {"name": "land_area_sqm", "type": "int64", "description": "Land area, square meters, as NTAD publishes it (its own ALAND field)."},
        {"name": "water_area_sqm", "type": "int64", "description": "Water area, square meters (AWATER)."},
        {"name": "intptlat", "type": "double", "description": "Zone internal point latitude, as NTAD publishes it. Used by faf5_flows' top-flows line assets as the zone's representative point."},
        {"name": "intptlon", "type": "double", "description": "Zone internal point longitude."},
        {"name": "geometry", "type": "geometry", "description": "Zone polygon, OGC:CRS84, as published by NTAD's live feature service."},
        {"name": "bbox", "type": "struct", "description": "Derived. GeoParquet 1.1 bounding-box covering column."},
    ]


def _zones_description(row_count: int, latest_year: int, crosswalk_report: dict) -> str:
    body = (
        f"The {row_count} domestic zones of the FHWA/BTS [Freight "
        f"Analysis Framework, version 5](https://faf.ornl.gov/faf5/) "
        f"(FAF5): metro Commodity Flow Survey areas and state remainders, "
        f"carried over unchanged from the 2017 CFS geography. A "
        f"`county_geoid` crosswalk ({crosswalk_report['official_count']} "
        f"counties from publisher-authored tables, "
        f"{crosswalk_report['spatial_fallback_count']} Connecticut "
        f"planning regions from a spatial fallback; "
        f"{crosswalk_report['matched']}/{crosswalk_report['n_counties']} "
        f"TIGER counties matched overall) and a geometry-free foreign-zone "
        f"reference table (8 codes FAF5 uses for import/export origins "
        f"and destinations) ship as additional assets. A flows-joined "
        f"copy carries outbound freight value/tons ({latest_year}), a "
        f"2050 growth forecast and each zone's dominant outbound "
        f"commodity, the columns the three named map styles use. Read "
        f"the [AGENTS.md](AGENTS.md) guide for the crosswalk's measured "
        f"coverage and the territories it does not reach."
    )
    return meta_lib.render_description(meta_lib.load_metadata(SUB_CATALOG, ZONES_ID), body)


def _zones_readme_body(row_count: int, latest_year: int, crosswalk_report: dict, bbox: list) -> str:
    low_rows = "\n".join(
        f"| {geoid} | {name} | {zone} | {pct}% |"
        for geoid, name, zone, pct in crosswalk_report["low_confidence_examples"]
    )
    crosswalk_url = (
        "https://data.source.coop/portolan-mirrors/us-federal-data/"
        "transport/faf5_zones/faf5_zones_county_crosswalk.parquet"
    )
    crosswalk_matched_check = readme_lib.claim_check(
        "faf5-zones-crosswalk-matched",
        f"SELECT count(*) AS n FROM read_parquet('{crosswalk_url}') "
        f"HAVING n != {crosswalk_report['matched']};",
    )
    crosswalk_source_check = readme_lib.claim_check(
        "faf5-zones-crosswalk-source-split",
        "SELECT crosswalk_source, count(*) AS n FROM "
        f"read_parquet('{crosswalk_url}') GROUP BY crosswalk_source "
        f"HAVING (crosswalk_source = 'official' AND n != {crosswalk_report['official_count']}) "
        "OR (crosswalk_source = 'spatial-fallback' AND n != "
        f"{crosswalk_report['spatial_fallback_count']});",
    )
    return f"""
The {row_count} domestic zones of the FHWA/BTS [Freight Analysis
Framework, version 5](https://faf.ornl.gov/faf5/) (FAF5): metro
[Commodity Flow Survey](https://www.census.gov/programs-surveys/cfs.html)
areas and state remainders. The National Transportation Atlas Database
(NTAD) item for this layer states the geometry was "created from 2017
base year data" and that "the 2017 Commodity Flow Survey (CFS) contains
132 zones... directly carried over to geography definitions for FAF
(Version 5)" -- these boundaries have not changed since the 2017 CFS,
regardless of which FAF5.x release the flow tables in this catalog come
from. `faf5_flows`' `dms_orig`/`dms_dest` and `faf5_network`'s `faf_zone`
column both key to this collection's `faf_zone`.

## Zone-to-county crosswalk

BTS's "FAF5 Experimental County-Level Estimates" product
(https://www.bts.gov/faf/county) is a different product (county-level
flow *estimates*, not a zone membership table) and its own download
page 403s every automated client, not just this builder's -- a
site-wide bot block, not evidence that no official crosswalk exists.
An official crosswalk does: the `crosswalk` asset is composed from two
publisher-authored tables -- the Census Bureau's own county-to-CFS-area
list and ORNL's own CFS-area-to-FAF5-zone-id key (both linked from
AGENTS.md) -- for every county those tables cover, falling back to a
spatial largest-overlap derivation only for Connecticut's 9 planning
regions (post-2017 geography the 2017-CFS-based official tables cannot
resolve; see Limitations). Measured: **{crosswalk_report['official_count']}**
counties from the official tables and
**{crosswalk_report['spatial_fallback_count']}** from the spatial
fallback, **{crosswalk_report['matched']}/{crosswalk_report['n_counties']}**
TIGER counties matched overall; the **{crosswalk_report['unmatched_count']}**
unmatched counties are entirely outside FAF5's domestic zone geometry
(Puerto Rico, the US Virgin Islands, American Samoa, Guam and the
Northern Mariana Islands -- see Limitations). Validation: every one of
the **{crosswalk_report['agree_count']}** counties both methods cover
agree on the winning zone ({crosswalk_report['disagree_count']}
disagreements). **{crosswalk_report['low_confidence_count']}** counties'
official zone has under 90% *spatial* coverage -- the 10 lowest:

| County | Name | Zone | Coverage |
|---|---|---|---:|
{low_rows}

Low coverage here does not mean a wrong zone: 17 of these 18 are
Florida coastal counties whose TIGER polygon includes water area the
FAF5 zone polygon excludes, diluting the coverage percentage without
changing which zone is correct -- confirmed, since all 17 are official
rows that also agree with the spatial method. The 18th is the one
Connecticut spatial-fallback row below 90%.
{crosswalk_matched_check}
{crosswalk_source_check}

## Foreign zones

FAF5 also assigns import/export flows to 8 foreign region codes
(801-808: Canada, Mexico, Rest of Americas, Europe, Africa, SW & Central
Asia, Eastern Asia, SE Asia & Oceania). ORNL/FHWA publish no shape for
these -- they are country/continent aggregates, not zones with
boundaries -- so they ship as a small geometry-free `foreign-zones`
reference asset instead of being folded into this collection's polygons.

## Quick Start

```sql
INSTALL spatial; LOAD spatial;
SELECT faf_zone, faf_zone_name, outbound_value_latest, growth_pct_2050
FROM read_parquet('{PUBLIC_BASE}/{SUB_CATALOG}/{ZONES_ID}/faf5_zones_flows_joined.parquet')
ORDER BY outbound_value_latest DESC LIMIT 10;
```

## Suggested uses

{meta_lib.render_suggested_uses(meta_lib.load_metadata(SUB_CATALOG, ZONES_ID))}

Beyond those attested uses: joining `faf5_flows` origin/destination zone
codes to real geometry for mapping; joining the `crosswalk` asset's
`county_geoid` to county-level economic data elsewhere in this catalog
(`economy/qcew_county`, `economy/bea_regional_accounts`) for a
freight-vs-economy comparison at the zone level.

## Limitations

**This is modeled, estimated data, not an observed count** -- true of
every FAF5 collection in this catalog. **Connecticut** is this
crosswalk's one genuinely shaky area: Census's and ORNL's own published
tables enumerate the legacy 8 Connecticut counties (2017-CFS vintage),
but the TIGER vintage this catalog pins now ships Connecticut's 9
planning regions instead (effective 2022; the same county-to-region
switch documented catalog-wide, e.g. `economy/qcew_county`'s AGENTS.md),
which have no official-table row at all. Those 9 rows fall back to this
builder's own spatial largest-overlap derivation, which can disagree
with how FHWA itself would allocate a region spanning parts of more
than one legacy county. FAF5's domestic zone geometry covers only the 50 states and the District
of Columbia: Puerto Rico, the US Virgin Islands, American Samoa, Guam
and the Northern Mariana Islands have no FAF5 zone at all, measured
directly (every TIGER county in those territories overlaps zero FAF5
zone polygons). The measured spatial extent is
[{bbox[0]:.4f}, {bbox[1]:.4f}, {bbox[2]:.4f}, {bbox[3]:.4f}] (lon/lat);
Alaska's Aleutian chain crosses the antimeridian, which is why the
eastern edge of that bbox is {bbox[2]:.2f}, the largest positive
longitude in the data, rather than -180.
""".strip()


def _write_zones_agents_md(row_count: int, latest_year: int, crosswalk_report: dict, con) -> None:
    data_url = f"{PUBLIC_BASE}/{SUB_CATALOG}/{ZONES_ID}"
    top_value = con.execute(
        "SELECT faf_zone_name, outbound_value_latest FROM z "
        "WHERE outbound_value_latest IS NOT NULL "
        "ORDER BY outbound_value_latest DESC LIMIT 5"
    ).fetchall()
    top_rows = "\n".join(f"| {name} | {v:,.0f} |" for name, v in top_value)
    unmatched_rows = "\n".join(f"- {ex}" for ex in crosswalk_report["unmatched_examples"])
    text = f"""# Agent guide: FAF5 zones

Polygons, {row_count} domestic zones, 2017 Commodity Flow Survey
geography. GeoParquet 1.1, OGC:CRS84, Hilbert-sorted, zstd. Public
domain.

Data: `{data_url}/faf5_zones.parquet`
Flows-joined (what the map styles use): `{data_url}/faf5_zones_flows_joined.parquet`
Crosswalk: `{data_url}/faf5_zones_county_crosswalk.parquet`
Foreign zones (no geometry): `{data_url}/faf5_foreign_zones.parquet`

## Keys

| Column | Use |
|---|---|
| `faf_zone` | 3-digit FAF5 domestic zone code. Primary key here; the join target for `faf5_flows.dms_orig`/`dms_dest` and `faf5_network.faf_zone`. |
| `county_geoid` (crosswalk asset) | 5-digit TIGER/Line county GEOID; joins many-to-one to `faf_zone`, from publisher-authored tables for {crosswalk_report['official_count']} counties and a spatial fallback for Connecticut's {crosswalk_report['spatial_fallback_count']} planning regions (see Quirks). |

## Official sources for the crosswalk

- ORNL's own CFS-area-code-to-FAF5-zone-id key, linked from the live
  FAF5 page: https://faf.ornl.gov/faf5/data/CFS%20area%20code%20-%20FAF5%20zone%20id.xlsx
- The Census Bureau's own county-to-CFS-metro-area list (sheet
  `CFSAreas`, columns `CFS17_AREA` composed with the key above):
  https://www2.census.gov/programs-surveys/cfs/technical-documentation/geographies/list2022.xlsx

BTS's "FAF5 Experimental County-Level Estimates" product
(https://www.bts.gov/faf/county) is a different product (county-level
flow *estimates*) and its download page 403s every automated client --
a site-wide bot block, not evidence no official crosswalk exists.

## Quirks a query will hit

- **Connecticut is the one genuinely shaky spot.** The official tables
  above enumerate the legacy 8 Connecticut counties (2017-CFS vintage);
  the TIGER vintage this catalog pins ships Connecticut's 9 planning
  regions instead (effective 2022 -- the same quirk documented
  catalog-wide, e.g. `economy/qcew_county`'s AGENTS.md). Those 9 rows
  have no official-table row and fall back to this builder's own
  spatial largest-overlap derivation (`crosswalk_source =
  'spatial-fallback'`).
- **No territory coverage.** {crosswalk_report['unmatched_count']} TIGER
  counties overlap zero FAF5 zone polygons (20 shown of
  {crosswalk_report['unmatched_count']}):
{unmatched_rows}
- **{crosswalk_report['low_confidence_count']} counties'** zone has
  under 90% *spatial* coverage (measured against `coverage_pct`), 17 of
  them Florida coastal counties whose TIGER polygon includes water area
  the FAF5 zone polygon excludes -- low coverage there does not mean a
  wrong zone: every one of those 17 is an `official`-sourced row that
  also agrees with the spatial method. The 18th is the one Connecticut
  `spatial-fallback` row below 90%, which has no official source to
  cross-check against.
- `outbound_value_latest`/`outbound_tons_latest`/`growth_pct_2050`/
  `dominant_commodity_code` live only on the **flows-joined** asset, not
  the plain `faf5_zones.parquet`; they are this builder's own aggregate
  of `faf5_flows`, summed across every commodity and mode with
  `dms_orig` equal to this zone (which includes the entry leg of an
  import and the domestic leg of an export, not only purely domestic
  trade_type=1 flows) -- a derived convention, not a FAF5-published
  column.
- The 8 foreign zone codes (801-808) never appear in this collection's
  polygon data at all; they are a separate, geometry-free reference
  table.

## Recipes (all run against this release's output)

Top zones by outbound freight value:

```sql
INSTALL spatial; LOAD spatial;
SELECT faf_zone, faf_zone_name, outbound_value_latest
FROM read_parquet('{data_url}/faf5_zones_flows_joined.parquet')
ORDER BY outbound_value_latest DESC LIMIT 5;
```

Result:

| Zone | Outbound value ({latest_year}, $M) |
|---|---:|
{top_rows}

Every TIGER county in one FAF5 zone:

```sql
SELECT county_geoid, county_name, coverage_pct
FROM read_parquet('{data_url}/faf5_zones_county_crosswalk.parquet')
WHERE faf_zone = '129'
ORDER BY coverage_pct DESC;
```

Zones a county-level dataset elsewhere in this catalog can join through:

```sql
INSTALL spatial; LOAD spatial;
SELECT c.county_geoid, c.faf_zone, z.outbound_value_latest
FROM read_parquet('{data_url}/faf5_zones_county_crosswalk.parquet') c
JOIN read_parquet('{data_url}/faf5_zones_flows_joined.parquet') z
  ON c.faf_zone = z.faf_zone
LIMIT 10;
```

## How this file was built

`tools/build_faf5.py` queries BTS's live NTAD "Regions" ArcGIS feature
service for all 132 domestic zone features (`f=geojson`,
`resultRecordCount=2000`, one request), decodes `faf_zone_name`/
`faf_zone_name_short` from ORNL's own FAF5_metadata.xlsx rather than the
service's own name fields, then runs `gpio sort hilbert --add-bbox
--geoparquet-version 1.1 --compression zstd`. The county crosswalk comes
from `geopandas.overlay(counties, zones, how="intersection")` in
EPSG:6933 (world equal-area), taking the largest-intersection zone per
county. The flows-joined copy merges this collection's zones onto
`faf5_flows`' own outbound aggregates (see that collection's AGENTS.md)
and is written and tiled the same way, with `--no-collapse` (full-US
polygon coverage, the same override economy/qcew_county uses).

## Related collections

- `transport/faf5_flows` (built, same catalog): the zone-to-zone flow
  table this collection's `faf_zone` keys.
- `transport/faf5_network` (built, same catalog): the highway network,
  whose `faf_zone` column also keys to this collection's `faf_zone`.
- [us-census-tiger]({tiger_lib.tiger_base_url()}/catalog.json): the
  `county` geometry the crosswalk asset is derived against.
"""
    (ZONES_DIR / "AGENTS.md").write_text(text.strip() + "\n")


# ======================================================================
# faf5_flows
# ======================================================================
def _faf5_partition_list_expr(base_url: str, years: list, filename: str) -> str:
    """The same ``read_parquet(list_transform(...), hive_partitioning =
    true)`` idiom as ``lib.readme.partition_list_expr``, over an explicit
    year list rather than a contiguous ``generate_series(start, end)``.

    FAF5's own years are not contiguous: annual estimates 2017-2024, then
    a gap, then decadal forecasts 2030/2035/2040/2045/2050.
    ``generate_series`` would probe nonexistent years like 2025 in
    between and fail with "no files found." A local helper over a literal
    year list, not a change to the shared (contiguous-only) lib helper,
    is this collection's own fix for its own non-uniform year spacing.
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
    """``lib.readme.partition_glob_query``'s pretty-printed form, over
    the same explicit, non-contiguous year list as
    ``_faf5_partition_list_expr`` above."""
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
    """Zone-centroid-to-zone-centroid lines for `year`, domestic flows
    only (trade_type=1; import/export legs touch a foreign zone with no
    point geometry, see faf5_zones Limitations). One row per
    origin/destination pair, the dominant mode by value attached."""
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


def _flows_style_docs(top_flows_pmtiles: str, pipeline_pmtiles: str) -> dict:
    source_id, layer = "top_flows", "top_flows"
    attribution = "FAF5 (BTS/FHWA/ORNL), public domain"
    portolan_collection = f"{SUB_CATALOG}/{FLOWS_ID}"
    width = ["interpolate", ["linear"], ["get", "value"], 0, 0.4, 1000, 1.5, 20000, 4, 100000, 10]

    top_flows = styles_lib.style_doc(
        top_flows_pmtiles, "Top flows by mode", [
            line_layer(layer, source_id, layer,
                       color=styles_lib.match("dominant_mode", MODE_COLORS, fallback="#9aa0a6"),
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
        description=f"Top 500 FAF5 domestic zone-to-zone flows by value, {LATEST_ANNUAL_YEAR}",
        attribution="FAF5 (BTS/FHWA/ORNL), public domain",
        include=["dms_orig", "dms_dest", "orig_zone_name", "dest_zone_name",
                 "dominant_mode", "dominant_mode_description", "value", "tons", "year"],
    )
    log(FLOWS_ID, f"tylertoo (top-flows): {tile_stats1}")

    pipe_pmtiles = FLOWS_DIR / "faf5_pipeline_crude.pmtiles"
    tile_stats2 = tiles_lib.tylertoo(
        pipeline_parquet, pipe_pmtiles, layer="pipeline_crude",
        name="FAF5 crude petroleum by pipeline",
        description=f"FAF5 domestic crude petroleum (SCTG2 16) pipeline flows, {LATEST_ANNUAL_YEAR}",
        attribution="FAF5 (BTS/FHWA/ORNL), public domain",
        include=["dms_orig", "dms_dest", "orig_zone_name", "dest_zone_name", "value", "tons", "year"],
    )
    log(FLOWS_ID, f"tylertoo (pipeline-crude): {tile_stats2}")

    style_docs = _flows_style_docs(top_pmtiles.name, pipe_pmtiles.name)
    styles_lib.write_style_files(FLOWS_DIR, style_docs)
    style_specs = [
        {"file": "top-flows.json", "title": "Top flows by mode", "default": True,
         "description": (
             f"The top 500 domestic zone-to-zone flows by value "
             f"({LATEST_ANNUAL_YEAR}), drawn as lines between zone "
             "internal points, colored by each pair's dominant mode and "
             "widened by value."
         )},
        {"file": "pipeline-crude.json", "title": "Crude petroleum by pipeline", "default": False,
         "description": (
             f"Every domestic crude-petroleum (SCTG2 16) pipeline flow "
             f"({LATEST_ANNUAL_YEAR}), not limited to a top-N cutoff."
         )},
    ]

    import shutil
    latest_part = next(p for p in partitions if p["year"] == LATEST_ANNUAL_YEAR)
    shutil.copy2(top_flows_parquet, FLOWS_DIR / top_flows_parquet.name)
    shutil.copy2(pipeline_parquet, FLOWS_DIR / pipeline_parquet.name)

    default_spec = next(s for s in style_specs if s["default"])
    thumb_path = FLOWS_DIR / "thumbnail.png"
    thumb_lib.render_thumbnail(
        FLOWS_DIR / "styles" / default_spec["file"], FLOWS_DIR / top_flows_parquet.name, thumb_path,
    )
    log(FLOWS_ID, f"thumbnail rendered from {default_spec['file']}")

    extra_assets = _flows_partition_assets(partitions)
    extra_assets["data-top-flows"] = stac_lib.data_asset(
        FLOWS_DIR / top_flows_parquet.name, "Top 500 flows by value, zone-centroid lines (GeoParquet)",
        row_count=len(top_flows),
        description=(
            "Derived display asset: lines between FAF5 zone internal "
            "points for the top 500 domestic flows by value, "
            f"{LATEST_ANNUAL_YEAR}, with the dominant mode by value "
            "attached. See AGENTS.md for why this lives on faf5_flows "
            "rather than as its own collection."
        ),
    )[1]
    extra_assets["data-pipeline-crude"] = stac_lib.data_asset(
        FLOWS_DIR / pipeline_parquet.name, "Crude petroleum by pipeline, zone-centroid lines (GeoParquet)",
        row_count=len(pipeline),
        description="Every domestic crude-petroleum pipeline flow as a zone-centroid line, the same year.",
    )[1]
    # The pipeline-crude style tiles a second PMTiles file
    # (faf5_pipeline_crude.pmtiles), separate from the "pmtiles" key
    # above (faf5_top_flows.pmtiles). write_collection only registers
    # one PMTiles asset by itself, so this one needs its own entry here
    # or it stays unregistered even though styles/pipeline-crude.json
    # already points a style at it.
    pipe_layers = tiles_lib.pmtiles_layers(pipe_pmtiles)
    extra_assets["pmtiles-pipeline-crude"] = {
        "href": f"./{pipe_pmtiles.name}",
        "type": "application/vnd.pmtiles",
        "title": "FAF5 crude petroleum by pipeline, PMTiles (layer: pipeline_crude)",
        "description": "The pipeline-crude style's own tiles. See the pmtiles asset for the default style's tiles.",
        # "data" alongside "visual": lib.readme's Files table lists every
        # asset with role "data" plus the one asset literally keyed
        # "pmtiles" (the default-style tiles registered by
        # write_collection itself). Without "data" here this second
        # PMTiles file would stay invisible in that table, the same gap
        # that left it unregistered before this fix.
        "roles": ["visual", "data"],
        "file:size": pipe_pmtiles.stat().st_size,
        "file:checksum": checksum(pipe_pmtiles),
        "pmtiles:layers": list(pipe_layers),
    }

    bbox = list(top_flows.total_bounds)
    columns = _flows_columns()

    stac_lib.write_collection(
        sub_catalog=SUB_CATALOG, collection_id=FLOWS_ID,
        title="FAF5 flows",
        description=_flows_description(total_rows, partitions, release),
        keywords=["freight", "FAF5", "commodity flows", "SCTG2", "mode", "transportation", "logistics", "forecast"],
        bbox=bbox,
        temporal=(f"{ALL_YEARS[0]}-01-01T00:00:00Z", f"{ALL_YEARS[-1]}-12-31T00:00:00Z"),
        row_count=total_rows,
        columns=columns,
        data_path=latest_part["path"],
        data_title=f"FAF5 flows, year={LATEST_ANNUAL_YEAR} partition, Parquet (no geometry)",
        data_description=(
            "One Hive year= partition shown as the 'data' key; every "
            "partition is listed under its own data-<year> key. "
            "Geometry-free; join on dms_orig/dms_dest to faf5_zones. See "
            "AGENTS.md for the partition-list query across every year."
        ),
        pmtiles_path=top_pmtiles,
        pmtiles_title="FAF5 top flows, PMTiles (layer: top_flows)",
        pmtiles_description="The default style's top-500-by-value lines. See the pipeline-crude PMTiles asset for the second style's own tiles.",
        thumbnail_description="Top 500 US freight flows by value, colored by dominant mode.",
        styles=style_specs,
        extra_assets=extra_assets,
        primary_geometry=None,
        partition={
            "scheme": "hive",
            "keys": [{
                "name": "year", "type": "int32",
                "description": "Calendar year of the flow (annual, or a "
                                "forecast year for a forecast release).",
            }],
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

    body = _flows_readme_body(total_rows, partitions, len(top_flows), len(pipeline))
    readme_lib.write_readme(SUB_CATALOG, FLOWS_ID, body)
    top_mode_code, top_mode_name, top_mode_value = con.execute(
        f"SELECT dms_mode, dms_mode_description, sum(value) AS v "
        f"FROM read_parquet('{latest_part['path'].as_posix()}') "
        f"WHERE trade_type = 1 GROUP BY 1, 2 ORDER BY v DESC LIMIT 1"
    ).fetchone()
    _write_flows_agents_md(
        total_rows, partitions, top_flows, pipeline,
        top_mode_code, top_mode_name, top_mode_value,
    )
    log(FLOWS_ID, f"build complete: {len(partitions)} year partitions ({total_rows} rows, "
        f"{total_size / 1e9:.2f} GB), 2 derived line assets, 2 styles, docs")
    return {
        "partitions": partitions, "total_rows": total_rows, "total_size": total_size,
        "top_flows_rows": len(top_flows), "pipeline_rows": len(pipeline),
    }


def _flows_partition_href(path: Path) -> str:
    return f"./{path.relative_to(FLOWS_DIR).as_posix()}"


def _flows_partition_assets(partitions: list[dict]) -> dict:
    """One `data-<year>` asset per year, `role: year-partition`, plus a
    corrected `data` key.

    ``lib.stac.data_asset`` builds an href from ``path.name`` alone
    ("./faf5_flows.parquet"), which is wrong for a Hive-partitioned
    collection: every partition shares that filename, only its
    ``year=YYYY/`` directory differs, and ``write_collection``'s own
    primary "data" asset (built from this builder's ``data_path``) would
    otherwise point at a file that does not exist at the collection
    root. Overriding both the per-year and the canonical "data" href with
    the path relative to the collection directory fixes this, the same
    pattern economy/qcew_county's own ``_partition_assets`` uses.
    """
    assets = {}
    for part in partitions:
        key, asset = stac_lib.data_asset(
            part["path"], f"FAF5 flows, year={part['year']} partition",
            row_count=part["row_count"], primary_geometry=None, key=f"data-{part['year']}",
            description=(
                f"One year of FAF5 zone-to-zone freight flows (year="
                f"{part['year']}), {part['row_count']:,} rows: tons, value "
                "and ton-miles by commodity, mode and trade type. Part of "
                "the year-partition series; read them all in one query "
                "with AGENTS.md's partition-list pattern."
            ),
        )
        asset["href"] = _flows_partition_href(part["path"])
        asset["roles"] = ["year-partition"]
        assets[key] = asset
    latest = next(p for p in partitions if p["year"] == LATEST_ANNUAL_YEAR)
    key, asset = stac_lib.data_asset(
        latest["path"], f"FAF5 flows, year={latest['year']} partition, Parquet (no geometry)",
        row_count=latest["row_count"], primary_geometry=None, key="data",
        description=(
            f"The latest annual-estimate year ({latest['year']}) alone, "
            "named here as the collection's canonical data asset. The "
            "whole series is the year-partition assets together; read "
            "them in one query with the partition-list pattern in AGENTS.md."
        ),
    )
    asset["href"] = _flows_partition_href(latest["path"])
    assets["data"] = asset
    return assets


def _flows_columns() -> list:
    descriptions = {
        "dms_orig": "FAF region (or, for an import, the US entry region) where the domestic portion of the shipment begins. Joins to faf5_zones.faf_zone.",
        "dms_dest": "FAF region (or, for an export, the US exit region) where the domestic portion of the shipment ends. Joins to faf5_zones.faf_zone.",
        "fr_orig": "Foreign region of shipment origin (codes 801-808), populated only for imports (trade_type=2). NULL for domestic and export rows.",
        "fr_dest": "Foreign region of shipment destination, populated only for exports (trade_type=3). NULL otherwise.",
        "sctg2": "2-digit Standard Classification of Transported Goods code.",
        "sctg2_description": "Derived. sctg2 decoded from ORNL's own FAF5_metadata.xlsx.",
        "dms_mode": "Mode used between the domestic origin and destination (1 Truck, 2 Rail, 3 Water, 4 Air, 5 Multiple modes & mail, 6 Pipeline, 7 Other and unknown, 8 No domestic mode).",
        "dms_mode_description": "Derived. dms_mode decoded.",
        "fr_inmode": "Mode used between the foreign origin and the US entry region, for an import. NULL otherwise.",
        "fr_inmode_description": "Derived. fr_inmode decoded.",
        "fr_outmode": "Mode used between the US exit region and the foreign destination, for an export. NULL otherwise.",
        "fr_outmode_description": "Derived. fr_outmode decoded.",
        "trade_type": "1 domestic, 2 import, 3 export.",
        "trade_type_description": "Derived. trade_type decoded.",
        "dist_band": "Distance band of the domestic portion of the shipment (1-8; see dist_band_description for the mile ranges).",
        "dist_band_description": "Derived. dist_band decoded.",
        "year": "The Hive partition key: 2017-2024 (annual estimates) or 2030/2035/2040/2045/2050 (decadal forecasts).",
        "tons": "Total weight shipped, thousand tons, ORNL's own unit and label (its FAF5_metadata.xlsx data dictionary says \"Thousand Tons\", not \"short tons\"; this builder does not assume the US short ton ORNL never states).",
        "value": "Total value, million 2017-constant dollars.",
        "current_value": "Total value, million nominal (current-year) dollars. NULL for 2017 and every forecast year: FAF5 does not publish a nominal-dollar figure for the base year or any forecast year -- not a withheld value.",
        "tmiles": "Total ton-miles, million ton-miles. US domestic portion only; for a foreign trade the distance is measured to/from the border, coastal zone, or (for air) the last/first US airport.",
    }
    type_map = {
        "dms_orig": "string", "dms_dest": "string", "fr_orig": "string", "fr_dest": "string",
        "sctg2": "string", "sctg2_description": "string",
        "dms_mode": "int32", "dms_mode_description": "string",
        "fr_inmode": "int32", "fr_inmode_description": "string",
        "fr_outmode": "int32", "fr_outmode_description": "string",
        "trade_type": "int32", "trade_type_description": "string",
        "dist_band": "int32", "dist_band_description": "string",
        "year": "int64", "tons": "double", "value": "double",
        "current_value": "double", "tmiles": "double",
    }
    return [
        {"name": name, "type": type_map[name], "description": descriptions[name]}
        for name in FLOWS_COLUMN_ORDER
    ]


def _flows_description(total_rows: int, partitions: list, release: str) -> str:
    body = (
        f"FHWA/BTS's [Freight Analysis Framework, version 5]"
        f"(https://faf.ornl.gov/faf5/) (FAF5) regional database, release "
        f"{release}: {total_rows:,} rows of zone-to-zone freight tons, "
        f"value and ton-miles by SCTG2 commodity, mode, trade type and "
        f"distance band, for base year {ALL_YEARS[0]}, annual estimates "
        f"through {LATEST_ANNUAL_YEAR}, and decadal forecasts to "
        f"{LATEST_FORECAST_YEAR}. **These are modeled estimates, not "
        f"observed shipments.** Partitioned by year as Hive `year=YYYY` "
        f"directories; two derived zone-centroid line assets (top flows "
        f"by value and mode, and crude-petroleum-by-pipeline) ship as "
        f"additional assets for display. Read the "
        f"[AGENTS.md](AGENTS.md) guide for the partition-list query, the "
        f"import/export zone-code quirks, and the top-flows derivation."
    )
    return meta_lib.render_description(meta_lib.load_metadata(SUB_CATALOG, FLOWS_ID), body)


def _flows_readme_body(total_rows: int, partitions: list, n_top_flows: int, n_pipeline: int) -> str:
    part_rows = "\n".join(f"| {p['year']} | {p['row_count']:,} |" for p in partitions)
    base_url = f"{PUBLIC_BASE}/{SUB_CATALOG}/{FLOWS_ID}"
    glob_query = _faf5_partition_glob_query(base_url, ALL_YEARS, f"{FLOWS_ID}.parquet")
    row_count_check = readme_lib.claim_check(
        "faf5-flows-row-count",
        f"WITH t AS (SELECT count(*) AS n FROM "
        f"{_faf5_partition_list_expr(base_url, ALL_YEARS, f'{FLOWS_ID}.parquet')})"
        f" SELECT n FROM t WHERE n != {total_rows};",
    )
    return f"""
FHWA/BTS's [Freight Analysis Framework, version 5](https://faf.ornl.gov/faf5/)
(FAF5) regional database: zone-to-zone freight tons, value and ton-miles
by [SCTG2](https://www.census.gov/programs-surveys/cfs/technical-documentation/commodity-codes.2012.html)
commodity, mode, trade type and distance band. **FAF5 is a model, not an
observed count** -- read every number here as an estimate. Base year
**{ALL_YEARS[0]}**, annual estimates through **{LATEST_ANNUAL_YEAR}**,
decadal forecasts to **{LATEST_FORECAST_YEAR}**: **{total_rows:,} rows**
total, Hive-partitioned by `year`. Read the [AGENTS.md](AGENTS.md) guide
for the partition-list idiom (plain HTTPS cannot glob a `year=*` path)
and this collection's zone-code and units quirks.
{row_count_check}

## What a row is

One row per origin/destination/commodity/mode/trade-type/distance-band
combination, per year:

| Year | Rows |
|---|---:|
{part_rows}

## Top flows and crude petroleum by pipeline

Two derived lines-between-zone-centroids assets ship on this collection
rather than as their own: `faf5_top_flows.parquet`/`.pmtiles` (the top
500 domestic zone pairs by value, {LATEST_ANNUAL_YEAR}, colored by
dominant mode: **{n_top_flows} lines**) and
`faf5_pipeline_crude.parquet`/`.pmtiles` (every domestic crude-petroleum
pipeline flow, not top-N limited: **{n_pipeline} lines**). They live here
rather than as a fourth collection because they are a display
transformation of this exact table (zone-centroid lines, not a new
source), and rather than as an asset of `faf5_zones` because the lines
and their dominant-mode/value columns come entirely from this
collection's own rows, not from the zones themselves. Both are restricted
to domestic flows (`trade_type=1`): an import or export line would need
to touch a foreign zone's point, and FAF5 publishes no geometry for the
8 foreign zones (see `faf5_zones`' Limitations).

## Quick Start

```sql
-- HTTPS cannot glob a year=* path; this reads one partition.
SELECT dms_orig, dms_dest, sctg2_description, dms_mode_description, value
FROM read_parquet('{base_url}/year={LATEST_ANNUAL_YEAR}/{FLOWS_ID}.parquet')
ORDER BY value DESC LIMIT 10;
```

## Every year in one query

```sql
{glob_query}
```

## Suggested uses

{meta_lib.render_suggested_uses(meta_lib.load_metadata(SUB_CATALOG, FLOWS_ID))}

Beyond those attested uses: tracking a commodity's or mode's growth from
{LATEST_ANNUAL_YEAR} to the 2050 forecast; joining `dms_orig`/`dms_dest`
to `faf5_zones` for mapping; joining the `faf5_zones` crosswalk's
`county_geoid` through to `economy/qcew_county` or
`economy/bea_regional_accounts` to compare freight flow against the
local economy at the zone level (run the join locally; no live
cross-catalog join is published).

## Limitations

**Modeled, not observed**: FAF5 estimates flows from a mix of surveys
(the Commodity Flow Survey foremost), administrative records and
economic models; it is not a census of actual shipments. The data gives
start and end zones, not routes -- `faf5_network`'s truck assignment is
the one FAF5 product in this catalog that does carry a route. `tons` is
thousand tons (ORNL's own label; not stated as short tons) and
`value`/`current_value` are million dollars, as
published; `current_value` (nominal dollars) does not exist for
{ALL_YEARS[0]} or any forecast year in this release, which is a gap in
what FAF5 itself publishes, not a withheld value.
""".strip()


def _write_flows_agents_md(
    total_rows: int, partitions: list, top_flows, pipeline,
    top_mode_code: int, top_mode_name: str, top_mode_value: float,
) -> None:
    base_url = f"{PUBLIC_BASE}/{SUB_CATALOG}/{FLOWS_ID}"
    s3_base = f"{S3_BASE}/{SUB_CATALOG}/{FLOWS_ID}"
    partition_expr = _faf5_partition_list_expr(base_url, ALL_YEARS, f"{FLOWS_ID}.parquet")
    base_year_rows = next(p["row_count"] for p in partitions if p["year"] == ALL_YEARS[0])
    text = f"""# Agent guide: FAF5 flows

Geometry-free table, {total_rows:,} rows, Hive-partitioned as `year=YYYY/`
(base year {ALL_YEARS[0]}, annual estimates through {LATEST_ANNUAL_YEAR},
decadal forecasts to {LATEST_FORECAST_YEAR}). Parquet (no geometry
column), zstd. Two derived zone-centroid line GeoParquet/PMTiles assets
ship alongside the main table (see README). Public domain (US government
work by inference; see this collection's own `.portolan/metadata.yaml`).

One year is one file:
`{base_url}/year={LATEST_ANNUAL_YEAR}/{FLOWS_ID}.parquet`

Every year in one query (HTTPS cannot glob, so build the list):

```sql
SELECT year, count(*) FROM {partition_expr} GROUP BY year ORDER BY year;
```

On object storage (`s3://`, `gs://`, `az://`), `partition:glob` expands
directly, no list needed. Anonymous access to this catalog's own bucket
needs the Source Cooperative gateway's endpoint, not AWS's default one:

<!-- not-runnable -->
```sql
SET s3_endpoint = 'data.source.coop';
SET s3_url_style = 'path';
SELECT year, count(*)
FROM read_parquet('{s3_base}/year=*/{FLOWS_ID}.parquet')
GROUP BY year ORDER BY year;
```

## Keys

| Column | Use |
|---|---|
| `dms_orig` / `dms_dest` | Domestic FAF5 zone codes. Join to `faf5_zones.faf_zone`. For an import, `dms_orig` is the US entry region (not the true foreign origin -- see `fr_orig`); for an export, `dms_dest` is the US exit region. |
| `fr_orig` / `fr_dest` | Foreign zone codes (801-808), populated only on an import/export row respectively. No join target in this catalog: `faf5_zones`' `foreign-zones` asset carries their names but no geometry. |
| `sctg2` + `dms_mode` + `trade_type` + `dist_band` | Together identify the row's commodity/mode/trade/distance slice; all four are coded, decoded into sibling `_description` columns. |
| `year` | The Hive partition key. |

## Quirks a query will hit

- **`dms_orig`/`dms_dest` are not always a true origin/destination.**
  Per ORNL's own data dictionary: for an import, `dms_orig` is "the US
  entry region where an import enters United States," not the shipment's
  real starting point (that's `fr_orig`, a foreign zone). Grouping by
  `dms_orig` to get "outbound freight by zone" (as `faf5_zones`' joined
  copy does) therefore counts an import's entry leg as if it originated
  there -- a defensible convention this catalog documents, not a FAF5
  definition.
- **No route, only start/end zones**, except in `faf5_network`'s
  highway assignment, which is the only FAF5 product in this catalog
  that carries an actual path.
- **`current_value` has real, non-withheld gaps.** It exists only for
  {sorted(CURRENT_VALUE_YEARS)}; every one of the {ALL_YEARS[0]} base-year
  and {FORECAST_YEARS} forecast-year rows (measured: all
  {base_year_rows:,} base-year rows) carries NULL `current_value` because
  FAF5 itself publishes no nominal-dollar figure for those years, not
  because a value was suppressed.
- **Zero vs. NULL**: this builder calls no suppression/NULL-ing routine
  (`tools/lib/nulls.py`) because FAF5 is a model output with no
  disclosure-avoidance codes of the kind BLS QCEW or CDC PLACES use; a
  real zero flow and a cell with no modeled flow are not distinguished
  by FAF5 itself, and this builder passes that through unchanged.
- The two derived line assets (`faf5_top_flows`, `faf5_pipeline_crude`)
  are restricted to `trade_type = 1` (purely domestic) because their
  line endpoints are zone *points*, and the 8 foreign zones carry no
  point geometry in this catalog.
- **SCTG2 12 (gravel) changed mode mid-series.** ORNL's own FAF5.7.1
  release note states this release "reassigns foreign flows of gravel
  (SCTG 12) from pipeline to Other/Unknown or Truck mode; previously,
  small amounts of foreign gravel flows appeared as pipeline shipments
  based on how they were originally coded in administrative records"
  ([faf.ornl.gov/faf5/VersionDescription.aspx](https://faf.ornl.gov/faf5/VersionDescription.aspx)).
  A `dms_mode` trend for gravel that straddles this release reflects a
  recoding, not a real shift in how foreign gravel moves.

## Measured

- {LATEST_ANNUAL_YEAR}'s highest-value mode (domestic flows only) is
  mode {top_mode_code} ({top_mode_name}), ${top_mode_value:,.0f}M.
- {len(top_flows)} lines in the top-flows asset; {len(pipeline)} lines
  in the crude-petroleum-pipeline asset.

## Recipes (all run against this release's output)

Commodity totals for one year:

```sql
SELECT sctg2_description, sum(value) AS value_m, sum(tons) AS tons_k
FROM read_parquet('{base_url}/year={LATEST_ANNUAL_YEAR}/{FLOWS_ID}.parquet')
GROUP BY 1 ORDER BY value_m DESC LIMIT 10;
```

Mode share of value, domestic flows only:

```sql
SELECT dms_mode_description, round(sum(value)) AS value_m
FROM read_parquet('{base_url}/year={LATEST_ANNUAL_YEAR}/{FLOWS_ID}.parquet')
WHERE trade_type = 1
GROUP BY 1 ORDER BY value_m DESC;
```

Growth of one commodity from {LATEST_ANNUAL_YEAR} to {LATEST_FORECAST_YEAR}
(two partitions, unioned):

```sql
SELECT year, sum(value) AS value_m
FROM read_parquet([
  '{base_url}/year={LATEST_ANNUAL_YEAR}/{FLOWS_ID}.parquet',
  '{base_url}/year={LATEST_FORECAST_YEAR}/{FLOWS_ID}.parquet'
])
WHERE sctg2 = '16'
GROUP BY 1 ORDER BY 1;
```

The top-flows line asset:

```sql
INSTALL spatial; LOAD spatial;
SELECT orig_zone_name, dest_zone_name, dominant_mode_description, value
FROM read_parquet('{base_url}/faf5_top_flows.parquet')
ORDER BY value DESC LIMIT 5;
```

## How this file was built

`tools/build_faf5.py` loads the FAF5.7.1 regional-database CSV into
DuckDB with explicit `VARCHAR` types on every zone-code column (a
zero-padded code like `"011"` or `"020"` would otherwise be read as a
bare integer, losing its leading zero), decodes every code column from
ORNL's own FAF5_metadata.xlsx, and writes one `year=YYYY/{FLOWS_ID}.parquet`
per year via DuckDB `COPY ... ORDER BY dms_orig, dms_dest, sctg2,
dms_mode`. The two line assets build a LineString between each pair's
`faf5_zones.intptlat`/`intptlon` internal points, then run `gpio sort
hilbert --add-bbox --geoparquet-version 1.1 --compression zstd` the same
as every other geometry asset in this catalog.

## Related collections

- `transport/faf5_zones` (built, same catalog): the zone geometry
  `dms_orig`/`dms_dest` join to, and the source of the two line assets'
  endpoint coordinates.
- `transport/faf5_network` (built, same catalog): FHWA's truck-tonnage
  assignment of (a subset of) this same freight to actual highway links.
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
    merged["faf_zone"] = merged["FAFZONE"].astype("Int64").astype(str).replace({"<NA>": None})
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
    # Every doc using this number says "at least one of the three model
    # years" (2017, 2022, 2050); counting only tot_tons_2022 undercounted
    # it (measured: 315,895 on tot_tons_2022 alone vs. 316,070 on any of
    # the three), since some links carry an assigned 2017 or 2050 value
    # with no 2022 one.
    n_with_tonnage = con.execute(
        "SELECT count(*) FROM n WHERE tot_tons_2017 IS NOT NULL "
        "OR tot_tons_2022 IS NOT NULL OR tot_tons_2050 IS NOT NULL"
    ).fetchone()[0]
    row_count = con.execute("SELECT count(*) FROM n").fetchone()[0]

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
        description="FAF5 highway network with FHWA's assigned truck tonnage, 2017/2022/2050",
        attribution="FAF5 (BTS/FHWA/ORNL), public domain",
        include=include_props,
    )
    log(NETWORK_ID, f"tylertoo: {tile_stats}")

    style_docs = _network_style_docs(pmtiles_path.name, stats)
    styles_lib.write_style_files(NETWORK_DIR, style_docs)
    style_specs = [
        {"file": "truck-tonnage.json", "title": "Truck tonnage (2022)", "default": True,
         "description": (
             "Sequential plum/magenta line color and width by FHWA's "
             "assigned total truck tonnage, 2022; a thin grey line "
             "underneath catches every link with no assigned truck "
             "volume at all."
         )},
        {"file": "tonnage-growth.json", "title": "Truck tonnage growth 2017-2050", "default": False,
         "description": (
             "Diverging line color (plum/magenta shrinking, teal "
             "growing, zero-anchored) by the change in assigned truck "
             "tonnage from 2017 to the 2050 forecast, width by the size "
             "of that change."
         )},
    ]

    import shutil
    shutil.copy2(network_parquet, NETWORK_DIR / network_parquet.name)
    data_path = NETWORK_DIR / network_parquet.name

    default_spec = next(s for s in style_specs if s["default"])
    thumb_path = NETWORK_DIR / "thumbnail.png"
    thumb_lib.render_thumbnail(NETWORK_DIR / "styles" / default_spec["file"], data_path, thumb_path)
    log(NETWORK_ID, f"thumbnail rendered from {default_spec['file']}")

    bbox = list(out.total_bounds)
    top_corridors = con.execute(
        "SELECT road_name, state, tot_tons_2022 FROM n "
        "WHERE tot_tons_2022 IS NOT NULL ORDER BY tot_tons_2022 DESC LIMIT 10"
    ).fetchall()

    stac_lib.write_collection(
        sub_catalog=SUB_CATALOG, collection_id=NETWORK_ID,
        title="FAF5 network",
        description=_network_description(row_count, n_with_tonnage, top_corridors),
        keywords=["freight", "FAF5", "highway network", "truck flows", "NHS", "transportation", "logistics"],
        bbox=bbox,
        temporal=("2017-01-01T00:00:00Z", "2050-01-01T00:00:00Z"),
        row_count=row_count,
        columns=_network_columns(),
        data_path=data_path,
        data_title="FAF5 highway network, GeoParquet (lines)",
        data_description=(
            "One row per network link, with FHWA's assigned total truck "
            "tonnage and trips for 2017, 2022 and 2050 joined on by link "
            "id. See AGENTS.md for the per-commodity breakdown this "
            "collection does not carry (it lives in faf5_flows)."
        ),
        pmtiles_path=pmtiles_path,
        pmtiles_title="FAF5 network, PMTiles (layer: network)",
        pmtiles_description="Vector tiles of the network links, carrying the properties the two named styles use.",
        thumbnail_description="US highway network shaded by assigned 2022 truck tonnage, the default style.",
        styles=style_specs,
        extra_fields={
            "faf5:assignment_years": sorted(ASSIGNMENT_YEAR_SUFFIX),
            "faf5:links_with_tonnage": n_with_tonnage,
            "faf5:extracted": now_iso(),
        },
    )

    body = _network_readme_body(row_count, n_with_tonnage, bbox, top_corridors)
    readme_lib.write_readme(SUB_CATALOG, NETWORK_ID, body)
    _write_network_agents_md(row_count, n_with_tonnage, top_corridors, con)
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


def _network_columns() -> list:
    tonnage_desc = (
        "Annual assigned truck tonnage (thousand tons), {dir} direction, "
        "model year {year}, from FHWA's Total Truck Flows assignment "
        "(all commodities, all trade types combined). NULL where this "
        "link carries no assigned truck volume in {year} -- never a "
        "modeled zero."
    )
    trips_desc = (
        "Daily assigned truck trips, {dir} direction, model year {year}. "
        "Same NULL convention as the matching tons column."
    )
    descriptions = {
        "link_id": "FAF5 Model network link ID. Primary key; the join target for the assignment-results tonnage/trips columns.",
        "source_id": "The same link ID as NTAD's own feature service publishes it (kept verbatim alongside link_id for traceability).",
        "length_miles": "Link length, miles, as NTAD publishes it.",
        "direction": "NTAD's own directionality code for this link.",
        "road_name": "Road name, as NTAD publishes it.",
        "sign_route": "Signed route number/name, where one exists.",
        "class_code": "NTAD road class code.",
        "class_description": "NTAD's own decoded class description (e.g. 'Interstate', 'Arterial or Major Collector').",
        "state": "Two-letter state postal code.",
        "state_fips": "2-digit state FIPS code.",
        "county_name": "County name as NTAD publishes it (not a FIPS code).",
        "county_fips": "5-digit county FIPS code, as NTAD publishes it (county_fips, not independently verified against TIGER by this builder).",
        "faf_zone": "Derived. The FAFZONE attribute NTAD publishes on this link, re-typed as a zero-padded string matching faf5_zones.faf_zone; NULL where NTAD's own value is absent.",
        "faf_zone_name": "Derived. faf_zone decoded via faf5_zones' own code tables.",
        "functional_class": "NTAD F_Class (functional classification) code.",
        "facility_type": "NTAD Facility_Type code.",
        "nhs_code": "NTAD National Highway System code. Not decoded by this catalog; no verified NHS sub-code table was found during this build.",
        "strahnet_code": "NTAD STRAHNET (Strategic Highway Network) code. Not decoded by this catalog for the same reason.",
        "truck_restriction": "NTAD's own text ('Prohibited', 'Reserved', 'Restrictions') where this link carries a truck restriction; NULL where none applies.",
        "ab_lanes": "Lane count, AB (forward topology) direction.",
        "ba_lanes": "Lane count, BA (reverse topology) direction.",
        "speed_limit": "Posted speed limit, as NTAD publishes it.",
        "toll_type": "NTAD toll-type code, where one applies.",
    }
    # Declarations follow storage, measured with DuckDB's DESCRIBE against
    # the published Parquet file, not the NTAD source schema: several of
    # these columns carry NULLs (a code with no verified sub-code table,
    # a restriction that does not apply), and pandas/pyarrow upcast an
    # int column with any NULL to float64 on the way to Parquet, so the
    # NTAD source's integer codes land here as DOUBLE, not int32/int64.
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
    for year in ASSIGNMENT_YEAR_SUFFIX:
        for d, dname in (("ab", "AB"), ("ba", "BA"), ("tot", "total, both")):
            descriptions[f"{d}_tons_{year}"] = tonnage_desc.format(dir=dname, year=year)
            type_map[f"{d}_tons_{year}"] = "double"
            descriptions[f"{d}_trips_{year}"] = trips_desc.format(dir=dname, year=year)
            type_map[f"{d}_trips_{year}"] = "double"
    descriptions["tonnage_growth_2017_2050"] = "Derived. tot_tons_2050 minus tot_tons_2017; NULL unless both years have an assigned tonnage for this link."
    type_map["tonnage_growth_2017_2050"] = "double"

    cols = [
        {"name": name, "type": type_map[name], "description": descriptions[name]}
        for name in NETWORK_COLUMN_ORDER if name != "geometry"
    ]
    cols.append({"name": "geometry", "type": "geometry", "description": "Link geometry (LineString/MultiLineString), OGC:CRS84, as published by NTAD's live feature service."})
    cols.append({"name": "bbox", "type": "struct", "description": "Derived. GeoParquet 1.1 bounding-box covering column."})
    return cols


def _network_description(row_count: int, n_with_tonnage: int, top_corridors: list) -> str:
    leaders = ", ".join(f"{name} ({state})" for name, state, _ in top_corridors[:3])
    body = (
        f"The FAF5 highway network -- {row_count:,} links -- from FHWA/BTS's "
        f"[Freight Analysis Framework, version 5](https://faf.ornl.gov/faf5/), "
        f"with FHWA's own assigned total truck tonnage and trips for "
        f"2017, 2022 and 2050 joined on by link ID "
        f"({n_with_tonnage:,} of {row_count:,} links carry an assigned "
        f"value for at least one of those years). The heaviest-tonnage "
        f"links in the 2022 assignment include {leaders}. Read the "
        f"[AGENTS.md](AGENTS.md) guide for the per-commodity detail this "
        f"collection does not carry (it lives in faf5_flows) and the "
        f"NULL-vs-zero convention for an unassigned link."
    )
    return meta_lib.render_description(meta_lib.load_metadata(SUB_CATALOG, NETWORK_ID), body)


def _network_readme_body(row_count: int, n_with_tonnage: int, bbox: list, top_corridors: list) -> str:
    base_url = f"{PUBLIC_BASE}/{SUB_CATALOG}/{NETWORK_ID}"
    data_url = f"{base_url}/{NETWORK_ID}.parquet"
    top_rows = "\n".join(
        f"| {name} | {state} | {tons:,.0f} |" for name, state, tons in top_corridors
    )
    row_count_check = readme_lib.claim_check(
        "faf5-network-row-count",
        f"SELECT count(*) AS n FROM read_parquet('{data_url}') HAVING n != {row_count};",
    )
    tonnage_check = readme_lib.claim_check(
        "faf5-network-with-tonnage-count",
        f"SELECT count(*) AS n FROM read_parquet('{data_url}') WHERE "
        "tot_tons_2017 IS NOT NULL OR tot_tons_2022 IS NOT NULL OR "
        f"tot_tons_2050 IS NOT NULL HAVING n != {n_with_tonnage};",
    )
    return f"""
The FAF5 highway network from FHWA/BTS's [Freight Analysis Framework,
version 5](https://faf.ornl.gov/faf5/) (FAF5), with FHWA's own
truck-tonnage assignment joined on. The National Transportation Atlas
Database (NTAD) item for the network itself states it "contains 487,394
link features," all "topologically connected to permit network
pathbuilding and vehicle assignment," covering "the 48 contiguous States
plus the District of Columbia, Alaska, and Hawaii." This collection
carries **{row_count:,} links**; **{n_with_tonnage:,}** of them carry an
assigned truck tonnage/trips value for at least one of the three model
years this builder joined on (2017, 2022, 2050). Read the
[AGENTS.md](AGENTS.md) guide for the `link_id` join key, the
NULL-vs-zero convention, and this collection's commodity-detail scope.
{row_count_check}
{tonnage_check}

## Heaviest 2022 truck-tonnage links (measured)

| Road | State | 2022 total truck tons (thousand) |
|---|---|---:|
{top_rows}

A "CENTROID CONNECTOR" (NTAD class_code 50) is not a real road. It is
the model network's own link from a FAF5 zone's traffic centroid to the
real road network. Its assigned tonnage is the zone's whole loaded
traffic, not traffic on one street, which is why these connectors often
rank above every named road here.

## Quick Start

```sql
SELECT road_name, state, tot_tons_2022
FROM read_parquet('{base_url}/faf5_network.parquet')
WHERE tot_tons_2022 IS NOT NULL
ORDER BY tot_tons_2022 DESC LIMIT 10;
```

## Suggested uses

{meta_lib.render_suggested_uses(meta_lib.load_metadata(SUB_CATALOG, NETWORK_ID))}

Beyond those attested uses: identifying the highest-truck-tonnage
corridors for infrastructure or safety planning; comparing the 2017 and
2050 assignments to see where FHWA's own model expects truck tonnage to
grow fastest; joining `faf_zone` to `faf5_zones`/`faf5_flows` to connect
a specific link to the broader commodity flow passing through its zone.

## Limitations

**This is a modeled assignment, not a traffic count.** FHWA assigns
FAF5's zone-to-zone freight flows onto this network with a routing
model; it estimates what the network *should* carry given the flows, not
a measured vehicle count. Only three model years are carried
(2017, 2022, 2050 -- the download this builder used does not include
2030, even though FHWA's own assignment-results documentation describes
a four-year package); a link absent from a given year's assignment
output keeps NULL tonnage for that year, which almost always means "no
truck volume was assigned here," not "assigned zero." The 12-commodity
and single-unit/combination-unit/domestic/import/export breakdowns in
FHWA's own assignment download are not carried by this collection; join
`faf_zone` through to `faf5_flows` for commodity-level detail. The
measured spatial extent is
[{bbox[0]:.4f}, {bbox[1]:.4f}, {bbox[2]:.4f}, {bbox[3]:.4f}] (lon/lat).
""".strip()


def _write_network_agents_md(row_count: int, n_with_tonnage: int, top_corridors: list, con) -> None:
    base_url = f"{PUBLIC_BASE}/{SUB_CATALOG}/{NETWORK_ID}"
    no_zone = con.execute("SELECT count(*) FROM n WHERE faf_zone IS NULL").fetchone()[0]
    growth_top = con.execute(
        "SELECT road_name, state, tonnage_growth_2017_2050 FROM n "
        "WHERE tonnage_growth_2017_2050 IS NOT NULL "
        "ORDER BY tonnage_growth_2017_2050 DESC LIMIT 5"
    ).fetchall()
    growth_rows = "\n".join(f"| {name} | {state} | {g:,.0f} |" for name, state, g in growth_top)
    text = f"""# Agent guide: FAF5 network

Lines, {row_count:,} links, FAF5 highway network with FHWA's assigned
truck tonnage for 2017, 2022 and 2050 joined on. GeoParquet 1.1,
OGC:CRS84, Hilbert-sorted, zstd. Public domain.

Data: `{base_url}/faf5_network.parquet`

## Keys

| Column | Use |
|---|---|
| `link_id` | FAF5 Model network link ID. Primary key; this builder's own join key between NTAD's network-link geometry and FHWA's assignment-results CSVs. |
| `faf_zone` | The zone this link's FAFZONE attribute names, joining to `faf5_zones.faf_zone`. {no_zone} link(s) carry no `faf_zone` value at all (measured). |

## Quirks a query will hit

- **A link with NULL tonnage almost certainly carries no truck volume**,
  not a withheld one: FAF5's highway assignment is a model output with no
  disclosure-avoidance codes, so this builder calls no
  `tools/lib/nulls.py` routine. {n_with_tonnage:,} of {row_count:,} links
  carry a value for at least one of the three years joined on; the rest
  are local/collector roads and similar links FHWA's own assignment does
  not route truck volume onto.
- **Only three model years, not four.** FHWA's own "FAF 5 Assignment
  Flow Tables Data Dictionary" describes results "for 2017, 2022, 2030,
  and 2050"; the download this builder actually fetched carries only
  2017, 2022 and 2050 folders. Do not assume a 2030 column exists.
- **Two different "2050" files exist in the source download**
  ("...Commodity 2050.csv" and "...Commodity_2050Base.csv"); this
  builder used "...2050Base" because its file-modification date
  (2022-04-05) is 12 days later than the other's (2022-03-24). This
  catalog could not determine which file FHWA considers canonical.
- **No per-commodity detail here.** FHWA's own assignment download
  carries a 12-commodity-group breakdown and separate
  domestic/import/export and single-unit/combination-unit tables for
  every year; this collection keeps only the "Total Truck Flows...All"
  (every trade type, every truck class, combined) tons/trips columns.
  Join `faf_zone` through to `faf5_flows` for SCTG2-level commodity
  detail.
- `nhs_code`/`strahnet_code` are kept as NTAD's own raw codes, not
  decoded: no verified NHS/STRAHNET sub-code table was found while
  building this collection.
- **"CENTROID CONNECTOR" is not a real road.** `class_code` 50 marks the
  model network's own link from a FAF5 zone's traffic centroid to the
  real network; its tonnage is the zone's whole loaded traffic, not one
  street's. Several rank above every named road in the heaviest-tonnage
  query below for exactly this reason.

## Measured: heaviest tonnage growth, 2017 to 2050

| Road | State | Growth (thousand tons) |
|---|---|---:|
{growth_rows}

## Recipes (all run against this release's output)

Heaviest 2022 truck-tonnage links:

```sql
SELECT road_name, state, tot_tons_2022
FROM read_parquet('{base_url}/faf5_network.parquet')
WHERE tot_tons_2022 IS NOT NULL
ORDER BY tot_tons_2022 DESC LIMIT 10;
```

Links with no assigned truck volume in any year (functional-class check):

```sql
SELECT class_description, count(*)
FROM read_parquet('{base_url}/faf5_network.parquet')
WHERE tot_tons_2017 IS NULL AND tot_tons_2022 IS NULL AND tot_tons_2050 IS NULL
GROUP BY 1 ORDER BY 2 DESC LIMIT 10;
```

Every link in one FAF5 zone, joined to that zone's name:

```sql
SELECT link_id, road_name, tot_tons_2022
FROM read_parquet('{base_url}/faf5_network.parquet')
WHERE faf_zone = '129'
ORDER BY tot_tons_2022 DESC NULLS LAST LIMIT 10;
```

## How this file was built

`tools/build_faf5.py` pages BTS's live NTAD "Network Links" ArcGIS
feature service by `objectIds` (1000 ids per request; the service's own
paging limit is 2000) rather than by `resultOffset`, because an
`ORDER BY OBJECTID` offset page took roughly 30x longer per request
under load than the equivalent `objectIds` query (measured directly
while building this collection). FHWA's own truck-tonnage assignment
(three separate "Total Truck Flows by Commodity" CSVs, one per model
year) is read with DuckDB and left-joined onto the network geometry on
`link_id`/`ID`, then the whole table runs through `gpio sort hilbert
--add-bbox --geoparquet-version 1.1 --compression zstd`, same as every
other geometry asset in this catalog. The default style's thumbnail
uses this collection's own `styles/truck-tonnage.json`, rendered by
`tools/lib/thumbnails.py` after this build added `line-color` support to
that module (see its own doc comment for why: this is the catalog's
first line-geometry collection to need a lib-rendered thumbnail).

## Related collections

- `transport/faf5_zones` (built, same catalog): the zone geometry
  `faf_zone` joins to.
- `transport/faf5_flows` (built, same catalog): SCTG2 commodity-level
  detail for the same freight this network's truck tonnage represents a
  routed assignment of.
"""
    (NETWORK_DIR / "AGENTS.md").write_text(text.strip() + "\n")


# ======================================================================
# docs-only / build / main
# ======================================================================
def docs() -> None:
    """Regenerate every README.md/AGENTS.md with no network call and no
    rebuild, by reading the already-published GeoParquet/collection.json
    files on disk.

    Run: python3 tools/build_faf5.py --docs-only
    """
    import duckdb

    for coll_dir, sub_id in ((ZONES_DIR, ZONES_ID), (FLOWS_DIR, FLOWS_ID), (NETWORK_DIR, NETWORK_ID)):
        if not (coll_dir / "collection.json").is_file():
            log(sub_id, "no collection.json yet; run a full build first")
            return

    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")

    zones_coll = json.loads((ZONES_DIR / "collection.json").read_text())
    latest_year = zones_coll["faf5:latest_year"]
    crosswalk_report = zones_coll["faf5:zones_crosswalk"]
    con.execute(f"CREATE VIEW z AS SELECT * FROM read_parquet('{(ZONES_DIR / 'faf5_zones_flows_joined.parquet').as_posix()}')")
    row_count_zones = zones_coll["table:row_count"]
    bbox_zones = zones_coll["extent"]["spatial"]["bbox"][0]
    body = _zones_readme_body(row_count_zones, latest_year, crosswalk_report, bbox_zones)
    readme_lib.write_readme(SUB_CATALOG, ZONES_ID, body)
    _write_zones_agents_md(row_count_zones, latest_year, crosswalk_report, con)
    con.execute("DROP VIEW z")

    flows_coll = json.loads((FLOWS_DIR / "collection.json").read_text())
    partitions = [
        {"year": int(asset["href"].split("year=", 1)[1].split("/", 1)[0]), "row_count": asset["table:row_count"]}
        for asset in flows_coll["assets"].values() if "year-partition" in asset.get("roles", [])
    ]
    partitions.sort(key=lambda p: p["year"])
    total_rows = flows_coll["table:row_count"]
    import geopandas as gpd

    top_flows = gpd.read_parquet(FLOWS_DIR / "faf5_top_flows.parquet")
    pipeline = gpd.read_parquet(FLOWS_DIR / "faf5_pipeline_crude.parquet")
    body = _flows_readme_body(total_rows, partitions, len(top_flows), len(pipeline))
    readme_lib.write_readme(SUB_CATALOG, FLOWS_ID, body)
    latest_part_path = FLOWS_DIR / f"year={LATEST_ANNUAL_YEAR}" / f"{FLOWS_ID}.parquet"
    top_mode_code, top_mode_name, top_mode_value = con.execute(
        f"SELECT dms_mode, dms_mode_description, sum(value) AS v "
        f"FROM read_parquet('{latest_part_path.as_posix()}') "
        f"WHERE trade_type = 1 GROUP BY 1, 2 ORDER BY v DESC LIMIT 1"
    ).fetchone()
    _write_flows_agents_md(
        total_rows, partitions, top_flows, pipeline,
        top_mode_code, top_mode_name, top_mode_value,
    )

    network_coll = json.loads((NETWORK_DIR / "collection.json").read_text())
    row_count_net = network_coll["table:row_count"]
    n_with_tonnage = network_coll["faf5:links_with_tonnage"]
    bbox_net = network_coll["extent"]["spatial"]["bbox"][0]
    con.execute(f"CREATE VIEW n AS SELECT * FROM read_parquet('{(NETWORK_DIR / 'faf5_network.parquet').as_posix()}')")
    top_corridors = con.execute(
        "SELECT road_name, state, tot_tons_2022 FROM n WHERE tot_tons_2022 IS NOT NULL "
        "ORDER BY tot_tons_2022 DESC LIMIT 10"
    ).fetchall()
    body = _network_readme_body(row_count_net, n_with_tonnage, bbox_net, top_corridors)
    readme_lib.write_readme(SUB_CATALOG, NETWORK_ID, body)
    _write_network_agents_md(row_count_net, n_with_tonnage, top_corridors, con)
    con.close()
    log("faf5", "README.md/AGENTS.md regenerated for all three collections (docs-only; no network, no rebuild)")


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
