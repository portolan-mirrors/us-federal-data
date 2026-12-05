#!/usr/bin/env python3
"""Builder for economy/bea_regional_accounts.

BEA publishes five bulk, keyless CSV zips used here, from
https://apps.bea.gov/regional/downloadzip.htm:

- CAGDP2: GDP by county and industry, current dollars.
- CAGDP9: real GDP by county and industry, chained 2017 dollars.
- CAINC1: personal income summary (personal income, population,
  per-capita personal income).
- CAINC4: personal income by major component.
- CAINC30: economic profile (per-capita and transfer-receipts detail).

Each zip ships one wide CSV per state plus one combined
``<TABLE>__ALL_AREAS_<first>_<last>.csv`` (one column per year, this
builder's source), a ``<TABLE>__Footnotes.html`` and a
``<TABLE>__definition.xml`` (BEA's own LineCode -> Description/Definition
table, read here to decode `line_code`). This builder reshapes the wide
combined CSV into one long table: geoid, geo_name, geo_level, table,
line_code, description, naics_code, unit, year, value,
value_suppressed_reason.

Research facts recorded here, each with its source (attested/cited/derived
per the bootstrap discipline):

- **Attested** (every ``__ALL_AREAS`` CSV's own trailing footer row, this
  release): "Last updated: December 2, 2026-- new statistics for 2025;
  revised statistics for 2013-2024" (CAGDP2/CAGDP9) or "...2009-2024"
  (CAINC1/CAINC4/CAINC30). BEA revises prior years on every release, which
  is why this collection is `versioned: true` in tools/sources.yaml and
  replaces its whole time series on each build (``tools/lib/versions.py``).
- **Attested** (``<TABLE>__Footnotes.html``, this release): "(D) Not shown
  to avoid disclosure of confidential information; estimates are included
  in higher-level totals. (NA) Not available. (NM) Not meaningful." `(NM)`
  is defined but was not observed in any of the five tables in this
  release (measured: zero occurrences); this builder still maps it,
  defensively, in case a future release uses it.
- **Derived** (measured from this release's own GeoFIPS/GeoName columns,
  reconciled against the TIGER/Line 2026 county layer at
  tools/lib/tiger_join.tiger_base_url() + "/tiger-2026-substategeo/
  county/collection.json"): BEA's GeoFIPS carries five quirks, all kept
  verbatim in `geoid` rather than normalized away, and documented in
  AGENTS.md's crosswalk:
  1. 23 Virginia "combination area" codes (519xx) each fold one or two
     independent cities into an adjacent county. BEA's County Personal
     Income: Concepts and Methods, paragraph 1.49(2), states "The
     independent cities of Virginia with populations of less than
     100,000 have been combined with an adjacent county and given codes
     starting at 901." Never split in this source, for any year.
  2. One Hawaii code (15901) folds Kalawao County into Maui, for every
     year in this release (measured: Kalawao's own code 15005 and Maui's
     own 15009 never separately appear).
  3. Connecticut switched from 8 legacy counties (09001-09015) to 9
     planning regions (09110-09190) starting with 2024 estimates
     (BEA's own footnote). Measured: the two code sets have perfectly
     complementary year coverage (legacy counties NULL from 2024 forward,
     planning regions NULL before 2024). The planning-region codes equal
     TIGER/Line 2026's own Connecticut county-equivalent GEOIDs exactly
     (TIGER switched to the same regions); the legacy county codes match
     no TIGER 2026 GEOID at all.
  4. One Wisconsin code (55901) folds Menominee into Shawano for years
     before 1989 only (BEA's own footnote), with the same complementary-
     coverage pattern as Connecticut; Menominee (55078) and Shawano
     (55115) report separately for 1989 forward and match TIGER directly.
  5. 25 Alaska codes are historical census areas/divisions, superseded by
     boundary changes BEA's own footnote dates individually (1979, 1988,
     1991, 1993, 2008, 2009, 2013, 2015, 2019); each has data only through
     its own superseded year and matches no TIGER 2026 GEOID.
  None of these five quirks is specific to one table in this release: the
  same GeoFIPS set (3,209 distinct codes: 1 nation + 8 BEA regions + 51
  states/DC + 3,149 county-level codes) appears in all five, since BEA
  publishes one consistent area list across its regional accounts.
- **Derived** (measured): of the 3,149 county-level GeoFIPS, 58 have no
  TIGER/Line 2026 match (the quirks above) and the remaining 3,091 match a
  TIGER 2026 county GEOID exactly. In the other direction, 144 TIGER 2026
  county GEOIDs have no BEA county-level match: 91 are US territories BEA's
  county tables do not cover at all (78 Puerto Rico municipios, 5 American
  Samoa, 4 Northern Mariana Islands, 3 US Virgin Islands, 1 Guam) and 53 are
  the individual Virginia/Hawaii units BEA folds into a combination code
  (51 Virginia counties/cities absorbed into the 23 519xx codes, plus
  Kalawao and Maui absorbed into 15901).
- **Derived** (measured): literal ``0`` appears in the raw value columns of
  three of the five tables (CAGDP2, CAGDP9, CAINC4) and is always a real
  reported zero, never a suppression placeholder: BEA marks every withheld
  cell with `(D)`/`(NA)`/`(NM)` text, confirmed against this release's own
  footnote file, so this builder converts those codes to NULL via
  ``tools/lib/nulls.suppress_to_null`` and otherwise leaves a literal 0
  alone rather than calling `assert_no_zero_filled` (which would flag every
  one of those legitimate zeros as suspicious).
- **Cited** (https://apps.bea.gov/regional/downloadzip.htm and BEA's
  regional program page): BEA asks reusers to cite "U.S. Bureau of Economic
  Analysis, Regional Economic Accounts" — see metadata.yaml's attribution
  and citation fields.

Probe type in tools/sources.yaml is "manual" (annual cadence, workflow_dispatch
only); this builder's probe() still does a real check (HTTP HEAD
Last-Modified on each of the five zips, max across them, compared against
versions.json) so a human running it by hand learns whether a new release
is actually live.
"""
from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path
from urllib.request import Request, urlopen

import pandas as pd

from lib import metadata as meta_lib
from lib import nulls as nulls_lib
from lib import readme as readme_lib
from lib import stac as stac_lib
from lib import styles as styles_lib
from lib import thumbnails as thumb_lib
from lib import tiger_join as tiger_lib
from lib import tiles as tiles_lib
from lib import versions as versions_lib
from lib.fedcommon import STAGING, log, now_iso

SUB_CATALOG = "economy"
COLLECTION_ID = "bea_regional_accounts"
PAGE_URL = "https://apps.bea.gov/regional/downloadzip.htm"
ZIP_URL = "https://apps.bea.gov/regional/zip/{table}.zip"
USER_AGENT = (
    "portolan-mirrors-us-federal-data "
    "(+https://github.com/portolan-mirrors/us-federal-data)"
)

STAGE = STAGING / "bea"
COLL_DIR = stac_lib.CATALOG / SUB_CATALOG / COLLECTION_ID

# BEA's own full table titles, read from each table's own __definition.xml
# "Name" attribute (recorded here too, for the description/README text that
# does not want to open five XML files just to print one title each).
TABLE_TITLES = {
    "CAGDP2": "Gross domestic product (GDP) by county",
    "CAGDP9": "Real GDP by county",
    "CAINC1": "County personal income summary: personal income, "
               "population, per capita personal income",
    "CAINC4": "Personal income by major component",
    "CAINC30": "Economic profile",
}
TABLES = list(TABLE_TITLES)

STATE_FIPS = {
    "01", "02", "04", "05", "06", "08", "09", "10", "11", "12", "13", "15",
    "16", "17", "18", "19", "20", "21", "22", "23", "24", "25", "26", "27",
    "28", "29", "30", "31", "32", "33", "34", "35", "36", "37", "38", "39",
    "40", "41", "42", "44", "45", "46", "47", "48", "49", "50", "51", "53",
    "54", "55", "56", "72",
}
REGION_CODES = {
    "91000", "92000", "93000", "94000", "95000", "96000", "97000", "98000",
}

SUPPRESSION_CODES = ["(D)", "(NA)", "(NM)"]
SUPPRESSION_LABELS = {
    "(D)": "withheld to avoid disclosure of confidential information; "
           "BEA includes the value in higher-level totals (source code D)",
    "(NA)": "not available (source code NA)",
    "(NM)": "not meaningful (source code NM)",
}

