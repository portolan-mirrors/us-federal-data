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
- **Derived** (measured against the live October-vintage Mines.txt, 92,144
  rows): every non-blank LONGITUDE/LATITUDE value parses directly as a
  float (`try_cast` never failed); no value's magnitude or digit pattern
  matches a packed DDDMMSS encoding. The portolan-data#96 issue's "packed
  DMS coordinates" quirk was checked against this release and is **not
  present** — this builder still defends against a missing longitude minus
  sign (measured 0 affected rows this release: every non-blank longitude
  already carries one) by flipping the sign of any positive longitude
  outside Guam/the Northern Mariana Islands (the only two MSHA states in
  the Eastern hemisphere, and measured to have zero mines with coordinates
  in this release).
- **Derived** (measured): 63 rows carry an impossible value (|longitude| >
  180 or |latitude| > 90) — all 63 are the identical pair `(-180.999,
  90.9997)`/`(-180.998888, 90.999722)` in West Virginia, clearly a fixed
  "unknown location" sentinel rather than a real coordinate. A second,
  larger class of bad coordinates was found by cross-checking: this
  builder spatial-joins every in-range point to US Census TIGER counties
  (`lib.tiger_join.spatial_join`, which also derives `state_geoid`) and
  compares the resulting state to MINES.STATE, MSHA's own reported state.
  1,074 rows land in a *different* state than MSHA reports for that mine
  (for example a mine MSHA lists in Alabama whose coordinate lands in
  Florida or Kentucky), and 717 more land outside every US state polygon
  entirely (several hundred share the exact coordinate pair
  `(-95, 9.833333)`, which is open ocean off Central America, referenced
  from 16 different states' mines — another shared sentinel, not a real
  place). All 1,854 rows (63 + 1,074 + 717) keep their row in the table;
  their `geometry`/`county_geoid`/`state_geoid` are set NULL and they are
  excluded from the PMTiles, the same policy as a mine with no coordinate
  at all.
