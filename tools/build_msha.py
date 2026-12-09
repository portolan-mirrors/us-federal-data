#!/usr/bin/env python3
"""Builder for energy/msha_mines.

MSHA (Mine Safety and Health Administration, Department of Labor) publishes
its Mine Data Retrieval System as a set of pipe-delimited text files, zipped,
from its Open Government Data page:
https://arlweb.msha.gov/OpenGovernmentData/OGIMSHA.asp

Research facts recorded here, each with its source, per the bootstrap
discipline (attested/cited/derived):

- **Attested** (OGIMSHA.asp page text, fetched 2026-12-04): "These files are
  updated every Friday afternoon unless otherwise noted here." and "The
  above data files have been compressed (.zip) to speed up the downloading
  time. The definition files are .txt. All of the data sets are text
  delimited files. The delimiter is a vertical bar (|). Each file's first
  row is a header containing the names of each field." `tools/sources.yaml`
  records this source's cadence as monthly/`min_days: 25`, a deliberately
  conservative floor below MSHA's own weekly cadence: a weekly cron would
  exceed GitHub's budget for a catalog this size, and `probe()` (an ETag
  check on Mines.zip) decides on every scheduled run whether a rebuild is
  actually due.
- **Attested** (Mines_Definition_File.txt, MSHA's own column layout for
  Mines.txt, fetched 2026-12-04): LONGITUDE is "denoting the mine location
  shown in the following format: XXX.XXXXXX (3.6)" and LATITUDE "xx.xxxxxx
  (2.6)" — i.e. plain decimal degrees, not a packed DMS integer.
- **Derived** (the builder measures each count at build time and logs it).
  Each non-blank LONGITUDE and LATITUDE value parses as a decimal float.
  The builder changes the sign of a positive longitude outside Guam and
  the Northern Mariana Islands. It sets to NULL a coordinate with
  |longitude| > 180 or |latitude| > 90.
- **Derived** (the builder measures each count at build time). The builder
  joins each in-range point to US Census TIGER counties
  (`lib.tiger_join.spatial_join`). It compares the state of the county to
  MINES.STATE. A point in a different state, or outside each state polygon,
  keeps its row. The builder sets its `geometry`, `county_geoid` and
  `state_geoid` to NULL. The PMTiles do not hold these rows. AGENTS.md
  states the counts.
- **Attested** (Mines_Definition_File.txt for `MINES`, `MINE_ID`): "It is a
  unique primary key to join to the Inspections, Mine Address, Accidents,
  Annual Employ/Prod and Qrtly Employ/Prod tables". The builder pads each
  MINE_ID with zeros to 7 characters and counts the rows that needed it.
- **Derived** (measured): MinesProdYearly.txt's live header does **not**
  match its own `MineSProdYearly_Definition_File.txt` — the file ships
  `CALENDAR_YR`, `ANNUAL_HRS`, `ANNUAL_COAL_PROD`, `AVG_ANNUAL_EMPL`,
  `STATE_ABBR`, `SUBUNIT_DESC`, `C_M_IND` where the definition file
  documents `CAL_YR`, `ANNUAL_HOURS`, `ANNUAL_COAL_PRODUCTION`,
  `AVG_EMPLOYEE_CNT`, `STATE`, `SUBUNIT`, `COAL_METAL_IND`. This builder
  reads the live header, never the definition file's names, and looks up
  every column index by name so a future rename does not silently
  misalign columns. The quarterly file's live header matches its
  definition file exactly.
- **Derived** (measured): every pipe-delimited file here is Windows-1252
  encoded, not UTF-8 (a direct UTF-8 decode fails on embedded "smart quote"
  bytes), and several free-text columns (`DIRECTIONS_TO_MINE`, `NARRATIVE`,
  operator/controller names) carry a literal, unescaped `"` character
  inside an otherwise `"`-quoted field — not valid CSV. This builder parses
  every file itself: decode cp1252 (replacing the rare undecodable byte,
  measured on one row of 92,144 in Mines.txt), split each line on `|`, and
  strip exactly one leading/trailing `"` per field, never relying on a CSV
  parser's own quote handling.
- **Cited** (https://www.msha.gov/, general public-domain practice for a
  US federal agency's data; MSHA states no specific copyright/terms on the
  OGIMSHA page itself): treated as a US government work, the same `other`
  + explanatory-note license pattern `energy/eia860m_generators` uses.

Probe type in tools/sources.yaml is "etag": this builder HEADs Mines.zip and
compares its ETag to the one recorded in collection.json at the last build.
"""
from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path
from urllib.request import Request, urlopen

import pandas as pd

from lib import metadata as meta_lib
from lib import readme as readme_lib
from lib import stac as stac_lib
from lib import styles as styles_lib
from lib import thumbnails as thumb_lib
from lib import tiger_join as tiger_lib
from lib import tiles as tiles_lib
from lib.fedcommon import STAGING, log, now_iso

SUB_CATALOG = "energy"
COLLECTION_ID = "msha_mines"
PAGE_URL = "https://arlweb.msha.gov/OpenGovernmentData/OGIMSHA.asp"
DATASETS_BASE = "https://arlweb.msha.gov/OpenGovernmentData/DataSets"
USER_AGENT = (
    "portolan-mirrors-us-federal-data "
    "(+https://github.com/portolan-mirrors/us-federal-data)"
)

STAGE = STAGING / "msha"
COLL_DIR = stac_lib.CATALOG / SUB_CATALOG / COLLECTION_ID

DATA_URL = (
    "https://data.source.coop/portolan-mirrors/us-federal-data/"
    "energy/msha_mines/msha_mines.parquet"
)
EMP_PROD_URL = DATA_URL.replace(
    "msha_mines.parquet", "msha_mines_employment_production.parquet",
)
SAFETY_URL = DATA_URL.replace("msha_mines.parquet", "msha_mines_safety.parquet")

# 30 CFR 50.1 sets the 200,000-hour base for MSHA injury incidence rates.
# Fetched 2026-12-08 from the eCFR renderer API.
CFR_50_1_URL = "https://www.ecfr.gov/current/title-30/section-50.1"
CFR_50_1_QUOTE = (
    "MSHA will develop rates of injury occurrence (incident rates or IR), "
    "on the basis of 200,000 hours of employee exposure (equivalent to 100 "
    "employees working 2,000 hours per year)."
)
# 30 CFR 57.22003 defines the mine gas categories. Fetched 2026-12-08.
CFR_57_22003_URL = "https://www.ecfr.gov/current/title-30/section-57.22003"

# The tile arguments. build() gives them to tylertoo, and AGENTS.md prints
# the same command.
TILE_LAYER = "mines"
TILE_NAME = "MSHA mines"
TILE_DESCRIPTION = "US mines regulated by MSHA: active, intermittent and abandoned"
TILE_ATTRIBUTION = "MSHA Mine Data Retrieval System (public domain)"
TILE_PROPERTIES = [
    "mine_id", "current_mine_name", "coal_metal_ind", "current_mine_type",
    "current_mine_status", "commodity_group", "state", "county_geoid",
    "state_geoid", "no_employees", "current_operator_name",
    "latest_quarter_avg_employees", "latest_year_coal_tons",
    "violation_rate_per_200k_hours",
]

ZIPS = {
    "mines": ("Mines.zip", "Mines.txt"),
    "prodq": ("MinesProdQuarterly.zip", "MinesProdQuarterly.txt"),
    "prody": ("MinesProdYearly.zip", "MinesProdYearly.txt"),
    "accidents": ("Accidents.zip", "Accidents.txt"),
    "violations": ("Violations.zip", "Violations.txt"),
}
DEFINITION_FILES = {
    "mines": "Mines_Definition_File.txt",
    "prodq": "MineSProdQuarterly_Definition_File.txt",
    "prody": "MineSProdYearly_Definition_File.txt",
    "accidents": "Accidents_Definition_File.txt",
    "violations": "violations_Definition_File.txt",
}

# MSHA's own Mines_Definition_File.txt types all three of these DATE, 10
# chars, MM/DD/YYYY, no time-of-day; cast to python datetime.date (see
# build_mines_table) so pyarrow writes date32[day], not TIMESTAMP_NS.
DATE_COLUMNS = {"current_status_dt", "current_controller_begin_dt", "current_103i_dt"}

# PRIMARY_CANVASS (MSHA's own industry-group text) -> this catalog's derived
# commodity_group, per the issue's requested categories (coal / metal /
# nonmetal / stone-sand-gravel). Measured against the live Mines.txt: these
# are the only 5 non-null PRIMARY_CANVASS values that occur.
COMMODITY_GROUP = {
    "Coal": "coal",
    "Metal": "metal",
    "Nonmetal": "nonmetal",
    "Stone": "stone_sand_gravel",
    "SandAndGravel": "stone_sand_gravel",
}

# The only two MSHA states in the Eastern hemisphere (Guam, Northern Mariana
# Islands); a positive longitude there is correct, not a missing minus sign.
EASTERN_HEMISPHERE_STATES = {"GU", "MP"}


# --- Fetching -----------------------------------------------------------
def _fetch(url: str) -> bytes:
    req = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(req, timeout=180) as resp:  # noqa: S310 - fixed https MSHA URL
        return resp.read()