# Hand-verified against TIGER/Line 2026's own county GEOIDs (see this
# module's docstring and AGENTS.md): BEA's Virginia "combination area" and
# Hawaii Kalawao+Maui codes, each mapped to the TIGER county/city GEOID(s)
# folded into it. Parsed from BEA's own area names, which follow one fixed
# pattern per its footnote ("The county name appears first, followed by the
# city name(s)"), and checked by name against every Virginia and Hawaii row
# in the TIGER 2026 county layer.
BEA_TIGER_CROSSWALK = [
    ("51901", "Albemarle + Charlottesville, VA*", "51003", "Albemarle County"),
    ("51901", "Albemarle + Charlottesville, VA*", "51540", "Charlottesville city"),
    ("51903", "Alleghany + Covington, VA*", "51005", "Alleghany County"),
    ("51903", "Alleghany + Covington, VA*", "51580", "Covington city"),
    ("51907", "Augusta, Staunton + Waynesboro, VA*", "51015", "Augusta County"),
    ("51907", "Augusta, Staunton + Waynesboro, VA*", "51790", "Staunton city"),
    ("51907", "Augusta, Staunton + Waynesboro, VA*", "51820", "Waynesboro city"),
    ("51911", "Campbell + Lynchburg, VA*", "51031", "Campbell County"),
    ("51911", "Campbell + Lynchburg, VA*", "51680", "Lynchburg city"),
    ("51913", "Carroll + Galax, VA*", "51035", "Carroll County"),
    ("51913", "Carroll + Galax, VA*", "51640", "Galax city"),
    ("51918", "Dinwiddie, Colonial Heights + Petersburg, VA*", "51053", "Dinwiddie County"),
    ("51918", "Dinwiddie, Colonial Heights + Petersburg, VA*", "51570", "Colonial Heights city"),
    ("51918", "Dinwiddie, Colonial Heights + Petersburg, VA*", "51730", "Petersburg city"),
    ("51919", "Fairfax, Fairfax City + Falls Church, VA*", "51059", "Fairfax County"),
    ("51919", "Fairfax, Fairfax City + Falls Church, VA*", "51600", "Fairfax city"),
    ("51919", "Fairfax, Fairfax City + Falls Church, VA*", "51610", "Falls Church city"),
    ("51921", "Frederick + Winchester, VA*", "51069", "Frederick County"),
    ("51921", "Frederick + Winchester, VA*", "51840", "Winchester city"),
    ("51923", "Greensville + Emporia, VA*", "51081", "Greensville County"),
    ("51923", "Greensville + Emporia, VA*", "51595", "Emporia city"),
    ("51929", "Henry + Martinsville, VA*", "51089", "Henry County"),
    ("51929", "Henry + Martinsville, VA*", "51690", "Martinsville city"),
    ("51931", "James City + Williamsburg, VA*", "51095", "James City County"),
    ("51931", "James City + Williamsburg, VA*", "51830", "Williamsburg city"),
    ("51933", "Montgomery + Radford, VA*", "51121", "Montgomery County"),
    ("51933", "Montgomery + Radford, VA*", "51750", "Radford city"),
    ("51939", "Pittsylvania + Danville, VA*", "51143", "Pittsylvania County"),
    ("51939", "Pittsylvania + Danville, VA*", "51590", "Danville city"),
    ("51941", "Prince George + Hopewell, VA*", "51149", "Prince George County"),
    ("51941", "Prince George + Hopewell, VA*", "51670", "Hopewell city"),
    ("51942", "Prince William, Manassas + Manassas Park, VA*", "51153", "Prince William County"),
    ("51942", "Prince William, Manassas + Manassas Park, VA*", "51683", "Manassas city"),
    ("51942", "Prince William, Manassas + Manassas Park, VA*", "51685", "Manassas Park city"),
    ("51944", "Roanoke + Salem, VA*", "51161", "Roanoke County"),
    ("51944", "Roanoke + Salem, VA*", "51775", "Salem city"),
    ("51945", "Rockbridge, Buena Vista + Lexington, VA*", "51163", "Rockbridge County"),
    ("51945", "Rockbridge, Buena Vista + Lexington, VA*", "51530", "Buena Vista city"),
    ("51945", "Rockbridge, Buena Vista + Lexington, VA*", "51678", "Lexington city"),
    ("51947", "Rockingham + Harrisonburg, VA*", "51165", "Rockingham County"),
    ("51947", "Rockingham + Harrisonburg, VA*", "51660", "Harrisonburg city"),
    ("51949", "Southampton + Franklin, VA*", "51175", "Southampton County"),
    ("51949", "Southampton + Franklin, VA*", "51620", "Franklin city"),
    ("51951", "Spotsylvania + Fredericksburg, VA*", "51177", "Spotsylvania County"),
    ("51951", "Spotsylvania + Fredericksburg, VA*", "51630", "Fredericksburg city"),
    ("51953", "Washington + Bristol, VA*", "51191", "Washington County"),
    ("51953", "Washington + Bristol, VA*", "51520", "Bristol city"),
    ("51955", "Wise + Norton, VA*", "51195", "Wise County"),
    ("51955", "Wise + Norton, VA*", "51720", "Norton city"),
    ("51958", "York + Poquoson, VA*", "51199", "York County"),
    ("51958", "York + Poquoson, VA*", "51735", "Poquoson city"),
    ("15901", "Maui + Kalawao, HI*", "15009", "Maui County"),
    ("15901", "Maui + Kalawao, HI*", "15005", "Kalawao County"),
]

# GeoFIPS with no TIGER 2026 match at all (historical geographies), for the
# AGENTS.md "measured, unmatched" table. (prefix, count, years, note).
UNMATCHED_HISTORICAL = [
    ("Connecticut legacy counties (09001-09015)", 8, "through 2023",
     "Superseded by the 9 planning regions (09110-09190) for 2024 forward; "
     "see the crosswalk note on Connecticut above."),
    ("Alaska historical census areas/divisions", 25,
     "through each one's own superseding year (1979-2019, per BEA's "
     "footnote)", "Superseded by current Alaska borough/census-area codes, "
     "which do match TIGER 2026."),
    ("Wisconsin Shawano+Menominee combination (55901)", 1, "through 1988",
     "Menominee (55078) and Shawano (55115) report separately, and match "
     "TIGER 2026, for 1989 forward."),
]

# The joined-copy headline slice: measured, well-covered in the latest
# release year (2025; see build()'s own coverage check against this
# release). CAGDP2's 15 mutually-exclusive top-level NAICS sector lines
# (BEA's own definition.xml groups them under "All industry total"/
# "Private industries"/"Government and government enterprises"; these 15
# are the direct children, excluding both parents and BEA's alternate
# overlapping rollups like "Natural resources and mining") drive the
# "largest industry by GDP share" style.
HEADLINE_YEAR = 2025
CAGR_BASE_YEAR = 2020
INDUSTRY_SECTOR_CODES = [
    "3", "6", "10", "11", "12", "34", "35", "36", "45", "50", "59", "68",
    "75", "82", "83",
]

# One color per industry sector, a distinct hue family from both
# energy/eia860m_generators' warm energy-technology palette and (checked
# 2026-12-04, before qcew_county had a styles/ directory to compare)
# whatever qcew_county picks for its own BLS-industry categorical style.
INDUSTRY_COLORS = {
    "3": "#6b8f3c", "6": "#9c6b1f", "10": "#2f6690", "11": "#c77d12",
    "12": "#5c6bc0", "34": "#8d99ae", "35": "#e4572e", "36": "#3a86ff",
    "45": "#ff006e", "50": "#06a77d", "59": "#8338ec", "68": "#c9184a",
    "75": "#f4d35e", "82": "#495057", "83": "#343a40",
}

HEADLINE_COLUMNS = [
    "geoid", "geo_name", "population", "personal_income_total",
    "per_capita_personal_income", "gdp_total", "gdp_per_capita",
    "real_gdp_2025", "real_gdp_2020", "real_gdp_cagr_5yr",
    "dividends_interest_rent_share", "transfer_receipts_share",
    "largest_industry_code", "largest_industry",
]


def tiger_catalog_url() -> str:
    return tiger_lib.tiger_base_url().rstrip("/") + "/catalog.json"


# --- Fetching ---------------------------------------------------------
def _fetch(url: str) -> bytes:
    req = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(req, timeout=180) as resp:  # noqa: S310 - fixed https BEA URL
        return resp.read()


def zip_url(table: str) -> str:
    return ZIP_URL.format(table=table)


def live_last_modified() -> str:
    """Max Last-Modified header across the five zips, RFC 1123 string."""
    import email.utils
    from urllib.request import HTTPRedirectHandler, build_opener

    latest = None
    for table in TABLES:
        req = Request(zip_url(table), method="HEAD",
                       headers={"User-Agent": USER_AGENT})
        opener = build_opener(HTTPRedirectHandler)
        with opener.open(req, timeout=60) as resp:
            header = resp.headers.get("Last-Modified")
        if header:
            parsed = email.utils.parsedate_to_datetime(header)
            if latest is None or parsed > latest:
                latest = parsed
    if latest is None:
        raise SystemExit("no Last-Modified header on any BEA zip")
    return latest.date().isoformat()


def download(table: str) -> Path:
    dest = STAGE / f"{table}.zip"
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    part.write_bytes(_fetch(zip_url(table)))
    part.rename(dest)
    return dest


# --- definition.xml (BEA's own LineCode decode table) ----------------------
def parse_definitions(zf: zipfile.ZipFile, table: str) -> dict[str, str]:
    import xml.etree.ElementTree as ET

    name = f"{table}__definition.xml"
    root = ET.fromstring(zf.read(name))
    out = {}
    for line in root.findall("LINE"):
        code = line.find("Code").text.strip()
        desc = (line.find("Description").text or "").strip()
        out[code] = desc
    return out


def footer_note(zf: zipfile.ZipFile, all_areas_name: str) -> str:
    """The "Last updated: ..." footer line from the combined CSV, verbatim."""
    text = zf.read(all_areas_name).decode("latin-1")
    for line in text.splitlines()[::-1]:
        cleaned = line.strip().strip('"')
        if cleaned.lower().startswith("last updated"):
            return cleaned
    return ""


# --- Reshape: one state-years-wide CSV -> long rows -------------------------
def geo_level(geoid: str) -> str:
    if geoid == "00000":
        return "nation"
    if geoid in REGION_CODES:
        return "region"
    if geoid.endswith("000") and geoid[:2] in STATE_FIPS:
        return "state"
    return "county"


def load_table(zf: zipfile.ZipFile, table: str, all_areas_name: str) -> pd.DataFrame:
    """One BEA bulk table's combined CSV, reshaped to long rows.

    Columns: geoid, geo_name, geo_level, table, line_code, naics_code, unit,
    year, value (still a raw string: a number, or a (D)/(NA)/(NM) code).
    Footer/note rows (fewer than 8 columns, or a non-numeric GeoFIPS) are
    dropped; GeoFIPS is stripped of its quotes and leading space.
    """
    raw = io.BytesIO(zf.read(all_areas_name))
    wide = pd.read_csv(raw, dtype=str, keep_default_na=False, encoding="latin-1")
    wide["GeoFIPS"] = wide["GeoFIPS"].str.strip().str.strip('"')
    wide = wide[wide["GeoFIPS"].str.fullmatch(r"\d{5}")].copy()
    wide["GeoName"] = wide["GeoName"].str.strip().str.strip('"')
    wide["IndustryClassification"] = wide["IndustryClassification"].str.strip().str.strip('"')
    wide.loc[wide["IndustryClassification"] == "...", "IndustryClassification"] = pd.NA
    wide["Unit"] = wide["Unit"].str.strip().str.strip('"')
    wide["LineCode"] = wide["LineCode"].str.strip()

    year_cols = [c for c in wide.columns
                 if c not in ("GeoFIPS", "GeoName", "Region", "TableName",
                              "LineCode", "IndustryClassification",
                              "Description", "Unit")]
    long = wide.melt(
        id_vars=["GeoFIPS", "GeoName", "LineCode", "IndustryClassification", "Unit"],
        value_vars=year_cols, var_name="year", value_name="value",
    )
    long = long.rename(columns={
        "GeoFIPS": "geoid", "GeoName": "geo_name", "LineCode": "line_code",
        "IndustryClassification": "naics_code", "Unit": "unit",
    })
    long["table"] = table
    long["geo_level"] = long["geoid"].map(geo_level)
    long["year"] = long["year"].astype("int32")
    long["value"] = long["value"].str.strip()
    return long


# --- probe / build --------------------------------------------------------
def probe() -> bool:
    """True when the live BEA Last-Modified date is not yet in versions.json."""
    live = live_last_modified()
    recorded = {v["label"] for v in versions_lib.read_versions(COLL_DIR)}
    due = live not in recorded
    log(COLLECTION_ID, f"live BEA zip date {live}; recorded: "
        f"{sorted(recorded) or 'none'}; due={due}")
    return due


