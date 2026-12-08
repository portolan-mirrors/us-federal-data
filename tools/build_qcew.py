#!/usr/bin/env python3
"""Builder for economy/qcew_county.

BLS publishes the annual averages of the Quarterly Census of Employment
and Wages (QCEW) as one "annual single-file" zip per year:
``https://data.bls.gov/cew/data/files/<year>/csv/<year>_annual_singlefile.zip``.
The page https://www.bls.gov/cew/downloadable-data-files.htm lists the
files.

Facts that the code depends on:

- The builder keeps aggregation levels 70 (county total), 71 (county by
  ownership) and 74 (county by NAICS sector by ownership).
- The builder drops each area code that ends in 999. BLS's area titles
  file names these areas "Unknown Or Undefined".
- A disclosure flag of ``N`` marks a withheld value group. The builder
  writes NULL in that group. BLS also publishes a 0 with a blank flag, so
  the builder does not call ``nulls.assert_no_zero_filled``.
- Some county codes do not cover each year. ``_measure_docs`` measures
  the years, and the docs state them.

The probe type in tools/sources.yaml is "listing". ``probe()`` sends an
HTTP HEAD request for the zip of each candidate year.
"""
from __future__ import annotations

import json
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
from lib.fedcommon import PUBLIC_BASE, S3_BASE, STAGING, log, now_iso

SUB_CATALOG = "economy"
COLLECTION_ID = "qcew_county"
PAGE_URL = "https://www.bls.gov/cew/downloadable-data-files.htm"
USER_AGENT = (
    "portolan-mirrors-us-federal-data "
    "(+https://github.com/portolan-mirrors/us-federal-data)"
)

STAGE = STAGING / "qcew"
COLL_DIR = stac_lib.CATALOG / SUB_CATALOG / COLLECTION_ID

# The published URLs that the docs print.
PUBLIC_COLL = f"{PUBLIC_BASE}/{SUB_CATALOG}/{COLLECTION_ID}"
BEA_COLL = f"{PUBLIC_BASE}/economy/bea_regional_accounts"
BEA_DATA_URL = f"{BEA_COLL}/bea_regional_accounts.parquet"
BEA_CROSSWALK_URL = f"{BEA_COLL}/bea_tiger_crosswalk.parquet"

# Sentences that the docs quote from BLS pages. www.bls.gov answers 403
# to a script. Each sentence is in the Internet Archive copy of the page:
# https://web.archive.org/web/20261127225551/https://www.bls.gov/cew/overview.htm
# https://web.archive.org/web/20261128035457/https://www.bls.gov/cew/classifications/areas/new-2024-connecticut-counties.htm
# https://web.archive.org/web/20261128040823/https://www.bls.gov/cew/about-data/downloadable-file-layouts/annual/naics-based-annual-layout.htm
OVERVIEW_URL = "https://www.bls.gov/cew/overview.htm"
CT_NOTE_URL = (
    "https://www.bls.gov/cew/classifications/areas/"
    "new-2024-connecticut-counties.htm"
)
LAYOUT_URL = (
    "https://www.bls.gov/cew/about-data/downloadable-file-layouts/"
    "annual/naics-based-annual-layout.htm"
)
QUOTE_COVERAGE = (
    "publishes a quarterly count of employment and wages reported by "
    "employers covering more than 95 percent of U.S. jobs"
)
QUOTE_SOURCE = (
    "The original source of data is the Quarterly Contribution Reports "
    "(QCRs) submitted to State Workforce Agencies (SWAs) by employers "
    "subject to state and federal unemployment insurance (UI) laws."
)
QUOTE_DISCLOSURE = (
    "BLS withholds the publication of UI-covered employment and wage "
    "data for any industry level when necessary to protect the identity "
    "of employers."
)
QUOTE_EXCLUDES = (
    "QCEW excludes proprietors, the unincorporated self-employed, unpaid "
    "family members, certain farm and domestic workers from having to "
    "report employment data, and railroad workers covered by the "
    "railroad unemployment insurance system."
)
QUOTE_EXCLUDES_STATE_LOCAL = (
    "Excluded from QCEW state and local government employment are "
    "elected officials, members of a legislative body or members of the "
    "judiciary, members of the state National Guard or Air National "
    "Guard, and employees serving on a temporary basis in case of fire, "
    "storm, snow, earthquake, flood or similar declared emergency."
)
QUOTE_EXCLUDES_FEDERAL = (
    "Excluded from QCEW federal government employment are elected "
    "officials in the executive or legislative branch, members of the "
    "armed forces or the Commissioned Corps of the National Oceanic and "
    "Atmospheric Administration, individuals serving on a temporary "
    "basis in case of fire, storm, earthquake, or other similar "
    "emergency, and individuals employed under a Federal relief program "
    "to relieve them from unemployment."
)
QUOTE_CT_REQUEST = (
    "In 2022, the State of Connecticut requested that The U.S. Census "
    "Bureau adopt its nine planning regions as county-equivalents."
)
QUOTE_CT_MAPPING = "There is no direct mapping between the old and new counties."
QUOTE_CT_YEARS = (
    "QCEW data from 2024 forward use these new counties and the new "
    "statistical areas based on these counties. Data prior to 2024 use "
    "the historical counties."
)
QUOTE_DISCLOSURE_CODE = (
    "1-character disclosure code (either ' '(blank) or 'N' not disclosed)"
)

FIRST_YEAR = 2015
# The lowest sector employment that _dominant_sector accepts.
DOMINANT_MIN_EMPLOYMENT = 50

# The three county aggregation levels that this builder keeps.
AGGLVL_COUNTY_TOTAL = "70"
AGGLVL_COUNTY_BY_OWNERSHIP = "71"
AGGLVL_COUNTY_BY_SECTOR = "74"
COUNTY_AGGLVLS = (AGGLVL_COUNTY_TOTAL, AGGLVL_COUNTY_BY_OWNERSHIP, AGGLVL_COUNTY_BY_SECTOR)

# The matching state-level codes, for the cheap state rollup asset.
AGGLVL_STATE_TOTAL = "50"

# National benchmark levels used only to compute a real combined-ownership
# location quotient for the joined copy's "dominant sector" style (see
# _dominant_sector below): never published in the main table.
AGGLVL_NATION_TOTAL = "10"
AGGLVL_NATION_BY_SECTOR = "14"
NATION_AREA_FIPS = "US000"

TITLES_BASE = "https://data.bls.gov/cew/doc/titles"
TITLES_FILES = {
    "industry": f"{TITLES_BASE}/industry/industry_titles.csv",
    "ownership": f"{TITLES_BASE}/ownership/ownership_titles.csv",
    "agglevel": f"{TITLES_BASE}/agglevel/agglevel_titles.csv",
    "area": f"{TITLES_BASE}/area/area_titles.csv",
}

# Headline columns kept in the published table, decoded names on the
# right. Every *_disclosure_code source column is consumed below and
# dropped; it never survives into the output (see nulls.py note above).
VALUE_SUPPRESSED_REASON = (
    "withheld by BLS to avoid disclosing data for an identifiable "
    "employer (disclosure_code=N)"
)
LQ_SUPPRESSED_REASON = "withheld by BLS (lq_disclosure_code=N)"
OTY_SUPPRESSED_REASON = "withheld by BLS (oty_disclosure_code=N)"


# --- Fetching -----------------------------------------------------------
def _fetch(url: str) -> bytes:
    req = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(req, timeout=180) as resp:  # noqa: S310 - fixed https BLS URLs
        return resp.read()


def _download(url: str, dest: Path) -> Path:
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    part.write_bytes(_fetch(url))
    part.rename(dest)
    return dest


def year_zip_url(year: int) -> str:
    return f"https://data.bls.gov/cew/data/files/{year}/csv/{year}_annual_singlefile.zip"


def year_available(year: int) -> bool:
    req = Request(year_zip_url(year), method="HEAD", headers={"User-Agent": USER_AGENT})
    try:
        with urlopen(req, timeout=60) as resp:  # noqa: S310
            return resp.status == 200
    except Exception:
        return False


def latest_available_year() -> int:
    """The most recent year with a live annual single-file zip.

    BLS publishes the annual average only once all four quarters of a
    year are in, roughly in the following August/September (measured:
    the 2025 file's Last-Modified is August 2026; the 2026 file does not
    exist yet as of this builder's research). Walks back from next
    calendar year to find the newest live one, rather than assuming an
    offset.
    """
    import datetime as dt

    year = dt.datetime.now(dt.timezone.utc).year + 1
    while year >= FIRST_YEAR:
        if year_available(year):
            return year
        year -= 1
    raise SystemExit("no live QCEW annual single-file zip found at all")


def download_year_csv(year: int) -> Path:
    zip_path = _download(year_zip_url(year), STAGE / f"{year}.zip")
    csv_path = STAGE / f"{year}.annual.singlefile.csv"
    if not csv_path.exists():
        import zipfile

        with zipfile.ZipFile(zip_path) as zf:
            name = next(n for n in zf.namelist() if n.endswith(".csv"))
            with zf.open(name) as src, csv_path.open("wb") as dst:
                dst.write(src.read())
    return csv_path


def download_titles() -> dict[str, Path]:
    return {
        key: _download(url, STAGE / Path(url).name)
        for key, url in TITLES_FILES.items()
    }


# --- probe ---------------------------------------------------------------
def probe() -> bool:
    """True when a later annual single-file is live than this collection's
    recorded year range covers."""
    live_latest = latest_available_year()
    coll_path = COLL_DIR / "collection.json"
    recorded_latest = None
    if coll_path.is_file():
        recorded_latest = json.loads(coll_path.read_text()).get("qcew:latest_year")
    due = recorded_latest is None or live_latest > recorded_latest
    log(COLLECTION_ID, f"live latest annual year {live_latest}; recorded "
        f"{recorded_latest}; due={due}")
    return due


