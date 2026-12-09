#!/usr/bin/env python3
"""Builder for public-lands/nps_parks.

Two live NPS sources, joined on the 4-letter NPS unit code:

- **Boundaries**: the NPS Land Resources Division's own ArcGIS FeatureServer,
  "NPS Land Resources Division Boundary and Tract Data Service"
  (https://services1.arcgis.com/fBc8EJBxQRMcHlei/arcgis/rest/services/
  NPS_Land_Resources_Division_Boundary_and_Tract_Data_Service/FeatureServer),
  layer 2 (`nps_boundary`), the unit-boundary polygons. Layer 1
  (`nps_tracts`, land ownership/inholdings, measured at 129,719 features) is
  linked but not mirrored (see this collection's AGENTS.md).
- **Visits**: the NPS IRMA Stats visitation API
  (`https://irmaservices.nps.gov/v3/rest/stats/visitation`), monthly
  recreation and non-recreation visitor counts per unit.

Research facts recorded here, each with its source, per the bootstrap
discipline (attested/cited/derived):

- **Attested** (the boundary FeatureServer's own item description, fetched
  2026-12-04): "This feature service depicts National Park Service tract
  and boundary data that was created by the Land Resources Division. NPS
  Director's Order #25 states: 'Land status maps will be prepared to
  identify the ownership of the lands within the authorized boundaries of
  the park unit... While these maps are the official record of the lands
  and acreage within the unit's authorized boundaries, they are not of
  survey quality and not intended to be used for survey purposes.' ...
  The boundary polygons represent the current legislated boundary of a
  given NPS unit. NPS does not necessarily have full fee ownership or hold
  another interest (easement, right of way, etc...) in all parcels
  contained within this boundary." This is this collection's "boundary is
  not ownership" quirk, straight from the producer.
- **Attested** (NPS's own disclaimer page, https://www.nps.gov/aboutus/disclaimer.htm,
  fetched 2026-12-04): material NPS produces is "generally considered in
  the public domain."
- **Derived** (measured 2026-12-04 against the live service): the boundary
  layer carries 437 polygon features over 429 distinct `UNIT_CODE` values;
  8 unit codes carry 2 features each (not duplicates — each pair is a
  distinct legally designated sub-area sharing one administrative unit
  code, for example `DENA` = "Denali National Park" + "Denali National
  Preserve", `GRSA` = "Great Sand Dunes National Park" +
  "...National Preserve"; AGENTS.md lists the designation pair of each
  code). `AreaID` is the unique key for a polygon feature; `UNIT_CODE` is
  not. 421 features carry `Status='Official'` and 16 carry
  `Status='Legacy'`; the service's own field metadata gives no definition
  of the distinction, so this collection reports the counts and does not
  guess at their meaning beyond what the item description above states
  about survey quality in general.
- **Derived** (measured 2026-12-04): the boundary service's native CRS is
  wkid 104145 ("Interactive Worldwide Pacific", chosen by NPS/Esri to avoid
  antimeridian splits across a dataset spanning Guam, American Samoa and
  CONUS); this builder requests `outSR=4326` at fetch time so every
  downstream file is plain OGC:CRS84, and checks (and logs, see `build()`)
  whether any individual feature's reprojected ring still crosses +/-180
  degrees of longitude.
- **Attested** (the service help page,
  https://irmaservices.nps.gov/v3/rest/stats/help, fetched 2026-12-08). The
  page documents `visitation?unitCodes={UNITCODES}&startMonth={STARTMONTH}
  &startYear={STARTYEAR}&endMonth={ENDMONTH}&endYear={ENDYEAR}` and
  `total/{year}`.
- **Derived** (`live_checks` measures it and writes the result, with the
  time of the check, into `nps:live_checks`). The count of units in the
  reply for `unitCodes=YELL`, for the singular `unitCode=YELL` and for no
  unit parameter, and the HTTP status of a call with no year parameter.
  The same function does a DNS lookup for each host of `metadata_url`.
  Run it alone with `--live-checks-only`. The response is XML. This
  builder gets all units in one call and sums the monthly rows for an
  annual figure.
- **Derived** (measured 2026-12-04, binary search over `startYear`/
  `endYear`): the earliest year with any data is 1979 (every year
  1904-1978 queried returns an empty `<ArrayOfVisitationData/>`); the
  latest complete year at build time is the current year minus one (this
  year's own data is not yet posted — matches the issue's "visits are
  annual, released early in the following year" note). 1979-2025 (the
  first vintage mirrored here) carries 193,696 monthly rows across 406
  distinct unit codes.
- **Derived** (measured 2026-12-04, set difference against the boundary
  layer's 429 unit codes): 8 units have visitation data but no boundary
  polygon in this service at all (`JOFK`, `KLSE`, `MAMC`, `NAVC`, `NCPC`,
  `NCPE`, `OKCI`, `PRPA` — all small historic sites/memorials); 31 units
  have a boundary polygon but no visitation row in 1979-2025 (mostly
  National Scenic/Historic Trails, Wild & Scenic Rivers and affiliated
  areas that NPS does not count recreation visits for the same way).
  Both groups are kept: the visits table keeps the 8 with no boundary
  (the issue's explicit instruction), and the boundary/joined-copy tables
  keep the 31 with no visits, as NULL metrics rather than dropped rows.

Probe type in tools/sources.yaml is "manual" (annual cadence,
workflow_dispatch only); `probe()` still does a real check: it compares
the latest year it can find data for against `nps:visitation_through_year`
already stamped into collection.json, so a human running it by hand learns
whether a new year's release is actually live.
"""
from __future__ import annotations

import json
import re
import socket
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET

import geopandas as gpd
import pandas as pd
from pyproj import Geod
from shapely.validation import make_valid

from lib import metadata as meta_lib
from lib import readme as readme_lib
from lib import stac as stac_lib
from lib import styles as styles_lib
from lib import thumbnails as thumb_lib
from lib import tiger_join as tiger_lib
from lib import tiles as tiles_lib
from lib.fedcommon import STAGING, log, now_iso

SUB_CATALOG = "public-lands"
COLLECTION_ID = "nps_parks"

BOUNDARY_SERVICE = (
    "https://services1.arcgis.com/fBc8EJBxQRMcHlei/arcgis/rest/services/"
    "NPS_Land_Resources_Division_Boundary_and_Tract_Data_Service/FeatureServer"
)
BOUNDARY_LAYER = 2  # nps_boundary
TRACT_LAYER = 1  # nps_tracts (linked, not mirrored)
VISITATION_URL = "https://irmaservices.nps.gov/v3/rest/stats/visitation"
EARLIEST_VISITATION_YEAR = 1979  # measured: 1904-1978 all return empty
# The unit code that `live_checks` sends to the IRMA Stats service.
LIVE_CHECK_UNIT = "YELL"

USER_AGENT = (
    "portolan-mirrors-us-federal-data "
    "(+https://github.com/portolan-mirrors/us-federal-data)"
)

STAGE = STAGING / "nps"
COLL_DIR = stac_lib.CATALOG / SUB_CATALOG / COLLECTION_ID

GEOD = Geod(ellps="WGS84")

# How many trailing years' seasonality drives the "peak month" style: recent
# enough to reflect current visitation patterns rather than a park's whole
# 1979-on history (a unit's season can shift, for example as a road or
# visitor center opens/closes).
SEASONALITY_WINDOW_YEARS = 10
CHANGE_WINDOW_YEARS = 10

MONTH_NAMES = {
    1: "January", 2: "February", 3: "March", 4: "April", 5: "May",
    6: "June", 7: "July", 8: "August", 9: "September", 10: "October",
    11: "November", 12: "December",
}

# Minimum geodesic overlap kept in the county crosswalk: 0.01 km^2 (1
# hectare). Below this, an overlap is reliably a boundary-snapping sliver
# between two independently digitized polygon sets (NPS's own boundary and
# TIGER's county lines never share a digitizing source), not a real
# administrative overlap; see AGENTS.md for the measured count this drops.
MIN_CROSSWALK_OVERLAP_KM2 = 0.01


def tiger_catalog_url() -> str:
    return tiger_lib.tiger_base_url().rstrip("/") + "/catalog.json"


# --- Fetching ---------------------------------------------------------
def _fetch(url: str) -> bytes:
    req = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(req, timeout=180) as resp:  # noqa: S310 - fixed https NPS URLs
        return resp.read()


def fetch_boundary() -> gpd.GeoDataFrame:
    """Every feature of the boundary layer, reprojected to OGC:CRS84.

    437 features measured at build time, all comfortably under the
    service's own 2,000-row page limit, so this is one request, not a
    paging loop. Cached under staging/nps/: a full fetch measured at
    ~165 seconds (the service streams the full-resolution ring detail for
    every feature, large for the biggest Alaska units), too slow to pay
    twice while iterating on the rest of this builder.
    """
    cache = STAGE / "boundary.geojson"
    if cache.exists() and cache.stat().st_size > 0:
        raw = json.loads(cache.read_text())
    else:
        url = (
            f"{BOUNDARY_SERVICE}/{BOUNDARY_LAYER}/query"
            "?where=1%3D1&outFields=*&outSR=4326&returnGeometry=true&f=geojson"
        )
        raw = json.loads(_fetch(url))
        if raw.get("properties", {}).get("exceededTransferLimit") or len(
            raw["features"]
        ) >= 2000:
            raise SystemExit(
                "boundary layer returned >=2000 features; this builder "
                "assumed one page (437 measured 2026-12-04) and needs a "
                "paging loop added if the service has grown past its own "
                "maxRecordCount"
            )
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(raw))
    gdf = gpd.GeoDataFrame.from_features(raw["features"], crs="EPSG:4326")
    log("nps_parks", f"fetched {len(gdf)} boundary feature(s)")
    return gdf


def fetch_tract_count() -> int:
    """Live feature count of the tract (ownership) layer, for docs only."""
    url = f"{BOUNDARY_SERVICE}/{TRACT_LAYER}/query?where=1%3D1&returnCountOnly=true&f=json"
    return json.loads(_fetch(url))["count"]


def fetch_visitation(start_year: int, end_year: int) -> pd.DataFrame:
    """Every monthly visitation row for `start_year`-`end_year`, long rows.

    One request for the whole range (confirmed: the endpoint has no
    pagination and no working unit filter, so there is nothing to loop
    over). Parses the WCF-style XML directly with ElementTree. Cached
    under staging/nps/ by year range, same reasoning as fetch_boundary.
    """
    cache = STAGE / f"visitation_{start_year}_{end_year}.xml"
    if cache.exists() and cache.stat().st_size > 0:
        raw = cache.read_bytes()
    else:
        url = f"{VISITATION_URL}?startYear={start_year}&endYear={end_year}"
        raw = _fetch(url)
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(raw)
    root = ET.fromstring(raw)
    ns = re.match(r"\{(.*)\}", root.tag)
    ns_uri = ns.group(1) if ns else ""

    def tag(name: str) -> str:
        return f"{{{ns_uri}}}{name}" if ns_uri else name

    rows = []
    for el in root.findall(tag("VisitationData")):
        rows.append({
            "unit_code": el.findtext(tag("UnitCode")),
            "unit_name": el.findtext(tag("UnitName")),
            "year": int(el.findtext(tag("Year"))),
            "month": int(el.findtext(tag("Month"))),
            "recreation_visitors": int(el.findtext(tag("RecreationVisitors"))),
            "non_recreation_visitors": int(el.findtext(tag("NonRecreationVisitors"))),
        })
    df = pd.DataFrame(rows)
    log("nps_parks", f"fetched {len(df)} monthly visitation row(s), "
        f"{start_year}-{end_year}")
    return df


def _host_resolves(host: str) -> bool:
    """True if a DNS lookup finds an address for `host`."""
    try:
        socket.getaddrinfo(host, 443)
    except socket.gaierror:
        return False
    return True


def _visitation_reply(query: str) -> tuple[int, int]:
    """(HTTP status, count of distinct unit codes) for one call to the
    visitation endpoint with `query` as its query string."""
    req = Request(f"{VISITATION_URL}?{query}", headers={"User-Agent": USER_AGENT})
    try:
        with urlopen(req, timeout=180) as resp:  # noqa: S310 - fixed https NPS URL
            status, raw = resp.status, resp.read()
    except HTTPError as exc:
        return exc.code, 0
    units = {
        el.text for el in ET.fromstring(raw).iter()
        if el.tag.rsplit("}", 1)[-1] == "UnitCode"
    }
    return status, len(units)