def docs() -> None:
    """Regenerate README.md/AGENTS.md with no network call and no rebuild.

    Reads the already-published long table, county/state joined copies and
    `bea:tiger_join` (the join report `build()` stamped into collection.json)
    so a shared-lib or metadata.yaml change reaches the docs without
    re-downloading or re-joining anything.
    """
    coll = json.loads((COLL_DIR / "collection.json").read_text())
    vintage = coll["bea:vintage"]

    import duckdb
    con = duckdb.connect()
    data_path = COLL_DIR / f"{COLLECTION_ID}.parquet"
    con.execute(f"CREATE VIEW t AS SELECT * FROM read_parquet('{data_path}')")
    stats = _measure(con)
    county_path = COLL_DIR / f"{COLLECTION_ID}_county.parquet"
    state_path = COLL_DIR / f"{COLLECTION_ID}_state.parquet"
    joined = {
        "county_path": county_path, "state_path": state_path,
        "pmtiles_path": COLL_DIR / f"{COLLECTION_ID}.pmtiles",
        "county_rows": con.execute(
            f"SELECT count(*) FROM read_parquet('{county_path}')"
        ).fetchone()[0],
        "state_rows": con.execute(
            f"SELECT count(*) FROM read_parquet('{state_path}')"
        ).fetchone()[0],
        "county_report": coll["bea:tiger_join"]["county"],
        "state_report": coll["bea:tiger_join"]["state"],
    }

    crosswalk_df = pd.DataFrame(
        BEA_TIGER_CROSSWALK,
        columns=["bea_geoid", "bea_geo_name", "tiger_geoid", "tiger_name"],
    )
    body = _readme_body(vintage, stats, joined)
    readme_lib.write_readme(SUB_CATALOG, COLLECTION_ID, body)
    _write_agents_md(vintage, stats, con, crosswalk_df, joined)
    con.close()
    log(COLLECTION_ID, "README.md/AGENTS.md regenerated (docs-only; no network, no rebuild)")


# --- styles-only -------------------------------------------------------------
def styles_only() -> None:
    """Rebuild the six map styles, the thumbnail, and their collection.json
    asset entries from the already-written county-joined headline Parquet.
    No network call, no re-download, no PMTiles rebuild: the styled
    columns are already in the tiles, only the style JSON (break values,
    colors), the thumbnail.png rendered from the default style, and the
    matching collection.json asset checksums/descriptions change.

    Run: python3 tools/build_bea.py --styles-only
    """
    coll_path = COLL_DIR / "collection.json"
    coll = json.loads(coll_path.read_text())
    pmtiles_name = Path(coll["assets"]["pmtiles"]["href"]).name
    county_path = COLL_DIR / f"{COLLECTION_ID}_county.parquet"
    county = pd.read_parquet(county_path, columns=[
        "gdp_per_capita", "per_capita_personal_income", "real_gdp_cagr_5yr",
        "transfer_receipts_share", "dividends_interest_rent_share",
    ])

    stats = _measured_breaks(county)
    styles_lib.write_style_files(COLL_DIR, _style_docs(pmtiles_name, stats))
    styles_lib.polish_styles(COLL_DIR)
    for spec in _style_asset_docs():
        key = "style-" + Path(spec["file"]).stem
        coll["assets"][key] = styles_lib.style_asset(
            COLL_DIR, spec["file"], spec["title"], spec["default"],
            spec["description"],
        )

    default_spec = next(s for s in _style_asset_docs() if s["default"])
    thumb_path = COLL_DIR / "thumbnail.png"
    thumb_lib.render_thumbnail(
        COLL_DIR / "styles" / default_spec["file"], county_path, thumb_path,
    )
    coll["assets"]["thumbnail"]["file:size"] = thumb_path.stat().st_size
    coll["assets"]["thumbnail"]["file:checksum"] = stac_lib.checksum(thumb_path)

    coll["updated"] = now_iso()
    coll_path.write_text(json.dumps(coll, indent=2, ensure_ascii=False) + "\n")
    log(COLLECTION_ID,
        "styles + thumbnail regenerated from the local county-joined copy "
        "(styles-only; no network, no PMTiles rebuild); collection.json "
        "asset entries refreshed")


def _measure(con) -> dict:
    row_count = con.execute("SELECT count(*) FROM t").fetchone()[0]
    by_table = con.execute(
        "SELECT \"table\", count(*) FROM t GROUP BY 1 ORDER BY 1"
    ).fetchall()
    year_range = con.execute(
        "SELECT \"table\", min(year), max(year) FROM t GROUP BY 1 ORDER BY 1"
    ).fetchall()
    by_level = con.execute(
        "SELECT geo_level, count(*) FROM t GROUP BY 1 ORDER BY 2 DESC"
    ).fetchall()
    n_county_geoids = con.execute(
        "SELECT count(DISTINCT geoid) FROM t WHERE geo_level='county'"
    ).fetchone()[0]
    suppression = con.execute(
        "SELECT value_suppressed_reason, count(*) FROM t "
        "WHERE value_suppressed_reason IS NOT NULL GROUP BY 1"
    ).fetchall()
    n_suppressed = con.execute(
        "SELECT count(*) FROM t WHERE value_suppressed_reason IS NOT NULL"
    ).fetchone()[0]
    n_present = con.execute(
        "SELECT count(*) FROM t WHERE value IS NOT NULL"
    ).fetchone()[0]
    n_zero = con.execute(
        "SELECT count(*) FROM t WHERE value = 0"
    ).fetchone()[0]
    return {
        "row_count": row_count, "by_table": by_table,
        "year_range": year_range, "by_level": by_level,
        "n_county_geoids": n_county_geoids, "suppression": suppression,
        "n_suppressed": n_suppressed, "n_present": n_present, "n_zero": n_zero,
    }


