#!/usr/bin/env python3
"""Builder for education/school_districts.

NCES publishes school district boundaries through its EDGE program and
the directory and membership figures for the same districts through the
Common Core of Data (CCD). This builder joins the two into one polygon
collection, so a reader does not have to pair a boundary file with a
tabular file to answer "how many students live inside this district".

Two sources, both for school year 2024-25:

- ``SDB_ZIP_URL``, the EDGE composite school district boundary file, a
  national shapefile in NAD83. One feature for each district of every
  type, with the LEA code fields, the grade range and the area figures.
  The page is https://nces.ed.gov/programs/edge/Geographic/DistrictBoundaries.
- ``SERVICE_URL``, the NCES "School District Characteristics - Current"
  feature service, read with ``returnGeometry=false``. It carries the CCD
  directory and membership columns for each ``LEAID``: the agency type,
  the status, the count of operational schools, student membership,
  teachers in full-time equivalents, the pupil/teacher ratio and the
  locale.

Why one collection rather than two: the two sources key on the same
seven-character agency id (``GEOID`` on the boundary side, ``LEAID`` on
the characteristics side) and cover the same school year, so splitting
them would publish a tabular twin whose only purpose is to be joined
back. The build measures the join in both directions and records the
result in ``edge:attribute_join``.

District type: the boundary file's ``MTFCC`` codes do not follow the
Census TIGER meaning in this file, so the builder derives
``district_type`` from which of the four LEA code fields carries a value
and records the measured ``MTFCC`` cross-tab in
``edge:mtfcc_by_district_type``, which AGENTS.md prints.

Probe type in tools/sources.yaml is "manual". ``probe()`` checks whether
the boundary file for the next school year has appeared.
"""
from __future__ import annotations

import json
import time
import zipfile
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import pandas as pd

from lib import metadata as meta_lib
from lib import readme as readme_lib
from lib import stac as stac_lib
from lib import styles as styles_lib
from lib import thumbnails as thumb_lib
from lib import tiles as tiles_lib
from lib.fedcommon import HOST_PROVIDER, STAGING, USER_AGENT, log, now_iso

SUB_CATALOG = "education"
COLLECTION_ID = "school_districts"
TITLE = "School districts"

STAGE = STAGING / "edge_sdb"
COLL_DIR = stac_lib.CATALOG / SUB_CATALOG / COLLECTION_ID

SCHOOL_YEAR = "2024-2025"
TIGER_VINTAGE_OF_BOUNDARIES = "2025"
SDB_NAME = "EDGE_SCHOOLDISTRICT_TL25_SY2425"
NEXT_SDB_NAME = "EDGE_SCHOOLDISTRICT_TL26_SY2526"
SDB_PAGE = "https://nces.ed.gov/programs/edge/Geographic/DistrictBoundaries"
SDB_ZIP_URL = f"https://nces.ed.gov/programs/edge/data/{SDB_NAME}.zip"

ITEM_ID = "87e37a1b882a4c6999c2892d1ce6c465"
ITEM_PAGE = (
    "https://nces.maps.arcgis.com/home/item.html?id=87e37a1b882a4c6999c2892d1ce6c465"
)
ITEM_JSON = (
    f"https://www.arcgis.com/sharing/rest/content/items/{ITEM_ID}?f=json"
)
SERVICE_URL = (
    "https://services1.arcgis.com/Ua5sjt3LWTPigjyD/arcgis/rest/services/"
    "School_District_Characteristics_Current/FeatureServer"
)
PAGE_SIZE = 2000

CCD_FILES_PAGE = "https://nces.ed.gov/ccd/files.asp"

# User notes the EDGE page prints beside the school year this build
# reads. A person read the page on PAGES_READ.
PAGES_READ = "2026-12-13"
PSEUDO_DISTRICT_QUOTE = (
    "Pseudo-school districts represent service areas that address "
    "situations where a school district may have financial "
    "responsibility for a different grade span in a different part of "
    "the district."
)
SINGLE_DISTRICT_QUOTE = (
    "New York City, Hawaii, and Puerto Rico are reported as single "
    "school districts."
)
ACS_PERIOD_QUOTE = (
    "Files represent the 2024-2025 school year and apply to the "
    "2021-2025 ACS Period."
)

# The LEA code field that identifies each district type, in the order
# AGENTS.md prints them. The boundary file carries exactly one of these
# per feature, which is what `district_type` reads.
LEA_CODE_FIELDS = {
    "UNSDLEA": "Unified",
    "ELSDLEA": "Elementary",
    "SCSDLEA": "Secondary",
    "SDADMLEA": "Administrative",
}

# The attribute columns the characteristics service supplies, source name
# to output name.
ATTRIBUTE_COLUMNS = {
    "SURVYEAR": "survey_year",
    "STATENAME": "state_name",
    "ST_LEAID": "st_leaid",
    "LEA_NAME": "agency_name",
    "LSTREET1": "street",
    "LSTREET2": "street_2",
    "LCITY": "city",
    "LSTATE": "state",
    "LZIP": "zip",
    "PHONE": "phone",
    "LEA_TYPE_TEXT": "agency_type",
    "SY_STATUS_TEXT": "status",
    "GSLO": "grade_lowest_ccd",
    "GSHI": "grade_highest_ccd",
    "CONAME": "county_name_ccd",
    "COID": "county_fips_ccd",
}


def _fetch(url: str) -> bytes:
    req = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(req, timeout=900) as resp:  # noqa: S310 - fixed https NCES URL
        return resp.read()


def _fetch_json(url: str) -> dict:
    return json.loads(_fetch(url).decode("utf-8"))


def download(url: str, dest: Path) -> Path:
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    part.write_bytes(_fetch(url))
    part.rename(dest)
    return dest


def boundary_shapefile() -> Path:
    """Download and unzip the EDGE composite boundary file, once."""
    extract_dir = STAGE / "extract"
    marker = extract_dir / ".extracted"
    if not marker.is_file():
        zip_path = download(SDB_ZIP_URL, STAGE / f"{SDB_NAME}.zip")
        extract_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(zip_path) as zf:
            zf.extractall(extract_dir)
        marker.write_text("")
    shapes = sorted(extract_dir.rglob("*.shp"))
    if len(shapes) != 1:
        raise SystemExit(
            f"expected one shapefile in {SDB_NAME}.zip, found {shapes}"
        )
    return shapes[0]


def layer_id() -> int:
    """The id of the one layer the characteristics service publishes."""
    doc = _fetch_json(f"{SERVICE_URL}?f=json")
    layers = doc.get("layers") or []
    if len(layers) != 1:
        raise SystemExit(
            f"{SERVICE_URL} publishes {len(layers)} layer(s); this builder "
            "reads a service with exactly one"
        )
    return int(layers[0]["id"])


def service_count(lid: int) -> int:
    doc = _fetch_json(
        f"{SERVICE_URL}/{lid}/query?where=1%3D1&returnCountOnly=true&f=json"
    )
    return int(doc["count"])