def live_checks(hosts: list, year: int) -> dict:
    """The network facts that the documentation states, with the time of
    the check.

    One DNS lookup for each host of `metadata_url`. Four calls to the
    IRMA Stats visitation endpoint for `year`: with the documented
    `unitCodes` parameter, with the singular `unitCode`, with no unit
    parameter, and with `unitCodes` and no year.
    """
    years = f"startYear={year}&endYear={year}"
    unit = LIVE_CHECK_UNIT
    return {
        "checked": now_iso(),
        "metadata_url_hosts": [
            {"host": host, "resolves": _host_resolves(host)} for host in hosts
        ],
        "irma_stats": {
            "unit_code": unit,
            "year": year,
            "units_with_unit_codes_parameter":
                _visitation_reply(f"unitCodes={unit}&{years}")[1],
            "units_with_unit_code_parameter":
                _visitation_reply(f"unitCode={unit}&{years}")[1],
            "units_with_no_unit_parameter": _visitation_reply(years)[1],
            "status_with_no_year_parameter":
                _visitation_reply(f"unitCodes={unit}")[0],
        },
    }


def latest_complete_year() -> int:
    """The latest year the live API actually has data for.

    Probes downward from the current calendar year (the service returns an
    empty result for a year it has nothing for, confirmed via the 2026
    probe during research — see this module's docstring), so a build run
    in any future year still finds the right vintage with no hardcoded
    year.
    """
    year = date.today().year
    while year >= EARLIEST_VISITATION_YEAR:
        df = fetch_visitation(year, year)
        if len(df):
            return year
        year -= 1
    raise SystemExit("no visitation data found in any year back to "
                      f"{EARLIEST_VISITATION_YEAR}")


# --- probe --------------------------------------------------------------
def probe() -> bool:
    """True when a newer visitation year is live than collection.json records."""
    coll_path = COLL_DIR / "collection.json"
    if not coll_path.is_file():
        log(COLLECTION_ID, "no collection.json yet; due=True")
        return True
    recorded = json.loads(coll_path.read_text()).get(
        "nps:visitation_through_year"
    )
    live = latest_complete_year()
    due = recorded is None or live > recorded
    log(COLLECTION_ID, f"live latest year {live}; recorded "
        f"{recorded}; due={due}")
    return due


# --- Derived per-unit metrics -------------------------------------------
def _geodesic_area_km2(geom) -> float:
    """Geodesic area in km^2, via pyproj on WGS84 geometry.

    Not a projected-CRS area: this collection's polygons span Guam to
    Puerto Rico, so no single projected CRS stays low-distortion
    everywhere, while a geodesic (ellipsoidal) calculation is exact at any
    longitude. `shapely`'s own `.area` on WGS84 coordinates would return
    square degrees, which is not an area at all.
    """
    if geom is None or geom.is_empty:
        return 0.0
    area, _perimeter = GEOD.geometry_area_perimeter(geom)
    return abs(area) / 1e6


def _crosses_antimeridian(geom) -> bool:
    """True if `geom`'s own bounding box spans both > +170 and < -170 deg
    longitude, a signal (not a proof) that a ring was not split at +/-180
    after the service's own reprojection to OGC:CRS84.
    """
    if geom is None or geom.is_empty:
        return False
    minx, _miny, maxx, _maxy = geom.bounds
    return minx < -170 and maxx > 170


def _annual_totals(visits: pd.DataFrame) -> pd.DataFrame:
    """unit_code, year -> summed recreation_visitors across whatever months
    are present for that unit/year (every unit reports all 12 most years;
    this does not assume 12 and does not pad a missing month with 0)."""
    return (
        visits.groupby(["unit_code", "year"], as_index=False)
        ["recreation_visitors"].sum()
    )


def _peak_month(visits: pd.DataFrame, latest_year: int, window_years: int) -> pd.DataFrame:
    """unit_code -> (peak_month, peak_month_name), the calendar month with
    the most total recreation_visitors summed over the trailing
    `window_years` (inclusive of `latest_year`). NULL for a unit with zero
    recreation visitors in every one of those months (it has rows, all
    zero, or no rows at all) — a tie keeps the lower month number, which
    pandas' `idxmax` already does (first occurrence).
    """
    start = latest_year - window_years + 1
    recent = visits[(visits["year"] >= start) & (visits["year"] <= latest_year)]
    by_month = (
        recent.groupby(["unit_code", "month"])["recreation_visitors"]
        .sum().reset_index()
    )
    totals = by_month.groupby("unit_code")["recreation_visitors"].sum()
    has_any = totals[totals > 0].index
    idx = (
        by_month[by_month["unit_code"].isin(has_any)]
        .sort_values(["unit_code", "recreation_visitors", "month"],
                     ascending=[True, False, True])
        .groupby("unit_code").first()
    )
    out = idx[["month"]].rename(columns={"month": "peak_month"}).reset_index()
    out["peak_month_name"] = out["peak_month"].map(MONTH_NAMES)
    return out


def _build_metrics(visits: pd.DataFrame, latest_year: int) -> pd.DataFrame:
    """One row per unit_code with every derived visits metric the joined
    copy and its styles use. NULL (not 0) wherever a unit has no data for
    that specific calculation."""
    annual = _annual_totals(visits)
    latest = annual[annual["year"] == latest_year][
        ["unit_code", "recreation_visitors"]
    ].rename(columns={"recreation_visitors": "visits_latest_year"})

    baseline_year = latest_year - CHANGE_WINDOW_YEARS
    baseline = annual[annual["year"] == baseline_year][
        ["unit_code", "recreation_visitors"]
    ].rename(columns={"recreation_visitors": "visits_baseline_year"})

    out = latest.merge(baseline, on="unit_code", how="outer")
    out["visits_change_10yr_pct"] = None
    has_both = out["visits_latest_year"].notna() & out["visits_baseline_year"].notna()
    nonzero_base = has_both & (out["visits_baseline_year"] > 0)
    out.loc[nonzero_base, "visits_change_10yr_pct"] = (
        (out.loc[nonzero_base, "visits_latest_year"]
         - out.loc[nonzero_base, "visits_baseline_year"])
        / out.loc[nonzero_base, "visits_baseline_year"] * 100
    )

    peak = _peak_month(visits, latest_year, SEASONALITY_WINDOW_YEARS)
    out = out.merge(peak, on="unit_code", how="outer")
    return out


# --- County crosswalk (polygon overlap, not a GEOID match) ----------------
def build_county_crosswalk(boundary: gpd.GeoDataFrame) -> pd.DataFrame:
    """unit_code x county_geoid overlap table, by real polygon intersection.

    A unit can overlap more than one county, so one `county_geoid` column
    cannot hold the relation. This function builds a many-to-many table
    from the polygon overlap. AGENTS.md states the measured count of units
    with more than one county.

    Dissolves `boundary` to one geometry per `unit_code` first (so the 8
    two-polygon units contribute one crosswalk row per overlapping county,
    not two), then uses each TIGER county's spatial index to find only the
    unit/county pairs whose bounding boxes touch before computing an exact
    intersection, rather than a full `O(units x counties)` overlay.
    """
    import pyarrow.parquet as pq

    dissolved = boundary.dissolve(by="unit_code", as_index=False)[
        ["unit_code", "geometry"]
    ]
    dissolved["geometry"] = dissolved["geometry"].apply(make_valid)
    unit_area_km2 = {
        code: _geodesic_area_km2(geom)
        for code, geom in zip(dissolved["unit_code"], dissolved["geometry"])
    }

    county_path = tiger_lib.cached_geometry_path("county")
    available = set(pq.ParquetFile(county_path).schema_arrow.names)
    name_col = "NAMELSAD" if "NAMELSAD" in available else "NAME"
    counties = gpd.read_parquet(
        county_path, columns=["GEOID", name_col, "geometry"]
    ).to_crs(dissolved.crs)
    if name_col != "NAMELSAD":
        counties = counties.rename(columns={name_col: "NAMELSAD"})
    counties["geometry"] = counties["geometry"].apply(make_valid)
    sindex = counties.sindex

    rows = []
    dropped = 0
    for unit_code, geom in zip(dissolved["unit_code"], dissolved["geometry"]):
        candidates = sindex.query(geom, predicate="intersects")
        for i in candidates:
            county_geom = counties.geometry.iloc[i]
            inter = geom.intersection(county_geom)
            if inter.is_empty:
                continue
            overlap_km2 = _geodesic_area_km2(inter)
            if overlap_km2 < MIN_CROSSWALK_OVERLAP_KM2:
                dropped += 1
                continue
            rows.append({
                "unit_code": unit_code,
                "county_geoid": counties["GEOID"].iloc[i],
                "county_name": counties["NAMELSAD"].iloc[i],
                "overlap_area_km2": round(overlap_km2, 4),
                "overlap_share_of_unit": round(
                    overlap_km2 / unit_area_km2[unit_code], 4
                ) if unit_area_km2[unit_code] else None,
            })
    out = pd.DataFrame(rows).sort_values(
        ["unit_code", "overlap_area_km2"], ascending=[True, False]
    ).reset_index(drop=True)
    out.attrs["dropped_slivers"] = dropped
    log(COLLECTION_ID, f"county crosswalk: {len(out)} unit/county overlap "
        f"row(s) across {out['unit_code'].nunique()} unit(s) and "
        f"{out['county_geoid'].nunique()} county/county-equivalent(s), "
        f"after dropping {dropped} overlap(s) under "
        f"{MIN_CROSSWALK_OVERLAP_KM2} km2")
    return out


# --- Normalize boundary --------------------------------------------------
def _write_geoparquet(gdf: gpd.GeoDataFrame, out: Path) -> str:
    """Write `gdf` as GeoParquet 1.1 with a bbox covering column, natively.

    Same choice `tools/lib/tiger_join.py`'s own `_write_geoparquet` makes
    and documents at length: at this row count (hundreds, not millions)
    gpio's post-write stats pass is both unnecessary (no spatial-filter
    pushdown benefit at this scale) and, measured on this catalog's own
    county-joined copies, prone to a fixed 256 MB DuckDB OOM independent
    of host RAM. geopandas' own `to_parquet(write_covering_bbox=True)`
    computes the same 1.1 bbox covering column and valid metadata directly.
    The rows are then reordered along a Hilbert curve
    (``lib.tiles.hilbert_resort``), which rashid's PTL-DAT-006 measures.
    """
    gdf.to_parquet(
        out, write_covering_bbox=True, schema_version="1.1.0",
        compression="zstd", compression_level=15,
    )
    tiles_lib.hilbert_resort(out)
    return (
        f"{len(gdf)} rows written via geopandas.to_parquet (no gpio), "
        "then reordered along a Hilbert curve"
    )


def _epoch_ms_to_date(value) -> str | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    return datetime.fromtimestamp(value / 1000, tz=timezone.utc).date().isoformat()


