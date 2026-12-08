#!/usr/bin/env python3
"""Builder for economy/bea_regional_accounts.

BEA publishes bulk CSV zips at https://apps.bea.gov/regional/downloadzip.htm.
``TABLES`` lists the zips that this builder reads. Each zip has one
combined ``<TABLE>__ALL_AREAS_<first>_<last>.csv`` with one column per
year, a ``<TABLE>__Footnotes.html`` and a ``<TABLE>__definition.xml``.
The builder reshapes the combined CSV into one long table.

Facts that the code depends on:

- BEA revises earlier years in each release. The collection is
  ``versioned: true`` in tools/sources.yaml and each build replaces the
  full series.
- BEA marks a withheld cell with ``(D)``, ``(NA)`` or ``(NM)``. The
  builder writes NULL there with ``nulls.suppress_to_null``. A literal 0
  is a value that BEA published, so the builder does not call
  ``nulls.assert_no_zero_filled``.
- ``geoid`` is BEA's GeoFIPS. Some codes are not TIGER county GEOIDs:
  combination codes, and codes that end before the latest year.
  ``bea_tiger_crosswalk.parquet`` maps the combination codes.
  ``_measure_docs`` measures each group, and the docs state the counts.
- ``_check_footnote_quotes`` stops the build if a footnote sentence that
  the docs quote is not in BEA's footnote file.

The probe type in tools/sources.yaml is "manual". ``probe()`` compares
the HTTP Last-Modified date of the zips with versions.json.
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
from lib.fedcommon import PUBLIC_BASE, STAGING, log, now_iso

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

# The published URLs that the docs print.
PUBLIC_COLL = f"{PUBLIC_BASE}/{SUB_CATALOG}/{COLLECTION_ID}"
DATA_URL = f"{PUBLIC_COLL}/{COLLECTION_ID}.parquet"
CROSSWALK_URL = f"{PUBLIC_COLL}/bea_tiger_crosswalk.parquet"
COUNTY_URL = f"{PUBLIC_COLL}/{COLLECTION_ID}_county.parquet"
STATE_URL = f"{PUBLIC_COLL}/{COLLECTION_ID}_state.parquet"

# Sentences that the docs quote from BEA's <TABLE>__Footnotes.html files.
# build() stops if a file does not hold its sentence. Only the GDP tables
# define (D). Only the income tables hold the Wisconsin note.
FOOTNOTE_CODES = (
    "(D) Not shown to avoid disclosure of confidential information; "
    "estimates are included in higher-level totals.",
    "(NA) Not available.",
    "(NM) Not meaningful.",
)
FOOTNOTE_CONNECTICUT = (
    "Estimates for 2024 forward reflect Connecticut county-level "
    "statistics using the state\u2019s nine planning regions."
)
FOOTNOTE_WISCONSIN = (
    "Shawano, WI and Menominee, WI are combined as Shawano (incl. "
    "Menominee), WI for the years prior to 1989."
)
FOOTNOTE_QUOTE_TABLES = {
    "CAGDP2": (*FOOTNOTE_CODES, FOOTNOTE_CONNECTICUT),
    "CAINC1": (FOOTNOTE_WISCONSIN,),
}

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

CROSSWALK_TITLE = "BEA-to-TIGER GEOID crosswalk (Virginia and Hawaii combination areas)"
DATA_DESCRIPTION = (
    "One row per area, table, line and year, reshaped from BEA's wide "
    "bulk CSVs. No geometry. See AGENTS.md for the county codes that are "
    "not one TIGER county and for tested queries."
)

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

# The crosswalk rows: each BEA combination code with the TIGER county
# GEOIDs that it combines. The rows are hand-made from BEA's area names
# and the TIGER/Line county names. These rows are published data.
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
# The QCEW partition that the README's output-per-job query reads.
QCEW_URL = (
    f"{PUBLIC_BASE}/economy/qcew_county/year={HEADLINE_YEAR}/"
    "qcew_county.parquet"
)
INDUSTRY_SECTOR_CODES = [
    "3", "6", "10", "11", "12", "34", "35", "36", "45", "50", "59", "68",
    "75", "82", "83",
]

# One color for each industry line of the largest-industry style.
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
    geo = _measure_docs(con, joined, crosswalk_df, coll["bea:footer_notes"])
    body = _readme_body(vintage, stats, joined, geo)
    readme_lib.write_readme(SUB_CATALOG, COLLECTION_ID, body)
    _write_agents_md(vintage, stats, con, crosswalk_df, joined, geo)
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
            _check_footnote_quotes(zf, table)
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
    geo = _measure_docs(con, joined, crosswalk_df, footer_notes)
    headline_columns = _headline_table_columns(geo)
    extra_assets = {
        "crosswalk": stac_lib.data_asset(
            crosswalk_path, CROSSWALK_TITLE,
            row_count=len(crosswalk_df),
            description=_crosswalk_asset_description(geo),
            primary_geometry=None, key="crosswalk",
        )[1],
        "county-joined": stac_lib.data_asset(
            joined["county_path"],
            f"County headline indicators, {HEADLINE_YEAR}, joined to TIGER geometry",
            row_count=joined["county_rows"],
            description=_county_joined_description(joined, geo),
            primary_geometry="geometry", key="county-joined",
        )[1],
        "state-joined": stac_lib.data_asset(
            joined["state_path"],
            f"State headline indicators, {HEADLINE_YEAR}, joined to TIGER geometry",
            row_count=joined["state_rows"],
            description=_state_joined_description(joined, geo),
            primary_geometry="geometry", key="state-joined",
        )[1],
    }
    extra_assets["crosswalk"]["table:columns"] = _crosswalk_columns()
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
        data_description=DATA_DESCRIPTION,
        primary_geometry=None,
        extra_assets=extra_assets,
        pmtiles_path=joined["pmtiles_path"],
        pmtiles_title="BEA regional accounts, county headline PMTiles (layer: counties)",
        pmtiles_description=_pmtiles_description(),
        styles=_style_asset_docs(),
        thumbnail_description=_thumbnail_description(),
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

    body = _readme_body(vintage, stats, joined, geo)
    readme_lib.write_readme(SUB_CATALOG, COLLECTION_ID, body)
    _write_agents_md(vintage, stats, con, crosswalk_df, joined, geo)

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
    """Write the county and state joined copies and the county PMTiles.

    The function keeps a geoid that has a value in one headline column or
    more. `real_gdp_2020` is a headline column. A code with a
    CAGR_BASE_YEAR value and no HEADLINE_YEAR value therefore stays in
    the copy. `_measure_docs` counts those rows for the docs.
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