def build() -> None:
    log(COLLECTION_ID, "probing BEA bulk zips for the live release")
    live_date = live_last_modified()
    log(COLLECTION_ID, f"building from the {live_date} BEA release")

    frames = []
    footer_notes = {}
    descriptions: dict[str, dict[str, str]] = {}
    for table in TABLES:
        zpath = download(table)
        with zipfile.ZipFile(zpath) as zf:
            names = zf.namelist()
            all_areas_name = next(
                n for n in names if n.startswith(f"{table}__ALL_AREAS_")
            )
            log(COLLECTION_ID, f"reshaping {all_areas_name}")
            long = load_table(zf, table, all_areas_name)
            descriptions[table] = parse_definitions(zf, table)
            footer_notes[table] = footer_note(zf, all_areas_name)
        long["description"] = long["line_code"].map(descriptions[table]).fillna(
            "unknown line code, not in this release's own definition.xml"
        )
        frames.append(long)

    table_df = pd.concat(frames, ignore_index=True)
    log(COLLECTION_ID, f"{len(table_df):,} long rows across {len(TABLES)} tables")

    nulls_lib.suppress_to_null(
        table_df, ["value"], SUPPRESSION_CODES, SUPPRESSION_LABELS,
    )
    # lib.nulls names the sibling column "<column>_suppressed"; this
    # collection's schema spells it out as "value_suppressed_reason".
    table_df = table_df.rename(columns={"value_suppressed": "value_suppressed_reason"})
    table_df["value"] = pd.to_numeric(table_df["value"], errors="raise")

    column_order = [
        "geoid", "geo_name", "geo_level", "table", "line_code", "description",
        "naics_code", "unit", "year", "value", "value_suppressed_reason",
    ]
    table_df = table_df[column_order]
    table_df = table_df.sort_values(["table", "geoid", "line_code", "year"])
    table_df = table_df.reset_index(drop=True)

    import pyarrow as pa
    import pyarrow.parquet as pq

    schema = pa.schema([
        ("geoid", pa.string()), ("geo_name", pa.string()),
        ("geo_level", pa.dictionary(pa.int8(), pa.string())),
        ("table", pa.dictionary(pa.int8(), pa.string())),
        ("line_code", pa.string()), ("description", pa.string()),
        ("naics_code", pa.string()), ("unit", pa.string()),
        ("year", pa.int32()), ("value", pa.float64()),
        ("value_suppressed_reason", pa.string()),
    ])
    arrow_table = pa.Table.from_pandas(table_df, schema=schema, preserve_index=False)

    COLL_DIR.mkdir(parents=True, exist_ok=True)
    final_parquet = STAGE / f"{COLLECTION_ID}.parquet"
    pq.write_table(
        arrow_table, final_parquet, compression="zstd", row_group_size=200_000,
    )
    log(COLLECTION_ID, f"wrote {final_parquet} "
        f"({final_parquet.stat().st_size / 1e6:.1f} MB)")

    crosswalk_df = pd.DataFrame(
        BEA_TIGER_CROSSWALK,
        columns=["bea_geoid", "bea_geo_name", "tiger_geoid", "tiger_name"],
    ).sort_values(["bea_geoid", "tiger_geoid"]).reset_index(drop=True)
    crosswalk_parquet = STAGE / "bea_tiger_crosswalk.parquet"
    crosswalk_df.to_parquet(crosswalk_parquet, index=False, compression="zstd")
    log(COLLECTION_ID, f"wrote {crosswalk_parquet} "
        f"({len(crosswalk_df)} rows, {crosswalk_parquet.stat().st_size} bytes)")

    import duckdb
    con = duckdb.connect()
    con.execute(f"CREATE VIEW t AS SELECT * FROM read_parquet('{final_parquet}')")
    stats = _measure(con)
    log(COLLECTION_ID, f"row counts by table: {stats['by_table']}")
    log(COLLECTION_ID, f"year ranges: {stats['year_range']}")
    log(COLLECTION_ID, f"rows by geo_level: {stats['by_level']}")
    log(COLLECTION_ID, f"suppression: {stats['suppression']}")

    import shutil
    shutil.copy2(final_parquet, COLL_DIR / final_parquet.name)
    shutil.copy2(crosswalk_parquet, COLL_DIR / crosswalk_parquet.name)
    data_path = COLL_DIR / final_parquet.name
    crosswalk_path = COLL_DIR / crosswalk_parquet.name

    joined = _build_joined_copies(con, descriptions)

    default_spec = next(s for s in _style_asset_docs() if s["default"])
    thumb_lib.render_thumbnail(
        COLL_DIR / "styles" / default_spec["file"],
        joined["county_path"], COLL_DIR / "thumbnail.png",
    )
    log(COLLECTION_ID, f"thumbnail rendered from {default_spec['file']}")

    vintage = live_date[:7]  # "YYYY-MM"
    columns = _table_columns()
    crosswalk_columns = [
        {"name": "bea_geoid", "type": "string",
         "description": "BEA's combined-geography GeoFIPS code (a "
             "Virginia 519xx code or Hawaii's 15901)."},
        {"name": "bea_geo_name", "type": "string",
         "description": "BEA's own GeoName for that code, verbatim."},
        {"name": "tiger_geoid", "type": "string",
         "description": "One TIGER/Line 2026 county or county-equivalent "
             "GEOID folded into bea_geoid. A bea_geoid with two or three "
             "components has two or three rows."},
        {"name": "tiger_name", "type": "string",
         "description": "That TIGER unit's own NAMELSAD."},
    ]

    headline_columns = _headline_table_columns()
    extra_assets = {
        "crosswalk": stac_lib.data_asset(
            crosswalk_path,
            "BEA-to-TIGER GEOID crosswalk (Virginia and Hawaii combination areas)",
            row_count=len(crosswalk_df),
            description=(
                "Every BEA combined-geography GeoFIPS code that never "
                "matches a single TIGER/Line 2026 GEOID (23 Virginia "
                "independent-city combinations plus Hawaii's Kalawao+Maui "
                "combination), mapped to the TIGER county/city GEOID(s) "
                "folded into it. See AGENTS.md for the full reconciliation, "
                "including codes with no TIGER match at all (historical "
                "Connecticut counties, Alaska census areas, and the "
                "pre-1989 Wisconsin combination)."
            ),
            primary_geometry=None, key="crosswalk",
        )[1],
        "county-joined": stac_lib.data_asset(
            joined["county_path"],
            f"County headline indicators, {HEADLINE_YEAR}, joined to TIGER geometry",
            row_count=joined["county_rows"],
            description=(
                f"The 'middle path' joined copy: {HEADLINE_YEAR} per-capita "
                "personal income, GDP per capita, 5-year real GDP CAGR, "
                "largest industry by GDP share, and two personal-income "
                "shares, one row per TIGER/Line 2026 county, geometry "
                "included. Virginia and Hawaii combination-area values are "
                "repeated on every TIGER county/city they cover (see the "
                "crosswalk asset); historical-only GeoFIPS codes with no "
                f"{HEADLINE_YEAR} data are absent. This is the source for "
                "this collection's own PMTiles and map styles."
            ),
            primary_geometry="geometry", key="county-joined",
        )[1],
        "state-joined": stac_lib.data_asset(
            joined["state_path"],
            f"State headline indicators, {HEADLINE_YEAR}, joined to TIGER geometry",
            row_count=joined["state_rows"],
            description=(
                "The same headline indicators as the county-joined copy, "
                "rolled up at the state level BEA itself reports (not "
                "summed from counties), geometry included."
            ),
            primary_geometry="geometry", key="state-joined",
        )[1],
    }
    extra_assets["crosswalk"]["table:columns"] = crosswalk_columns
    extra_assets["county-joined"]["table:columns"] = headline_columns
    extra_assets["state-joined"]["table:columns"] = headline_columns

    stac_lib.write_collection(
        sub_catalog=SUB_CATALOG,
        collection_id=COLLECTION_ID,
        title="BEA regional economic accounts",
        description=_description(stats, vintage),
        keywords=[
            "GDP", "personal income", "county economics", "BEA",
            "regional accounts", "economic output", "per capita income",
            "transfer receipts", "gross domestic product",
        ],
        bbox=stac_lib.measured_bbox_union(
            joined["county_path"], joined["state_path"], joined["pmtiles_path"],
        ),
        temporal=(
            f"{min(r[1] for r in stats['year_range'])}-01-01T00:00:00Z",
            f"{max(r[2] for r in stats['year_range'])}-12-31T23:59:59Z",
        ),
        row_count=stats["row_count"],
        columns=columns,
        data_path=data_path,
        data_title="BEA regional accounts, long-format Parquet (no geometry)",
        data_description=(
            "One row per area, table, line and year, reshaped from BEA's "
            "wide bulk CSVs. Non-spatial: geoid joins to US Census TIGER "
            "county geometry (geo_level='county' only; state/region/nation "
            "rows do not join). See AGENTS.md for the join, the GeoFIPS "
            "crosswalk and tested queries."
        ),
        primary_geometry=None,
        extra_assets=extra_assets,
        pmtiles_path=joined["pmtiles_path"],
        pmtiles_title="BEA regional accounts, county headline PMTiles (layer: counties)",
        pmtiles_description=(
            f"County headline indicators for {HEADLINE_YEAR}, vector-tiled "
            "from the county-joined GeoParquet, carrying the properties "
            "this collection's six map styles use."
        ),
        styles=_style_asset_docs(),
        thumbnail_description=(
            f"County choropleth of per-capita personal income, {HEADLINE_YEAR}, "
            "rendered from the TIGER-joined county copy."
        ),
        extra_fields={
            "bea:vintage": vintage,
            "bea:release_date": live_date,
            "bea:extracted": now_iso(),
            "bea:footer_notes": footer_notes,
            "bea:headline_year": HEADLINE_YEAR,
            "bea:tiger_join": {
                "county": joined["county_report"],
                "state": joined["state_report"],
            },
        },
    )

    body = _readme_body(vintage, stats, joined)
    readme_lib.write_readme(SUB_CATALOG, COLLECTION_ID, body)
    _write_agents_md(vintage, stats, con, crosswalk_df, joined)

    versions_lib.record_version(
        COLL_DIR, label=live_date,
        files=[
            data_path, crosswalk_path, joined["county_path"],
            joined["state_path"], joined["pmtiles_path"],
        ],
        note=f"BEA release dated {live_date}, {stats['row_count']:,} rows "
             "across 5 tables",
    )

    touched = stac_lib.regenerate_links()
    log(COLLECTION_ID, f"regenerated child links in {len(touched)} catalog.json file(s)")
    con.close()
    log(COLLECTION_ID,
        "build complete: data + crosswalk + county/state joined copies + "
        "PMTiles + 6 styles + docs.")


def _headline_sql(level: str) -> str:
    """The headline-slice SQL for `level` ('county' or 'state').

    One row per geoid, pivoting a handful of (table, line_code, year)
    cells into named columns with conditional aggregation, plus the 15
    industry-sector GDP columns `_sector_<code>` used to derive
    `largest_industry_code`/`largest_industry` in pandas (idxmax across
    columns is simpler in pandas than in SQL).
    """
    sector_cols = ",\n      ".join(
        f"max(CASE WHEN \"table\"='CAGDP2' AND line_code='{code}' "
        f"AND year={HEADLINE_YEAR} THEN value END) AS _sector_{code}"
        for code in INDUSTRY_SECTOR_CODES
    )
    # GROUP BY geoid alone, never geoid + geo_name: BEA's own CAINC1/
    # CAINC4/CAINC30 tables carry a trailing "*" on some single-county
    # geo_names (e.g. "Aleutians East Borough, AK*") that its CAGDP2/
    # CAGDP9 tables omit for that identical geoid, so grouping by the raw
    # geo_name split one real geoid's income columns and GDP columns into
    # two half-NULL rows (measured: 18 county geoids, each a plain
    # single-county area, not a VA/HI combination code). `trim(geo_name,
    # '*')` normalizes the two variants to one string before picking a
    # value, so every table's rows for a geoid collapse into the one
    # group regardless of which source table wrote the asterisk.
    return f"""
    SELECT
      geoid, max(trim(geo_name, '*')) AS geo_name,
      max(CASE WHEN "table"='CAINC1' AND line_code='2' AND year={HEADLINE_YEAR} THEN value END) AS population,
      max(CASE WHEN "table"='CAINC4' AND line_code='10' AND year={HEADLINE_YEAR} THEN value END) AS personal_income_total,
      max(CASE WHEN "table"='CAINC1' AND line_code='3' AND year={HEADLINE_YEAR} THEN value END) AS per_capita_personal_income,
      max(CASE WHEN "table"='CAGDP2' AND line_code='1' AND year={HEADLINE_YEAR} THEN value END) AS gdp_total,
      max(CASE WHEN "table"='CAGDP9' AND line_code='1' AND year={HEADLINE_YEAR} THEN value END) AS real_gdp_2025,
      max(CASE WHEN "table"='CAGDP9' AND line_code='1' AND year={CAGR_BASE_YEAR} THEN value END) AS real_gdp_2020,
      max(CASE WHEN "table"='CAINC4' AND line_code='46' AND year={HEADLINE_YEAR} THEN value END) AS dividends_interest_rent,
      max(CASE WHEN "table"='CAINC4' AND line_code='47' AND year={HEADLINE_YEAR} THEN value END) AS transfer_receipts,
      {sector_cols}
    FROM t
    WHERE geo_level = '{level}'
    GROUP BY geoid
    """


def _headline_table(con, level: str, descriptions: dict) -> pd.DataFrame:
    """The joined-copy headline slice for `level`: one measured row per geoid.

    Derives gdp_per_capita, real_gdp_cagr_5yr, the dividends/transfer
    shares of personal income, and largest_industry (the CAGDP2 sector
    with the highest {HEADLINE_YEAR} GDP, NULL where every sector is NULL
    for that geoid) from the pivoted columns `_headline_sql` builds.
    """
    df = con.execute(_headline_sql(level)).fetchdf()
    sector_cols = [f"_sector_{code}" for code in INDUSTRY_SECTOR_CODES]
    has_any_sector = df[sector_cols].notna().any(axis=1)
    best = pd.Series(pd.NA, index=df.index, dtype="object")
    best[has_any_sector] = df.loc[has_any_sector, sector_cols].idxmax(axis=1)
    code_for_col = {f"_sector_{code}": code for code in INDUSTRY_SECTOR_CODES}
    df["largest_industry_code"] = best.map(code_for_col)
    cagdp2_desc = descriptions["CAGDP2"]
    df["largest_industry"] = df["largest_industry_code"].map(cagdp2_desc)

    df["gdp_per_capita"] = (df["gdp_total"] * 1000) / df["population"]
    df.loc[~(df["population"] > 0), "gdp_per_capita"] = None

    base = df["real_gdp_2020"]
    ratio = df["real_gdp_2025"] / base
    cagr = ratio.pow(1 / (HEADLINE_YEAR - CAGR_BASE_YEAR)) - 1
    cagr[~(base > 0)] = None
    df["real_gdp_cagr_5yr"] = cagr

    income = df["personal_income_total"]
    df["dividends_interest_rent_share"] = df["dividends_interest_rent"] / income
    df["transfer_receipts_share"] = df["transfer_receipts"] / income
    df.loc[~(income > 0), ["dividends_interest_rent_share", "transfer_receipts_share"]] = None

    return df[HEADLINE_COLUMNS]