def download_attributes(lid: int) -> Path:
    """Every attribute row of the characteristics layer, as one JSON file.

    Read with ``returnGeometry=false`` and the service's own page size, so
    the whole table arrives in a few small responses rather than one
    very large GeoJSON with polygons this builder already has from the
    boundary file.
    """
    dest = STAGE / f"characteristics_{SCHOOL_YEAR}.json"
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    total = service_count(lid)
    rows: list[dict] = []
    offset = 0
    while offset < total:
        query = urlencode({
            "where": "1=1", "outFields": "*", "returnGeometry": "false",
            "resultOffset": offset, "resultRecordCount": PAGE_SIZE,
            "orderByFields": "LEAID", "f": "json",
        })
        page = _fetch_json(f"{SERVICE_URL}/{lid}/query?{query}")
        features = page.get("features") or []
        if not features:
            break
        rows.extend(feature["attributes"] for feature in features)
        offset += len(features)
        log(COLLECTION_ID, f"attributes: {offset}/{total}")
        time.sleep(0.2)
    if len(rows) != total:
        raise SystemExit(
            f"read {len(rows)} attribute rows, the service reports {total}"
        )
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(rows))
    return dest


# --- Reading ------------------------------------------------------------------
def clean_text(series: pd.Series) -> pd.Series:
    out = series.astype("string").str.strip()
    return out.replace({"": None, "M": None, "N": None})


def load_attributes(path: Path) -> pd.DataFrame:
    rows = json.loads(path.read_text())
    raw = pd.DataFrame(rows)
    out = pd.DataFrame()
    out["leaid"] = raw["LEAID"].astype("string").str.strip()
    for source, name in ATTRIBUTE_COLUMNS.items():
        out[name] = clean_text(raw[source])
    out["agency_type_code"] = pd.to_numeric(
        raw["LEA_TYPE"], errors="coerce"
    ).astype("Int32")
    out["schools_operational"] = pd.to_numeric(
        raw["SCH"], errors="coerce"
    ).astype("Int32")
    out["enrollment_total"] = pd.to_numeric(
        raw["MEMBER"], errors="coerce"
    ).astype("Int32")
    out["teachers_fte"] = pd.to_numeric(raw["TOTTCH"], errors="coerce")
    out["student_teacher_ratio"] = pd.to_numeric(
        raw["STUTERATIO"], errors="coerce"
    )
    # LOCALE_TEXT arrives as one string, "42-Rural: Distant", the same
    # shape as ULOCALE in education/public_schools. Split it the same way
    # so a style and a query can match on either half.
    locale = clean_text(raw["LOCALE_TEXT"])
    parts = locale.str.split("-", n=1)
    out["locale_code"] = pd.to_numeric(
        parts.str[0], errors="coerce"
    ).astype("Int32")
    out["locale"] = parts.str[1].astype("string")

    out["office_latitude"] = pd.to_numeric(raw["Lat"], errors="coerce")
    out["office_longitude"] = pd.to_numeric(raw["Long"], errors="coerce")
    return out


def load_boundaries(shp_path: Path):
    """The boundary file as a GeoDataFrame in OGC:CRS84."""
    import geopandas as gpd

    gdf = gpd.read_file(shp_path)
    source_crs = str(gdf.crs)
    # "OGC:CRS84", not "EPSG:4326": the two describe the same datum, and
    # only the first writes an `OGC:CRS84` id into the GeoParquet `geo`
    # key, which is what the rest of this catalog's point collections
    # mean by their own (absent, therefore default) CRS entry.
    gdf = gdf.to_crs("OGC:CRS84")

    out = gpd.GeoDataFrame(index=gdf.index, geometry=gdf.geometry, crs=gdf.crs)
    out["leaid"] = gdf["GEOID"].astype("string").str.strip()
    out["district_name"] = gdf["NAME"].astype("string").str.strip()
    out["state_fips"] = gdf["STATEFP"].astype("string").str.strip()
    for field in LEA_CODE_FIELDS:
        out[field.lower()] = clean_text(gdf[field])
    out["district_type"] = _district_type(out)
    out["grade_lowest_sdb"] = clean_text(gdf["LOGRADE"])
    out["grade_highest_sdb"] = clean_text(gdf["HIGRADE"])
    out["mtfcc"] = clean_text(gdf["MTFCC"])
    out["sdtyp"] = clean_text(gdf["SDTYP"])
    out["funcstat"] = clean_text(gdf["FUNCSTAT"])
    out["land_area_m2"] = pd.to_numeric(gdf["ALAND"], errors="coerce")
    out["water_area_m2"] = pd.to_numeric(gdf["AWATER"], errors="coerce")
    out["land_area_km2"] = (out["land_area_m2"] / 1e6).round(3)
    out["internal_point_latitude"] = pd.to_numeric(
        gdf["INTPTLAT"], errors="coerce"
    )
    out["internal_point_longitude"] = pd.to_numeric(
        gdf["INTPTLON"], errors="coerce"
    )
    out["geo_year"] = clean_text(gdf["GEO_YEAR"])
    out["boundary_school_year"] = clean_text(gdf["SCHOOLYEAR"])
    return out, source_crs


def _district_type(frame: pd.DataFrame) -> pd.Series:
    """The district type of each row, from the LEA code field that holds a
    value. NULL where none or more than one does."""
    present = pd.DataFrame({
        label: frame[field.lower()].notna()
        for field, label in LEA_CODE_FIELDS.items()
    })
    count = present.sum(axis=1)
    picked = present.idxmax(axis=1)
    return picked.where(count == 1).astype("string")


# --- probe ---------------------------------------------------------------------
def _url_exists(url: str) -> bool:
    import urllib.error

    req = Request(url, method="HEAD", headers={"User-Agent": USER_AGENT})
    try:
        with urlopen(req, timeout=60) as resp:  # noqa: S310 - fixed https URL
            return resp.status == 200
    except urllib.error.HTTPError:
        return False


def service_survey_year(lid: int) -> str | None:
    """The one ``SURVYEAR`` the characteristics service reports, or None
    when it reports more than one."""
    query = urlencode({
        "where": "1=1", "outFields": "SURVYEAR", "returnGeometry": "false",
        "returnDistinctValues": "true", "f": "json",
    })
    doc = _fetch_json(f"{SERVICE_URL}/{lid}/query?{query}")
    years = sorted({
        feature["attributes"]["SURVYEAR"]
        for feature in doc.get("features", [])
    })
    return years[0] if len(years) == 1 else None


def probe() -> bool:
    """True when the boundary file for the next school year is published
    AND the characteristics service has moved past the recorded year.

    Both halves matter. NCES publishes the boundary zip for a school year
    months before the characteristics service carries that year's Common
    Core of Data columns, and a rebuild on the zip alone would pair new
    polygons with the previous year's enrollment.
    """
    coll_path = COLL_DIR / "collection.json"
    recorded = None
    if coll_path.is_file():
        recorded = json.loads(coll_path.read_text()).get("edge:school_year")
    if recorded is None:
        log(COLLECTION_ID, "no recorded school year; due=True")
        return True
    next_zip = f"https://nces.ed.gov/programs/edge/data/{NEXT_SDB_NAME}.zip"
    zip_ready = _url_exists(next_zip)
    service_year = service_survey_year(layer_id()) if zip_ready else None
    due = bool(zip_ready and service_year and service_year != recorded)
    log(
        COLLECTION_ID,
        f"recorded school year {recorded}; next zip published={zip_ready}; "
        f"service year {service_year}; due={due}",
    )
    return due