def mines_zip_etag() -> str:
    req = Request(
        f"{DATASETS_BASE}/Mines.zip",
        method="HEAD",
        headers={"User-Agent": USER_AGENT},
    )
    with urlopen(req, timeout=60) as resp:  # noqa: S310 - fixed https MSHA URL
        return resp.headers.get("ETag", "")


def _download(url: str, dest: Path) -> Path:
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    part.write_bytes(_fetch(url))
    part.rename(dest)
    return dest


def _definition_path(key: str) -> Path:
    """Download (once) `key`'s `*_Definition_File.txt` and return its path."""
    name = DEFINITION_FILES[key]
    return _download(f"{DATASETS_BASE}/{name}", STAGE / name)


def _download_and_extract(key: str) -> Path:
    """Download `key`'s zip (if not already staged) and return the path of
    its extracted .txt member, extracting only if not already present."""
    zip_name, txt_name = ZIPS[key]
    txt_path = STAGE / txt_name
    if txt_path.exists() and txt_path.stat().st_size > 0:
        return txt_path
    zip_path = _download(f"{DATASETS_BASE}/{zip_name}", STAGE / zip_name)
    with zipfile.ZipFile(zip_path) as zf:
        with zf.open(txt_name) as member, open(txt_path, "wb") as out:
            out.write(member.read())
    return txt_path


# --- Shared pipe-delimited parsing ---------------------------------------
# See the module docstring: cp1252, not UTF-8; a field is quoted only when
# non-empty, with no escaping of an embedded quote. Every reader in this
# module does its own split-and-strip rather than handing the file to a CSV
# parser, which chokes on the embedded-quote rows.
def _strip_quotes(token: str) -> str:
    if len(token) >= 2 and token[0] == '"' and token[-1] == '"':
        return token[1:-1]
    return token


def iter_pipe_rows(path: Path):
    """(header, row_iterator): header is a list of raw column names; each
    row is a list of unquoted string fields, same length as header, read
    one line at a time (no full-file materialization) so a >1GB file like
    Violations.txt never loads into memory as a single string."""
    fh = path.open("rb")
    wrapper = io.TextIOWrapper(fh, encoding="cp1252", errors="replace", newline="")
    header_line = wrapper.readline().rstrip("\r\n")
    header = [_strip_quotes(t) for t in header_line.split("|")]

    def rows():
        try:
            for line in wrapper:
                line = line.rstrip("\r\n")
                if not line:
                    continue
                yield [_strip_quotes(t) for t in line.split("|")]
        finally:
            wrapper.close()

    return header, rows()


def load_pipe_table(path: Path) -> pd.DataFrame:
    """Every row of a pipe-delimited MSHA file as a DataFrame of strings
    (empty string, not NaN, for a blank field — callers coerce per column).
    Used for the two files small enough to hold in memory whole (Mines.txt,
    92k rows; MinesProdYearly.txt, 659k rows); the two much larger files
    (MinesProdQuarterly.txt, Accidents.txt, Violations.txt) are streamed
    and aggregated instead, in `_rollup_*` below."""
    header, rows = iter_pipe_rows(path)
    return pd.DataFrame(list(rows), columns=header)


# --- Mines.txt ------------------------------------------------------------
def parse_definition_file(path: Path) -> dict[str, str]:
    """snake_case column name -> MSHA's own FIELD_DESCRIPTION, from a
    `*_Definition_File.txt`. Used so this collection's `table:columns`
    descriptions are MSHA's own attested text, not hand-authored."""
    out = {}
    text = path.read_bytes().decode("cp1252", errors="replace")
    lines = text.split("\r\n")
    header = [h.strip('"') for h in lines[0].split("|")]
    name_idx = header.index("COLUMN_NAME")
    desc_idx = header.index("FIELD_DESCRIPTION")
    for line in lines[1:]:
        if not line:
            continue
        fields = line.split("|")
        if len(fields) <= max(name_idx, desc_idx):
            continue
        name = fields[name_idx].strip('"')
        desc = fields[desc_idx].strip('"')
        if name:
            out[name.lower()] = " ".join(desc.split())
    return out


def _fix_longitude_sign(lon: pd.Series, state: pd.Series) -> tuple[pd.Series, int]:
    positive = lon.notna() & (lon > 0) & ~state.isin(EASTERN_HEMISPHERE_STATES)
    fixed = lon.where(~positive, -lon)
    return fixed, int(positive.sum())


def build_mines_table() -> tuple[pd.DataFrame, dict]:
    """(dataframe, measured_facts) for Mines.txt, snake_case, typed, with
    derived commodity_group. Latitude/longitude stay as float columns here
    (geometry is built by the caller, after the coordinate-plausibility
    checks that need Mines.txt's own STATE column)."""
    txt = _download_and_extract("mines")
    raw = load_pipe_table(txt)
    raw.columns = [c.strip().lower() for c in raw.columns]
    for col in raw.columns:
        raw[col] = raw[col].replace("", pd.NA)

    facts: dict = {}

    mine_id = raw["mine_id"].astype(str)
    zero_padded = mine_id.str.zfill(7)
    facts["mine_id_padded"] = int((zero_padded != mine_id).sum())
    raw["mine_id"] = zero_padded

    lon = pd.to_numeric(raw["longitude"], errors="coerce")
    lat = pd.to_numeric(raw["latitude"], errors="coerce")
    lon, n_sign_fixed = _fix_longitude_sign(lon, raw["state"])
    facts["longitude_sign_fixed"] = n_sign_fixed

    has_both = lon.notna() & lat.notna()
    facts["no_coordinates"] = int((~has_both).sum())

    out_of_range = has_both & ((lon.abs() > 180) | (lat.abs() > 90))
    facts["out_of_range"] = int(out_of_range.sum())
    lon = lon.where(~out_of_range)
    lat = lat.where(~out_of_range)

    int_cols = [
        "cong_dist_cd", "days_per_week", "hours_per_shift",
        "prod_shifts_per_day", "maint_shifts_per_day", "no_employees",
        "avg_mine_height", "methane_liberation", "no_producing_pits",
        "no_nonproducing_pits", "no_tailing_ponds", "miles_from_office",
    ]
    for col in int_cols:
        raw[col] = pd.to_numeric(raw[col], errors="coerce").astype("Int64")
    # Cast to real dates (not datetime64[ns]/TIMESTAMP_NS): the source's own
    # format ("XXX.XXXXXX (3.6)"-style definition says DATE, 10 chars,
    # MM/DD/YYYY, no time-of-day) and this catalog's table:columns declares
    # `date` for these three; `.dt.date` makes pyarrow write date32[day] so
    # the declared type and the physical storage actually match.
    for col in DATE_COLUMNS:
        raw[col] = pd.to_datetime(raw[col], format="%m/%d/%Y", errors="coerce").dt.date

    raw["commodity_group"] = raw["primary_canvass"].map(COMMODITY_GROUP)
    raw["latitude"] = lat
    raw["longitude"] = lon
    return raw, facts


# --- Quarterly / yearly employment & production --------------------------
def latest_quarter_rollup(txt: Path) -> tuple[pd.DataFrame, str, int]:
    """(per-mine rollup for the most recent quarter, label, hours_trailing
    window start year). The quarterly file's live header matches its own
    definition file; still looked up by name, not position."""
    header, rows = iter_pipe_rows(txt)
    idx = {name: i for i, name in enumerate(header)}
    mi, yi, qi, ei, hi, ci = (
        idx["MINE_ID"], idx["CAL_YR"], idx["CAL_QTR"], idx["AVG_EMPLOYEE_CNT"],
        idx["HOURS_WORKED"], idx["COAL_PRODUCTION"],
    )

    periods: set[tuple[int, int]] = set()
    by_mine_quarter: dict[str, dict] = {}
    for f in rows:
        year, qtr = int(f[yi]), int(f[qi])
        periods.add((year, qtr))
        agg = by_mine_quarter.setdefault(f[mi].zfill(7), {"period": None})
        agg[(year, qtr)] = agg.get((year, qtr), {"emp": 0.0, "hrs": 0.0, "coal": 0.0})
        slot = agg[(year, qtr)]
        if f[ei]:
            slot["emp"] += float(f[ei])
        if f[hi]:
            slot["hrs"] += float(f[hi])
        if f[ci]:
            slot["coal"] += float(f[ci])

    latest_period = max(periods)
    trailing_start_year = latest_period[0] - 2  # 3 calendar years, inclusive

    records = []
    for mine_id, periods_for_mine in by_mine_quarter.items():
        latest = periods_for_mine.get(latest_period)
        hours_trailing = sum(
            v["hrs"] for k, v in periods_for_mine.items()
            if isinstance(k, tuple) and k[0] >= trailing_start_year
        )
        records.append({
            "mine_id": mine_id,
            "latest_quarter_avg_employees": latest["emp"] if latest else None,
            "latest_quarter_hours_worked": latest["hrs"] if latest else None,
            "latest_quarter_coal_tons": latest["coal"] if latest else None,
            "hours_worked_trailing": hours_trailing,
        })
    df = pd.DataFrame.from_records(records)
    label = f"{latest_period[0]} Q{latest_period[1]}"
    return df, label, trailing_start_year