- **Attested** (Mines_Definition_File.txt for `MINES`, `MINE_ID`): "It is a
  unique primary key to join to the Inspections, Mine Address, Accidents,
  Annual Employ/Prod and Qrtly Employ/Prod tables" — every MINE_ID in every
  file checked here is already a 7-character zero-padded string; this
  builder still zero-pads defensively (measured 0 rows needed it) per the
  portolan-data#96 issue's explicit instruction.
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
    """Regenerate README.md with no network call and no data rebuild.

    Run: python3 tools/build_msha.py --docs-only
    """
    coll = json.loads((COLL_DIR / "collection.json").read_text())
    data_path = COLL_DIR / f"{COLLECTION_ID}.parquet"

    import duckdb
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    con.execute(f"CREATE VIEW t AS SELECT * FROM read_parquet('{data_path}')")
    status_counts = con.execute(
        "SELECT current_mine_status, count(*) FROM t GROUP BY 1 ORDER BY 2 DESC"
    ).fetchall()
    commodity_counts = con.execute(
        "SELECT commodity_group, count(*) FROM t "
        "WHERE current_mine_status = 'Active' GROUP BY 1 ORDER BY 2 DESC"
    ).fetchall()
    row_count = con.execute("SELECT count(*) FROM t").fetchone()[0]
    n_no_coords = con.execute("SELECT count(*) FROM t WHERE geometry IS NULL").fetchone()[0]
    bbox_row = con.execute(
        "SELECT min(ST_X(geometry)), min(ST_Y(geometry)), "
        "max(ST_X(geometry)), max(ST_Y(geometry)) FROM t WHERE geometry IS NOT NULL"
    ).fetchone()
    con.close()

    body = _readme_body(row_count, status_counts, commodity_counts, n_no_coords, bbox_row, coll)
    readme_lib.write_readme(SUB_CATALOG, COLLECTION_ID, body)
    log(COLLECTION_ID, "README.md regenerated (docs-only; no network, no rebuild)")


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
    n_bad_coord = int(bad_coord.sum())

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
    status_counts = con.execute(
        "SELECT current_mine_status, count(*) FROM t GROUP BY 1 ORDER BY 2 DESC"
    ).fetchall()
    commodity_counts = con.execute(
        "SELECT commodity_group, count(*) FROM t "
        "WHERE current_mine_status = 'Active' GROUP BY 1 ORDER BY 2 DESC"
    ).fetchall()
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
    include_props = [
        "mine_id", "current_mine_name", "coal_metal_ind", "current_mine_type",
        "current_mine_status", "commodity_group", "state", "county_geoid",
        "state_geoid", "no_employees", "current_operator_name",
        "latest_quarter_avg_employees", "latest_year_coal_tons",
        "violation_rate_per_200k_hours",
    ]
    tile_stats = tiles_lib.tylertoo(
        final_parquet, pmtiles_path,
        layer="mines", name="MSHA mines",
        description="US mines regulated by MSHA: active, intermittent and abandoned",
        attribution="MSHA Mine Data Retrieval System (public domain)",
        include=include_props,
    )
    log(COLLECTION_ID, f"tylertoo: {tile_stats}")

    styles_lib.write_style_files(
        COLL_DIR, _style_docs(pmtiles_path.name, rate_edges, latest_full_year),
    )

    import shutil
    shutil.copy2(final_parquet, COLL_DIR / final_parquet.name)
    data_path = COLL_DIR / final_parquet.name

    definitions = parse_definition_file(_definition_path("mines"))
    # tiger_join.spatial_join's own "matched" count (join_report["matched"])
    # is measured before this builder's state-plausibility check nulls a
    # further n_bad_coord rows (a county match whose state disagrees with
    # MSHA's own `state`, or no match at all) -- the shipped, post-nulling
    # count is measured directly off the final `mines` frame instead of
    # recomputed by subtraction, so it can never drift from what actually
    # got written.
    county_geoid_populated = int(mines["county_geoid"].notna().sum())
    columns = _table_columns(
        mines, definitions, n_bad_coord, facts, join_report, county_geoid_populated,
    )

    emp_key, emp_asset = stac_lib.data_asset(
        emp_prod_path,
        f"Employment and production, latest quarter ({quarter_label}) and "
        f"latest full year ({latest_full_year})",
        row_count=len(emp_prod), primary_geometry=None,
        key="employment_production",
        description=(
            "One row per mine with employment/production data on file: "
            f"latest reported quarter ({quarter_label}) employee count, "
            "hours worked and coal production, plus the latest full "
            f"calendar year's ({latest_full_year}) total coal production. "
            "Joins to the mine points on mine_id."
        ),
    )
    safety_key, safety_asset = stac_lib.data_asset(
        safety_path,
        "Accident and violation counts, rolled up per mine",
        row_count=len(safety), primary_geometry=None, key="safety",
        description=(
            "One row per mine with an accident or violation on file: "
            "all-time accident/fatality/injury and violation counts, plus "
            "trailing-3-calendar-year counts and a violations- and "
            "injuries-per-200,000-hours rate (OSHA's incidence-rate "
            "convention; NULL where trailing hours are 0 or unreported, "
            "never a divide-by-zero 0). Joins to the mine points on "
            "mine_id."
        ),
    )

    stac_lib.write_collection(
        sub_catalog=SUB_CATALOG,
        collection_id=COLLECTION_ID,
        title="MSHA mines",
        description=_description(row_count, status_counts, commodity_counts),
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
            "One row per mine MSHA regulates, every status, with point "
            "geometry in OGC:CRS84 where a usable coordinate exists. Query "
            "it in place over HTTP range requests with DuckDB; see "
            "AGENTS.md for tested recipes."
        ),
        pmtiles_path=pmtiles_path,
        pmtiles_title="MSHA mines, PMTiles (layer: mines)",
        pmtiles_description=(
            "Vector tiles of the mines that carry usable point geometry, "
            "with the attributes the styles use."
        ),
        thumbnail_description=(
            "Continental US preview rendered from the default Status "
            "style, one dot per mine colored by current mine status."
        ),
        styles=[
            {"file": "status.json", "title": "Status", "default": True,
             "description": (
                 "Every mine, categorical by current status (active, "
                 "intermittent, abandoned, abandoned and sealed, "
                 "temporarily idled, nonproducing, new mine). Abandoned "
                 "mines show the full extent of historic US mining "
                 "regions, not just today's active footprint."
             )},
            {"file": "commodity.json", "title": "Commodity (active)",
             "default": False, "description": (
                 "Active mines only, categorical by commodity group (coal, "
                 "metal, nonmetal, stone/sand/gravel), derived from MSHA's "
                 "own PRIMARY_CANVASS industry-group text."
             )},
            {"file": "employment.json", "title": "Employment", "default": False,
             "description": (
                 f"Mines with a reported {quarter_label} employee count, "
                 "circle radius scaled to that count."
             )},
            {"file": "coal-production.json", "title": "Coal production",
             "default": False, "description": (
                 f"Coal mines with reported {latest_full_year} production, "
                 "circle radius scaled to tons produced that year — the "
                 "Powder River Basin's giant surface mines dominate the "
                 "scale."
             )},
            {"file": "safety-rate.json", "title": "Safety (violation rate)",
             "default": False, "description": (
                 "Mines with a computable rate: violations per 200,000 "
                 "hours worked (OSHA's incidence-rate convention) over "
                 f"the trailing 3 calendar years ({trailing_start_year}-"
                 f"{acc_year_range[1]}), sequential ramp from measured "
                 "quantile breaks."
             )},
        ],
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
        },
        extra_assets={emp_key: emp_asset, safety_key: safety_asset},
    )

    thumb_lib.render_default_thumbnail(COLL_DIR, data_path, COLL_DIR / "thumbnail.png")

    body = _readme_body(
        row_count, status_counts, commodity_counts, n_no_geom, bbox_row,
        json.loads((COLL_DIR / "collection.json").read_text()),
    )
    readme_lib.write_readme(SUB_CATALOG, COLLECTION_ID, body)
    _write_agents_md(
        row_count, status_counts, n_no_geom, facts, join_report, n_mismatch,
        n_unmatched, quarter_label, latest_full_year, trailing_start_year,
        acc_year_range, vio_year_range, con,
    )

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
def _table_columns(
    mines, definitions: dict, n_bad_coord: int, facts: dict, join_report: dict,
    county_geoid_populated: int,
) -> list:
    """`table:columns` entries. Source-column descriptions are MSHA's own
    attested FIELD_DESCRIPTION text from Mines_Definition_File.txt
    (`definitions`); derived columns are hand-described and marked
    "Derived."."""
    derived_notes = {
        "mine_id": " Zero-padded to 7 characters (measured "
            f"{facts['mine_id_padded']} row(s) needed it this release).",
        "fips_cnty_cd": " This is MSHA's own county code, not a Census "
            "FIPS code string match target; use county_geoid instead "
            "(a measured spatial join, not this publisher field).",
        "fips_cnty_nm": " This is MSHA's own county name text, inconsistent "
            "across rows; use county_geoid instead (a measured spatial "
            "join, not this publisher field).",
    }
    cols = []
    for name in mines.columns:
        # Raw latitude/longitude are dropped before this function ever
        # sees `mines` (see the caller) -- they never reach the published
        # file, so there is no description to carry for them here.
        if name in ("geometry", "bbox"):
            continue
        desc = definitions.get(name, "")
        if name in derived_notes:
            desc = (desc + derived_notes[name]).strip()
        if name == "commodity_group":
            desc = (
                "Derived. coal / metal / nonmetal / stone_sand_gravel, "
                "from MSHA's own primary_canvass industry-group text."
            )
        if name == "county_geoid":
            desc = (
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
            )
        if name == "state_geoid":
            desc = (
                "Derived. US Census state GEOID, the first two characters "
                "of county_geoid. NULL where `geometry` is NULL."
            )
        if name == "latest_quarter_avg_employees":
            desc = (
                "Derived. Average employee count summed across subunits "
                "for this mine's most recently reported quarter in "
                "MinesProdQuarterly.txt. Duplicated from the "
                "employment_production related table so the default "
                "point styles can size by it directly. NULL where no "
                "quarter has been reported for this mine."
            )
        if name == "latest_year_coal_tons":
            desc = (
                "Derived. Total coal tons from MinesProdYearly.txt for "
                "this mine's latest full calendar year. Duplicated from "
                "the employment_production related table for the Coal "
                "production point style. NULL for a non-coal mine or one "
                "with no coal production reported that year."
            )
        if name == "violation_rate_per_200k_hours":
            desc = (
                "Derived. Violations per 200,000 hours worked (OSHA's "
                "incidence-rate convention) over the trailing 3 calendar "
                "years, from the safety related table. Duplicated here "
                "for the Safety point style. NULL where trailing hours "
                "worked are 0 or unreported, never a divide-by-zero 0."
            )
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
    cols.append({
        "name": "geometry", "type": "geometry",
        "description": (
            "Derived. Point (WKB, OGC:CRS84) built from the source's own "
            "latitude/longitude. NULL for a mine with no coordinate on "
            f"file ({facts['no_coordinates']:,} this release), an "
            f"impossible coordinate ({facts['out_of_range']:,}), or a "
            "coordinate this catalog's state cross-check found implausible "
            f"({n_bad_coord:,} land in a different "
            "state than MSHA reports or outside every US state polygon). "
            "Excluded from the PMTiles in every case."
        ),
    })
    cols.append({
        "name": "bbox", "type": "struct",
        "description": (
            "Derived. GeoParquet 1.1 bounding-box covering column (xmin, "
            "ymin, xmax, ymax); for a point it repeats the coordinates."
        ),
    })
    return cols