# --- Column docs ----------------------------------------------------------------
def _table_columns(s: dict) -> list:
    total = s["n_total"]
    descriptions = {
        "leaid": "NCES agency id, 7 characters (GEOID on the boundary file, "
            "LEAID on the characteristics service). It is the join key to "
            f"`education/public_schools`. The file has {s['n_leaid']:,} "
            f"distinct values in {total:,} rows.",
        "district_name": "District name (NAME on the boundary file).",
        "state_fips": "State FIPS code (STATEFP), 2 characters. It is the "
            "first two characters of `leaid`.",
        "unsdlea": "Unified school district LEA code (UNSDLEA). NULL for a "
            "district of another type.",
        "elsdlea": "Elementary school district LEA code (ELSDLEA).",
        "scsdlea": "Secondary school district LEA code (SCSDLEA).",
        "sdadmlea": "Administrative school district LEA code (SDADMLEA).",
        "district_type": "Derived. The type named by whichever of the four "
            "LEA code columns holds a value. Not read from MTFCC, whose "
            "codes in this file do not follow the Census TIGER meaning. "
            "See AGENTS.md.",
        "grade_lowest_sdb": "Lowest grade of the district on the boundary "
            "file (LOGRADE).",
        "grade_highest_sdb": "Highest grade of the district on the boundary "
            "file (HIGRADE).",
        "grade_lowest_ccd": "Lowest grade the CCD directory reports (GSLO). "
            "NULL where the source holds a letter code for a missing value.",
        "grade_highest_ccd": "Highest grade the CCD directory reports "
            "(GSHI).",
        "mtfcc": "MTFCC feature class code as the boundary file writes it. "
            "AGENTS.md gives the measured cross-tab against "
            "`district_type`.",
        "sdtyp": "School district type flag (SDTYP). It has a value on "
            f"{s['n_sdtyp']:,} rows.",
        "funcstat": "Functional status (FUNCSTAT).",
        "land_area_m2": "Land area in square metres (ALAND).",
        "water_area_m2": "Water area in square metres (AWATER).",
        "land_area_km2": "Derived. `land_area_m2` divided by one million, "
            "rounded to 3 decimals.",
        "internal_point_latitude": "Latitude of the boundary file's own "
            "internal point (INTPTLAT). It is inside the polygon and is "
            "not the office location.",
        "internal_point_longitude": "Longitude of the internal point "
            "(INTPTLON).",
        "geo_year": "Geography year of the boundary file (GEO_YEAR), the "
            "TIGER/Line vintage the boundaries come from.",
        "boundary_school_year": "School year of the boundary file "
            "(SCHOOLYEAR).",
        "survey_year": "School year of the CCD attributes (SURVYEAR). NULL "
            f"on the {s['n_no_attributes']:,} rows with no characteristics "
            "match.",
        "state_name": "State name from the characteristics service "
            "(STATENAME).",
        "st_leaid": "State agency id (ST_LEAID). It is not `leaid`.",
        "agency_name": "Agency name the CCD directory reports (LEA_NAME). "
            "It can differ from `district_name`.",
        "street": "Agency street address (LSTREET1).",
        "street_2": "Second address line (LSTREET2).",
        "city": "Agency city (LCITY).",
        "state": "Agency state abbreviation (LSTATE).",
        "zip": "Agency ZIP code (LZIP).",
        "phone": "Agency phone number (PHONE).",
        "agency_type_code": "Agency type code (LEA_TYPE).",
        "agency_type": "Agency type label (LEA_TYPE_TEXT), for example "
            "'Regular local school district that is NOT a component of a "
            "supervisory union'.",
        "status": "Agency status label (SY_STATUS_TEXT), for example "
            "'Open'.",
        "locale_code": "Derived. The digits at the start of LOCALE_TEXT, "
            "the urban-centric locale code.",
        "locale": "Derived. The text after the hyphen in LOCALE_TEXT, for "
            "example 'Rural: Distant'.",
        "county_name_ccd": "County name the CCD directory reports (CONAME).",
        "county_fips_ccd": "County FIPS code the CCD directory reports "
            "(COID), 5 characters. It names the county of the agency "
            "office, not every county the polygon covers.",
        "schools_operational": "Operational schools in the district (SCH).",
        "enrollment_total": "Student membership (MEMBER), which the source "
            "labels 'Total Students (Excludes AE)'. It has a value on "
            f"{s['n_enrollment']:,} rows.",
        "teachers_fte": "Teachers in full-time equivalents (TOTTCH).",
        "student_teacher_ratio": "Pupil/teacher ratio (STUTERATIO) as "
            "published. It is not recomputed here.",
        "office_latitude": "Latitude of the agency office (Lat).",
        "office_longitude": "Longitude of the agency office (Long).",
        "students_per_km2": "Derived. `enrollment_total` divided by "
            "`land_area_km2`, rounded to 2 decimals. NULL where either is "
            "NULL or the land area is 0.",
        "geometry": "District boundary polygon or multipolygon (WKB, "
            "OGC:CRS84), reprojected from the boundary file's own NAD83.",
        "bbox": "Derived. GeoParquet 1.1 bounding-box covering column "
            "(xmin, ymin, xmax, ymax).",
    }
    type_map = {
        "leaid": "string", "district_name": "string", "state_fips": "string",
        "unsdlea": "string", "elsdlea": "string", "scsdlea": "string",
        "sdadmlea": "string", "district_type": "string",
        "grade_lowest_sdb": "string", "grade_highest_sdb": "string",
        "grade_lowest_ccd": "string", "grade_highest_ccd": "string",
        "mtfcc": "string", "sdtyp": "string", "funcstat": "string",
        "land_area_m2": "double", "water_area_m2": "double",
        "land_area_km2": "double",
        "internal_point_latitude": "double",
        "internal_point_longitude": "double",
        "geo_year": "string", "boundary_school_year": "string",
        "survey_year": "string", "state_name": "string",
        "st_leaid": "string", "agency_name": "string", "street": "string",
        "street_2": "string", "city": "string", "state": "string",
        "zip": "string", "phone": "string",
        "agency_type_code": "int32", "agency_type": "string",
        "status": "string", "locale_code": "int32", "locale": "string",
        "county_name_ccd": "string", "county_fips_ccd": "string",
        "schools_operational": "int32", "enrollment_total": "int32",
        "teachers_fte": "double", "student_teacher_ratio": "double",
        "office_latitude": "double", "office_longitude": "double",
        "students_per_km2": "double",
    }
    cols = [
        {"name": name, "type": type_map[name], "description": descriptions[name]}
        for name in type_map
    ]
    cols.append({"name": "geometry", "type": "geometry",
                 "description": descriptions["geometry"]})
    cols.append({"name": "bbox", "type": "struct",
                 "description": descriptions["bbox"]})
    return cols