def latest_year_coal_rollup(txt: Path) -> tuple[pd.DataFrame, int]:
    """(per-mine latest-full-calendar-year coal tons, that year). The yearly
    file's live header does NOT match its own definition file (see module
    docstring); column names below are the live header, confirmed by
    reading the file directly."""
    header, rows = iter_pipe_rows(txt)
    idx = {name: i for i, name in enumerate(header)}
    mi, yi, ci = idx["MINE_ID"], idx["CALENDAR_YR"], idx["ANNUAL_COAL_PROD"]

    year_counts: dict[int, int] = {}
    buffered = []
    for f in rows:
        year = int(f[yi])
        year_counts[year] = year_counts.get(year, 0) + 1
        buffered.append((f[mi].zfill(7), year, f[ci]))

    max_year = max(year_counts)
    # The current (max) calendar year is still accumulating reports; use the
    # prior calendar year, measured to have a full set of quarterly reports
    # behind it, instead.
    latest_full_year = max_year - 1

    totals: dict[str, float] = {}
    for mine_id, year, coal in buffered:
        if year != latest_full_year or not coal:
            continue
        totals[mine_id] = totals.get(mine_id, 0.0) + float(coal)

    df = pd.DataFrame(
        [{"mine_id": k, "latest_year_coal_tons": v} for k, v in totals.items()]
    )
    return df, latest_full_year


# --- Accidents / violations rollups --------------------------------------
def accidents_rollup(txt: Path, trailing_start_year: int) -> tuple[pd.DataFrame, tuple[int, int]]:
    header, rows = iter_pipe_rows(txt)
    idx = {name: i for i, name in enumerate(header)}
    mi, yi, di, ni = (
        idx["MINE_ID"], idx["CAL_YR"], idx["DEGREE_INJURY_CD"], idx["NO_INJURIES"],
    )
    agg: dict[str, dict] = {}
    year_range = [9999, 0]
    for f in rows:
        mine_id = f[mi].zfill(7)
        year = int(f[yi])
        year_range[0] = min(year_range[0], year)
        year_range[1] = max(year_range[1], year)
        a = agg.setdefault(mine_id, {
            "accidents_total": 0, "fatalities_total": 0, "injuries_total": 0,
            "accidents_trailing": 0, "injuries_trailing": 0,
        })
        a["accidents_total"] += 1
        if f[di] == "01":
            a["fatalities_total"] += 1
        n_inj = int(f[ni]) if f[ni] else 0
        a["injuries_total"] += n_inj
        if year >= trailing_start_year:
            a["accidents_trailing"] += 1
            a["injuries_trailing"] += n_inj
    df = pd.DataFrame(
        [{"mine_id": k, **v} for k, v in agg.items()]
    )
    return df, tuple(year_range)


def violations_rollup(txt: Path, trailing_start_year: int) -> tuple[pd.DataFrame, tuple[int, int]]:
    header, rows = iter_pipe_rows(txt)
    idx = {name: i for i, name in enumerate(header)}
    mi, yi, si = idx["MINE_ID"], idx["CAL_YR"], idx["SIG_SUB"]
    agg: dict[str, dict] = {}
    year_range = [9999, 0]
    for f in rows:
        mine_id = f[mi].zfill(7)
        year = int(f[yi])
        year_range[0] = min(year_range[0], year)
        year_range[1] = max(year_range[1], year)
        a = agg.setdefault(mine_id, {
            "violations_total": 0, "violations_sig_sub_total": 0,
            "violations_trailing": 0,
        })
        a["violations_total"] += 1
        if f[si] == "Y":
            a["violations_sig_sub_total"] += 1
        if year >= trailing_start_year:
            a["violations_trailing"] += 1
    df = pd.DataFrame(
        [{"mine_id": k, **v} for k, v in agg.items()]
    )
    return df, tuple(year_range)


# --- probe / build --------------------------------------------------------
def probe() -> bool:
    """True when Mines.zip's live ETag differs from the one recorded at the
    last build. Cheap: one HTTP HEAD, no download."""
    live_etag = mines_zip_etag()
    recorded = None
    coll_path = COLL_DIR / "collection.json"
    if coll_path.is_file():
        recorded = json.loads(coll_path.read_text()).get("msha:mines_etag")
    due = live_etag != recorded
    log(COLLECTION_ID, f"live Mines.zip ETag {live_etag!r}; recorded {recorded!r}; due={due}")
    return due


def docs() -> None:
    """Regenerate README.md and AGENTS.md with no network call and no data
    rebuild. The function measures the three published files and reads the
    release facts that build() records in collection.json.

    Run: python3 tools/build_msha.py --docs-only
    """
    coll = json.loads((COLL_DIR / "collection.json").read_text())
    con = _docs_connection()
    measured = _measure(con)
    body = _readme_body(measured, coll)
    readme_lib.write_readme(SUB_CATALOG, COLLECTION_ID, body)
    _write_agents_md(measured, coll, con)
    con.close()
    log(COLLECTION_ID, "README.md and AGENTS.md regenerated (docs-only; no network, no rebuild)")


def _docs_connection():
    """A DuckDB connection with the views `t` (mine points), `e`
    (employment_production) and `s` (safety) on the published files."""
    import duckdb
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    for view, suffix in (("t", ""), ("e", "_employment_production"), ("s", "_safety")):
        path = COLL_DIR / f"{COLLECTION_ID}{suffix}.parquet"
        con.execute(f"CREATE VIEW {view} AS SELECT * FROM read_parquet('{path}')")
    return con


def _measure(con) -> dict:
    """The facts that the docs and the column descriptions state, measured
    from the published files."""
    one = lambda sql: con.execute(sql).fetchone()[0]  # noqa: E731
    return {
        "row_count": one("SELECT count(*) FROM t"),
        "status_counts": con.execute(
            "SELECT current_mine_status, count(*) FROM t GROUP BY 1 ORDER BY 2 DESC"
        ).fetchall(),
        "commodity_counts": con.execute(
            "SELECT commodity_group, count(*) FROM t "
            "WHERE current_mine_status = 'Active' GROUP BY 1 ORDER BY 2 DESC"
        ).fetchall(),
        "mine_types": [r[0] for r in con.execute(
            "SELECT current_mine_type FROM t WHERE current_mine_type IS NOT NULL "
            "GROUP BY 1 ORDER BY count(*) DESC"
        ).fetchall()],
        "n_no_geom": one("SELECT count(*) FROM t WHERE geometry IS NULL"),
        "bbox": con.execute(
            "SELECT min(ST_X(geometry)), min(ST_Y(geometry)), "
            "max(ST_X(geometry)), max(ST_Y(geometry)) FROM t WHERE geometry IS NOT NULL"
        ).fetchone(),
        "n_fips_both": one(
            "SELECT count(*) FROM t WHERE county_geoid IS NOT NULL "
            "AND fips_cnty_cd IS NOT NULL"
        ),
        "n_fips_equal": one(
            "SELECT count(*) FROM t WHERE right(county_geoid, 3) = lpad(fips_cnty_cd, 3, '0')"
        ),
        "gas_categories": con.execute(
            "SELECT mine_gas_category_cd, count(*) FROM t "
            "WHERE mine_gas_category_cd IS NOT NULL GROUP BY 1 ORDER BY 1"
        ).fetchall(),
        "n_gas_null": one("SELECT count(*) FROM t WHERE mine_gas_category_cd IS NULL"),
        "n_points_quarter": one(
            "SELECT count(*) FROM t WHERE latest_quarter_avg_employees IS NOT NULL"
        ),
        "n_points_coal": one("SELECT count(*) FROM t WHERE latest_year_coal_tons IS NOT NULL"),
        "n_points_rate": one(
            "SELECT count(*) FROM t WHERE violation_rate_per_200k_hours IS NOT NULL"
        ),
        "n_emp_rows": one("SELECT count(*) FROM e"),
        "n_emp_quarter_null": one(
            "SELECT count(*) FROM e WHERE latest_quarter_avg_employees IS NULL"
        ),
        "n_emp_coal": one("SELECT count(*) FROM e WHERE latest_year_coal_tons IS NOT NULL"),
        "n_emp_coal_zero": one("SELECT count(*) FROM e WHERE latest_year_coal_tons = 0"),
        "n_safety_rows": one("SELECT count(*) FROM s"),
        "n_safety_no_events": one(
            "SELECT count(*) FROM s WHERE accidents_total = 0 AND violations_total = 0"
        ),
        "n_hours_null": one("SELECT count(*) FROM s WHERE hours_worked_trailing IS NULL"),
        "n_hours_zero": one("SELECT count(*) FROM s WHERE hours_worked_trailing = 0"),
        "n_rate_null": one(
            "SELECT count(*) FROM s WHERE violation_rate_per_200k_hours IS NULL"
        ),
    }