def _expand_va_hi_combinations(df: pd.DataFrame) -> pd.DataFrame:
    """Duplicate each Virginia/Hawaii combination-area row onto its TIGER
    component geoids, so the joined county copy has no VA/HI gap.

    A combination code's one reported value describes the whole merged
    area; this repeats that same value on every TIGER county/city folded
    into it (BEA_TIGER_CROSSWALK), replacing `geoid`/`geo_name` with the
    component's own TIGER geoid/name. Rows not in the crosswalk pass
    through unchanged.
    """
    crosswalk = pd.DataFrame(
        BEA_TIGER_CROSSWALK,
        columns=["bea_geoid", "bea_geo_name", "tiger_geoid", "tiger_name"],
    )
    combo_geoids = set(crosswalk["bea_geoid"])
    plain = df[~df["geoid"].isin(combo_geoids)]
    combos = df[df["geoid"].isin(combo_geoids)]
    expanded = combos.merge(crosswalk, left_on="geoid", right_on="bea_geoid")
    expanded["geoid"] = expanded["tiger_geoid"]
    expanded["geo_name"] = expanded["tiger_name"]
    expanded = expanded[HEADLINE_COLUMNS]
    return pd.concat([plain, expanded], ignore_index=True)


def _build_joined_copies(con, descriptions: dict) -> dict:
    """County and state joined-copy GeoParquet (the "middle path" asset),
    PMTiles for the county copy, and both TIGER-join reports.

    Only geoids with at least one non-NULL headline metric in
    `HEADLINE_YEAR` are kept before the join: this is what drops BEA's
    historical-only codes (legacy Connecticut counties, old Alaska census
    areas/divisions, the pre-1989 Wisconsin combination) from this
    *latest-year* slice without a separate exclusion list, since none of
    them carries {HEADLINE_YEAR} data in the first place (see AGENTS.md's
    "measured, no TIGER match" table for the long-format history).
    """
    county = _headline_table(con, "county", descriptions)
    metric_cols = [c for c in HEADLINE_COLUMNS if c not in ("geoid", "geo_name")]
    county = county[county[metric_cols].notna().any(axis=1)]
    county = _expand_va_hi_combinations(county)

    state = _headline_table(con, "state", descriptions)
    state = state[state[metric_cols].notna().any(axis=1)].copy()
    # BEA's state-level geoid is 5 digits ("06000"); TIGER's state layer
    # keys on the bare 2-digit STATEFP ("06"). geo_name stays BEA's own.
    state["geoid"] = state["geoid"].str[:2]

    county_path = COLL_DIR / f"{COLLECTION_ID}_county.parquet"
    state_path = COLL_DIR / f"{COLLECTION_ID}_state.parquet"
    county_report, county_check = tiger_lib.write_joined_copy(
        county, "geoid", "county", county_path,
    )
    state_report, state_check = tiger_lib.write_joined_copy(
        state, "geoid", "state", state_path,
    )
    log(COLLECTION_ID, f"county TIGER join: {county_report['matched']}/"
        f"{county_report['df_rows']} matched, "
        f"{county_report['unmatched_df']['count']} unmatched df geoid(s), "
        f"{county_report['unmatched_tiger']['count']} unreferenced TIGER "
        "county/city feature(s)")
    log(COLLECTION_ID, f"state TIGER join: {state_report['matched']}/"
        f"{state_report['df_rows']} matched")

    pmtiles_path = COLL_DIR / f"{COLLECTION_ID}.pmtiles"
    include_props = [
        "geoid", "geo_name", "population", "per_capita_personal_income",
        "gdp_per_capita", "real_gdp_cagr_5yr", "dividends_interest_rent_share",
        "transfer_receipts_share", "largest_industry_code", "largest_industry",
    ]
    tile_stats = tiles_lib.tylertoo(
        county_path, pmtiles_path,
        layer="counties", name="BEA regional economic accounts",
        description=(
            f"US county headline economic indicators ({HEADLINE_YEAR}) from "
            "BEA's regional accounts: per-capita personal income, GDP per "
            "capita, 5-year real GDP growth, largest industry by GDP "
            "share, and two personal-income shares."
        ),
        attribution="U.S. Bureau of Economic Analysis (public domain)",
        include=include_props,
    )
    log(COLLECTION_ID, f"tylertoo: {tile_stats}")

    breaks = _measured_breaks(county)
    styles_lib.write_style_files(
        COLL_DIR, _style_docs(pmtiles_path.name, breaks),
    )

    return {
        "county_path": county_path, "state_path": state_path,
        "pmtiles_path": pmtiles_path,
        "county_rows": len(county), "state_rows": len(state),
        "county_report": county_report, "state_report": state_report,
    }


GDP_PER_CAPITA_COLORS = [
    "#eef3fb", "#c6dbef", "#9ecae1", "#6baed6", "#3182bd", "#08519c",
]
PER_CAPITA_INCOME_COLORS = [
    "#edf8e9", "#c7e9c0", "#a1d99b", "#74c476", "#31a354", "#006d2c",
]
TRANSFER_SHARE_COLORS = [
    "#fff7ec", "#fee8c8", "#fdd49e", "#fdbb84", "#e6730c", "#993404",
]
DIVIDENDS_SHARE_COLORS = [
    "#f8f4fb", "#dcd0e8", "#bba3d6", "#9873bf", "#7449a3", "#512a7d",
]
# The real-GDP-growth ramp's colors, most-shrinking first through
# most-growing last. Split at the shared helper's zero anchor: the 3 teal
# shades classify counties whose real GDP shrank over the 5-year window
# (quantiles within the negative subset alone), the 3 maroon shades
# classify counties that held steady or grew (quantiles within the
# non-negative subset alone). Same hex values the pure-quantile version
# used; only the anchor moved.
CAGR_NEG_COLORS = ["#276e6e", "#7fb3ab", "#dcdcd4"]
CAGR_POS_COLORS = ["#d79a7a", "#a84848", "#6e1f1f"]


def _measured_breaks(county: pd.DataFrame) -> dict:
    """Every named style's measured edges, from the county headline slice
    (never hand-typed): a sequential ramp uses 6 colors at the
    10/30/50/70/90th percentiles; the diverging real-GDP-growth ramp
    anchors one break at 0 instead of a quantile (``lib.styles.diverging_edges``),
    so a county whose real GDP grew is never painted a shrinking color.
    """
    qs = [0.10, 0.30, 0.50, 0.70, 0.90]

    def seq_edges(col: str, colors: list) -> tuple[list, list]:
        vals = county[col].dropna()
        breaks = [round(float(vals.quantile(q)), 4) for q in qs]
        edges = [(None, colors[0])] + list(zip(breaks, colors[1:]))
        return edges, breaks

    gdp_edges, gdp_breaks = seq_edges("gdp_per_capita", GDP_PER_CAPITA_COLORS)
    income_edges, income_breaks = seq_edges(
        "per_capita_personal_income", PER_CAPITA_INCOME_COLORS,
    )
    transfer_edges, transfer_breaks = seq_edges(
        "transfer_receipts_share", TRANSFER_SHARE_COLORS,
    )
    dividends_edges, dividends_breaks = seq_edges(
        "dividends_interest_rent_share", DIVIDENDS_SHARE_COLORS,
    )

    cagr_vals = county["real_gdp_cagr_5yr"].dropna()
    cagr_edges, cagr_breaks = styles_lib.diverging_edges(
        cagr_vals, CAGR_NEG_COLORS, CAGR_POS_COLORS, round_to=4,
    )

    log(COLLECTION_ID,
        f"measured breaks: gdp_per_capita={gdp_breaks} "
        f"per_capita_income={income_breaks} transfer_share={transfer_breaks} "
        f"dividends_share={dividends_breaks} "
        f"real_gdp_cagr_5yr (zero-anchored)={cagr_breaks}")

    return {
        "gdp_per_capita_edges": gdp_edges,
        "per_capita_personal_income_edges": income_edges,
        "real_gdp_cagr_5yr_edges": cagr_edges,
        "transfer_receipts_share_edges": transfer_edges,
        "dividends_interest_rent_share_edges": dividends_edges,
    }


def _style_docs(pmtiles_name: str, stats: dict) -> dict:
    """The six named styles, >=5 per the build plan, edges measured by
    `_measured_breaks` against this release's own county headline slice.

    Distinct hue families from energy/eia860m_generators' warm
    energy-technology palette: blue (GDP per capita), green (per-capita
    income), teal-to-maroon diverging (real GDP growth), amber (transfer
    receipts), purple (dividends/interest/rent), and INDUSTRY_COLORS'
    15-hue categorical set (largest industry) for the sixth.
    """
    step = styles_lib.step
    fill, circle = styles_lib.fill_layer, styles_lib.circle_layer
    source_id = "counties"
    layer = "counties"
    portolan_collection = f"{SUB_CATALOG}/{COLLECTION_ID}"
    attribution = "U.S. Bureau of Economic Analysis (public domain)"

    def doc(name: str, color) -> dict:
        return styles_lib.style_doc(
            pmtiles_name, name, [
                fill(layer, source_id, layer, color=color),
                circle(layer + "-pt", source_id, layer, color=color, radius=3, collapsed=True),
            ], attribution, source_id=source_id,
            portolan_collection=portolan_collection,
        )

    def style(name: str, field: str, edges: list) -> dict:
        color = step(field, edges[0][1], edges[1:])
        return doc(name, color)

    gdp_per_capita = style(
        "GDP per capita", "gdp_per_capita", stats["gdp_per_capita_edges"],
    )
    per_capita_income = style(
        "Per-capita personal income", "per_capita_personal_income",
        stats["per_capita_personal_income_edges"],
    )
    transfer_share = style(
        "Transfer-receipts share of income", "transfer_receipts_share",
        stats["transfer_receipts_share_edges"],
    )
    dividends_share = style(
        "Dividends, interest and rent share", "dividends_interest_rent_share",
        stats["dividends_interest_rent_share_edges"],
    )
    real_gdp_cagr = style(
        "Real GDP growth, 5-year CAGR", "real_gdp_cagr_5yr",
        stats["real_gdp_cagr_5yr_edges"],
    )

    industry_pairs = [(code, INDUSTRY_COLORS[code]) for code in INDUSTRY_SECTOR_CODES]
    industry_color = styles_lib.match(
        "largest_industry_code", industry_pairs, fallback="#9aa0a6",
    )
    largest_industry = styles_lib.style_doc(
        pmtiles_name, "Largest industry by GDP share", [
            fill(layer, source_id, layer, color=industry_color),
            circle(layer + "-pt", source_id, layer, color=industry_color, radius=3, collapsed=True),
        ], attribution, source_id=source_id,
        portolan_collection=portolan_collection,
    )

    return {
        "gdp-per-capita.json": gdp_per_capita,
        "per-capita-income.json": per_capita_income,
        "real-gdp-cagr.json": real_gdp_cagr,
        "largest-industry.json": largest_industry,
        "transfer-receipts-share.json": transfer_share,
        "dividends-interest-rent-share.json": dividends_share,
    }


# _thumbnail used to hand-pick a matplotlib "YlGn" colormap over
# per_capita_personal_income -- a different column AND a different
# palette than the default map style (gdp-per-capita.json's measured
# sequential blue ramp), which rendered as a near-uniform yellow card.
# Now rendered by tools/lib/thumbnails.render_default_thumbnail, which
# reads gdp-per-capita.json's own step() expression and paints the exact
# same column at the exact same colors and breaks (see
# _build_joined_copies()).