def _run_doc_sql(con, sql: str) -> list:
    """Run a documented query on the local copy of this collection.

    The docs print the published URL. This function replaces that URL
    prefix with the local directory and runs the same text. A stated
    result is then the output of the printed query.
    """
    return con.execute(
        sql.replace(f"{PUBLIC_COLL}/", f"{COLL_DIR}/")
    ).fetchall()


def _declared_crs(path: Path) -> tuple[str, str]:
    """The CRS that a GeoParquet file declares, as (name, 'AUTHORITY:code').

    GeoParquet sets OGC:CRS84 as the CRS of a column that declares none.
    """
    import pyarrow.parquet as pq

    geo = json.loads(pq.read_schema(path).metadata[b"geo"])
    crs = geo["columns"][geo["primary_column"]].get("crs")
    if crs is None:
        return "WGS 84", "OGC:CRS84"
    ident = crs.get("id") or {}
    return crs.get("name", ""), f"{ident.get('authority')}:{ident.get('code')}"


def _check_footnote_quotes(zf: zipfile.ZipFile, table: str) -> None:
    """Stop the build if a footnote file lacks a sentence that the docs quote."""
    import html
    import re

    quotes = FOOTNOTE_QUOTE_TABLES.get(table, ())
    if not quotes:
        return
    raw = zf.read(f"{table}__Footnotes.html").decode("cp1252")
    text = html.unescape(re.sub(r"<[^>]+>", " ", raw)).replace("\xa0", " ")
    text = re.sub(r"\s+", " ", text)
    for quote in quotes:
        if quote not in text:
            raise SystemExit(f"{table}: footnote file lacks the text {quote!r}")


def _measure_docs(con, joined: dict, crosswalk_df, footer_notes: dict) -> dict:
    """Measure the geography facts that the published docs state.

    The function reads the local long table (view `t`), the county copy
    and the crosswalk. It makes no network call.
    """
    one = lambda sql: con.execute(sql).fetchone()
    county = f"read_parquet('{joined['county_path']}')"
    max_year = one("SELECT max(year) FROM t")[0]
    con.execute("""
        CREATE OR REPLACE TEMP TABLE code_span AS
        SELECT geoid,
               max(trim(geo_name, '*')) AS name,
               max(right(trim(geo_name, '*'), 2)) AS st,
               min(year) FILTER (WHERE value IS NOT NULL) AS first_year,
               max(year) FILTER (WHERE value IS NOT NULL) AS last_year
        FROM t WHERE geo_level = 'county' GROUP BY geoid
    """)
    n_county = one("SELECT count(*) FROM code_span")[0]
    n_direct = one(
        f"SELECT count(*) FROM code_span WHERE geoid IN "
        f"(SELECT geoid FROM {county} WHERE geometry IS NOT NULL)"
    )[0]

    combo = sorted(set(crosswalk_df["bea_geoid"]))
    combo_sql = ", ".join(f"'{g}'" for g in combo)
    combo_first, combo_last_min = one(
        f"SELECT max(first_year), min(last_year) FROM code_span "
        f"WHERE geoid IN ({combo_sql})"
    )
    tiger_sql = ", ".join(f"'{g}'" for g in sorted(set(crosswalk_df["tiger_geoid"])))
    n_component_in_table = one(
        f"SELECT count(*) FROM code_span WHERE geoid IN ({tiger_sql})"
    )[0]
    n_expanded = one(
        f"SELECT count(*) FROM {county} WHERE geoid IN ({tiger_sql})"
    )[0]

    ended = con.execute(f"""
        SELECT st, count(*), min(geoid), max(geoid), min(last_year), max(last_year)
        FROM code_span WHERE last_year < {max_year} GROUP BY st ORDER BY st
    """).fetchall()
    n_ended = sum(r[1] for r in ended)
    ended_in_copy = con.execute(f"""
        SELECT st, count(*), count(*) FILTER (WHERE geometry IS NULL)
        FROM code_span JOIN {county} USING (geoid)
        WHERE last_year < {max_year} GROUP BY st ORDER BY st
    """).fetchall()
    if n_direct + len(combo) + n_ended != n_county:
        raise SystemExit(
            f"assumption broken: {n_direct} direct + {len(combo)} "
            f"combination + {n_ended} ended codes != {n_county} county codes"
        )
    # Codes that start when an ended code of the same state stops.
    successors = con.execute(f"""
        SELECT s.st, count(*), min(s.geoid), max(s.geoid), s.first_year,
               list(s.geoid || ' (' || s.name || ')' ORDER BY s.geoid)
        FROM code_span s
        WHERE s.last_year = {max_year} AND s.first_year IN (
          SELECT e.last_year + 1 FROM code_span e
          WHERE e.st = s.st AND e.last_year < {max_year})
          AND s.st IN ('CT', 'WI')
        GROUP BY s.st, s.first_year ORDER BY s.st
    """).fetchall()

    null_geom = [r[0] for r in con.execute(
        f"SELECT geoid FROM {county} WHERE geometry IS NULL ORDER BY geoid"
    ).fetchall()]
    metric_cols = [c for c in HEADLINE_COLUMNS if c not in ("geoid", "geo_name")]
    null_geom_cols = []
    if null_geom:
        counts = one(
            "SELECT " + ", ".join(f"count({c})" for c in metric_cols)
            + f" FROM {county} WHERE geometry IS NULL"
        )
        null_geom_cols = [c for c, n in zip(metric_cols, counts) if n]
    n_cagr_null, n_cagr_null_ct = one(
        f"SELECT count(*), count(*) FILTER (WHERE geoid LIKE '09%') FROM "
        f"{county} WHERE geometry IS NOT NULL AND real_gdp_cagr_5yr IS NULL"
    )

    n_state = one(
        "SELECT count(DISTINCT geoid) FROM t WHERE geo_level = 'state'"
    )[0]
    # TIGER state features with no BEA state row, from the join report.
    tiger_states = joined["state_report"]["unmatched_tiger"]
    if tiger_states["count"] != len(tiger_states["examples"]):
        raise SystemExit(
            "assumption broken: the state join report does not list each "
            "TIGER state feature that has no BEA row"
        )
    tiger_only_states = sorted(tuple(e) for e in tiger_states["examples"])
    prefix_sql = ", ".join(f"'{code}'" for code, _ in tiger_only_states)
    n_territory = one(
        f"SELECT count(*) FROM code_span WHERE left(geoid, 2) IN ({prefix_sql})"
    )[0] if tiger_only_states else 0
    if n_component_in_table or n_territory:
        raise SystemExit(
            f"assumption broken: {n_component_in_table} crosswalk component "
            f"code(s) and {n_territory} code(s) of a state without a BEA "
            "row occur as a county geoid in the long table"
        )
    n_shared_line_codes = one("""
        SELECT count(*) FROM (
          SELECT line_code FROM t GROUP BY line_code
          HAVING count(DISTINCT description) > 1)
    """)[0]
    n_duplicate_keys = one("""
        SELECT count(*) FROM (
          SELECT geoid, "table", line_code, year FROM t
          GROUP BY ALL HAVING count(*) > 1)
    """)[0]
    crs_name, crs_code = _declared_crs(joined["county_path"])
    state_crs = _declared_crs(joined["state_path"])
    if state_crs != (crs_name, crs_code):
        raise SystemExit(
            f"assumption broken: the state copy declares {state_crs}, "
            f"the county copy declares {(crs_name, crs_code)}"
        )
    return {
        "max_year": max_year, "n_county": n_county, "n_direct": n_direct,
        "combo": combo, "combo_first": combo_first,
        "combo_last_min": combo_last_min,
        "n_va_codes": sum(1 for g in combo if g.startswith("51")),
        "n_expanded": n_expanded, "ended": ended, "n_ended": n_ended,
        "ended_in_copy": ended_in_copy, "successors": successors,
        "null_geom": null_geom, "null_geom_cols": null_geom_cols,
        "n_cagr_null": n_cagr_null, "n_cagr_null_ct": n_cagr_null_ct,
        "n_state": n_state, "tiger_only_states": tiger_only_states,
        "n_shared_line_codes": n_shared_line_codes,
        "n_duplicate_keys": n_duplicate_keys,
        "crs_name": crs_name, "crs_code": crs_code,
        "footer_notes": footer_notes,
    }