def build() -> None:
    log(COLLECTION_ID, "downloading MSHA data sets")
    mines, facts = build_mines_table()
    log(COLLECTION_ID, f"Mines.txt: {len(mines)} rows; {facts}")

    # --- Related-table rollups, computed first so their headline metrics
    # (latest-quarter employees, latest-year coal tons, the safety rate) can
    # be merged into the mine points themselves and drive the point styles,
    # not only the two separate related tables. -------------------------
    prodq_txt = _download_and_extract("prodq")
    quarterly, quarter_label, trailing_start_year = latest_quarter_rollup(prodq_txt)
    log(COLLECTION_ID, f"latest quarter: {quarter_label}; trailing window starts {trailing_start_year}")

    prody_txt = _download_and_extract("prody")
    yearly, latest_full_year = latest_year_coal_rollup(prody_txt)
    log(COLLECTION_ID, f"latest full production year: {latest_full_year}")

    emp_prod = quarterly.merge(yearly, on="mine_id", how="outer")
    emp_prod_path = COLL_DIR / f"{COLLECTION_ID}_employment_production.parquet"
    emp_prod.drop(columns=["hours_worked_trailing"]).to_parquet(emp_prod_path, index=False)
    log(COLLECTION_ID, f"employment_production: {len(emp_prod)} mine rows")

    accidents_txt = _download_and_extract("accidents")
    accidents, acc_year_range = accidents_rollup(accidents_txt, trailing_start_year)
    log(COLLECTION_ID, f"accidents: {len(accidents)} mine rows, years {acc_year_range}")

    violations_txt = _download_and_extract("violations")
    violations, vio_year_range = violations_rollup(violations_txt, trailing_start_year)
    log(COLLECTION_ID, f"violations: {len(violations)} mine rows, years {vio_year_range}")

    safety = quarterly[["mine_id", "hours_worked_trailing"]].merge(
        accidents, on="mine_id", how="outer",
    ).merge(violations, on="mine_id", how="outer")
    for col in (
        "accidents_total", "fatalities_total", "injuries_total",
        "accidents_trailing", "injuries_trailing", "violations_total",
        "violations_sig_sub_total", "violations_trailing",
    ):
        safety[col] = safety[col].fillna(0).astype("Int64")
    computable = safety["hours_worked_trailing"].fillna(0) > 0
    safety["violation_rate_per_200k_hours"] = pd.NA
    safety["injury_rate_per_200k_hours"] = pd.NA
    safety.loc[computable, "violation_rate_per_200k_hours"] = (
        safety.loc[computable, "violations_trailing"]
        / safety.loc[computable, "hours_worked_trailing"] * 200_000
    )
    safety.loc[computable, "injury_rate_per_200k_hours"] = (
        safety.loc[computable, "injuries_trailing"]
        / safety.loc[computable, "hours_worked_trailing"] * 200_000
    )
    safety_path = COLL_DIR / f"{COLLECTION_ID}_safety.parquet"
    COLL_DIR.mkdir(parents=True, exist_ok=True)
    safety.to_parquet(safety_path, index=False)
    log(COLLECTION_ID, f"safety: {len(safety)} mine rows")

    mines = mines.merge(
        quarterly[["mine_id", "latest_quarter_avg_employees"]], on="mine_id", how="left",
    ).merge(
        yearly, on="mine_id", how="left",
    ).merge(
        safety[["mine_id", "violation_rate_per_200k_hours"]], on="mine_id", how="left",
    )
    mines["violation_rate_per_200k_hours"] = pd.to_numeric(
        mines["violation_rate_per_200k_hours"], errors="coerce",
    )

    import geopandas as gpd
    from shapely.geometry import Point

    has_geom = mines["latitude"].notna() & mines["longitude"].notna()
    geometry = [
        Point(lon, lat) if ok else None
        for ok, lon, lat in zip(has_geom, mines["longitude"], mines["latitude"])
    ]
    gdf = gpd.GeoDataFrame(mines, geometry=geometry, crs="EPSG:4326")

    joined, join_report = tiger_lib.spatial_join(gdf, level="county")
    log(COLLECTION_ID, f"spatial_join: {join_report}")

    state_table = pd.read_parquet(
        tiger_lib.cached_geometry_path("state"), columns=["GEOID", "STUSPS"],
    )
    geoid_to_stusps = dict(zip(state_table["GEOID"], state_table["STUSPS"]))
    matched_state = joined["state_geoid"].map(geoid_to_stusps)
    mismatch = matched_state.notna() & (matched_state != joined["state"])
    unmatched = joined["state_geoid"].isna() & joined.geometry.notna()
    bad_coord = mismatch | unmatched
    n_mismatch, n_unmatched = int(mismatch.sum()), int(unmatched.sum())
    log(
        COLLECTION_ID,
        f"state cross-check: {n_mismatch} row(s) land in a different state "
        f"than MSHA reports; {n_unmatched} more land outside every US state "
        "polygon; both nulled (geometry + county_geoid + state_geoid)",
    )
    joined.loc[bad_coord, "geometry"] = None
    joined.loc[bad_coord, "county_geoid"] = None
    joined.loc[bad_coord, "state_geoid"] = None

    mines = gpd.GeoDataFrame(joined, geometry="geometry", crs="EPSG:4326")
    # Internal MSHA assessment-control bookkeeping number, not a mine fact.
    # Raw latitude/longitude: dropped once `geometry` is built from them
    # (eia860m_generators precedent), not shipped alongside it -- otherwise
    # a bad-coordinate row keeps its raw lat/lon even after its `geometry`,
    # `county_geoid` and `state_geoid` are nulled for being implausible,
    # which is exactly the value this catalog rejected.
    mines = mines.drop(
        columns=["assess_ctrl_no", "latitude", "longitude"], errors="ignore",
    )

    COLL_DIR.mkdir(parents=True, exist_ok=True)
    unsorted = STAGE / "unsorted.parquet"
    mines.to_parquet(unsorted)
    final_parquet = STAGE / f"{COLLECTION_ID}.parquet"
    check = tiles_lib.gpio_sort(unsorted, final_parquet)
    log(COLLECTION_ID, f"gpio check: {check}")

    import duckdb
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    con.execute(f"CREATE VIEW t AS SELECT * FROM read_parquet('{final_parquet}')")
    row_count = con.execute("SELECT count(*) FROM t").fetchone()[0]
    n_no_geom = con.execute("SELECT count(*) FROM t WHERE geometry IS NULL").fetchone()[0]
    bbox_row = con.execute(
        "SELECT min(ST_X(geometry)), min(ST_Y(geometry)), "
        "max(ST_X(geometry)), max(ST_Y(geometry)) FROM t WHERE geometry IS NOT NULL"
    ).fetchone()
    log(COLLECTION_ID, f"final: {row_count} rows, {n_no_geom} with no usable geometry")

    earliest_status = con.execute(
        "SELECT min(current_status_dt) FROM t WHERE current_status_dt IS NOT NULL"
    ).fetchone()[0]

    # --- Styles + thumbnail --------------------------------------------
    rate_edges = con.execute(
        "SELECT quantile_cont(violation_rate_per_200k_hours, [0.2,0.4,0.6,0.8]) "
        "FROM t WHERE violation_rate_per_200k_hours IS NOT NULL"
    ).fetchone()[0]

    pmtiles_path = COLL_DIR / f"{COLLECTION_ID}.pmtiles"
    tile_stats = tiles_lib.tylertoo(
        final_parquet, pmtiles_path,
        layer=TILE_LAYER, name=TILE_NAME,
        description=TILE_DESCRIPTION,
        attribution=TILE_ATTRIBUTION,
        include=TILE_PROPERTIES,
    )
    log(COLLECTION_ID, f"tylertoo: {tile_stats}")

    styles_lib.write_style_files(
        COLL_DIR, _style_docs(pmtiles_path.name, rate_edges, latest_full_year),
    )

    import shutil
    shutil.copy2(final_parquet, COLL_DIR / final_parquet.name)
    data_path = COLL_DIR / final_parquet.name

    definitions = parse_definition_file(_definition_path("mines"))
    # The count of rows with a county GEOID comes from the final frame. The
    # join report counts its matches before the state check removes rows.
    county_geoid_populated = int(mines["county_geoid"].notna().sum())
    release = {
        "latest_quarter": quarter_label,
        "latest_full_year": latest_full_year,
        "trailing_start_year": trailing_start_year,
        "accident_years": list(acc_year_range),
        "violation_years": list(vio_year_range),
        "no_coordinates": facts["no_coordinates"],
        "out_of_range": facts["out_of_range"],
        "mine_id_padded": facts["mine_id_padded"],
        "longitude_sign_fixed": facts["longitude_sign_fixed"],
        "state_mismatch": n_mismatch,
        "outside_state_polygons": n_unmatched,
    }
    con.execute(f"CREATE VIEW e AS SELECT * FROM read_parquet('{emp_prod_path}')")
    con.execute(f"CREATE VIEW s AS SELECT * FROM read_parquet('{safety_path}')")
    measured = _measure(con)
    columns = _table_columns(
        mines, definitions, release, measured, join_report, county_geoid_populated,
    )

    emp_key, emp_asset = stac_lib.data_asset(
        emp_prod_path,
        f"Employment and production, {quarter_label} and {latest_full_year}",
        row_count=len(emp_prod), primary_geometry=None,
        key="employment_production",
        description=_employment_production_description(release),
    )
    emp_asset["table:columns"] = _employment_production_columns(release, measured)
    safety_key, safety_asset = stac_lib.data_asset(
        safety_path,
        "Accident and violation counts, rolled up per mine",
        row_count=len(safety), primary_geometry=None, key="safety",
        description=_safety_description(release),
    )
    safety_asset["table:columns"] = _safety_columns(release, measured)

    stac_lib.write_collection(
        sub_catalog=SUB_CATALOG,
        collection_id=COLLECTION_ID,
        title="MSHA mines",
        description=_description(measured, release),
        keywords=[
            "mining", "coal", "metal", "stone", "sand and gravel", "MSHA",
            "mine safety", "mine health", "mineral extraction", "quarries",
        ],
        bbox=list(bbox_row),
        # earliest_status is a DuckDB DATE value (python datetime.date,
        # not datetime.datetime) now that current_status_dt is a real date
        # column -- no .date() call needed.
        temporal=(f"{earliest_status.isoformat()}T00:00:00Z", None),
        row_count=row_count,
        columns=columns,
        data_path=data_path,
        data_title="MSHA mines, GeoParquet (points)",
        data_description=(
            "One row per mine in MSHA's Mines data set, every status, with "
            "point geometry in OGC:CRS84 where a usable coordinate exists. "
            "Query it in place over HTTP range requests with DuckDB; see "
            "AGENTS.md for tested recipes."
        ),
        pmtiles_path=pmtiles_path,
        pmtiles_title="MSHA mines, PMTiles (layer: mines)",
        pmtiles_description=(
            "Vector tiles of the mines that carry usable point geometry, "
            f"with {len(TILE_PROPERTIES)} of the table's attributes."
        ),
        thumbnail_description=(
            "Continental US preview rendered from the default Status "
            "style, one dot per mine colored by current mine status."
        ),
        styles=_style_entries(release),
        extra_fields={
            "msha:mines_etag": mines_zip_etag(),
            "msha:extracted": now_iso(),
            "msha:tiger_join": join_report,
            # join_report["matched"] is tiger_join.spatial_join's own count,
            # before this builder's state-plausibility check nulls a
            # further mismatch or out-of-polygon match; county_geoid_populated
            # is measured straight off the shipped file, after that check.
            "msha:county_geoid_matched_before_plausibility": join_report["matched"],
            "msha:county_geoid_populated": county_geoid_populated,
            # docs() reads these facts. The published files do not hold them.
            "msha:release_facts": release,
        },
        extra_assets={emp_key: emp_asset, safety_key: safety_asset},
    )

    thumb_lib.render_default_thumbnail(COLL_DIR, data_path, COLL_DIR / "thumbnail.png")

    coll = json.loads((COLL_DIR / "collection.json").read_text())
    readme_lib.write_readme(SUB_CATALOG, COLLECTION_ID, _readme_body(measured, coll))
    _write_agents_md(measured, coll, con)

    touched = stac_lib.regenerate_links()
    log(COLLECTION_ID, f"regenerated child links in {len(touched)} catalog.json file(s)")
    con.close()
    log(COLLECTION_ID, "build complete")