def normalize_boundary(raw: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """The fetched boundary layer, renamed to snake_case with derived
    area columns, ArcGIS-housekeeping fields dropped.

    `CreationDate`/`Creator`/`Editor` are unpopulated (`None`) on every one
    of the 437 features measured 2026-12-04; this builder asserts that and
    raises rather than silently keep dropping them if a future service
    revision starts populating one — invented silence is exactly what this
    catalog's AGENTS.md warns against. `EditDate` is populated on exactly
    1 of 437 features (`MALL`, National Mall) and there equals `DATE_EDIT`
    exactly, so it is dropped too, as redundant rather than empty.
    `GlobalID` is populated on every feature (an ArcGIS-internal GUID) but
    dropped as not useful to a reader: `area_id` is this collection's own
    stable per-polygon key.
    """
    always_empty = ["CreationDate", "Creator", "Editor"]
    populated = [c for c in always_empty if raw[c].notna().any()]
    if populated:
        raise SystemExit(
            f"boundary layer field(s) {populated} are no longer always-empty "
            "as measured 2026-12-04; update normalize_boundary to decide "
            "whether to keep them instead of silently dropping real data"
        )
    edit_date_mismatch = raw.loc[
        raw["EditDate"].notna() & (raw["EditDate"] != raw["DATE_EDIT"]),
    ]
    if len(edit_date_mismatch):
        raise SystemExit(
            f"{len(edit_date_mismatch)} feature(s) now have an EditDate "
            "that disagrees with DATE_EDIT (measured 2026-12-04: only 1 "
            "feature had EditDate populated at all, and it matched "
            "DATE_EDIT exactly); update normalize_boundary before dropping "
            "EditDate as redundant"
        )
    gdf = raw.drop(columns=[*always_empty, "EditDate", "GlobalID"]).rename(columns={
        "OBJECTID": "objectid", "UNIT_CODE": "unit_code",
        "UNIT_NAME": "unit_name", "DATE_EDIT": "date_edit",
        "STATE": "state", "REGION": "region", "UNIT_TYPE": "unit_type",
        "METADATA": "metadata_url", "PARKNAME": "parkname",
        "AreaID": "area_id", "Status": "status",
        "IRMAReference": "irma_reference",
    })
    gdf = gdf.drop(columns=["Shape__Area", "Shape__Length"])
    gdf["date_edit"] = gdf["date_edit"].map(_epoch_ms_to_date)
    gdf["area_km2"] = gdf.geometry.map(_geodesic_area_km2)
    gdf["area_acres"] = gdf["area_km2"] * 247.10538

    order = [
        "objectid", "area_id", "unit_code", "unit_name", "parkname",
        "unit_type", "state", "region", "status", "date_edit",
        "metadata_url", "irma_reference", "area_km2", "area_acres",
        "geometry",
    ]
    gdf = gpd.GeoDataFrame(gdf[order], geometry="geometry", crs=raw.crs)
    gdf = gdf.sort_values("unit_code").reset_index(drop=True)
    return gdf


# --- Map styles: GREENS family, distinct from this catalog's other hues --
# Sequential: a different 6-step green ramp than economy/bea_regional_accounts'
# per-capita-income style (ColorBrewer Greens), so the two collections'
# cards do not look identical at a glance despite sharing a hue family.
SEQ_GREENS = ["#eef4e2", "#cfe3b0", "#a8cc7e", "#7cae4e", "#4f8a2c", "#2a5c12"]
NO_DATA_GREY = "#5b5f66"

# Diverging visit-change ramp: brown (shrinking) to green (growing),
# zero-anchored via styles_lib.diverging_edges. Distinct from
# bea_regional_accounts' teal-to-maroon real-GDP-growth ramp.
CHANGE_NEG_COLORS = ["#6b4423", "#9c6b3f", "#cbb08a"]
CHANGE_POS_COLORS = ["#bfe3a0", "#7ab648", "#2a5c12"]

# Unit-type categorical (22 measured UNIT_TYPE values; see AGENTS.md), kept
# within green/teal/olive hues so the legend still reads as one family even
# with this many classes.
UNIT_TYPE_COLORS = [
    ("National Parks", "#1b5e20"),
    ("National Monuments", "#2e7d32"),
    ("National Historical Parks", "#388e3c"),
    ("National Historic Sites", "#66bb6a"),
    ("National Memorials", "#81c784"),
    ("National Recreation Areas", "#00897b"),
    ("National Preserves", "#43a047"),
    ("National Seashores", "#26a69a"),
    ("National Lakeshores", "#00796b"),
    ("National Battlefields", "#558b2f"),
    ("National Battlefield Parks", "#7cb342"),
    ("National Battlefield Sites", "#9ccc65"),
    ("National Military Parks", "#33691e"),
    ("National Rivers", "#004d40"),
    ("National Wild & Scenic Rivers", "#00695c"),
    ("National Scenic Trails", "#827717"),
    ("National Trails System", "#afb42b"),
    ("Parkways", "#9e9d24"),
    ("International Historic Sites", "#c0ca33"),
    ("National Reserves", "#cddc39"),
    ("Other Designations", "#8bc34a"),
    ("Affiliated Areas", "#a5d6a7"),
]

# Peak-month categorical: a 12-step cycle through the same green family,
# winter (deep green) through midsummer (yellow-green) and back.
MONTH_COLORS = [
    (1, "#1a3409"), (2, "#1f4d2e"), (3, "#2e7d32"), (4, "#4caf50"),
    (5, "#81c784"), (6, "#c5e1a5"), (7, "#dce775"), (8, "#d4e157"),
    (9, "#afb42b"), (10, "#827717"), (11, "#4e5d1e"), (12, "#33691e"),
]
MONTH_NAME_COLORS = [(MONTH_NAMES[m], c) for m, c in MONTH_COLORS]


def _quantile_edges(values: pd.Series, colors: list, qs=(0.10, 0.30, 0.50, 0.70, 0.90)) -> tuple[list, list]:
    vals = values.dropna()
    vals = vals[vals.apply(lambda v: v not in (float("inf"), float("-inf")))]
    breaks = [round(float(vals.quantile(q)), 4) for q in qs]
    edges = [(None, colors[0])] + list(zip(breaks, colors[1:]))
    return edges, breaks


def measured_breaks(joined: pd.DataFrame) -> dict:
    """Every named style's measured edges, from this release's own joined
    copy — never hand-typed, same discipline as bea_regional_accounts'
    `_measured_breaks`."""
    visits_per_km2_edges, visits_per_km2_breaks = _quantile_edges(
        joined["visits_per_km2"], SEQ_GREENS,
    )
    log_area = joined["area_km2"].map(
        lambda v: None if v is None or v <= 0 else __import__("math").log10(v)
    )
    area_edges, area_breaks = _quantile_edges(log_area, SEQ_GREENS)
    change_vals = joined["visits_change_10yr_pct"].dropna()
    change_edges, change_breaks = styles_lib.diverging_edges(
        change_vals, CHANGE_NEG_COLORS, CHANGE_POS_COLORS, round_to=1,
    )
    return {
        "visits_per_km2_edges": visits_per_km2_edges,
        "visits_per_km2_breaks": visits_per_km2_breaks,
        "area_log10_edges": area_edges,
        "area_log10_breaks": area_breaks,
        "visits_change_10yr_pct_edges": change_edges,
        "visits_change_10yr_pct_breaks": change_breaks,
    }


def _style_docs(pmtiles_name: str, stats: dict) -> dict:
    """The 5 named styles the issue asks for, each a fill+circle pair so a
    collapsed polygon (TILING_DEFAULTS' `--collapse`, every sparse small
    unit at coarse zoom) still renders as its own point.
    """
    match, step = styles_lib.match, styles_lib.step
    fill, circle = styles_lib.fill_layer, styles_lib.circle_layer
    source_id = "parks"
    layer = "parks"
    portolan_collection = f"{SUB_CATALOG}/{COLLECTION_ID}"
    attribution = "NPS Land Resources Division / NPS Stats (public domain)"

    def doc(name: str, layers: list) -> dict:
        return styles_lib.style_doc(
            pmtiles_name, name, layers, attribution, source_id=source_id,
            portolan_collection=portolan_collection,
        )

    def plain(name: str, color) -> dict:
        return doc(name, [
            fill(layer, source_id, layer, color=color),
            circle(layer + "-pt", source_id, layer, color=color, radius=3,
                   collapsed=True),
        ])

    def with_nulls(name: str, field: str, edges: list) -> dict:
        color = step(field, edges[0][1], edges[1:])
        has = ["has", field]
        not_has = ["!", has]
        return doc(name, [
            fill(layer + "-nodata", source_id, layer, color=NO_DATA_GREY, filter_=not_has),
            circle(layer + "-nodata-pt", source_id, layer, color=NO_DATA_GREY, radius=3,
                   filter_=not_has, collapsed=True),
            fill(layer, source_id, layer, color=color, filter_=has),
            circle(layer + "-pt", source_id, layer, color=color, radius=3,
                   filter_=has, collapsed=True),
        ])

    unit_type = plain("Unit type", match(
        "unit_type", UNIT_TYPE_COLORS, fallback=NO_DATA_GREY,
    ))

    visits_per_km2 = with_nulls(
        "Recreation visits per km2", "visits_per_km2",
        stats["visits_per_km2_edges"],
    )

    visit_change = with_nulls(
        f"{CHANGE_WINDOW_YEARS}-year visit change", "visits_change_10yr_pct",
        stats["visits_change_10yr_pct_edges"],
    )

    seasonality = plain("Peak visitation month", match(
        "peak_month_name", MONTH_NAME_COLORS, fallback=NO_DATA_GREY,
    ))

    area_color = step(
        "area_km2_log10", stats["area_log10_edges"][0][1],
        stats["area_log10_edges"][1:],
    )
    area = plain("Unit area (log scale)", area_color)

    return {
        "unit-type.json": unit_type,
        "visits-per-km2.json": visits_per_km2,
        "visit-change-10yr.json": visit_change,
        "seasonality.json": seasonality,
        "area.json": area,
    }


def _style_asset_docs(stats: dict) -> list:
    """The 5 named styles' STAC asset metadata (title/description/default),
    matching the filenames `_style_docs` writes."""
    latest_year = stats["latest_year"]
    return [
        {"file": "unit-type.json", "title": "Unit type", "default": True,
         "description": (
             "Categorical by NPS's own unit-type designation "
             f"({stats['n_unit_types']} distinct values in this release), "
             "green/teal/olive hues."
         )},
        {"file": "visits-per-km2.json", "title": "Recreation visits per km2",
         "default": False, "description": (
             f"{latest_year} recreation visits divided by boundary area, "
             "sequential green, 6 buckets at measured quantile breaks; "
             "grey where a unit has no visitation data for "
             f"{latest_year}."
         )},
        {"file": "visit-change-10yr.json",
         "title": f"{CHANGE_WINDOW_YEARS}-year visit change", "default": False,
         "description": (
             f"Percent change in recreation visits, {stats['baseline_year']}"
             f"-{latest_year}, diverging brown (shrinking) to green "
             "(growing), zero-anchored: every brown shade lost visits, "
             "every green shade held steady or grew; grey where either "
             "year has no data or the baseline year is 0."
         )},
        {"file": "seasonality.json", "title": "Peak visitation month",
         "default": False, "description": (
             "Categorical: the calendar month with the most recreation "
             f"visits over the trailing {SEASONALITY_WINDOW_YEARS} years, "
             "one color per month, cycling through the same green family. "
             f"Grey ({stats['n_peak_null']} units, measured) where a unit "
             "has NO visitation row at all in that window, not a reported "
             f"zero: {stats['n_peak_null_never']} never have a visitation "
             f"row in this release, and {stats['n_peak_null_stopped']} "
             "(for example "
             f"{', '.join(stats['peak_null_stopped_units'][:3]) or 'none'}) "
             "have historical rows that stopped before the window."
         )},
        {"file": "area.json", "title": "Unit area (log scale)",
         "default": False, "description": (
             "Sequential green, 6 buckets at measured quantile breaks of "
             "log10(area_km2). The "
             "PMTiles carry a tiling-only `area_km2_log10` property "
             "(log10 of the GeoParquet's own area_km2, not a separately "
             "published column) for this one style's paint expression."
         )},
    ]


# --- table:columns -------------------------------------------------------
def _metadata_dns_sentence(stats: dict) -> str:
    """The DNS result for the hosts of `metadata_url`, from
    `nps:live_checks`. Empty when collection.json has no such value."""
    checks = stats.get("live_checks")
    if not checks:
        return ""
    day = checks["checked"][:10]
    hosts = checks["metadata_url_hosts"]
    dead = [h["host"] for h in hosts if not h["resolves"]]
    if not dead:
        return f" A DNS lookup on {day} found an address for each host."
    named = "that host" if len(hosts) == 1 else ", ".join(dead)
    return f" A DNS lookup on {day} found no address for {named}."


def _irma_test_sentence(stats: dict) -> str:
    """The measured replies of the IRMA Stats service, from
    `nps:live_checks`. Empty when collection.json has no such value."""
    checks = stats.get("live_checks")
    if not checks:
        return ""
    test = checks["irma_stats"]
    unit, year = test["unit_code"], test["year"]
    return (
        f"\n  Tested on {checks['checked'][:10]}: "
        f"`unitCodes={unit}&startYear={year}&endYear={year}` returned rows "
        f"for {test['units_with_unit_codes_parameter']} unit(s). With the "
        f"singular `unitCode={unit}`, the call returned rows for "
        f"{test['units_with_unit_code_parameter']} unit(s), and a call with "
        "no unit parameter returned rows for "
        f"{test['units_with_no_unit_parameter']} unit(s). `unitCodes={unit}` "
        "with no year parameter returned HTTP "
        f"{test['status_with_no_year_parameter']}."
    )


def _boundary_columns(stats: dict) -> list:
    descr = {
        "objectid": "ArcGIS feature id for this row in the source "
            "service. Use area_id as the key.",
        "area_id": "The source service's AreaID field, one value for "
            "each polygon in this boundary layer. Unique: the primary "
            "key for a row in this table. `unit_code` is NOT unique: "
            f"{stats['n_split']} unit codes each cover 2 rows with "
            "different unit_type values (see AGENTS.md).",
        "unit_code": "NPS's 4-letter alpha unit code. Joins to the visits "
            "table and the county crosswalk, many-to-one from this table's "
            f"own grain (see AGENTS.md: {stats['n_split']} codes have 2 "
            "rows here).",
        "unit_name": "This polygon's own name (for a split unit, the "
            "sub-area's name, for example 'Denali National Preserve' "
            "distinct from 'Denali National Park').",
        "parkname": "NPS's PARKNAME field, measured identical to "
            f"unit_name on {stats['n_features'] - stats['n_parkname_mismatch']}"
            f"/{stats['n_features']} rows in this release ("
            f"{', '.join(stats['parkname_mismatch_units']) or 'none'} "
            "differ); kept because the source ships both.",
        "unit_type": "NPS's own designation category (for example "
            "'National Parks', 'National Monuments', 'National Historic "
            f"Sites'). {stats['n_unit_types']} distinct values measured in "
            "this release.",
        "state": "State text as NPS publishes it, not a clean code list. "
            f"{stats['n_state_plain']} rows hold one two-letter code and "
            f"{stats['n_state_hyphen']} hold a hyphen-joined list (for "
            "example 'ID-MT-WY'). The other values in this release are: "
            f"{stats['state_other_phrase']}. The service gives no "
            "description of the field or of the trailing 'N/' marks.",
        "region": "NPS region code as the service publishes it: "
            f"{stats['region_phrase']}. The service gives no decode and "
            "this catalog adds none.",
        "status": "NPS Land Resources Division's own Status field: "
            f"'Official' on {stats['n_official']} rows and 'Legacy' on "
            f"{stats['n_legacy']} of {stats['n_features']} in this "
            "release. The service's own field metadata gives no "
            "definition of the distinction; see AGENTS.md.",
        "date_edit": "Derived. Date this polygon was last edited in the "
            "source service (DATE_EDIT, an epoch-millisecond field "
            "there), as an ISO date.",
        "metadata_url": "The source service's own METADATA field, a "
            "URL for each polygon. The host is "
            f"{stats['metadata_hosts_phrase']} on each row."
            f"{_metadata_dns_sentence(stats)} Kept as published.",
        "irma_reference": "The source service's own IRMAReference field, "
            f"an IRMA DataStore URL. {stats['n_irma_reference_values']} "
            "distinct value(s) in this release.",
        "area_km2": "Derived. Geodesic area in square kilometers "
            "(pyproj, WGS84 ellipsoid), computed from this row's own "
            "geometry. It is not an NPS-supplied acreage figure and "
            "not a planar approximation.",
        "area_acres": "Derived. area_km2 * 247.10538.",
        "geometry": "Derived. Polygon/multipolygon (WKB, OGC:CRS84), "
            "reprojected from the source service's own custom CRS (Esri "
            "wkid 104145) at fetch time. "
            f"{stats['antimeridian_phrase']}",
        "bbox": "Derived. GeoParquet 1.1 bounding-box covering column.",
    }
    types = {
        "objectid": "int64", "area_id": "int64", "unit_code": "string",
        "unit_name": "string", "parkname": "string", "unit_type": "string",
        "state": "string", "region": "string", "status": "string",
        "date_edit": "string", "metadata_url": "string",
        "irma_reference": "string", "area_km2": "float64",
        "area_acres": "float64",
    }
    order = [
        "objectid", "area_id", "unit_code", "unit_name", "parkname",
        "unit_type", "state", "region", "status", "date_edit",
        "metadata_url", "irma_reference", "area_km2", "area_acres",
    ]
    cols = [{"name": c, "type": types[c], "description": descr[c]} for c in order]
    cols.append({"name": "geometry", "type": "geometry", "description": descr["geometry"]})
    cols.append({"name": "bbox", "type": "struct", "description": descr["bbox"]})
    return cols


def _visits_columns() -> list:
    descr = {
        "unit_code": "NPS's 4-letter alpha unit code. Joins to the "
            "boundary table's own unit_code, many-to-one (see AGENTS.md).",
        "unit_name": "NPS's own unit name as published in the IRMA Stats "
            "response for this row. Not always identical to the boundary "
            "table's unit_name/parkname for the same unit_code (different "
            "NPS system, not reconciled by this builder); join on "
            "unit_code, not on a name match.",
        "year": "Calendar year.",
        "month": "Calendar month, 1-12.",
        "recreation_visitors": "Monthly recreation visits, as the NPS "
            "Stats service reports them. Counting methods differ between "
            "units (see AGENTS.md).",
        "non_recreation_visitors": "Monthly non-recreation visits, as the "
            "NPS Stats service reports them.",
    }
    types = {
        "unit_code": "string", "unit_name": "string", "year": "int32",
        "month": "int32", "recreation_visitors": "int64",
        "non_recreation_visitors": "int64",
    }
    order = ["unit_code", "unit_name", "year", "month",
             "recreation_visitors", "non_recreation_visitors"]
    return [{"name": c, "type": types[c], "description": descr[c]} for c in order]


def _joined_columns(stats: dict) -> list:
    latest_year, baseline_year = stats["latest_year"], stats["baseline_year"]
    descr = {
        "unit_code": "See the boundary table. NOT unique here either: "
            "this is the joined copy at the boundary table's own grain "
            f"({stats['n_joined']} rows), so the 2 polygons of each of "
            f"the {stats['n_split']} split units both carry the same "
            "unit-level visits metrics.",
        "unit_name": "This polygon's own name (see the boundary table).",
        "parkname": "See the boundary table.",
        "unit_type": "See the boundary table.",
        "state": "See the boundary table.",
        "region": "See the boundary table.",
        "status": "See the boundary table.",
        "area_km2": "See the boundary table.",
        "area_acres": "See the boundary table.",
        "visits_latest_year": f"Derived. Sum of recreation_visitors for "
            f"{latest_year}, the latest year with data at build time, "
            "across the months on file for that unit. NULL where a unit "
            f"has no row for this year ({stats['n_latest_null']} rows). "
            f"A unit with rows that sum to zero shows 0 "
            f"({stats['n_latest_zero']} row(s)).",
        "visits_baseline_year": f"Derived. The same sum for {baseline_year} "
            f"({CHANGE_WINDOW_YEARS} years before visits_latest_year), the "
            "denominator of visits_change_10yr_pct.",
        "visits_change_10yr_pct": (
            "Derived. "
            "100 * (visits_latest_year - visits_baseline_year) / "
            "visits_baseline_year. NULL where either year is NULL or "
            "visits_baseline_year is 0 (a percent change from zero is "
            "undefined, not a real -100%/+inf)."
        ),
        "visits_per_km2": "Derived. visits_latest_year / area_km2. NULL "
            "wherever visits_latest_year is NULL (never backfilled with "
            "a visits_baseline_year or any other year).",
        "peak_month": f"Derived. The calendar month (1-12) with the "
            f"highest total recreation_visitors summed over the trailing "
            f"{SEASONALITY_WINDOW_YEARS} years ending {latest_year}. A "
            "tie keeps the lower month number. NULL where the unit has "
            "no row in those years or its rows sum to zero "
            f"({stats['n_peak_null']} rows). The file stores the column "
            "as a float because of the NULLs.",
        "peak_month_name": "Derived. peak_month's calendar name.",
        "geometry": "See the boundary table.",
        "bbox": "Derived. GeoParquet 1.1 bounding-box covering column.",
    }
    types = {
        "unit_code": "string", "unit_name": "string", "parkname": "string",
        "unit_type": "string", "state": "string", "region": "string",
        "status": "string", "area_km2": "float64", "area_acres": "float64",
        "visits_latest_year": "float64", "visits_baseline_year": "float64",
        "visits_change_10yr_pct": "float64", "visits_per_km2": "float64",
        "peak_month": "float64", "peak_month_name": "string",
    }
    order = [
        "unit_code", "unit_name", "parkname", "unit_type", "state",
        "region", "status", "area_km2", "area_acres", "visits_latest_year",
        "visits_baseline_year", "visits_change_10yr_pct", "visits_per_km2",
        "peak_month", "peak_month_name",
    ]
    cols = [{"name": c, "type": types[c], "description": descr[c]} for c in order]
    cols.append({"name": "geometry", "type": "geometry", "description": descr["geometry"]})
    cols.append({"name": "bbox", "type": "struct", "description": descr["bbox"]})
    return cols


def _crosswalk_columns(stats: dict) -> list:
    descr = {
        "unit_code": "NPS's 4-letter alpha unit code. One row for each "
            "county that the unit's boundary overlaps: "
            f"{stats['n_crosswalk_multi']} of the "
            f"{stats['n_crosswalk_units']} units in this table have more "
            f"than one row (median {stats['crosswalk_median']:g}, maximum "
            f"{stats['crosswalk_max']} for {stats['crosswalk_max_unit']}). "
            f"{stats['n_no_crosswalk']} unit codes in the boundary table "
            "have no row here.",
        "county_geoid": f"TIGER/Line {tiger_lib.tiger_vintage()} county "
            "GEOID this unit's boundary geometrically overlaps.",
        "county_name": "That county's own NAMELSAD.",
        "overlap_area_km2": "Derived. Geodesic area (pyproj, WGS84 "
            "ellipsoid) of the intersection of this unit's dissolved "
            "boundary and this county's TIGER polygon. Overlaps under "
            f"{MIN_CROSSWALK_OVERLAP_KM2} km2 are dropped as boundary-"
            "snapping slivers between two independently digitized "
            "polygon sets (see AGENTS.md).",
        "overlap_share_of_unit": "Derived. overlap_area_km2 divided by "
            "this unit's own total area_km2 (from the dissolved "
            "boundary, which for a split unit sums the area of both "
            "polygons, unlike the per-polygon area_km2 in the boundary "
            "and joined-copy tables).",
    }
    types = {
        "unit_code": "string", "county_geoid": "string",
        "county_name": "string", "overlap_area_km2": "float64",
        "overlap_share_of_unit": "float64",
    }
    order = ["unit_code", "county_geoid", "county_name",
             "overlap_area_km2", "overlap_share_of_unit"]
    return [{"name": c, "type": types[c], "description": descr[c]} for c in order]


# --- description / README / AGENTS.md ------------------------------------
def _doc_stats(con, antimeridian_units: list) -> dict:
    """The measured facts that the docs and the column descriptions state.
    `con` has the views `boundary`, `joined` and `crosswalk`."""
    one = lambda sql: con.execute(sql).fetchone()[0]  # noqa: E731
    per_unit = "(SELECT unit_code, count(*) AS n FROM crosswalk GROUP BY 1)"
    max_unit, max_n = con.execute(
        f"SELECT unit_code, n FROM {per_unit} ORDER BY n DESC, unit_code LIMIT 1"
    ).fetchone()
    split_pairs = con.execute(
        "SELECT unit_code, list(unit_type ORDER BY unit_type) FROM boundary "
        "WHERE unit_code IN (SELECT unit_code FROM boundary GROUP BY 1 "
        "HAVING count(*) > 1) GROUP BY 1 ORDER BY 1"
    ).fetchall()
    state_other = con.execute(
        "SELECT state, count(*) FROM boundary WHERE state IS NULL OR NOT "
        "regexp_full_match(state, '[A-Z]{2}(-[A-Z]{2})*') GROUP BY 1 ORDER BY 1"
    ).fetchall()
    regions = con.execute(
        "SELECT region, count(*) FROM boundary GROUP BY 1 ORDER BY 1"
    ).fetchall()
    hosts = [r[0] for r in con.execute(
        "SELECT DISTINCT regexp_extract(metadata_url, 'https?://([^/]+)', 1) "
        "FROM boundary WHERE metadata_url IS NOT NULL ORDER BY 1"
    ).fetchall()]
    return {
        "n_unit_types": one("SELECT count(DISTINCT unit_type) FROM boundary"),
        "n_state_plain": one(
            "SELECT count(*) FROM boundary WHERE regexp_full_match(state, '[A-Z]{2}')"
        ),
        "n_state_hyphen": one(
            "SELECT count(*) FROM boundary WHERE "
            "regexp_full_match(state, '[A-Z]{2}(-[A-Z]{2})+')"
        ),
        "state_other": state_other,
        "state_other_phrase": ", ".join(f"'{v}'" for v, _n in state_other),
        "region_phrase": ", ".join(f"{v} ({n})" for v, n in regions),
        "metadata_hosts": hosts,
        "metadata_hosts_phrase": ", ".join(hosts),
        "n_irma_reference_values": one(
            "SELECT count(DISTINCT irma_reference) FROM boundary"
        ),
        "antimeridian_phrase": (
            "No polygon's bounding box spans the antimeridian in this release."
            if not antimeridian_units else
            "Bounding boxes that span the antimeridian in this release: "
            + ", ".join(antimeridian_units) + "."
        ),
        "n_latest_null": one("SELECT count(*) FROM joined WHERE visits_latest_year IS NULL"),
        "n_latest_zero": one("SELECT count(*) FROM joined WHERE visits_latest_year = 0"),
        "n_crosswalk_multi": one(f"SELECT count(*) FROM {per_unit} WHERE n > 1"),
        "crosswalk_median": one(f"SELECT median(n) FROM {per_unit}"),
        "crosswalk_max": max_n,
        "crosswalk_max_unit": max_unit,
        "n_no_crosswalk": one(
            "SELECT count(DISTINCT unit_code) FROM boundary WHERE unit_code "
            "NOT IN (SELECT unit_code FROM crosswalk)"
        ),
        "no_crosswalk_max_km2": one(
            "SELECT max(area_km2) FROM boundary WHERE unit_code "
            "NOT IN (SELECT unit_code FROM crosswalk)"
        ),
        "split_pairs": split_pairs,
        "n_tiny_area": one("SELECT count(*) FROM boundary WHERE area_km2 < 0.01"),
    }


def _split_pairs_phrase(stats: dict) -> str:
    """The measured unit_type pairs of the split unit codes, as prose."""
    groups: dict[str, list] = {}
    for code, types in stats["split_pairs"]:
        groups.setdefault(" + ".join(types), []).append(code)
    return "; ".join(
        f"{pair} for {', '.join(f'`{c}`' for c in codes)}"
        for pair, codes in sorted(groups.items(), key=lambda kv: -len(kv[1]))
    )


def _description(stats: dict) -> str:
    body = (
        f"National Park Service unit boundaries "
        f"({stats['n_features']:,} polygons, {stats['n_units']:,} "
        f"distinct unit codes, {stats['n_split']} codes covering 2 "
        "polygons each; see AGENTS.md), from the [NPS Land Resources "
        "Division's boundary and tract data "
        "service](https://services1.arcgis.com/fBc8EJBxQRMcHlei/arcgis/rest/services/NPS_Land_Resources_Division_Boundary_and_Tract_Data_Service/FeatureServer), "
        "paired with a monthly [NPS Visitor Use "
        "Statistics](https://www.nps.gov/subjects/socialscience/visitor-use-statistics.htm) "
        f"table ({stats['n_visits_rows']:,} rows, {stats['earliest_year']}-"
        f"{stats['latest_year']}) and a joined copy carrying each unit's "
        f"{stats['latest_year']} recreation visits, {CHANGE_WINDOW_YEARS}-"
        "year visit change and peak visitation month alongside its "
        "polygon. Boundaries are the unit's legislated extent, not a "
        "record of NPS land ownership (see AGENTS.md and the linked "
        "tract layer). Visit-counting methods differ between units, so "
        "a comparison of recreation visits across units is rough. "
        "Read the [AGENTS.md](AGENTS.md) guide for the unit_code join key, "
        "the county crosswalk and tested queries."
    )
    return meta_lib.render_description(
        meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID), body,
    )


