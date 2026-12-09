#!/usr/bin/env python3
"""Builder for transport/faa_airports.

FAA publishes two annual statistics series as Excel workbooks with no
coordinates: calendar-year passenger boardings (enplanements) and
all-cargo landed weight. Each row has an FAA Location Identifier
("Locid"). Source page:
https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats/passenger

Locations come from the BTS National Transportation Atlas Database
(NTAD) "Aviation Facilities" feature service. Its `ARPT_ID` field holds
the FAA Location Identifier. This builder does not read the FAA NASR
subscription files. The service description says that BTS updates the
layer from FAA data each 28 days.

Facts that this builder relies on, each with its source:

- FAA source page, read 2026-12-08. "S/L = Service Level - These are
  Airport Categories (P = Primary, CS = Commercial Service, GA = General
  Aviation)." "Hub = Hub Size and applies to Commercial Service Airport
  Categories (L = Large, M = Medium, S = Small, N = Nonhub Primary, and
  None = All airports but Primary) based on total CY enplanements."
- Measured from the workbooks. The all-cargo workbook writes `-` in the
  Hub cell of an airport with no hub class. The all-enplanements
  workbook writes `None`. `normalize_hub` changes each value to NULL.
- Measured. The column order is not the same in all workbooks. The
  CY2021 all-cargo workbook has City before Airport Name. The later
  all-cargo workbooks have the opposite order. `_read_side` finds each
  column by its header text.
- Measured. A summary row has no value in the `RO` column or no value in
  the `Locid` column. A data row has the two values. A data row can have
  `Rank` 9999, which FAA uses for an airport with a zero value in the
  current year. `_read_side` keeps a row only when the two values are
  present.
- Years. This builder reads one pair of workbooks for each year from
  `FIRST_WORKBOOK_YEAR` to the current year. It takes the year before
  `FIRST_WORKBOOK_YEAR` from the prior-year columns of the first pair.
  A workbook has one `S/L` column and one `Hub` column. Thus the rows of
  that earlier year have the service level and the hub class of the
  workbook year. `year_sources` states this mapping. The build and the
  documentation use it.
- The FAA previous-years page links workbooks for earlier years. On
  2026-12-08 it linked `cy20-all-enplanements.xlsx` and
  `cy20-cargo-airports.xlsx`, and each answered HTTP 200. This builder
  does not read them. The CY2020 all-cargo workbook has the header
  `FAA Region` where the later workbooks have `RO`. `_read_side` does
  not accept that header.
- `CODE_LISTS` holds the code definitions of the NTAD Aviation
  Facilities data dictionary (https://doi.org/10.21949/1529011, read
  2026-12-08).

`probe()` reads the "Current Subscription effective" date on the FAA
NASR subscription page. It compares that date with
`faa_airports:nasr_cycle` in collection.json.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import pandas as pd

from lib import metadata as meta_lib
from lib import readme as readme_lib
from lib import stac as stac_lib
from lib import styles as styles_lib
from lib import tiger_join as tiger_lib
from lib import tiles as tiles_lib
from lib.fedcommon import HOST_PROVIDER, REPO, STAGING, log, now_iso

SUB_CATALOG = "transport"
COLLECTION_ID = "faa_airports"

PAGE_URL = "https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats/passenger"
PREVIOUS_YEARS_URL = f"{PAGE_URL}/previous_years"
CATEGORIES_URL = "https://www.faa.gov/airports/planning_capacity/categories"
NTAD_PAGE_URL = "https://geodata.bts.gov/datasets/usdot::aviation-facilities"
DATA_DICTIONARY_URL = "https://doi.org/10.21949/1529011"
DATASET_ISSUE_URL = "https://github.com/portolan-sdi/portolan-data/issues/97"
BUILDER_URL = f"{REPO}/blob/main/tools/build_faa_nasr.py"
NASR_PAGE_URL = (
    "https://www.faa.gov/air_traffic/flight_info/aeronav/aero_data/NASR_Subscription/"
)
NTAD_SERVICE = (
    "https://services.arcgis.com/xOi1kZaI0eWDREZv/ArcGIS/rest/services/"
    "NTAD_Aviation_Facilities/FeatureServer/0"
)
USER_AGENT = (
    "portolan-mirrors-us-federal-data "
    "(+https://github.com/portolan-mirrors/us-federal-data)"
)

STAGE = STAGING / "faa_airports"
COLL_DIR = stac_lib.CATALOG / SUB_CATALOG / COLLECTION_ID

# The first year for which this builder reads a pair of workbooks.
FIRST_WORKBOOK_YEAR = 2021

# FAA Airport Categories page: a Primary airport has "more than 10,000
# annual enplanements".
PRIMARY_MIN_ENPLANEMENTS = 10_000

# Code definitions from the NTAD Aviation Facilities data dictionary
# (DATA_DICTIONARY_URL, columns EDOMV and EDOMVD, read 2026-12-08).
CODE_LISTS = {
    "site_type_code": {
        "A": "Airport Facility",
        "B": "Balloon Launch and Landing Facility",
        "C": "Facility for sea plane operations",
        "G": "Facility for glider operations",
        "H": "Facility for helicopter operations",
        "U": "Facility for ultralight operations",
    },
    "ownership_type_code": {
        "CG": "Coast Guard owned",
        "MA": "Air Force owned",
        "MN": "Navy owned",
        "MR": "Army owned",
        "PR": "Privately owned",
        "PU": "Publicly owned",
    },
    "facility_use_code": {"PU": "Open to the public", "PR": "Private"},
    "arpt_status": {
        "CI": "Closed indefinitely",
        "CP": "Closed permanently",
        "O": "Operational",
    },
    "far_139_carrier_ser_code": {
        "S": "Airports receiving scheduled Air Carrier Service from "
             "carriers certified by the Civil Aeronautics Board.",
        "U": "Airports not receiving scheduled service.",
    },
}
# Two sentences of the data dictionary definition of FAR_139_TYPE_CODE.
FAR_139_FORMAT = (
    "Format is the class code ('I', 'II', 'III', or 'IV') followed by a "
    "one character code A, B, C, D, E, or L."
)
FAR_139_BLANK = "Blank indicates the Facility is not certificated."

PMTILES_DESCRIPTION = (
    "Vector tiles of the same airports for web maps. A row with a NULL "
    "geometry is not in the tiles."
)
THUMBNAIL_DESCRIPTION = (
    "Preview of the contiguous United States in the default Passengers "
    "style."
)

HUB_ORDER = ["L", "M", "S", "N", None]
# State codes outside the 48 contiguous states and DC. The documentation
# names the ones that the data holds.
NON_CONTIGUOUS = ["AK", "HI", "PR", "VI", "GU", "AS", "MP"]

COLUMN_ORDER = [
    "locid", "icao_id", "airport_name", "city", "state", "county_name",
    "region_code", "service_level", "hub_class",
    "enplanements", "enplanements_prior_year", "enplanements_pct_change",
    "cargo_landed_weight_lbs", "cargo_landed_weight_prior_lbs",
    "cargo_pct_change", "is_cargo_airport",
    "site_type_code", "ownership_type_code", "facility_use_code",
    "elevation_ft", "far_139_type_code", "far_139_carrier_ser_code",
    "activation_date", "arpt_status", "nasr_eff_date",
    "county_geoid", "state_geoid",
]

NTAD_FIELDS = [
    "ARPT_ID", "ICAO_ID", "SITE_TYPE_CODE", "COUNTY_NAME", "ARPT_NAME",
    "OWNERSHIP_TYPE_CODE", "FACILITY_USE_CODE", "ELEV", "FAR_139_TYPE_CODE",
    "FAR_139_CARRIER_SER_CODE", "EFF_DATE", "ACTIVATION_DATE", "ARPT_STATUS",
]


# --- Fetching ---------------------------------------------------------
def _fetch(url: str) -> bytes:
    req = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(req, timeout=120) as resp:  # noqa: S310 - fixed https FAA/BTS URLs
        return resp.read()


def _fetch_json(url: str) -> dict:
    return json.loads(_fetch(url).decode("utf-8"))


def _abs(href: str) -> str:
    return href if href.startswith("http") else f"https://www.faa.gov{href}"


def download(url: str, dest: Path) -> Path:
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    part.write_bytes(_fetch(url))
    part.rename(dest)
    return dest


def current_release() -> tuple[int, str, str]:
    """(current CY, all-enplanements xlsx url, all-cargo xlsx url).

    Reads the live FAA page's own "CY <year> ..." table captions, so a
    year rollover (the page moving this year's data to `previous_years`
    and replacing it with the next) is picked up with no code change.
    """
    html = _fetch(PAGE_URL).decode("utf-8", errors="replace")
    y_cargo = re.search(r"CY (\d{4}) All-Cargo Airports by Landed Weight", html)
    y_pass = re.search(r"CY (\d{4}) Passenger Boarding Data", html)
    if not (y_cargo and y_pass) or y_cargo.group(1) != y_pass.group(1):
        raise SystemExit(
            f"could not determine a single current CY from {PAGE_URL} "
            f"(cargo caption year={y_cargo and y_cargo.group(1)!r}, "
            f"passenger caption year={y_pass and y_pass.group(1)!r})"
        )
    year = int(y_cargo.group(1))
    cargo_m = re.search(r'href="([^"]*all-cargo-airports\.xlsx)"', html, re.I)
    enplan_m = re.search(r'href="([^"]*all-enplanements\.xlsx)"', html, re.I)
    if not (cargo_m and enplan_m):
        raise SystemExit(f"could not find current-year xlsx link(s) on {PAGE_URL}")
    return year, _abs(enplan_m.group(1)), _abs(cargo_m.group(1))


def workbook_years(current_year: int) -> list[int]:
    """The years for which this builder reads a pair of workbooks."""
    return list(range(FIRST_WORKBOOK_YEAR, current_year + 1))


def workbook_pages(year: int, current_year: int | None) -> tuple[str, str]:
    """(all-enplanements page, all-cargo page) that link the workbooks of
    `year`. The current year is on the main page. Each earlier year has
    two landing pages."""
    if year == current_year:
        return PAGE_URL, PAGE_URL
    yy = f"{year % 100:02d}"
    return (
        f"{PAGE_URL}/cy{yy}_all_enplanements",
        f"{PAGE_URL}/cy{yy}_cargo_airports",
    )


def year_sources(years: list[int], current_year: int) -> list[dict]:
    """The workbook year and the column side that supply each year.

    A year with its own workbooks uses their current-year columns. The
    year before the first workbook year uses the prior-year columns of
    the first workbooks. No other year is possible.
    """
    own = workbook_years(current_year)
    out = []
    for year in sorted(years):
        if year in own:
            out.append({"year": year, "workbook_year": year, "column": "current"})
        elif year == own[0] - 1:
            out.append({"year": year, "workbook_year": own[0], "column": "prior"})
        else:
            raise SystemExit(
                f"year {year} has no source: workbooks cover {own[0]}-{own[-1]}"
            )
    return out


def discover_node_files(year: int) -> tuple[str, str]:
    """(all-enplanements xlsx url, all-cargo xlsx url) for a past CY,
    scraped from FAA's own per-year landing pages, each of which carries
    exactly one xlsx link.
    """
    enplan_node, cargo_node = workbook_pages(year, None)
    enplan_html = _fetch(enplan_node).decode("utf-8", errors="replace")
    cargo_html = _fetch(cargo_node).decode("utf-8", errors="replace")
    m1 = re.search(r'href="([^"]+\.xlsx)"', enplan_html, re.I)
    m2 = re.search(r'href="([^"]+\.xlsx)"', cargo_html, re.I)
    if not (m1 and m2):
        raise SystemExit(f"could not find CY{year} xlsx link(s) on the historical landing pages")
    return _abs(m1.group(1)), _abs(m2.group(1))


def nasr_current_cycle() -> str:
    """The NASR 28-day cycle's current effective date, ISO 'YYYY-MM-DD'.

    Parsed from the NASR_Subscription page's own "Current Subscription
    effective <Month> <Day>, <Year>" line (never the "Preview" line,
    which names the *next* cycle before it takes effect).
    """
    html = _fetch(NASR_PAGE_URL).decode("utf-8", errors="replace")
    text = re.sub(r"<[^>]+>", " ", html)
    text = re.sub(r"\s+", " ", text)
    m = re.search(r"Current Subscription effective ([A-Za-z]+ \d{1,2}, \d{4})", text)
    if not m:
        raise SystemExit(f"could not find the Current NASR subscription cycle on {NASR_PAGE_URL}")
    return dt.datetime.strptime(m.group(1), "%B %d, %Y").date().isoformat()


# --- Workbook parsing (header-text based, never positional) --------------
def normalize_hub(raw) -> str | None:
    """A real hub code (L/M/S/N), or None for a non-primary sentinel.

    The two workbooks spell "not applicable" differently: the
    all-enplanements table uses the literal string "None"; the all-cargo
    table uses "-". Both become a real NULL, never a fifth hub category.
    """
    if raw is None:
        return None
    s = str(raw).strip()
    if s in ("", "-", "None", "none", "N/A", "NA"):
        return None
    return s.upper()


def _read_side(xlsx_path: Path, kind: str) -> dict[str, tuple[int, pd.DataFrame]]:
    """{"current": (year, df), "prior": (year, df)} for one workbook.

    `kind` is "enplan" or "cargo"; each selects the right year-column
    regex. Every row carries locid/region_code/state/city/airport_name/
    service_level/hub_raw plus that side's own "value" column (renamed by
    the caller). Column positions are read from the workbook's own header
    row every time -- see module docstring for why this matters (the
    CY2021 cargo workbook swaps City/Airport Name versus every later
    year).
    """
    import openpyxl

    wb = openpyxl.load_workbook(xlsx_path, read_only=True, data_only=True)
    ws = wb[wb.sheetnames[0]]
    rows = list(ws.iter_rows(values_only=True))
    header = rows[0]
    hidx: dict[str, int] = {}
    for i, h in enumerate(header):
        if h:
            hidx[str(h).strip().lower()] = i

    def col(*names: str) -> int:
        for n in names:
            if n in hidx:
                return hidx[n]
        raise KeyError(f"none of {names} found in header {header!r} of {xlsx_path}")

    locid_i = col("locid")
    ro_i = col("ro")
    st_i = col("st")
    city_i = col("city")
    name_i = col("airport name")
    sl_i = col("s/l", "svc lvl")
    hub_i = col("hub")

    pattern = (
        re.compile(r"cy\s*(\d{2,4})\s*enplanements")
        if kind == "enplan"
        else re.compile(r"(\d{4})\s*landed")
    )
    value_cols: list[tuple[int, int]] = []
    for i, h in enumerate(header):
        if not h:
            continue
        m = pattern.search(str(h).lower())
        if m:
            yy = m.group(1)
            year = int(yy) if len(yy) == 4 else 2000 + int(yy)
            value_cols.append((year, i))
    if len(value_cols) != 2:
        raise SystemExit(
            f"{xlsx_path}: expected exactly 2 year-value columns, found "
            f"{value_cols} in header {header!r}"
        )
    value_cols.sort(key=lambda t: -t[0])
    (cur_year, cur_i), (prior_year, prior_i) = value_cols

    out: dict[str, tuple[int, pd.DataFrame]] = {}
    for which, year, vi in (("current", cur_year, cur_i), ("prior", prior_year, prior_i)):
        records = []
        for r in rows[1:]:
            # A footer/summary row ("Total", "Large Count", a misspelled
            # "Nonprimary Commeercial Service") carries no RO or Locid;
            # every real data row, including the Rank=9999 zero-this-year
            # sentinel, carries both.
            if r[ro_i] is None or r[locid_i] is None:
                continue
            records.append({
                "locid": str(r[locid_i]).strip(),
                "region_code": r[ro_i],
                "state": r[st_i],
                "city": r[city_i],
                "airport_name": r[name_i],
                "service_level": (
                    str(r[sl_i]).strip().upper() if r[sl_i] is not None else None
                ),
                "hub_raw": r[hub_i],
                "value": r[vi],
            })
        out[which] = (year, pd.DataFrame.from_records(records))
    return out


def _collect_year_frames() -> tuple[dict[int, pd.DataFrame], dict[int, pd.DataFrame], int, dict[str, str]]:
    """(enplan_by_year, cargo_by_year, current_year, urls_used).

    Downloads the workbooks of each year in `workbook_years` and splits
    each workbook into its two sides (see `_read_side`).
    """
    current_year, cur_enplan_url, cur_cargo_url = current_release()
    urls_used = {
        f"enplan-{current_year}": cur_enplan_url,
        f"cargo-{current_year}": cur_cargo_url,
    }
    years = workbook_years(current_year)
    earliest = min(years)

    enplan_by_year: dict[int, pd.DataFrame] = {}
    cargo_by_year: dict[int, pd.DataFrame] = {}

    for year in years:
        if year == current_year:
            enplan_url, cargo_url = cur_enplan_url, cur_cargo_url
        else:
            enplan_url, cargo_url = discover_node_files(year)
            urls_used[f"enplan-{year}"] = enplan_url
            urls_used[f"cargo-{year}"] = cargo_url

        enplan_xlsx = download(enplan_url, STAGE / f"enplan-{year}.xlsx")
        cargo_xlsx = download(cargo_url, STAGE / f"cargo-{year}.xlsx")

        enplan_sides = _read_side(enplan_xlsx, "enplan")
        cargo_sides = _read_side(cargo_xlsx, "cargo")

        e_year, e_df = enplan_sides["current"]
        if e_year != year:
            raise SystemExit(f"{enplan_xlsx}: current column is CY{e_year}, expected CY{year}")
        enplan_by_year[year] = e_df

        c_year, c_df = cargo_sides["current"]
        if c_year != year:
            raise SystemExit(f"{cargo_xlsx}: current column is CY{c_year}, expected CY{year}")
        cargo_by_year[year] = c_df

        if year == earliest:
            # The year before the first workbook year comes from the
            # prior-year columns of the first workbooks (see year_sources).
            p_e_year, p_e_df = enplan_sides["prior"]
            p_c_year, p_c_df = cargo_sides["prior"]
            enplan_by_year[p_e_year] = p_e_df
            cargo_by_year[p_c_year] = p_c_df

    return enplan_by_year, cargo_by_year, current_year, urls_used


def _tidy(frames_by_year: dict[int, pd.DataFrame], value_col: str) -> pd.DataFrame:
    rows = []
    for year, df in frames_by_year.items():
        d = df.copy()
        d["year"] = year
        d["hub_class"] = d["hub_raw"].map(normalize_hub)
        d = d.rename(columns={"value": value_col})
        rows.append(d[[
            "locid", "year", "region_code", "state", "city", "airport_name",
            "service_level", "hub_class", value_col,
        ]])
    return pd.concat(rows, ignore_index=True)


def build_by_year_table(
    enplan_by_year: dict[int, pd.DataFrame], cargo_by_year: dict[int, pd.DataFrame],
) -> tuple[pd.DataFrame, int]:
    """The long by-airport-by-year table, plus the measured hub_class
    mismatch count between the two source tables (logged, and reported
    in AGENTS.md if nonzero)."""
    enplan_long = _tidy(enplan_by_year, "enplanements")
    cargo_long = _tidy(cargo_by_year, "cargo_landed_weight_lbs")

    merged = enplan_long.merge(
        cargo_long, on=["locid", "year"], how="outer", suffixes=("", "_cargo"),
    )
    both = merged[merged["hub_class"].notna() & merged["hub_class_cargo"].notna()]
    hub_mismatch = int((both["hub_class"] != both["hub_class_cargo"]).sum())

    for col in ["region_code", "state", "city", "airport_name", "service_level", "hub_class"]:
        merged[col] = merged[col].combine_first(merged[f"{col}_cargo"])
    merged = merged.drop(columns=[c for c in merged.columns if c.endswith("_cargo")])
    merged = merged.sort_values(["locid", "year"]).reset_index(drop=True)
    return merged, hub_mismatch


# --- NTAD locations -----------------------------------------------------
def fetch_ntad_facilities() -> pd.DataFrame:
    """Every record of the NTAD Aviation Facilities feature service,
    paginated (service max 1000 records/page), in WGS84.
    """
    fields = ["ARPT_ID", *[f for f in NTAD_FIELDS if f != "ARPT_ID"]]
    out = []
    offset = 0
    page_size = 1000
    while True:
        params = {
            "where": "1=1",
            "outFields": ",".join(fields),
            "outSR": "4326",
            "f": "json",
            "resultOffset": offset,
            "resultRecordCount": page_size,
        }
        data = _fetch_json(f"{NTAD_SERVICE}/query?{urlencode(params)}")
        feats = data.get("features", [])
        if not feats:
            break
        for feat in feats:
            attrs = dict(feat["attributes"])
            geom = feat.get("geometry") or {}
            attrs["_lon"] = geom.get("x")
            attrs["_lat"] = geom.get("y")
            out.append(attrs)
        if len(feats) < page_size:
            break
        offset += page_size
    return pd.DataFrame(out)


def dedupe_ntad(df: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """One row per ARPT_ID, preferring SITE_TYPE_CODE == 'A' when a Location
    Identifier is shared by more than one facility record. Returns
    (deduped, dropped_count)."""
    df = df.copy()
    df["_is_airport"] = df["SITE_TYPE_CODE"] == "A"
    df = df.sort_values(["ARPT_ID", "_is_airport"], ascending=[True, False])
    before = len(df)
    df = df.drop_duplicates("ARPT_ID", keep="first").drop(columns=["_is_airport"])
    return df, before - len(df)


# --- probe / docs / build --------------------------------------------------
def probe() -> bool:
    """True when the NASR page's Current cycle differs from the one
    recorded at the last build."""
    cycle = nasr_current_cycle()
    recorded = None
    coll_json = COLL_DIR / "collection.json"
    if coll_json.is_file():
        recorded = json.loads(coll_json.read_text()).get("faa_airports:nasr_cycle")
    due = cycle != recorded
    log(COLLECTION_ID, f"NASR current cycle {cycle}; recorded {recorded!r}; due={due}")
    return due


def docs() -> None:
    """Write README.md, AGENTS.md and the documentation fields of
    collection.json again. No network call and no data rebuild.

    Run: python3 tools/build_faa_nasr.py --docs-only
    """
    coll = json.loads((COLL_DIR / "collection.json").read_text())
    data_path = COLL_DIR / f"{COLLECTION_ID}.parquet"
    by_year_path = COLL_DIR / "faa_airports_by_year.parquet"

    con = _connect(data_path, by_year_path)
    stats = _measure(con, coll["faa_airports:stats_year"])
    con.close()
    _check_declared_types(data_path, _table_columns(stats))
    _check_declared_types(by_year_path, _by_year_columns())

    _sync_collection_json(stats)
    readme_lib.write_readme(SUB_CATALOG, COLLECTION_ID, _readme_body(stats))
    _write_agents_md(stats, coll)
    log(COLLECTION_ID,
        "README.md, AGENTS.md and collection.json documentation fields "
        "written (docs-only; no network, no rebuild)")


def build() -> None:
    log(COLLECTION_ID, "collecting FAA enplanement and all-cargo workbooks")
    enplan_by_year, cargo_by_year, current_year, urls_used = _collect_year_frames()
    by_year, hub_mismatch = build_by_year_table(enplan_by_year, cargo_by_year)
    log(COLLECTION_ID,
        f"by-year table: {len(by_year):,} rows, years "
        f"{by_year['year'].min()}-{by_year['year'].max()}, "
        f"{hub_mismatch} hub_class disagreement(s) between the two source tables")

    nasr_cycle = nasr_current_cycle()
    log(COLLECTION_ID, f"NASR current cycle: {nasr_cycle}")

    prior_year = current_year - 1
    current_rows = by_year[by_year["year"] == current_year].copy()
    prior_rows = by_year.loc[
        by_year["year"] == prior_year,
        ["locid", "enplanements", "cargo_landed_weight_lbs"],
    ].rename(columns={
        "enplanements": "enplanements_prior_year",
        "cargo_landed_weight_lbs": "cargo_landed_weight_prior_lbs",
    })
    snapshot = current_rows.merge(prior_rows, on="locid", how="left")
    snapshot["enplanements_pct_change"] = (
        (snapshot["enplanements"] - snapshot["enplanements_prior_year"])
        / snapshot["enplanements_prior_year"].replace(0, pd.NA)
    )
    snapshot["cargo_pct_change"] = (
        (snapshot["cargo_landed_weight_lbs"] - snapshot["cargo_landed_weight_prior_lbs"])
        / snapshot["cargo_landed_weight_prior_lbs"].replace(0, pd.NA)
    )
    snapshot["is_cargo_airport"] = snapshot["cargo_landed_weight_lbs"].notna()
    n_cargo_no_enplan = int(
        (snapshot["is_cargo_airport"] & snapshot["enplanements"].isna()).sum()
    )
    log(COLLECTION_ID,
        f"{len(snapshot):,} airports in the CY{current_year} snapshot; "
        f"{n_cargo_no_enplan} cargo airport(s) with NULL enplanements this year")

    log(COLLECTION_ID, "fetching NTAD Aviation Facilities locations")
    ntad = fetch_ntad_facilities()
    ntad, n_ntad_dupes = dedupe_ntad(ntad)
    log(COLLECTION_ID,
        f"{len(ntad):,} NTAD facility record(s) after dropping "
        f"{n_ntad_dupes} duplicate ARPT_ID row(s)")

    stats_locids = set(snapshot["locid"])
    ntad_locids = set(ntad["ARPT_ID"])
    stats_without_location = sorted(stats_locids - ntad_locids)
    locations_without_stats = len(ntad_locids - stats_locids)
    log(COLLECTION_ID,
        f"join coverage: {len(stats_locids & ntad_locids)}/{len(stats_locids)} "
        f"stats airport(s) matched a NTAD location; "
        f"{len(stats_without_location)} unmatched ({stats_without_location[:20]}); "
        f"{locations_without_stats} NTAD facilities have no CY{current_year} stats row")

    ntad_renamed = ntad.rename(columns={
        "ARPT_ID": "locid", "ICAO_ID": "icao_id", "SITE_TYPE_CODE": "site_type_code",
        "COUNTY_NAME": "county_name", "OWNERSHIP_TYPE_CODE": "ownership_type_code",
        "FACILITY_USE_CODE": "facility_use_code", "ELEV": "elevation_ft",
        "FAR_139_TYPE_CODE": "far_139_type_code",
        "FAR_139_CARRIER_SER_CODE": "far_139_carrier_ser_code",
        "EFF_DATE": "nasr_eff_date", "ACTIVATION_DATE": "activation_date",
        "ARPT_STATUS": "arpt_status",
    }).drop(columns=["ARPT_NAME"])

    joined = snapshot.merge(ntad_renamed, on="locid", how="left")

    import geopandas as gpd
    from shapely.geometry import Point

    no_coords = joined["_lat"].isna() | joined["_lon"].isna()
    geometry = [
        None if bad else Point(lon, lat)
        for bad, lon, lat in zip(no_coords, joined["_lon"], joined["_lat"])
    ]
    gdf = gpd.GeoDataFrame(
        joined.drop(columns=["_lat", "_lon"]), geometry=geometry, crs="EPSG:4326",
    )
    n_no_coords = int(no_coords.sum())
    log(COLLECTION_ID, f"{n_no_coords} airport(s) have no NTAD location (kept, NULL geometry)")

    gdf = gdf.set_index("locid", drop=False)
    gdf, county_report = tiger_lib.spatial_join(gdf, level="county")
    gdf = gdf.reset_index(drop=True)
    log(COLLECTION_ID, f"county spatial join: {county_report}")

    column_order = COLUMN_ORDER
    for col in column_order:
        if col not in gdf.columns:
            gdf[col] = pd.NA
    gdf = gdf[column_order + ["geometry"]]
    for col in (
        "enplanements", "enplanements_prior_year",
        "cargo_landed_weight_lbs", "cargo_landed_weight_prior_lbs",
    ):
        gdf[col] = gdf[col].astype("Int64")

    COLL_DIR.mkdir(parents=True, exist_ok=True)
    unsorted = STAGE / "unsorted.parquet"
    gdf.to_parquet(unsorted)
    final_parquet = STAGE / f"{COLLECTION_ID}.parquet"
    check = tiles_lib.gpio_sort(unsorted, final_parquet)
    log(COLLECTION_ID, f"gpio check: {check}")

    import shutil
    shutil.copy2(final_parquet, COLL_DIR / final_parquet.name)
    data_path = COLL_DIR / final_parquet.name

    # --- by-year long table asset ---------------------------------------
    import pyarrow as pa
    import pyarrow.parquet as pq

    by_year_out = by_year[[
        "locid", "year", "region_code", "state", "city", "airport_name",
        "service_level", "hub_class", "enplanements", "cargo_landed_weight_lbs",
    ]].copy()
    schema = pa.schema([
        ("locid", pa.string()), ("year", pa.int32()), ("region_code", pa.string()),
        ("state", pa.string()), ("city", pa.string()), ("airport_name", pa.string()),
        ("service_level", pa.string()), ("hub_class", pa.string()),
        ("enplanements", pa.int64()), ("cargo_landed_weight_lbs", pa.int64()),
    ])
    by_year_table = pa.Table.from_pandas(by_year_out, schema=schema, preserve_index=False)
    by_year_parquet = STAGE / "faa_airports_by_year.parquet"
    pq.write_table(by_year_table, by_year_parquet, compression="zstd")
    shutil.copy2(by_year_parquet, COLL_DIR / by_year_parquet.name)
    by_year_path = COLL_DIR / by_year_parquet.name
    log(COLLECTION_ID,
        f"wrote {by_year_path.name} ({len(by_year_out):,} rows, "
        f"{by_year_path.stat().st_size / 1e6:.1f} MB)")

    # --- measured values for the styles and the documentation -----------
    con = _connect(data_path, by_year_path)
    stats = _measure(con, current_year)
    enplan_vals = [
        r[0] for r in con.execute(
            "SELECT enplanements FROM t WHERE enplanements IS NOT NULL"
        ).fetchall()
    ]
    cargo_vals = [
        r[0] for r in con.execute(
            "SELECT cargo_landed_weight_lbs FROM t WHERE cargo_landed_weight_lbs IS NOT NULL"
        ).fetchall()
    ]
    pct_vals = pd.Series([
        r[0] for r in con.execute(
            "SELECT enplanements_pct_change FROM t WHERE enplanements_pct_change IS NOT NULL"
        ).fetchall()
    ])
    con.close()
    log(COLLECTION_ID, f"service level and hub class counts: {stats['class_counts']}")
    log(COLLECTION_ID, f"top 3 cargo airports by landed weight: {stats['top_cargo']}")
    columns = _table_columns(stats)
    by_year_columns = _by_year_columns()
    _check_declared_types(data_path, columns)
    _check_declared_types(by_year_path, by_year_columns)

    # --- tiling and styles ------------------------------------------------
    include_props = [
        "locid", "icao_id", "airport_name", "city", "state", "service_level",
        "hub_class", "enplanements", "enplanements_pct_change",
        "cargo_landed_weight_lbs", "cargo_pct_change", "is_cargo_airport",
    ]
    pmtiles_path = COLL_DIR / f"{COLLECTION_ID}.pmtiles"
    tile_stats = tiles_lib.tylertoo(
        final_parquet, pmtiles_path,
        layer="airports", name="FAA airports",
        description=(
            f"US airport points with CY{current_year} FAA enplanement and "
            "all-cargo statistics"
        ),
        attribution="FAA / BTS NTAD (public domain)",
        include=include_props,
    )
    log(COLLECTION_ID, f"tylertoo: {tile_stats}")

    style_stats = _style_stats(enplan_vals, cargo_vals, pct_vals)
    styles_lib.write_style_files(COLL_DIR, _style_docs(pmtiles_path.name, style_stats))

    from lib import thumbnails as thumb_lib
    default_style_path = COLL_DIR / "styles" / "passengers.json"
    thumb_lib.render_thumbnail(default_style_path, data_path, COLL_DIR / "thumbnail.png")
    log(COLLECTION_ID, f"thumbnail rendered from {default_style_path.name}")

    extra_assets = {
        "by_year": stac_lib.data_asset(
            by_year_path,
            _by_year_title(stats),
            row_count=len(by_year_out),
            description=_by_year_description(stats),
            primary_geometry=None, key="by_year",
        )[1],
    }
    extra_assets["by_year"]["table:columns"] = by_year_columns

    extra_fields = {
        "faa_airports:stats_year": current_year,
        "faa_airports:nasr_cycle": nasr_cycle,
        "faa_airports:county_spatial_join": county_report,
        "faa_airports:hub_class_disagreements": hub_mismatch,
        "faa_airports:extracted": now_iso(),
    }
    stac_lib.write_collection(
        sub_catalog=SUB_CATALOG,
        collection_id=COLLECTION_ID,
        title="FAA airports",
        description=_description(stats),
        keywords=[
            "airports", "aviation", "enplanements", "passenger boardings",
            "air cargo", "hub classification", "FAA", "NTAD",
            "airport categories", "landed weight",
        ],
        bbox=list(stats["bbox"]),
        temporal=(f"{current_year}-01-01T00:00:00Z", f"{current_year}-12-31T23:59:59Z"),
        row_count=stats["row_count"],
        columns=columns,
        data_path=data_path,
        data_title="FAA airports, GeoParquet (points)",
        data_description=_data_description(stats),
        pmtiles_path=pmtiles_path,
        pmtiles_title="FAA airports, PMTiles (layer: airports)",
        pmtiles_description=PMTILES_DESCRIPTION,
        thumbnail_description=THUMBNAIL_DESCRIPTION,
        styles=_style_entries(stats),
        extra_assets=extra_assets,
        extra_fields=extra_fields,
    )

    readme_lib.write_readme(SUB_CATALOG, COLLECTION_ID, _readme_body(stats))
    _write_agents_md(stats, extra_fields)

    touched = stac_lib.regenerate_links()
    log(COLLECTION_ID, f"regenerated child links in {len(touched)} catalog.json file(s)")
    docs_touched = stac_lib.regenerate_catalog_docs()
    log(COLLECTION_ID, f"regenerated Built-collections tables in {len(docs_touched)} README(s)")
    log(COLLECTION_ID, "build complete")


# --- styles --------------------------------------------------------------
def _style_stats(enplan_vals: list, cargo_vals: list, pct_vals: pd.Series) -> dict:
    growth_edges, growth_breaks = styles_lib.diverging_edges(
        pct_vals,
        neg_colors=["#7f1d1d", "#b91c1c", "#ef4444"],
        pos_colors=["#93c5fd", "#3b82f6", "#1d4ed8"],
        round_to=3,
    )
    return {
        "max_enplanements": max(enplan_vals) if enplan_vals else 1,
        "max_cargo": max(cargo_vals) if cargo_vals else 1,
        "growth_edges": growth_edges,
        "growth_breaks": growth_breaks,
    }


def _style_docs(pmtiles_name: str, stats: dict) -> dict:
    match, step = styles_lib.match, styles_lib.step
    circle = styles_lib.circle_layer
    source_id = "airports"
    layer = "airports"
    portolan_collection = f"{SUB_CATALOG}/{COLLECTION_ID}"
    attribution = "FAA / BTS NTAD (public domain)"

    # SKY/CERULEAN hue family, distinct per hub class; non-primary grey.
    hub_colors = [
        ("L", "#0c4a6e"), ("M", "#0284c7"), ("S", "#38bdf8"), ("N", "#bae6fd"),
    ]

    passengers = styles_lib.style_doc(
        pmtiles_name, "Passengers", [
            circle(
                "airports", source_id, layer,
                color=match("hub_class", hub_colors, fallback="#94a3b8"),
                radius=[
                    "interpolate", ["linear"], ["get", "enplanements"],
                    0, 1.5, 1000, 2.5, 100000, 6, 1000000, 10,
                    stats["max_enplanements"], 18,
                ],
            ),
        ], attribution, source_id=source_id, portolan_collection=portolan_collection,
    )

    cargo = styles_lib.style_doc(
        pmtiles_name, "Cargo", [
            circle(
                "cargo", source_id, layer,
                color="#b45309",
                radius=[
                    "interpolate", ["linear"], ["get", "cargo_landed_weight_lbs"],
                    0, 2, 1_000_000, 4, 1_000_000_000, 10,
                    stats["max_cargo"], 22,
                ],
                filter_=["==", ["get", "is_cargo_airport"], True],
            ),
        ], attribution, source_id=source_id, portolan_collection=portolan_collection,
    )

    growth = styles_lib.style_doc(
        pmtiles_name, "Growth vs prior year", [
            circle(
                "no-change-data", source_id, layer,
                color="#5b5f66", radius=1.5,
                filter_=["!", ["has", "enplanements_pct_change"]],
            ),
            circle(
                "growth", source_id, layer,
                color=step(
                    "enplanements_pct_change", stats["growth_edges"][0][1],
                    stats["growth_edges"][1:],
                ),
                radius=[
                    "interpolate", ["linear"], ["get", "enplanements"],
                    0, 1.5, 1000000, 8,
                ],
                filter_=["has", "enplanements_pct_change"],
            ),
        ], attribution, source_id=source_id, portolan_collection=portolan_collection,
    )

    pax_vs_cargo = styles_lib.style_doc(
        pmtiles_name, "Passenger vs cargo mix", [
            circle(
                "mix", source_id, layer,
                color=[
                    "interpolate", ["linear"],
                    ["/", ["get", "cargo_landed_weight_lbs"],
                     ["max", ["get", "enplanements"], 1]],
                    0, "#38bdf8", 50, "#0ea5e9", 500, "#b45309",
                ],
                radius=[
                    "interpolate", ["linear"], ["get", "cargo_landed_weight_lbs"],
                    0, 2, stats["max_cargo"], 20,
                ],
                filter_=["==", ["get", "is_cargo_airport"], True],
            ),
        ], attribution, source_id=source_id, portolan_collection=portolan_collection,
    )

    small_nonhub = styles_lib.style_doc(
        pmtiles_name, "Small and nonhub airports", [
            circle(
                "large-medium", source_id, layer,
                color="#cbd5e1", radius=3,
                filter_=["in", ["get", "hub_class"], ["literal", ["L", "M"]]],
            ),
            circle(
                "small-nonhub", source_id, layer,
                color=match(
                    "hub_class", [("S", "#0284c7"), ("N", "#7dd3fc")],
                    fallback="#0ea5e9",
                ),
                radius=[
                    "interpolate", ["linear"], ["get", "enplanements"],
                    0, 2, 10000, 5, 500000, 10,
                ],
                filter_=["any",
                         ["in", ["get", "hub_class"], ["literal", ["S", "N"]]],
                         ["!", ["has", "hub_class"]]],
            ),
        ], attribution, source_id=source_id, portolan_collection=portolan_collection,
    )

    return {
        "passengers.json": passengers,
        "cargo.json": cargo,
        "growth.json": growth,
        "passenger-vs-cargo.json": pax_vs_cargo,
        "small-nonhub.json": small_nonhub,
    }


# --- schema / docs text ---------------------------------------------------
def _connect(data_path: Path, by_year_path: Path):
    """A DuckDB connection with view `t` (points) and view `y` (by year)."""
    import duckdb

    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    con.execute(f"CREATE VIEW t AS SELECT * FROM read_parquet('{data_path}')")
    con.execute(f"CREATE VIEW y AS SELECT * FROM read_parquet('{by_year_path}')")
    return con


def _measure(con, year: int) -> dict:
    """Each number and each list that the documentation states.

    All values come from the two Parquet files. No value comes from the
    network or from a staged workbook.
    """
    def one(sql: str):
        return con.execute(sql).fetchone()[0]

    def rows(sql: str) -> list:
        return con.execute(sql).fetchall()

    def column(sql: str) -> list:
        return [r[0] for r in rows(sql)]

    s: dict = {"year": year}
    s["row_count"] = one("SELECT count(*) FROM t")
    s["dup_locids"] = one(
        "SELECT count(*) FROM (SELECT locid FROM t GROUP BY locid HAVING count(*) > 1)"
    )
    s["no_coords_locids"] = column(
        "SELECT locid FROM t WHERE geometry IS NULL ORDER BY locid"
    )
    s["n_no_enplan"] = one("SELECT count(*) FROM t WHERE enplanements IS NULL")
    s["n_zero_enplan"] = one("SELECT count(*) FROM t WHERE enplanements = 0")
    s["n_no_prior"] = one("SELECT count(*) FROM t WHERE enplanements_prior_year IS NULL")
    s["n_no_pct"] = one("SELECT count(*) FROM t WHERE enplanements_pct_change IS NULL")
    s["n_cargo"] = one("SELECT count(*) FROM t WHERE is_cargo_airport")
    s["cargo_no_enplan"] = rows(
        "SELECT locid, airport_name FROM t "
        "WHERE is_cargo_airport AND enplanements IS NULL ORDER BY locid"
    )
    s["cargo_zero_locids"] = column(
        "SELECT locid FROM t WHERE cargo_landed_weight_lbs = 0 ORDER BY locid"
    )
    s["class_counts"] = rows(
        "SELECT service_level, hub_class, count(*) FROM t GROUP BY 1, 2"
    )
    s["hub_not_primary"] = one(
        "SELECT count(*) FROM t "
        "WHERE hub_class IS NOT NULL AND (service_level IS NULL OR service_level != 'P')"
    )
    s["bbox"] = con.execute(
        "SELECT min(ST_X(geometry)), min(ST_Y(geometry)), "
        "max(ST_X(geometry)), max(ST_Y(geometry)) FROM t WHERE geometry IS NOT NULL"
    ).fetchone()
    s["states"] = column("SELECT DISTINCT state FROM t ORDER BY 1")
    s["regions"] = column("SELECT DISTINCT region_code FROM t ORDER BY 1")
    s["nasr_eff_dates"] = column("SELECT DISTINCT nasr_eff_date FROM t ORDER BY 1")
    s["codes"] = {
        col: rows(f"SELECT {col}, count(*) FROM t GROUP BY 1 ORDER BY 2 DESC, 1")
        for col in [*CODE_LISTS, "far_139_type_code", "service_level"]
    }
    text_columns = [
        r[0] for r in rows("DESCRIBE SELECT * FROM t") if r[1] == "VARCHAR"
    ]
    s["empty_strings"] = {}
    for col in text_columns:
        n = one(f"SELECT count(*) FROM t WHERE {col} = ''")
        if n:
            s["empty_strings"][col] = n
    s["county_null_locids"] = column(
        "SELECT locid FROM t WHERE county_geoid IS NULL ORDER BY locid"
    )
    s["top_enplan"] = rows(
        "SELECT locid, airport_name, state, enplanements FROM t "
        "WHERE enplanements IS NOT NULL ORDER BY enplanements DESC LIMIT 5"
    )
    s["top_cargo"] = rows(
        "SELECT airport_name, state, cargo_landed_weight_lbs FROM t "
        "WHERE is_cargo_airport ORDER BY cargo_landed_weight_lbs DESC LIMIT 3"
    )

    # The by-year table.
    s["by_year_rows"] = one("SELECT count(*) FROM y")
    s["year_rows"] = rows(
        "SELECT year, count(*), count(enplanements), count(cargo_landed_weight_lbs) "
        "FROM y GROUP BY year ORDER BY year"
    )
    s["dup_year_keys"] = rows(
        "SELECT locid, year, count(*) FROM y GROUP BY 1, 2 "
        "HAVING count(*) > 1 ORDER BY 2, 1"
    )
    s["by_year_hub_not_primary"] = rows(
        "SELECT locid, year, service_level, hub_class FROM y "
        "WHERE hub_class IS NOT NULL AND (service_level IS NULL OR service_level != 'P') "
        "ORDER BY 2, 1"
    )
    years = [r[0] for r in s["year_rows"]]
    s["year_sources"] = year_sources(years, year)
    s["derived_years"] = []
    for src in s["year_sources"]:
        if src["column"] != "prior":
            continue
        d, w = src["year"], src["workbook_year"]
        s["derived_years"].append({
            "year": d,
            "workbook_year": w,
            "rows": one(f"SELECT count(*) FROM y WHERE year = {d}"),
            "class_mismatch": one(_derived_class_mismatch_sql("y", d, w)),
            "primary_small": one(_derived_primary_small_sql("y", d)),
            "zero_enplan": one(_derived_zero_sql("y", d)),
        })
    return s


def _derived_class_mismatch_sql(table: str, d: int, w: int) -> str:
    """Count the year `d` rows with no year `w` row that has the same
    airport, the same service level and the same hub class."""
    return (
        f"SELECT count(*) AS n FROM {table} d WHERE d.year = {d} AND NOT EXISTS ("
        f"SELECT 1 FROM {table} w WHERE w.year = {w} AND w.locid = d.locid "
        "AND w.service_level IS NOT DISTINCT FROM d.service_level "
        "AND w.hub_class IS NOT DISTINCT FROM d.hub_class)"
    )


def _derived_primary_small_sql(table: str, d: int) -> str:
    return (
        f"SELECT count(*) AS n FROM {table} WHERE year = {d} "
        f"AND service_level = 'P' AND enplanements <= {PRIMARY_MIN_ENPLANEMENTS}"
    )


def _derived_zero_sql(table: str, d: int) -> str:
    return f"SELECT count(*) AS n FROM {table} WHERE year = {d} AND enplanements = 0"


def _check_declared_types(parquet_path: Path, columns: list) -> None:
    """Stop when a declared column type does not match the Parquet file."""
    import pyarrow.parquet as pq

    arrow_names = {
        "string": {"string", "large_string"},
        "int32": {"int32"},
        "int64": {"int64"},
        "float64": {"double"},
        "bool": {"bool"},
        "geometry": {"binary", "large_binary"},
    }
    schema = pq.read_schema(parquet_path)
    declared = {c["name"]: c["type"] for c in columns}
    if list(declared) != schema.names:
        raise SystemExit(
            f"{parquet_path.name}: declared columns {list(declared)} do not "
            f"match the file columns {schema.names}"
        )
    for field in schema:
        want, have = declared[field.name], str(field.type)
        ok = have.startswith("struct") if want == "struct" else have in arrow_names[want]
        if not ok:
            raise SystemExit(
                f"{parquet_path.name}: column {field.name} is {have} in the "
                f"file but {want} in table:columns"
            )


def _code_decodes(stats: dict, col: str) -> str:
    """The codes that occur in `col`, each with its dictionary definition."""
    parts = []
    for code, _n in stats["codes"][col]:
        if code == "":
            continue
        definition = CODE_LISTS[col].get(code)
        parts.append(
            f"{code} = {definition}" if definition
            else f"{code} (not in the NTAD data dictionary)"
        )
    return "; ".join(parts)


def _empty_note(stats: dict, col: str) -> str:
    n = stats["empty_strings"].get(col, 0)
    return f" Empty string, not NULL, in {n:,} row(s)." if n else ""


def _locid_list(locids: list) -> str:
    return ", ".join(f"`{x}`" for x in locids) if locids else "none"


def _table_columns(stats: dict) -> list:
    year = stats["year"]
    far_values = [c for c, _n in stats["codes"]["far_139_type_code"] if c != ""]
    far_example = f" Example value: `{far_values[0]}`." if far_values else ""
    service_values = ", ".join(c for c, _n in stats["codes"]["service_level"])
    unique = (
        "Unique in this table."
        if stats["dup_locids"] == 0
        else f"{stats['dup_locids']} value(s) occur more than one time."
    )
    descriptions = {
        "locid": "FAA Location Identifier, from the workbook `Locid` column. "
            f"{unique} Join key to the by-year table and to NTAD `ARPT_ID`.",
        "icao_id": "ICAO identifier, from NTAD `ICAO_ID`."
            + _empty_note(stats, "icao_id"),
        "airport_name": "Airport name, from the FAA workbook.",
        "city": "City, from the FAA workbook.",
        "state": "FAA workbook `ST` column. FAA defines it as \"Abbreviation "
            "for U.S. State or Territory\".",
        "county_name": "County name, from NTAD `COUNTY_NAME`. It is a name, "
            "not a FIPS code. Use `county_geoid` for a join to Census geography.",
        "region_code": "FAA workbook `RO` column (\"FAA Regional Office\"). "
            f"Values in this release: {', '.join(stats['regions'])}.",
        "service_level": "FAA workbook `S/L` column. FAA defines the codes as "
            "\"P = Primary, CS = Commercial Service, GA = General Aviation\". "
            f"Values in this release: {service_values}.",
        "hub_class": "FAA workbook `Hub` column. FAA defines the codes as "
            "\"L = Large, M = Medium, S = Small, N = Nonhub Primary, and None "
            "= All airports but Primary\". The workbooks write `None` or `-` "
            "for an airport with no hub class. This catalog stores NULL for "
            "these two values.",
        "enplanements": f"Passenger boardings in calendar year {year}, from "
            "the all-enplanements workbook. NULL where the airport has no row "
            f"in that workbook ({stats['n_no_enplan']:,} row(s)). A missing "
            f"value is not stored as 0. {stats['n_zero_enplan']:,} row(s) "
            "hold a 0 that the workbook reports.",
        "enplanements_prior_year": f"Enplanements in calendar year {year - 1}, "
            f"from the {year - 1} rows of the by-year table. NULL in "
            f"{stats['n_no_prior']:,} row(s).",
        "enplanements_pct_change": "Derived. (enplanements - "
            "enplanements_prior_year) / enplanements_prior_year. The value "
            "is a fraction: 0.05 is 5 percent growth. NULL where one of the "
            "two values is NULL or the prior-year value is 0 "
            f"({stats['n_no_pct']:,} row(s)).",
        "cargo_landed_weight_lbs": "Landed weight of all-cargo aircraft in "
            f"pounds in calendar year {year}, from the all-cargo workbook. "
            "NULL where the airport has no row in that workbook. "
            f"{len(stats['cargo_zero_locids']):,} row(s) hold a 0 that the "
            "workbook reports.",
        "cargo_landed_weight_prior_lbs": "Landed weight in calendar year "
            f"{year - 1}, from the {year - 1} rows of the by-year table.",
        "cargo_pct_change": "Derived. The same method as "
            "`enplanements_pct_change`, for landed weight. The value is a "
            "fraction.",
        "is_cargo_airport": "Derived. True where the airport has a row in "
            f"the calendar year {year} all-cargo workbook.",
        "site_type_code": "NTAD `SITE_TYPE_CODE` (\"Landing Facility Type\"). "
            f"Values in this release: {_code_decodes(stats, 'site_type_code')}.",
        "ownership_type_code": "NTAD `OWNERSHIP_TYPE_CODE` (\"Owner type\"). "
            f"Values in this release: {_code_decodes(stats, 'ownership_type_code')}.",
        "facility_use_code": "NTAD `FACILITY_USE_CODE` (\"Facility use "
            f"code\"). Values in this release: {_code_decodes(stats, 'facility_use_code')}.",
        "elevation_ft": "Airport elevation in feet above mean sea level, "
            "from NTAD `ELEV`.",
        "far_139_type_code": "NTAD `FAR_139_TYPE_CODE` (\"Airport ARFF "
            "Certification Type Code\"). The NTAD data dictionary states: "
            f"\"{FAR_139_FORMAT}\" and \"{FAR_139_BLANK}\"{far_example}"
            + _empty_note(stats, "far_139_type_code"),
        "far_139_carrier_ser_code": "NTAD `FAR_139_CARRIER_SER_CODE` "
            "(\"Airport ARFF Certification Carrier Service Code\"). Values "
            f"in this release: {_code_decodes(stats, 'far_139_carrier_ser_code')}"
            + _empty_note(stats, "far_139_carrier_ser_code"),
        "activation_date": "NTAD `ACTIVATION_DATE`, text in YYYY/MM form."
            + _empty_note(stats, "activation_date"),
        "arpt_status": "NTAD `ARPT_STATUS` (\"Airport status code\"). Values "
            f"in this release: {_code_decodes(stats, 'arpt_status')}.",
        "nasr_eff_date": "NTAD `EFF_DATE`, text in YYYY/MM/DD form. Values "
            f"in this release: {', '.join(stats['nasr_eff_dates'])}.",
        "county_geoid": "Derived. Census county GEOID from a "
            "point-in-polygon join to US Census TIGER/Line counties. NULL "
            "where the point is in no county polygon "
            f"({len(stats['county_null_locids']):,} row(s): "
            f"{_locid_list(stats['county_null_locids'])}).",
        "state_geoid": "Derived. The first two characters of `county_geoid`.",
        "geometry": "Derived. Point (WKB, OGC:CRS84) from the point geometry "
            "of the NTAD feature service. NULL where the airport has no NTAD "
            f"record ({len(stats['no_coords_locids']):,} row(s)).",
        "bbox": "Derived. GeoParquet 1.1 bounding-box covering column "
            "(xmin, ymin, xmax, ymax). For a point, it repeats the coordinates.",
    }
    type_map = {
        "locid": "string", "icao_id": "string", "airport_name": "string",
        "city": "string", "state": "string", "county_name": "string",
        "region_code": "string", "service_level": "string", "hub_class": "string",
        "enplanements": "int64", "enplanements_prior_year": "int64",
        "enplanements_pct_change": "float64",
        "cargo_landed_weight_lbs": "int64",
        "cargo_landed_weight_prior_lbs": "int64", "cargo_pct_change": "float64",
        "is_cargo_airport": "bool", "site_type_code": "string",
        "ownership_type_code": "string", "facility_use_code": "string",
        "elevation_ft": "float64", "far_139_type_code": "string",
        "far_139_carrier_ser_code": "string", "activation_date": "string",
        "arpt_status": "string", "nasr_eff_date": "string",
        "county_geoid": "string", "state_geoid": "string",
    }
    cols = [
        {"name": name, "type": type_map[name], "description": descriptions[name]}
        for name in COLUMN_ORDER
    ]
    cols.append({"name": "geometry", "type": "geometry", "description": descriptions["geometry"]})
    cols.append({"name": "bbox", "type": "struct", "description": descriptions["bbox"]})
    return cols


def _by_year_columns() -> list:
    descriptions = {
        "locid": "FAA Location Identifier. Join key to the point table.",
        "year": "Calendar year.",
        "region_code": "FAA workbook `RO` column, from the workbook that "
            "supplies the row.",
        "state": "FAA workbook `ST` column, from the workbook that supplies "
            "the row.",
        "city": "City, from the workbook that supplies the row.",
        "airport_name": "Airport name, from the workbook that supplies the row.",
        "service_level": "FAA workbook `S/L` column (P, CS or GA), from the "
            "workbook that supplies the row. AGENTS.md shows which workbook "
            "supplies each year.",
        "hub_class": "FAA workbook `Hub` column (L, M, S or N), from the "
            "workbook that supplies the row. NULL where the workbook writes "
            "`None` or `-`.",
        "enplanements": "Passenger boardings in that year. NULL where the "
            "airport has no value in the all-enplanements workbook that "
            "supplies the row.",
        "cargo_landed_weight_lbs": "Landed weight of all-cargo aircraft in "
            "pounds in that year. NULL where the airport has no value in "
            "the all-cargo workbook that supplies the row.",
    }
    type_map = {
        "locid": "string", "year": "int32", "region_code": "string",
        "state": "string", "city": "string", "airport_name": "string",
        "service_level": "string", "hub_class": "string",
        "enplanements": "int64", "cargo_landed_weight_lbs": "int64",
    }
    return [
        {"name": n, "type": type_map[n], "description": descriptions[n]}
        for n in ["locid", "year", "region_code", "state", "city", "airport_name",
                  "service_level", "hub_class", "enplanements", "cargo_landed_weight_lbs"]
    ]


def _by_year_schema_rows() -> str:
    """Markdown rows for the by-year schema, from `_by_year_columns`."""
    return "\n".join(
        f"| `{c['name']}` | {c['type']} | {c['description']} |"
        for c in _by_year_columns()
    )


def _hub_counts(stats: dict) -> list:
    """(hub_class, count) in the order L, M, S, N, no hub class."""
    totals: dict = {}
    for _service, hub, n in stats["class_counts"]:
        totals[hub] = totals.get(hub, 0) + n
    return [(h, totals[h]) for h in HUB_ORDER if h in totals]


def _year_span(stats: dict) -> tuple[int, int]:
    years = [r[0] for r in stats["year_rows"]]
    return min(years), max(years)


def _derived_sentence(stats: dict) -> str:
    """One sentence for each year that comes from a prior-year column."""
    return " ".join(
        f"The {d['year']} rows come from the prior-year columns of the "
        f"CY{d['workbook_year']} workbooks and have the CY{d['workbook_year']} "
        "service level and hub class."
        for d in stats["derived_years"]
    )


def _by_year_title(stats: dict) -> str:
    y_min, y_max = _year_span(stats)
    return f"FAA airports by year, {y_min}-{y_max}"


def _by_year_description(stats: dict) -> str:
    y_min, y_max = _year_span(stats)
    return " ".join(part for part in [
        f"One row for each airport and calendar year, {y_min} to {y_max}: "
        "enplanements, all-cargo landed weight, service level and hub class. "
        "No geometry. Join to the point table on `locid`.",
        _derived_sentence(stats),
        "AGENTS.md shows the source of each year.",
    ] if part)


def _data_description(stats: dict) -> str:
    return (
        "One row for each airport with FAA statistics for calendar year "
        f"{stats['year']}: enplanements, all-cargo landed weight, service "
        "level and hub class, with a point from the BTS NTAD Aviation "
        "Facilities layer. AGENTS.md has tested DuckDB queries."
    )


def _style_entries(stats: dict) -> list:
    top = [name for name, _state, _weight in stats["top_cargo"]]
    largest = (
        f" The three largest are {', '.join(top[:-1])} and {top[-1]}."
        if len(top) == 3 else ""
    )
    return [
        {"file": "passengers.json", "title": "Passengers", "default": True,
         "description": (
             "Circle size shows enplanements. Color shows hub class. "
             "Airports with no hub class are grey."
         )},
        {"file": "cargo.json", "title": "Cargo", "default": False,
         "description": (
             "Only airports with all-cargo statistics. Circle size shows "
             f"landed weight in pounds.{largest}"
         )},
        {"file": "growth.json", "title": "Growth vs prior year", "default": False,
         "description": (
             "Diverging ramp of `enplanements_pct_change` with the break at "
             "0: red for a decrease, blue for an increase."
         )},
        {"file": "passenger-vs-cargo.json", "title": "Passenger vs cargo mix",
         "default": False, "description": (
             "Only airports with all-cargo statistics. Color shows landed "
             "weight divided by enplanements."
         )},
        {"file": "small-nonhub.json", "title": "Small and nonhub airports",
         "default": False, "description": (
             "Small-hub airports, nonhub airports and airports with no hub "
             "class are in color. Large and medium hubs are grey."
         )},
    ]


def _description(stats: dict) -> str:
    hub_text = ", ".join(
        f"{c:,} {h or 'with no hub class'}" for h, c in _hub_counts(stats)
    )
    y_min, y_max = _year_span(stats)
    body = (
        f"US airports with FAA Calendar Year {stats['year']} passenger "
        "boarding (enplanement) and all-cargo landed-weight statistics "
        f"([Passenger Boarding and All-Cargo Data]({PAGE_URL})), with point "
        f"locations from the BTS [NTAD Aviation Facilities]({NTAD_PAGE_URL}) "
        "layer, joined on the FAA Location Identifier. "
        f"{stats['row_count']:,} airports, {stats['n_cargo']:,} with "
        f"all-cargo statistics. Hub class: {hub_text}. A second table holds "
        f"the statistics by year for {y_min} to {y_max}. Read "
        "[AGENTS.md](AGENTS.md) for the join key, the code lists, the "
        "source of each year and tested queries."
    )
    return meta_lib.render_description(
        meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID), body,
    )


def _sync_collection_json(stats: dict) -> None:
    """Write the documentation fields of collection.json again.

    The data fields stay as they are: sizes, checksums, extent, row counts
    and `updated`. Use this after a change to a description in this file
    or to `.portolan/metadata.yaml`, when the data did not change.
    """
    path = COLL_DIR / "collection.json"
    before = path.read_text()
    coll = json.loads(before)
    meta = meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID)

    coll["description"] = _description(stats)
    coll["license"] = meta["license"]
    coll["providers"] = [*meta["providers"], HOST_PROVIDER]
    coll["attribution"] = meta["attribution"]
    coll["table:columns"] = _table_columns(stats)

    assets = coll["assets"]
    assets["data"]["description"] = _data_description(stats)
    assets["pmtiles"]["description"] = PMTILES_DESCRIPTION
    assets["thumbnail"]["description"] = THUMBNAIL_DESCRIPTION
    assets["by_year"]["title"] = _by_year_title(stats)
    assets["by_year"]["description"] = _by_year_description(stats)
    assets["by_year"]["table:columns"] = _by_year_columns()
    for style in _style_entries(stats):
        asset = assets["style-" + Path(style["file"]).stem]
        asset["title"] = style["title"]
        asset["description"] = style["description"]

    # Link order follows lib.stac.write_collection.
    old = coll["links"]
    head_rels = ("root", "parent", "describedby", "agents")
    nav_rels = stac_lib.NAV_CONTRACT_RELS
    replaced = (*head_rels, *nav_rels, "via", "license", "related")
    _source_assets, source_links = stac_lib.source_asset_links(meta)
    coll["links"] = [
        *[link for link in old if link["rel"] in head_rels],
        {"rel": "via", "href": meta["source_page"], "type": "text/html",
         "title": f"{meta['source_name']} (original source)"},
        {"rel": "license", "href": meta["license_url"], "type": "text/html",
         "title": meta["license_title"]},
        *[link for link in old if link["rel"] in nav_rels],
        *source_links,
        *meta.get("links", []),
        *[link for link in old if link["rel"] not in replaced],
    ]

    after = json.dumps(coll, indent=2, ensure_ascii=False) + "\n"
    if after != before:
        path.write_text(after)


def _class_rows(stats: dict) -> str:
    """Markdown rows: service level, hub class, airports."""
    hub_rank = {h: i for i, h in enumerate(HUB_ORDER)}
    service_rank = {"P": 0, "CS": 1, "GA": 2}
    ordered = sorted(
        stats["class_counts"],
        key=lambda r: (service_rank.get(r[0], 9), str(r[0]), hub_rank.get(r[1], 9)),
    )
    return "\n".join(
        f"| {service} | {hub or 'NULL'} | {n:,} |" for service, hub, n in ordered
    )


def _non_contiguous(stats: dict) -> str:
    present = [s for s in NON_CONTIGUOUS if s in stats["states"]]
    return ", ".join(present)


def _derived_readme_block(stats: dict, by_year_url: str) -> str:
    """The README text and the claim checks for each derived year."""
    blocks = []
    for d in stats["derived_years"]:
        year, w, n = d["year"], d["workbook_year"], d["rows"]
        same = n - d["class_mismatch"]
        table = f"read_parquet('{by_year_url}')"
        checks = "\n".join([
            readme_lib.claim_check(
                f"faa-{year}-classes-equal-{w}",
                _derived_class_mismatch_sql(table, year, w)
                + f" HAVING n != {d['class_mismatch']};",
            ),
            readme_lib.claim_check(
                f"faa-{year}-primary-small",
                _derived_primary_small_sql(table, year)
                + f" HAVING n != {d['primary_small']};",
            ),
            readme_lib.claim_check(
                f"faa-{year}-zero-enplanements",
                _derived_zero_sql(table, year) + f" HAVING n != {d['zero_enplan']};",
            ),
        ])
        blocks.append(
            f"The **{year}** rows do not come from a CY{year} workbook. They "
            f"come from the prior-year columns of the CY{w} workbooks. A "
            "workbook has one `S/L` column and one `Hub` column, so the "
            f"{year} rows have the CY{w} `service_level` and `hub_class`: "
            f"{same:,} of the {n:,} rows for {year} have the same two values "
            f"as the {w} row of the same airport. {d['primary_small']:,} of "
            f"the {year} rows have service level P and "
            f"{PRIMARY_MIN_ENPLANEMENTS:,} or fewer enplanements in {year}. "
            f"{d['zero_enplan']:,} of the {year} rows have `enplanements` = "
            f"0. Use the {year} enplanement and landed-weight values. Do not "
            f"use the {year} classes as CY{year} classes. FAA links "
            f"workbooks for earlier years on its [previous years page]"
            f"({PREVIOUS_YEARS_URL}). This release does not read them.\n"
            f"{checks}"
        )
    return "\n\n".join(blocks)


def _readme_body(stats: dict) -> str:
    year = stats["year"]
    coll_url = stac_lib.coll_url(SUB_CATALOG, COLLECTION_ID)
    data_url = f"{coll_url}/{COLLECTION_ID}.parquet"
    by_year_url = f"{coll_url}/faa_airports_by_year.parquet"
    n_no_coords = len(stats["no_coords_locids"])
    bbox = stats["bbox"]
    no_enplan_check = readme_lib.claim_check(
        "faa-no-enplanement-count",
        f"SELECT count(*) AS n FROM read_parquet('{data_url}') WHERE "
        f"enplanements IS NULL HAVING n != {stats['n_no_enplan']};",
    )
    hub_check = readme_lib.claim_check(
        "faa-hub-class-only-for-primary",
        f"SELECT count(*) AS n FROM read_parquet('{data_url}') WHERE "
        "hub_class IS NOT NULL AND (service_level IS NULL OR service_level != 'P') "
        f"HAVING n != {stats['hub_not_primary']};",
    )
    no_coords_check = readme_lib.claim_check(
        "faa-no-coords-count",
        f"SELECT count(*) AS n FROM read_parquet('{data_url}') WHERE "
        f"geometry IS NULL HAVING n != {n_no_coords};",
    )
    return f"""