def _code_list(codes: list) -> str:
    return ", ".join(f"`{c}`" for c in codes)


def _crosswalk_asset_description(geo: dict) -> str:
    return (
        f"The {len(geo['combo'])} BEA combination codes ({geo['n_va_codes']} "
        "Virginia `519xx` codes and Hawaii's `15901`), each mapped to the "
        f"TIGER/Line {tiger_lib.tiger_vintage()} county and city GEOIDs "
        "that it combines. AGENTS.md lists the other county codes that "
        "are not a TIGER GEOID."
    )


def _county_joined_description(joined: dict, geo: dict) -> str:
    report = joined["county_report"]
    text = (
        f"{HEADLINE_YEAR} headline indicators with TIGER/Line "
        f"{tiger_lib.tiger_vintage()} county geometry: per-capita personal "
        "income, GDP per capita, 5-year real GDP growth, largest industry "
        "by GDP and two personal-income shares. "
        f"{report['matched']:,} of {report['df_rows']:,} rows have "
        "geometry. The value of each BEA combination code repeats on each "
        f"TIGER county and city in the crosswalk asset ({geo['n_expanded']} "
        "rows). "
    )
    if geo["null_geom"]:
        text += (
            f"{len(geo['null_geom'])} rows have a NULL geometry "
            f"({', '.join(geo['null_geom'])}). They hold a value only in "
            f"{', '.join(geo['null_geom_cols'])}. "
        )
    text += (
        f"The geometry column declares {geo['crs_name']} "
        f"({geo['crs_code']}). This file is the source of the PMTiles and "
        "the map styles."
    )
    return text


def _state_joined_description(joined: dict, geo: dict) -> str:
    return (
        f"The same {HEADLINE_YEAR} columns as the county-joined copy, from "
        "BEA's state-level rows, with TIGER/Line "
        f"{tiger_lib.tiger_vintage()} state geometry: "
        f"{joined['state_rows']} rows. The geometry column declares "
        f"{geo['crs_name']} ({geo['crs_code']})."
    )


def _pmtiles_description() -> str:
    return (
        f"County headline indicators for {HEADLINE_YEAR}, vector-tiled "
        "from the county-joined GeoParquet, with the properties that the "
        "map styles use."
    )


def _thumbnail_description() -> str:
    default = next(s for s in _style_asset_docs() if s["default"])
    return (
        f"County choropleth of {default['title']}, {HEADLINE_YEAR}, "
        "rendered from the default style and the county-joined copy."
    )


def _crosswalk_columns() -> list:
    return [
        {"name": "bea_geoid", "type": "string",
         "description": "BEA's combination code (a Virginia 519xx code or "
             "Hawaii's 15901)."},
        {"name": "bea_geo_name", "type": "string",
         "description": "BEA's GeoName for that code, verbatim."},
        {"name": "tiger_geoid", "type": "string",
         "description": f"One TIGER/Line {tiger_lib.tiger_vintage()} county "
             "or city GEOID that bea_geoid combines. One row per GEOID."},
        {"name": "tiger_name", "type": "string",
         "description": "The NAMELSAD of that TIGER feature."},
    ]