# --- Styles -----------------------------------------------------------------
def _style_docs(pmtiles_name: str, stats: dict) -> dict:
    """The style documents. The colors are amber and blue.

    Each fill layer is paired with a circle layer, because
    ``lib.tiles.TILING_DEFAULTS['polygon']`` collapses a district too
    small to draw into a point at a coarse zoom.
    """
    match, step = styles_lib.match, styles_lib.step
    fill = styles_lib.fill_layer
    circle = styles_lib.circle_layer
    source_id = "districts"
    layer = "school_districts"
    portolan_collection = f"{SUB_CATALOG}/{COLLECTION_ID}"
    attribution = "NCES EDGE and Common Core of Data (public domain)"

    def paired(name: str, color, title: str, filter_=None) -> dict:
        layers = [
            fill(name, source_id, layer, color=color, filter_=filter_),
            circle(f"{name}-point", source_id, layer, color=color, radius=3,
                   filter_=filter_, collapsed=True),
        ]
        return styles_lib.style_doc(
            pmtiles_name, title, layers, attribution, source_id=source_id,
            portolan_collection=portolan_collection,
        )

    type_colors = [
        ("Unified", "#1d4ed8"),
        ("Elementary", "#60a5fa"),
        ("Secondary", "#f59e0b"),
        ("Administrative", "#94a3b8"),
    ]
    district_type = paired(
        "district-type", match("district_type", type_colors,
                               fallback="#cbd5e1"),
        "District type",
    )

    enrollment_edges = stats["enrollment_edges"]
    enrollment = paired(
        "enrollment",
        step("enrollment_total", enrollment_edges[0][1], enrollment_edges[1:]),
        "Enrollment",
    )

    density_edges = stats["density_edges"]
    density = paired(
        "students-per-km2",
        step("students_per_km2", density_edges[0][1], density_edges[1:]),
        "Students per square kilometre",
    )

    ratio_edges = stats["ratio_edges"]
    ratio = paired(
        "student-teacher-ratio",
        step("student_teacher_ratio", ratio_edges[0][1], ratio_edges[1:]),
        "Student teacher ratio",
    )

    locale_colors = [
        ("City: Large", "#1e3a8a"), ("City: Mid-size", "#1d4ed8"),
        ("City: Small", "#3b82f6"), ("Suburb: Large", "#60a5fa"),
        ("Suburb: Mid-size", "#93c5fd"), ("Suburb: Small", "#bfdbfe"),
        ("Town: Fringe", "#fcd34d"), ("Town: Distant", "#f59e0b"),
        ("Town: Remote", "#d97706"), ("Rural: Fringe", "#b45309"),
        ("Rural: Distant", "#92400e"), ("Rural: Remote", "#78350f"),
    ]
    locale = paired(
        "locale", match("locale", locale_colors, fallback="#cbd5e1"),
        "Locale",
    )

    return {
        "district-type.json": district_type,
        "enrollment.json": enrollment,
        "students-per-km2.json": density,
        "student-teacher-ratio.json": ratio,
        "locale.json": locale,
    }


def _measure_edges(values: pd.Series, colors: list, round_to: int = 1) -> list:
    clean = values.dropna()
    if clean.empty:
        return [(None, colors[0])]
    n = len(colors)
    breaks = [
        round(float(clean.quantile((i + 1) / n)), round_to) for i in range(n - 1)
    ]
    return [(None, colors[0])] + list(zip(breaks, colors[1:]))


# --- The St. Louis region ------------------------------------------------------
# The counties of the St. Louis, MO-IL Metropolitan Statistical Area, as
# county GEOIDs. A district polygon can cross a county line, so the
# recipes filter on `county_fips_ccd`, the county of the agency office.
STL_COUNTIES = [
    "29510", "29189", "29183", "29099", "29071", "29219", "29113",
    "17163", "17119", "17133", "17027", "17005", "17013", "17083", "17117",
]
STL_COUNTY_SQL = ", ".join(f"'{g}'" for g in STL_COUNTIES)


# --- Measurement ----------------------------------------------------------------
def _measure_common(con, stamps: dict) -> dict:
    def one(sql: str):
        return con.execute(sql).fetchone()[0]

    def rows(sql: str) -> list:
        return con.execute(sql).fetchall()

    return {
        "n_total": one("SELECT count(*) FROM t"),
        "n_leaid": one("SELECT count(DISTINCT leaid) FROM t"),
        "n_states": one("SELECT count(DISTINCT state_fips) FROM t"),
        "n_no_attributes": one("SELECT count(*) FROM t WHERE survey_year IS NULL"),
        "n_enrollment": one(
            "SELECT count(*) FROM t WHERE enrollment_total IS NOT NULL"
        ),
        "n_sdtyp": one("SELECT count(*) FROM t WHERE sdtyp IS NOT NULL"),
        "n_no_type": one("SELECT count(*) FROM t WHERE district_type IS NULL"),
        "enrollment_sum": one("SELECT sum(enrollment_total) FROM t"),
        "schools_sum": one("SELECT sum(schools_operational) FROM t"),
        "type_counts": rows(
            "SELECT district_type, count(*) c, sum(enrollment_total) e FROM t "
            "GROUP BY 1 ORDER BY c DESC, 1"
        ),
        "mtfcc_cross": rows(
            "SELECT mtfcc, district_type, count(*) FROM t "
            "GROUP BY 1, 2 ORDER BY 1, 3 DESC"
        ),
        "lsad_values": rows(
            "SELECT funcstat, count(*) FROM t GROUP BY 1 ORDER BY 2 DESC"
        ),
        "agency_type_counts": rows(
            "SELECT agency_type_code, agency_type, count(*) FROM t "
            "WHERE agency_type IS NOT NULL GROUP BY 1, 2 ORDER BY 3 DESC"
        ),
        "status_counts": rows(
            "SELECT status, count(*) FROM t WHERE status IS NOT NULL "
            "GROUP BY 1 ORDER BY 2 DESC"
        ),
        "grade_agree": one(
            "SELECT count(*) FROM t WHERE grade_lowest_sdb = grade_lowest_ccd "
            "AND grade_highest_sdb = grade_highest_ccd"
        ),
        "grade_both": one(
            "SELECT count(*) FROM t WHERE grade_lowest_ccd IS NOT NULL "
            "AND grade_highest_ccd IS NOT NULL"
        ),
        "bbox": con.execute(
            "SELECT min(bbox.xmin), min(bbox.ymin), max(bbox.xmax), "
            "max(bbox.ymax) FROM t"
        ).fetchone(),
        "top_enroll": rows(
            "SELECT district_name, state, enrollment_total, "
            "schools_operational FROM t WHERE enrollment_total IS NOT NULL "
            "ORDER BY enrollment_total DESC, district_name LIMIT 5"
        ),
        "stl_counts": rows(
            "SELECT district_type, count(*) c, sum(enrollment_total) e FROM t "
            f"WHERE county_fips_ccd IN ({STL_COUNTY_SQL}) "
            "GROUP BY 1 ORDER BY c DESC, 1"
        ),
        "stl_total": one(
            "SELECT count(*) FROM t WHERE county_fips_ccd IN "
            f"({STL_COUNTY_SQL})"
        ),
        "stl_top": rows(
            "SELECT district_name, county_name_ccd, enrollment_total FROM t "
            f"WHERE county_fips_ccd IN ({STL_COUNTY_SQL}) "
            "AND enrollment_total IS NOT NULL "
            "ORDER BY enrollment_total DESC, district_name LIMIT 5"
        ),
        "attribute_join": stamps["edge:attribute_join"],
    }