def _no_visits_breakdown_phrase(stats: dict) -> str:
    """The two most frequent unit_type values of the polygons that have
    no visits row, as a short prose fragment."""
    by_type = stats.get("no_visits_by_type") or {}
    ranked = sorted(by_type.items(), key=lambda kv: (-kv[1], kv[0]))[:2]
    if not ranked:
        return "no unit_type breakdown"
    return "most frequent `unit_type` values: " + ", ".join(
        f"{name} ({n} polygons)" for name, n in ranked
    )


def _readme_body(stats: dict) -> str:
    no_boundary_list = ", ".join(f"`{c}`" for c in stats["no_boundary"])
    no_visits_preview = ", ".join(f"`{c}`" for c in stats["no_visits"][:10])
    no_visits_more = (
        f" and {len(stats['no_visits']) - 10} more"
        if len(stats["no_visits"]) > 10 else ""
    )
    split_list = ", ".join(f"`{c}`" for c in stats["split_units"])
    boundary_url = f"{stac_lib.coll_url(SUB_CATALOG, COLLECTION_ID)}/nps_parks.parquet"
    feature_count_check = readme_lib.claim_check(
        "nps-feature-count",
        f"SELECT count(*) AS n FROM read_parquet('{boundary_url}') "
        f"HAVING n != {stats['n_features']};",
    )
    no_boundary_codes = ", ".join(f"'{c}'" for c in stats["no_boundary"])
    no_boundary_check = (
        readme_lib.claim_check(
            "nps-no-boundary-units-absent",
            f"SELECT unit_code FROM read_parquet('{boundary_url}') WHERE "
            f"unit_code IN ({no_boundary_codes}) LIMIT 10;",
        )
        if no_boundary_codes else ""
    )
    crosswalk_url = (
        f"{stac_lib.coll_url(SUB_CATALOG, COLLECTION_ID)}"
        "/nps_parks_county_crosswalk.parquet"
    )
    crosswalk_multi_check = readme_lib.claim_check(
        "nps-crosswalk-multi-county-units",
        "SELECT count(*) AS n FROM (SELECT unit_code FROM "
        f"read_parquet('{crosswalk_url}') GROUP BY 1 HAVING count(*) > 1) "
        f"HAVING n != {stats['n_crosswalk_multi']};",
    )
    return f"""
National Park Service unit boundaries from the
[NPS Land Resources Division's boundary and tract data
service](https://services1.arcgis.com/fBc8EJBxQRMcHlei/arcgis/rest/services/NPS_Land_Resources_Division_Boundary_and_Tract_Data_Service/FeatureServer),
which describes itself: "This feature service depicts the authoritative
tract and boundary data for the National Park Service." The boundaries
are paired with monthly recreation-visit counts from the [NPS Visitor Use
Statistics
program](https://www.nps.gov/subjects/socialscience/visitor-use-statistics.htm)
([IRMA Stats](https://irma.nps.gov/Stats/)), joined on the 4-letter NPS
unit code.

**{stats['n_features']:,} boundary polygons** ({stats['n_official']:,}
`Official` / {stats['n_legacy']} `Legacy`, NPS's own Status field — see
AGENTS.md) across **{stats['n_units']:,} distinct unit codes**;
**{stats['n_visits_rows']:,} monthly visitation rows**
spanning **{stats['earliest_year']}-{stats['latest_year']}** across
{stats['n_visitation_units']:,} units; a **{stats['n_joined']:,}-row
joined copy** (polygons plus {stats['latest_year']} recreation visits,
{CHANGE_WINDOW_YEARS}-year visit change and peak month); and a
**{stats['n_crosswalk']:,}-row county crosswalk** ({stats['n_crosswalk_units']}
units x {stats['n_crosswalk_counties']} counties, by polygon
overlap with TIGER; see AGENTS.md for why this is a crosswalk and not a
`county_geoid` column). The [AGENTS.md](AGENTS.md) guide carries the join
keys, each quirk below in full and tested recipes.
{feature_count_check}

## What a row is

The boundary and joined-copy tables are keyed at the **polygon** grain,
not the unit grain: {split_list} each have 2 rows sharing one unit_code
(`unit_type` pairs: {_split_pairs_phrase(stats)}). `unit_code` is the
join key to the visits
table and the county crosswalk, many-to-one from this grain.

## Coverage gaps (measured, both kept)

- **{len(stats['no_boundary'])} unit(s) have visitation data but no
  boundary polygon** in this service: {no_boundary_list}. Kept in the
  visits table; absent from the boundary and joined-copy tables.
- **{len(stats['no_visits'])} unit(s) have a boundary polygon but no
  visitation row** in {stats['earliest_year']}-{stats['latest_year']}
  ({_no_visits_breakdown_phrase(stats)}): {no_visits_preview}{no_visits_more}.
  Kept in the boundary table; NULL in every visits-derived column of the
  joined copy.
{no_boundary_check}

## Quick Start

```sql
INSTALL spatial; LOAD spatial;
SELECT unit_code, unit_name, unit_type, area_km2
FROM read_parquet('{stac_lib.coll_url(SUB_CATALOG, COLLECTION_ID)}/nps_parks.parquet')
ORDER BY area_km2 DESC
LIMIT 10;
```

## Suggested uses

{meta_lib.render_suggested_uses(meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID))}

Beyond those attested uses: ranking units by {stats['latest_year']}
recreation visits per km2 (the joined copy's `visits_per_km2`); finding
which units are growing or shrinking in visitation over
{CHANGE_WINDOW_YEARS} years; grouping units by peak visitation month to
separate summer destinations from winter/shoulder-season ones; joining
the county crosswalk to a county-level collection in this catalog, for
example `economy/bea_regional_accounts` (recipe in AGENTS.md).

## Limitations

Boundaries are NPS's **legislated** extent, not a record of land
ownership: the service's own description, quoted in AGENTS.md, states
that NPS does not necessarily own each parcel inside a boundary and may
own parcels outside it. See the linked tract (ownership) layer.
Visit-counting methods differ between units: NPS's own [visitor statistics
FAQ](https://www.nps.gov/subjects/socialscience/statistics-faq.htm)
describes traffic, door and trail counters, hand counting, and
mathematical estimation for remote areas. A comparison of raw
recreation-visit counts across units is rough.
`visits_per_km2`, `visits_change_10yr_pct` and `peak_month` are this
catalog's own derived metrics, not NPS-published figures. There is no
`county_geoid` column: {stats['n_crosswalk_multi']} of the
{stats['n_crosswalk_units']} units in the county crosswalk overlap more
than one county (median {stats['crosswalk_median']:g}, maximum
{stats['crosswalk_max']} for `{stats['crosswalk_max_unit']}`), so the
crosswalk table holds the relation.
{crosswalk_multi_check}
""".strip()