def _table_columns() -> list:
    descriptions = {
        "geoid": "BEA's area code (GeoFIPS), 5 characters, as published "
            "with quotes and the leading space removed. Some county-level "
            "codes are BEA combination codes or codes that BEA no longer "
            "reports. AGENTS.md lists them.",
        "geo_name": "BEA's area name (GeoName), verbatim. Some names end "
            "in '*'.",
        "geo_level": "Derived from geoid: 'nation' (00000), 'region' (one "
            f"of {len(REGION_CODES)} BEA region codes), 'state' (a state "
            "FIPS code plus 000) or 'county' (each other code).",
        "table": "The BEA bulk table of the row: "
            f"{', '.join(TABLES[:-1])} or {TABLES[-1]}.",
        "line_code": "BEA's LineCode within `table`. `description` holds "
            "its meaning. Filter on `table` and `line_code` together.",
        "description": "Derived. The Description of line_code in the "
            "<table>__definition.xml file of BEA's bulk zip.",
        "naics_code": "BEA's IndustryClassification field (for example "
            "'52', '11,21', '48-49'). NULL where BEA prints '...'.",
        "unit": "BEA's Unit field for the line (for example 'Thousands of "
            "dollars').",
        "year": "Calendar year.",
        "value": "The value in `unit`. NULL where BEA prints (D), (NA) or "
            "(NM). value_suppressed_reason says which. A 0 is a value "
            "that BEA published as 0.",
        "value_suppressed_reason": "Derived. Why value is NULL. The text "
            "is this catalog's label for BEA's (D), (NA) or (NM) code and "
            "ends with the source code. NULL when value is present.",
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


def _headline_table_columns(geo: dict) -> list:
    vintage = tiger_lib.tiger_vintage()
    descriptions = {
        "geoid": f"TIGER/Line {vintage} GEOID: a 5-digit county GEOID in "
            "the county copy, a 2-digit state FIPS code in the state copy. "
            "A row of a BEA combination code has the GEOID of one TIGER "
            "county or city from the crosswalk asset. A row with a NULL "
            "geometry keeps BEA's code.",
        "geo_name": "BEA's area name with a trailing '*' removed. A row "
            "of a BEA combination code has the TIGER name from the "
            "crosswalk asset.",
        "population": f"Population, {HEADLINE_YEAR} (CAINC1 line 2).",
        "personal_income_total": f"Personal income, {HEADLINE_YEAR}, "
            "thousands of dollars (CAINC4 line 10).",
        "per_capita_personal_income": f"Per-capita personal income, "
            f"{HEADLINE_YEAR}, dollars (CAINC1 line 3).",
        "gdp_total": f"GDP, {HEADLINE_YEAR}, thousands of current dollars "
            "(CAGDP2 line 1, all industry total).",
        "gdp_per_capita": f"Derived. gdp_total * 1000 / population, "
            f"{HEADLINE_YEAR}.",
        "real_gdp_2025": f"Real GDP, {HEADLINE_YEAR}, thousands of chained "
            "2017 dollars (CAGDP9 line 1).",
        "real_gdp_2020": f"Real GDP, {CAGR_BASE_YEAR}, thousands of chained "
            "2017 dollars (CAGDP9 line 1). The base year of "
            "real_gdp_cagr_5yr.",
        "real_gdp_cagr_5yr": "Derived. "
            f"(real_gdp_{HEADLINE_YEAR}/real_gdp_{CAGR_BASE_YEAR})^"
            f"(1/{HEADLINE_YEAR - CAGR_BASE_YEAR}) - 1. NULL where either "
            "year is NULL or the base year is not positive.",
        "dividends_interest_rent_share": "Derived. CAINC4 line 46 "
            "(dividends, interest and rent) divided by personal_income_total.",
        "transfer_receipts_share": "Derived. CAINC4 line 47 (personal "
            "current transfer receipts) divided by personal_income_total.",
        "largest_industry_code": "Derived. The CAGDP2 line_code with the "
            f"highest {HEADLINE_YEAR} GDP among "
            f"{len(INDUSTRY_SECTOR_CODES)} industry lines "
            f"({', '.join(INDUSTRY_SECTOR_CODES)}). NULL where each of "
            "those lines is NULL.",
        "largest_industry": "Derived. The CAGDP2 description of "
            "largest_industry_code.",
        "NAMELSAD": f"The NAMELSAD of the TIGER/Line {vintage} feature. "
            "NULL where geometry is NULL.",
        "geometry": f"Derived. TIGER/Line {vintage} polygon geometry, "
            "joined on geoid. The file declares the CRS as "
            f"{geo['crs_name']} ({geo['crs_code']}).",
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
        "NAMELSAD": "string",
    }
    cols = [
        {"name": name, "type": type_map[name], "description": descriptions[name]}
        for name in [*HEADLINE_COLUMNS, "NAMELSAD"]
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
             "at measured quantile breaks."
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
             f"Categorical: the CAGDP2 industry line with the largest "
             f"county GDP in {HEADLINE_YEAR} (largest_industry_code), one "
             "color per line."
         )},
        {"file": "transfer-receipts-share.json",
         "title": "Transfer-receipts share of income", "default": False,
         "description": (
             f"Share of {HEADLINE_YEAR} personal income from personal "
             "current transfer receipts (CAINC4 line 47), sequential "
             "amber, 6 buckets at measured quantile breaks."
         )},
        {"file": "dividends-interest-rent-share.json",
         "title": "Dividends, interest and rent share", "default": False,
         "description": (
             f"Share of {HEADLINE_YEAR} personal income from dividends, "
             "interest and rent (CAINC4 line 46), sequential purple, 6 "
             "buckets at measured quantile breaks."
         )},
    ]


def _description(stats: dict, vintage: str) -> str:
    year_lo = min(r[1] for r in stats["year_range"])
    year_hi = max(r[2] for r in stats["year_range"])
    tables = ", ".join(f"{t} ({TABLE_TITLES[t]})" for t, _ in stats["by_table"])
    body = (
        f"County, state, region and national economic accounts from the "
        f"[Bureau of Economic Analysis Regional Economic Accounts]"
        f"(https://apps.bea.gov/regional/downloadzip.htm), reshaped from "
        f"BEA's wide bulk tables into one long table: {tables}. "
        f"{stats['row_count']:,} rows, {year_lo}-{year_hi}, vintage "
        f"{vintage}. The long table has no geometry and its key is BEA's "
        f"GeoFIPS code. County and state GeoParquet copies of the "
        f"{HEADLINE_YEAR} headline columns carry TIGER/Line geometry. Read "
        f"[AGENTS.md](AGENTS.md) for the county codes that are not one "
        f"TIGER county, the suppression column and the CRS of the joined "
        f"copies. A new build replaces the whole table, and versions.json "
        f"lists the recorded releases."
    )
    return meta_lib.render_description(
        meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID), body,
    )