US airports with FAA Calendar Year {year} passenger boarding (enplanement)
and all-cargo landed-weight statistics, from the FAA
[Passenger Boarding and All-Cargo Data]({PAGE_URL}) workbooks. Point
locations come from the BTS [NTAD Aviation Facilities]({NTAD_PAGE_URL})
layer, joined on the FAA Location Identifier. The table holds
**{stats['row_count']:,} airports**. **{stats['n_cargo']:,}** have
all-cargo statistics. FAA states that the database behind these workbooks
"supports the FAA's airport categories for use in apportionment formula
calculations under the Airport Improvement Program (AIP) and Infrastructure
Investment and Jobs Act programs." Read [AGENTS.md](AGENTS.md) for the
`locid` join key, the code lists, the source of each year and tested
queries.

## What a row is

One row for each airport with a row in the CY{year} all-enplanements
workbook or the CY{year} all-cargo workbook.

| `service_level` | `hub_class` | Airports |
|---|---|---:|
{_class_rows(stats)}

FAA defines the service levels as "P = Primary, CS = Commercial Service,
GA = General Aviation" and the hub classes as "L = Large, M = Medium,
S = Small, N = Nonhub Primary, and None = All airports but Primary". This
table stores NULL where the workbook has no hub class.
{stats['hub_not_primary']:,} row(s) have a hub class and a service level
that is not P.
{hub_check}