def _table_columns() -> list:
    descriptions = {
        "geoid": "BEA's own area code (GeoFIPS), 5 characters, kept exactly "
            "as published, quotes and leading space stripped. Includes "
            "BEA-specific combined-geography codes (Virginia independent-"
            "city combinations, Hawaii's Kalawao+Maui, Connecticut planning "
            "regions, historical Alaska and Wisconsin codes); see AGENTS.md.",
        "geo_name": "BEA's own area name (GeoName), verbatim, including the "
            "trailing '*' BEA appends to a footnoted combination or "
            "historical-boundary area.",
        "geo_level": "Derived from geoid's own pattern: 'nation' (00000), "
            "'region' (BEA's eight combined regions), 'state' (including "
            "DC), or 'county'. Only 'county' rows join to TIGER geometry.",
        "table": "Which BEA bulk table this row came from: CAGDP2, CAGDP9, "
            "CAINC1, CAINC4 or CAINC30 (see README for what each covers).",
        "line_code": "BEA's own LineCode within `table`, decoded in "
            "`description`. Not unique across tables; always filter on "
            "`table` and `line_code` together.",
        "description": "Derived. line_code decoded against this release's "
            "own <table>__definition.xml, shipped in BEA's bulk zip.",
        "naics_code": "2017 NAICS industry code(s) for a CAGDP2/CAGDP9 "
            "industry line (for example '52', '11,21', '48-49'). NULL for "
            "an aggregate line and for every CAINC1/CAINC4/CAINC30 row, "
            "which BEA reports with '...' in this field.",
        "unit": "BEA's own unit label for this line (for example "
            "'Thousands of dollars', 'Number of persons', 'Dollars', or "
            "CAGDP9's 'Thousands of chained 2017 dollars').",
        "year": "Calendar year.",
        "value": "The measured value in `unit`. NULL where BEA suppressed "
            "or did not report it; see value_suppressed_reason. A literal "
            "0 is a real measured zero (BEA marks every withheld cell with "
            "a (D)/(NA)/(NM) code, never a 0 placeholder; measured against "
            "this release).",
        "value_suppressed_reason": "Derived. Why value is NULL: BEA's own "
            "(D) or (NA) code (verbatim reason from this release's "
            "footnote file), via tools/lib/nulls.suppress_to_null. NULL "
            "when value is present.",
    }
    type_map = {
        "geoid": "string", "geo_name": "string", "geo_level": "string",
        "table": "string", "line_code": "string", "description": "string",
        "naics_code": "string", "unit": "string", "year": "int32",
        "value": "float64", "value_suppressed_reason": "string",
    }
    order = [
        "geoid", "geo_name", "geo_level", "table", "line_code", "description",
        "naics_code", "unit", "year", "value", "value_suppressed_reason",
    ]
    return [
        {"name": name, "type": type_map[name], "description": descriptions[name]}
        for name in order
    ]


def _headline_table_columns() -> list:
    descriptions = {
        "geoid": f"TIGER/Line {tiger_lib.tiger_vintage()} GEOID at this "
            "asset's own level (5-digit county, or 2-digit state FIPS for "
            "the state-joined copy). Not BEA's own GeoFIPS: Virginia and "
            "Hawaii combination-area rows are expanded onto their TIGER "
            "component geoid(s) here (see the crosswalk asset); state "
            "rows use the bare STATEFP, not BEA's 5-digit state GeoFIPS.",
        "geo_name": "BEA's own area name for the source row this geoid's "
            "value came from.",
        "population": f"Population, {HEADLINE_YEAR} (CAINC1 line 2).",
        "personal_income_total": f"Personal income, {HEADLINE_YEAR}, "
            "thousands of dollars (CAINC4 line 10).",
        "per_capita_personal_income": f"Per-capita personal income, "
            f"{HEADLINE_YEAR}, dollars (CAINC1 line 3).",
        "gdp_total": f"GDP, {HEADLINE_YEAR}, current dollars, thousands "
            "(CAGDP2 line 1, all industry total).",
        "gdp_per_capita": f"Derived. gdp_total * 1000 / population, "
            f"{HEADLINE_YEAR}.",
        "real_gdp_2025": f"Real GDP, {HEADLINE_YEAR}, chained 2017 "
            "dollars, thousands (CAGDP9 line 1).",
        "real_gdp_2020": f"Real GDP, {CAGR_BASE_YEAR}, chained 2017 "
            "dollars, thousands (CAGDP9 line 1); the CAGR base year.",
        "real_gdp_cagr_5yr": "Derived. "
            f"(real_gdp_{HEADLINE_YEAR}/real_gdp_{CAGR_BASE_YEAR})^"
            f"(1/{HEADLINE_YEAR - CAGR_BASE_YEAR}) - 1. NULL where either "
            "year is NULL or non-positive.",
        "dividends_interest_rent_share": "Derived. CAINC4 line 46 "
            "(dividends, interest and rent) divided by personal_income_total.",
        "transfer_receipts_share": "Derived. CAINC4 line 47 (personal "
            "current transfer receipts) divided by personal_income_total.",
        "largest_industry_code": "Derived. The CAGDP2 line_code among the "
            "15 top-level NAICS sectors (see AGENTS.md) with the highest "
            f"{HEADLINE_YEAR} GDP for this geoid. NULL where every sector "
            "is NULL (suppressed or not reported).",
        "largest_industry": "Derived. largest_industry_code decoded "
            "against CAGDP2's own definition.xml.",
        "geometry": f"Derived. TIGER/Line {tiger_lib.tiger_vintage()} "
            "polygon geometry (OGC:CRS84), joined on geoid via "
            "tools/lib/tiger_join.",
        "bbox": "Derived. GeoParquet 1.1 bounding-box covering column.",
    }
    type_map = {
        "geoid": "string", "geo_name": "string", "population": "float64",
        "personal_income_total": "float64",
        "per_capita_personal_income": "float64", "gdp_total": "float64",
        "gdp_per_capita": "float64", "real_gdp_2025": "float64",
        "real_gdp_2020": "float64", "real_gdp_cagr_5yr": "float64",
        "dividends_interest_rent_share": "float64",
        "transfer_receipts_share": "float64",
        "largest_industry_code": "string", "largest_industry": "string",
    }
    order = HEADLINE_COLUMNS
    cols = [
        {"name": name, "type": type_map[name], "description": descriptions[name]}
        for name in order
    ]
    cols.append({"name": "geometry", "type": "geometry",
                 "description": descriptions["geometry"]})
    cols.append({"name": "bbox", "type": "struct",
                 "description": descriptions["bbox"]})
    return cols


def _style_asset_docs() -> list:
    return [
        {"file": "gdp-per-capita.json", "title": "GDP per capita",
         "default": True, "description": (
             f"GDP per capita, {HEADLINE_YEAR}, sequential blue, 6 buckets "
             "at measured quantile breaks. Energy and finance counties are "
             "dramatic outliers (see AGENTS.md)."
         )},
        {"file": "per-capita-income.json", "title": "Per-capita personal income",
         "default": False, "description": (
             f"Per-capita personal income, {HEADLINE_YEAR}, sequential "
             "green, 6 buckets at measured quantile breaks."
         )},
        {"file": "real-gdp-cagr.json", "title": "Real GDP growth, 5-year CAGR",
         "default": False, "description": (
             f"Compound annual growth rate of real GDP, {CAGR_BASE_YEAR}-"
             f"{HEADLINE_YEAR}, diverging teal (shrinking) to maroon "
             "(growing), anchored at 0: every teal shade is a county whose "
             "real GDP shrank, every maroon shade is a county that held "
             "steady or grew, each shaded by quantile within its own sign."
         )},
        {"file": "largest-industry.json", "title": "Largest industry by GDP share",
         "default": False, "description": (
             f"Categorical: the CAGDP2 top-level NAICS sector with the "
             f"largest share of county GDP in {HEADLINE_YEAR}, one color "
             "per sector."
         )},
        {"file": "transfer-receipts-share.json",
         "title": "Transfer-receipts share of income", "default": False,
         "description": (
             f"Share of {HEADLINE_YEAR} personal income from government "
             "transfer receipts (Social Security, Medicare, Medicaid and "
             "more), sequential amber, 6 buckets at measured quantile "
             "breaks."
         )},
        {"file": "dividends-interest-rent-share.json",
         "title": "Dividends, interest and rent share", "default": False,
         "description": (
             f"Share of {HEADLINE_YEAR} personal income from dividends, "
             "interest and rent, sequential purple, 6 buckets at measured "
             "quantile breaks. Highlights retirement and wealth "
             "destinations."
         )},
    ]


def _description(stats: dict, vintage: str) -> str:
    year_lo = min(r[1] for r in stats["year_range"])
    year_hi = max(r[2] for r in stats["year_range"])
    body = (
        f"County-, state- and region-level economic accounts from the "
        f"[Bureau of Economic Analysis Regional Economic Accounts]"
        f"(https://apps.bea.gov/regional/downloadzip.htm), reshaped from "
        f"five bulk tables (CAGDP2 GDP by county, CAGDP9 real GDP by "
        f"county, CAINC1 personal income summary, CAINC4 personal income "
        f"by component, CAINC30 economic profile) into one long table: "
        f"{stats['row_count']:,} rows spanning {year_lo}-{year_hi}, vintage "
        f"{vintage}. Non-spatial, keyed on BEA's own GeoFIPS; read "
        f"[AGENTS.md](AGENTS.md) for the join to TIGER county geometry, "
        f"BEA's combined-geography GeoFIPS quirks (a Virginia "
        f"independent-city crosswalk, Hawaii's Kalawao+Maui fold, "
        f"Connecticut's county-to-planning-region switch) and the "
        f"suppression columns. BEA revises prior years on every release "
        f"and this collection replaces its whole time series each build; "
        f"see versions.json for prior vintages."
    )
    return meta_lib.render_description(
        meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID), body,
    )