def _output_per_job_sql() -> str:
    return f"""WITH gdp AS (
  SELECT geoid, geo_name, value * 1000 AS gdp_dollars
  FROM read_parquet('{DATA_URL}')
  WHERE "table" = 'CAGDP2' AND line_code = '1' AND geo_level = 'county'
    AND year = {HEADLINE_YEAR} AND value IS NOT NULL
),
jobs AS (
  SELECT geoid, employment
  FROM read_parquet('{QCEW_URL}')
  WHERE agglvl_code = '70' AND employment > 0
)
SELECT geoid, geo_name, employment,
       round(gdp_dollars / employment) AS gdp_per_job
FROM gdp JOIN jobs USING (geoid)
ORDER BY gdp_per_job DESC
LIMIT 10;"""


def _readme_body(vintage: str, stats: dict, joined: dict, geo: dict) -> str:
    year_lo = min(r[1] for r in stats["year_range"])
    year_hi = max(r[2] for r in stats["year_range"])
    counts = dict(stats["by_table"])
    table_rows = "\n".join(
        f"| `{t}` | {TABLE_TITLES[t]} | {lo}-{hi} | {counts[t]:,} | "
        f"{geo['footer_notes'].get(t, '')} |"
        for t, lo, hi in stats["year_range"]
    )
    level_rows = "\n".join(
        f"| {lvl} | {c:,} |" for lvl, c in stats["by_level"]
    )
    territory_list = ", ".join(f"'{c}'" for c, _ in geo["tiger_only_states"])
    territory_names = ", ".join(
        f"{name} ({code})" for code, name in geo["tiger_only_states"]
    )
    table_col = '"table"'
    geoid_count_check = readme_lib.claim_check(
        "bea-county-geoid-count",
        f"SELECT count(DISTINCT geoid) AS n FROM read_parquet('{DATA_URL}') "
        f"WHERE geo_level = 'county' HAVING n != {stats['n_county_geoids']};",
    )
    direct_check = readme_lib.claim_check(
        "bea-county-codes-with-geometry",
        f"SELECT count(DISTINCT geoid) AS n FROM read_parquet('{DATA_URL}') "
        f"WHERE geo_level = 'county' AND geoid IN (SELECT geoid FROM "
        f"read_parquet('{COUNTY_URL}') WHERE geometry IS NOT NULL) "
        f"HAVING n != {geo['n_direct']};",
    )
    territory_check = readme_lib.claim_check(
        "bea-no-territory-county-codes",
        f"SELECT DISTINCT geoid FROM read_parquet('{DATA_URL}') WHERE "
        f"geo_level = 'county' AND left(geoid, 2) IN ({territory_list}) "
        "LIMIT 10;",
    )
    zero_check = readme_lib.claim_check(
        "bea-zero-never-suppressed",
        f"SELECT geoid, {table_col}, line_code, year FROM "
        f"read_parquet('{DATA_URL}') WHERE value = 0 AND "
        "value_suppressed_reason IS NOT NULL LIMIT 10;",
    )
    null_check = readme_lib.claim_check(
        "bea-null-always-has-reason",
        f"SELECT geoid, {table_col}, line_code, year FROM "
        f"read_parquet('{DATA_URL}') WHERE value IS NULL AND "
        "value_suppressed_reason IS NULL LIMIT 10;",
    )
    join_loss_check = readme_lib.claim_check(
        "bea-qcew-join-loss-is-combination-codes",
        f"SELECT DISTINCT geoid FROM read_parquet('{DATA_URL}') WHERE "
        f"{table_col} = 'CAGDP2' AND line_code = '1' AND geo_level = "
        f"'county' AND year = {HEADLINE_YEAR} AND value IS NOT NULL AND "
        f"geoid NOT IN (SELECT geoid FROM read_parquet('{QCEW_URL}') WHERE "
        f"agglvl_code = '70') AND geoid NOT IN (SELECT bea_geoid FROM "
        f"read_parquet('{CROSSWALK_URL}')) LIMIT 10;",
    )
    suppression_rate = (
        100 * stats["n_suppressed"] / (stats["n_suppressed"] + stats["n_present"])
    )
    n_other = geo["n_county"] - geo["n_direct"]
    report = joined["county_report"]
    null_geom_line = ""
    if geo["null_geom"]:
        null_geom_line = (
            f" {len(geo['null_geom'])} rows have a NULL geometry and hold "
            f"a value only in {_code_list(geo['null_geom_cols'])}."
        )
    return f"""
County, state, region and national economic accounts from the Bureau of
Economic Analysis [Regional Economic
Accounts](https://apps.bea.gov/regional/downloadzip.htm):
**{stats['row_count']:,} rows**, {year_lo}-{year_hi}, vintage
**{vintage}**. The builder reshapes {len(stats['by_table'])} wide bulk
tables into one long table (`geoid`, `table`, `line_code`, `year`,
`value`). BEA documents its methods in its [GDP by county
paper](https://apps.bea.gov/scb/issues/2020/03-march/pdf/0320-county-level-gdp.pdf)
and in [County Personal Income: Concepts and
Methods](https://www.bea.gov/system/files/methodologies/BEA-County-Personal-Income-Concepts-and-Methods.pdf).
Read [AGENTS.md](AGENTS.md) for the TIGER join, the county codes that
are not one TIGER county, and tested queries.

## Tables

The last column is the footer line of each bulk file in this release.

| Table | BEA title | Years | Rows | BEA footer |
|---|---|---|---:|---|
{table_rows}

A new build replaces the whole table. `versions.json` lists the recorded
releases.

## Geography levels

| geo_level | Rows |
|---|---:|
{level_rows}

The table has {stats['n_county_geoids']:,} distinct county-level `geoid`
values. {geo['n_direct']:,} of them equal a TIGER/Line
{tiger_lib.tiger_vintage()} county GEOID with geometry in the county
copy. The other {n_other} are BEA combination codes and codes with no
{geo['max_year']} value. AGENTS.md lists them. `state`, `region` and
`nation` rows are BEA's totals. The table has {geo['n_state']}
state-level areas. TIGER/Line has {len(geo['tiger_only_states'])} more
state-level features: {territory_names}. No county code in this table
starts with one of those state codes.
{geoid_count_check}
{direct_check}
{territory_check}

## Suppression

{stats['n_suppressed']:,} of {stats['n_suppressed'] + stats['n_present']:,}
value cells ({suppression_rate:.1f}%) are NULL, and
`value_suppressed_reason` says why. The footnote file in each [bulk
zip](https://apps.bea.gov/regional/zip/{TABLES[0]}.zip) defines the
source codes: "{' '.join(FOOTNOTE_CODES)}" The builder writes NULL only
where BEA prints one of those codes. {stats['n_zero']:,} rows hold a
`value` of 0, which BEA published as 0. AGENTS.md gives the rate by
table.
{zero_check}
{null_check}

## Quick Start

```sql
INSTALL httpfs; LOAD httpfs;
SELECT geoid, geo_name, year, value
FROM read_parquet('{DATA_URL}')
WHERE "table" = 'CAINC1' AND line_code = '3' AND geo_level = 'county'
  AND year = {HEADLINE_YEAR}
ORDER BY value DESC
LIMIT 10;
```

## Joined copies and map

Two GeoParquet copies hold the {HEADLINE_YEAR} headline columns with
TIGER/Line {tiger_lib.tiger_vintage()} geometry. Both declare
{geo['crs_name']} ({geo['crs_code']}), not OGC:CRS84. Read the CRS
section of AGENTS.md before a spatial join to another collection.

- `bea_regional_accounts_county.parquet`: {joined['county_rows']:,} rows,
  {report['matched']:,} with geometry. The value of each BEA combination
  code repeats on each TIGER county and city that the code combines
  ({geo['n_expanded']} rows).{null_geom_line}
- `bea_regional_accounts_state.parquet`: {joined['state_rows']:,} rows
  from BEA's state-level rows.

The county copy is the source of the PMTiles and of the map styles in
the table below.

## Suggested uses

{meta_lib.render_suggested_uses(meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID))}

## Output per job: this collection joined to QCEW employment

This table measures output.
[`economy/qcew_county`](../qcew_county/README.md) counts covered jobs.
Both have `geoid` and `year`.

```sql
{_output_per_job_sql()}
```

The join is on `geoid`, so a code with no partner drops out. Each BEA
county code with a {HEADLINE_YEAR} GDP value and no QCEW
{HEADLINE_YEAR} county row is one of the {len(geo['combo'])} combination
codes. Join through `bea_tiger_crosswalk.parquet` to keep them. A QCEW
row for one of the areas that this table does not cover (Geography
levels above) finds no partner.
{join_loss_check}

## Limitations

- `geoid` is BEA's code. It is not always one TIGER county. Read
  AGENTS.md before a join.
- The joined copies and the map hold the {HEADLINE_YEAR} headline
  columns only. The long table holds each year.
- {geo['n_cagr_null']} rows with geometry in the county copy have a NULL
  `real_gdp_cagr_5yr`. {geo['n_cagr_null_ct']} of those rows have a
  Connecticut code and no {CAGR_BASE_YEAR} value.
""".strip()


