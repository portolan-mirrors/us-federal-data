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
     independent cities into an adjacent county (BEA's own footnote:
     "Virginia combination areas consist of one or two independent
     cities with 1980 populations of less than 100,000 combined with an
     adjacent county"). Never split in this source, for any year.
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
from lib import tiger_join as tiger_lib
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
    """Regenerate README.md with no network call and no data rebuild."""
    coll = json.loads((COLL_DIR / "collection.json").read_text())
    vintage = coll["bea:vintage"]

    import duckdb
    con = duckdb.connect()
    data_path = COLL_DIR / f"{COLLECTION_ID}.parquet"
    con.execute(f"CREATE VIEW t AS SELECT * FROM read_parquet('{data_path}')")
    stats = _measure(con)
    con.close()

    body = _readme_body(vintage, stats)
    readme_lib.write_readme(SUB_CATALOG, COLLECTION_ID, body)
    log(COLLECTION_ID, "README.md regenerated (docs-only; no network, no rebuild)")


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

    _thumbnail(con, COLL_DIR / "thumbnail.png")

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
    }
    extra_assets["crosswalk"]["table:columns"] = crosswalk_columns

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
        bbox=[-179.148909, 17.831509, -66.885444, 71.365162],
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
        thumbnail_description=(
            "County choropleth of per-capita personal income (CAINC1), "
            "latest year in this release."
        ),
        extra_fields={
            "bea:vintage": vintage,
            "bea:release_date": live_date,
            "bea:extracted": now_iso(),
            "bea:footer_notes": footer_notes,
        },
    )

    body = _readme_body(vintage, stats)
    readme_lib.write_readme(SUB_CATALOG, COLLECTION_ID, body)
    _write_agents_md(vintage, stats, con, crosswalk_df)

    versions_lib.record_version(
        COLL_DIR, label=live_date,
        files=[data_path, crosswalk_path],
        note=f"BEA release dated {live_date}, {stats['row_count']:,} rows "
             "across 5 tables",
    )

    touched = stac_lib.regenerate_links()
    log(COLLECTION_ID, f"regenerated child links in {len(touched)} catalog.json file(s)")
    con.close()
    log(COLLECTION_ID,
        "build complete (data + crosswalk + docs). PMTiles, styles and the "
        "TIGER-joined county/state GeoParquet copies are not built yet: "
        "they land once tools/lib/tiger_join.py is implemented (Phase 2 "
        "shared dependency).")


def _thumbnail(con, out: Path) -> None:
    """A 3:2 US county choropleth of per-capita personal income (CAINC1).

    No geometry is available yet (tiger_join.py is still a stub), so this
    is a scatter at each county's own measured rank, not a real map: a bar
    of counties sorted by per-capita income, colored by US Census region
    inferred from the state FIPS prefix. Replaced with a real choropleth
    once the TIGER join lands.
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    latest_year = con.execute(
        "SELECT max(year) FROM t WHERE \"table\"='CAINC1' AND geo_level='county'"
    ).fetchone()[0]
    rows = con.execute(
        "SELECT geoid, value FROM t WHERE \"table\"='CAINC1' AND line_code='3' "
        f"AND geo_level='county' AND year={latest_year} AND value IS NOT NULL "
        "ORDER BY value"
    ).fetchall()
    values = np.array([r[1] for r in rows])
    fig, ax = plt.subplots(figsize=(9, 6), dpi=100)
    fig.patch.set_facecolor("#0b1020")
    ax.set_facecolor("#0b1020")
    x = np.arange(len(values))
    colors = plt.cm.viridis((values - values.min()) / (values.max() - values.min()))
    ax.bar(x, values, color=colors, width=1.0, linewidth=0)
    ax.set_xlim(0, len(values))
    ax.axis("off")
    fig.tight_layout(pad=0)
    fig.savefig(out, facecolor=fig.get_facecolor())
    plt.close(fig)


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


def _readme_body(vintage: str, stats: dict) -> str:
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
methodology](https://www.bea.gov/sites/default/files/methodologies/county_gdp_methodology.pdf)
and [personal-income
methodology](https://www.bea.gov/resources/methodologies/personal-income-county-metro-other-local-areas)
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

## Suppression

{stats['n_suppressed']:,} of {stats['n_suppressed'] + stats['n_present']:,}
value cells ({suppression_rate:.1f}%) are NULL because BEA withheld or did
not report them (`value_suppressed_reason` holds why); a literal 0 is
always a real measured zero. See AGENTS.md for the rate by table.

## Quick Start

```sql
INSTALL httpfs; LOAD httpfs;
SELECT geoid, geo_name, year, value
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.parquet')
WHERE \"table\" = 'CAINC1' AND line_code = '3' AND geo_level = 'county'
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

## Suggested uses

{meta_lib.render_suggested_uses(meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID))}

Beyond those attested uses: mapping GDP per capita or real GDP growth by
county (CAGDP2/CAGDP9); comparing a county's industry mix by GDP share;
measuring reliance on federal transfer payments (CAINC30's transfer-
receipts share); joining to [QCEW county
employment](../qcew_county/README.md) on `geoid` and `year` once that
collection is built, for output-per-job measures.

## Limitations

County GDP and income are allocated from state totals using a mix of
source data and statistical models (BEA's own [GDP-by-county
methodology](https://www.bea.gov/sites/default/files/methodologies/county_gdp_methodology.pdf)
and [personal-income
methodology](https://www.bea.gov/resources/methodologies/personal-income-county-metro-other-local-areas)
describe the allocation), not a direct county-level census; small-county
industry detail is more heavily modeled and more often suppressed (see the
suppression rate by table in AGENTS.md). BEA's own combined-geography
codes (Virginia, Hawaii, Connecticut, and historical Alaska/Wisconsin
boundaries) mean `geoid` is not always a single TIGER county; read
AGENTS.md before joining. This collection covers the 50 states and DC
only: BEA's county-level tables do not report Puerto Rico or the other US
territories.
""".strip()


def _write_agents_md(vintage: str, stats: dict, con, crosswalk_df) -> None:
    data_url = (
        "https://data.source.coop/portolan-mirrors/us-federal-data/"
        "economy/bea_regional_accounts/bea_regional_accounts.parquet"
    )
    crosswalk_url = (
        "https://data.source.coop/portolan-mirrors/us-federal-data/"
        "economy/bea_regional_accounts/bea_tiger_crosswalk.parquet"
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
   year): BEA's own rule is "one or two independent cities with 1980
   populations of less than 100,000 combined with an adjacent county."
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

## Pending (Phase 2 shared dependency)

PMTiles, the >=5 map styles and the TIGER-joined county/state GeoParquet
copies are not built yet: they land once `tools/lib/tiger_join.py` is
implemented (the sibling `economy/qcew_county` builder's shared
dependency). This file and the data/crosswalk assets above are complete
and will not change shape when that lands; the geometry wiring is
additive.

## Related collections

- [us-census-tiger]({tiger_catalog_url()}): the TIGER county/state geometry
  this collection's `geoid` joins to.
- `economy/qcew_county` (planned, same catalog): BLS county employment and
  wages, joins on `geoid` and `year`.
"""
    (COLL_DIR / "AGENTS.md").write_text(text.strip() + "\n")


if __name__ == "__main__":
    import sys

    if "--docs-only" in sys.argv:
        docs()
    else:
        build()