# --- build -----------------------------------------------------------------------
def build() -> None:
    log(COLLECTION_ID, f"building school districts for {SCHOOL_YEAR}")

    shp_path = boundary_shapefile()
    lid = layer_id()
    item = _fetch_json(ITEM_JSON)
    attributes_path = download_attributes(lid)

    boundaries, source_crs = load_boundaries(shp_path)
    log(COLLECTION_ID,
        f"{len(boundaries)} boundary features, source CRS {source_crs}")
    attributes = load_attributes(attributes_path)
    log(COLLECTION_ID, f"{len(attributes)} attribute rows")

    boundary_ids = set(boundaries["leaid"])
    attribute_ids = set(attributes["leaid"])
    attribute_join = {
        "boundary_rows": int(len(boundaries)),
        "attribute_rows": int(len(attributes)),
        "matched": int(len(boundary_ids & attribute_ids)),
        "boundary_without_attributes": int(len(boundary_ids - attribute_ids)),
        "attributes_without_boundary": int(len(attribute_ids - boundary_ids)),
        "attributes_without_boundary_examples": sorted(
            attribute_ids - boundary_ids
        )[:20],
    }
    log(COLLECTION_ID, f"attribute join: {attribute_join}")

    import geopandas as gpd

    merged = boundaries.merge(attributes, on="leaid", how="left")
    merged = gpd.GeoDataFrame(merged, geometry="geometry", crs=boundaries.crs)
    if len(merged) != len(boundaries):
        raise SystemExit(
            f"the join changed the row count: {len(boundaries)} boundary "
            f"features became {len(merged)} rows"
        )

    enrollment = merged["enrollment_total"].astype("Float64")
    area = merged["land_area_km2"].astype("Float64")
    merged["students_per_km2"] = (
        (enrollment / area).where(area > 0).round(2).astype("Float64")
    )

    COLL_DIR.mkdir(parents=True, exist_ok=True)
    final_parquet = STAGE / f"{COLLECTION_ID}.parquet"
    merged.to_parquet(
        final_parquet, write_covering_bbox=True, schema_version="1.1.0",
        compression="zstd", compression_level=15,
    )
    resort = tiles_lib.hilbert_resort(final_parquet)
    log(COLLECTION_ID, f"write: {resort}")

    import duckdb
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    con.execute(f"CREATE VIEW t AS SELECT * FROM read_parquet('{final_parquet}')")

    blues = ["#dbeafe", "#93c5fd", "#3b82f6", "#1d4ed8", "#1e3a8a"]
    stats = {
        "enrollment_edges": _measure_edges(
            merged["enrollment_total"].astype("Float64").astype("float64"),
            blues, round_to=0,
        ),
        "density_edges": _measure_edges(
            merged["students_per_km2"].astype("Float64").astype("float64"),
            blues, round_to=2,
        ),
        "ratio_edges": _measure_edges(
            merged["student_teacher_ratio"].astype("float64"),
            ["#fef3c7", "#fcd34d", "#f59e0b", "#b45309", "#78350f"],
        ),
    }
    log(COLLECTION_ID, f"style breaks: {stats}")

    include_props = [
        "leaid", "district_name", "state_fips", "district_type",
        "agency_name", "agency_type", "status", "locale", "city", "state",
        "grade_lowest_ccd", "grade_highest_ccd", "schools_operational",
        "locale_code",
        "enrollment_total", "teachers_fte", "student_teacher_ratio",
        "land_area_km2", "students_per_km2", "county_fips_ccd",
    ]
    pmtiles_path = COLL_DIR / f"{COLLECTION_ID}.pmtiles"
    tile_stats = tiles_lib.tylertoo(
        final_parquet, pmtiles_path,
        layer="school_districts", name="School districts",
        description="US public school district boundaries from NCES EDGE, "
                     "with Common Core of Data enrollment and staff columns",
        attribution="NCES EDGE and Common Core of Data (public domain)",
        include=include_props,
    )
    log(COLLECTION_ID, f"tylertoo: {tile_stats}")

    styles_lib.write_style_files(COLL_DIR, _style_docs(pmtiles_path.name, stats))

    import shutil
    shutil.copy2(final_parquet, COLL_DIR / final_parquet.name)
    data_path = COLL_DIR / final_parquet.name

    thumb_lib.render_thumbnail(
        COLL_DIR / "styles" / "district-type.json", data_path,
        COLL_DIR / "thumbnail.png",
    )

    stamps = {
        "edge:school_year": SCHOOL_YEAR,
        "edge:boundary_file": SDB_NAME,
        "edge:boundary_geo_year": TIGER_VINTAGE_OF_BOUNDARIES,
        "edge:boundary_source_crs": source_crs,
        "edge:item_id": ITEM_ID,
        "edge:item_modified": item.get("modified"),
        "edge:layer_id": lid,
        "edge:attribute_join": attribute_join,
        "edge:extracted": now_iso(),
    }
    stats_rows = _measure_common(con, stamps)
    stamps["edge:mtfcc_by_district_type"] = [
        {"mtfcc": mtfcc, "district_type": dtype, "rows": n}
        for mtfcc, dtype, n in stats_rows["mtfcc_cross"]
    ]
    temporal = ("2024-08-01T00:00:00Z", "2025-07-31T00:00:00Z")
    tile_fields = _tile_fields(pmtiles_path)

    stac_lib.write_collection(
        sub_catalog=SUB_CATALOG,
        collection_id=COLLECTION_ID,
        bbox=list(stats_rows["bbox"]),
        temporal=temporal,
        row_count=stats_rows["n_total"],
        data_path=data_path,
        pmtiles_path=pmtiles_path,
        extra_fields=stamps,
        **_collection_text(stats_rows, stamps, tile_fields),
    )

    _write_docs(stats_rows, {**stamps, "temporal": temporal}, tile_fields)

    touched = stac_lib.regenerate_links()
    log(COLLECTION_ID, f"regenerated child links in {len(touched)} file(s)")
    touched_docs = stac_lib.regenerate_catalog_docs()
    log(COLLECTION_ID, f"regenerated collections tables in {len(touched_docs)} README(s)")
    stac_lib.rollup_updated()
    con.close()
    log(COLLECTION_ID, "build complete")


# --- docs -------------------------------------------------------------------------
def _stamps() -> dict:
    coll = json.loads((COLL_DIR / "collection.json").read_text())
    stamps = {k: v for k, v in coll.items() if k.startswith("edge:")}
    stamps["temporal"] = coll["extent"]["temporal"]["interval"][0]
    return stamps


def _tile_fields(pmtiles_path: Path) -> list:
    layers = tiles_lib.pmtiles_layers(pmtiles_path)
    return next(iter(layers.values()))


def docs() -> None:
    """Write the docs again from the published file.

    This path makes no network call and changes no data file.

    Run: python3 tools/build_edge_sdb.py --docs-only
    """
    import duckdb

    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    data_path = COLL_DIR / f"{COLLECTION_ID}.parquet"
    con.execute(f"CREATE VIEW t AS SELECT * FROM read_parquet('{data_path}')")
    stamps = _stamps()
    stats = _measure_common(con, stamps)
    con.close()
    tile_fields = _tile_fields(COLL_DIR / f"{COLLECTION_ID}.pmtiles")
    _refresh_collection_text(_collection_text(stats, stamps, tile_fields))
    _write_docs(stats, stamps, tile_fields)
    log(COLLECTION_ID, "docs regenerated (docs-only; no network, no rebuild)")