def _write_agents_md(stats: dict, con) -> None:
    base = stac_lib.coll_url(SUB_CATALOG, COLLECTION_ID)
    boundary_url = f"{base}/nps_parks.parquet"
    visits_url = f"{base}/nps_parks_visits.parquet"
    joined_url = f"{base}/nps_parks_latest.parquet"
    crosswalk_url = f"{base}/nps_parks_county_crosswalk.parquet"

    top_area = con.execute(
        "SELECT unit_name, unit_type, round(area_km2) AS km2 FROM boundary "
        "ORDER BY area_km2 DESC LIMIT 5"
    ).fetchall()
    top_area_rows = "\n".join(f"| {n} | {t} | {k:,.0f} |" for n, t, k in top_area)

    top_visits_density = con.execute(
        "SELECT unit_name, unit_type, round(visits_per_km2) AS vpk "
        "FROM joined WHERE visits_per_km2 IS NOT NULL "
        "ORDER BY visits_per_km2 DESC LIMIT 5"
    ).fetchall()
    top_density_rows = "\n".join(f"| {n} | {t} | {v:,.0f} |" for n, t, v in top_visits_density)
    n_tiny_area = stats["n_tiny_area"]
    top_density_name, _, top_density_vpk = top_visits_density[0]
    top_density_area = con.execute(
        "SELECT area_km2 FROM boundary WHERE unit_name = ?", [top_density_name],
    ).fetchone()[0]

    top_growth = con.execute(
        "SELECT unit_name, round(visits_change_10yr_pct, 1) AS pct "
        "FROM joined WHERE visits_change_10yr_pct IS NOT NULL "
        "ORDER BY visits_change_10yr_pct DESC LIMIT 5"
    ).fetchall()
    top_growth_rows = "\n".join(f"| {n} | {p:+.1f}% |" for n, p in top_growth)

    peak_month_counts = con.execute(
        "SELECT peak_month_name, count(*) FROM joined "
        "WHERE peak_month_name IS NOT NULL "
        "GROUP BY 1 ORDER BY 2 DESC LIMIT 5"
    ).fetchall()
    peak_month_rows = "\n".join(f"| {m} | {c} |" for m, c in peak_month_counts)

    acad_counties = con.execute(
        "SELECT county_name, county_geoid, overlap_share_of_unit FROM crosswalk "
        "WHERE unit_code = 'ACAD' ORDER BY overlap_share_of_unit DESC"
    ).fetchall()
    acad_rows = "\n".join(
        f"| {n} | {g} | {s * 100:.1f}% |" for n, g, s in acad_counties
    )

    no_boundary_list = ", ".join(f"`{c}`" for c in stats["no_boundary"])
    split_rows = "\n".join(
        f"| `{code}` | {' + '.join(types)} |" for code, types in stats["split_pairs"]
    )
    bea_url = (
        f"{stac_lib.coll_url('economy', 'bea_regional_accounts')}"
        "/bea_regional_accounts_county.parquet"
    )
    key_check = readme_lib.claim_check(
        "nps-area-id-unique",
        f"SELECT area_id FROM read_parquet('{boundary_url}') GROUP BY 1 "
        "HAVING count(*) > 1 LIMIT 5;",
    ) + "\n" + readme_lib.claim_check(
        "nps-joined-unit-name-unique",
        f"SELECT unit_name FROM read_parquet('{joined_url}') GROUP BY 1 "
        "HAVING count(*) > 1 LIMIT 5;",
    )
    split_check = readme_lib.claim_check(
        "nps-split-unit-count",
        "SELECT count(*) AS n FROM (SELECT unit_code FROM "
        f"read_parquet('{boundary_url}') GROUP BY 1 HAVING count(*) > 1) "
        f"HAVING n != {len(stats['split_pairs'])};",
    )
    state_check = readme_lib.claim_check(
        "nps-state-values-other",
        f"SELECT count(*) AS n FROM read_parquet('{boundary_url}') WHERE "
        "state IS NULL OR NOT regexp_full_match(state, '[A-Z]{2}(-[A-Z]{2})*') "
        f"HAVING n != {sum(n for _v, n in stats['state_other'])};",
    )
    bea_unique_check = readme_lib.claim_check(
        "nps-bea-county-geoid-unique",
        f"SELECT geoid FROM read_parquet('{bea_url}') GROUP BY 1 "
        "HAVING count(*) > 1 LIMIT 5;",
    )

    text = f"""# Agent guide: NPS unit boundaries and visitor use statistics

Four files, joined on the 4-letter NPS unit code: polygon boundaries,
monthly visits ({stats['earliest_year']}-{stats['latest_year']}), a
joined copy (polygons plus {stats['latest_year']} visits metrics, the
source of the PMTiles), and a county crosswalk.

Data:

- Boundaries: `{boundary_url}`
- Visits: `{visits_url}`
- Joined copy (polygons + latest visits): `{joined_url}`
- County crosswalk: `{crosswalk_url}`

## Keys

| Column | Use |
|---|---|
| `area_id` | Primary key of the boundary table (one polygon). The joined copy has the same rows but no `area_id` column: `unit_name` is unique there. |
| `unit_code` | Join key from boundary/joined-copy to the visits table and the county crosswalk. NOT unique in the boundary/joined-copy tables: {len(stats['split_units'])} codes each cover 2 rows. NOT a foreign key to a single `county_geoid`: use the crosswalk (many-to-many). |
| `county_geoid` | Lives only in the crosswalk table, many rows per `unit_code` where a boundary spans more than one county. See "Why a crosswalk, not a column" below. |
{key_check}

### Unit codes with 2 polygon rows

| `unit_code` | `unit_type` of the 2 rows |
|---|---|
{split_rows}

A query that assumes `unit_code` is unique in the boundary table
double-counts area or picks one row for these
{len(stats['split_pairs'])} units.
{split_check}

### Why a crosswalk, not a `county_geoid` column

{stats['n_crosswalk_multi']} of the {stats['n_crosswalk_units']} units in
the crosswalk overlap more than one county (median
{stats['crosswalk_median']:g} county per unit, maximum
{stats['crosswalk_max']} for `{stats['crosswalk_max_unit']}`), so one
`county_geoid` value per unit would hide counties. `tools/build_nps.py`
computes the overlap of each unit's dissolved boundary with TIGER/Line
{tiger_lib.tiger_vintage()} counties (geodesic intersection area). It
drops an overlap under {MIN_CROSSWALK_OVERLAP_KM2} km2 as a sliver between
two independently digitized polygon sets: {stats['crosswalk_dropped']}
in this release. {stats['n_no_crosswalk']} unit codes in the boundary
table have no crosswalk row: the largest of them has an `area_km2` of
{stats['no_crosswalk_max_km2']:.4f}, under that floor. To get one county
per unit, take the row with the highest `overlap_share_of_unit`.

Acadia National Park (`ACAD`), as an example:

| County | GEOID | Share of ACAD's area |
|---|---|---:|
{acad_rows}

## Quirks a query will hit

- **Boundary is not ownership.** The source service's own description:
  "The boundary polygons represent the current legislated boundary of a
  given NPS unit. NPS does not necessarily have full fee ownership or
  hold another interest (easement, right of way, etc...) in all parcels
  contained within this boundary." The same service's tract layer
  ({stats['tract_count']:,} features at build time, not mirrored by this
  collection) holds the land-ownership parcels; see
  `https://services1.arcgis.com/fBc8EJBxQRMcHlei/arcgis/rest/services/NPS_Land_Resources_Division_Boundary_and_Tract_Data_Service/FeatureServer/1`.
- **{len(stats['no_boundary'])} unit(s) have visits but no boundary
  polygon** in this service: {no_boundary_list}. They stay in the visits
  table and are absent from the boundary and joined-copy tables.
- **{len(stats['no_visits'])} unit(s) have a boundary polygon but no
  visitation row** at all in {stats['earliest_year']}-{stats['latest_year']}
  (NULL, not 0, in every visits-derived joined-copy column;
  {_no_visits_breakdown_phrase(stats)}).
- **`status`** is `Official` for {stats['n_official']:,} polygons and
  `Legacy` for {stats['n_legacy']}. The
  source service's own field metadata gives no definition of the
  distinction; do not assume "Legacy" means "retired" or "inaccurate"
  beyond what the field name itself suggests.
- **`state`** is raw NPS text, not a clean list.
  {stats['n_state_plain']} rows hold one two-letter code and
  {stats['n_state_hyphen']} hold a hyphen-joined list (for example
  'ID-MT-WY'). The other values are {stats['state_other_phrase']}: text
  ranges, names in place of postal codes, and codes with a trailing
  'N/' mark that the service does not explain. Match on the exact value
  or with `LIKE`, and do not assume that a split on '-' gives two-letter
  codes.
- **`region`** holds NPS region codes with no decode in the service or
  in this catalog: {stats['region_phrase']}.
- **`metadata_url`** points at `{stats['metadata_hosts_phrase']}` on each
  row.{_metadata_dns_sentence(stats)} Kept as published.
- **Visit-counting methods differ between units.** NPS's own [visitor
  statistics FAQ](https://www.nps.gov/subjects/socialscience/statistics-faq.htm)
  states: "The NPS employs a wide-variety of technologies for counting
  visits. Counts can be automated, such as with traffic counters, door
  counters, or trail counters, or they can be done manually by hand
  counting the number of visitors in an area. Where needed and
  appropriate, mathematical relationships are used to estimate the
  number of visits to remote areas based on a count of visits in a more
  accessible area of the park." A comparison of raw recreation-visit
  counts across units is rough.
- **The live IRMA Stats service filters by unit with `unitCodes`.** Its
  [help page](https://irmaservices.nps.gov/v3/rest/stats/help) documents
  `visitation?unitCodes={{UNITCODES}}&startMonth={{STARTMONTH}}&startYear={{STARTYEAR}}&endMonth={{ENDMONTH}}&endYear={{ENDYEAR}}`.{_irma_test_sentence(stats)}
  This collection's visits table holds all units, so a query here needs
  no call to the service.
- **This build applies no suppression rule.** A 0 in the visits table is
  the value the service reports. A NULL in `visits_latest_year` means
  that the unit has no row for {stats['latest_year']}. A NULL in
  `peak_month` means that the unit has no row in the window or that its
  rows sum to zero. `peak_month` is a DOUBLE in the file: cast it to
  INTEGER for display.
- **Antimeridian.** {stats['antimeridian_phrase']} The source service
  uses a custom CRS (Esri wkid 104145), and the build requests OGC:CRS84.
- **`visits_per_km2`, `visits_change_10yr_pct` and `peak_month` are this
  catalog's derived metrics**, not NPS-published figures:
  `visits_change_10yr_pct` compares {stats['latest_year']} to
  {stats['baseline_year']} and is NULL if either year has no data for
  that unit or the baseline year is 0; `peak_month` is the month with
  the most recreation visitors summed over the trailing
  {SEASONALITY_WINDOW_YEARS} years, a tie keeping the lower month number.
{state_check}

## Recipes (all run against this release's output)

Largest units by boundary area:

```sql
INSTALL spatial; LOAD spatial;
SELECT unit_name, unit_type, round(area_km2) AS km2
FROM read_parquet('{boundary_url}')
ORDER BY area_km2 DESC LIMIT 5;
```

Result:

| Unit | Type | km2 |
|---|---|---:|
{top_area_rows}

Most visited per km2, {stats['latest_year']} (joined copy):

```sql
SELECT unit_name, unit_type, round(visits_per_km2) AS vpk
FROM read_parquet('{joined_url}')
WHERE visits_per_km2 IS NOT NULL
ORDER BY visits_per_km2 DESC LIMIT 5;
```

Result:

| Unit | Type | Visits/km2 |
|---|---|---:|
{top_density_rows}

**Small denominators drive this ranking.** {n_tiny_area} polygons have
`area_km2` under 0.01. The top row, {top_density_name}, has a boundary
of {top_density_area:.5f} km2, which gives {top_density_vpk:,.0f}
visits/km2. Do not read the top rows as a density comparison across
units.

Biggest {CHANGE_WINDOW_YEARS}-year visit growth:

```sql
SELECT unit_name, round(visits_change_10yr_pct, 1) AS pct
FROM read_parquet('{joined_url}')
WHERE visits_change_10yr_pct IS NOT NULL
ORDER BY visits_change_10yr_pct DESC LIMIT 5;
```

Result:

| Unit | {CHANGE_WINDOW_YEARS}-yr change |
|---|---:|
{top_growth_rows}

Most common peak visitation month:

```sql
SELECT peak_month_name, count(*) AS units
FROM read_parquet('{joined_url}')
WHERE peak_month_name IS NOT NULL
GROUP BY 1 ORDER BY 2 DESC LIMIT 5;
```

Result:

| Month | Units |
|---|---:|
{peak_month_rows}

A unit's full annual visit history (Yellowstone):

```sql
SELECT year, sum(recreation_visitors) AS visits
FROM read_parquet('{visits_url}')
WHERE unit_code = 'YELL'
GROUP BY year ORDER BY year;
```

Counties a unit's boundary spans (Acadia):

```sql
SELECT county_name, county_geoid, overlap_share_of_unit
FROM read_parquet('{crosswalk_url}')
WHERE unit_code = 'ACAD'
ORDER BY overlap_share_of_unit DESC;
```

Join the crosswalk to `economy/bea_regional_accounts` for per-capita
income in the county that holds the largest share of each unit. The
joined copy is at the polygon grain ({stats['n_features']} rows for
{stats['n_units']} unit codes), so a plain `JOIN ... USING (unit_code)`
repeats the {stats['n_split']} split units: the recipe takes one name
per `unit_code` first. `geoid` is unique in
`bea_regional_accounts_county.parquet`, so that side needs no
aggregation. The inner join drops a crosswalk county that the BEA table
does not hold.
{bea_unique_check}

```sql
SELECT j.unit_name, cw.county_geoid, econ.per_capita_personal_income
FROM (
  SELECT unit_code, min(unit_name) AS unit_name
  FROM read_parquet('{joined_url}') GROUP BY 1
) j
JOIN read_parquet('{crosswalk_url}') cw USING (unit_code)
JOIN read_parquet('{bea_url}') econ ON econ.geoid = cw.county_geoid
WHERE cw.overlap_share_of_unit = (
  SELECT max(overlap_share_of_unit) FROM read_parquet('{crosswalk_url}') x
  WHERE x.unit_code = cw.unit_code
);
```

## How this file was built

`tools/build_nps.py` queries the boundary layer of the ArcGIS
FeatureServer in one request (`outSR=4326`), drops the ArcGIS
housekeeping fields, and computes `area_km2` with `pyproj`'s geodesic
area. It fetches the IRMA Stats visitation XML for
{stats['earliest_year']}-{stats['latest_year']} in one request, parses it
with `xml.etree.ElementTree`, and derives `visits_latest_year`,
`visits_change_10yr_pct` and `peak_month` for each unit. It writes both
polygon GeoParquet files with `geopandas.to_parquet(write_covering_bbox=True,
schema_version="1.1.0")`, then orders the rows along a Hilbert curve with
DuckDB `ST_Hilbert`. The `nps:tiling_command` field of
[collection.json](collection.json) holds the exact `tylertoo` command.
Its input is a staged copy of the joined file with one more column,
`area_km2_log10`, that the published file does not carry.

## Related collections

- [us-census-tiger]({tiger_catalog_url()}): the county crosswalk's join
  target.
- [economy/bea_regional_accounts]({stac_lib.coll_url("economy", "bea_regional_accounts")}/collection.json):
  the county table that the last recipe joins to.
"""
    (COLL_DIR / "AGENTS.md").write_text(text.strip() + "\n")