# --- Code decoding --------------------------------------------------------
def _titles_map(csv_path: Path, code_col: str, title_col: str) -> dict[str, str]:
    df = pd.read_csv(csv_path, dtype=str)
    return dict(zip(df[code_col].str.strip(), df[title_col].str.strip()))


def load_titles(paths: dict[str, Path]) -> dict[str, dict[str, str]]:
    return {
        "industry": _titles_map(paths["industry"], "industry_code", "industry_title"),
        "ownership": _titles_map(paths["ownership"], "own_code", "own_title"),
        "agglevel": _titles_map(paths["agglevel"], "agglvl_code", "agglvl_title"),
        "area": _titles_map(paths["area"], "area_fips", "area_title"),
    }


# --- Extraction -----------------------------------------------------------
def _extract_sql(csv_paths: list[Path], agglvls: tuple[str, ...], area_filter: str) -> str:
    files = ", ".join(f"'{p.as_posix()}'" for p in csv_paths)
    agg_list = ", ".join(f"'{a}'" for a in agglvls)
    return f"""
        SELECT
            area_fips, own_code, industry_code, agglvl_code,
            CAST(year AS INTEGER) AS year,
            TRY_CAST(annual_avg_estabs AS BIGINT) AS establishments,
            CASE WHEN disclosure_code = 'N' THEN NULL
                 ELSE TRY_CAST(annual_avg_emplvl AS BIGINT) END AS employment,
            CASE WHEN disclosure_code = 'N' THEN NULL
                 ELSE TRY_CAST(total_annual_wages AS BIGINT) END AS total_wages,
            CASE WHEN disclosure_code = 'N' THEN NULL
                 ELSE TRY_CAST(annual_avg_wkly_wage AS BIGINT) END AS avg_weekly_wage,
            CASE WHEN disclosure_code = 'N' THEN NULL
                 ELSE TRY_CAST(avg_annual_pay AS BIGINT) END AS avg_annual_pay,
            CASE WHEN disclosure_code = 'N' THEN '{VALUE_SUPPRESSED_REASON}'
                 ELSE NULL END AS value_suppressed,
            CASE WHEN lq_disclosure_code = 'N' THEN NULL
                 ELSE TRY_CAST(lq_annual_avg_estabs AS DOUBLE) END AS lq_establishments,
            CASE WHEN lq_disclosure_code = 'N' THEN NULL
                 ELSE TRY_CAST(lq_annual_avg_emplvl AS DOUBLE) END AS lq_employment,
            CASE WHEN lq_disclosure_code = 'N' THEN NULL
                 ELSE TRY_CAST(lq_total_annual_wages AS DOUBLE) END AS lq_total_wages,
            CASE WHEN lq_disclosure_code = 'N' THEN NULL
                 ELSE TRY_CAST(lq_avg_annual_pay AS DOUBLE) END AS lq_avg_annual_pay,
            CASE WHEN lq_disclosure_code = 'N' THEN '{LQ_SUPPRESSED_REASON}'
                 ELSE NULL END AS lq_suppressed,
            CASE WHEN oty_disclosure_code = 'N' THEN NULL
                 ELSE TRY_CAST(oty_annual_avg_emplvl_chg AS BIGINT) END AS emp_change,
            CASE WHEN oty_disclosure_code = 'N' THEN NULL
                 ELSE TRY_CAST(oty_annual_avg_emplvl_pct_chg AS DOUBLE) END AS emp_pct_change,
            CASE WHEN oty_disclosure_code = 'N' THEN NULL
                 ELSE TRY_CAST(oty_avg_annual_pay_chg AS BIGINT) END AS avg_annual_pay_change,
            CASE WHEN oty_disclosure_code = 'N' THEN NULL
                 ELSE TRY_CAST(oty_avg_annual_pay_pct_chg AS DOUBLE) END AS avg_annual_pay_pct_change,
            CASE WHEN oty_disclosure_code = 'N' THEN '{OTY_SUPPRESSED_REASON}'
                 ELSE NULL END AS oty_suppressed
        FROM read_csv([{files}], header=true, union_by_name=true, all_varchar=true)
        WHERE agglvl_code IN ({agg_list}) AND {area_filter}
    """


def extract_county_table(csv_paths: list[Path]) -> pd.DataFrame:
    import duckdb

    con = duckdb.connect()
    sql = _extract_sql(csv_paths, COUNTY_AGGLVLS, "area_fips NOT LIKE '%999'")
    df = con.execute(sql).df()
    con.close()
    return df


def extract_state_total(csv_paths: list[Path], year: int) -> pd.DataFrame:
    import duckdb

    con = duckdb.connect()
    sql = _extract_sql(
        [p for p in csv_paths if f"/{year}." in p.as_posix()],
        (AGGLVL_STATE_TOTAL,), "length(area_fips) = 5 AND area_fips LIKE '%000'",
    )
    df = con.execute(sql).df()
    con.close()
    df["geoid"] = df["area_fips"].str[:2]
    return df


def extract_national_benchmark(csv_paths: list[Path], year: int) -> pd.DataFrame:
    """National totals and sector totals for `year`, own_code collapsed.

    Used only to compute a real combined-ownership location quotient for
    the joined copy's dominant-sector style; never published in the main
    table.
    """
    import duckdb

    con = duckdb.connect()
    sql = _extract_sql(
        [p for p in csv_paths if f"/{year}." in p.as_posix()],
        (AGGLVL_NATION_TOTAL, AGGLVL_NATION_BY_SECTOR),
        f"area_fips = '{NATION_AREA_FIPS}'",
    )
    df = con.execute(sql).df()
    con.close()
    return df


def decode(df: pd.DataFrame, titles: dict[str, dict[str, str]]) -> pd.DataFrame:
    df = df.rename(columns={"area_fips": "geoid"})
    df["area_title"] = df["geoid"].map(titles["area"])
    df["agglvl_title"] = df["agglvl_code"].map(titles["agglevel"])
    df["own_title"] = df["own_code"].map(titles["ownership"])
    df["industry_title"] = df["industry_code"].map(titles["industry"])
    return df


COLUMN_ORDER = [
    "geoid", "area_title", "year",
    "agglvl_code", "agglvl_title",
    "own_code", "own_title",
    "industry_code", "industry_title",
    "establishments",
    "employment", "total_wages", "avg_weekly_wage", "avg_annual_pay",
    "value_suppressed",
    "lq_establishments", "lq_employment", "lq_total_wages", "lq_avg_annual_pay",
    "lq_suppressed",
    "emp_change", "emp_pct_change",
    "avg_annual_pay_change", "avg_annual_pay_pct_change",
    "oty_suppressed",
]


# --- Partitioned write -----------------------------------------------------
def write_partitions(df: pd.DataFrame, coll_dir: Path) -> list[dict]:
    """Write one Hive ``year=YYYY/qcew_county.parquet`` per year.

    Sorted by geoid/agglvl_code/own_code/industry_code within each
    partition (no Hilbert sort: this table carries no geometry).
    """
    import duckdb

    con = duckdb.connect()
    con.register("t", df[COLUMN_ORDER])
    partitions = []
    for year in sorted(df["year"].unique()):
        part_dir = coll_dir / f"year={int(year)}"
        part_dir.mkdir(parents=True, exist_ok=True)
        out = part_dir / f"{COLLECTION_ID}.parquet"
        con.execute(
            f"""
            COPY (
                SELECT * FROM t WHERE year = {int(year)}
                ORDER BY geoid, agglvl_code, own_code, industry_code
            ) TO '{out.as_posix()}'
            (FORMAT PARQUET, COMPRESSION ZSTD, ROW_GROUP_SIZE 16384)
            """
        )
        partitions.append({
            "year": int(year),
            "path": out,
            "row_count": con.execute(
                f"SELECT count(*) FROM read_parquet('{out.as_posix()}')"
            ).fetchone()[0],
        })
    con.close()
    return partitions


# --- Derived joined-copy columns ------------------------------------------
def _dominant_sector(county_sector: pd.DataFrame, nation_sector: pd.DataFrame,
                      county_totals: pd.DataFrame, nation_total_emp: int,
                      min_employment: int = DOMINANT_MIN_EMPLOYMENT) -> pd.DataFrame:
    """One row per geoid: the NAICS sector with the highest combined-
    ownership location quotient among sectors with at least
    `min_employment` jobs in that county (floor against LQ noise from a
    handful of jobs in a tiny denominator).

    LQ here is computed from scratch (sector share of county employment
    over sector share of national employment), summing `employment`
    across ownership types first, rather than reading the source's own
    `lq_employment` column: that column is reported per own_code x
    industry_code row, not combined across ownership, so it answers a
    different question (how concentrated is *this ownership type's*
    sector employment) than "what is this county's dominant sector
    overall".
    """
    county_sector_total = (
        county_sector.groupby(["geoid", "industry_code", "industry_title"])["employment"]
        .sum(min_count=1).reset_index()
    )
    nation_sector_total = (
        nation_sector.groupby("industry_code")["employment"].sum(min_count=1)
    )
    merged = county_sector_total.merge(
        county_totals[["geoid", "employment"]].rename(columns={"employment": "county_total_emp"}),
        on="geoid", how="left",
    )
    merged["nation_sector_emp"] = merged["industry_code"].map(nation_sector_total)
    merged = merged[
        (merged["employment"] >= min_employment)
        & merged["county_total_emp"].notna() & (merged["county_total_emp"] > 0)
        & merged["nation_sector_emp"].notna()
    ].copy()
    merged["lq"] = (
        (merged["employment"] / merged["county_total_emp"])
        / (merged["nation_sector_emp"] / nation_total_emp)
    )
    merged = merged.sort_values("lq", ascending=False)
    top = merged.groupby("geoid").first().reset_index()
    return top[["geoid", "industry_code", "industry_title", "lq"]].rename(columns={
        "industry_code": "dominant_sector_code",
        "industry_title": "dominant_sector_title",
        "lq": "dominant_sector_lq",
    })