**{stats['n_no_enplan']:,}** row(s) have a NULL `enplanements`, because
the airport has no row in the CY{year} all-enplanements workbook.
{no_enplan_check}

## Coverage

**{n_no_coords:,}** airport(s) have no NTAD record. Such a row has a NULL
geometry and is not in the PMTiles. The extent of the points is
[{bbox[0]:.4f}, {bbox[1]:.4f}, {bbox[2]:.4f}, {bbox[3]:.4f}] (longitude,
latitude). The `state` column holds {len(stats['states'])} distinct
codes, which include {_non_contiguous(stats)}.
{no_coords_check}

## Quick Start

```sql
INSTALL spatial; LOAD spatial;
SELECT locid, airport_name, state, hub_class, enplanements, cargo_landed_weight_lbs
FROM read_parquet('{data_url}')
ORDER BY enplanements DESC NULLS LAST
LIMIT 10;
```

## Statistics by year

`faa_airports_by_year.parquet` holds {stats['by_year_rows']:,} rows, one
for each airport and calendar year.

```sql
SELECT year, count(*) AS airports, sum(enplanements) AS total_enplanements
FROM read_parquet('{by_year_url}')
GROUP BY year
ORDER BY year;
```

| Column | Type | Description |
|---|---|---|
{_by_year_schema_rows()}