def _readme_body(vintage: str, stats: dict, joined: dict) -> str:
    data_url = (
        "https://data.source.coop/portolan-mirrors/us-federal-data/"
        "economy/bea_regional_accounts/bea_regional_accounts.parquet"
    )
    by_table_rows = "\n".join(
        f"| `{t}` | {TABLE_TITLES[t]} | {c:,} |"
        for t, c in stats["by_table"]
    )
    year_rows = "\n".join(
        f"| `{t}` | {lo}-{hi} |" for t, lo, hi in stats["year_range"]
    )
    level_rows = "\n".join(
        f"| {lvl} | {c:,} |" for lvl, c in stats["by_level"]
    )
    geoid_count_check = readme_lib.claim_check(
        "bea-county-geoid-count",
        f"SELECT count(DISTINCT geoid) AS n FROM read_parquet('{data_url}') "
        f"WHERE geo_level = 'county' HAVING n != {stats['n_county_geoids']};",
    )
    table_col = '"table"'
    zero_check = readme_lib.claim_check(
        "bea-zero-never-suppressed",
        f"SELECT geoid, {table_col}, line_code, year FROM "
        f"read_parquet('{data_url}') WHERE value = 0 AND "
        "value_suppressed_reason IS NOT NULL LIMIT 10;",
    )
    suppression_rate = (
        100 * stats["n_suppressed"] / (stats["n_suppressed"] + stats["n_present"])
    )
    return f"""
County-, state- and region-level economic accounts from the Bureau of
Economic Analysis [Regional Economic
Accounts](https://apps.bea.gov/regional/downloadzip.htm): **{stats['row_count']:,}
rows**, vintage **{vintage}**, reshaped from five bulk CSV tables into one
long table (`geoid`, `table`, `line_code`, `year`, `value`). BEA's own
[Regional Economic Accounts
program](https://www.bea.gov/data/economic-accounts/regional) measures
local economic output and income by county, metropolitan area and state;
the [GDP-by-county
methodology](https://apps.bea.gov/scb/issues/2020/03-march/pdf/0320-county-level-gdp.pdf)
and [personal-income
methodology](https://www.bea.gov/system/files/methodologies/BEA-County-Personal-Income-Concepts-and-Methods.pdf)
pages describe how BEA estimates these figures. Read
[AGENTS.md](AGENTS.md) for the TIGER join, the GeoFIPS crosswalk and
tested queries.

## Tables

| Table | What it covers | Rows |
|---|---|---:|
{by_table_rows}

## Year ranges (measured)

| Table | Years |
|---|---|
{year_rows}

BEA revises prior years on every release (this release's own footer:
see AGENTS.md); this collection replaces its whole time series on each
build and keeps prior releases under `versions/` (see `versions.json`).

## Geography levels

| geo_level | Rows |
|---|---:|
{level_rows}

{stats['n_county_geoids']:,} distinct county-level `geoid` values. Only
`geo_level = 'county'` rows join to TIGER/Line county geometry; `state`,
`region` and `nation` rows are BEA's own rollups and carry no TIGER
geometry. See AGENTS.md for BEA's combined-geography GeoFIPS codes (a
Virginia independent-city crosswalk, Hawaii's Kalawao+Maui fold,
Connecticut's switch to planning regions) and which ones TIGER 2026
matches.
{geoid_count_check}

## Suppression

{stats['n_suppressed']:,} of {stats['n_suppressed'] + stats['n_present']:,}
value cells ({suppression_rate:.1f}%) are NULL because BEA withheld or did
not report them (`value_suppressed_reason` holds why); a literal 0 is
always a real measured zero. See AGENTS.md for the rate by table.
{zero_check}

## Quick Start

```sql
INSTALL httpfs; LOAD httpfs;
SELECT geoid, geo_name, year, value
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.parquet')
WHERE \"table\" = 'CAINC1' AND line_code = '3' AND geo_level = 'county'
  AND year = {HEADLINE_YEAR}
ORDER BY value DESC
LIMIT 10;
```

## Per-capita personal income, top counties

```sql
SELECT geoid, geo_name, value AS per_capita_income
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.parquet')
WHERE \"table\" = 'CAINC1' AND line_code = '3' AND geo_level = 'county'
  AND year = (SELECT max(year) FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.parquet'))
ORDER BY value DESC
LIMIT 10;
```

## Joined copies and map

Two "middle path" joined-copy GeoParquet files ship alongside the long
table, both for {HEADLINE_YEAR}, geometry from TIGER/Line
{tiger_lib.tiger_vintage()}:

- `bea_regional_accounts_county.parquet`: {joined['county_rows']:,} counties
  (per-capita personal income, GDP per capita, 5-year real GDP CAGR,
  largest industry by GDP share, two personal-income shares). Virginia and
  Hawaii combination-area values are repeated across their TIGER
  component counties/cities so the map has no gap there (see AGENTS.md).
- `bea_regional_accounts_state.parquet`: {joined['state_rows']:,} states,
  the same indicators, BEA's own state-level rollup.

The county copy also drives this collection's PMTiles and its six named
map styles (GDP per capita, per-capita personal income, real GDP 5-year
CAGR, largest industry by GDP share, transfer-receipts share, and
dividends/interest/rent share) — open it in the data browser (link at the
top of this page) to switch between them.

## Suggested uses

{meta_lib.render_suggested_uses(meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID))}

Beyond those attested uses: mapping GDP per capita or real GDP growth by
county (CAGDP2/CAGDP9, or the county-joined copy above); comparing a
county's industry mix by GDP share; measuring reliance on federal
transfer payments (CAINC30/CAINC4's transfer-receipts share); or joining
to BLS county employment and wages for output-per-job measures, as the
next section shows.

## Output per job: this collection joined to QCEW employment

The pattern worth stealing reads both economy collections at once. This
table measures the output. [`economy/qcew_county`](../qcew_county/README.md)
counts the covered jobs. The two share `geoid` and `year`, so one join
gives GDP per covered job for every county.

```sql
WITH gdp AS (
  SELECT geoid, geo_name, value * 1000 AS gdp_dollars
  FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.parquet')
  WHERE "table" = 'CAGDP2' AND line_code = '1' AND geo_level = 'county'
    AND year = 2025 AND value IS NOT NULL
),
jobs AS (
  SELECT geoid, employment
  FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/year=2025/qcew_county.parquet')
  WHERE agglvl_code = '70' AND employment > 0
)
SELECT geoid, geo_name, employment,
       round(gdp_dollars / employment) AS gdp_per_job
FROM gdp JOIN jobs USING (geoid)
ORDER BY gdp_per_job DESC
LIMIT 10;
```

West Texas oil counties lead the result. Check the join loss before you
trust a national total. A direct `geoid` join drops every Virginia
independent-city combination and Hawaii's Kalawao fold, because QCEW
reports those as single TIGER counties. The `bea_tiger_crosswalk.parquet`
asset resolves them. The Connecticut legacy county codes drop too, for
the reason the crosswalk section above gives. QCEW also covers Puerto
Rico and the US Virgin Islands, which this collection does not.

## Limitations

County GDP and income are allocated from state totals using a mix of
source data and statistical models (BEA's own [GDP-by-county
methodology](https://apps.bea.gov/scb/issues/2020/03-march/pdf/0320-county-level-gdp.pdf)
and [personal-income
methodology](https://www.bea.gov/system/files/methodologies/BEA-County-Personal-Income-Concepts-and-Methods.pdf)
describe the allocation), not a direct county-level census; small-county
industry detail is more heavily modeled and more often suppressed (see the
suppression rate by table in AGENTS.md). BEA's own combined-geography
codes (Virginia, Hawaii, Connecticut, and historical Alaska/Wisconsin
boundaries) mean `geoid` is not always a single TIGER county; read
AGENTS.md before joining. This collection covers the 50 states and DC
only: BEA's county-level tables do not report Puerto Rico or the other US
territories.
""".strip()