def _public_share(county_ownership: pd.DataFrame) -> pd.DataFrame:
    """One row per geoid: public-sector (federal+state+local) share of
    employment, and whether any contributing ownership row was
    suppressed (in which case the share undercounts, flagged, not
    estimated around)."""
    public = county_ownership[county_ownership["own_code"].isin(["1", "2", "3"])]
    grouped = public.groupby("geoid").agg(
        public_employment=("employment", "sum"),
        any_suppressed=("value_suppressed", lambda s: s.notna().any()),
    ).reset_index()
    return grouped


def build_joined_copy(
    year: int,
    county_totals: pd.DataFrame,
    county_ownership: pd.DataFrame,
    county_sector: pd.DataFrame,
    totals_5yr_ago: pd.DataFrame,
    nation_sector: pd.DataFrame,
    nation_total_emp: int,
):
    """The county-level totals, latest year, with every derived column
    the joined-copy styles use. Returns a plain DataFrame (no geometry);
    the caller joins it to TIGER via tools/lib/tiger_join.write_joined_copy.
    """
    totals = county_totals[[
        "geoid", "area_title", "establishments", "employment", "total_wages",
        "avg_weekly_wage", "avg_annual_pay", "value_suppressed",
    ]].copy()

    public = _public_share(county_ownership)
    totals = totals.merge(public, on="geoid", how="left")
    totals["public_share_pct"] = (
        totals["public_employment"] / totals["employment"] * 100
    ).round(1)

    suppressed_cells = (
        county_sector.groupby("geoid")["value_suppressed"].apply(lambda s: s.notna().sum())
    )
    total_cells = county_sector.groupby("geoid").size()
    totals["sector_suppressed_pct"] = (
        (suppressed_cells / total_cells * 100).round(1)
    ).reindex(totals["geoid"]).values

    dominant = _dominant_sector(county_sector, nation_sector, totals, nation_total_emp)
    totals = totals.merge(dominant, on="geoid", how="left")

    prior = totals_5yr_ago[["geoid", "employment"]].rename(
        columns={"employment": "employment_5yr_ago"}
    )
    totals = totals.merge(prior, on="geoid", how="left")
    totals["emp_5yr_pct_change"] = (
        (totals["employment"] - totals["employment_5yr_ago"])
        / totals["employment_5yr_ago"] * 100
    ).round(1)
    totals["year"] = year
    return totals


def build_state_rollup(year: int, state_totals: pd.DataFrame) -> pd.DataFrame:
    cols = state_totals[[
        "geoid", "area_title", "establishments", "employment", "total_wages",
        "avg_weekly_wage", "avg_annual_pay", "value_suppressed",
    ]].copy()
    cols["year"] = year
    return cols


# --- Styles ----------------------------------------------------------------
SECTOR_COLORS = [
    ("11", "#6b4226"), ("21", "#8d6346"), ("22", "#4f6d7a"), ("23", "#b08968"),
    ("31-33", "#5c80bc"), ("42", "#7a9e9f"), ("44-45", "#b8c480"),
    ("48-49", "#e09f3e"), ("51", "#9a8c98"), ("52", "#4a4e69"),
    ("53", "#c9ada7"), ("54", "#22223b"), ("55", "#277da1"),
    ("56", "#577590"), ("61", "#43aa8b"), ("62", "#90be6d"),
    ("71", "#f9c74f"), ("72", "#f8961e"), ("81", "#f3722c"),
    ("92", "#577590"), ("99", "#adb5bd"),
]


def _style_docs(pmtiles_name: str, stats: dict) -> dict:
    """The five named styles, every break measured with DuckDB (see
    build()'s `stats` dict) against the joined-copy GeoParquet.

    Palette distinct from energy/eia860m_generators' warm
    technology-color scheme: this collection uses cool sequential blues
    and purples for pay and public share, a diverging red/blue for
    growth (zero-anchored via `lib.styles.diverging_edges`, not a plain
    quantile split, so a county that grew is never painted a shrinking
    color), a 21-color qualitative palette (`SECTOR_COLORS`, fixed and
    hand-picked, not measured) for dominant sector, and a flat
    grey/red duotone for suppression coverage.

    No circle layer: this collection tiles with ``--no-collapse``
    (counties fully tile the country at every zoom and should never
    collapse to points), so the ``lib.styles`` "collapsed-point" circle
    layer every sparse-point/polygon style pairs with its fill layer
    never has a point feature to draw. A circle layer here would be
    dead weight in every style file.
    """
    fill, step, match = styles_lib.fill_layer, styles_lib.step, styles_lib.match
    source_id = "counties"
    layer = "counties"
    portolan_collection = f"{SUB_CATALOG}/{COLLECTION_ID}"
    attribution = "BLS QCEW, county joined copy (public domain)"

    def doc(name, layers):
        return styles_lib.style_doc(
            pmtiles_name, name, layers, attribution, source_id=source_id,
            portolan_collection=portolan_collection,
        )

    pay_edges = stats["avg_annual_pay_edges"]
    pay = doc("Average annual pay", [
        fill(layer, source_id, layer, color=step("avg_annual_pay", pay_edges[0][1], pay_edges[1:])),
    ])

    growth_edges = stats["emp_5yr_pct_change_edges"]
    growth = doc("5-year employment change", [
        fill(layer, source_id, layer, color=step("emp_5yr_pct_change", growth_edges[0][1], growth_edges[1:])),
    ])

    dominant = doc("Dominant industry", [
        fill(layer, source_id, layer, color=match("dominant_sector_code", SECTOR_COLORS, fallback="#d9d9d9")),
    ])

    public_edges = stats["public_share_pct_edges"]
    public = doc("Public-sector employment share", [
        fill(layer, source_id, layer, color=step("public_share_pct", public_edges[0][1], public_edges[1:])),
    ])

    supp_edges = stats["sector_suppressed_pct_edges"]
    suppression = doc("Suppressed cell coverage", [
        fill(layer, source_id, layer, color=step("sector_suppressed_pct", supp_edges[0][1], supp_edges[1:])),
    ])

    return {
        "average-annual-pay.json": pay,
        "employment-change.json": growth,
        "dominant-industry.json": dominant,
        "public-share.json": public,
        "suppression-coverage.json": suppression,
    }


def _measure_edges(series: pd.Series, breaks: list, colors: list) -> list:
    out = [(None, colors[0])]
    for i, b in enumerate(breaks):
        out.append((b, colors[min(i + 1, len(colors) - 1)]))
    return out


# The 5-year employment-change ramp's colors, most-shrinking first,
# through most-growing last. Split at the shared helper's zero anchor:
# the 3 red shades classify counties that shrank (quantiles within the
# negative subset alone), the 2 blue shades classify counties that grew
# (quantiles within the non-negative subset alone). Same hex values the
# pure-quantile version used; only the anchor moved.
GROWTH_NEG_COLORS = ["#67001f", "#d6604d", "#f4a582"]
GROWTH_POS_COLORS = ["#92c5de", "#2166ac"]


def _measure_breaks(con) -> dict:
    """Every named style's measured edges/breaks, from a DuckDB connection
    that already has a ``j`` table/view (the joined copy's non-geometry
    columns) registered.

    Shared by ``build()`` and ``styles_only()``, so a styles-only rerun
    measures breaks exactly the way a full build does, against whichever
    joined-copy GeoParquet is already on disk.
    """
    def quantile_edges(col: str, quantiles: tuple, colors: list, round_to: int = 0) -> tuple[list, list]:
        vals = con.execute(f"SELECT {col} FROM j WHERE {col} IS NOT NULL").df()[col]
        breaks = [round(vals.quantile(q), round_to) for q in quantiles]
        if round_to == 0:
            breaks = [int(b) for b in breaks]
        return _measure_edges(vals, breaks, colors), breaks

    def diverging_edges(col: str, neg_colors: list, pos_colors: list, round_to: int = 1) -> tuple[list, list]:
        vals = con.execute(f"SELECT {col} FROM j WHERE {col} IS NOT NULL").df()[col]
        return styles_lib.diverging_edges(vals, neg_colors, pos_colors, round_to=round_to)

    pay_edges, pay_breaks = quantile_edges(
        "avg_annual_pay", (0.2, 0.4, 0.6, 0.8),
        ["#fde0dd", "#fa9fb5", "#c51b8a", "#7a0177", "#49006a"],
    )
    growth_edges, growth_breaks = diverging_edges(
        "emp_5yr_pct_change", GROWTH_NEG_COLORS, GROWTH_POS_COLORS,
    )
    public_edges, public_breaks = quantile_edges(
        "public_share_pct", (0.2, 0.4, 0.6, 0.8),
        ["#f2f0f7", "#cbc9e2", "#9e9ac8", "#756bb1", "#54278f"], round_to=1,
    )
    supp_edges, supp_breaks = quantile_edges(
        "sector_suppressed_pct", (0.5, 0.75, 0.9, 0.97),
        ["#f7f7f7", "#fcbba1", "#fb6a4a", "#de2d26", "#a50f15"], round_to=1,
    )

    stats = {
        "avg_annual_pay_edges": pay_edges,
        "emp_5yr_pct_change_edges": growth_edges,
        "public_share_pct_edges": public_edges,
        "sector_suppressed_pct_edges": supp_edges,
    }
    log(COLLECTION_ID, f"measured breaks: pay={pay_breaks} "
        f"growth (zero-anchored)={growth_breaks} public_share={public_breaks} "
        f"suppression={supp_breaks}")
    return stats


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


def _check_declared_columns(path: Path, columns: list) -> None:
    """Stop if the documented columns of a file differ from its schema."""
    import pyarrow.parquet as pq

    actual = pq.read_schema(path).names
    declared = [c["name"] for c in columns]
    if actual != declared:
        raise SystemExit(
            f"{path.name}: documented columns {declared} differ from the "
            f"file's columns {actual}"
        )