{_derived_readme_block(stats, by_year_url)}

## Suggested uses

{meta_lib.render_suggested_uses(meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID))}

Other uses: rank airports by enplanements or by landed weight, compare an
airport with an earlier year in the by-year table, or join
`county_geoid` to the `geoid` column of
[qcew_county](../../economy/qcew_county/README.md).

## Limitations

Enplanements are passenger boardings. They are not the sum of the
passengers who board and the passengers who leave an aircraft. Cargo
values are the landed weight of all-cargo aircraft in pounds. They are not
cargo tonnage. This table holds only the airports in the FAA workbooks. It
is not a list of all US airports. [AGENTS.md](AGENTS.md) lists the
columns that hold an empty string where the source has no value.
""".strip()


def _code_table(stats: dict, col: str) -> str:
    """Markdown table of the values in `col`. A column with no entry in
    CODE_LISTS gets no definition column."""
    definitions = CODE_LISTS.get(col)
    if definitions is None:
        lines = ["| Value | Rows |", "|---|---:|"]
        for code, n in stats["codes"][col]:
            lines.append(f"| {'`' + code + '`' if code else '(empty string)'} | {n:,} |")
        return "\n".join(lines)
    lines = ["| Code | NTAD data dictionary definition | Rows |", "|---|---|---:|"]
    for code, n in stats["codes"][col]:
        if code == "":
            lines.append(f"| (empty string) | | {n:,} |")
            continue
        definition = definitions.get(code, "not in the data dictionary")
        lines.append(f"| `{code}` | {definition} | {n:,} |")
    return "\n".join(lines)


def _year_source_rows(stats: dict) -> str:
    counts = {r[0]: r for r in stats["year_rows"]}
    lines = []
    for src in stats["year_sources"]:
        y, w = src["year"], src["workbook_year"]
        enplan_page, cargo_page = workbook_pages(w, stats["year"])
        pages = (
            f"[page]({enplan_page})" if enplan_page == cargo_page
            else f"[enplanements]({enplan_page}), [cargo]({cargo_page})"
        )
        if src["column"] == "current":
            values = f"CY{w} workbooks, current-year columns"
            classes = f"CY{w} workbooks"
        else:
            values = f"CY{w} workbooks, prior-year columns"
            classes = f"CY{w} workbooks (the CY{w} classes, not CY{y} classes)"
        _year, n, n_enplan, n_cargo = counts[y]
        lines.append(
            f"| {y} | {n:,} | {n_enplan:,} | {n_cargo:,} | {values} | "
            f"{classes} | {pages} |"
        )
    return "\n".join(lines)


def _derived_agents_lines(stats: dict) -> str:
    lines = []
    for d in stats["derived_years"]:
        year, w, n = d["year"], d["workbook_year"], d["rows"]
        lines.append(
            f"- The {year} rows have the CY{w} classes. {n - d['class_mismatch']:,} "
            f"of the {n:,} rows for {year} have the same `service_level` and "
            f"`hub_class` as the {w} row of the same airport. "
            f"{d['primary_small']:,} of the {year} rows have service level P "
            f"and {PRIMARY_MIN_ENPLANEMENTS:,} or fewer enplanements in {year}. "
            f"{d['zero_enplan']:,} of the {year} rows have `enplanements` = 0. "
            f"The {year} row set is the airport list of the CY{w} workbooks."
        )
    return "\n".join(lines)


def _write_agents_md(stats: dict, coll: dict) -> None:
    """Write AGENTS.md from the measured values and from collection.json.

    `coll` supplies the values that the data files do not hold: the county
    join report and the count of hub class disagreements between the two
    workbooks. `build()` writes these two values into collection.json.
    """
    year = stats["year"]
    coll_url = stac_lib.coll_url(SUB_CATALOG, COLLECTION_ID)
    data_url = f"{coll_url}/{COLLECTION_ID}.parquet"
    by_year_url = f"{coll_url}/faa_airports_by_year.parquet"
    tiger_url = tiger_lib.tiger_base_url().rstrip("/") + "/catalog.json"
    county_report = coll["faa_airports:county_spatial_join"]
    hub_mismatch = coll.get("faa_airports:hub_class_disagreements")
    y_min, y_max = _year_span(stats)

    top_enplan_rows = "\n".join(
        f"| {name} | {state} | {n:,} |"
        for _locid, name, state, n in stats["top_enplan"]
    )
    top_cargo_rows = "\n".join(
        f"| {name} | {state} | {w:,} |" for name, state, w in stats["top_cargo"]
    )
    example_locid = stats["top_enplan"][0][0]

    empty_rows = "\n".join(
        f"| `{col}` | {n:,} |" for col, n in stats["empty_strings"].items()
    )
    empty_columns = list(stats["empty_strings"])
    empty_checks = "\n".join(
        readme_lib.claim_check(
            f"faa-empty-string-{col.replace('_', '-')}",
            f"SELECT count(*) AS n FROM read_parquet('{data_url}') WHERE "
            f"{col} = '' HAVING n != {n};",
        )
        for col, n in stats["empty_strings"].items()
    )
    empty_example = empty_columns[0] if empty_columns else "icao_id"

    dup_keys = stats["dup_year_keys"]
    dup_text = (
        "Each (`locid`, `year`) pair occurs one time."
        if not dup_keys
        else (
            f"{len(dup_keys)} (`locid`, `year`) pair(s) occur more than one "
            "time: "
            + ", ".join(f"`{locid}` in {y} ({n} rows)" for locid, y, n in dup_keys)
            + ". The source workbook has these rows."
        )
    )
    dup_check = readme_lib.claim_check(
        "faa-by-year-duplicate-keys",
        f"SELECT count(*) AS n FROM (SELECT locid, year FROM "
        f"read_parquet('{by_year_url}') GROUP BY 1, 2 HAVING count(*) > 1) "
        f"HAVING n != {len(dup_keys)};",
    )

    hub_rows = stats["by_year_hub_not_primary"]
    hub_exception_text = (
        "In the by-year table, each row with a hub class has service level P."
        if not hub_rows
        else (
            f"In the by-year table, {len(hub_rows)} row(s) have a hub class "
            "and a service level that is not P: "
            + ", ".join(
                f"`{locid}` in {y} ({service}, {hub})"
                for locid, y, service, hub in hub_rows
            )
            + ". The builder takes the hub class from the all-cargo "
            "workbook where the all-enplanements workbook has none."
        )
    )
    hub_exception_check = readme_lib.claim_check(
        "faa-by-year-hub-not-primary",
        f"SELECT count(*) AS n FROM read_parquet('{by_year_url}') WHERE "
        "hub_class IS NOT NULL AND (service_level IS NULL OR service_level != 'P') "
        f"HAVING n != {len(hub_rows)};",
    )
    mismatch_text = (
        f" For {hub_mismatch:,} airport-year pair(s) in {y_min}-{y_max}, the "
        "two workbooks give different hub classes (measured at build time "
        "from the workbooks)."
        if hub_mismatch is not None else ""
    )

    cargo_no_enplan = ", ".join(
        f"{name} (`{locid}`)" for locid, name in stats["cargo_no_enplan"]
    ) or "none"
    county_unmatched = county_report["unmatched"]

    text = f"""# Agent guide: FAA airports