# --- Styles ---------------------------------------------------------------
# Ochre/brown earth-tone hue family, measured first (status/commodity
# counts drive which categories exist) and distinct from this catalog's
# other categorical palettes: eia860m_generators' warm technology colors,
# qcew_county's pink-purple, bea_regional_accounts' blues.
STATUS_COLORS = [
    ("Active", "#b5651d"),
    ("Intermittent", "#d4a017"),
    ("Temporarily Idled", "#c9a66b"),
    ("New Mine", "#e3b23c"),
    ("NonProducing", "#8a6d3b"),
    ("Abandoned", "#6b4f2a"),
    ("Abandoned and Sealed", "#4a3728"),
]
COMMODITY_COLORS = [
    ("coal", "#2b1d0e"),
    ("metal", "#a65e2e"),
    ("nonmetal", "#c2a15e"),
    ("stone_sand_gravel", "#8c7853"),
]
SAFETY_RATE_COLORS = ["#fff3cf", "#f0c75e", "#d98e2b", "#a85c20", "#6e3a17"]


def _style_docs(pmtiles_name: str, rate_edges: list, latest_full_year: int) -> dict:
    match, step = styles_lib.match, styles_lib.step
    circle = styles_lib.circle_layer
    source_id = "mines"
    layer = "mines"
    portolan_collection = f"{SUB_CATALOG}/{COLLECTION_ID}"
    attribution = "MSHA Mine Data Retrieval System (public domain)"

    status = styles_lib.style_doc(
        pmtiles_name, "Status", [
            circle(
                "mines", source_id, layer,
                color=match("current_mine_status", STATUS_COLORS, fallback="#9c8c7a"),
                radius=3,
            ),
        ], attribution, source_id=source_id,
        portolan_collection=portolan_collection,
    )

    commodity = styles_lib.style_doc(
        pmtiles_name, "Commodity (active)", [
            circle(
                "active-mines", source_id, layer,
                color=match("commodity_group", COMMODITY_COLORS, fallback="#b0a28f"),
                radius=3.5,
                filter_=["==", ["get", "current_mine_status"], "Active"],
            ),
        ], attribution, source_id=source_id,
        portolan_collection=portolan_collection,
    )

    employment = styles_lib.style_doc(
        pmtiles_name, "Employment", [
            circle(
                "employment", source_id, layer,
                color="#9c6b30",
                radius=["interpolate", ["linear"],
                        ["get", "latest_quarter_avg_employees"],
                        0, 1.5, 10, 3, 50, 6, 200, 11, 1000, 20],
                filter_=["has", "latest_quarter_avg_employees"],
            ),
        ], attribution, source_id=source_id,
        portolan_collection=portolan_collection,
    )

    coal_production = styles_lib.style_doc(
        pmtiles_name, "Coal production", [
            circle(
                "coal-production", source_id, layer,
                color="#3d2b1f",
                radius=["interpolate", ["linear"],
                        ["get", "latest_year_coal_tons"],
                        0, 1.5, 10_000, 4, 100_000, 8, 1_000_000, 14,
                        10_000_000, 26],
                filter_=["has", "latest_year_coal_tons"],
            ),
        ], attribution, source_id=source_id,
        portolan_collection=portolan_collection,
    )

    safety_rate = styles_lib.style_doc(
        pmtiles_name, "Safety (violation rate)", [
            circle(
                "safety-rate", source_id, layer,
                color=step(
                    "violation_rate_per_200k_hours", SAFETY_RATE_COLORS[0],
                    list(zip(rate_edges, SAFETY_RATE_COLORS[1:])),
                ),
                radius=4,
                filter_=["has", "violation_rate_per_200k_hours"],
            ),
        ], attribution, source_id=source_id,
        portolan_collection=portolan_collection,
    )

    return {
        "status.json": status,
        "commodity.json": commodity,
        "employment.json": employment,
        "coal-production.json": coal_production,
        "safety-rate.json": safety_rate,
    }


# --- Schema / description / README / AGENTS.md ---------------------------
def _rate_note() -> str:
    """The source of the 200,000-hour base, in one sentence."""
    return (
        "The 200,000-hour base is the one 30 CFR 50.1 sets for MSHA "
        f"injury incidence rates ({CFR_50_1_URL})."
    )


def _derived_descriptions(
    release: dict, measured: dict, join_report: dict, county_geoid_populated: int,
) -> dict:
    """Descriptions of the columns that this catalog derives. build() and
    the docs use the same text."""
    quarter = release["latest_quarter"]
    year = release["latest_full_year"]
    rows = measured["row_count"]
    n_bad_coord = release["state_mismatch"] + release["outside_state_polygons"]
    return {
        "commodity_group": (
            "Derived. coal / metal / nonmetal / stone_sand_gravel, "
            "from MSHA's own primary_canvass industry-group text."
        ),
        "county_geoid": (
            "Derived. US Census county GEOID from a point-in-polygon "
            "spatial join against TIGER/Line county polygons "
            f"(tools/lib/tiger_join.spatial_join; vintage "
            f"{join_report['tiger_vintage']}). "
            f"{join_report['matched']:,}/{join_report['points']:,} "
            "point(s) matched by the join itself; this catalog's "
            "state-plausibility check (see AGENTS.md) then nulls a "
            "further mismatch or out-of-polygon match, leaving "
            f"{county_geoid_populated:,}/{join_report['points']:,} "
            "point(s) with a populated county_geoid in this file. NULL "
            "where `geometry` is NULL."
        ),
        "state_geoid": (
            "Derived. US Census state GEOID, the first two characters "
            "of county_geoid. NULL where `geometry` is NULL."
        ),
        "latest_quarter_avg_employees": (
            "Derived. Average employee count summed across subunits for "
            f"{quarter}, the latest quarter in the whole of "
            "MinesProdQuarterly.txt. It is not the mine's own latest "
            "report. NULL where the mine has no row for that quarter: "
            f"{measured['n_points_quarter']:,} of {rows:,} rows hold a "
            "value. Copied from the employment_production table."
        ),
        "latest_year_coal_tons": (
            f"Derived. Coal tons summed across subunits for {year}, the "
            "calendar year before the latest year in MinesProdYearly.txt. "
            "NULL where the mine has no row with a coal value for that "
            f"year: {measured['n_points_coal']:,} of {rows:,} rows hold a "
            "value, and many of the values are 0 (see AGENTS.md). Copied "
            "from the employment_production table."
        ),
        "violation_rate_per_200k_hours": (
            "Derived. Violations per 200,000 hours worked over the "
            f"calendar years {release['trailing_start_year']} to "
            f"{release['violation_years'][1]}, copied from the safety "
            "table. NULL where the hours worked in those years are 0 or "
            f"absent: {measured['n_points_rate']:,} of {rows:,} rows hold "
            f"a value. {_rate_note()}"
        ),
        "geometry": (
            "Derived. Point (WKB, OGC:CRS84) built from the source's own "
            "latitude/longitude. NULL for a mine with no coordinate on "
            f"file ({release['no_coordinates']:,} this release), an "
            f"impossible coordinate ({release['out_of_range']:,}), or a "
            "coordinate this catalog's state cross-check found implausible "
            f"({n_bad_coord:,} land in a different "
            "state than MSHA reports or outside every US state polygon). "
            "Excluded from the PMTiles in every case."
        ),
        "bbox": (
            "Derived. GeoParquet 1.1 bounding-box covering column (xmin, "
            "ymin, xmax, ymax); for a point it repeats the coordinates."
        ),
    }