def _measure_docs(years: list) -> dict:
    """Measure the facts that the published docs state.

    The function reads the local year partitions and the two joined
    copies. It makes no network call.
    """
    import duckdb

    con = duckdb.connect()
    parts = COLL_DIR / "year=*" / f"{COLLECTION_ID}.parquet"
    con.execute(
        f"CREATE VIEW t AS SELECT * FROM "
        f"read_parquet('{parts}', hive_partitioning = true)"
    )
    county_path = COLL_DIR / f"{COLLECTION_ID}_county_joined.parquet"
    state_path = COLL_DIR / f"{COLLECTION_ID}_state_joined.parquet"
    county = f"read_parquet('{county_path}')"
    one = lambda sql: con.execute(sql).fetchone()
    first, latest = years[0], years[-1]

    row_count, n_suppressed, n_estab_null, n_999 = one("""
        SELECT count(*), count(value_suppressed),
               count(*) FILTER (WHERE establishments IS NULL),
               count(*) FILTER (WHERE geoid LIKE '%999')
        FROM t
    """)
    n_real_zero = one("""
        SELECT count(*) FROM t WHERE value_suppressed IS NULL AND
          (employment = 0 OR total_wages = 0 OR avg_weekly_wage = 0
           OR avg_annual_pay = 0)
    """)[0]
    n_bad_70, n_own0_elsewhere = one("""
        SELECT count(*) FILTER (WHERE agglvl_code = '70' AND
                 (own_code != '0' OR industry_code != '10')),
               count(*) FILTER (WHERE own_code = '0' AND agglvl_code != '70')
        FROM t
    """)
    if n_estab_null or n_999 or n_bad_70 or n_own0_elsewhere:
        raise SystemExit(
            f"assumption broken: {n_estab_null} NULL establishments, "
            f"{n_999} '999' area codes, {n_bad_70} '70' rows that are not "
            f"own_code 0 / industry_code 10, {n_own0_elsewhere} own_code 0 "
            "rows outside level 70"
        )
    # Codes that do not cover the full year range.
    partial = con.execute(f"""
        WITH span AS (
          SELECT geoid, min(year) AS y0, max(year) AS y1,
                 max(area_title) AS title FROM t GROUP BY geoid)
        SELECT y0, y1, count(*), min(geoid), max(geoid),
               max(regexp_extract(title, ', ([^,]+)$', 1)),
               count(*) FILTER (WHERE geoid IN (SELECT geoid FROM {county}))
        FROM span WHERE y0 > {first} OR y1 < {latest}
        GROUP BY y0, y1, left(geoid, 2) ORDER BY left(geoid, 2), y0
    """).fetchall()
    combined_titles = con.execute(f"""
        SELECT DISTINCT geoid, area_title FROM t
        WHERE year = {latest} AND area_title LIKE '%+%' ORDER BY geoid
    """).fetchall()
    n_latest_codes = one(
        f"SELECT count(DISTINCT geoid) FROM t WHERE year = {latest}"
    )[0]
    levels = con.execute(f"""
        SELECT agglvl_code, max(agglvl_title), count(*) FROM t
        WHERE year = {latest} GROUP BY 1 ORDER BY 1
    """).fetchall()
    (county_rows, n_value_suppressed, n_any_suppressed, n_dominant_null,
     n_5yr_null, n_geom_null) = one(f"""
        SELECT count(*), count(value_suppressed),
               count(*) FILTER (WHERE any_suppressed),
               count(*) FILTER (WHERE dominant_sector_code IS NULL),
               count(*) FILTER (WHERE employment_5yr_ago IS NULL),
               count(*) FILTER (WHERE geometry IS NULL)
        FROM {county}
    """)
    state_rows = one(f"SELECT count(*) FROM read_parquet('{state_path}')")[0]
    con.close()
    crs_name, crs_code = _declared_crs(county_path)
    if _declared_crs(state_path) != (crs_name, crs_code):
        raise SystemExit("assumption broken: the two joined copies declare different CRS")
    return {
        "row_count": row_count, "n_suppressed": n_suppressed,
        "suppressed_rate": round(100 * n_suppressed / row_count, 1),
        "n_real_zero": n_real_zero, "partial": partial,
        "combined_titles": combined_titles, "n_latest_codes": n_latest_codes,
        "levels": levels, "county_rows": county_rows,
        "n_value_suppressed": n_value_suppressed,
        "n_any_suppressed": n_any_suppressed,
        "n_dominant_null": n_dominant_null, "n_5yr_null": n_5yr_null,
        "n_geom_null": n_geom_null, "state_rows": state_rows,
        "crs_name": crs_name, "crs_code": crs_code,
    }


# --- docs-only -------------------------------------------------------------
def docs() -> None:
    """Regenerate README.md and AGENTS.md with no network call and no data rebuild.

    Run: python3 tools/build_qcew.py --docs-only
    """
    coll = json.loads((COLL_DIR / "collection.json").read_text())
    partitions = [
        {
            "year": int(asset["href"].split("year=", 1)[1].split("/", 1)[0]),
            "row_count": asset["table:row_count"],
        }
        for asset in coll["assets"].values()
        if "year-partition" in asset.get("roles", [])
    ]
    partitions.sort(key=lambda p: p["year"])
    years = [p["year"] for p in partitions]
    facts = _measure_docs(years)
    if facts["row_count"] != coll["table:row_count"]:
        raise SystemExit(
            f"measured {facts['row_count']} rows, collection.json states "
            f"{coll['table:row_count']}"
        )
    _check_declared_columns(
        COLL_DIR / f"{COLLECTION_ID}_county_joined.parquet",
        _county_joined_columns(facts, years[-1]),
    )
    _check_declared_columns(
        COLL_DIR / f"{COLLECTION_ID}_state_joined.parquet",
        _state_joined_columns(facts, years[-1]),
    )
    body = _readme_body(years, partitions, facts)
    readme_lib.write_readme(SUB_CATALOG, COLLECTION_ID, body)
    join = coll["qcew:tiger_join"]
    _write_agents_md(years, join["county"], join["state"], facts)
    log(COLLECTION_ID,
        "README.md/AGENTS.md regenerated (docs-only; no network, no rebuild)")
    log(COLLECTION_ID, f"collection.json unchanged; qcew:latest_year={coll.get('qcew:latest_year')}")


def _style_asset_specs() -> list:
    return [
        {"file": "average-annual-pay.json", "title": "Average annual pay",
         "default": True, "description": (
             "Sequential pink-to-purple fill by average annual pay per "
             "worker, latest year, all industries, all ownership."
         )},
        {"file": "employment-change.json", "title": "5-year employment change",
         "default": False, "description": (
             "Diverging red-to-blue fill by the percent change in total "
             "covered employment over the trailing 5 years, anchored at "
             "0: every red shade is a county that shrank, every blue "
             "shade is a county that held steady or grew, each shaded "
             "by quantile within its own sign."
         )},
        {"file": "dominant-industry.json", "title": "Dominant industry",
         "default": False, "description": (
             "Categorical fill by each county's highest-location-"
             f"quotient NAICS sector among sectors with at least "
             f"{DOMINANT_MIN_EMPLOYMENT} jobs (dominant_sector_code)."
         )},
        {"file": "public-share.json", "title": "Public-sector employment share",
         "default": False, "description": (
             "Sequential purple fill by federal+state+local government "
             "employment as a share of total covered employment."
         )},
        {"file": "suppression-coverage.json", "title": "Suppressed cell coverage",
         "default": False, "description": (
             "Sequential red fill by the share of the county's "
             "sector-by-ownership rows that BLS withheld "
             "(sector_suppressed_pct)."
         )},
    ]


# --- styles-only -------------------------------------------------------------
def styles_only() -> None:
    """Rebuild the 5 map styles, the thumbnail, and their collection.json
    asset entries from the already-written county-joined GeoParquet. No
    network call, no re-download, no PMTiles rebuild: the styled columns
    are already in the tiles, only the style JSON (break values, colors),
    the thumbnail.png rendered from the default style, and the matching
    collection.json asset checksums/descriptions change.

    Run: python3 tools/build_qcew.py --styles-only
    """
    import duckdb
    import geopandas as gpd

    coll_path = COLL_DIR / "collection.json"
    coll = json.loads(coll_path.read_text())
    pmtiles_name = Path(coll["assets"]["pmtiles"]["href"]).name
    joined_path = COLL_DIR / f"{COLLECTION_ID}_county_joined.parquet"
    joined = gpd.read_parquet(joined_path)

    con = duckdb.connect()
    con.register("j", joined.drop(columns="geometry"))
    stats = _measure_breaks(con)
    con.close()

    styles_lib.write_style_files(COLL_DIR, _style_docs(pmtiles_name, stats))
    styles_lib.polish_styles(COLL_DIR)
    for spec in _style_asset_specs():
        key = "style-" + Path(spec["file"]).stem
        coll["assets"][key] = styles_lib.style_asset(
            COLL_DIR, spec["file"], spec["title"], spec["default"],
            spec["description"],
        )

    default_spec = next(s for s in _style_asset_specs() if s["default"])
    thumb_path = COLL_DIR / "thumbnail.png"
    thumb_lib.render_thumbnail(
        COLL_DIR / "styles" / default_spec["file"], joined_path, thumb_path,
    )
    coll["assets"]["thumbnail"]["file:size"] = thumb_path.stat().st_size
    coll["assets"]["thumbnail"]["file:checksum"] = stac_lib.checksum(thumb_path)

    coll["updated"] = now_iso()
    coll_path.write_text(json.dumps(coll, indent=2, ensure_ascii=False) + "\n")
    log(COLLECTION_ID,
        "styles + thumbnail regenerated from the local joined copy "
        "(styles-only; no network, no PMTiles rebuild); collection.json "
        "asset entries refreshed")