GeoParquet 1.1 with WKB points in OGC:CRS84 (longitude, latitude) and a
`bbox` covering column. Statistics are for FAA Calendar Year {year}.

- Points: `{data_url}`
- By year, no geometry: `{by_year_url}`

## Keys

| Column | Use |
|---|---|
| `locid` | FAA Location Identifier. Joins the point table to the by-year table. {"Unique in the point table." if stats["dup_locids"] == 0 else "Not unique in the point table."} |
| `county_geoid` | Census county GEOID. Joins to [us-census-tiger]({tiger_url}) counties. |

{dup_text}
{dup_check}

## Code lists

`service_level` and `hub_class` come from the FAA workbooks. The FAA
[source page]({PAGE_URL}) defines them: "S/L = Service Level - These are
Airport Categories (P = Primary, CS = Commercial Service, GA = General
Aviation)." and "Hub = Hub Size and applies to Commercial Service Airport
Categories (L = Large, M = Medium, S = Small, N = Nonhub Primary, and
None = All airports but Primary) based on total CY enplanements."

The FAA [Airport Categories]({CATEGORIES_URL}) page gives the thresholds:

- Commercial Service: "Publicly owned airports with at least 2,500
  annual enplanements and scheduled air carrier service (§47102(7))."
- Primary: "Primary airports are a commercial service airport with more
  than 10,000 annual enplanements (§47102(16))."