def _appended_notes(release: dict, measured: dict) -> dict:
    """Notes that this catalog adds after MSHA's own column description."""
    gas = ", ".join(f"{v} ({n:,})" for v, n in measured["gas_categories"])
    return {
        "mine_id": " Zero-padded to 7 characters (measured "
            f"{release['mine_id_padded']} row(s) needed it this release).",
        "fips_cnty_cd": " This is MSHA's county code. For a Census join "
            "use county_geoid, which comes from a spatial join. The last "
            "three digits of county_geoid equal this code on "
            f"{measured['n_fips_equal']:,} of the "
            f"{measured['n_fips_both']:,} rows that hold both.",
        "fips_cnty_nm": " This is MSHA's county name text. For a Census "
            "join use county_geoid, which comes from a spatial join.",
        "mine_gas_category_cd": " This catalog carries MSHA's codes with "
            f"no decode. Values in this release: {gas}. NULL on "
            f"{measured['n_gas_null']:,} rows. 30 CFR 57.22003 "
            f"({CFR_57_22003_URL}) defines the categories and "
            "subcategories.",
    }


def _table_columns(
    mines, definitions: dict, release: dict, measured: dict, join_report: dict,
    county_geoid_populated: int,
) -> list:
    """`table:columns` entries. Source-column descriptions are MSHA's own
    FIELD_DESCRIPTION text from Mines_Definition_File.txt (`definitions`).
    The derived columns use `_derived_descriptions`."""
    derived = _derived_descriptions(release, measured, join_report, county_geoid_populated)
    notes = _appended_notes(release, measured)
    cols = []
    for name in mines.columns:
        # build() drops the raw latitude and longitude before this call.
        if name in ("geometry", "bbox"):
            continue
        desc = definitions.get(name, "")
        if name in notes:
            desc = (desc + notes[name]).strip()
        if name in derived:
            desc = derived[name]
        dtype = str(mines[name].dtype)
        type_map = {
            "object": "string", "Int64": "int64", "int64": "int64",
            "float64": "float64", "datetime64[ns]": "date", "bool": "bool",
        }
        # These three are python datetime.date objects (dtype "object"), cast
        # that way so pyarrow writes a real date32[day] column -- the
        # generic "object" -> "string" mapping above would mislabel them.
        col_type = "date" if name in DATE_COLUMNS else type_map.get(dtype, "string")
        cols.append({
            "name": name, "type": col_type,
            "description": desc or f"MSHA's own {name} column.",
        })
    cols.append({"name": "geometry", "type": "geometry",
                 "description": derived["geometry"]})
    cols.append({"name": "bbox", "type": "struct", "description": derived["bbox"]})
    return cols


def _employment_production_description(release: dict) -> str:
    return (
        "One row per mine found in MinesProdQuarterly.txt or "
        "MinesProdYearly.txt: employee count, hours worked and coal "
        f"production for {release['latest_quarter']}, the latest quarter "
        "in the quarterly file, plus coal production for "
        f"{release['latest_full_year']}. Not a time series. Joins to the "
        "mine points on mine_id."
    )


def _safety_description(release: dict) -> str:
    return (
        "One row per mine found in MinesProdQuarterly.txt, Accidents.txt "
        "or Violations.txt: accident, fatality, injury and violation "
        "counts over the whole of each file, plus counts for the calendar "
        f"years {release['trailing_start_year']} to "
        f"{release['violation_years'][1]} and violations and injuries per "
        "200,000 hours worked in those years. A rate is NULL where those "
        "hours are 0 or absent. Joins to the mine points on mine_id."
    )


def _employment_production_columns(release: dict, measured: dict) -> list:
    """`table:columns` of the employment_production asset."""
    quarter = release["latest_quarter"]
    year = release["latest_full_year"]
    rows = measured["n_emp_rows"]
    return [
        {"name": "mine_id", "type": "string", "description":
            "MSHA's 7-character mine identifier. Unique in this table. "
            "Joins to the mine points and to the safety table."},
        {"name": "latest_quarter_avg_employees", "type": "float64", "description":
            f"Average employee count summed across subunits for {quarter}, "
            "the latest quarter in the whole of MinesProdQuarterly.txt. It "
            "is not the mine's own latest report. NULL where the mine has "
            f"no row for that quarter ({measured['n_emp_quarter_null']:,} "
            f"of {rows:,} rows)."},
        {"name": "latest_quarter_hours_worked", "type": "float64", "description":
            f"Hours worked summed across subunits for {quarter}. NULL on "
            "the same rows as latest_quarter_avg_employees."},
        {"name": "latest_quarter_coal_tons", "type": "float64", "description":
            f"Coal tons summed across subunits for {quarter}. NULL on the "
            "same rows as latest_quarter_avg_employees."},
        {"name": "latest_year_coal_tons", "type": "float64", "description":
            f"Coal tons summed across subunits for {year}, the calendar "
            "year before the latest year in MinesProdYearly.txt. NULL "
            "where the mine has no row with a coal value for that year. "
            f"{measured['n_emp_coal']:,} rows hold a value, and "
            f"{measured['n_emp_coal_zero']:,} of those values are 0."},
    ]


def _safety_columns(release: dict, measured: dict) -> list:
    """`table:columns` of the safety asset."""
    start = release["trailing_start_year"]
    acc0, acc1 = release["accident_years"]
    vio0, vio1 = release["violation_years"]
    rows = measured["n_safety_rows"]
    return [
        {"name": "mine_id", "type": "string", "description":
            "MSHA's 7-character mine identifier. Unique in this table. "
            "Joins to the mine points and to the employment_production "
            "table."},
        {"name": "hours_worked_trailing", "type": "float64", "description":
            f"Hours worked summed over the calendar years {start} to "
            f"{vio1} in MinesProdQuarterly.txt, through "
            f"{release['latest_quarter']}. The denominator of both rate "
            f"columns. 0 on {measured['n_hours_zero']:,} of {rows:,} rows "
            f"and NULL on {measured['n_hours_null']:,}, where the mine is "
            "not in the quarterly file."},
        {"name": "accidents_total", "type": "int64", "description":
            f"Count of rows in Accidents.txt for the mine ({acc0} to {acc1})."},
        {"name": "fatalities_total", "type": "int64", "description":
            "Count of Accidents.txt rows with DEGREE_INJURY_CD = '01'."},
        {"name": "injuries_total", "type": "int64", "description":
            "Sum of NO_INJURIES across the mine's Accidents.txt rows."},
        {"name": "accidents_trailing", "type": "int64", "description":
            f"Count of Accidents.txt rows with CAL_YR from {start} on."},
        {"name": "injuries_trailing", "type": "int64", "description":
            f"Sum of NO_INJURIES across Accidents.txt rows with CAL_YR from {start} on."},
        {"name": "violations_total", "type": "int64", "description":
            f"Count of rows in Violations.txt for the mine ({vio0} to {vio1})."},
        {"name": "violations_sig_sub_total", "type": "int64", "description":
            "Count of Violations.txt rows with SIG_SUB = 'Y'."},
        {"name": "violations_trailing", "type": "int64", "description":
            f"Count of Violations.txt rows with CAL_YR from {start} on."},
        {"name": "violation_rate_per_200k_hours", "type": "float64", "description":
            "violations_trailing * 200,000 / hours_worked_trailing. NULL "
            "where hours_worked_trailing is 0 or NULL "
            f"({measured['n_rate_null']:,} of {rows:,} rows). {_rate_note()}"},
        {"name": "injury_rate_per_200k_hours", "type": "float64", "description":
            "injuries_trailing * 200,000 / hours_worked_trailing. NULL on "
            "the same rows as violation_rate_per_200k_hours."},
    ]