def _write_agents_md(
    vintage: str, stats: dict, con, crosswalk_df, joined: dict,
) -> None:
    data_url = (
        "https://data.source.coop/portolan-mirrors/us-federal-data/"
        "economy/bea_regional_accounts/bea_regional_accounts.parquet"
    )
    crosswalk_url = (
        "https://data.source.coop/portolan-mirrors/us-federal-data/"
        "economy/bea_regional_accounts/bea_tiger_crosswalk.parquet"
    )
    county_joined_url = (
        "https://data.source.coop/portolan-mirrors/us-federal-data/"
        "economy/bea_regional_accounts/bea_regional_accounts_county.parquet"
    )
    top_gdp_per_capita = con.execute(
        f"SELECT geoid, geo_name, gdp_per_capita FROM "
        f"read_parquet('{joined['county_path']}') "
        "ORDER BY gdp_per_capita DESC LIMIT 5"
    ).fetchall()
    top_gdp_rows = "\n".join(
        f"| {g} | {n} | {v:,.0f} |" for g, n, v in top_gdp_per_capita
    )
    suppression_by_table = con.execute(
        "SELECT \"table\", "
        "  sum(CASE WHEN value_suppressed_reason IS NOT NULL THEN 1 ELSE 0 END) AS n_sup, "
        "  count(*) AS n_total "
        "FROM t WHERE value IS NOT NULL OR value_suppressed_reason IS NOT NULL "
        "GROUP BY 1 ORDER BY 1"
    ).fetchall()
    suppression_rows = "\n".join(
        f"| `{t}` | {100 * sup / total:.1f}% ({sup:,} of {total:,}) |"
        for t, sup, total in suppression_by_table
    )
    top_income = con.execute(
        "SELECT geoid, geo_name, value FROM t WHERE \"table\"='CAINC1' "
        "AND line_code='3' AND geo_level='county' "
        "AND year=(SELECT max(year) FROM t WHERE \"table\"='CAINC1') "
        "ORDER BY value DESC LIMIT 5"
    ).fetchall()
    sf_gdp_total = con.execute(
        "SELECT value FROM t WHERE \"table\"='CAGDP2' AND geoid='06075' "
        "AND line_code='1' AND year=2024"
    ).fetchone()
    top_income_rows = "\n".join(
        f"| {g} | {n} | {v:,.0f} |" for g, n, v in top_income
    )
    transfer_share = con.execute(
        "SELECT geoid, geo_name, value FROM t WHERE \"table\"='CAINC30' "
        "AND geo_level='county' "
        "AND year=(SELECT max(year) FROM t WHERE \"table\"='CAINC30') "
        "ORDER BY value DESC LIMIT 1"
    ).fetchall()
    n_va_tiger = sum(1 for r in crosswalk_df.itertuples() if r.bea_geoid.startswith("51"))
    unmatched_rows = "\n".join(
        f"| {label} | {count} | {years} | {note} |"
        for label, count, years, note in UNMATCHED_HISTORICAL
    )
    text = f"""# Agent guide: BEA regional economic accounts

Long-format table, one row per area/table/line/year ({stats['row_count']:,}
rows, vintage `{vintage}`, release date in `bea:release_date` in
collection.json). Non-spatial Parquet (no geometry column), zstd,
dictionary-encoded `table`/`geo_level`. Public domain (US government
work); BEA asks to be cited.

Data: `{data_url}`
Crosswalk: `{crosswalk_url}`

## Keys

| Column | Use |
|---|---|
| `geoid` | BEA's own GeoFIPS, 5 characters. Joins one-to-one to [us-census-tiger]({tiger_catalog_url()}) county GEOIDs for `geo_level = 'county'` rows that are not one of the quirks below. State/region/nation rows carry no TIGER geometry. |
| `table` + `line_code` | Together identify one BEA measure (for example `CAINC1` + `3` = per-capita personal income). `line_code` alone repeats across tables with different meanings. |
| `geoid` + `table` + `line_code` + `year` | Unique row. |

## Why `geoid` is not always one TIGER county

BEA keeps its own combined-geography codes rather than a county's real
FIPS code in five situations, all kept verbatim in this table and
resolved (where resolvable) in the crosswalk asset above:

1. **Virginia independent-city combinations** (23 codes, `519xx`, every
   year): BEA's [County Personal Income: Concepts and
   Methods](https://www.bea.gov/system/files/methodologies/BEA-County-Personal-Income-Concepts-and-Methods.pdf),
   paragraph 1.49(2), states "The independent cities of Virginia with
   populations of less than 100,000 have been combined with an adjacent
   county and given codes starting at 901."
   The crosswalk has one row per component; a `519xx` code never appears
   split in BEA's own data. {n_va_tiger} crosswalk rows total.
2. **Hawaii: Kalawao folded into Maui** (`15901`, every year). TIGER
   carries Kalawao (`15005`) and Maui (`15009`) separately; the crosswalk
   maps `15901` to both.
3. **Connecticut: counties to planning regions.** BEA's own footnote:
   "Estimates for 2024 forward reflect Connecticut county-level
   statistics using the states nine planning regions." Measured in this
   release: the 8 legacy county codes (`09001`-`09015`) are NULL from
   2024 forward, and the 9 planning-region codes (`09110`-`09190`) are
   NULL before 2024 — perfectly complementary, never both populated for
   the same year. The planning-region codes equal TIGER/Line 2026's own
   Connecticut GEOIDs exactly (no crosswalk row needed); the legacy
   county codes match nothing in TIGER 2026 and need an older TIGER
   vintage, which this catalog does not carry.
4. **Wisconsin: Shawano+Menominee before 1989** (`55901`), same
   complementary-coverage pattern as Connecticut, just older (measured
   cutoff: 1988/1989) and smaller (one code, one county pair).
5. **Alaska: historical census areas and divisions** (25 codes), each
   superseded on its own date per BEA's footnote (1979 through 2019).

### Measured, no TIGER 2026 match at all

| Codes | Count | Populated years | Why |
|---|---:|---|---|
{unmatched_rows}

### Measured, TIGER-only (BEA's county tables do not cover them)

91 TIGER 2026 county-equivalent GEOIDs have no BEA row at any geo_level:
78 Puerto Rico municipios, 5 American Samoa, 4 Northern Mariana Islands, 3
US Virgin Islands and 1 Guam. BEA's regional accounts cover the 50 states
and DC only.

## Suppression rate by table (measured)

| Table | Suppressed |
|---|---|
{suppression_rows}

A literal `0` in `value` is always a real measured zero: BEA marks every
withheld cell with `(D)`, `(NA)` or `(NM)` (confirmed against this
release's own footnote file), never a 0 placeholder. Do not `COALESCE`
`value` to 0 before checking `value_suppressed_reason`, or a suppressed
cell silently becomes a real zero in a sum or mean.

## Recipes (all run against this release's output)

Per-capita personal income, top 5 counties, latest year:

```sql
SELECT geoid, geo_name, value AS per_capita_income
FROM read_parquet('{data_url}')
WHERE "table" = 'CAINC1' AND line_code = '3' AND geo_level = 'county'
  AND year = (SELECT max(year) FROM read_parquet('{data_url}') WHERE "table"='CAINC1')
ORDER BY value DESC LIMIT 5;
```

Result:

| geoid | geo_name | Per-capita income |
|---|---|---:|
{top_income_rows}

GDP by industry for one county (join `line_code` to `description` for
human-readable industry names):

```sql
SELECT line_code, description, year, value
FROM read_parquet('{data_url}')
WHERE "table" = 'CAGDP2' AND geoid = '06075' AND year = 2024
ORDER BY line_code;
```

Result (first row): San Francisco, CA all-industry-total GDP in 2024 was
${sf_gdp_total[0]:,.0f} thousand.

Resolve a Virginia combination-area code to its component TIGER counties:

```sql
SELECT bea_geoid, bea_geo_name, tiger_geoid, tiger_name
FROM read_parquet('{crosswalk_url}')
WHERE bea_geoid = '51919';
```

County with the highest measured transfer-receipts total in CAINC30,
latest year (sanity-check only; CAINC30's line codes are totals, not
shares — divide by CAINC1 personal income for a share):

```sql
SELECT geoid, geo_name, value
FROM read_parquet('{data_url}')
WHERE "table" = 'CAINC30' AND geo_level = 'county'
  AND year = (SELECT max(year) FROM read_parquet('{data_url}') WHERE "table"='CAINC30')
ORDER BY value DESC LIMIT 1;
```

Result: {transfer_share[0][1]} ({transfer_share[0][0]}),
${transfer_share[0][2]:,.0f} thousand in total transfer receipts.

Top 5 counties by GDP per capita, {HEADLINE_YEAR} (from the county-joined
copy, not the long table):

```sql
SELECT geoid, geo_name, gdp_per_capita
FROM read_parquet('{county_joined_url}')
ORDER BY gdp_per_capita DESC LIMIT 5;
```

Result:

| geoid | geo_name | GDP per capita ($) |
|---|---|---:|
{top_gdp_rows}

## Joined copies, PMTiles and styles

`bea_regional_accounts_county.parquet` and `bea_regional_accounts_state.parquet`
are the "middle path" joined copies (`tools/lib/tiger_join.write_joined_copy`):
the {HEADLINE_YEAR} headline slice (see `_headline_table` in
`tools/build_bea.py` for the exact pivot) joined to TIGER/Line
{tiger_lib.tiger_vintage()} polygon geometry. Measured TIGER join report,
this build:

- County: {joined['county_report']['matched']:,}/{joined['county_report']['df_rows']:,}
  rows matched a TIGER county GEOID; {joined['county_report']['unmatched_df']['count']}
  unmatched df geoid(s); {joined['county_report']['unmatched_tiger']['count']}
  TIGER county/city feature(s) this slice never references (mostly US
  territories BEA does not cover, and counties already folded into their
  state total if that state reports no counties at all this year, neither
  of which this collection claims to cover). The unmatched df geoid(s) are
  the legacy Connecticut county codes ({', '.join(joined['county_report']['unmatched_df']['examples'])}).
  `bea_regional_accounts_county.parquet` therefore carries
  {joined['county_report']['unmatched_df']['count']} row(s) with a real
  {HEADLINE_YEAR} value and a NULL `geometry`: TIGER {tiger_lib.tiger_vintage()}
  carries only Connecticut's 9 planning regions (see the Connecticut
  crosswalk note above). Filter `WHERE geometry IS NOT NULL` before
  mapping this asset, or those rows render as a gap.
- State: {joined['state_report']['matched']:,}/{joined['state_report']['df_rows']:,}
  rows matched (BEA's 5-digit state GeoFIPS is truncated to the bare
  2-digit STATEFP before this join; see the county-joined copy's own
  `table:columns` note on `geoid`).

**Join trap, fixed 2026-12-04**: `_headline_sql` used to `GROUP BY
geoid, geo_name`, not `geoid` alone. BEA's own CAINC1/CAINC4/CAINC30
tables carry a trailing `*` on some single-county `geo_name` values
(e.g. "Aleutians East Borough, AK*") that its CAGDP2/CAGDP9 tables omit
for that identical geoid -- a BEA source-table footnote inconsistency,
not a real naming difference. Grouping by the raw `geo_name` split 18
real county geoids into two half-NULL rows apiece: one row carried
`population`/`personal_income_total`/`per_capita_personal_income` from
the asterisked tables with `gdp_total` and every other GDP column NULL,
the other carried `gdp_total`/`real_gdp_2025`/`real_gdp_2020` from the
plain tables with `population` NULL -- so `gdp_per_capita`
(`gdp_total * 1000 / population`) was silently NULL for all 18 geoids,
never flagged as suppressed. The fix groups by `geoid` alone and
normalizes `geo_name` with `trim(geo_name, '*')` before picking a
value, so every source table's columns for one geoid land in the one
row. This was a build-time bug, not BEA-published data; it never
affected `bea_regional_accounts.parquet` (the long table), only the
county-joined copy.

The county copy also backs this collection's PMTiles (layer `counties`)
and its six named map styles: GDP per capita (sequential blue, default),
per-capita personal income (sequential green), real GDP 5-year CAGR
(diverging teal/maroon), largest industry by GDP share (categorical, 15
sectors), transfer-receipts share (sequential amber) and dividends/
interest/rent share (sequential purple). Every sequential/diverging
style's breaks are measured quantiles of the county-joined copy's own
column (`_measured_breaks` in `tools/build_bea.py`), recomputed every
build; none is hand-typed. The palette uses a different hue family from
`energy/eia860m_generators`' warm energy-technology colors. The clash
check against `economy/qcew_county` is now complete: that collection's
default is a pink-to-purple pay ramp, this one's default is a blue GDP
ramp, so the two read apart in a card grid. The one near-collision is
this collection's purple dividends/interest/rent ramp against QCEW's
purple public-share ramp. Neither is a default, so no catalog page shows
them side by side.

## How this file was built

`tools/build_bea.py` downloads the five keyless bulk zips from
https://apps.bea.gov/regional/downloadzip.htm, reads each one's own
combined `<TABLE>__ALL_AREAS_*.csv` (dropping the trailing footer/note
rows by requiring a 5-digit GeoFIPS), melts the wide year columns to long
rows, decodes `line_code` against that same zip's own
`<TABLE>__definition.xml`, and converts BEA's `(D)`/`(NA)`/`(NM)` codes to
NULL plus a reason via `tools/lib/nulls.suppress_to_null` before any
numeric coercion. Written as a single Parquet file (not hive-partitioned
by table): the full long-format reshape is small ({stats['row_count']:,}
rows), so one file lets a reader filter on `table`/`geoid`/`year` via
Parquet row-group statistics (sorted `table`, `geoid`, `line_code`, `year`
before writing) without needing to know a partition layout up front.

## Related collections

- [us-census-tiger]({tiger_catalog_url()}): the TIGER county/state geometry
  this collection's `geoid` joins to.
- `economy/qcew_county` (built, same catalog): BLS county employment and
  wages. It joins on `geoid` and `year`. See the output-per-job recipe in
  this collection's README. QCEW reports Virginia independent cities and
  Hawaii's Kalawao as separate TIGER counties, so resolve this
  collection's combination codes through `bea_tiger_crosswalk.parquet`
  before you join. QCEW covers Puerto Rico and the US Virgin Islands.
  This collection does not.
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