def _description(row_count: int, status_counts: list, commodity_counts: list) -> str:
    status_str = ", ".join(f"{c:,} {s}" for s, c in status_counts)
    commodity_str = ", ".join(
        f"{c:,} {s or 'with no commodity_group'}" for s, c in commodity_counts
    )
    body = (
        f"Every mine the US Mine Safety and Health Administration (MSHA) "
        f"regulates, active and historical: {row_count:,} mines ({status_str}), "
        f"as points with status, commodity, operator and type (surface, "
        f"underground or facility). Active mines break down by commodity "
        f"group as {commodity_str}. Two related tables, joined on mine_id: "
        f"employment_production (one row per mine, latest reported quarter "
        f"and latest full calendar year, not a time series) and safety "
        f"(one row per mine, rolled-up accident and violation counts). Read "
        f"the [AGENTS.md](AGENTS.md) guide for join keys and coordinate "
        f"quirks."
    )
    return meta_lib.render_description(
        meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID), body,
    )


def _readme_body(
    row_count: int, status_counts: list, commodity_counts: list,
    n_no_geom: int, bbox: tuple, coll: dict,
) -> str:
    status_rows = "\n".join(f"| {s} | {c:,} |" for s, c in status_counts)
    commodity_rows = "\n".join(f"| {s} | {c:,} |" for s, c in commodity_counts)
    return f"""
Every mine the US Mine Safety and Health Administration
([MSHA](https://www.msha.gov/)) regulates, from its
[Mine Data Retrieval System open-data page](https://arlweb.msha.gov/OpenGovernmentData/OGIMSHA.asp):
**{row_count:,} mines**, active and historical, as points with status,
commodity, operator, type (surface, underground or facility) and
coordinates where MSHA reports one. Two related tables, joined on
`mine_id` and schema'd below: `employment_production` (one row per mine,
latest reported quarter and latest full calendar year — not a time
series) and `safety` (one row per mine, rolled-up accident and violation
counts). Read the [AGENTS.md](AGENTS.md) guide for join keys, the
coordinate-plausibility checks this catalog applies, and tested queries.

## What a row is

One row per mine, with `status` taken directly from MSHA's own
`current_mine_status` column (not derived — `commodity_group` below is
this catalog's own derived field):

| Status | Mines |
|---|---:|
{status_rows}

Active mines by derived `commodity_group`:

| Commodity | Active mines |
|---|---:|
{commodity_rows}

## Related tables

`employment_production`, one row per mine with employment/production data
on file (the latest reported quarter and the latest full calendar year
only, not a time series):

| Column | Type | Description |
|---|---|---|
| `mine_id` | string | MSHA's own 7-character mine identifier. Joins to the mine points and to `safety`. |
| `latest_quarter_avg_employees` | float64 | Average employee count summed across subunits for this mine's most recently reported quarter (MinesProdQuarterly.txt). NULL if no quarter has been reported for this mine. |
| `latest_quarter_hours_worked` | float64 | Hours worked summed across subunits for that same latest reported quarter. |
| `latest_quarter_coal_tons` | float64 | Coal tons produced, summed across subunits, for that same latest reported quarter. |
| `latest_year_coal_tons` | float64 | Total coal tons from MinesProdYearly.txt for this mine's latest full calendar year (the prior calendar year, measured to have a complete set of quarterly reports behind it). NULL for a non-coal mine or one with no coal production reported that year. |

`safety`, one row per mine with an accident or violation on file (rolled-up
totals, not a time series):

| Column | Type | Description |
|---|---|---|
| `mine_id` | string | MSHA's own 7-character mine identifier. Joins to the mine points and to `employment_production`. |
| `hours_worked_trailing` | float64 | Hours worked summed over the trailing 3 calendar years (MinesProdQuarterly.txt); the denominator for both rate columns below. |
| `accidents_total` | int64 | All-time accident/injury/illness report count since Accidents.txt's own start year (see AGENTS.md). |
| `fatalities_total` | int64 | All-time count of accidents MSHA coded as a fatality (DEGREE_INJURY_CD='01'). |
| `injuries_total` | int64 | All-time sum of reported injury counts across every accident report. |
| `accidents_trailing` | int64 | Accident report count over the trailing 3 calendar years. |
| `injuries_trailing` | int64 | Injury count over the trailing 3 calendar years. |
| `violations_total` | int64 | All-time citation/order count since Violations.txt's own start year (see AGENTS.md for why that differs from MSHA's own stated start year). |
| `violations_sig_sub_total` | int64 | All-time count of violations MSHA flagged "significant and substantial" (SIG_SUB='Y'). |
| `violations_trailing` | int64 | Violation count over the trailing 3 calendar years. |
| `violation_rate_per_200k_hours` | float64 | violations_trailing * 200,000 / hours_worked_trailing (OSHA's incidence-rate convention). NULL where hours_worked_trailing is 0 or unreported, never a divide-by-zero 0. |
| `injury_rate_per_200k_hours` | float64 | injuries_trailing * 200,000 / hours_worked_trailing (same convention). NULL under the same condition. |

## Coverage

{n_no_geom:,} mine(s) in this release have no usable point geometry (no
coordinate on file, an impossible coordinate, or one this catalog's own
state cross-check found implausible — see AGENTS.md); all stay in the
GeoParquet with NULL geometry, excluded from the PMTiles. The spatial
extent measured from the data is
[{bbox[0]:.4f}, {bbox[1]:.4f}, {bbox[2]:.4f}, {bbox[3]:.4f}] (lon/lat).
{readme_lib.claim_check(
    "msha-no-geom-count",
    "SELECT count(*) AS n FROM read_parquet("
    "'https://data.source.coop/portolan-mirrors/us-federal-data/energy/"
    f"msha_mines/msha_mines.parquet') WHERE geometry IS NULL HAVING n != {n_no_geom};",
)}
{readme_lib.claim_check(
    "msha-no-impossible-coordinate",
    "SELECT mine_id, ST_X(geometry) AS lon, ST_Y(geometry) AS lat FROM "
    "read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/"
    "energy/msha_mines/msha_mines.parquet') WHERE geometry IS NOT NULL AND "
    "(ST_X(geometry) < -180 OR ST_X(geometry) > 180 OR ST_Y(geometry) < -90 "
    "OR ST_Y(geometry) > 90) LIMIT 10;",
)}

## Quick Start

```sql
INSTALL spatial; LOAD spatial;
SELECT mine_id, current_mine_name, current_mine_status, commodity_group, state
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/msha_mines/msha_mines.parquet')
LIMIT 10;
```

## Active mines by commodity and state

```sql
SELECT state, commodity_group, count(*) AS mines
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/msha_mines/msha_mines.parquet')
WHERE current_mine_status = 'Active'
GROUP BY state, commodity_group
ORDER BY mines DESC
LIMIT 10;
```

## Suggested uses

{meta_lib.render_suggested_uses(meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID))}

Beyond those attested uses: mapping active mines by commodity near a
county or watershed; joining the safety table's violation/injury rates to
identify high-risk operations; joining `county_geoid` to other
GEOID-keyed collections in this catalog (for example `economy/qcew_county`'s
mining-sector county employment) for a local economic-impact picture.

## Limitations

MSHA's own coordinates carry real errors (see AGENTS.md for the measured
counts this catalog nulls out rather than mapping); a mine with NULL
geometry is still a real regulated mine, just one this catalog cannot
place on a map this release. `fips_cnty_cd`/`fips_cnty_nm` are MSHA's own,
inconsistent county text — use `county_geoid` (measured by spatial join)
for any Census-anchored join. Employment, production, accident and
violation figures reflect what has been reported to MSHA as of this
extraction and are not re-verified by this catalog.
""".strip()