def _style_entries(release: dict) -> list:
    """The style list that build() gives to write_collection."""
    return [
        {"file": "status.json", "title": "Status", "default": True,
         "description": (
             "Every mine with a point, categorical by MSHA's current mine "
             "status."
         )},
        {"file": "commodity.json", "title": "Commodity (active)",
         "default": False, "description": (
             "Active mines only, categorical by commodity group (coal, "
             "metal, nonmetal, stone/sand/gravel), derived from MSHA's "
             "own PRIMARY_CANVASS industry-group text."
         )},
        {"file": "employment.json", "title": "Employment", "default": False,
         "description": (
             f"Mines with a reported {release['latest_quarter']} employee "
             "count, circle radius scaled to that count."
         )},
        {"file": "coal-production.json", "title": "Coal production",
         "default": False, "description": (
             f"Mines with a {release['latest_full_year']} coal production "
             "value, circle radius scaled to the tons produced that year."
         )},
        {"file": "safety-rate.json", "title": "Safety (violation rate)",
         "default": False, "description": (
             "Mines with a computable rate: violations per 200,000 hours "
             f"worked over the calendar years {release['trailing_start_year']}"
             f" to {release['violation_years'][1]}, sequential ramp from "
             "measured quantile breaks."
         )},
    ]


def _description(measured: dict, release: dict) -> str:
    status_str = ", ".join(f"{c:,} {s}" for s, c in measured["status_counts"])
    commodity_str = ", ".join(
        f"{c:,} {s or 'with no commodity_group'}"
        for s, c in measured["commodity_counts"]
    )
    body = (
        f"Coal and metal/non-metal mines from the Mines data set of the US "
        f"Mine Safety and Health Administration (MSHA): "
        f"{measured['row_count']:,} mines ({status_str}), "
        f"as points with status, commodity, operator and type "
        f"({', '.join(measured['mine_types'])}). Active mines break down by "
        f"commodity group as {commodity_str}. Two related tables, joined on "
        f"mine_id: employment_production (one row per mine, figures for "
        f"{release['latest_quarter']} and {release['latest_full_year']}, "
        f"not a time series) and safety (one row per mine, rolled-up "
        f"accident and violation counts). Read "
        f"the [AGENTS.md](AGENTS.md) guide for join keys and coordinate "
        f"quirks."
    )
    return meta_lib.render_description(
        meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID), body,
    )


def _readme_body(measured: dict, coll: dict) -> str:
    release = coll["msha:release_facts"]
    row_count = measured["row_count"]
    n_no_geom = measured["n_no_geom"]
    bbox = measured["bbox"]
    status_rows = "\n".join(f"| {s} | {c:,} |" for s, c in measured["status_counts"])
    commodity_rows = "\n".join(
        f"| {s or 'NULL'} | {c:,} |" for s, c in measured["commodity_counts"]
    )
    emp_table = readme_lib.schema_table(
        coll["assets"]["employment_production"]["table:columns"]
    )
    safety_table = readme_lib.schema_table(coll["assets"]["safety"]["table:columns"])
    row_count_check = readme_lib.claim_check(
        "msha-row-count",
        f"SELECT count(*) AS n FROM read_parquet('{DATA_URL}') HAVING n != {row_count};",
    )
    quarter_null_check = readme_lib.claim_check(
        "msha-latest-quarter-null-count",
        f"SELECT count(*) AS n FROM read_parquet('{EMP_PROD_URL}') WHERE "
        f"latest_quarter_avg_employees IS NULL HAVING n != "
        f"{measured['n_emp_quarter_null']};",
    )
    return f"""
Coal and metal/non-metal mines from the Mines data set on the
[open-data page](https://arlweb.msha.gov/OpenGovernmentData/OGIMSHA.asp)
of the US Mine Safety and Health Administration
([MSHA](https://www.msha.gov/)). That page states: "The Mine dataset lists
all Coal and Metal/Non-Metal mines under MSHA's jurisdiction since
1/1/1970." This copy, read from MSHA on {coll['msha:extracted'][:10]}, holds
**{row_count:,} mines** as points with
status, commodity, operator, type ({', '.join(measured['mine_types'])})
and coordinates where MSHA reports a usable one. Two related tables join
on `mine_id`: `employment_production` and `safety`. Read the
[AGENTS.md](AGENTS.md) guide for join keys, the coordinate checks this
catalog applies, and tested queries.
{row_count_check}

## What a row is

One row per mine. The status is MSHA's own `current_mine_status` column:

| Status | Mines |
|---|---:|
{status_rows}

Active mines by `commodity_group`, which this catalog derives:

| Commodity | Active mines |
|---|---:|
{commodity_rows}

## Related tables

`employment_production` has one row per mine found in
MinesProdQuarterly.txt or MinesProdYearly.txt. It holds figures for
{release['latest_quarter']}, the latest quarter in the quarterly file,
and for {release['latest_full_year']}. It is not a time series, and a
`latest_quarter_*` value is NULL where the mine has no row for that
quarter.
{quarter_null_check}

{emp_table}

`safety` has one row per mine found in MinesProdQuarterly.txt,
Accidents.txt or Violations.txt. {measured['n_safety_no_events']:,} of
its {measured['n_safety_rows']:,} rows have no accident and no violation.

{safety_table}

## Coverage

{n_no_geom:,} mine(s) in this release have no usable point geometry: no
coordinate on file, an impossible coordinate, or a coordinate that this
catalog's state cross-check rejects (see AGENTS.md). They stay in the
GeoParquet with NULL geometry and are absent from the PMTiles. The spatial
extent measured from the data is
[{bbox[0]:.4f}, {bbox[1]:.4f}, {bbox[2]:.4f}, {bbox[3]:.4f}] (lon/lat).
{readme_lib.claim_check(
    "msha-no-geom-count",
    f"SELECT count(*) AS n FROM read_parquet('{DATA_URL}') "
    f"WHERE geometry IS NULL HAVING n != {n_no_geom};",
)}
{readme_lib.claim_check(
    "msha-no-impossible-coordinate",
    "SELECT mine_id, bbox.xmin AS lon, bbox.ymin AS lat FROM "
    f"read_parquet('{DATA_URL}') WHERE geometry IS NOT NULL AND "
    "(bbox.xmin < -180 OR bbox.xmax > 180 OR bbox.ymin < -90 "
    "OR bbox.ymax > 90) LIMIT 10;",
)}

## Quick Start

```sql
INSTALL spatial; LOAD spatial;
SELECT mine_id, current_mine_name, current_mine_status, commodity_group, state
FROM read_parquet('{DATA_URL}')
LIMIT 10;
```

## Active mines by commodity and state

```sql
SELECT state, commodity_group, count(*) AS mines
FROM read_parquet('{DATA_URL}')
WHERE current_mine_status = 'Active'
GROUP BY state, commodity_group
ORDER BY mines DESC
LIMIT 10;
```

## Suggested uses

{meta_lib.render_suggested_uses(meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID))}

Beyond those attested uses: mapping active mines by commodity near a
county; ranking mines by the safety table's violation or injury rate;
joining `county_geoid` to another county-GEOID-keyed collection in this
catalog, for example `economy/qcew_county`.

## Limitations

This catalog sets a coordinate to NULL where it fails a check (see
AGENTS.md for the counts), so a mine with NULL geometry is in the table
but not on the map. `fips_cnty_cd` and `fips_cnty_nm` are MSHA's own
county code and name: use `county_geoid`, which comes from a spatial
join, for a Census join. The `latest_quarter_*` columns hold one
quarter, {release['latest_quarter']}, and are NULL for a mine with no
row in it. This catalog does not verify the employment, production,
accident and violation figures that operators report to MSHA.
""".strip()