# --- build -----------------------------------------------------------------
def build() -> None:
    latest_year = latest_available_year()
    years = list(range(FIRST_YEAR, latest_year + 1))
    log(COLLECTION_ID, f"building years {years[0]}-{years[-1]}")

    csv_paths = [download_year_csv(y) for y in years]
    titles = load_titles(download_titles())

    raw = extract_county_table(csv_paths)
    log(COLLECTION_ID, f"{len(raw)} raw county rows across {len(years)} years")

    df = decode(raw, titles)
    suppressed_rate = round(
        100 * df["value_suppressed"].notna().mean(), 1
    )
    log(COLLECTION_ID, f"measured suppression rate (value columns): {suppressed_rate}%")

    nulls_lib  # imported for the AGENTS.md citation of why it is not called

    COLL_DIR.mkdir(parents=True, exist_ok=True)
    partitions = write_partitions(df, COLL_DIR)
    total_rows = sum(p["row_count"] for p in partitions)
    log(COLLECTION_ID, f"wrote {len(partitions)} year partitions, {total_rows} rows total")

    latest = df[df["year"] == latest_year].copy()
    county_totals = latest[(latest["agglvl_code"] == AGGLVL_COUNTY_TOTAL)].copy()
    county_ownership = latest[(latest["agglvl_code"] == AGGLVL_COUNTY_BY_OWNERSHIP)].copy()
    county_sector = latest[(latest["agglvl_code"] == AGGLVL_COUNTY_BY_SECTOR)].copy()

    # The full 1.28M-row table is written to disk already (write_partitions
    # above); nothing past this point needs it or the raw pre-decode copy.
    # Nothing past this point needs the full 1.28M-row table or its
    # pre-decode copy; dropping both keeps this builder's own peak memory
    # down through the rest of build() (CSV extraction and the joined
    # copy together already hold several hundred MB).
    import gc
    del raw, df, latest
    gc.collect()

    prior_year = latest_year - 5
    prior_path = [p for p in csv_paths if f"/{prior_year}." in p.as_posix() or p.name.startswith(f"{prior_year}.")]
    if prior_year >= FIRST_YEAR and prior_path:
        prior_df = decode(extract_county_table(prior_path), titles)
        totals_5yr_ago = prior_df[prior_df["agglvl_code"] == AGGLVL_COUNTY_TOTAL]
    else:
        totals_5yr_ago = county_totals[["geoid"]].assign(employment=pd.NA)

    nation_df = decode(extract_national_benchmark(csv_paths, latest_year), titles)
    nation_total_emp = int(
        nation_df[nation_df["agglvl_code"] == AGGLVL_NATION_TOTAL]["employment"].iloc[0]
    )
    nation_sector = nation_df[nation_df["agglvl_code"] == AGGLVL_NATION_BY_SECTOR]

    totals = build_joined_copy(
        latest_year, county_totals, county_ownership, county_sector,
        totals_5yr_ago, nation_sector, nation_total_emp,
    )
    joined_path = COLL_DIR / f"{COLLECTION_ID}_county_joined.parquet"
    tiger_report, check = tiger_lib.write_joined_copy(totals, "geoid", "county", joined_path)
    log(COLLECTION_ID, f"county TIGER join: {tiger_report}")
    log(COLLECTION_ID, f"write (county joined copy): {check}")

    import geopandas as gpd
    joined = gpd.read_parquet(joined_path)

    state_totals = extract_state_total(csv_paths, latest_year)
    state_totals["area_title"] = state_totals["geoid"].map(
        {k[:2]: v for k, v in titles["area"].items() if k.endswith("000") and len(k) == 5}
    )
    state_cols = build_state_rollup(latest_year, state_totals)
    state_path = COLL_DIR / f"{COLLECTION_ID}_state_joined.parquet"
    state_report, state_check = tiger_lib.write_joined_copy(state_cols, "geoid", "state", state_path)
    log(COLLECTION_ID, f"state TIGER join: {state_report}")
    log(COLLECTION_ID, f"write (state joined copy): {state_check}")
    state_joined = gpd.read_parquet(state_path)

    import duckdb
    con = duckdb.connect()
    con.register("j", joined.drop(columns="geometry"))
    stats = _measure_breaks(con)
    con.close()

    pmtiles_path = COLL_DIR / f"{COLLECTION_ID}.pmtiles"
    include_props = [
        "geoid", "area_title", "establishments", "employment", "total_wages",
        "avg_annual_pay", "public_share_pct", "sector_suppressed_pct",
        "dominant_sector_code", "dominant_sector_title", "dominant_sector_lq",
        "emp_5yr_pct_change",
    ]
    tile_stats = tiles_lib.tylertoo(
        joined_path, pmtiles_path, layer="counties",
        name="QCEW county (joined)",
        description="County-level QCEW totals joined to TIGER geometry, latest year",
        attribution="BLS QCEW (public domain); TIGER/Line boundaries (public domain)",
        include=include_props,
        extra=["--no-collapse"],
    )
    log(COLLECTION_ID, f"tylertoo: {tile_stats}")

    styles_lib.write_style_files(COLL_DIR, _style_docs(pmtiles_path.name, stats))
    default_spec = next(s for s in _style_asset_specs() if s["default"])
    thumb_lib.render_thumbnail(
        COLL_DIR / "styles" / default_spec["file"],
        joined_path, COLL_DIR / "thumbnail.png",
    )
    log(COLLECTION_ID, f"thumbnail rendered from {default_spec['file']}")

    row_count = total_rows
    bbox = list(joined.total_bounds)

    columns = _table_columns()
    facts = _measure_docs(years)
    extra_assets = _partition_assets(partitions) | _joined_copy_assets(
        joined_path, state_path, facts, years[-1],
    )

    stac_lib.write_collection(
        sub_catalog=SUB_CATALOG,
        collection_id=COLLECTION_ID,
        title="QCEW county",
        description=_description(years, facts),
        keywords=[
            "employment", "wages", "jobs", "BLS", "QCEW", "NAICS",
            "establishments", "location quotient", "county economy",
        ],
        bbox=bbox,
        temporal=(f"{years[0]}-01-01T00:00:00Z", f"{years[-1]}-12-31T00:00:00Z"),
        row_count=row_count,
        columns=columns,
        data_path=partitions[-1]["path"],
        data_title=f"QCEW county, year={years[-1]} partition, Parquet (no geometry)",
        data_description=None,
        pmtiles_path=pmtiles_path,
        pmtiles_title="QCEW county joined copy, PMTiles (layer: counties)",
        pmtiles_description=_pmtiles_description(years[-1]),
        thumbnail_description=_thumbnail_description(years[-1]),
        styles=_style_asset_specs(),
        extra_assets=extra_assets,
        primary_geometry=None,
        partition={
            "scheme": "hive",
            "keys": [{
                "name": "year", "type": "int32",
                "description": "Calendar year of the QCEW annual average.",
            }],
            "glob": f"{S3_BASE}/{SUB_CATALOG}/{COLLECTION_ID}/year=*/"
                    f"{COLLECTION_ID}.parquet",
        },
        extra_fields={
            "qcew:latest_year": years[-1],
            "qcew:first_year": years[0],
            "qcew:extracted": now_iso(),
            "qcew:suppression_rate_pct": suppressed_rate,
            # Stamped so --docs-only can rebuild AGENTS.md's join report
            # without the TIGER download, the same way bea:tiger_join does.
            "qcew:tiger_join": {
                "county": tiger_report, "state": state_report,
            },
        },
    )

    body = _readme_body(years, partitions, facts)
    readme_lib.write_readme(SUB_CATALOG, COLLECTION_ID, body)
    _write_agents_md(years, tiger_report, state_report, facts)

    touched = stac_lib.regenerate_links()
    log(COLLECTION_ID, f"regenerated child links in {len(touched)} catalog.json file(s)")
    log(COLLECTION_ID, "build complete")


def _partition_href(path: Path) -> str:
    """``./year=YYYY/qcew_county.parquet``, not just the bare filename.

    Every partition file shares the same filename
    (``qcew_county.parquet``) inside its own ``year=YYYY/`` directory;
    ``lib.stac.data_asset`` builds an href from ``path.name`` alone, which
    would collapse every partition asset onto the same href. Overriding
    it with the path relative to the collection directory keeps each
    asset pointing at its own file.
    """
    return f"./{path.relative_to(COLL_DIR).as_posix()}"


def partition_asset_description(year: int, row_count: int) -> str:
    """The ``description`` every ``data-<year>`` year-partition asset
    carries (rashid PTL-AST-010: every asset needs one). Shared by the
    builder and by the one-time metadata patch that added this text to
    collections built before this function existed, so both ever produce
    the identical string.
    """
    return (
        f"One year of QCEW county data (year={year}), {row_count:,} rows: "
        "establishments, employment and wages by NAICS sector and "
        "ownership. Part of the year-partition series; read them all in "
        "one query with AGENTS.md's partition-list pattern."
    )


def _partition_assets(partitions: list[dict]) -> dict:
    assets = {}
    for part in partitions:
        key, asset = stac_lib.data_asset(
            part["path"], f"QCEW county, year={part['year']} partition",
            row_count=part["row_count"], primary_geometry=None,
            key=f"data-{part['year']}",
            description=partition_asset_description(part["year"], part["row_count"]),
        )
        asset["href"] = _partition_href(part["path"])
        # Not "data": every partition shares the filename
        # qcew_county.parquet (only its year=YYYY/ directory differs),
        # and lib.readme.py's Files table keys its display name on
        # `Path(href).name` alone, which would print the same filename
        # eleven times over. The one true "data" asset below (the latest
        # partition) carries that role instead; every partition,
        # including this one, is still fully described in collection.json
        # and in this collection's own glob pattern (see AGENTS.md).
        asset["roles"] = ["year-partition"]
        assets[key] = asset
    # Correct the primary "data" key (written by write_collection from
    # the latest partition) to carry that partition's own row_count and
    # its real year= href, not the collection-wide total
    # write_collection's shared `row_count` parameter would otherwise
    # stamp onto it, and not the bare filename `data_asset` builds.
    latest = partitions[-1]
    key, asset = stac_lib.data_asset(
        latest["path"], f"QCEW county, year={latest['year']} partition, Parquet (no geometry)",
        row_count=latest["row_count"], primary_geometry=None, key="data",
        description=(
            f"The latest year partition ({latest['year']}) alone, named "
            "here as the collection's canonical data asset so a client "
            "that reads one file gets the current year. The whole series "
            "is the year-partition assets together. Read them in one "
            "query with the partition-list pattern in AGENTS.md."
        ),
    )
    asset["href"] = _partition_href(latest["path"])
    assets["data"] = asset
    return assets