def _write_agents_md(
    row_count: int, status_counts: list, n_no_geom: int, facts: dict,
    join_report: dict, n_mismatch: int, n_unmatched: int, quarter_label: str,
    latest_full_year: int, trailing_start_year: int, acc_year_range: tuple,
    vio_year_range: tuple, con,
) -> None:
    data_url = (
        "https://data.source.coop/portolan-mirrors/us-federal-data/"
        "energy/msha_mines/msha_mines.parquet"
    )
    emp_prod_url = data_url.replace(
        "msha_mines.parquet", "msha_mines_employment_production.parquet",
    )
    safety_url = data_url.replace("msha_mines.parquet", "msha_mines_safety.parquet")

    top_coal = con.execute(
        "SELECT current_mine_name, state, latest_year_coal_tons FROM t "
        "WHERE latest_year_coal_tons IS NOT NULL "
        "ORDER BY latest_year_coal_tons DESC LIMIT 5"
    ).fetchall()
    top_coal_rows = "\n".join(
        f"| {n} | {s} | {t:,.0f} |" for n, s, t in top_coal
    )
    active_by_commodity = con.execute(
        "SELECT commodity_group, count(*) FROM t WHERE current_mine_status='Active' "
        "GROUP BY 1 ORDER BY 2 DESC"
    ).fetchall()
    active_rows = "\n".join(f"| {c} | {n:,} |" for c, n in active_by_commodity)

    text = f"""# Agent guide: MSHA mines

Points, one row per mine MSHA regulates ({row_count:,} rows), plus two
related tables joined on `mine_id`. GeoParquet 1.1, WKB point geometry in
OGC:CRS84 (longitude, latitude) where usable, a `bbox` covering column,
Hilbert-sorted, zstd. Public domain.

Data: `{data_url}`
Employment/production: `{emp_prod_url}`
Safety: `{safety_url}`

## Keys

| Column | Use |
|---|---|
| `mine_id` | MSHA's own 7-character mine identifier, zero-padded. Joins the three files in this collection to each other, and to EIA's coal-production-by-mine file (`coalpublic<year>.xlsx` at https://www.eia.gov/coal/data.php, EIA's own label: "Detailed data from the EIA-7A and the U.S. Mine Safety and Health Administration"). |
| `county_geoid` | US Census county GEOID, derived by this catalog via `tools/lib/tiger_join.spatial_join` (point-in-polygon against TIGER/Line county polygons), **not** MSHA's own `fips_cnty_cd`/`fips_cnty_nm`. Joins to any county-GEOID-keyed collection in this catalog, for example `economy/qcew_county`. |
| `state_geoid` | US Census state GEOID, the first two characters of `county_geoid`. |

## Quirks a query will hit

- MSHA's own coordinates are not clean. Measured against this release's
  Mines.txt ({facts['no_coordinates']:,} of {row_count:,} mines have no
  coordinate at all): {facts['out_of_range']:,} row(s) carry an impossible
  value (`|longitude| > 180` or `|latitude| > 90`) — all of them the
  identical sentinel pair `(-180.999, 90.9997)`/`(-180.998888,
  90.999722)` in West Virginia. A further {n_mismatch:,} row(s) have an
  in-range coordinate that lands in a *different* US state than MSHA's
  own `state` column reports for that mine, and {n_unmatched:,} more land
  outside every US state polygon entirely (several hundred share the
  identical pair `(-95, 9.833333)`, which is open ocean off Central
  America, referenced from 16 different states' mines — another shared
  sentinel). This catalog finds both classes by spatial-joining every
  in-range point to TIGER counties
  (`tiger_join.spatial_join`, vintage {join_report['tiger_vintage']}) and
  comparing the resulting state to MSHA's own `state` column; every row in
  all three classes keeps its row in the table with `geometry`,
  `county_geoid` and `state_geoid` set NULL, and is absent from the
  PMTiles. {n_no_geom:,} mines total have no usable geometry this release.
- The portolan-data#96 issue's "packed DMS coordinates" quirk was checked
  against this release's Mines.txt and is **not present**: every non-blank
  longitude/latitude parses directly as a decimal float, matching
  Mines_Definition_File.txt's own documented "XXX.XXXXXX (3.6)" format. A
  missing longitude minus sign was also checked and found in 0 rows this
  release (every non-blank longitude outside Guam/the Northern Mariana
  Islands already carries one); this builder still defends against both
  for a future release.
- `fips_cnty_cd`/`fips_cnty_nm` are MSHA's own county code/name text, not
  a Census FIPS join target — use `county_geoid` instead.
- MinesProdYearly.txt's live column header does **not** match its own
  `MineSProdYearly_Definition_File.txt` (it ships `CALENDAR_YR`,
  `ANNUAL_HRS`, `ANNUAL_COAL_PROD`, `AVG_ANNUAL_EMPL` where the
  definition file documents `CAL_YR`, `ANNUAL_HOURS`,
  `ANNUAL_COAL_PRODUCTION`, `AVG_EMPLOYEE_CNT`). Not relevant once you are
  reading this catalog's own published columns, but relevant if you go
  back to MSHA's own files directly.
- `employment_production.latest_quarter_*` reflects MSHA's most recently
  reported quarter, **{quarter_label}** — read as "most recent reported",
  not "most recent complete": MSHA accepts late reports, so an even more
  recent quarter may still be filling in on MSHA's own site.
  `latest_year_coal_tons` uses the last calendar year measured to have a
  full set of quarterly reports behind it, **{latest_full_year}**.
- `safety.violation_rate_per_200k_hours` and `injury_rate_per_200k_hours`
  use OSHA's own incidence-rate convention (count x 200,000 / hours
  worked, where 200,000 is 100 full-time employees at 2,000 hours/year),
  over the trailing 3 calendar years ({trailing_start_year}-
  {acc_year_range[1]}, the last partial). Both are NULL, never 0, where
  trailing hours worked are 0 or unreported — a mine with NULL hours is
  not provably "safe", it is unmeasurable.
- Accidents.txt covers {acc_year_range[0]}-{acc_year_range[1]};
  Violations.txt covers {vio_year_range[0]}-{vio_year_range[1]}. Neither
  reaches as far back as every mine's own history, so `accidents_total`/
  `violations_total` in the safety table are "since the respective file's
  own start year", not "since the mine opened".
- MSHA's own OGIMSHA.asp page describes the Violations data set as
  "violations issued as a result of MSHA inspections conducted beginning
  on 1/1/2000" -- this builder follows that wording in
  `.portolan/metadata.yaml`. The live file measures differently: the
  earliest `CAL_YR` in this release's Violations.txt is
  {vio_year_range[0]}, not 2000. This builder uses the file's own measured
  range for `violations_total`/`vio_year_range` above (what the data
  actually contains); the source page's claim is recorded here, not used
  for a stamp.
- Every file here is Windows-1252 encoded (not UTF-8) with a quote-only-
  if-non-empty, no-escaping pipe format; several free-text columns carry
  a literal unescaped `"`. This catalog's own published GeoParquet/Parquet
  files are plain UTF-8 — this only matters if you go back to MSHA's raw
  files directly (see `tools/build_msha.py`'s module docstring).

## Recipes (all run against this release's output)

Active mines by commodity group:

```sql
SELECT commodity_group, count(*) AS mines
FROM read_parquet('{data_url}')
WHERE current_mine_status = 'Active'
GROUP BY 1 ORDER BY 2 DESC;
```

Result:

| Commodity | Active mines |
|---|---:|
{active_rows}

Top 5 coal producers, {latest_full_year}:

```sql
SELECT current_mine_name, state, latest_year_coal_tons
FROM read_parquet('{data_url}')
WHERE latest_year_coal_tons IS NOT NULL
ORDER BY latest_year_coal_tons DESC LIMIT 5;
```

Result:

| Mine | State | {latest_full_year} tons |
|---|---|---:|
{top_coal_rows}

Join mine points to the safety table for a violation-rate map:

```sql
INSTALL spatial; LOAD spatial;
SELECT m.mine_id, m.current_mine_name, m.state, s.violation_rate_per_200k_hours
FROM read_parquet('{data_url}') m
JOIN read_parquet('{safety_url}') s USING (mine_id)
WHERE s.violation_rate_per_200k_hours IS NOT NULL
ORDER BY s.violation_rate_per_200k_hours DESC
LIMIT 10;
```

Mines within 50 km of a point (DuckDB spatial, filtering on `bbox` first):

```sql
INSTALL spatial; LOAD spatial;
SELECT current_mine_name, commodity_group,
       round(ST_Distance_Sphere(ST_FlipCoordinates(geometry), ST_Point(39.74, -104.99)) / 1000, 1) AS km
FROM read_parquet('{data_url}')
WHERE bbox.xmin BETWEEN -106 AND -104 AND bbox.ymin BETWEEN 38.7 AND 40.7
  AND ST_Distance_Sphere(ST_FlipCoordinates(geometry), ST_Point(39.74, -104.99)) < 50000
ORDER BY km;
```

## How this file was built

`tools/build_msha.py` downloads Mines.zip, MinesProdQuarterly.zip,
MinesProdYearly.zip, Accidents.zip and Violations.zip from MSHA's Open
Government Data page, decodes each (cp1252, quote-only-if-non-empty, no
escaping — see the module docstring), builds point geometry from the
mines table's own latitude/longitude after the sign-fix and plausibility
checks above, spatial-joins to TIGER counties for `county_geoid`/
`state_geoid` (`tools/lib/tiger_join.spatial_join`), then runs
`gpio sort hilbert --add-bbox --geoparquet-version 1.1 --compression
zstd`. Tiling:

```
tylertoo tiles msha_mines.parquet msha_mines.pmtiles --layer-name mines --max-zoom auto:12 --name "MSHA mines" --description "US mines regulated by MSHA: active, intermittent and abandoned" --attribution "MSHA Mine Data Retrieval System (public domain)" --no-density-drop --point-thinning 1 --include-property mine_id --include-property current_mine_name --include-property coal_metal_ind --include-property current_mine_type --include-property current_mine_status --include-property commodity_group --include-property state --include-property county_geoid --include-property state_geoid --include-property no_employees --include-property current_operator_name --include-property latest_quarter_avg_employees --include-property latest_year_coal_tons --include-property violation_rate_per_200k_hours
```

## Related collections

- Planned, not yet built in this catalog: EIA's coal-production-by-mine
  file (joins on `mine_id`).
- [Global-scale mining polygons (Maus v2)](https://github.com/portolan-sdi/portolan-data/issues/47):
  a proposed registry entry for worldwide mine-area polygons; this
  collection is US point locations by regulatory status, not polygons.
- [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json):
  the source of `county_geoid`/`state_geoid`.
"""
    (COLL_DIR / "AGENTS.md").write_text(text.strip() + "\n")


if __name__ == "__main__":
    import sys

    if "--docs-only" in sys.argv:
        docs()
    else:
        build()