def _write_agents_md(measured: dict, coll: dict, con) -> None:
    release = coll["msha:release_facts"]
    join_report = coll["msha:tiger_join"]
    row_count = measured["row_count"]
    acc0, acc1 = release["accident_years"]
    vio0, vio1 = release["violation_years"]
    start = release["trailing_start_year"]

    top_coal = con.execute(
        "SELECT current_mine_name, state, latest_year_coal_tons FROM t "
        "WHERE latest_year_coal_tons IS NOT NULL "
        "ORDER BY latest_year_coal_tons DESC LIMIT 5"
    ).fetchall()
    top_coal_rows = "\n".join(
        f"| {n} | {s} | {t:,.0f} |" for n, s, t in top_coal
    )
    active_rows = "\n".join(
        f"| {c or 'NULL'} | {n:,} |" for c, n in measured["commodity_counts"]
    )
    gas = ", ".join(f"`{v}` ({n:,})" for v, n in measured["gas_categories"])
    tile_command = " ".join(
        ["tylertoo tiles msha_mines.parquet msha_mines.pmtiles",
         f"--layer-name {TILE_LAYER} --max-zoom auto:12",
         f'--name "{TILE_NAME}" --description "{TILE_DESCRIPTION}"',
         f'--attribution "{TILE_ATTRIBUTION}"',
         " ".join(tiles_lib.TILING_DEFAULTS["point"]["flags"])]
        + [f"--include-property {prop}" for prop in TILE_PROPERTIES]
    )
    key_check = readme_lib.claim_check(
        "msha-mine-id-unique",
        f"SELECT mine_id FROM read_parquet('{DATA_URL}') GROUP BY 1 "
        "HAVING count(*) > 1 LIMIT 5;",
    )
    related_key_check = readme_lib.claim_check(
        "msha-related-tables-join-to-points",
        f"SELECT mine_id FROM read_parquet('{EMP_PROD_URL}') WHERE mine_id "
        f"NOT IN (SELECT mine_id FROM read_parquet('{DATA_URL}')) UNION ALL "
        f"SELECT mine_id FROM read_parquet('{SAFETY_URL}') WHERE mine_id "
        f"NOT IN (SELECT mine_id FROM read_parquet('{DATA_URL}')) LIMIT 5;",
    )
    rate_null_check = readme_lib.claim_check(
        "msha-rate-null-where-no-hours",
        f"SELECT mine_id FROM read_parquet('{SAFETY_URL}') WHERE "
        "(coalesce(hours_worked_trailing, 0) > 0) != "
        "(violation_rate_per_200k_hours IS NOT NULL) LIMIT 5;",
    )
    fips_check = readme_lib.claim_check(
        "msha-fips-code-agreement",
        f"SELECT count(*) AS n FROM read_parquet('{DATA_URL}') WHERE "
        "right(county_geoid, 3) = lpad(fips_cnty_cd, 3, '0') "
        f"HAVING n != {measured['n_fips_equal']};",
    )

    text = f"""# Agent guide: MSHA mines

Points, one row per mine in MSHA's Mines data set, plus two related tables
joined on `mine_id`. GeoParquet 1.1, WKB point geometry in OGC:CRS84
(longitude, latitude) where usable, a `bbox` covering column, zstd.

Data: `{DATA_URL}`
Employment/production: `{EMP_PROD_URL}`
Safety: `{SAFETY_URL}`

## Keys

| Column | Use |
|---|---|
| `mine_id` | MSHA's 7-character mine identifier, text with leading zeros. Unique in each of the three files, and each `mine_id` in the two related tables is in the points file. EIA's coal production files, linked from https://www.eia.gov/coal/data.php under "Detailed data from the EIA-7A and the U.S. Mine Safety and Health Administration", carry the identifier in a numeric `MSHA ID` column: left-pad it to 7 characters before a join. This catalog does not mirror those files. |
| `county_geoid` | US Census county GEOID, derived by this catalog via `tools/lib/tiger_join.spatial_join` (point-in-polygon against TIGER/Line county polygons), **not** MSHA's own `fips_cnty_cd`/`fips_cnty_nm`. Joins to a county-GEOID-keyed collection in this catalog, for example `economy/qcew_county`. |
| `state_geoid` | US Census state GEOID, the first two characters of `county_geoid`. |
{key_check}
{related_key_check}

## Quirks a query will hit

- MSHA's coordinates need checks. In this release's Mines.txt,
  {release['no_coordinates']:,} of {row_count:,} mines have no coordinate
  and {release['out_of_range']:,} carry an impossible value
  (`|longitude| > 180` or `|latitude| > 90`). A further
  {release['state_mismatch']:,} have an in-range coordinate in a different
  US state than MSHA's `state` column reports, and
  {release['outside_state_polygons']:,} are outside each US state polygon.
  This catalog finds the last two classes with a spatial join of each
  in-range point to TIGER counties (`tiger_join.spatial_join`, vintage
  {join_report['tiger_vintage']}). Rows in all four classes stay in the
  table with `geometry`, `county_geoid` and `state_geoid` set NULL, and
  are absent from the PMTiles: {measured['n_no_geom']:,} mines in total.
  The published file does not carry MSHA's latitude and longitude columns.
- `fips_cnty_cd`/`fips_cnty_nm` are MSHA's own county code and name. The
  last three digits of `county_geoid` equal `fips_cnty_cd` on
  {measured['n_fips_equal']:,} of the {measured['n_fips_both']:,} rows
  that hold both, so use `county_geoid` for a Census join.
- The `latest_quarter_*` columns hold figures for one quarter,
  **{release['latest_quarter']}**, the latest quarter in the whole of
  MinesProdQuarterly.txt. They are not each mine's own latest report. A
  mine with no row for that quarter has NULL:
  {measured['n_emp_quarter_null']:,} of the {measured['n_emp_rows']:,}
  `employment_production` rows, and all but
  {measured['n_points_quarter']:,} of the {row_count:,} points.
- `latest_year_coal_tons` holds **{release['latest_full_year']}**, the
  calendar year before the latest year in MinesProdYearly.txt. A value is
  not proof of a coal mine: {measured['n_emp_coal_zero']:,} of the
  {measured['n_emp_coal']:,} values in `employment_production` are 0.
  Filter on `latest_year_coal_tons > 0` or `coal_metal_ind = 'C'`.
- `safety.violation_rate_per_200k_hours` and `injury_rate_per_200k_hours`
  are count x 200,000 / hours worked over the calendar years {start} to
  {vio1} (hours through {release['latest_quarter']}).
  [30 CFR 50.1]({CFR_50_1_URL}) sets the base for injury rates:
  "{CFR_50_1_QUOTE}" The violation rate applies the same base to
  violations and is this catalog's own measure. Both rates are NULL
  where the hours are 0 or absent
  ({measured['n_rate_null']:,} of {measured['n_safety_rows']:,} rows).
- `safety` is not a list of mines with an accident or a violation:
  {measured['n_safety_no_events']:,} of its rows have 0 in both
  `accidents_total` and `violations_total`.
- Accidents.txt covers {acc0}-{acc1} and Violations.txt covers
  {vio0}-{vio1} (`CAL_YR`). `accidents_total` and `violations_total`
  count from those years, not from the start of each mine. MSHA's page
  describes the Violations data set as "violations issued as a result of
  MSHA inspections conducted beginning on 1/1/2000", but the earliest
  `CAL_YR` in this release's file is {vio0}.
- `mine_gas_category_cd` holds MSHA's codes with no decode: {gas}, NULL on
  {measured['n_gas_null']:,} rows.
  [30 CFR 57.22003]({CFR_57_22003_URL}) defines the categories and
  subcategories.
- Geometry is OGC:CRS84, so coordinates are degrees. Use
  `ST_Distance_Sphere` for metres, after `SET geometry_always_xy = true;`
  as in the recipe below.
{rate_null_check}
{fips_check}

## Recipes (all run against this release's output)

Active mines by commodity group:

```sql
SELECT commodity_group, count(*) AS mines
FROM read_parquet('{DATA_URL}')
WHERE current_mine_status = 'Active'
GROUP BY 1 ORDER BY 2 DESC;
```

Result:

| Commodity | Active mines |
|---|---:|
{active_rows}

Top 5 coal producers, {release['latest_full_year']}:

```sql
SELECT current_mine_name, state, latest_year_coal_tons
FROM read_parquet('{DATA_URL}')
WHERE latest_year_coal_tons IS NOT NULL
ORDER BY latest_year_coal_tons DESC LIMIT 5;
```

Result:

| Mine | State | {release['latest_full_year']} tons |
|---|---|---:|
{top_coal_rows}

Join mine points to the safety table, highest violation rates first:

```sql
INSTALL spatial; LOAD spatial;
SELECT m.mine_id, m.current_mine_name, m.state, s.violation_rate_per_200k_hours
FROM read_parquet('{DATA_URL}') m
JOIN read_parquet('{SAFETY_URL}') s USING (mine_id)
WHERE s.violation_rate_per_200k_hours IS NOT NULL
ORDER BY s.violation_rate_per_200k_hours DESC
LIMIT 10;
```

Mines within 50 km of a point (DuckDB spatial, filtering on `bbox` first):

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT current_mine_name, commodity_group,
       round(ST_Distance_Sphere(geometry, ST_Point(-104.99, 39.74)) / 1000, 1) AS km
FROM read_parquet('{DATA_URL}')
WHERE bbox.xmin BETWEEN -106 AND -104 AND bbox.ymin BETWEEN 38.7 AND 40.7
  AND ST_Distance_Sphere(geometry, ST_Point(-104.99, 39.74)) < 50000
ORDER BY km;
```

## How this file was built

`tools/build_msha.py` downloads Mines.zip, MinesProdQuarterly.zip,
MinesProdYearly.zip, Accidents.zip and Violations.zip from MSHA's Open
Government Data page and decodes each as Windows-1252 pipe-delimited
text. It builds point geometry from the mines table's latitude and
longitude after the checks above, changes the sign of a positive
longitude outside Guam and the Northern Mariana Islands
({release['longitude_sign_fixed']:,} row(s) in this release), joins the
points to TIGER counties for `county_geoid` and `state_geoid`
(`tools/lib/tiger_join.spatial_join`), then runs
`gpio sort hilbert --add-bbox --geoparquet-version 1.1 --compression
zstd`. Tiling:

```
{tile_command}
```

## Related collections

- [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json):
  the source of `county_geoid`/`state_geoid`.
- [portolan-data issue 47](https://github.com/portolan-sdi/portolan-data/issues/47),
  "Dataset: Global-scale mining polygons (Maus v2)": mine-area polygons.
  This collection holds US point locations, not polygons.
"""
    (COLL_DIR / "AGENTS.md").write_text(text.strip() + "\n")


if __name__ == "__main__":
    import sys

    if "--docs-only" in sys.argv:
        docs()
    else:
        build()
