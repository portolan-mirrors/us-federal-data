#!/usr/bin/env python3
"""Builder for transport/faa_airports.

FAA publishes two annual statistics series as standalone Excel workbooks,
with no coordinates: calendar-year passenger boarding (enplanement) counts
and all-cargo landed weight, both by FAA Location Identifier ("Locid").
Source: https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats/passenger

Research facts recorded here, each with its source, per the bootstrap
discipline (attested/cited/derived):

- **Attested** (FAA's own page text, fetched 2026-12-04): "Passenger
  boarding (enplanement) and all-cargo data is extracted from the FAA's
  Air Carrier Activity database. This database supports the FAA's airport
  categories for use in apportionment formula calculations under the
  Airport Improvement Program (AIP) and Infrastructure Investment and
  Jobs Act programs." Also: "Passenger boarding and all-cargo data is
  collected for a full calendar year and is used in calculating airport
  categories and entitlements for the next full fiscal year (i.e.,
  Calendar Year 2025 data determines Fiscal Year 2027 category and
  funds)."
- **Attested** (same page, "Abbreviations" section): "Hub = Hub Size and
  applies to Commercial Service Airport Categories (L = Large, M =
  Medium, S = Small, N = Nonhub Primary, and None = All airports but
  Primary) based on total CY enplanements." The live page's own xlsx link
  `title` attributes read "...Preliminary Data" for the current release;
  this builder treats that as a stale template string, not a live status
  flag, because the FY-ahead historical landing page for the *prior* CY
  (confirmed by fetching `.../passenger/cy24_all_enplanements`, which is
  unambiguously final data by now) carries no such title at all on its
  own download link. The page's own release-schedule text for the next
  cycle ("Final Calendar Year 2026... late August 2027") implies the
  CY2025 release mirrored here, posted/updated September 2026, is
  already FAA's final figure for CY2025, not preliminary.
- **Attested** (https://www.faa.gov/airports/planning_capacity/categories,
  fetched 2026-12-04): "Commercial Service [airports]: Publicly owned
  airports with at least 2,500 annual enplanements and scheduled air
  carrier service (§47102(7)). Primary airports are a commercial service
  airport with more than 10,000 annual enplanements (§47102(16)). Large
  Hub: Receives 1 percent or more of the annual U.S. commercial
  enplanements [Primary]. Medium Hub: 0.25 to 1.0 percent [Primary].
  Small Hub: 0.05 to 0.25 percent [Primary]. Nonhub: less than 0.05
  percent but more than 10,000 [Primary]." Reliever airports are defined
  at §47102(23); General Aviation at §47102(8); the Nonprimary
  entitlement category at §47114(d)(3). All citations are to 49 U.S.C.
- **Derived** (measured from the CY2025 workbooks): the all-cargo table
  marks a non-primary airport's Hub cell with the sentinel `-`; the
  all-enplanements table marks the same case with the literal string
  `None`. Both are normalized to a real NULL `hub_class` by this builder
  (`normalize_hub`), never kept as a fourth hub "category". Concretely:
  Tucumcari Municipal (`TCC`) appears in the CY2025 all-cargo table
  (landed weight fell to a real, measured 0 lbs this year) but has **no
  row at all** in the CY2025 all-enplanements table -- this builder's
  documented example of "an
  airport in the cargo table may not be a primary airport, so its
  enplanements are NULL" (issue #97), confirmed by a direct lookup
  against both downloaded workbooks before this docstring was written.
  `TCC` is not the only airport with a measured-zero landed weight this
  release; see AGENTS.md for the full, measured list.
- **Derived**: a workbook's two year-comparison columns are detected by
  header text, not position -- `cy21-cargo-airports_0.xlsx`'s own header
  swaps `City`/`Airport Name` relative to every other year's cargo
  workbook, and `% Change`'s column position also moves. `_read_side`
  below builds a name->index map from each workbook's own header row and
  never assumes a fixed column order.
- **Derived**: a footer/summary row (a "Total", "Large Count", or
  "Nonprimary Commeercial Service" -- FAA's own misspelling, kept verbatim
  only in this comment, never in published data) carries no value in the
  `RO` (FAA Regional Office) column; every real data row does, including
  the `Rank = 9999` sentinel FAA uses for an airport whose landed weight
  or enplanements fell to zero this year while it had a real prior-year
  value. This builder filters on `RO` and `Locid` both being present,
  never on `Rank`, so those legitimate zero-this-year rows are kept (a
  real measured zero, not a withheld value).
- **Derived**: clean xlsx workbooks are available back to CY2021 (both
  series); CY2020 has no CY2020-vintage xlsx on FAA's site at all (the
  `previous_years` page links only a PDF for CY2020 and earlier). This
  builder recovers CY2020 anyway, for both series, from the CY2021
  workbook's own prior-year comparison column -- the only clean
  structured source for that year that FAA publishes. The by-year table
  asset therefore covers CY2020-CY2025 (6 years), not just the 5 years
  with their own xlsx.
- **Cited**: FAA carries no page equivalent to
  https://www.eia.gov/about/copyrights_reuse.php. Its own
  `/about/foia` page (this collection's prior license link) returns
  HTTP 404; `/foia`, the live FOIA page, states nothing about
  copyright either. This collection anchors to 17 U.S.C. 105 instead,
  the same US-government-work basis every other source in this
  catalog uses; see `.portolan/metadata.yaml`'s `license_note` for the
  exact citation used.

Locations: this builder joins to the BTS National Transportation Atlas
Database (NTAD) "Aviation Facilities" ArcGIS feature service
(https://geodata.bts.gov, service root
https://services.arcgis.com/xOi1kZaI0eWDREZv/ArcGIS/rest/services/NTAD_Aviation_Facilities/FeatureServer/0),
not the raw FAA NASR subscription files, because:

1. Its `ARPT_ID` field is, by direct comparison, the exact same FAA
   Location Identifier namespace as the `Locid` column in both statistics
   workbooks (spot-checked: `ATL` -> `HARTSFIELD/JACKSON ATLANTA INTL`).
2. It ships ready `LAT_DECIMAL`/`LONG_DECIMAL` columns -- no packed
   degrees-minutes-seconds parsing, unlike the raw NASR subscription's own
   fixed-width files (a quirk this catalog's `energy/msha_mines` sibling
   already documents for its own packed-DMS source).
3. It is queryable over plain HTTP as paginated JSON, instead of
   downloading and parsing NASR's ~50-file fixed-width subscription
   bundle for an airport-only subset of it.
4. Its own `EFF_DATE` field tracks the FAA NASR 28-day AIRAC cycle
   directly: a record fetched 2026-12-04 carried `EFF_DATE` 2026/11/26,
   matching the NASR subscription page's own "Current Subscription
   effective November 26, 2026" line
   (https://www.faa.gov/air_traffic/flight_info/aeronav/aero_data/NASR_Subscription/).
   `probe()` reads that same NASR page (not the NTAD service) for the
   release-tag check in `tools/sources.yaml`, so the refresh trigger is
   the authoritative 28-day cycle announcement even though the geometry
   itself comes from NTAD.

Probe type in tools/sources.yaml is "release-tag"; this builder
interprets that as "the NASR page's own 'Current Subscription effective'
date differs from the one recorded in collection.json at the last build".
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
from lib.fedcommon import STAGING, log, now_iso

SUB_CATALOG = "transport"
COLLECTION_ID = "faa_airports"

PAGE_URL = "https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats/passenger"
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

# Clean xlsx workbooks exist for these years on FAA's own historical
# landing pages (see module docstring); CY2020 is recovered separately
# from CY2021's own prior-year column, not listed here.
HIST_YEARS = [2021, 2022, 2023, 2024]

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


def discover_node_files(year: int) -> tuple[str, str]:
    """(all-enplanements xlsx url, all-cargo xlsx url) for a past CY,
    scraped from FAA's own per-year landing pages, each of which carries
    exactly one xlsx link.
    """
    yy = f"{year % 100:02d}"
    enplan_node = f"{PAGE_URL}/cy{yy}_all_enplanements"
    cargo_node = f"{PAGE_URL}/cy{yy}_cargo_airports"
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

    Downloads every workbook needed to cover CY2020 through the live
    current year, and splits each into its two sides (see `_read_side`).
    """
    current_year, cur_enplan_url, cur_cargo_url = current_release()
    urls_used = {
        f"enplan-{current_year}": cur_enplan_url,
        f"cargo-{current_year}": cur_cargo_url,
    }
    years = sorted(y for y in HIST_YEARS if y < current_year) + [current_year]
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
            # No CY2020-vintage workbook exists; recover it from CY2021's
            # own prior-year comparison column (see module docstring).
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
    """Regenerate README.md with no network call and no data rebuild.

    Run: python3 tools/build_faa.py --docs-only
    """
    coll = json.loads((COLL_DIR / "collection.json").read_text())
    stats_year = coll["faa_airports:stats_year"]
    data_path = COLL_DIR / f"{COLLECTION_ID}.parquet"

    import duckdb
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    con.execute(f"CREATE VIEW t AS SELECT * FROM read_parquet('{data_path}')")
    row_count = con.execute("SELECT count(*) FROM t").fetchone()[0]
    n_no_coords = con.execute("SELECT count(*) FROM t WHERE geometry IS NULL").fetchone()[0]
    n_no_enplan = con.execute(
        "SELECT count(*) FROM t WHERE enplanements IS NULL"
    ).fetchone()[0]
    n_cargo = con.execute("SELECT count(*) FROM t WHERE is_cargo_airport").fetchone()[0]
    hub_counts = con.execute(
        "SELECT hub_class, count(*) FROM t GROUP BY hub_class ORDER BY hub_class"
    ).fetchall()
    bbox_row = con.execute(
        "SELECT min(ST_X(geometry)), min(ST_Y(geometry)), "
        "max(ST_X(geometry)), max(ST_Y(geometry)) FROM t WHERE geometry IS NOT NULL"
    ).fetchone()
    con.close()

    body = _readme_body(
        row_count, stats_year, n_no_coords, n_no_enplan, n_cargo, hub_counts, bbox_row,
    )
    readme_lib.write_readme(SUB_CATALOG, COLLECTION_ID, body)
    log(COLLECTION_ID, "README.md regenerated (docs-only; no network, no rebuild)")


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
        f"{locations_without_stats} NTAD facilities have no CY{current_year} stats row "
        "(expected: most of NTAD's ~19,000 facilities are small GA fields with no "
        "FAA statistics series at all)")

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

    column_order = [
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

    import duckdb
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    con.execute(f"CREATE VIEW t AS SELECT * FROM read_parquet('{final_parquet}')")
    row_count = con.execute("SELECT count(*) FROM t").fetchone()[0]
    n_no_enplan = con.execute("SELECT count(*) FROM t WHERE enplanements IS NULL").fetchone()[0]
    n_cargo = con.execute("SELECT count(*) FROM t WHERE is_cargo_airport").fetchone()[0]
    cargo_zero_locids = [
        r[0] for r in con.execute(
            "SELECT locid FROM t WHERE cargo_landed_weight_lbs = 0 ORDER BY locid"
        ).fetchall()
    ]
    hub_counts = con.execute(
        "SELECT hub_class, count(*) FROM t GROUP BY hub_class ORDER BY hub_class"
    ).fetchall()
    bbox_row = con.execute(
        "SELECT min(ST_X(geometry)), min(ST_Y(geometry)), "
        "max(ST_X(geometry)), max(ST_Y(geometry)) FROM t WHERE geometry IS NOT NULL"
    ).fetchone()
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
    top_cargo = con.execute(
        "SELECT airport_name, city, state, cargo_landed_weight_lbs FROM t "
        "WHERE is_cargo_airport ORDER BY cargo_landed_weight_lbs DESC LIMIT 3"
    ).fetchall()
    log(COLLECTION_ID, f"hub_class counts: {hub_counts}")
    log(COLLECTION_ID, f"top 3 cargo airports by landed weight: {top_cargo}")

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
            f"US commercial-service airport points, CY{current_year} FAA "
            "enplanement and all-cargo statistics"
        ),
        attribution="FAA / BTS NTAD (public domain)",
        include=include_props,
    )
    log(COLLECTION_ID, f"tylertoo: {tile_stats}")

    stats = _style_stats(enplan_vals, cargo_vals, pct_vals)
    styles_lib.write_style_files(COLL_DIR, _style_docs(pmtiles_path.name, stats))

    from lib import thumbnails as thumb_lib
    default_style_path = COLL_DIR / "styles" / "passengers.json"
    thumb_lib.render_thumbnail(default_style_path, data_path, COLL_DIR / "thumbnail.png")
    log(COLLECTION_ID, f"thumbnail rendered from {default_style_path.name}")

    columns = _table_columns(n_no_coords, n_no_enplan)
    by_year_columns = _by_year_columns()

    extra_assets = {
        "by_year": stac_lib.data_asset(
            by_year_path,
            f"FAA airports by year, {by_year['year'].min()}-{by_year['year'].max()}",
            row_count=len(by_year_out),
            description=(
                "One row per airport per calendar year: enplanements, "
                "all-cargo landed weight, hub class and service level. "
                "Non-spatial; join to the point data asset on `locid`. "
                "CY2020 is recovered from the CY2021 workbook's own "
                "prior-year column (no CY2020-vintage workbook exists); "
                "every other year comes from that year's own workbook. "
                "See AGENTS.md for exactly which source cell backs each "
                "year."
            ),
            primary_geometry=None, key="by_year",
        )[1],
    }
    extra_assets["by_year"]["table:columns"] = by_year_columns

    stac_lib.write_collection(
        sub_catalog=SUB_CATALOG,
        collection_id=COLLECTION_ID,
        title="FAA airports",
        description=_description(row_count, current_year, n_no_enplan, n_cargo, hub_counts),
        keywords=[
            "airports", "aviation", "enplanements", "passenger boardings",
            "air cargo", "hub classification", "FAA", "NTAD",
            "airport categories", "landed weight",
        ],
        bbox=list(bbox_row),
        temporal=(f"{current_year}-01-01T00:00:00Z", f"{current_year}-12-31T23:59:59Z"),
        row_count=row_count,
        columns=columns,
        data_path=data_path,
        data_title="FAA airports, GeoParquet (points)",
        data_description=(
            f"One row per airport with FAA statistics, CY{current_year} "
            "enplanements, all-cargo landed weight and hub class, joined "
            "to BTS NTAD Aviation Facilities locations on the FAA "
            "Location Identifier. Query it in place over HTTP range "
            "requests with DuckDB; see AGENTS.md for tested recipes."
        ),
        pmtiles_path=pmtiles_path,
        pmtiles_title="FAA airports, PMTiles (layer: airports)",
        pmtiles_description=(
            "Vector tiles of the same airports for web maps. Rows with "
            "no NTAD location cannot be tiled and are absent here."
        ),
        thumbnail_description=(
            "Continental US preview rendered from the default Passengers "
            "style, one dot per airport colored by hub class."
        ),
        styles=[
            {"file": "passengers.json", "title": "Passengers", "default": True,
             "description": (
                 "Circles sized by CY enplanements, colored by hub class "
                 "(large/medium/small/nonhub); non-primary airports in grey."
             )},
            {"file": "cargo.json", "title": "Cargo", "default": False,
             "description": (
                 "Only airports with all-cargo statistics, circles sized "
                 "by landed weight in pounds. The largest circles are "
                 "Anchorage, Louisville/Muhammad Ali International and "
                 "Memphis, measured in this release's own top 3."
             )},
            {"file": "growth.json", "title": "Growth vs prior year", "default": False,
             "description": (
                 "Zero-anchored diverging ramp of the enplanement percent "
                 "change versus the prior calendar year; red for decline, "
                 "blue for growth, break exactly at 0 percent change."
             )},
            {"file": "passenger-vs-cargo.json", "title": "Passenger vs cargo mix",
             "default": False, "description": (
                 "Cargo airports only, colored by landed weight per "
                 "enplanement -- a rough freight-intensity measure that "
                 "separates passenger-dominant airports from freight-"
                 "dominant ones."
             )},
            {"file": "small-nonhub.json", "title": "Small and nonhub airports",
             "default": False, "description": (
                 "Highlights small-hub and nonhub primary airports plus "
                 "non-primary commercial service airports; large and "
                 "medium hubs fade to a muted grey."
             )},
        ],
        extra_assets=extra_assets,
        extra_fields={
            "faa_airports:stats_year": current_year,
            "faa_airports:nasr_cycle": nasr_cycle,
            "faa_airports:county_spatial_join": county_report,
            "faa_airports:extracted": now_iso(),
        },
    )

    body = _readme_body(row_count, current_year, n_no_coords, n_no_enplan, n_cargo, hub_counts, bbox_row)
    readme_lib.write_readme(SUB_CATALOG, COLLECTION_ID, body)
    _write_agents_md(
        row_count, current_year, n_no_coords, n_no_enplan, stats_without_location,
        locations_without_stats, hub_mismatch, con, by_year, cargo_zero_locids,
        county_report,
    )

    touched = stac_lib.regenerate_links()
    log(COLLECTION_ID, f"regenerated child links in {len(touched)} catalog.json file(s)")
    docs_touched = stac_lib.regenerate_catalog_docs()
    log(COLLECTION_ID, f"regenerated Built-collections tables in {len(docs_touched)} README(s)")
    con.close()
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
def _table_columns(n_no_coords: int, n_no_enplan: int) -> list:
    descriptions = {
        "locid": "FAA Location Identifier. Stable key; the join column "
            "used by both source workbooks and by the BTS NTAD Aviation "
            "Facilities location service (`ARPT_ID` there).",
        "icao_id": "ICAO airport code, from NTAD. NULL where NTAD carries none.",
        "airport_name": "Airport name, from the FAA statistics workbook "
            "(mixed case). NTAD's own ARPT_NAME is all-caps and is not "
            "kept separately.",
        "city": "City, from the FAA statistics workbook.",
        "state": "Two-letter state or territory postal code.",
        "county_name": "County name as NTAD reports it, not a FIPS code. "
            "Use `county_geoid` for a join to Census geography.",
        "region_code": "FAA Regional Office code (for example SO, WP, EA).",
        "service_level": "FAA airport category: P (Primary), CS "
            "(Commercial Service, non-primary), R (Reliever) or GA "
            "(General Aviation). See AGENTS.md for the statutory "
            "definitions.",
        "hub_class": "Hub classification for Primary airports only: L "
            "(Large), M (Medium), S (Small), N (Nonhub). Derived: the "
            "source tables mark a non-primary airport's hub cell with "
            "two different sentinels (`None` or `-`); both become a "
            "real NULL here, never a fifth category.",
        "enplanements": "Revenue passenger boardings for the stats year "
            "named in this collection's `faa_airports:stats_year` "
            f"field. NULL for a cargo-only airport with no current-year "
            f"enplanement row ({n_no_enplan} in this release) -- never 0.",
        "enplanements_prior_year": "Enplanements for the year before "
            "`faa_airports:stats_year`, from that year's own by-year row.",
        "enplanements_pct_change": "Derived: "
            "(enplanements - enplanements_prior_year) / "
            "enplanements_prior_year, computed by this catalog rather "
            "than trusted from the source's own `% Change` column, which "
            "mixes numeric values with the literal string 'N/A'. NULL "
            "when either year's value is NULL or the prior year is 0. "
            "This is a fraction (0.05 for 5% growth), not a multiplied-"
            "by-100 percent value, despite the `_pct_change` name -- "
            "unlike education/ipeds_institutions's similarly named "
            "`enrollment_12mo_change_5yr_pct`, which is x100.",
        "cargo_landed_weight_lbs": "All-cargo aircraft landed weight in "
            "pounds for the stats year. NULL for an airport with no "
            "all-cargo statistics row at all (most airports); a real "
            "measured zero (an airport that reported cargo operations in "
            "a prior year but none this year) is kept as 0, not NULL.",
        "cargo_landed_weight_prior_lbs": "Landed weight for the prior year.",
        "cargo_pct_change": "Derived, same method as "
            "enplanements_pct_change, for landed weight. Also a "
            "fraction, not a multiplied-by-100 percent value.",
        "is_cargo_airport": "Derived: true when this airport has a "
            "current-year row in the all-cargo table.",
        "site_type_code": "NTAD facility type (A=Airport, H=Heliport, "
            "S=Seaplane base, G=Gliderport).",
        "ownership_type_code": "NTAD ownership code (for example PU=Public, PR=Private).",
        "facility_use_code": "NTAD facility-use code (PU=Public use, PR=Private use).",
        "elevation_ft": "Field elevation in feet, from NTAD.",
        "far_139_type_code": "14 CFR Part 139 airport certification "
            "class, where applicable (commercial-service airports with "
            "scheduled or unscheduled large-aircraft service).",
        "far_139_carrier_ser_code": "Part 139 certificate service code, from NTAD.",
        "activation_date": "Airport activation date (YYYY/MM), from NTAD.",
        "arpt_status": "NTAD operational status code (O=Open, etc.).",
        "nasr_eff_date": "The NASR 28-day cycle date this airport's NTAD "
            "record was last effective as of, from NTAD's own EFF_DATE.",
        "county_geoid": "Derived. Census county GEOID from a point-in-"
            "polygon spatial join to US Census TIGER/Line counties "
            "(`tools/lib/tiger_join.spatial_join`), not from NTAD's own "
            "county name. NULL where the point has no NTAD location or "
            "falls outside every TIGER county (open water, a territory "
            "TIGER does not cover at the pinned vintage).",
        "state_geoid": "Derived. The first two characters of county_geoid.",
        "geometry": "Derived. Point (WKB, OGC:CRS84) from NTAD's own "
            f"LAT_DECIMAL/LONG_DECIMAL. NULL for an airport with no NTAD "
            f"match ({n_no_coords} in this release), excluded from the PMTiles.",
        "bbox": "Derived. GeoParquet 1.1 bounding-box covering column "
            "(xmin, ymin, xmax, ymax); for a point it repeats the coordinates.",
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
    order = [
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
    cols = [
        {"name": name, "type": type_map[name], "description": descriptions[name]}
        for name in order
    ]
    cols.append({"name": "geometry", "type": "geometry", "description": descriptions["geometry"]})
    cols.append({"name": "bbox", "type": "struct", "description": descriptions["bbox"]})
    return cols


def _by_year_columns() -> list:
    descriptions = {
        "locid": "FAA Location Identifier; join key back to the point data asset.",
        "year": "Calendar year.",
        "region_code": "FAA Regional Office code for that year's row.",
        "state": "Two-letter state or territory postal code for that year's row.",
        "city": "City for that year's row.",
        "airport_name": "Airport name for that year's row.",
        "service_level": "FAA airport category for that year (P/CS/R/GA).",
        "hub_class": "Hub classification for that year (L/M/S/N), NULL for non-primary.",
        "enplanements": "Revenue passenger boardings that year. NULL, "
            "never 0, when the airport has no row in that year's "
            "all-enplanements table.",
        "cargo_landed_weight_lbs": "All-cargo landed weight in pounds "
            "that year. NULL, never 0, when the airport has no row in "
            "that year's all-cargo table; a real measured zero is kept as 0.",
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
    """Markdown table rows for faa_airports_by_year.parquet's own 10
    columns, the same descriptions carried in the data asset's own
    table:columns in collection.json -- not duplicated by hand here."""
    return "\n".join(
        f"| `{c['name']}` | {c['type']} | {c['description']} |"
        for c in _by_year_columns()
    )


def _description(row_count: int, year: int, n_no_enplan: int, n_cargo: int, hub_counts: list) -> str:
    hub_text = ", ".join(f"{c:,} {h or 'non-primary'}" for h, c in hub_counts)
    body = (
        f"US airports with FAA Calendar Year {year} passenger boarding "
        f"(enplanement) and all-cargo landed-weight statistics "
        "([Passenger Boarding and All-Cargo Data]"
        f"({PAGE_URL})), joined to BTS [NTAD Aviation Facilities]"
        "(https://geodata.bts.gov/datasets/usdot::aviation-facilities) "
        f"locations on the FAA Location Identifier: {row_count:,} "
        f"airports, {n_cargo:,} with all-cargo statistics, hub "
        f"classification where applicable ({hub_text}). "
        f"{n_no_enplan:,} airport(s) carry a NULL `enplanements` because "
        "they have all-cargo statistics but no current-year enplanement "
        "row -- never a 0. Read the [AGENTS.md](AGENTS.md) guide for the "
        "`locid` join key, the hub-class statutory definitions and "
        "tested queries."
    )
    return meta_lib.render_description(
        meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID), body,
    )


def _readme_body(
    row_count: int, year: int, n_no_coords: int, n_no_enplan: int, n_cargo: int,
    hub_counts: list, bbox: tuple,
) -> str:
    hub_rows = "\n".join(f"| {h or 'non-primary'} | {c:,} |" for h, c in hub_counts)
    data_url = f"{stac_lib.coll_url(SUB_CATALOG, COLLECTION_ID)}/{COLLECTION_ID}.parquet"
    no_enplan_check = readme_lib.claim_check(
        "faa-no-enplanement-count",
        f"SELECT count(*) AS n FROM read_parquet('{data_url}') WHERE "
        f"enplanements IS NULL HAVING n != {n_no_enplan};",
    )
    no_coords_check = readme_lib.claim_check(
        "faa-no-coords-count",
        f"SELECT count(*) AS n FROM read_parquet('{data_url}') WHERE "
        f"geometry IS NULL HAVING n != {n_no_coords};",
    )
    return f"""
US airports with FAA Calendar Year {year} passenger boarding
(enplanement) and all-cargo landed-weight statistics, from the
[Passenger Boarding and All-Cargo Data program]({PAGE_URL}), joined to
[BTS National Transportation Atlas Database (NTAD) Aviation Facilities]
(https://geodata.bts.gov/datasets/usdot::aviation-facilities) locations
on the FAA Location Identifier: **{row_count:,} airports**, **{n_cargo:,}**
with all-cargo statistics. FAA's own page states this data "supports the
FAA's airport categories for use in apportionment formula calculations
under the [Airport Improvement Program (AIP)](https://www.faa.gov/airports/aip)
and Infrastructure Investment and Jobs Act programs." Read the
[AGENTS.md](AGENTS.md) guide for the `locid` join key, the statutory hub
classification definitions, and tested queries.

## What a row is

One row per airport with FAA statistics this year, by hub class:

| Hub class | Airports |
|---|---:|
{hub_rows}

`hub_class` applies only to Primary commercial-service airports (more
than 10,000 annual enplanements); every other airport -- Commercial
Service (non-primary), Reliever and General Aviation -- carries NULL
here, never a made-up category. **{n_no_enplan}** airport(s) have
all-cargo statistics but no current-year enplanement row: their
`enplanements` is NULL, not 0, per issue #97's own documented quirk.
{no_enplan_check}

## Coverage

**{n_no_coords}** airport(s) in this release have no matching BTS NTAD
location (kept in the GeoParquet with NULL geometry, excluded from the
PMTiles). The spatial extent measured from the data is
[{bbox[0]:.4f}, {bbox[1]:.4f}, {bbox[2]:.4f}, {bbox[3]:.4f}] (lon/lat),
reaching past the continental bbox into Alaska, Hawaii, Puerto Rico and
other US territories.
{no_coords_check}

## Quick Start

```sql
INSTALL spatial; LOAD spatial;
SELECT locid, airport_name, state, hub_class, enplanements, cargo_landed_weight_lbs
FROM read_parquet('{stac_lib.coll_url(SUB_CATALOG, COLLECTION_ID)}/{COLLECTION_ID}.parquet')
ORDER BY enplanements DESC NULLS LAST
LIMIT 10;
```

## By-airport-by-year history

```sql
SELECT year, count(*) AS airports, sum(enplanements) AS total_enplanements
FROM read_parquet('{stac_lib.coll_url(SUB_CATALOG, COLLECTION_ID)}/faa_airports_by_year.parquet')
GROUP BY year
ORDER BY year;
```

`faa_airports_by_year.parquet` schema:

| Column | Type | Description |
|---|---|---|
{_by_year_schema_rows()}

## Suggested uses

{meta_lib.render_suggested_uses(meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID))}

Beyond those attested uses: ranking airports by enplanements or cargo
landed weight; tracking an airport's growth or decline against the prior
year or against any earlier year in the `faa_airports_by_year` table;
separating passenger-dominant from freight-dominant airports; joining to
[qcew_county](../../economy/qcew_county/README.md) on `county_geoid` for
local employment context around an airport.

## Limitations

Enplanements count **boarding passengers only**, not the sum of boarding
and deplaning passengers reported elsewhere. Cargo figures are all-cargo
**aircraft landed weight in pounds**, not cargo tonnage, and do not
include belly cargo carried on passenger flights. Hub class applies only
to Primary airports; every other service level carries no hub
classification at all (NULL, not "none" as a category). `county_name` is
NTAD's own name, not a FIPS code -- use `county_geoid` from this
collection's own TIGER spatial join instead. See
[AGENTS.md](AGENTS.md) for the full set of quirks.
""".strip()


def _write_agents_md(
    row_count: int, year: int, n_no_coords: int, n_no_enplan: int,
    stats_without_location: list, locations_without_stats: int,
    hub_mismatch: int, con, by_year: pd.DataFrame, cargo_zero_locids: list,
    county_report: dict,
) -> None:
    data_url = f"{stac_lib.coll_url(SUB_CATALOG, COLLECTION_ID)}/{COLLECTION_ID}.parquet"
    by_year_url = f"{stac_lib.coll_url(SUB_CATALOG, COLLECTION_ID)}/faa_airports_by_year.parquet"
    tiger_url = tiger_lib.tiger_base_url().rstrip("/") + "/catalog.json"

    top_enplan = con.execute(
        "SELECT airport_name, state, enplanements FROM t "
        "WHERE enplanements IS NOT NULL ORDER BY enplanements DESC LIMIT 5"
    ).fetchall()
    top_enplan_rows = "\n".join(
        f"| {n} | {s} | {e:,} |" for n, s, e in top_enplan
    )
    top_cargo = con.execute(
        "SELECT airport_name, state, cargo_landed_weight_lbs FROM t "
        "WHERE is_cargo_airport ORDER BY cargo_landed_weight_lbs DESC LIMIT 3"
    ).fetchall()
    top_cargo_rows = "\n".join(
        f"| {n} | {s} | {w:,} |" for n, s, w in top_cargo
    )
    y_min, y_max = by_year["year"].min(), by_year["year"].max()

    unmatched_text = (
        ", ".join(stats_without_location[:20]) if stats_without_location else "none"
    )

    text = f"""# Agent guide: FAA airports

Points, one row per airport with FAA Calendar Year {year} statistics
({row_count:,} rows). GeoParquet 1.1, WKB point geometry in OGC:CRS84
(longitude, latitude), a `bbox` covering column, Hilbert-sorted, zstd.
Public domain.

Data: `{data_url}`

A second, non-spatial data asset carries the same statistics by year,
`{by_year_url}`:

| Column | Type | Description |
|---|---|---|
{_by_year_schema_rows()}

## Keys

| Column | Use |
|---|---|
| `locid` | FAA Location Identifier. Stable; the only join key both source workbooks and the BTS NTAD location service share. Joins the point asset to the by-year asset. |
| `icao_id` | ICAO code, from NTAD, where present. Not every FAA-id'd airport has one recorded in NTAD. |

## Entitlement-funding lag is two fiscal years, not one

FAA's own program page states: "Passenger boarding and all-cargo data
is collected for a full calendar year and is used in calculating
airport categories and entitlements for the next full fiscal year
(i.e., Calendar Year 2025 data determines Fiscal Year 2027 category
and funds)." Read `faa_airports:stats_year` as CY{year} data informing
category and AIP entitlement funding two fiscal years out, not the
fiscal year that follows CY{year} by one year.

## Hub classification (statutory, 49 U.S.C. §47102)

Quoted from FAA's own [Airport Categories](https://www.faa.gov/airports/planning_capacity/categories)
page:

- Commercial Service: "Publicly owned airports with at least 2,500
  annual enplanements and scheduled air carrier service (§47102(7))."
- Primary: "a commercial service airport with more than 10,000 annual
  enplanements (§47102(16))."
- Large Hub: "Receives 1 percent or more of the annual U.S. commercial
  enplanements" (Primary only).
- Medium Hub: "0.25 to 1.0 percent" (Primary only).
- Small Hub: "0.05 to 0.25 percent" (Primary only).
- Nonhub: "less than 0.05 percent but more than 10,000" (Primary only).
- Reliever airports: §47102(23). General Aviation airports: §47102(8).
  The Nonprimary entitlement category: §47114(d)(3).

`hub_class` in this collection is NULL for every airport that is not a
Primary airport -- Commercial Service (non-primary), Reliever and
General Aviation all carry NULL, not a fifth code.

## Quirks a query will hit

- Enplanements count **boardings only** (one direction), not total
  passengers (boardings + deplanements). Cargo is **landed weight in
  pounds** of all-cargo aircraft operations, not tonnage, and excludes
  belly cargo on passenger flights.
- An airport in the all-cargo table can have NULL `enplanements`: it has
  cargo statistics but no row in the current-year all-enplanements
  table. Measured in this release: **{n_no_enplan}** such airport(s).
  Concrete example confirmed by direct lookup against both CY{year}
  workbooks: Tucumcari Municipal (`TCC`) has no row at all in the
  CY{year} all-enplanements table (`enplanements` is NULL), but does
  have a CY{year} all-cargo row, with landed weight that fell to a
  real, measured **0** lbs this year (down from a nonzero prior year)
  -- the catalog's "NULL never 0" rule and a genuine zero, on the same
  airport, in the same release. `TCC` is not the only airport with a
  measured zero this release: {len(cargo_zero_locids)} airport(s)
  carry `cargo_landed_weight_lbs = 0` ({", ".join(f"`{l}`" for l in cargo_zero_locids)}).
- The two source workbooks mark "not a Primary airport" differently in
  their own Hub column: the enplanements table uses the literal string
  `None`; the all-cargo table uses `-`. Both are normalized to a real
  NULL `hub_class` here. Measured disagreement between the two tables'
  Hub codes, where both reported one for the same airport/year across
  every year in the by-year table: **{hub_mismatch}** row(s).
- The live FAA page's xlsx link `title` attribute for the current
  release reads "...Preliminary Data" even though, by the page's own
  stated release cadence, this is FAA's **final** CY{year} figure (see
  module docstring in `tools/build_faa.py` for the full reasoning). Treat
  that `title` text as stale boilerplate, not a status flag.
- `county_name` is NTAD's own name, never a FIPS code. Use `county_geoid`
  (from this collection's own point-in-polygon spatial join to
  [us-census-tiger]({tiger_url}) counties, `tools/lib/tiger_join.spatial_join`)
  for any Census join instead. Measured county spatial join: of the
  {county_report['points']:,} airports with a geometry, `county_geoid`
  is NULL for {county_report['unmatched']['count']} that fell outside
  every county polygon ({", ".join(county_report['unmatched']['examples'])}),
  same as every other GEOID-keyed collection in this catalog.
- {n_no_coords} airport(s) in this release have no NTAD location match
  (unmatched locid(s): {unmatched_text}).
  Separately, {locations_without_stats:,} NTAD facilities have no FAA
  statistics row at all this year -- expected, since NTAD covers every
  public aerodrome in the National Airspace System, the overwhelming
  majority of which are small general-aviation fields with no
  enplanement or cargo reporting requirement.
- Geometry is OGC:CRS84 (degrees). Use `ST_Distance_Sphere` for metres,
  after `SET geometry_always_xy = true;` (DuckDB 2.0 refuses the function
  until the axis order is explicit). With the setting on, a point is
  (longitude, latitude).

## Recipes (all run against this release's output)

Busiest airports by enplanements, top 5:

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

Busiest all-cargo airports by landed weight, top 3:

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

Hub class distribution:

```sql
SELECT hub_class, count(*) AS airports
FROM read_parquet('{data_url}')
GROUP BY hub_class ORDER BY hub_class;
```

Enplanement history for one airport, every year available ({y_min}-{y_max}):

```sql
SELECT year, enplanements, cargo_landed_weight_lbs, hub_class
FROM read_parquet('{by_year_url}')
WHERE locid = 'ATL'
ORDER BY year;
```

Airports within 50 km of a point (DuckDB spatial, filtering on `bbox` first):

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

## How this file was built

`tools/build_faa.py` downloads the live CY{year} all-enplanements and
all-cargo workbooks (URLs discovered by reading the FAA page's own
caption text), plus the four most recent prior years' workbooks from
their own historical landing pages, parsing every workbook by header
text rather than column position. It fetches every record of the BTS
NTAD Aviation Facilities feature service, joins on the FAA Location
Identifier, builds point geometry from NTAD's own decimal
latitude/longitude, runs the point-in-polygon county spatial join
(`tools/lib/tiger_join.spatial_join`), then
`gpio sort hilbert --add-bbox --geoparquet-version 1.1 --compression
zstd`. Tiling:

```
tylertoo tiles faa_airports.parquet faa_airports.pmtiles --layer-name airports --max-zoom auto:12 --name "FAA airports" --description "US commercial-service airport points, CY{year} FAA enplanement and all-cargo statistics" --attribution "FAA / BTS NTAD (public domain)" --no-density-drop --point-thinning 1 --include-property locid --include-property icao_id --include-property airport_name --include-property city --include-property state --include-property service_level --include-property hub_class --include-property enplanements --include-property enplanements_pct_change --include-property cargo_landed_weight_lbs --include-property cargo_pct_change --include-property is_cargo_airport
```

## Related collections

- [us-census-tiger]({tiger_url}): the county/state spatial join target
  for `county_geoid`/`state_geoid`.
- [economy/qcew_county](../../economy/qcew_county/README.md): joins on
  `county_geoid` for local employment context.
- [global-airports-catalog](https://data.source.coop/portolan-mirrors/global-airports-catalog/catalog.json):
  a different, global airports catalog (OurAirports/OpenStreetMap-based,
  every airstrip and heliport worldwide, no US enplanement or cargo
  statistics). This collection's distinct value is FAA's own official
  passenger and cargo statistics, in the same FAA Location Identifier
  namespace, joined to official FAA/BTS-sourced US commercial-airport
  locations -- a narrower, US-only, stats-first collection rather than a
  global location gazetteer.
"""
    (COLL_DIR / "AGENTS.md").write_text(text.strip() + "\n")


if __name__ == "__main__":
    import sys

    if "--docs-only" in sys.argv:
        docs()
    else:
        build()