# --- build / docs ----------------------------------------------------------
def _write_outputs(boundary, visits, joined, crosswalk) -> dict:
    STAGE.mkdir(parents=True, exist_ok=True)
    COLL_DIR.mkdir(parents=True, exist_ok=True)
    paths = {}

    boundary_stage = STAGE / "nps_parks.parquet"
    _write_geoparquet(boundary, boundary_stage)
    paths["boundary"] = COLL_DIR / "nps_parks.parquet"

    import pyarrow as pa
    import pyarrow.parquet as pq

    visits_stage = STAGE / "nps_parks_visits.parquet"
    visits_schema = pa.schema([
        ("unit_code", pa.string()), ("unit_name", pa.string()),
        ("year", pa.int32()), ("month", pa.int32()),
        ("recreation_visitors", pa.int64()),
        ("non_recreation_visitors", pa.int64()),
    ])
    pq.write_table(
        pa.Table.from_pandas(visits, schema=visits_schema, preserve_index=False),
        visits_stage, compression="zstd",
    )
    paths["visits"] = COLL_DIR / "nps_parks_visits.parquet"

    joined_stage = STAGE / "nps_parks_latest.parquet"
    _write_geoparquet(joined, joined_stage)
    paths["joined"] = COLL_DIR / "nps_parks_latest.parquet"

    crosswalk_stage = STAGE / "nps_parks_county_crosswalk.parquet"
    crosswalk.to_parquet(crosswalk_stage, index=False, compression="zstd")
    paths["crosswalk"] = COLL_DIR / "nps_parks_county_crosswalk.parquet"

    import shutil
    for name, stage_path in (
        ("boundary", boundary_stage), ("visits", visits_stage),
        ("joined", joined_stage), ("crosswalk", crosswalk_stage),
    ):
        shutil.copy2(stage_path, paths[name])
    return paths