def _write_agents_md(
    vintage: str, stats: dict, con, crosswalk_df, joined: dict, geo: dict,
) -> None:
    table_col = '"table"'
    tiger_v = tiger_lib.tiger_vintage()

    income_sql = f"""SELECT geoid, geo_name, value AS per_capita_income
FROM read_parquet('{DATA_URL}')
WHERE "table" = 'CAINC1' AND line_code = '3' AND geo_level = 'county'
  AND year = {HEADLINE_YEAR}
ORDER BY value DESC LIMIT 5;"""
    income_rows = "\n".join(
        f"| {g} | {n} | {v:,.0f} |" for g, n, v in _run_doc_sql(con, income_sql)
    )

    industry_sql = f"""SELECT geo_name, line_code, description, unit, value
FROM read_parquet('{DATA_URL}')
WHERE "table" = 'CAGDP2' AND geoid = '06075' AND year = {HEADLINE_YEAR}
ORDER BY CAST(line_code AS INTEGER);"""
    industry_first = _run_doc_sql(con, industry_sql)[0]

    crosswalk_sql = f"""SELECT bea_geoid, bea_geo_name, tiger_geoid, tiger_name
FROM read_parquet('{CROSSWALK_URL}')
WHERE bea_geoid = '51919'
ORDER BY tiger_geoid;"""
    crosswalk_rows = "\n".join(
        f"| {a} | {b} | {c} | {d} |"
        for a, b, c, d in _run_doc_sql(con, crosswalk_sql)
    )

    transfer_sql = f"""SELECT geoid, geo_name, description, unit, value
FROM read_parquet('{DATA_URL}')
WHERE "table" = 'CAINC30' AND line_code = '50' AND geo_level = 'county'
  AND year = {HEADLINE_YEAR}
ORDER BY value DESC LIMIT 1;"""
    transfer = _run_doc_sql(con, transfer_sql)[0]

    gdp_sql = f"""SELECT geoid, geo_name, gdp_per_capita
FROM read_parquet('{COUNTY_URL}')
ORDER BY gdp_per_capita DESC LIMIT 5;"""
    gdp_rows = "\n".join(
        f"| {g} | {n} | {v:,.0f} |" for g, n, v in _run_doc_sql(con, gdp_sql)
    )

    suppression_by_table = con.execute(
        "SELECT \"table\", "
        "  count(*) FILTER (WHERE value_suppressed_reason IS NOT NULL), "
        "  count(*) FROM t GROUP BY 1 ORDER BY 1"
    ).fetchall()
    suppression_rows = "\n".join(
        f"| `{t}` | {100 * sup / total:.1f}% ({sup:,} of {total:,}) |"
        for t, sup, total in suppression_by_table
    )
    reason_rows = "\n".join(
        f"| {reason} | {count:,} |"
        for reason, count in sorted(stats["suppression"], key=lambda r: -r[1])
    )
    line_3 = con.execute(
        "SELECT DISTINCT description FROM t WHERE \"table\" = 'CAINC1' "
        "AND line_code = '3'"
    ).fetchone()[0]

    ended_rows = "\n".join(
        f"| {st} | {n} | `{lo}` | `{hi}` | "
        f"{y_lo if y_lo == y_hi else f'{y_lo} to {y_hi}'} |"
        for st, n, lo, hi, y_lo, y_hi in geo["ended"]
    )
    ended_by_state = {r[0]: r for r in geo["ended"]}
    successor_by_state = {r[0]: r for r in geo["successors"]}
    ct_note = wi_note = ""
    if "CT" in ended_by_state and "CT" in successor_by_state:
        e, s = ended_by_state["CT"], successor_by_state["CT"]
        ct_note = (
            f"Connecticut: BEA's footnote file says \"{FOOTNOTE_CONNECTICUT}\" "
            f"Measured: the {e[1]} codes `{e[2]}` to `{e[3]}` hold values "
            f"through {e[5]}, and the {s[1]} codes `{s[2]}` to `{s[3]}` "
            f"hold values from {s[4]}. The second set has geometry in the "
            "county copy."
        )
    if "WI" in ended_by_state and "WI" in successor_by_state:
        e, s = ended_by_state["WI"], successor_by_state["WI"]
        wi_note = (
            f"Wisconsin: BEA's footnote file says \"{FOOTNOTE_WISCONSIN}\" "
            f"Measured: `{e[2]}` holds values through {e[5]}, and "
            f"{' and '.join('`' + c.replace(' (', '` (', 1) for c in s[5])} "
            f"hold values from {s[4]}."
        )
    copy_note = "The county copy holds none of these codes."
    if geo["ended_in_copy"]:
        parts = ", ".join(
            f"the {n} {st} codes ({n_null} with a NULL geometry)"
            for st, n, n_null in geo["ended_in_copy"]
        )
        copy_note = (
            f"Of the codes in this table, the county copy holds only "
            f"{parts}. The build does not join the other codes to TIGER."
        )

    report, state_report = joined["county_report"], joined["state_report"]
    tiger_states = state_report["unmatched_tiger"]
    state_names = ""
    if tiger_states["count"] == len(tiger_states["examples"]):
        state_names = ": " + ", ".join(
            sorted(name for _, name in tiger_states["examples"])
        )
    null_geom_text = ""
    if geo["null_geom"]:
        headline_cols = [
            c for c in HEADLINE_COLUMNS
            if c not in ("geoid", "geo_name", f"real_gdp_{CAGR_BASE_YEAR}")
        ]
        null_geom_check = readme_lib.claim_check(
            "bea-null-geometry-rows-hold-no-headline-year-value",
            f"SELECT geoid FROM read_parquet('{COUNTY_URL}') WHERE "
            "geometry IS NULL AND ("
            + " OR ".join(f"{c} IS NOT NULL" for c in headline_cols)
            + ") LIMIT 10;",
        )
        null_geom_text = (
            f"The other {len(geo['null_geom'])} rows are "
            f"{_code_list(geo['null_geom'])}. They have a NULL `geometry` "
            f"and hold a value only in {_code_list(geo['null_geom_cols'])}: "
            f"each {HEADLINE_YEAR} column is NULL. Filter `WHERE geometry "
            "IS NOT NULL` before you map or aggregate this file.\n"
            f"{null_geom_check}"
        )
    key_check = readme_lib.claim_check(
        "bea-row-key-is-unique",
        f"SELECT geoid, {table_col}, line_code, year FROM "
        f"read_parquet('{DATA_URL}') GROUP BY ALL HAVING count(*) > 1 "
        "LIMIT 10;",
    )
    component_check = readme_lib.claim_check(
        "bea-crosswalk-components-not-in-long-table",
        f"SELECT DISTINCT geoid FROM read_parquet('{DATA_URL}') WHERE "
        f"geoid IN (SELECT tiger_geoid FROM read_parquet('{CROSSWALK_URL}')) "
        "LIMIT 10;",
    )
    crs_check = readme_lib.claim_check(
        "bea-joined-copies-declared-crs",
        f"SELECT * FROM (SELECT DISTINCT ST_CRS(geometry) AS crs FROM "
        f"read_parquet('{COUNTY_URL}') UNION SELECT DISTINCT "
        f"ST_CRS(geometry) FROM read_parquet('{STATE_URL}')) WHERE crs != "
        f"'{geo['crs_code']}';",
    )
    crs_check += "\n" + readme_lib.claim_check(
        "bea-setcrs-keeps-coordinates",
        f"SELECT geoid FROM read_parquet('{COUNTY_URL}') WHERE ST_AsWKB(geometry) "
        "!= ST_AsWKB(ST_SetCRS(geometry, 'OGC:CRS84')) LIMIT 10;",
    )
    hawaii_name = next(
        r.bea_geo_name for r in crosswalk_df.itertuples()
        if not r.bea_geoid.startswith("51")
    )
    methods_url = (
        "https://www.bea.gov/system/files/methodologies/"
        "BEA-County-Personal-Income-Concepts-and-Methods.pdf"
    )
    text = f"""# Agent guide: BEA regional economic accounts

One row per area, table, line and year, vintage `{vintage}`.
[collection.json](collection.json) holds the release date in
`bea:release_date` and the row count in `table:row_count`.

| File | URL |
|---|---|
| Long table, no geometry | `{DATA_URL}` |
| Crosswalk for combination codes | `{CROSSWALK_URL}` |
| County copy, {HEADLINE_YEAR}, with geometry | `{COUNTY_URL}` |
| State copy, {HEADLINE_YEAR}, with geometry | `{STATE_URL}` |

## Keys

| Column | Use |
|---|---|
| `geoid` | BEA's GeoFIPS code, 5 characters. `geo_level` says if the code is a county, state, region or nation code. |
| `table` + `line_code` | Together they identify one BEA measure. `CAINC1` + `3` is "{line_3}". {geo['n_shared_line_codes']} line codes have more than one `description` across tables, so filter on both columns. |
| `geoid` + `table` + `line_code` + `year` | Unique. |
{key_check}

## County codes that are not one TIGER county

{geo['n_direct']:,} of the {geo['n_county']:,} county-level codes equal a
TIGER/Line {tiger_v} county GEOID with geometry in the county copy. The
other {geo['n_county'] - geo['n_direct']} are the two groups below.

### {len(geo['combo'])} combination codes

`bea_tiger_crosswalk.parquet` maps each code to the TIGER counties and
cities that it combines ({len(crosswalk_df)} rows). Each code holds
values from {geo['combo_first']} through {geo['combo_last_min']}.
No `tiger_geoid` of the crosswalk occurs as a `geoid` in the long table.
{component_check}

BEA's [County Personal Income: Concepts and Methods]({methods_url}),
paragraph 1.49, gives the rule for both kinds:

- {geo['n_va_codes']} Virginia codes (`519xx`): "The independent cities
  of Virginia with populations of less than 100,000 have been combined
  with an adjacent county and given codes starting at 901."
- `15901` ({hawaii_name}): "Kalawao County, Hawaii is combined with Maui
  County and the combined area is designated 901."

### {geo['n_ended']} codes with no {geo['max_year']} value

| State | Codes | First code | Last code | Last year with a value |
|---|---:|---|---|---|
{ended_rows}

{ct_note}

{wi_note}

{copy_note}

### TIGER features with no BEA row

{report['unmatched_tiger']['count']} of the {report['tiger_rows']:,}
TIGER/Line {tiger_v} county features have no row in the county copy.
{tiger_states['count']} of the {state_report['tiger_rows']} TIGER state
features have no row in the state copy{state_names}. The long table has
{geo['n_state']} state-level areas.

## Suppression

| Table | NULL `value` cells |
|---|---|
{suppression_rows}

| `value_suppressed_reason` | Rows |
|---|---:|
{reason_rows}

The reason text is this catalog's label and ends with BEA's source code.
The README quotes BEA's definition of each code. Do not `COALESCE`
`value` to 0: a suppressed cell then counts as a zero in a sum or a
mean.

## Joined copies and CRS

`bea_regional_accounts_county.parquet` and
`bea_regional_accounts_state.parquet` hold the {HEADLINE_YEAR} headline
columns (`_headline_sql` in `tools/build_bea.py` gives each source line)
with TIGER/Line {tiger_v} geometry.

**CRS.** Both files declare {geo['crs_name']} (`{geo['crs_code']}`), not
OGC:CRS84. DuckDB 1.5 and 2.0 read the column as
`GEOMETRY('{geo['crs_code']}')`. They read a GeoParquet column with no
declared CRS as `GEOMETRY('OGC:CRS84')`. `ST_Intersects` between the two
stops with a Binder Error. `ST_SetCRS(geometry, 'OGC:CRS84')` changes
the declared CRS and moves no coordinate, and the comparison then runs.
This query uses it:

```sql
INSTALL spatial; LOAD spatial;
SELECT geoid, geo_name, ST_CRS(geometry) AS declared_crs
FROM read_parquet('{COUNTY_URL}')
WHERE ST_Contains(ST_SetCRS(geometry, 'OGC:CRS84'),
                  ST_SetCRS(ST_Point(-118.24, 34.05), 'OGC:CRS84'));
```
{crs_check}

**County copy.** {report['matched']:,} of {report['df_rows']:,} rows have
geometry. {geo['n_expanded']} of them repeat the value of a combination
code on one TIGER county or city from the crosswalk, so a sum over this
file counts those values more than once. {null_geom_text}

{geo['n_cagr_null']} rows with geometry have a NULL `real_gdp_cagr_5yr`.
{geo['n_cagr_null_ct']} of those rows have a Connecticut code (`09xxx`)
and no {CAGR_BASE_YEAR} value.

**State copy.** {state_report['matched']} of {state_report['df_rows']}
rows have geometry. `geoid` is the 2-digit state FIPS code, not BEA's
5-digit state code.

The county copy is the source of the PMTiles (layer `counties`). The
breaks of each sequential and diverging style are quantiles of the
county copy (`_measured_breaks` in `tools/build_bea.py`).

## Recipes

The builder runs each query on this release and prints the result.

Per-capita personal income, top 5 counties:

```sql
{income_sql}
```

| geoid | geo_name | per_capita_income |
|---|---|---:|
{income_rows}

GDP by industry for one county:

```sql
{industry_sql}
```

First row: {industry_first[0]}, line {industry_first[1]},
{industry_first[2]}, {industry_first[4]:,.0f}
({industry_first[3].lower()}).

The TIGER counties and cities of one combination code:

```sql
{crosswalk_sql}
```

| bea_geoid | bea_geo_name | tiger_geoid | tiger_name |
|---|---|---|---|
{crosswalk_rows}

The county with the largest value of one CAINC30 line. CAINC30 mixes
totals, per-capita lines and a population line, so name the line:

```sql
{transfer_sql}
```

Result: {transfer[1]} (`{transfer[0]}`), {transfer[2]},
{transfer[4]:,.0f} ({transfer[3].lower()}).

Top 5 counties by GDP per capita, from the county copy:

```sql
{gdp_sql}
```

| geoid | geo_name | gdp_per_capita |
|---|---|---:|
{gdp_rows}

## How this file was built

`tools/build_bea.py` downloads the bulk zips from
https://apps.bea.gov/regional/downloadzip.htm. It reads the
`<TABLE>__ALL_AREAS_*.csv` file of each zip and keeps rows with a
5-digit GeoFIPS. It melts the year columns to rows, reads `description`
from `<TABLE>__definition.xml`, and writes NULL plus a reason for `(D)`,
`(NA)` and `(NM)` (`tools/lib/nulls.py`). It sorts by `table`, `geoid`,
`line_code` and `year` and writes one Parquet file.

## Related collections

- [us-census-tiger]({tiger_catalog_url()}): the source of the county and
  state geometry.
- [`economy/qcew_county`](../qcew_county/AGENTS.md): BLS county
  employment and wages, with `geoid` and `year`. The README has an
  output-per-job query and the measured join loss.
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