- Large Hub: "Receives 1 percent or more of the annual U.S. commercial
  enplanements".
- Medium Hub: "Receives 0.25 to 1.0 percent of the annual U.S. commercial
  enplanements".
- Small Hub: "Receives 0.05 to 0.25 percent of the annual U.S. commercial
  enplanements".
- Nonhub: "Receives less than 0.05 percent but more than 10,000 of the
  annual U.S. commercial enplanements".

The other code columns come from NTAD. The definitions below are from the
[NTAD Aviation Facilities data dictionary]({DATA_DICTIONARY_URL}). Each
table shows only the codes in this release.

`site_type_code` ("Landing Facility Type"):

{_code_table(stats, "site_type_code")}

`ownership_type_code` ("Owner type"):

{_code_table(stats, "ownership_type_code")}

`facility_use_code` ("Facility use code"):

{_code_table(stats, "facility_use_code")}

`arpt_status` ("Airport status code"):

{_code_table(stats, "arpt_status")}

`far_139_carrier_ser_code` ("Airport ARFF Certification Carrier Service
Code"):

{_code_table(stats, "far_139_carrier_ser_code")}

`far_139_type_code` ("Airport ARFF Certification Type Code"). The data
dictionary states: "{FAR_139_FORMAT}" and "{FAR_139_BLANK}" The catalog
does not decode this column further.

{_code_table(stats, "far_139_type_code")}

## Empty strings

These text columns hold an empty string, not NULL, where NTAD has no
value. Filter with `{empty_example} <> ''`, not with `IS NOT NULL`.

| Column | Rows with an empty string |
|---|---:|
{empty_rows}
{empty_checks}

## Source of each year in the by-year table

| Year | Rows | Rows with enplanements | Rows with landed weight | Values from | `service_level` and `hub_class` from | FAA pages |
|---|---:|---:|---:|---|---|---|
{_year_source_rows(stats)}

- Where an airport has a row in the two workbooks of a year, the name,
  city, state, region, service level and hub class come from the
  all-enplanements workbook. The all-cargo workbook supplies a value only
  where the all-enplanements workbook has none.{mismatch_text}
- {hub_exception_text}
{_derived_agents_lines(stats)}
- FAA links workbooks for earlier years on its
  [previous years page]({PREVIOUS_YEARS_URL}). This release does not read
  them.
{hub_exception_check}

## Quirks

- Enplanements are passenger boardings, not boardings plus
  deplanements. Cargo is the landed weight of all-cargo aircraft in
  pounds, not cargo tonnage.
- `enplanements` is NULL in {stats['n_no_enplan']:,} row(s) of the point
  table. Airports with all-cargo statistics and no enplanement row:
  {cargo_no_enplan}.
- {len(stats['cargo_zero_locids']):,} airport(s) have
  `cargo_landed_weight_lbs` = 0: {_locid_list(stats['cargo_zero_locids'])}.
  The all-cargo workbook reports this zero. It is not a missing value.
- `enplanements_pct_change` and `cargo_pct_change` are fractions, not
  percent values.
- FAA states the use of a year of data: "Passenger boarding and all-cargo
  data is collected for a full calendar year and is used in calculating
  airport categories and entitlements for the next full fiscal year (i.e.,
  Calendar Year 2025 data determines Fiscal Year 2027 category and
  funds)." ([source]({PAGE_URL}))
- `county_name` is the NTAD name. `county_geoid` comes from a
  point-in-polygon join to TIGER/Line {county_report['tiger_vintage']}
  counties. Of {county_report['points']:,} points,
  {county_unmatched['count']:,} are in no county polygon
  ({_locid_list(county_unmatched['examples'])}).
- {len(stats['no_coords_locids']):,} airport(s) have no NTAD record and a
  NULL geometry ({_locid_list(stats['no_coords_locids'])}).
- Geometry is OGC:CRS84 in degrees. For a distance in metres, run
  `SET geometry_always_xy = true;` and then use `ST_Distance_Sphere`.
  DuckDB 2.0 stops with an error if the setting is absent.

## Recipes

Airports with the most enplanements:

```sql
SELECT airport_name, state, enplanements
FROM read_parquet('{data_url}')
WHERE enplanements IS NOT NULL
ORDER BY enplanements DESC LIMIT 5;
```

Result:

| Airport | State | Enplanements |
|---|---|---:|
{top_enplan_rows}

Airports with the most all-cargo landed weight:

```sql
SELECT airport_name, state, cargo_landed_weight_lbs
FROM read_parquet('{data_url}')
WHERE is_cargo_airport
ORDER BY cargo_landed_weight_lbs DESC LIMIT 3;
```

Result:

| Airport | State | Landed weight (lbs) |
|---|---|---:|
{top_cargo_rows}

Airports by service level and hub class:

```sql
SELECT service_level, hub_class, count(*) AS airports
FROM read_parquet('{data_url}')
GROUP BY service_level, hub_class
ORDER BY service_level, hub_class;
```

History of one airport, {y_min} to {y_max}:

```sql
SELECT year, enplanements, cargo_landed_weight_lbs, service_level, hub_class
FROM read_parquet('{by_year_url}')
WHERE locid = '{example_locid}'
ORDER BY year;
```

Airports within 50 km of a point, with a `bbox` filter first:

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT airport_name, state, enplanements,
       round(ST_Distance_Sphere(geometry, ST_Point(-104.99, 39.74)) / 1000, 1) AS km
FROM read_parquet('{data_url}')
WHERE geometry IS NOT NULL
  AND bbox.xmin BETWEEN -106 AND -104 AND bbox.ymin BETWEEN 38.7 AND 40.7
  AND ST_Distance_Sphere(geometry, ST_Point(-104.99, 39.74)) < 50000
ORDER BY km;
```

## How this collection is built

[`tools/build_faa_nasr.py`]({BUILDER_URL}) reads the FAA workbooks of the
years in the table above. It finds each workbook column by its header
text. It reads all records of the BTS NTAD Aviation Facilities feature
service and joins them on the FAA Location Identifier. Where NTAD has
more than one record for an identifier, it prefers the record with site
type A. It adds `county_geoid` with a point-in-polygon join, sorts the
rows with `gpio sort hilbert`, and makes the PMTiles with `tylertoo`. At
the build, the FAA NASR page gave {coll['faa_airports:nasr_cycle']} as the
date of the current cycle.
The dataset request is [portolan-data issue 97]({DATASET_ISSUE_URL}).

## Related collections

- [us-census-tiger]({tiger_url}): the counties for `county_geoid` and
  `state_geoid`.
- [economy/qcew_county](../../economy/qcew_county/README.md): its
  `geoid` column holds the county code. Join it to `county_geoid`.
- [global-airports-catalog](https://data.source.coop/portolan-mirrors/global-airports-catalog/catalog.json):
  a different Portolan Mirrors catalog, titled "Global airports and
  airstrips".
"""
    (COLL_DIR / "AGENTS.md").write_text(text.strip() + "\n")


if __name__ == "__main__":
    import sys

    if "--docs-only" in sys.argv:
        docs()
    else:
        build()