def _pmtiles_description(latest: int) -> str:
    return (
        f"Vector tiles of the {latest} county totals from the "
        "county-joined copy, with the properties that the map styles use."
    )


def _thumbnail_description(latest: int) -> str:
    default = next(s for s in _style_asset_specs() if s["default"])
    return (
        f"County choropleth of {default['title'].lower()}, {latest}, "
        "rendered from the default style."
    )


def _totals_column_docs(latest: int) -> dict:
    """Descriptions of the columns that both joined copies take from BLS."""
    return {
        "area_title": ("string", "BLS's area name from area_titles.csv."),
        "establishments": ("int64", f"Annual average of quarterly "
            f"establishment counts, {latest}, all industries, all "
            "ownership."),
        "employment": ("int64", f"Annual average of monthly employment "
            f"levels, {latest}, all industries, all ownership."),
        "total_wages": ("int64", f"Total annual wages, {latest}, dollars."),
        "avg_weekly_wage": ("int64", f"Average weekly wage, {latest}, "
            "dollars."),
        "avg_annual_pay": ("int64", f"Average annual pay, {latest}, "
            "dollars."),
    }


def _geometry_column_docs(facts: dict, level: str) -> list:
    vintage = tiger_lib.tiger_vintage()
    return [
        {"name": "NAMELSAD", "type": "string",
         "description": f"The NAMELSAD of the TIGER/Line {vintage} "
             f"{level} feature."},
        {"name": "geometry", "type": "geometry",
         "description": f"Derived. TIGER/Line {vintage} {level} polygon "
             "geometry, joined on geoid. The file declares the CRS as "
             f"{facts['crs_name']} ({facts['crs_code']})."},
        {"name": "bbox", "type": "struct",
         "description": "Derived. GeoParquet 1.1 bounding-box covering "
             "column."},
    ]


def _county_joined_columns(facts: dict, latest: int) -> list:
    totals = _totals_column_docs(latest)
    docs_by_name = {
        "geoid": ("string", f"TIGER/Line {tiger_lib.tiger_vintage()} "
            "county GEOID. It equals the geoid of the main table."),
        **totals,
        "value_suppressed": ("int32", "The value_suppressed of the "
            f"county's '70' row. {facts['n_value_suppressed']} of "
            f"{facts['county_rows']:,} rows hold a value, so the file "
            "stores the column as an all-NULL integer column."),
        "public_employment": ("int64", "Derived. Sum of employment on "
            "the county's '71' rows with own_code 1, 2 or 3 (federal, "
            "state and local government). A withheld row adds nothing "
            "to the sum."),
        "any_suppressed": ("bool", "Derived. True where one or more of "
            "those government rows is withheld. public_employment and "
            "public_share_pct are then lower bounds. True on "
            f"{facts['n_any_suppressed']} rows."),
        "public_share_pct": ("double", "Derived. public_employment / "
            "employment * 100, 1 decimal."),
        "sector_suppressed_pct": ("double", "Derived. Share of the "
            "county's '74' rows with value_suppressed set, percent, 1 "
            "decimal."),
        "dominant_sector_code": ("string", "Derived. The industry_code "
            "with the highest dominant_sector_lq among sectors with at "
            f"least {DOMINANT_MIN_EMPLOYMENT} jobs in the county. NULL "
            f"on {facts['n_dominant_null']} rows, where no sector "
            "qualifies."),
        "dominant_sector_title": ("string", "Derived. The "
            "industry_title of dominant_sector_code."),
        "dominant_sector_lq": ("double", "Derived. (sector employment / "
            "county employment) / (national sector employment / "
            "national employment). Sector employment is the sum over "
            "the ownership rows of the sector. This is not BLS's "
            "lq_employment, which is per ownership."),
        "employment_5yr_ago": ("int64", f"employment of the same geoid "
            f"in {latest - 5}. NULL on {facts['n_5yr_null']} rows, where "
            "the geoid has no row in that year."),
        "emp_5yr_pct_change": ("double", "Derived. (employment - "
            "employment_5yr_ago) / employment_5yr_ago * 100, 1 decimal."),
        "year": ("int64", "Calendar year of the row."),
    }
    order = [
        "geoid", "area_title", "establishments", "employment",
        "total_wages", "avg_weekly_wage", "avg_annual_pay",
        "value_suppressed", "public_employment", "any_suppressed",
        "public_share_pct", "sector_suppressed_pct", "dominant_sector_code",
        "dominant_sector_title", "dominant_sector_lq", "employment_5yr_ago",
        "emp_5yr_pct_change", "year",
    ]
    return [
        {"name": n, "type": docs_by_name[n][0], "description": docs_by_name[n][1]}
        for n in order
    ] + _geometry_column_docs(facts, "county")


def _state_joined_columns(facts: dict, latest: int) -> list:
    docs_by_name = {
        "geoid": ("string", f"TIGER/Line {tiger_lib.tiger_vintage()} "
            "state GEOID (2-digit state FIPS code)."),
        **_totals_column_docs(latest),
        "value_suppressed": ("int32", "The value_suppressed of BLS's "
            "state total row. NULL on each row of this file."),
        "year": ("int64", "Calendar year of the row."),
    }
    order = [
        "geoid", "area_title", "establishments", "employment",
        "total_wages", "avg_weekly_wage", "avg_annual_pay",
        "value_suppressed", "year",
    ]
    return [
        {"name": n, "type": docs_by_name[n][0], "description": docs_by_name[n][1]}
        for n in order
    ] + _geometry_column_docs(facts, "state")


def _joined_copy_assets(
    joined_path: Path, state_path: Path, facts: dict, latest: int,
) -> dict:
    assets = {}
    crs = f"{facts['crs_name']} ({facts['crs_code']})"
    key, asset = stac_lib.data_asset(
        joined_path, "QCEW county, latest year, joined to TIGER county geometry (GeoParquet)",
        row_count=facts["county_rows"], key="data-county-joined",
        description=(
            f"County totals for {latest} (the '70' rows) with TIGER/Line "
            f"{tiger_lib.tiger_vintage()} county geometry, plus the "
            "derived columns that the map styles use. One row per "
            f"county code. The geometry column declares {crs}."
        ),
    )
    asset["table:columns"] = _county_joined_columns(facts, latest)
    assets[key] = asset
    key, asset = stac_lib.data_asset(
        state_path, "QCEW state rollup, latest year, joined to TIGER state geometry (GeoParquet)",
        row_count=facts["state_rows"], key="data-state-joined",
        description=(
            f"BLS's state total rows for {latest} with TIGER/Line "
            f"{tiger_lib.tiger_vintage()} state geometry. The geometry "
            f"column declares {crs}."
        ),
    )
    asset["table:columns"] = _state_joined_columns(facts, latest)
    assets[key] = asset
    return assets


def _table_columns() -> list:
    descriptions = {
        "geoid": "BLS's 5-character area code (area_fips) of a county or "
            "county equivalent. The county-joined copy matches each code "
            "of the latest year to a TIGER/Line county GEOID.",
        "area_title": "BLS's area name (for example 'Autauga County, "
            "Alabama'), from BLS's area_titles.csv.",
        "year": "Calendar year of this annual-average row.",
        "agglvl_code": "QCEW aggregation-level code. '70' = county total, "
            "all industries, all ownership; '71' = county total by "
            "ownership sector; '74' = county by NAICS sector by "
            "ownership sector.",
        "agglvl_title": "Derived. BLS's title of agglvl_code, from "
            "agglevel_titles.csv.",
        "own_code": "QCEW ownership code: '0' total covered, '1' federal "
            "government, '2' state government, '3' local government, '5' "
            "private. '0' occurs only on agglvl_code '70' rows.",
        "own_title": "Derived. BLS's title of own_code, from "
            "ownership_titles.csv.",
        "industry_code": "'10' = total, all industries; otherwise a "
            "NAICS sector code (for example '31-33').",
        "industry_title": "Derived. BLS's title of industry_code, from "
            "industry_titles.csv.",
        "establishments": "Annual average of quarterly establishment "
            "counts. NULL on no row, also where value_suppressed is set.",
        "employment": "Annual average of monthly employment levels. NULL "
            "where value_suppressed is set. A 0 on another row is a "
            "value that BLS published as 0.",
        "total_wages": "Total annual wages, dollars. NULL where "
            "value_suppressed is set.",
        "avg_weekly_wage": "Average weekly wage, dollars. NULL where "
            "value_suppressed is set.",
        "avg_annual_pay": "Average annual pay, dollars. NULL where "
            "value_suppressed is set.",
        "value_suppressed": "Derived. Set where BLS's disclosure_code is "
            "'N'. employment, total_wages, avg_weekly_wage and "
            "avg_annual_pay are then NULL. NULL on each other row.",
        "lq_establishments": "BLS's location quotient of establishments "
            "relative to the U.S., for the own_code and industry_code of "
            "the row.",
        "lq_employment": "BLS's location quotient of employment for the "
            "row.",
        "lq_total_wages": "BLS's location quotient of total wages for "
            "the row.",
        "lq_avg_annual_pay": "BLS's location quotient of average annual "
            "pay for the row.",
        "lq_suppressed": "Derived. Set where BLS's lq_disclosure_code is "
            "'N'. The four lq_* columns are then NULL.",
        "emp_change": "BLS's over-the-year change in employment.",
        "emp_pct_change": "BLS's over-the-year percent change in "
            "employment.",
        "avg_annual_pay_change": "BLS's over-the-year change in average "
            "annual pay, dollars.",
        "avg_annual_pay_pct_change": "BLS's over-the-year percent change "
            "in average annual pay.",
        "oty_suppressed": "Derived. Set where BLS's oty_disclosure_code "
            "is 'N'. The four over-the-year columns are then NULL.",
    }
    type_map = {
        "geoid": "string", "area_title": "string", "year": "int32",
        "agglvl_code": "string", "agglvl_title": "string",
        "own_code": "string", "own_title": "string",
        "industry_code": "string", "industry_title": "string",
        "establishments": "int64", "employment": "int64",
        "total_wages": "int64", "avg_weekly_wage": "int64",
        "avg_annual_pay": "int64", "value_suppressed": "string",
        "lq_establishments": "double", "lq_employment": "double",
        "lq_total_wages": "double", "lq_avg_annual_pay": "double",
        "lq_suppressed": "string",
        "emp_change": "int64", "emp_pct_change": "double",
        "avg_annual_pay_change": "int64", "avg_annual_pay_pct_change": "double",
        "oty_suppressed": "string",
    }
    return [
        {"name": name, "type": type_map[name], "description": descriptions[name]}
        for name in COLUMN_ORDER
    ]