def _refresh_collection_text(text: dict) -> None:
    """Write the generated text of collection.json again, without a
    rebuild. It does not change ``updated``, the extent, the row count or
    an ``edge:`` field."""
    meta = meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID)
    cpath = stac_lib.coll_path(SUB_CATALOG, COLLECTION_ID)
    path = COLL_DIR / "collection.json"
    coll = json.loads(path.read_text())

    coll["title"] = text["title"]
    coll["description"] = text["description"]
    coll["license"] = meta["license"]
    coll["keywords"] = text["keywords"]
    coll["providers"] = [*meta["providers"], HOST_PROVIDER]
    coll["attribution"] = meta["attribution"]
    coll["table:columns"] = text["columns"]

    assets = coll["assets"]
    assets["data"]["title"] = text["data_title"]
    assets["data"]["description"] = text["data_description"]
    assets["pmtiles"]["title"] = text["pmtiles_title"]
    assets["pmtiles"]["description"] = text["pmtiles_description"]
    assets["thumbnail"]["description"] = text["thumbnail_description"]
    for style in text["styles"]:
        key = "style-" + style["file"].removesuffix(".json")
        assets[key] = styles_lib.style_asset(
            path.parent, style["file"], style["title"], style["default"],
            style["description"],
        )
    for src in meta.get("source_assets", []):
        asset = assets[src["key"]]
        asset["title"] = src["title"]
        if src.get("description"):
            asset["description"] = src["description"]

    authored = [
        *(
            {"rel": src.get("rel", "related"), "href": src["href"],
             "type": src["type"], "title": src["title"],
             **({"description": src["description"]}
                if src.get("description") else {})}
            for src in meta.get("source_links", [])
        ),
        *meta.get("links", []),
    ]
    structural = [
        link for link in coll["links"]
        if link.get("rel") in ("root", "parent", "describedby", "agents")
    ]
    pmtiles_links = [
        {**link, "title": text["pmtiles_title"]}
        for link in coll["links"] if link.get("rel") == "pmtiles"
    ]
    coll["links"] = [
        *structural,
        {"rel": "via", "href": meta["source_page"], "type": "text/html",
         "title": f"{meta['source_name']} (original source)"},
        {"rel": "license", "href": meta["license_url"], "type": "text/html",
         "title": meta["license_title"]},
        *stac_lib.nav_contract_links(f"{cpath}/collection.json"),
        *authored,
        *pmtiles_links,
    ]
    path.write_text(json.dumps(coll, indent=2, ensure_ascii=False) + "\n")


def _write_docs(stats: dict, stamps: dict, tile_fields: list) -> None:
    readme_lib.write_readme(
        SUB_CATALOG, COLLECTION_ID, _readme_body(stats, stamps),
    )
    (COLL_DIR / "AGENTS.md").write_text(_agents_md(stats, stamps, tile_fields))


# --- collection.json text -----------------------------------------------------------
def _collection_text(s: dict, stamps: dict, tile_fields: list) -> dict:
    return {
        "title": TITLE,
        "description": _description(s),
        "keywords": [
            "education", "school districts", "boundaries", "K-12",
            "Common Core of Data", "CCD", "EDGE", "NCES", "enrollment",
            "local education agency",
        ],
        "columns": _table_columns(s),
        "data_title": f"{TITLE}, GeoParquet (polygons)",
        "data_description": (
            "One row for each district of the EDGE composite school "
            f"district boundary file for school year {SCHOOL_YEAR}, with "
            "the Common Core of Data directory and membership columns "
            "joined on the agency id, and polygon geometry in OGC:CRS84. "
            "See AGENTS.md for tested queries."
        ),
        "pmtiles_title": f"{TITLE}, PMTiles (layer: school_districts)",
        "pmtiles_description": (
            "Vector tiles of the same polygons. The layer "
            f"`school_districts` has {len(tile_fields)} attributes: "
            f"{', '.join(tile_fields)}."
        ),
        "thumbnail_description": (
            "Preview rendered from the default District type style, "
            "colored by `district_type`."
        ),
        "styles": [
            {"file": "district-type.json", "title": "District type",
             "default": True, "description": (
                 "Districts colored by `district_type`: unified, "
                 "elementary, secondary or administrative."
             )},
            {"file": "enrollment.json", "title": "Enrollment",
             "default": False, "description": (
                 "Districts colored by `enrollment_total` on a sequential "
                 "ramp with measured quantile breaks."
             )},
            {"file": "students-per-km2.json",
             "title": "Students per square kilometre", "default": False,
             "description": (
                 "Districts colored by `students_per_km2`, which separates "
                 "a dense urban district from a large rural one."
             )},
            {"file": "student-teacher-ratio.json",
             "title": "Student teacher ratio", "default": False,
             "description": (
                 "Districts colored by `student_teacher_ratio` on a "
                 "sequential ramp with measured quantile breaks."
             )},
            {"file": "locale.json", "title": "Locale", "default": False,
             "description": (
                 "Districts colored by `locale`, the urban-centric locale "
                 "class of the agency, from city to remote rural."
             )},
        ],
    }


def _description(s: dict) -> str:
    body = (
        "Public school district boundaries from the NCES EDGE composite "
        f"school district boundary file for school year {SCHOOL_YEAR}: "
        f"{s['n_total']:,} rows, one for each district, as polygons. The "
        "Common Core of Data directory and membership columns are joined "
        f"on the agency id, so {s['n_enrollment']:,} rows carry a student "
        "membership, a count of operational schools, teachers in "
        "full-time equivalents and a locale class. The districts with a "
        f"membership report {s['enrollment_sum']:,} students in "
        f"{s['schools_sum']:,} operational schools. The "
        "[AGENTS.md](AGENTS.md) guide lists the keys, the district-type "
        "derivation and tested queries."
    )
    return meta_lib.render_description(
        meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID), body,
    )


# --- README body ---------------------------------------------------------------------
def _data_url() -> str:
    return (
        "https://data.source.coop/portolan-mirrors/us-federal-data/"
        f"{SUB_CATALOG}/{COLLECTION_ID}/{COLLECTION_ID}.parquet"
    )


def _count(value) -> str:
    return "-" if value is None else f"{int(value):,}"