def build() -> None:
    log(COLLECTION_ID, "fetching NPS boundary and visitation data")
    raw_boundary = fetch_boundary()
    boundary = normalize_boundary(raw_boundary)

    latest_year = latest_complete_year()
    baseline_year = latest_year - CHANGE_WINDOW_YEARS
    fetch_start = min(EARLIEST_VISITATION_YEAR, baseline_year)
    visits = fetch_visitation(fetch_start, latest_year)
    visits = visits.sort_values(["unit_code", "year", "month"]).reset_index(drop=True)
    tract_count = fetch_tract_count()

    metrics = _build_metrics(visits, latest_year)
    joined = boundary.merge(metrics, on="unit_code", how="left")
    joined["visits_per_km2"] = float("nan")
    has_area = joined["area_km2"] > 0
    has_visits = joined["visits_latest_year"].notna()
    mask = has_area & has_visits
    joined.loc[mask, "visits_per_km2"] = (
        joined.loc[mask, "visits_latest_year"] / joined.loc[mask, "area_km2"]
    )
    joined_order = [
        "unit_code", "unit_name", "parkname", "unit_type", "state", "region",
        "status", "area_km2", "area_acres", "visits_latest_year",
        "visits_baseline_year", "visits_change_10yr_pct", "visits_per_km2",
        "peak_month", "peak_month_name", "geometry",
    ]
    joined = gpd.GeoDataFrame(joined[joined_order], geometry="geometry", crs=boundary.crs)

    crosswalk = build_county_crosswalk(boundary)

    peak_null_units = sorted(
        joined.loc[joined["peak_month_name"].isna(), "unit_code"].tolist()
    )
    ever_visited = set(visits["unit_code"].unique())
    peak_null_stopped_units = sorted(set(peak_null_units) & ever_visited)
    n_peak_null = len(peak_null_units)
    n_peak_null_stopped = len(peak_null_stopped_units)
    n_peak_null_never = n_peak_null - n_peak_null_stopped

    # --- measured facts, every one computed here, none hand-typed ---------
    unit_counts = boundary["unit_code"].value_counts()
    split_units = sorted(unit_counts[unit_counts > 1].index)
    visitation_units = set(visits["unit_code"].unique())
    boundary_units = set(boundary["unit_code"].unique())
    no_boundary = sorted(visitation_units - boundary_units)
    no_visits = sorted(boundary_units - visitation_units)
    antimeridian_units = boundary.loc[
        boundary.geometry.apply(_crosses_antimeridian), "unit_code"
    ].tolist()

    crosswalk_dropped = crosswalk.attrs.get("dropped_slivers", 0)

    parkname_matches = (boundary["parkname"] == boundary["unit_name"]).sum()
    n_parkname_mismatch = int(len(boundary) - parkname_matches)
    parkname_mismatch_units = sorted(
        boundary.loc[
            boundary["parkname"] != boundary["unit_name"], "unit_code",
        ].tolist()
    )

    no_visits_boundary = boundary[boundary["unit_code"].isin(no_visits)]
    no_visits_by_type = (
        no_visits_boundary["unit_type"].value_counts().to_dict()
    )

    stats = {
        "n_features": len(boundary),
        "n_units": boundary["unit_code"].nunique(),
        "n_split": len(split_units),
        "split_units": split_units,
        "n_official": int((boundary["status"] == "Official").sum()),
        "n_legacy": int((boundary["status"] == "Legacy").sum()),
        "n_visits_rows": len(visits),
        "n_visitation_units": len(visitation_units),
        "earliest_year": int(visits["year"].min()),
        "latest_year": latest_year,
        "baseline_year": baseline_year,
        "n_joined": len(joined),
        "n_crosswalk": len(crosswalk),
        "n_crosswalk_units": crosswalk["unit_code"].nunique(),
        "n_crosswalk_counties": crosswalk["county_geoid"].nunique(),
        "crosswalk_dropped": crosswalk_dropped,
        "no_boundary": no_boundary,
        "no_visits": no_visits,
        "no_visits_by_type": no_visits_by_type,
        "antimeridian_units": antimeridian_units,
        "tract_count": tract_count,
        "n_parkname_mismatch": n_parkname_mismatch,
        "parkname_mismatch_units": parkname_mismatch_units,
        "n_peak_null": n_peak_null,
        "n_peak_null_stopped": n_peak_null_stopped,
        "n_peak_null_never": n_peak_null_never,
        "peak_null_stopped_units": peak_null_stopped_units,
    }
    log(COLLECTION_ID, f"measured: {stats['n_features']} boundary features, "
        f"{stats['n_units']} unit codes ({stats['n_split']} split), "
        f"{stats['n_official']}/{stats['n_legacy']} Official/Legacy, "
        f"{stats['n_visits_rows']} visitation rows "
        f"{stats['earliest_year']}-{stats['latest_year']}, "
        f"{len(no_boundary)} units with no boundary, "
        f"{len(no_visits)} units with no visits, "
        f"crosswalk {stats['n_crosswalk']} rows")

    paths = _write_outputs(boundary, visits, joined, crosswalk)

    import duckdb
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    con.execute(f"CREATE VIEW boundary AS SELECT * FROM read_parquet('{paths['boundary']}')")
    con.execute(f"CREATE VIEW joined AS SELECT * FROM read_parquet('{paths['joined']}')")
    con.execute(f"CREATE VIEW crosswalk AS SELECT * FROM read_parquet('{paths['crosswalk']}')")
    stats.update(_doc_stats(con, antimeridian_units))
    stats["live_checks"] = live_checks(stats["metadata_hosts"], latest_year)
    log(COLLECTION_ID, f"live checks: {stats['live_checks']}")
    real_bbox = con.execute(
        "SELECT min(bbox.xmin), min(bbox.ymin), max(bbox.xmax), max(bbox.ymax) FROM boundary"
    ).fetchone()

    breaks = measured_breaks(joined.drop(columns="geometry"))
    joined_with_log = joined.copy()
    import math
    joined_with_log["area_km2_log10"] = joined_with_log["area_km2"].map(
        lambda v: math.log10(v) if v and v > 0 else None
    )
    log_path = STAGE / "nps_parks_latest_withlog.parquet"
    _write_geoparquet(
        gpd.GeoDataFrame(joined_with_log, geometry="geometry", crs=joined.crs),
        log_path,
    )

    pmtiles_path = COLL_DIR / "nps_parks_latest.pmtiles"
    include_props = [
        "unit_code", "unit_name", "unit_type", "state", "status",
        "area_km2", "area_acres", "visits_latest_year", "visits_per_km2",
        "visits_change_10yr_pct", "peak_month", "peak_month_name",
        "area_km2_log10",
    ]
    tile_stats = tiles_lib.tylertoo(
        log_path, pmtiles_path,
        layer="parks", name="NPS park units, latest visits",
        description=(
            "NPS unit boundaries joined with latest-year recreation "
            "visits, visit change and peak month."
        ),
        attribution="NPS Land Resources Division / NPS Stats (public domain)",
        include=include_props,
    )
    log(COLLECTION_ID, f"tylertoo: {tile_stats}")
    stats["tiling_command"] = tile_stats["command"]

    styles_lib.write_style_files(COLL_DIR, _style_docs(pmtiles_path.name, breaks))

    default_style = COLL_DIR / "styles" / "unit-type.json"
    # lib.thumbnails.render_thumbnail's `conus=True` crop excludes Alaska
    # entirely (its own docstring says so), which for this collection
    # hides the 5 largest units (Wrangell-St Elias, Gates of the Arctic,
    # Denali, Katmai, Lake Clark) and leaves a near-empty-looking image.
    # `conus=False` fixes that but blows the bbox up to most of the
    # globe's longitude, because American Samoa (~-170.7) and Guam/NMI
    # (~+145.7) straddle the antimeridian and a plain min/max bbox does
    # not know that. Render from a copy with only those 3 far-flung
    # Pacific units dropped (still published in the real data, just not
    # in this one static thumbnail) so the US+Alaska+Hawaii+Caribbean
    # extent stays a normal, readable bbox.
    thumb_units = gpd.read_parquet(log_path)
    thumb_units = thumb_units[~thumb_units["state"].isin(["SAMOA", "GUAM", "NMI"])]
    thumb_path_tmp = STAGE / "nps_parks_latest_thumbsrc.parquet"
    _write_geoparquet(thumb_units, thumb_path_tmp)
    thumb_lib.render_thumbnail(
        default_style, thumb_path_tmp, COLL_DIR / "thumbnail.png", conus=False,
    )
    log(COLLECTION_ID,
        "thumbnail rendered from unit-type.json, full US+AK+HI extent "
        "(3 far-Pacific units excluded from the thumbnail only)")

    extra_assets = {
        "visits": stac_lib.data_asset(
            paths["visits"],
            "NPS Stats monthly recreation and non-recreation visits",
            row_count=stats["n_visits_rows"],
            description=(
                f"One row per unit code, year and month, "
                f"{stats['earliest_year']}-{stats['latest_year']}. "
                "Non-spatial: joins to the boundary and joined-copy "
                "tables on unit_code. See AGENTS.md for the "
                f"{len(stats['no_boundary'])} units with no boundary "
                "polygon that are only in this table."
            ),
            primary_geometry=None, key="visits",
        )[1],
        "latest-visits": stac_lib.data_asset(
            paths["joined"],
            f"Boundaries joined with {stats['latest_year']} visits metrics (PMTiles source)",
            row_count=stats["n_joined"],
            description=(
                "The joined copy: each boundary "
                f"polygon plus its unit's {stats['latest_year']} "
                f"recreation visits, {CHANGE_WINDOW_YEARS}-year visit "
                "change and peak visitation month. The PMTiles and the "
                "map styles are built from this table."
            ),
            primary_geometry="geometry", key="latest-visits",
        )[1],
        "crosswalk": stac_lib.data_asset(
            paths["crosswalk"],
            "Unit-to-county crosswalk (polygon overlap with TIGER)",
            row_count=stats["n_crosswalk"],
            description=(
                "Each unit/county pair with a geodesic overlap of at "
                f"least {MIN_CROSSWALK_OVERLAP_KM2} km2 between this "
                f"unit's dissolved boundary and TIGER/Line "
                f"{tiger_lib.tiger_vintage()} counties, with the overlap "
                "area and share. Many rows per unit_code; see AGENTS.md "
                "for why this is a crosswalk and not a county_geoid column."
            ),
            primary_geometry=None, key="crosswalk",
        )[1],
    }
    extra_assets["visits"]["table:columns"] = _visits_columns()
    extra_assets["latest-visits"]["table:columns"] = _joined_columns(stats)
    extra_assets["crosswalk"]["table:columns"] = _crosswalk_columns(stats)

    stac_lib.write_collection(
        sub_catalog=SUB_CATALOG,
        collection_id=COLLECTION_ID,
        title="NPS park units, boundaries and visits",
        description=_description(stats),
        keywords=[
            "national parks", "NPS", "public lands", "park boundaries",
            "visitor use statistics", "recreation visits", "protected areas",
            "park units", "visitation",
        ],
        bbox=list(real_bbox),
        temporal=(
            f"{stats['earliest_year']}-01-01T00:00:00Z",
            f"{stats['latest_year']}-12-31T23:59:59Z",
        ),
        row_count=stats["n_features"],
        columns=_boundary_columns(stats),
        data_path=paths["boundary"],
        data_title="NPS unit boundaries, GeoParquet (polygons)",
        data_description=(
            "One row per polygon (area_id), {n} rows across {u} unit "
            "codes ({s} codes cover 2 rows each). See AGENTS.md for the "
            "unit_code join key and every quirk.".format(
                n=stats["n_features"], u=stats["n_units"], s=stats["n_split"],
            )
        ),
        pmtiles_path=pmtiles_path,
        pmtiles_title="NPS park units, latest visits, PMTiles (layer: parks)",
        pmtiles_description=(
            "Vector tiles of the joined copy (boundaries plus latest-"
            "year visits metrics), carrying the properties this "
            "collection's map styles use."
        ),
        styles=_style_asset_docs(stats),
        extra_assets=extra_assets,
        thumbnail_description=THUMBNAIL_DESCRIPTION,
        extra_fields={
            "nps:boundary_fetched": now_iso(),
            "nps:visitation_through_year": latest_year,
            "nps:visitation_baseline_year": baseline_year,
            "nps:tract_layer_feature_count": tract_count,
            "nps:seasonality_window_years": SEASONALITY_WINDOW_YEARS,
            "nps:change_window_years": CHANGE_WINDOW_YEARS,
            "nps:county_crosswalk_min_overlap_km2": MIN_CROSSWALK_OVERLAP_KM2,
            "nps:county_crosswalk_dropped_slivers": int(crosswalk_dropped),
            "nps:tiling_command": tile_stats["command"],
            "nps:live_checks": stats["live_checks"],
            "nps:peak_month_null": {
                "total": stats["n_peak_null"],
                "never_reported": stats["n_peak_null_never"],
                "stopped_reporting": stats["n_peak_null_stopped"],
                "stopped_reporting_units": stats["peak_null_stopped_units"],
            },
        },
    )

    body = _readme_body(stats)
    readme_lib.write_readme(SUB_CATALOG, COLLECTION_ID, body)
    _write_agents_md(stats, con)

    touched = stac_lib.regenerate_links()
    log(COLLECTION_ID, f"regenerated child links in {len(touched)} catalog.json file(s)")
    touched_docs = stac_lib.regenerate_catalog_docs()
    log(COLLECTION_ID, f"regenerated collections tables in {len(touched_docs)} README(s)")
    con.close()
    log(COLLECTION_ID, "build complete: boundary + visits + joined copy + "
        "county crosswalk + PMTiles + 5 styles + docs.")


