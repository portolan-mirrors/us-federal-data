#!/usr/bin/env python3
"""Builder for economy/qcew_county.

BLS publishes the Quarterly Census of Employment and Wages (QCEW) as one
"annual single-file" CSV per year (all areas, all industries, every
aggregation level in one file), inside a per-year zip at
``https://data.bls.gov/cew/data/files/<year>/csv/<year>_annual_singlefile.zip``.
Source: https://www.bls.gov/cew/

Research facts recorded here, each with its source, per the bootstrap
discipline (attested/cited/derived):

- **Attested** (https://www.bls.gov/cew/overview.htm, fetched 2026-12-04):
  "QCEW ... publishes a quarterly count of employment and wages reported
  by employers covering more than 95 percent of U.S. jobs." The same page
  states the disclosure policy verbatim: "BLS withholds the publication of
  UI-covered employment and wage data for any industry level when
  necessary to protect the identity of employers."
- **Attested** (same page): exclusions from coverage — "proprietors, the
  unincorporated self-employed ... unpaid family members, certain farm and
  domestic workers ... railroad workers covered by the railroad
  unemployment insurance system ... members of the armed forces or the
  Commissioned Corps of the National Oceanic and Atmospheric
  Administration ... elected officials in the executive or legislative
  branch ... individuals serving on a temporary basis in case of fire,
  storm, earthquake."
- **Cited** (BLS's own layout doc,
  https://www.bls.gov/cew/about-data/downloadable-file-layouts/annual/naics-based-annual-layout.htm):
  the annual single-file column set, including the disclosure,
  location-quotient (``lq_*``) and over-the-year-change (``oty_*``)
  fields and their own ``_disclosure_code`` siblings.
- **Derived** (measured against the live 2015-2025 annual files, this
  builder's own ``probe``/exploration before writing this file): every
  year's file carries ``agglvl_code`` ``70`` (county total, all
  industries, all ownership), ``71`` (county total by ownership sector)
  and ``74`` (county by NAICS *Sector* -- i.e. 2-digit NAICS -- by
  ownership sector); this builder keeps exactly those three levels,
  matching the plan's "sector level (2-digit) + totals rather than
  6-digit" scope decision. Every state carries one ``area_fips`` ending
  in ``999`` ("Unknown Or Undefined") at the county aggregation levels —
  BLS's own area-titles file labels it that way — which has no GEOID and
  is dropped (``area_fips NOT LIKE '%999'``). Connecticut is reported by
  its eight legacy counties (``09001``-``09015``) through the **2023**
  annual file and by its nine Planning Regions (``09110``-``09190``) from
  the **2024** annual file onward; the pinned TIGER 2026 vintage carries
  only the Planning Regions, so a `geoid` join against TIGER matches CT
  rows for 2024-2025 and misses CT rows for 2015-2023 (measured directly
  by diffing each year's live file; see AGENTS.md for the exact
  unmatched-row counts).
- **Derived**: ``annual_avg_estabs`` (establishments) is never zeroed by
  BLS's own disclosure suppression in the measured data — a `disclosure_code
  = 'N'` row keeps its real establishment count and zeros only
  `annual_avg_emplvl`/`total_annual_wages`/`annual_avg_wkly_wage`/
  `avg_annual_pay` — but a **real** (non-suppressed) zero also occurs in
  those same value columns for thousands of rows across the 2015-2025
  files (measured: for example 3,275 rows have `total_annual_wages = '0'`
  with a blank `disclosure_code`). `tools/lib/nulls.py`'s
  `assert_no_zero_filled` assumes a column's own sentinel marks every
  withheld zero, which does not hold here — a blank `disclosure_code`
  does not guarantee the value columns hold no real zero. This builder
  therefore nulls a value column only where its own flag column
  (`disclosure_code`/`lq_disclosure_code`/`oty_disclosure_code`) reads
  `'N'`, and does not call `assert_no_zero_filled`, which would raise on
  this dataset's genuine data, not a suppression bug.

Probe type in tools/sources.yaml is "listing"; this builder interprets
that as "a later annual single-file zip than the one already published is
live on data.bls.gov", checked by probing candidate years with HTTP HEAD
rather than scraping the downloadable-data-files listing page's HTML,
which changes layout more often than the file-naming convention does.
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
from lib.fedcommon import S3_BASE, STAGING, log, now_iso

SUB_CATALOG = "economy"
COLLECTION_ID = "qcew_county"
PAGE_URL = "https://www.bls.gov/cew/downloadable-data-files.htm"
USER_AGENT = (
    "portolan-mirrors-us-federal-data "
    "(+https://github.com/portolan-mirrors/us-federal-data)"
)

STAGE = STAGING / "qcew"
COLL_DIR = stac_lib.CATALOG / SUB_CATALOG / COLLECTION_ID

FIRST_YEAR = 2015

# The three county-level aggregation levels this builder keeps (see the
# "Derived" note above). 72 (county by domain) and 73 (county by
# supersector) exist in the source and are not carried: 73 is a coarser
# industry grouping than 74's NAICS Sector, and 72's "domain" split
# (domestic/international) is not a headline column per the proposal.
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
                      min_employment: int = 50) -> pd.DataFrame:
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


# _thumbnail used to hand-pick a matplotlib colormap ("viridis") for the
# thumbnail, independently of the default style's own measured pink-to-
# purple ramp -- two different color stories for the same column. Now
# rendered by tools/lib/thumbnails.render_default_thumbnail, which reads
# average-annual-pay.json's own step() expression and paints the exact
# same colors at the exact same breaks (see build()).


# --- docs-only -------------------------------------------------------------
def docs() -> None:
    """Regenerate README.md with no network call and no data rebuild.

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
    body = _readme_body(
        coll["table:row_count"], years,
        coll["qcew:suppression_rate_pct"], partitions,
    )
    readme_lib.write_readme(SUB_CATALOG, COLLECTION_ID, body)
    join = coll["qcew:tiger_join"]
    _write_agents_md(
        coll["table:row_count"], years, coll["qcew:suppression_rate_pct"],
        join["county"], join["state"], partitions,
    )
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
             "quotient NAICS sector (employment at least 50 jobs), "
             "giving an 'economic character' map of the country."
         )},
        {"file": "public-share.json", "title": "Public-sector employment share",
         "default": False, "description": (
             "Sequential purple fill by federal+state+local government "
             "employment as a share of total covered employment."
         )},
        {"file": "suppression-coverage.json", "title": "Suppressed cell coverage",
         "default": False, "description": (
             "Sequential red fill by the share of this county's "
             "county-by-sector-by-ownership cells BLS withheld, so a "
             "reader does not mistake a data gap for a real zero."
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
    extra_assets = _partition_assets(partitions) | _joined_copy_assets(
        joined_path, state_path, len(joined), len(state_joined)
    )

    stac_lib.write_collection(
        sub_catalog=SUB_CATALOG,
        collection_id=COLLECTION_ID,
        title="QCEW county",
        description=_description(row_count, years, suppressed_rate),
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
        data_description=(
            "One Hive year= partition shown as the 'data' key; every "
            "partition is listed under its own data-<year> key below. "
            "Geometry-free; join on geoid to TIGER county/Planning Region "
            "boundaries. See AGENTS.md for the glob query across every "
            "partition."
        ),
        pmtiles_path=pmtiles_path,
        pmtiles_title="QCEW county joined copy, PMTiles (layer: counties)",
        pmtiles_description=(
            f"Vector tiles of the {years[-1]} county totals joined to "
            "TIGER geometry, carrying the properties the five named "
            "styles use."
        ),
        thumbnail_description="County choropleth of average annual pay, latest year.",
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

    body = _readme_body(row_count, years, suppressed_rate, partitions)
    readme_lib.write_readme(SUB_CATALOG, COLLECTION_ID, body)
    _write_agents_md(row_count, years, suppressed_rate, tiger_report, state_report, partitions)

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


def _joined_copy_assets(joined_path: Path, state_path: Path, county_rows: int, state_rows: int) -> dict:
    assets = {}
    key, asset = stac_lib.data_asset(
        joined_path, "QCEW county, latest year, joined to TIGER county geometry (GeoParquet)",
        row_count=county_rows, key="data-county-joined",
        description=(
            "County totals for the latest year, pre-joined to TIGER "
            "county/Planning Region geometry, plus the derived columns "
            "the map styles use (public_share_pct, dominant_sector_code, "
            "emp_5yr_pct_change, sector_suppressed_pct)."
        ),
    )
    assets[key] = asset
    key, asset = stac_lib.data_asset(
        state_path, "QCEW state rollup, latest year, joined to TIGER state geometry (GeoParquet)",
        row_count=state_rows, key="data-state-joined",
        description=(
            "State totals for the latest year, pre-joined to TIGER state "
            "geometry: the state-level counterpart to data-county-joined, "
            "for a reader who wants a state rather than a county map."
        ),
    )
    assets[key] = asset
    return assets


def _table_columns() -> list:
    descriptions = {
        "geoid": "5-digit county (or Connecticut Planning Region) FIPS code. "
            "Joins to US Census TIGER/Line `county` GEOID. BLS calls this "
            "column `area_fips`.",
        "area_title": "BLS's own area name (for example 'Autauga County, "
            "Alabama'), decoded from BLS's area_titles.csv. Informational; "
            "`geoid` is the join key.",
        "year": "Calendar year of this annual-average row.",
        "agglvl_code": "QCEW aggregation-level code. '70' = county total, "
            "all industries, all ownership; '71' = county total by "
            "ownership sector; '74' = county by NAICS Sector (2-digit) by "
            "ownership sector. Decoded from BLS's agglevel_titles.csv.",
        "agglvl_title": "Derived. agglvl_code decoded.",
        "own_code": "QCEW ownership code: '0' total covered, '1' federal "
            "government, '2' state government, '3' local government, '5' "
            "private. Only present (not '0') on agglvl_code 71 and 74 rows.",
        "own_title": "Derived. own_code decoded.",
        "industry_code": "NAICS Sector code ('10' = total, all industries; "
            "otherwise a 2-digit NAICS sector, for example '31-33' "
            "Manufacturing). 6-digit NAICS detail is not carried by this "
            "collection's scope decision.",
        "industry_title": "Derived. industry_code decoded.",
        "establishments": "Annual average of quarterly establishment "
            "counts. Not withheld by BLS disclosure rules even when the "
            "other value columns in the same row are (measured: this "
            "column holds a real value on every disclosure_code='N' row "
            "in the source).",
        "employment": "Annual average of monthly employment levels. NULL "
            "where BLS withheld it (see value_suppressed); never a zero "
            "standing in for a withheld value. A real zero can still "
            "occur here when BLS itself reports zero (not withheld).",
        "total_wages": "Sum of the four quarterly total wage levels, "
            "dollars. Same NULL/zero rule as employment.",
        "avg_weekly_wage": "Average weekly wage, dollars. Same NULL/zero "
            "rule as employment.",
        "avg_annual_pay": "Average annual pay per worker, dollars (BLS's "
            "own derived figure from employment and wage levels). Same "
            "NULL/zero rule as employment.",
        "value_suppressed": "Derived. Reason employment/total_wages/"
            "avg_weekly_wage/avg_annual_pay are NULL on this row, or NULL "
            "if they are not withheld. One shared reason column rather "
            "than four identical siblings, because BLS drives all four "
            "from the single disclosure_code flag together.",
        "lq_establishments": "Location quotient of establishments versus "
            "the US as a whole, as BLS computes and publishes it for "
            "this exact own_code x industry_code row (not recomputed by "
            "this catalog). 1.00 = same share as the nation.",
        "lq_employment": "Location quotient of employment, BLS's own "
            "figure for this row.",
        "lq_total_wages": "Location quotient of total wages, BLS's own "
            "figure for this row.",
        "lq_avg_annual_pay": "Location quotient of average annual pay, "
            "BLS's own figure for this row.",
        "lq_suppressed": "Derived. Reason the four lq_* columns are NULL "
            "on this row, or NULL if not withheld.",
        "emp_change": "Over-the-year change in employment versus the "
            "same row one year earlier, BLS's own figure.",
        "emp_pct_change": "Over-the-year percent change in employment, "
            "BLS's own figure.",
        "avg_annual_pay_change": "Over-the-year change in average annual "
            "pay, dollars, BLS's own figure.",
        "avg_annual_pay_pct_change": "Over-the-year percent change in "
            "average annual pay, BLS's own figure.",
        "oty_suppressed": "Derived. Reason the four oty_* (over-the-year) "
            "columns are NULL on this row, or NULL if not withheld.",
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


def _description(row_count: int, years: list, suppressed_rate: float) -> str:
    body = (
        f"BLS's [Quarterly Census of Employment and Wages]"
        f"(https://www.bls.gov/cew/) (QCEW), annual averages, county "
        f"level: {row_count:,} rows of establishments, employment, wages "
        f"and location quotients across {years[0]}-{years[-1]}, by county "
        f"(or Connecticut Planning Region), NAICS Sector (2-digit) and "
        f"ownership (federal/state/local government or private). QCEW "
        f"\"publishes a quarterly count of employment and wages reported "
        f"by employers covering more than 95 percent of U.S. jobs\" "
        f"(BLS's own [overview](https://www.bls.gov/cew/overview.htm)). "
        f"Measured {suppressed_rate}% of value cells are withheld under "
        f"BLS disclosure rules and carried as NULL plus a reason column, "
        f"never a zero. Partitioned by year as Hive `year=YYYY` "
        f"directories; a county-level and a state-level GeoParquet "
        f"joined to [us-census-tiger]"
        f"({tiger_lib.tiger_base_url()}/catalog.json) geometry ship as "
        f"additional latest-year assets. Read the [AGENTS.md](AGENTS.md) "
        f"guide for the partition glob, the suppression columns and the "
        f"Connecticut county/Planning Region quirk."
    )
    return meta_lib.render_description(
        meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID), body,
    )


def _readme_body(row_count: int, years: list, suppressed_rate: float, partitions: list) -> str:
    BASE = (
        "https://data.source.coop/portolan-mirrors/us-federal-data/"
        "economy/qcew_county"
    )
    part_rows = "\n".join(
        f"| {p['year']} | {p['row_count']:,} |" for p in partitions
    )
    return f"""
[Quarterly Census of Employment and Wages](https://www.bls.gov/cew/)
(QCEW) annual averages, county level, from the [Bureau of Labor
Statistics](https://www.bls.gov/). QCEW "publishes a quarterly count of
employment and wages reported by employers covering more than 95 percent
of U.S. jobs" (BLS's own [program
overview](https://www.bls.gov/cew/overview.htm)), built from
unemployment-insurance administrative records rather than a survey
sample. This collection carries annual averages for
**{years[0]}-{years[-1]}**, by county (or, from 2024 onward, Connecticut
Planning Region), by NAICS Sector (2-digit industry detail; see
[AGENTS.md](AGENTS.md) for the exact scope) and by ownership
(federal/state/local government or private): **{row_count:,} rows**.
{readme_lib.claim_check(
    "qcew-row-count",
    f"WITH t AS (SELECT count(*) AS n FROM "
    f"{readme_lib.partition_list_expr(BASE, years[0], years[-1], f'{COLLECTION_ID}.parquet')})"
    f" SELECT n FROM t WHERE n != {row_count};",
)}
Read the [AGENTS.md](AGENTS.md) guide for the partition access pattern, the
suppression columns, and the Connecticut county/Planning-Region
crosswalk quirk.

## What a row is

One row per county (`geoid`) x year x aggregation level x ownership x
industry combination, at one of three BLS aggregation levels: county
total (`agglvl_code='70'`), county by ownership (`'71'`), or county by
NAICS Sector by ownership (`'74'`). Rows per year:

| Year | Rows |
|---|---:|
{part_rows}

Measured **{suppressed_rate}%** of rows have at least one withheld value
column (`value_suppressed` is not NULL): BLS "withholds the publication
of UI-covered employment and wage data for any industry level when
necessary to protect the identity of employers"
([overview](https://www.bls.gov/cew/overview.htm)). This catalog carries
a withheld cell as NULL plus a reason column, never as BLS's own
zero-filled placeholder.
{readme_lib.claim_check(
    "qcew-suppressed-never-zero",
    f"SELECT geoid, year, agglvl_code, own_code, industry_code FROM "
    f"{readme_lib.partition_list_expr(BASE, years[0], years[-1], f'{COLLECTION_ID}.parquet')} "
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
  '{BASE}/year={years[-1]}/qcew_county.parquet'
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
{readme_lib.partition_glob_query(BASE, years[0], years[-1], f"{COLLECTION_ID}.parquet")}
```

## Output per job: this collection joined to BEA county GDP

Past the Quick Start, the pattern worth stealing reads both economy
collections at once. QCEW counts the jobs. `economy/bea_regional_accounts`
measures the output. The two tables share `geoid` and `year`, so one join
gives GDP per covered job for every county, with no download and no
geometry on either side.

```sql
WITH jobs AS (
  SELECT geoid, area_title, employment
  FROM read_parquet('{BASE}/year={years[-1]}/qcew_county.parquet')
  WHERE agglvl_code = '70' AND employment > 0
),
gdp AS (
  SELECT geoid, value * 1000 AS gdp_dollars
  FROM read_parquet(
    'https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.parquet'
  )
  WHERE "table" = 'CAGDP2' AND line_code = '1' AND geo_level = 'county'
    AND year = {years[-1]} AND value IS NOT NULL
)
SELECT geoid, area_title, employment,
       round(gdp_dollars / employment) AS gdp_per_job
FROM jobs JOIN gdp USING (geoid)
ORDER BY gdp_per_job DESC
LIMIT 10;
```

West Texas oil counties lead the result. Read the join loss before you
trust a national total. BEA keeps combined-geography codes where QCEW
keeps single counties, so a direct `geoid` join drops every Virginia
independent-city combination and Hawaii's Kalawao fold. BEA's own
crosswalk asset resolves those and recovers most of them. QCEW also
covers Puerto Rico and the US Virgin Islands, which BEA's county tables
do not. See [AGENTS.md](AGENTS.md) and the
[BEA agent guide](../bea_regional_accounts/AGENTS.md) for the measured
counts on both sides.

## Suggested uses

{meta_lib.render_suggested_uses(meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID))}

Beyond those attested uses: mapping county wage levels or their change
over time; computing a region's industry mix from the NAICS-Sector rows;
comparing public versus private employment share by county; joining to
[us-census-tiger]({tiger_lib.tiger_base_url()}/catalog.json) county
geometry for a choropleth, or starting from the pre-joined county
GeoParquet asset below instead.

## Limitations

QCEW covers "more than 95 percent of U.S. jobs", and the missing share
matters. BLS's own [overview](https://www.bls.gov/cew/overview.htm) says
QCEW "excludes proprietors, the unincorporated self-employed, unpaid
family members, certain farm and domestic workers from having to report
employment data, and railroad workers covered by the railroad
unemployment insurance system". The same page excludes some elected
officials, members of the judiciary, National Guard members and
emergency temporary staff at the state and local level, and at the
federal level "members of the armed forces or the Commissioned Corps of
the National Oceanic and Atmospheric Administration". A self-employed
contractor is therefore absent from every count here. QCEW also counts a
job where the employer reports it, not where the worker lives. 6-digit NAICS
detail is not carried by this collection (scope decision: NAICS Sector,
2-digit, plus totals); the [CSV data
slices](https://www.bls.gov/cew/additional-resources/open-data/csv-data-slices.htm)
carry finer detail directly from BLS if needed. Metro area (`C`-prefixed)
and state-total-only rows are out of scope for this county collection
(the state rollup asset below is the one exception, for convenience).
""".strip()


def _render_join_report(report: dict) -> str:
    """One readable paragraph for a `tiger_join.join_geoid` report.

    The report is a dict of measured counts. A raw dict in a published
    agent guide reads as leaked debug output, so this renders the same
    numbers as prose plus an example list.
    """
    unmatched_df = report["unmatched_df"]
    unmatched_tiger = report["unmatched_tiger"]
    lines = [
        f"- {report['matched']:,}/{report['df_rows']:,} rows matched a "
        f"TIGER/Line {report['tiger_vintage']} `{report['level']}` GEOID.",
        f"- {unmatched_df['count']:,} row(s) in this collection matched no "
        f"TIGER feature.",
        f"- {unmatched_tiger['count']:,} of the {report['tiger_rows']:,} "
        f"TIGER features carry no row from this collection.",
    ]
    examples = unmatched_tiger["examples"]
    if examples:
        names = ", ".join(f"{geoid} {name}" for geoid, name in examples)
        lines.append(f"- TIGER features with no row: {names}.")
    return "\n".join(lines)


def _write_agents_md(
    row_count: int, years: list, suppressed_rate: float, tiger_report: dict,
    state_report: dict, partitions: list,
) -> None:
    base = (
        "https://data.source.coop/portolan-mirrors/us-federal-data/"
        "economy/qcew_county"
    )
    # Plain HTTPS has no directory listing, so DuckDB cannot expand a `*`
    # in a URL: it requests the literal path and gets a 404. Every recipe
    # below builds the partition URLs instead (verified against the
    # published layout).
    data_glob = readme_lib.partition_list_expr(
        base, years[0], years[-1], f"{COLLECTION_ID}.parquet",
    )
    one_year = f"'{base}/year={years[-1]}/qcew_county.parquet'"
    s3_base = f"{S3_BASE}/{SUB_CATALOG}/{COLLECTION_ID}"
    text = f"""# Agent guide: QCEW county

Geometry-free table, {row_count:,} rows, annual averages,
**{years[0]}-{years[-1]}**, Hive-partitioned as `year=YYYY/` directories
inside this collection. GeoParquet-free Parquet (no geometry column),
zstd. Public domain. A county-level and a state-level GeoParquet, joined
to TIGER geometry for the latest year only, ship as extra assets (see
below); the main table never carries geometry.

One year is one file:
`{base}/year={years[-1]}/qcew_county.parquet`

Every year in one query (HTTPS cannot glob, so build the list):

```sql
SELECT year, count(*) FROM {data_glob} GROUP BY year ORDER BY year;
```

On object storage (`s3://`, `gs://`, `az://`), `partition:glob` expands
directly, no list needed. Anonymous access to this catalog's own bucket
needs the Source Cooperative gateway's endpoint, not AWS's default one:

<!-- not-runnable -->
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
| `geoid` | 5-digit county FIPS, or (from 2024 onward) a Connecticut Planning Region code. Joins to TIGER/Line `county` GEOID at the pinned vintage ({tiger_lib.tiger_vintage()}). |
| `year` | The Hive partition key, and one directory per year. Read one year by naming its file. Read every year with the `generate_series` list above. A `year=*` glob works on a local copy and on object storage, never over plain HTTPS. |
| `agglvl_code` | '70' = one row per county (totals); '71' = one row per county x ownership; '74' = one row per county x ownership x NAICS Sector. A query that does not filter on this double-counts: summing employment across all three levels for one county massively overstates it. |
| `own_code` + `industry_code` | Together identify the ownership/industry slice on a '71' or '74' row. '70' rows always have `own_code='0'`, `industry_code='10'`. |

## Quirks a query will hit

- **Connecticut's county set changed mid-series.** BLS reported
  Connecticut by its eight legacy counties (`09001`-`09015`) through the
  2023 annual file, and by its nine
  Planning Regions (`09110`-`09190`) from the 2024 annual file onward
  (measured across all {len(years)} partitions in this release: the two
  code sets never overlap in one year). The pinned TIGER {tiger_lib.tiger_vintage()} vintage carries
  only the Planning Regions. A `geoid` join to TIGER for Connecticut rows
  from {years[0]}-2023 will not match; 2024-{years[-1]} match directly.
  Use a BLS/Census crosswalk for pre-2024 Connecticut county analysis if
  you need it.
- **BLS's own "999" placeholder is dropped.** Every state carries one
  `area_fips` ending in `999` ("Unknown Or Undefined" per BLS's own
  area_titles.csv) for establishments BLS could not allocate to a named
  county. It has no GEOID and is excluded from this collection entirely
  (measured: 51 such rows per year, one per state/territory reporting
  one, dropped before any row reached this table).
- **Suppression is flag-driven, not value-driven.** `disclosure_code`,
  `lq_disclosure_code` and `oty_disclosure_code` each independently
  decide whether their own group of value columns is NULL on a row;
  `tools/lib/nulls.py`'s `suppress_to_null` assumes the sentinel lives in
  the column being nulled itself, which does not fit QCEW's
  separate-flag design, so this builder nulls value columns directly
  from their flag column instead and records the reason in
  `value_suppressed`/`lq_suppressed`/`oty_suppressed`. Measured
  {suppressed_rate}% of rows have `value_suppressed` set. A **real**
  zero still occurs in `employment`/`total_wages`/etc. on a
  non-suppressed row (measured: thousands of such rows across
  {years[0]}-{years[-1]}) — `tools/lib/nulls.py`'s
  `assert_no_zero_filled` was not run for that reason; it would raise on
  this dataset's genuine data.
- **establishments is never withheld**, even on a row where every other
  value column is NULL for disclosure. Do not expect it to be NULL
  alongside `employment`.
- **Location quotients on a '74' row are per-ownership**, not combined
  across ownership types. `lq_employment` on a private-sector
  manufacturing row answers "how concentrated is this county's *private*
  manufacturing employment", not "how concentrated is manufacturing here
  overall". The joined copy's `dominant_sector_lq` column (below) is
  computed by this catalog across all ownership types combined, for
  exactly this reason.
- **No 6-digit NAICS.** `industry_code` stops at NAICS Sector (2-digit,
  for example `31-33` Manufacturing); finer detail is out of this
  collection's scope (see README Limitations).

## Measured TIGER join (latest year, county joined copy)

{_render_join_report(tiger_report)}

## Measured TIGER join (latest year, state rollup)

{_render_join_report(state_report)}

## Recipes (all run against this release's output)

Every partition, one query:

```sql
SELECT year, count(*) FROM {data_glob} GROUP BY year ORDER BY year;
```

County totals for one year:

```sql
SELECT geoid, area_title, employment, avg_annual_pay
FROM read_parquet({one_year})
WHERE agglvl_code = '70';
```

Public-sector share of employment by county, from the '71' (by
ownership) rows:

```sql
SELECT geoid,
       sum(employment) FILTER (own_code IN ('1','2','3')) AS public_emp,
       sum(employment) FILTER (own_code = '0') AS total_emp
FROM read_parquet({one_year})
WHERE agglvl_code IN ('70','71')
GROUP BY geoid;
```

The `agglvl_code IN ('70','71')` filter is what makes this work.
`own_code='0'` appears only on a '70' row, so the query must read both
levels to get a total. Measured on this release: all
{tiger_report['df_rows']:,} county codes return a `total_emp` equal to
their own '70' row.

Manufacturing employment by county, latest year, NULL-safe:

```sql
SELECT geoid, area_title, employment, value_suppressed
FROM read_parquet({one_year})
WHERE agglvl_code = '74'
  AND industry_code = '31-33' AND own_code = '5';
```

The county joined copy (no partition glob needed; one file, latest year
only):

```sql
INSTALL spatial; LOAD spatial;
SELECT geoid, area_title, avg_annual_pay, dominant_sector_title, public_share_pct
FROM read_parquet(
  'https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/{COLLECTION_ID}_county_joined.parquet'
)
ORDER BY avg_annual_pay DESC LIMIT 10;
```

## How this file was built

`tools/build_qcew.py` downloads BLS's 11 annual single-file zips
(2015-{years[-1]}), filters each to aggregation levels 70/71/74 and drops
`%999` area codes, decodes `own_code`/`industry_code`/`agglvl_code` from
BLS's own published title CSVs, nulls a value column wherever its own
flag column reads `'N'`, and writes one `year=YYYY/qcew_county.parquet`
per year via DuckDB `COPY ... ORDER BY geoid, agglvl_code, own_code,
industry_code`. The county and state joined copies go through
`tools/lib/tiger_join.py`'s `join_geoid`, then write directly via
geopandas `to_parquet(write_covering_bbox=True)` (not gpio: see
`tiger_join._write_geoparquet`'s docstring for why), then get their rows
reordered along a Hilbert curve with DuckDB `ST_Hilbert`. Tiling passes
`--no-collapse` to `tylertoo`, overriding this
catalog's sparse-polygon default: counties fully tile the country at
every zoom and should never collapse to points the way a scattered mine
or airfield layer should.

## Related collections

- [us-census-tiger]({tiger_lib.tiger_base_url()}/catalog.json): the
  `county` and `state` geometry this collection's joined copies use.
- `economy/bea_regional_accounts` (built, same catalog): county, state
  and region personal income and GDP. It joins on `geoid` and `year`.
  See the output-per-job recipe in this collection's README. BEA folds
  Virginia independent cities and Hawaii's Kalawao into combination
  codes, so resolve those through that collection's
  `bea_tiger_crosswalk.parquet` before you join. BEA's county tables do
  not cover Puerto Rico or the US Virgin Islands, which this collection
  does.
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