def _description(years: list, facts: dict) -> str:
    body = (
        f"BLS [Quarterly Census of Employment and Wages]"
        f"(https://www.bls.gov/cew/) (QCEW) annual averages by county, "
        f"ownership and NAICS sector, {years[0]}-{years[-1]}: "
        f"{facts['row_count']:,} rows of establishments, employment, "
        f"wages and location quotients. BLS's "
        f"[overview]({OVERVIEW_URL}) says QCEW \"{QUOTE_COVERAGE}\". "
        f"{facts['suppressed_rate']}% of rows have withheld employment "
        f"and wage values. Those values are NULL, and a reason column "
        f"says why. One Parquet file per year in Hive `year=YYYY` "
        f"directories, with no geometry. A county and a state GeoParquet "
        f"copy of the {years[-1]} totals carry "
        f"[us-census-tiger]({tiger_lib.tiger_base_url()}/catalog.json) "
        f"geometry. Read [AGENTS.md](AGENTS.md) for the partition access "
        f"pattern, the suppression columns, the county codes that change "
        f"in the series and the CRS of the joined copies."
    )
    return meta_lib.render_description(
        meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID), body,
    )


def _partial_code_rows(facts: dict) -> str:
    return "\n".join(
        f"| {state} | {n} | `{lo}`{'' if lo == hi else f' to `{hi}`'} | "
        f"{y0} | {y1} | {n_in_copy} |"
        for y0, y1, n, lo, hi, state, n_in_copy in facts["partial"]
    )


def _readme_body(years: list, partitions: list, facts: dict) -> str:
    BASE = PUBLIC_COLL
    latest = years[-1]
    part_rows = "\n".join(
        f"| {p['year']} | {p['row_count']:,} |" for p in partitions
    )
    all_years = readme_lib.partition_list_expr(
        BASE, years[0], latest, f"{COLLECTION_ID}.parquet",
    )
    bea_gdp = (
        f"SELECT geoid FROM read_parquet('{BEA_DATA_URL}') WHERE "
        "\"table\" = 'CAGDP2' AND line_code = '1' AND geo_level = "
        f"'county' AND year = {latest} AND value IS NOT NULL"
    )
    join_loss_check = readme_lib.claim_check(
        "qcew-bea-join-loss-is-crosswalk-or-uncovered-state",
        f"SELECT geoid, area_title FROM read_parquet('{BASE}/year={latest}/"
        f"qcew_county.parquet') WHERE agglvl_code = '70' AND geoid NOT IN "
        f"({bea_gdp}) AND geoid NOT IN (SELECT tiger_geoid FROM "
        f"read_parquet('{BEA_CROSSWALK_URL}')) AND left(geoid, 2) IN "
        f"(SELECT left(geoid, 2) FROM read_parquet('{BEA_DATA_URL}') WHERE "
        "geo_level = 'county') LIMIT 10;",
    )
    return f"""
[Quarterly Census of Employment and Wages](https://www.bls.gov/cew/)
(QCEW) annual averages from the Bureau of Labor Statistics, by county,
ownership and NAICS sector, **{years[0]}-{latest}**:
**{facts['row_count']:,} rows**. BLS's [program
overview]({OVERVIEW_URL}) says QCEW "{QUOTE_COVERAGE}". On the source of
the data it says: "{QUOTE_SOURCE}"
{readme_lib.claim_check(
    "qcew-row-count",
    f"WITH t AS (SELECT count(*) AS n FROM {all_years})"
    f" SELECT n FROM t WHERE n != {facts['row_count']};",
)}
Read [AGENTS.md](AGENTS.md) for the partition access pattern, the
suppression columns, the county codes that change in the series and the
CRS of the joined copies.

## What a row is

One row per county code (`geoid`), year, aggregation level, ownership
and industry. The table holds three BLS aggregation levels: county total
(`agglvl_code = '70'`), county by ownership (`'71'`) and county by NAICS
sector by ownership (`'74'`). Rows per year:

| Year | Rows |
|---|---:|
{part_rows}

**{facts['suppressed_rate']}%** of rows ({facts['n_suppressed']:,}) have
`value_suppressed` set. The overview says: "{QUOTE_DISCLOSURE}" On those
rows `employment`, `total_wages`, `avg_weekly_wage` and `avg_annual_pay`
are NULL.
{readme_lib.claim_check(
    "qcew-suppressed-never-zero",
    f"SELECT geoid, year, agglvl_code, own_code, industry_code FROM {all_years} "
    "WHERE value_suppressed IS NOT NULL AND (employment IS NOT NULL OR "
    "total_wages IS NOT NULL OR avg_weekly_wage IS NOT NULL OR "
    "avg_annual_pay IS NOT NULL) LIMIT 10;",
)}

## Quick Start

One year is one file. Read the latest one directly.

```sql
INSTALL httpfs; LOAD httpfs;
SELECT geoid, area_title, industry_title, own_title, employment, avg_annual_pay
FROM read_parquet(
  '{BASE}/year={latest}/qcew_county.parquet'
)
WHERE agglvl_code = '70'
LIMIT 10;
```

## Reading every year at once

DuckDB cannot expand a `*` over plain HTTPS, because HTTPS offers no
directory listing. A `year=*/` path returns 404. Build the list of
partition URLs instead. `hive_partitioning` still reads `year` back out
of each path.

```sql
{readme_lib.partition_glob_query(BASE, years[0], latest, f"{COLLECTION_ID}.parquet")}
```

## Joined copies and map

Two GeoParquet copies hold the {latest} totals with TIGER/Line
{tiger_lib.tiger_vintage()} geometry: `qcew_county_county_joined.parquet`
({facts['county_rows']:,} rows) and `qcew_county_state_joined.parquet`
({facts['state_rows']} rows). Both declare {facts['crs_name']}
({facts['crs_code']}), not OGC:CRS84. Read the CRS section of AGENTS.md
before a spatial join to another collection. The county copy is the
source of the PMTiles and of the map styles in the table below.

## Output per job: this collection joined to BEA county GDP

QCEW counts covered jobs.
[`economy/bea_regional_accounts`](../bea_regional_accounts/README.md)
measures output. Both have `geoid` and `year`.

```sql
WITH jobs AS (
  SELECT geoid, area_title, employment
  FROM read_parquet('{BASE}/year={latest}/qcew_county.parquet')
  WHERE agglvl_code = '70' AND employment > 0
),
gdp AS (
  SELECT geoid, value * 1000 AS gdp_dollars
  FROM read_parquet(
    '{BEA_DATA_URL}'
  )
  WHERE "table" = 'CAGDP2' AND line_code = '1' AND geo_level = 'county'
    AND year = {latest} AND value IS NOT NULL
)
SELECT geoid, area_title, employment,
       round(gdp_dollars / employment) AS gdp_per_job
FROM jobs JOIN gdp USING (geoid)
ORDER BY gdp_per_job DESC
LIMIT 10;
```

The join is on `geoid`, so a code with no partner drops out. In the
states that BEA's county rows cover, each QCEW {latest} county code with
no BEA {latest} GDP value is a `tiger_geoid` in BEA's
`bea_tiger_crosswalk.parquet`. Join through that file to keep those
counties. The [BEA agent guide](../bea_regional_accounts/AGENTS.md)
lists the areas that BEA does not cover.
{join_loss_check}

## Suggested uses

{meta_lib.render_suggested_uses(meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID))}

## Limitations

- QCEW has exclusions. The overview says: "{QUOTE_EXCLUDES}"
  It also says: "{QUOTE_EXCLUDES_STATE_LOCAL}" and
  "{QUOTE_EXCLUDES_FEDERAL}"
- The table holds aggregation levels 70, 71 and 74 only. BLS lists its
  files on the [downloadable data files]({PAGE_URL}) page.
- The table holds county rows only. The state copy is the one
  state-level file.
- Some county codes do not cover each year. AGENTS.md lists them.
""".strip()


def _render_join_report(report: dict) -> str:
    """Markdown bullets for a `tiger_join.join_geoid` report."""
    unmatched_df = report["unmatched_df"]
    unmatched_tiger = report["unmatched_tiger"]
    lines = [
        f"- {report['matched']:,} of {report['df_rows']:,} rows have a "
        f"TIGER/Line {report['tiger_vintage']} `{report['level']}` "
        f"geometry. {unmatched_df['count']:,} rows have none.",
        f"- {unmatched_tiger['count']:,} of the {report['tiger_rows']:,} "
        f"TIGER features have no row.",
    ]
    examples = unmatched_tiger["examples"]
    if examples:
        names = ", ".join(f"{geoid} {name}" for geoid, name in sorted(examples))
        label = (
            "They are" if len(examples) == unmatched_tiger["count"]
            else "Examples"
        )
        lines[-1] += f" {label}: {names}."
    return "\n".join(lines)