def _readme_body(s: dict, stamps: dict) -> str:
    data_url = _data_url()
    total = s["n_total"]
    join = s["attribute_join"]
    row_count_check = readme_lib.claim_check(
        "edge-row-count",
        f"SELECT count(*) AS n FROM read_parquet('{data_url}') "
        f"HAVING n != {total};",
    )
    type_check = readme_lib.claim_check(
        "edge-district-type-counts",
        "SELECT district_type, count(*) AS n FROM read_parquet('"
        f"{data_url}') WHERE district_type IS NOT NULL GROUP BY district_type "
        "HAVING (district_type, n) NOT IN ("
        + ", ".join(
            f"('{label}', {n})" for label, n, _ in s["type_counts"]
            if label is not None
        ) + ");",
    )
    stl_check = readme_lib.claim_check(
        "edge-st-louis-region-count",
        f"SELECT count(*) AS n FROM read_parquet('{data_url}') "
        f"WHERE county_fips_ccd IN ({STL_COUNTY_SQL}) HAVING n != "
        f"{s['stl_total']};",
    )
    type_rows = "\n".join(
        f"| `{label if label is not None else 'NULL'}` | {n:,} | {_count(e)} |"
        for label, n, e in s["type_counts"]
    )
    top_rows = "\n".join(
        f"| {name} | {state} | {n:,} | {_count(sch)} |"
        for name, state, n, sch in s["top_enroll"]
    )
    stl_top_rows = "\n".join(
        f"| {name} | {county} | {n:,} |" for name, county, n in s["stl_top"]
    )
    bbox = s["bbox"]
    return f"""
Public school district boundaries from the NCES
[EDGE composite school district boundary file]({SDB_PAGE}) for school
year {SCHOOL_YEAR}: **{total:,} rows**, one for each district, as
polygons. The Common Core of Data directory and membership columns are
joined on the seven-character agency id, so a single query answers both
"where is this district" and "how many students does it report".
{row_count_check}

## What a row is

One row for each district of the boundary file, keyed on `leaid`. Rows
and student membership by `district_type`:

| `district_type` | Rows | Students |
|---|---:|---:|
{type_rows}
{type_check}

`district_type` comes from the LEA code column that holds a value, not
from `mtfcc`. [AGENTS.md](AGENTS.md#district-type-and-mtfcc) gives the
measured cross-tab and the reason.

## Coverage

- {join['matched']:,} of the {join['boundary_rows']:,} boundary features
  matched a characteristics row. {join['boundary_without_attributes']:,}
  did not, and those rows carry NULL in every Common Core of Data column.
  {join['attributes_without_boundary']:,} characteristics rows had no
  boundary feature and are not in this file.
- {s['n_enrollment']:,} rows carry an `enrollment_total`. Those rows
  report {s['enrollment_sum']:,} students in {s['schools_sum']:,}
  operational schools.
- The measured extent is
  [{bbox[0]:.4f}, {bbox[1]:.4f}, {bbox[2]:.4f}, {bbox[3]:.4f}] (longitude,
  latitude).
- The file covers {s['n_states']} state-level FIPS codes.

## Quick Start

The largest districts by student membership:

```sql
SELECT district_name, state, enrollment_total, schools_operational
FROM read_parquet('{data_url}')
ORDER BY enrollment_total DESC NULLS LAST, district_name
LIMIT 5;
```

Result:

| District | State | Students | Schools |
|---|---|---:|---:|
{top_rows}

The largest districts whose agency office sits in a St. Louis, MO-IL
metropolitan county:

```sql
SELECT district_name, county_name_ccd, enrollment_total
FROM read_parquet('{data_url}')
WHERE county_fips_ccd IN ({STL_COUNTY_SQL})
  AND enrollment_total IS NOT NULL
ORDER BY enrollment_total DESC, district_name
LIMIT 5;
```

Result:

| District | County | Students |
|---|---|---:|
{stl_top_rows}

That filter returns {s['stl_total']:,} districts across the 15 counties
of that metropolitan area.
{stl_check}

## Suggested uses

{meta_lib.render_suggested_uses(meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID))}

Other uses: a point-in-polygon lookup of the district that covers an
address, a map of `students_per_km2` to separate a dense urban district
from a large rural one, and a join to
[`public_schools`](../public_schools/README.md) on `leaid` to list every
school of one district.

## Limitations

- A district polygon can cross a county line, so `county_fips_ccd` names
  the county of the agency office rather than every county the polygon
  covers. Use a spatial join for the second question.
- The boundary file and the attributes both describe school year
  {SCHOOL_YEAR}. The boundary geography is TIGER/Line
  {stamps['edge:boundary_geo_year']}, one vintage behind the
  `tiger_vintage` the rest of this catalog joins on. See
  [AGENTS.md](AGENTS.md#source-and-vintage).
- `student_teacher_ratio` is published, not recomputed.
""".strip()