# The thumbnail source drops the units of three states. Keep this text
# and the filter in `build()` the same.
THUMBNAIL_DESCRIPTION = (
    "Preview rendered from the default Unit type style. The image shows "
    "the 50 states and the Caribbean. It leaves out the three units in "
    "American Samoa, Guam and the Northern Mariana Islands."
)


def _sync_collection_json(stats: dict) -> None:
    """Write the description and the `table:columns` lists of
    collection.json again. All other fields stay as they are."""
    path = COLL_DIR / "collection.json"
    before = path.read_text()
    coll = json.loads(before)
    coll["description"] = _description(stats)
    coll["assets"]["thumbnail"]["description"] = THUMBNAIL_DESCRIPTION
    coll["table:columns"] = _boundary_columns(stats)
    assets = coll["assets"]
    assets["visits"]["table:columns"] = _visits_columns()
    assets["latest-visits"]["table:columns"] = _joined_columns(stats)
    assets["crosswalk"]["table:columns"] = _crosswalk_columns(stats)
    after = json.dumps(coll, indent=2, ensure_ascii=False) + "\n"
    if after != before:
        path.write_text(after)


def stamp_live_checks() -> None:
    """Run `live_checks` and write the result into collection.json. Then
    write the documentation again. No data rebuild.

    Run: python3 tools/build_nps.py --live-checks-only
    """
    stats, con = _published_stats()
    con.close()
    checks = live_checks(stats["metadata_hosts"], stats["latest_year"])
    path = COLL_DIR / "collection.json"
    coll = json.loads(path.read_text())
    coll["nps:live_checks"] = checks
    path.write_text(json.dumps(coll, indent=2, ensure_ascii=False) + "\n")
    log(COLLECTION_ID, f"nps:live_checks written: {checks}")
    docs()


def docs() -> None:
    """Regenerate README.md, AGENTS.md and the documentation fields of
    collection.json with no network call and no rebuild.

    Run: python3 tools/build_nps.py --docs-only
    """
    stats, con = _published_stats()
    _sync_collection_json(stats)
    body = _readme_body(stats)
    readme_lib.write_readme(SUB_CATALOG, COLLECTION_ID, body)
    _write_agents_md(stats, con)
    con.close()
    log(COLLECTION_ID,
        "README.md, AGENTS.md and collection.json documentation fields "
        "written (docs-only; no network, no rebuild)")


def _published_stats() -> tuple[dict, object]:
    """(stats, con) measured from the published files and from the `nps:*`
    fields that build() records in collection.json. `con` has the views
    `boundary`, `joined` and `crosswalk`."""
    coll = json.loads((COLL_DIR / "collection.json").read_text())
    latest_year = coll["nps:visitation_through_year"]
    baseline_year = coll["nps:visitation_baseline_year"]
    tract_count = coll["nps:tract_layer_feature_count"]
    crosswalk_dropped = coll["nps:county_crosswalk_dropped_slivers"]
    tiling_command = coll["nps:tiling_command"]
    peak_null = coll["nps:peak_month_null"]

    boundary_path = COLL_DIR / "nps_parks.parquet"
    visits_path = COLL_DIR / "nps_parks_visits.parquet"
    joined_path = COLL_DIR / "nps_parks_latest.parquet"
    crosswalk_path = COLL_DIR / "nps_parks_county_crosswalk.parquet"

    import duckdb
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    con.execute(f"CREATE VIEW boundary AS SELECT * FROM read_parquet('{boundary_path}')")
    con.execute(f"CREATE VIEW joined AS SELECT * FROM read_parquet('{joined_path}')")
    con.execute(f"CREATE VIEW crosswalk AS SELECT * FROM read_parquet('{crosswalk_path}')")

    unit_counts_rows = con.execute(
        "SELECT unit_code, count(*) c FROM boundary GROUP BY 1 HAVING c > 1 ORDER BY 1"
    ).fetchall()
    split_units = [r[0] for r in unit_counts_rows]
    n_official, n_legacy = con.execute(
        "SELECT sum((status='Official')::int), sum((status='Legacy')::int) FROM boundary"
    ).fetchone()
    visitation_units = {
        r[0] for r in con.execute(
            "SELECT DISTINCT unit_code FROM read_parquet('{}')".format(visits_path)
        ).fetchall()
    }
    boundary_units = {r[0] for r in con.execute("SELECT DISTINCT unit_code FROM boundary").fetchall()}
    no_boundary = sorted(visitation_units - boundary_units)
    no_visits = sorted(boundary_units - visitation_units)
    n_visits_rows, earliest_year = con.execute(
        f"SELECT count(*), min(year) FROM read_parquet('{visits_path}')"
    ).fetchone()

    n_parkname_mismatch = con.execute(
        "SELECT count(*) FROM boundary WHERE parkname != unit_name"
    ).fetchone()[0]
    parkname_mismatch_units = [
        r[0] for r in con.execute(
            "SELECT unit_code FROM boundary WHERE parkname != unit_name "
            "ORDER BY 1"
        ).fetchall()
    ]
    # The same test as `_crosses_antimeridian`, on the bbox column.
    antimeridian_units = [r[0] for r in con.execute(
        "SELECT DISTINCT unit_code FROM boundary "
        "WHERE bbox.xmin < -170 AND bbox.xmax > 170 ORDER BY 1"
    ).fetchall()]
    no_visits_by_type = {}
    if no_visits:
        no_visits_rows = con.execute(
            "SELECT unit_type, count(*) FROM boundary "
            "WHERE unit_code IN ({}) GROUP BY 1".format(
                ", ".join(f"'{u}'" for u in no_visits)
            )
        ).fetchall()
        no_visits_by_type = {r[0]: r[1] for r in no_visits_rows}

    stats = {
        "n_features": coll["table:row_count"],
        "n_units": len(boundary_units),
        "n_split": len(split_units),
        "split_units": split_units,
        "n_official": int(n_official), "n_legacy": int(n_legacy),
        "n_visits_rows": n_visits_rows,
        "n_visitation_units": len(visitation_units),
        "earliest_year": int(earliest_year), "latest_year": latest_year,
        "baseline_year": baseline_year,
        "n_joined": con.execute("SELECT count(*) FROM joined").fetchone()[0],
        "n_crosswalk": con.execute("SELECT count(*) FROM crosswalk").fetchone()[0],
        "n_crosswalk_units": con.execute("SELECT count(DISTINCT unit_code) FROM crosswalk").fetchone()[0],
        "n_crosswalk_counties": con.execute("SELECT count(DISTINCT county_geoid) FROM crosswalk").fetchone()[0],
        "crosswalk_dropped": crosswalk_dropped,
        "no_boundary": no_boundary, "no_visits": no_visits,
        "no_visits_by_type": no_visits_by_type,
        "antimeridian_units": antimeridian_units,
        "tract_count": tract_count,
        "n_parkname_mismatch": int(n_parkname_mismatch),
        "parkname_mismatch_units": parkname_mismatch_units,
        "tiling_command": tiling_command,
        "n_peak_null": peak_null["total"],
        "n_peak_null_stopped": peak_null["stopped_reporting"],
        "n_peak_null_never": peak_null["never_reported"],
        "peak_null_stopped_units": peak_null["stopped_reporting_units"],
        "live_checks": coll.get("nps:live_checks"),
    }

    stats.update(_doc_stats(con, antimeridian_units))
    return stats, con


if __name__ == "__main__":
    import sys

    if "--docs-only" in sys.argv:
        docs()
    elif "--live-checks-only" in sys.argv:
        stamp_live_checks()
    else:
        build()