def _write_agents_md(
    years: list, tiger_report: dict, state_report: dict, facts: dict,
) -> None:
    base = PUBLIC_COLL
    latest = years[-1]
    # Plain HTTPS has no directory listing. DuckDB cannot expand a `*` in
    # a URL. Each recipe builds the list of partition URLs.
    data_glob = readme_lib.partition_list_expr(
        base, years[0], latest, f"{COLLECTION_ID}.parquet",
    )
    one_year = f"'{base}/year={latest}/qcew_county.parquet'"
    county_url = f"{base}/{COLLECTION_ID}_county_joined.parquet"
    state_url = f"{base}/{COLLECTION_ID}_state_joined.parquet"
    s3_base = f"{S3_BASE}/{SUB_CATALOG}/{COLLECTION_ID}"
    level_rows = "\n".join(
        f"| `{code}` | {title} | {n:,} |" for code, title, n in facts["levels"]
    )
    combined = ""
    if facts["combined_titles"]:
        combined = (
            "- **A BLS code can cover two counties.** In "
            f"{latest}: "
            + ", ".join(f"`{g}` is \"{t}\"" for g, t in facts["combined_titles"])
            + ".\n"
        )
    no_999_check = readme_lib.claim_check(
        "qcew-no-999-area-codes",
        f"SELECT DISTINCT geoid FROM {data_glob} WHERE geoid LIKE '%999' "
        "LIMIT 10;",
    )
    estab_check = readme_lib.claim_check(
        "qcew-establishments-never-null",
        f"SELECT geoid, year FROM {data_glob} WHERE establishments IS NULL "
        "LIMIT 10;",
    )
    own_check = readme_lib.claim_check(
        "qcew-own-code-0-only-on-level-70",
        f"SELECT geoid, year, agglvl_code, own_code, industry_code FROM "
        f"{data_glob} WHERE (own_code = '0') != (agglvl_code = '70') OR "
        "(agglvl_code = '70' AND industry_code != '10') LIMIT 10;",
    )
    crs_check = readme_lib.claim_check(
        "qcew-joined-copies-declared-crs",
        f"SELECT * FROM (SELECT DISTINCT ST_CRS(geometry) AS crs FROM "
        f"read_parquet('{county_url}') UNION SELECT DISTINCT "
        f"ST_CRS(geometry) FROM read_parquet('{state_url}')) WHERE crs != "
        f"'{facts['crs_code']}';",
    )
    crs_check += "\n" + readme_lib.claim_check(
        "qcew-setcrs-keeps-coordinates",
        f"SELECT geoid FROM read_parquet('{county_url}') WHERE ST_AsWKB(geometry) "
        "!= ST_AsWKB(ST_SetCRS(geometry, 'OGC:CRS84')) LIMIT 10;",
    )
    text = f"""# Agent guide: QCEW county

BLS QCEW annual averages by county, ownership and NAICS sector,
{years[0]}-{latest}. One Parquet file per year, no geometry. The row
count is `table:row_count` in [collection.json](collection.json).

| File | URL |
|---|---|
| One year | `{base}/year={latest}/qcew_county.parquet` |
| County copy, {latest}, with geometry | `{county_url}` |
| State copy, {latest}, with geometry | `{state_url}` |

## Read every year

HTTPS cannot expand a `*`, so build the list of partition URLs:

```sql
SELECT year, count(*) FROM {data_glob} GROUP BY year ORDER BY year;
```

On object storage (`s3://`, `gs://`, `az://`), `partition:glob` expands
directly. Anonymous access to this bucket needs the Source Cooperative
endpoint:

```sql
SET s3_endpoint = 'data.source.coop';
SET s3_url_style = 'path';
SELECT year, count(*)
FROM read_parquet('{s3_base}/year=*/qcew_county.parquet')
GROUP BY year ORDER BY year;
```

## Keys

| Column | Use |
|---|---|
| `geoid` | BLS's 5-character county code (`area_fips`). |
| `year` | The Hive partition key. One directory per year. |
| `agglvl_code` | The aggregation level. Filter on it in each query: a sum across levels counts each job more than once. |
| `own_code` + `industry_code` | The ownership and industry of a '71' or '74' row. Each '70' row has `own_code = '0'` and `industry_code = '10'`, and `own_code = '0'` occurs on no other level. |
{own_check}

Rows per level in {latest}:

| `agglvl_code` | `agglvl_title` | Rows |
|---|---|---:|
{level_rows}

## Quirks

- **Some county codes do not cover each year.** The table below lists
  each group of codes that starts after {years[0]} or ends before
  {latest}. The last column counts the codes of the group that have a
  row in the county copy.

  | State | Codes | Code range | First year | Last year | In county copy |
  |---|---:|---|---|---|---:|
{_indent(_partial_code_rows(facts))}

  For Connecticut, BLS's note [New 2024 Connecticut
  Counties]({CT_NOTE_URL}) says: "{QUOTE_CT_REQUEST}" It also says:
  "{QUOTE_CT_MAPPING}" and "{QUOTE_CT_YEARS}"
{combined}- **The builder drops area codes that end in `999`.** BLS's
  area_titles.csv names them "Unknown Or Undefined".
- **Suppression has three flags.** BLS's [file layout]({LAYOUT_URL})
  describes `disclosure_code` as: "{QUOTE_DISCLOSURE_CODE}" The builder
  writes NULL in a group of value columns where the flag of that group
  is `N`: `disclosure_code` for `employment`, `total_wages`,
  `avg_weekly_wage` and `avg_annual_pay`, `lq_disclosure_code` for the
  `lq_*` columns, and `oty_disclosure_code` for the over-the-year
  columns. `value_suppressed`, `lq_suppressed` and `oty_suppressed` hold
  the reason.
- **A 0 is not a suppressed value.** {facts['n_real_zero']:,} rows with
  no `value_suppressed` hold a 0 in `employment`, `total_wages`,
  `avg_weekly_wage` or `avg_annual_pay`.
- **`establishments` is NULL on no row**, also where `value_suppressed`
  is set.
- **`lq_*` columns are per ownership.** They are BLS's values for the
  `own_code` and `industry_code` of the row. The county copy's
  `dominant_sector_lq` is this catalog's value across ownership.

{no_999_check}
{estab_check}

## Joined copies and CRS

County copy:

{_render_join_report(tiger_report)}

State copy:

{_render_join_report(state_report)}

**CRS.** Both files declare {facts['crs_name']} (`{facts['crs_code']}`),
not OGC:CRS84. DuckDB 1.5 and 2.0 read the column as
`GEOMETRY('{facts['crs_code']}')`. They read a GeoParquet column with no
declared CRS as `GEOMETRY('OGC:CRS84')`. `ST_Intersects` between the two
stops with a Binder Error. `ST_SetCRS(geometry, 'OGC:CRS84')` changes
the declared CRS and moves no coordinate, and the comparison then runs.
This query uses it:

```sql
INSTALL spatial; LOAD spatial;
SELECT geoid, area_title, ST_CRS(geometry) AS declared_crs
FROM read_parquet('{county_url}')
WHERE ST_Contains(ST_SetCRS(geometry, 'OGC:CRS84'),
                  ST_SetCRS(ST_Point(-118.24, 34.05), 'OGC:CRS84'));
```
{crs_check}

**Derived columns of the county copy.** The asset's `table:columns` in
collection.json defines each one. Three limits:

- `any_suppressed` is true on {facts['n_any_suppressed']} rows. A
  withheld government row adds nothing to `public_employment`, so
  `public_share_pct` is a lower bound on those rows.
- `dominant_sector_code` is NULL on {facts['n_dominant_null']} rows.
- `employment_5yr_ago` and `emp_5yr_pct_change` are NULL on
  {facts['n_5yr_null']} rows.

## Recipes

County totals for one year:

```sql
SELECT geoid, area_title, employment, avg_annual_pay
FROM read_parquet({one_year})
WHERE agglvl_code = '70';
```

Public-sector employment by county. `own_code = '0'` is on the '70' row
only, so the query reads levels 70 and 71:

```sql
SELECT geoid,
       sum(employment) FILTER (own_code IN ('1','2','3')) AS public_emp,
       sum(employment) FILTER (own_code = '0') AS total_emp
FROM read_parquet({one_year})
WHERE agglvl_code IN ('70','71')
GROUP BY geoid;
```

Private manufacturing employment by county, with the suppression reason:

```sql
SELECT geoid, area_title, employment, value_suppressed
FROM read_parquet({one_year})
WHERE agglvl_code = '74'
  AND industry_code = '31-33' AND own_code = '5';
```

The county copy:

```sql
SELECT geoid, area_title, avg_annual_pay, dominant_sector_title, public_share_pct
FROM read_parquet(
  '{county_url}'
)
ORDER BY avg_annual_pay DESC LIMIT 10;
```

## How this file was built

`tools/build_qcew.py` downloads BLS's annual single-file zip of each
year ({len(years)} files, {years[0]}-{latest}). It keeps aggregation
levels 70, 71 and 74 and drops `%999` area codes. It reads the titles of
`own_code`, `industry_code`, `agglvl_code` and `area_fips` from BLS's
title CSVs. It writes NULL in a value group where the flag of that group
is `N`, and writes one `year=YYYY/qcew_county.parquet` per year, sorted
by `geoid`, `agglvl_code`, `own_code` and `industry_code`. The joined
copies go through `tools/lib/tiger_join.py`. Tiling passes
`--no-collapse` to `tylertoo`.

## Related collections

- [us-census-tiger]({tiger_lib.tiger_base_url()}/catalog.json): the
  source of the county and state geometry.
- [`economy/bea_regional_accounts`](../bea_regional_accounts/AGENTS.md):
  county, state and region personal income and GDP, with `geoid` and
  `year`. This collection's README has an output-per-job query and the
  measured join loss.
"""
    (COLL_DIR / "AGENTS.md").write_text(text.strip() + "\n")


def _indent(text: str, prefix: str = "  ") -> str:
    """Indent each line, so that a block stays inside a list item."""
    return "\n".join(prefix + line for line in text.splitlines())


if __name__ == "__main__":
    import sys

    if "--docs-only" in sys.argv:
        docs()
    elif "--styles-only" in sys.argv:
        styles_only()
    else:
        build()