# --- AGENTS.md -----------------------------------------------------------------------
def _agents_md(s: dict, stamps: dict, tile_fields: list) -> str:
    data_url = _data_url()
    total = s["n_total"]
    join = s["attribute_join"]
    start, end = (value[:10] for value in stamps["temporal"])
    mtfcc_rows = "\n".join(
        f"| `{mtfcc}` | `{dtype if dtype is not None else 'NULL'}` | {n:,} |"
        for mtfcc, dtype, n in s["mtfcc_cross"]
    )
    agency_rows = "\n".join(
        f"| {code} | `{label}` | {n:,} |"
        for code, label, n in s["agency_type_counts"]
    )
    status_rows = "\n".join(
        f"| `{label}` | {n:,} |" for label, n in s["status_counts"]
    )
    funcstat_rows = "\n".join(
        f"| `{label if label is not None else 'NULL'}` | {n:,} |"
        for label, n in s["lsad_values"]
    )
    stl_rows = "\n".join(
        f"| `{label if label is not None else 'NULL'}` | {n:,} | {_count(e)} |"
        for label, n, e in s["stl_counts"]
    )
    leaid_check = readme_lib.claim_check(
        "edge-leaid-unique",
        f"SELECT leaid, count(*) AS n FROM read_parquet('{data_url}') "
        "GROUP BY leaid HAVING n > 1 LIMIT 10;",
    )
    type_source_check = readme_lib.claim_check(
        "edge-district-type-from-lea-codes",
        f"SELECT leaid, district_type FROM read_parquet('{data_url}') "
        "WHERE district_type = 'Unified' AND unsdlea IS NULL LIMIT 10;",
    )
    mtfcc_check = readme_lib.claim_check(
        "edge-mtfcc-cross-tab",
        "SELECT mtfcc, district_type, count(*) AS n FROM read_parquet('"
        f"{data_url}') GROUP BY mtfcc, district_type HAVING "
        "(mtfcc, coalesce(district_type, 'NULL'), n) NOT IN ("
        + ", ".join(
            f"('{mtfcc}', '{dtype if dtype is not None else 'NULL'}', {n})"
            for mtfcc, dtype, n in s["mtfcc_cross"]
        ) + ");",
    )
    join_check = readme_lib.claim_check(
        "edge-attribute-join-coverage",
        "SELECT count(*) FILTER (WHERE survey_year IS NULL) AS unmatched "
        f"FROM read_parquet('{data_url}') HAVING unmatched != "
        f"{join['boundary_without_attributes']};",
    )
    crs_check = readme_lib.crs_claim_check(
        "edge-geoparquet-crs", [data_url], "OGC:CRS84",
    )
    text = f"""# Agent guide: {TITLE}

One row for each district of the NCES EDGE composite school district
boundary file for school year {SCHOOL_YEAR}, with the Common Core of
Data directory and membership columns joined on the agency id. The file
is GeoParquet 1.1 with WKB polygons and multipolygons in OGC:CRS84, a
`bbox` covering column and zstd compression.

Data: `{data_url}`

## Keys

| Column | Use |
|---|---|
| `leaid` | NCES agency id, 7 characters. It is `GEOID` on the boundary file and `LEAID` on the characteristics service. The file has {s['n_leaid']:,} distinct values in {total:,} rows. |
| `state_fips` | The first two characters of `leaid`. |
| `st_leaid` | The state's own agency id. It is not `leaid`. |
| `county_fips_ccd` | The county of the agency office, not of the polygon. |

`leaid` is unique in this file:
{leaid_check}

`education/public_schools` carries the same id in its own `leaid`
column, so a school joins to its district with
`schools.leaid = districts.leaid`. There is no shared key with
`education/private_schools`, which keys on `ppin`.

## Source and vintage

Two sources, both for school year {SCHOOL_YEAR}:

| Source | What it gives |
|---|---|
| `{stamps['edge:boundary_file']}.zip` | the polygons, the LEA code columns, the grade range and the area figures |
| NCES "School District Characteristics - Current" feature service, layer {stamps['edge:layer_id']} | the Common Core of Data directory and membership columns for each agency id |

The boundary file declares `{stamps['edge:boundary_source_crs']}` and
this collection declares OGC:CRS84, so the build reprojected it:
{crs_check}

`geo_year` on every row is the TIGER/Line vintage of the boundaries,
{stamps['edge:boundary_geo_year']}. The rest of this catalog joins on the
`tiger_vintage` pinned in `tools/sources.yaml`, which is one year later,
so a boundary here and a county polygon there can disagree along a line
that moved between the two vintages. The
[catalog AGENTS.md](../../AGENTS.md) explains the pinned vintage.

The temporal extent in collection.json is {start} to {end}, school year
{SCHOOL_YEAR}. The build ran on {stamps['edge:extracted'][:10]}.

NCES publishes a boundary zip for a school year months before the
characteristics service carries that year's Common Core of Data columns.
On {PAGES_READ}, `{NEXT_SDB_NAME}.zip` was published for the next school
year while the service still reported `{SCHOOL_YEAR}`. This collection
takes the newest year both sources agree on, and `probe()` in
`tools/build_edge_sdb.py` checks both before it calls a rebuild due.

### The join between the two sources

| | Rows |
|---|---:|
| Boundary features | {join['boundary_rows']:,} |
| Characteristics rows | {join['attribute_rows']:,} |
| Agency ids in both | {join['matched']:,} |
| Boundary features with no characteristics row | {join['boundary_without_attributes']:,} |
| Characteristics rows with no boundary feature | {join['attributes_without_boundary']:,} |
{join_check}

A boundary feature with no match carries NULL in `survey_year` and in
every other Common Core of Data column. A characteristics row with no
boundary feature is not in this file; `edge:attribute_join` in
[collection.json](collection.json) lists examples of those agency ids.

## District type and MTFCC

The boundary file writes an `MTFCC` feature class code on every row, and
the codes in this file do not carry the meaning the Census TIGER
documentation gives them: `G5400` sits on the elementary districts here
rather than the unified ones. The builder therefore derives
`district_type` from which of `unsdlea`, `elsdlea`, `scsdlea` and
`sdadmlea` holds a value, and never from `mtfcc`:
{type_source_check}

The measured cross-tab, which `edge:mtfcc_by_district_type` in
[collection.json](collection.json) also holds:

| `mtfcc` | `district_type` | Rows |
|---|---|---:|
{mtfcc_rows}
{mtfcc_check}

`district_type` is NULL on {s['n_no_type']:,} rows, where no LEA code
column or more than one holds a value.

## Agency type, status and functional status

| `agency_type_code` | `agency_type` | Rows |
|---|---|---:|
{agency_rows}

| `status` | Rows |
|---|---:|
{status_rows}

| `funcstat` | Rows |
|---|---:|
{funcstat_rows}

## Quirks a query will hit

- The [EDGE page]({SDB_PAGE}), read on {PAGES_READ}, prints these notes
  beside this school year: "{ACS_PERIOD_QUOTE}"
  "{PSEUDO_DISTRICT_QUOTE}" "{SINGLE_DISTRICT_QUOTE}" So one row can
  cover a whole state, and a pseudo-district row describes a service
  area rather than a governing body.
- The grade columns come from both sources. `grade_lowest_sdb` and
  `grade_highest_sdb` are LOGRADE and HIGRADE of the boundary file;
  `grade_lowest_ccd` and `grade_highest_ccd` are GSLO and GSHI of the
  directory. The two pairs agree on {s['grade_agree']:,} of the
  {s['grade_both']:,} rows where the directory pair has a value.
- `district_name` is the boundary file's NAME and `agency_name` is the
  directory's LEA_NAME. They are not always the same string.
- `internal_point_latitude` and `internal_point_longitude` are the
  boundary file's own point inside the polygon.
  `office_latitude` and `office_longitude` are the agency office. They
  are different points.
- `county_fips_ccd` is the county of the agency office. A district
  polygon can cross a county line, so this column does not list every
  county the district covers.
- An administrative district polygon can overlap another district's
  polygon, because the two describe different things. Filter on
  `district_type` before you treat the layer as a partition of the
  country.
- The geometry is in degrees. Use `ST_Area` on a projected copy, or the
  published `land_area_m2`, rather than the degree area.

## Recipes

Districts and students for each state:

```sql
SELECT state_fips, count(*) AS districts,
       sum(enrollment_total) AS students,
       sum(schools_operational) AS schools
FROM read_parquet('{data_url}')
GROUP BY state_fips
ORDER BY students DESC NULLS LAST
LIMIT 10;
```

The St. Louis region, by district type. The 15 GEOIDs are the counties of
the St. Louis, MO-IL Metropolitan Statistical Area, matched on the county
of the agency office:

```sql
SELECT district_type, count(*) AS districts,
       sum(enrollment_total) AS students
FROM read_parquet('{data_url}')
WHERE county_fips_ccd IN ({STL_COUNTY_SQL})
GROUP BY district_type
ORDER BY districts DESC;
```

Result:

| `district_type` | Districts | Students |
|---|---:|---:|
{stl_rows}

The district that covers one point:

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT leaid, district_name, district_type, enrollment_total
FROM read_parquet('{data_url}')
WHERE bbox.xmin <= -90.1994 AND bbox.xmax >= -90.1994
  AND bbox.ymin <= 38.6270 AND bbox.ymax >= 38.6270
  AND ST_Contains(geometry, ST_Point(-90.1994, 38.6270));
```

Every school of one district, by joining `education/public_schools` on
`leaid`. `2929280` is the St. Louis City School District:

```sql
SELECT d.district_name, s.school_name, s.school_level, s.enrollment_total
FROM read_parquet('{data_url}') d
JOIN read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/public_schools/public_schools.parquet') s
  ON s.leaid = d.leaid
WHERE d.leaid = '2929280'
ORDER BY s.enrollment_total DESC NULLS LAST, s.school_name
LIMIT 10;
```

The densest districts by students for each square kilometre, among those
with at least five thousand students:

```sql
SELECT district_name, state, enrollment_total, land_area_km2,
       students_per_km2
FROM read_parquet('{data_url}')
WHERE enrollment_total >= 5000 AND students_per_km2 IS NOT NULL
ORDER BY students_per_km2 DESC
LIMIT 10;
```

## How this file was built

`tools/build_edge_sdb.py` downloads the EDGE composite boundary zip,
reads its shapefile and reprojects it to OGC:CRS84, reads every
attribute row of the characteristics service with `returnGeometry=false`
and the service's own page size, left-joins the attributes onto the
boundary features on the agency id, derives `district_type` and
`students_per_km2`, writes GeoParquet 1.1 with a `bbox` covering column
through `geopandas.to_parquet`, and reorders the rows along a Hilbert
curve with `lib.tiles.hilbert_resort`.

The PMTiles layer is `school_districts`. It has {len(tile_fields)}
attributes: {", ".join(f"`{f}`" for f in tile_fields)}.
"""
    return text.strip() + "\n"


if __name__ == "__main__":
    import sys

    if "--docs-only" in sys.argv:
        docs()
    else:
        build()
