#!/usr/bin/env python3
"""Builder for education/public_schools.

NCES publishes the Common Core of Data (CCD) "Public School
Characteristics" layer through its own ArcGIS Hub organization. The
item page is
https://nces.maps.arcgis.com/home/item.html?id=5cd68dad64f641f6b847367493e92657
("Public School Characteristics - Current"), and the layer carries a
point for each public elementary and secondary school in the current CCD
collection, with directory, grade-span, enrollment and staff columns.

How the builder reads the source:

- ``SERVICE_URL`` is the hosted feature service behind that item. The
  builder reads ``layers`` from the service root and keeps the one layer
  the service publishes, so a layer id change upstream stops the build
  rather than making it download nothing.
- The CSV comes from the ArcGIS Hub download API, with the layer id in
  the query string. A plain item link answers 400, and ``layers=0``
  answers 404, because the one layer of this service has the id 1.
- ``LATCOD`` and ``LONCOD`` are the degree coordinates. ``X`` and ``Y``
  in the same CSV are Web Mercator metres for the same point, so the
  builder reads the degree pair and keeps neither projected column.
- The item description states the three codes for a value that is not a
  count. ``MISSING_CODES`` holds them, and ``to_count`` replaces each
  one with NULL.

Probe type in tools/sources.yaml is "last-modified". ``probe()`` compares
the item's own ``modified`` timestamp with the one recorded in
collection.json.
"""
from __future__ import annotations

import json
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
from lib.fedcommon import HOST_PROVIDER, STAGING, USER_AGENT, log, now_iso

SUB_CATALOG = "education"
COLLECTION_ID = "public_schools"
TITLE = "Public schools"

STAGE = STAGING / "ccd_schools"
COLL_DIR = stac_lib.CATALOG / SUB_CATALOG / COLLECTION_ID

# The ArcGIS Hub item and the hosted feature service behind it.
ITEM_ID = "5cd68dad64f641f6b847367493e92657"
ITEM_PAGE = (
    "https://nces.maps.arcgis.com/home/item.html?id=5cd68dad64f641f6b847367493e92657"
)
ITEM_JSON = (
    "https://www.arcgis.com/sharing/rest/content/items/"
    f"{ITEM_ID}?f=json"
)
SERVICE_URL = (
    "https://services1.arcgis.com/Ua5sjt3LWTPigjyD/arcgis/rest/services/"
    "School_Characteristics_Current/FeatureServer"
)
HUB_DOWNLOAD = (
    f"https://hub.arcgis.com/api/download/v1/items/{ITEM_ID}/csv"
)

# The school year the layer covers, read back from the data and checked
# against this constant.
SURVEY_YEAR = "2024-2025"

# Pages a person read, and the date they read them.
PAGES_READ = "2026-12-13"
EDGE_PAGE = "https://nces.ed.gov/programs/edge/Geographic/SchoolLocations"
CCD_FILES_PAGE = "https://nces.ed.gov/ccd/files.asp"

# The item description's own table of codes for a value that is not a
# count. The builder replaces each with NULL.
MISSING_CODES = {
    -1: "Indicates that the data are missing.",
    -2: "Indicates that the data are not applicable.",
    -9: "Indicates that the data do not meet NCES data quality standards.",
}
# The same three codes appear as one letter in a text column.
MISSING_LETTERS = {"M": -1, "N": -2}

ITEM_PUBLIC_DOMAIN_QUOTE = (
    "All information contained in this file is in the public domain."
)
ITEM_POINT_QUOTE = (
    "CCD school and agency point locations are derived from reported "
    "information about the physical location of schools and agency "
    "administrative offices."
)

# GSLO and GSHI codes, from the grade columns of the same file (PK, KG,
# G01..G13, UG, AE each have their own enrollment column in this layer,
# which is what fixes the meaning of each code).
GRADE_LABELS = {
    "PK": "Prekindergarten",
    "KG": "Kindergarten",
    "01": "Grade 1", "02": "Grade 2", "03": "Grade 3", "04": "Grade 4",
    "05": "Grade 5", "06": "Grade 6", "07": "Grade 7", "08": "Grade 8",
    "09": "Grade 9", "10": "Grade 10", "11": "Grade 11", "12": "Grade 12",
    "13": "Grade 13",
    "UG": "Ungraded",
    "AE": "Adult education",
}
# The grade enrollment columns, source name to output name.
GRADE_COLUMNS = {
    "PK": "enrollment_pk", "KG": "enrollment_kg",
    "G01": "enrollment_g01", "G02": "enrollment_g02",
    "G03": "enrollment_g03", "G04": "enrollment_g04",
    "G05": "enrollment_g05", "G06": "enrollment_g06",
    "G07": "enrollment_g07", "G08": "enrollment_g08",
    "G09": "enrollment_g09", "G10": "enrollment_g10",
    "G11": "enrollment_g11", "G12": "enrollment_g12",
    "G13": "enrollment_g13",
    "UG": "enrollment_ungraded", "AE": "enrollment_adult_education",
}
# The race and ethnicity total columns, source name to output name. The
# layer also carries a male and a female column for each of these; the
# builder keeps the totals and states the omission in changes_note.
RACE_COLUMNS = {
    "AM": "enrollment_american_indian_alaska_native",
    "AS_": "enrollment_asian",
    "BL": "enrollment_black",
    "HI": "enrollment_hispanic",
    "HP": "enrollment_pacific_islander",
    "TR": "enrollment_two_or_more_races",
    "WH": "enrollment_white",
}
# The columns that share one row-level reason for a NULL value, measured
# by `_measure_reason_group` and stated in AGENTS.md.
ENROLLMENT_GROUP = [
    "enrollment_total", "students_total", "enrollment_male",
    "enrollment_female", *RACE_COLUMNS.values(),
]


def _fetch(url: str) -> bytes:
    req = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(req, timeout=600) as resp:  # noqa: S310 - fixed https NCES URL
        return resp.read()


def _fetch_json(url: str) -> dict:
    return json.loads(_fetch(url).decode("utf-8"))


def item_json() -> dict:
    """The ArcGIS item record of the published layer."""
    return _fetch_json(ITEM_JSON)


def layer_id() -> int:
    """The id of the one layer this feature service publishes.

    Read from the service root rather than written here: the service has
    one layer and its id is 1, so a hardcoded 0 downloads nothing (the
    download API answers "Layer does not exist").
    """
    doc = _fetch_json(f"{SERVICE_URL}?f=json")
    layers = doc.get("layers") or []
    if len(layers) != 1:
        raise SystemExit(
            f"{SERVICE_URL} publishes {len(layers)} layer(s); this builder "
            "reads a service with exactly one"
        )
    return int(layers[0]["id"])


def service_count(lid: int) -> int:
    """The feature count the service itself reports, for a cross-check
    against the row count of the downloaded CSV."""
    doc = _fetch_json(
        f"{SERVICE_URL}/{lid}/query?where=1%3D1&returnCountOnly=true&f=json"
    )
    return int(doc["count"])


def download_csv() -> Path:
    """Download the layer as CSV, once, under staging."""
    dest = STAGE / f"public_schools_{SURVEY_YEAR}.csv"
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    lid = layer_id()
    url = f"{HUB_DOWNLOAD}?redirect=true&layers={lid}"
    log(COLLECTION_ID, f"downloading layer {lid} as CSV from {url}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    part.write_bytes(_fetch(url))
    part.rename(dest)
    return dest


# --- Reading ---------------------------------------------------------------
def to_count(series: pd.Series) -> pd.Series:
    """`series` as a nullable integer, with each ``MISSING_CODES`` code
    replaced by NULL."""
    value = pd.to_numeric(series, errors="coerce")
    return value.where(~value.isin(MISSING_CODES)).astype("Int32")


def to_float(series: pd.Series) -> pd.Series:
    """`series` as a float, with each ``MISSING_CODES`` code replaced by
    NULL."""
    value = pd.to_numeric(series, errors="coerce")
    return value.where(~value.isin(MISSING_CODES))


def reason_for(series: pd.Series) -> pd.Series:
    """The ``MISSING_CODES`` text of each row of `series`, NULL where the
    row holds a real count."""
    value = pd.to_numeric(series, errors="coerce")
    return value.map(MISSING_CODES).astype("string")


def clean_text(series: pd.Series) -> pd.Series:
    """`series` stripped, with a blank string and each
    ``MISSING_LETTERS`` letter replaced by NULL."""
    out = series.astype("string").str.strip()
    return out.replace({"": None, **{k: None for k in MISSING_LETTERS}})


def load_schools(csv_path: Path) -> pd.DataFrame:
    """One row for each school of the downloaded CSV."""
    df = pd.read_csv(csv_path, dtype=str, encoding="utf-8-sig", low_memory=False)
    years = sorted(set(df["SURVYEAR"].dropna()))
    if years != [SURVEY_YEAR]:
        raise SystemExit(
            f"the layer covers {years}, not [{SURVEY_YEAR!r}]. Update "
            "SURVEY_YEAR in tools/build_ccd_schools.py."
        )

    out = pd.DataFrame()
    out["ncessch"] = df["NCESSCH"].str.strip()
    out["leaid"] = df["LEAID"].str.strip()
    out["st_leaid"] = clean_text(df["ST_LEAID"])
    out["school_name"] = df["SCH_NAME"].str.strip()
    out["agency_name"] = df["LEA_NAME"].str.strip()
    out["survey_year"] = df["SURVYEAR"].str.strip()

    out["street"] = clean_text(df["LSTREET1"])
    out["street_2"] = clean_text(df["LSTREET2"])
    out["city"] = clean_text(df["LCITY"])
    out["state"] = df["LSTATE"].str.strip()
    out["zip"] = clean_text(df["LZIP"])
    out["phone"] = clean_text(df["PHONE"])

    out["school_level"] = clean_text(df["SCHOOL_LEVEL"])
    out["school_type"] = clean_text(df["SCHOOL_TYPE_TEXT"])
    out["status_code"] = pd.to_numeric(df["STATUS"], errors="coerce").astype("Int32")
    out["status"] = clean_text(df["SY_STATUS_TEXT"])
    out["virtual_status"] = clean_text(df["VIRTUAL"])

    charter = df["CHARTER_TEXT"].str.strip()
    out["is_charter"] = (charter == "Yes").astype("boolean")
    out.loc[~charter.isin(["Yes", "No"]), "is_charter"] = pd.NA

    grade_lo = clean_text(df["GSLO"])
    grade_hi = clean_text(df["GSHI"])
    out["grade_lowest_code"] = grade_lo
    out["grade_highest_code"] = grade_hi
    out["grade_lowest"] = grade_lo.map(GRADE_LABELS).astype("string")
    out["grade_highest"] = grade_hi.map(GRADE_LABELS).astype("string")
    span = grade_lo.fillna("") + "-" + grade_hi.fillna("")
    out["grade_span"] = span.where(grade_lo.notna() & grade_hi.notna()).astype("string")

    # ULOCALE arrives as one string, "21-Suburb: Large". Its leading
    # digits are the urban-centric locale code.
    locale = clean_text(df["ULOCALE"])
    parts = locale.str.split("-", n=1)
    out["locale_code"] = pd.to_numeric(
        parts.str[0], errors="coerce"
    ).astype("Int32")
    out["locale"] = parts.str[1].astype("string")

    out["county_name_ccd"] = clean_text(df["NMCNTY"])
    out["county_fips_ccd"] = clean_text(df["CNTY"])

    out["enrollment_total"] = to_count(df["MEMBER"])
    out["students_total"] = to_count(df["TOTAL"])
    out["enrollment_male"] = to_count(df["TOTMENROL"])
    out["enrollment_female"] = to_count(df["TOTFENROL"])
    out["enrollment_missing_reason"] = reason_for(df["MEMBER"])

    for source, name in GRADE_COLUMNS.items():
        out[name] = to_count(df[source])
    for source, name in RACE_COLUMNS.items():
        out[name] = to_count(df[source])

    out["teachers_fte"] = to_float(df["FTE"])
    out["student_teacher_ratio"] = to_float(df["STUTERATIO"])

    out["frl_eligible"] = to_count(df["TOTFRL"])
    out["free_lunch_eligible"] = to_count(df["FRELCH"])
    out["reduced_price_lunch_eligible"] = to_count(df["REDLCH"])
    out["direct_certification"] = to_count(df["DIRECTCERT"])
    out["frl_missing_reason"] = reason_for(df["TOTFRL"])

    frl = out["frl_eligible"].astype("Float64")
    member = out["enrollment_total"].astype("Float64")
    share = 100.0 * frl / member
    out["frl_share_pct"] = share.where(member > 0).round(1).astype("Float64")

    out["longitude"] = pd.to_numeric(df["LONCOD"], errors="coerce")
    out["latitude"] = pd.to_numeric(df["LATCOD"], errors="coerce")
    return out


# --- probe -----------------------------------------------------------------
def probe() -> bool:
    """True when the ArcGIS item reports a newer ``modified`` timestamp
    than the one recorded in collection.json."""
    coll_path = COLL_DIR / "collection.json"
    recorded = None
    if coll_path.is_file():
        recorded = json.loads(coll_path.read_text()).get("ccd:item_modified")
    current = item_json().get("modified")
    due = recorded is None or (current is not None and current != recorded)
    log(COLLECTION_ID, f"recorded item modified {recorded}; upstream {current}; due={due}")
    return due


# --- Column docs ------------------------------------------------------------
def _grade_column_rows() -> str:
    return ", ".join(f"`{name}`" for name in GRADE_COLUMNS.values())


def _table_columns(s: dict) -> list:
    total = s["n_total"]
    descriptions = {
        "ncessch": "NCES school id (NCESSCH), 12 characters. The file has "
            f"{s['n_ncessch']:,} distinct values in {total:,} rows.",
        "leaid": "NCES agency id (LEAID), 7 characters. It is the first 7 "
            "characters of `ncessch` and the join key to a school district. "
            f"The file has {s['n_leaid']:,} distinct values.",
        "st_leaid": "State agency id (ST_LEAID). NULL where the source is "
            "blank.",
        "school_name": "School name (SCH_NAME).",
        "agency_name": "Education agency name (LEA_NAME).",
        "survey_year": f"School year of the collection (SURVYEAR), "
            f"`{SURVEY_YEAR}` on every row.",
        "street": "Street address (LSTREET1). NULL where the source is "
            "blank.",
        "street_2": "Second address line (LSTREET2). It has a value on "
            f"{s['n_street_2']:,} rows.",
        "city": "City (LCITY).",
        "state": "State or territory abbreviation (LSTATE). The column has "
            f"{s['n_states']} values.",
        "zip": "ZIP code (LZIP).",
        "phone": "Phone number (PHONE).",
        "school_level": "School level (SCHOOL_LEVEL), such as "
            "`Elementary`. The source writes `Not Reported` and `Not "
            "Applicable` as labels rather than as NULL.",
        "school_type": "School type (SCHOOL_TYPE_TEXT), such as "
            "`Regular School`.",
        "status_code": "School status code (STATUS).",
        "status": "School status label (SY_STATUS_TEXT), such as "
            "`Open`. It is the label of `status_code`.",
        "virtual_status": "Virtual school status (VIRTUAL). NULL where the "
            "source writes a letter code for a missing value.",
        "is_charter": "Derived. True where CHARTER_TEXT is 'Yes', false "
            f"where it is 'No', NULL for the letter codes. True on "
            f"{s['n_charter']:,} rows.",
        "grade_lowest_code": "Lowest grade offered (GSLO), as the source "
            "code. NULL for the letter codes for a missing value.",
        "grade_highest_code": "Highest grade offered (GSHI), as the source "
            "code.",
        "grade_lowest": "Derived. `grade_lowest_code` as text, such as "
            "`Prekindergarten`.",
        "grade_highest": "Derived. `grade_highest_code` as text.",
        "grade_span": "Derived. `grade_lowest_code` and "
            "`grade_highest_code` joined with a hyphen, such as "
            f"`PK-05`. The file has {s['n_grade_spans']:,} distinct spans. "
            "NULL where either code is NULL.",
        "locale_code": "Derived. The leading digits of ULOCALE, which give "
            "the urban-centric locale code.",
        "locale": "Derived. The text after the hyphen in ULOCALE, such as "
            "`Suburb: Large`.",
        "county_name_ccd": "County name (NMCNTY).",
        "county_fips_ccd": "County FIPS code (CNTY), 5 characters.",
        "county_geoid": "Derived. County GEOID from a point-in-polygon join "
            "to the US Census TIGER county polygons of TIGER "
            f"{s['tiger_vintage']}. NULL for a point outside all county "
            f"polygons. NULL on {s['n_null_county']:,} rows.",
        "state_geoid": "Derived. The first two characters of "
            "`county_geoid` (state FIPS). NULL where `county_geoid` is NULL.",
        "enrollment_total": "Student membership (MEMBER), which the source "
            "labels 'Total Student (Excludes AE)'. NULL for a code of "
            f"`enrollment_missing_reason`. It has a value on "
            f"{s['n_enrollment']:,} rows.",
        "students_total": "Total students (TOTAL), which the source labels "
            "'Total Students (Includes AE)'.",
        "enrollment_male": "Total male enrollment (TOTMENROL).",
        "enrollment_female": "Total female enrollment (TOTFENROL).",
        "enrollment_missing_reason": "Derived. The reason the source gives "
            "for a value that is not a count, read from the same source "
            "column as `enrollment_total`. NULL where `enrollment_total` "
            "gives a count. The remaining enrollment columns use their own "
            "codes, and AGENTS.md gives the measured NULL count of each.",
        "teachers_fte": "Teachers in full-time equivalents (FTE). NULL for "
            "a code for a missing value.",
        "student_teacher_ratio": "Student/teacher ratio (STUTERATIO) as "
            "published. It is not recomputed here. See AGENTS.md for its "
            "measured range.",
        "frl_eligible": "Students eligible for free or reduced-price lunch "
            "(TOTFRL). NULL for a code of `frl_missing_reason`.",
        "free_lunch_eligible": "Students eligible for free lunch (FRELCH).",
        "reduced_price_lunch_eligible": "Students eligible for "
            "reduced-price lunch (REDLCH).",
        "direct_certification": "Students in the direct certification total "
            "(DIRECTCERT).",
        "frl_missing_reason": "Derived. The reason the source gives for a "
            "value that is not a count, for `frl_eligible`. NULL where "
            "`frl_eligible` gives a count.",
        "frl_share_pct": "Derived. 100 * `frl_eligible` / "
            "`enrollment_total`, rounded to 1 decimal. NULL where either "
            f"column is NULL or `enrollment_total` is 0. It has a value on "
            f"{s['n_frl_share']:,} rows.",
        "geometry": "Derived. Point (WKB, OGC:CRS84) from LONCOD and "
            f"LATCOD. NULL on {s['n_no_coords']:,} of {total:,} rows.",
        "bbox": "Derived. GeoParquet 1.1 bounding-box covering column "
            "(xmin, ymin, xmax, ymax). For a point it repeats the "
            "coordinates.",
    }
    type_map = {
        "ncessch": "string", "leaid": "string", "st_leaid": "string",
        "school_name": "string", "agency_name": "string",
        "survey_year": "string",
        "street": "string", "street_2": "string", "city": "string",
        "state": "string", "zip": "string", "phone": "string",
        "school_level": "string", "school_type": "string",
        "status_code": "int32", "status": "string",
        "virtual_status": "string", "is_charter": "bool",
        "grade_lowest_code": "string", "grade_highest_code": "string",
        "grade_lowest": "string", "grade_highest": "string",
        "grade_span": "string",
        "locale_code": "int32", "locale": "string",
        "county_name_ccd": "string", "county_fips_ccd": "string",
        "county_geoid": "string", "state_geoid": "string",
        "enrollment_total": "int32", "students_total": "int32",
        "enrollment_male": "int32", "enrollment_female": "int32",
        "enrollment_missing_reason": "string",
    }
    for name in GRADE_COLUMNS.values():
        type_map[name] = "int32"
        descriptions.setdefault(
            name,
            "Students reported in this grade "
            f"({name.removeprefix('enrollment_').upper()} in the source). "
            "NULL for a code for a missing value, which includes the code "
            "for a grade the school does not offer.",
        )
    for name in RACE_COLUMNS.values():
        type_map[name] = "int32"
        descriptions.setdefault(
            name,
            "Students in this race or ethnicity group, all students. NULL "
            "for a code for a missing value.",
        )
    type_map.update({
        "teachers_fte": "double", "student_teacher_ratio": "double",
        "frl_eligible": "int32", "free_lunch_eligible": "int32",
        "reduced_price_lunch_eligible": "int32",
        "direct_certification": "int32", "frl_missing_reason": "string",
        "frl_share_pct": "double",
    })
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
    """The style documents. The colors are teal and amber."""
    match, step = styles_lib.match, styles_lib.step
    circle = styles_lib.circle_layer
    source_id = "schools"
    layer = "schools"
    portolan_collection = f"{SUB_CATALOG}/{COLLECTION_ID}"
    attribution = "NCES Common Core of Data (public domain)"

    size_radius = [
        "interpolate", ["linear"], ["coalesce", ["get", "enrollment_total"], 0],
        0, 1.2, 100, 2, 500, 3.5, 1500, 6, 4000, 10,
    ]

    level_colors = [
        ("Elementary", "#0f766e"),
        ("Middle", "#14b8a6"),
        ("High", "#f59e0b"),
        ("Secondary", "#b45309"),
        ("Prekindergarten", "#99f6e4"),
        ("Other", "#64748b"),
        ("Ungraded", "#475569"),
        ("Adult Education", "#1e293b"),
    ]
    level = styles_lib.style_doc(
        pmtiles_name, "School level", [
            circle(
                "schools", source_id, layer,
                color=match("school_level", level_colors, fallback="#94a3b8"),
                radius=size_radius,
            ),
        ], attribution, source_id=source_id,
        portolan_collection=portolan_collection,
    )

    enrollment = styles_lib.style_doc(
        pmtiles_name, "Enrollment", [
            circle(
                "schools", source_id, layer,
                color="#0d9488", radius=size_radius,
            ),
        ], attribution, source_id=source_id,
        portolan_collection=portolan_collection,
    )

    charter = styles_lib.style_doc(
        pmtiles_name, "Charter schools", [
            circle(
                "charter", source_id, layer,
                color=match("is_charter", [(True, "#f59e0b")],
                            fallback="transparent"),
                radius=size_radius,
                filter_=["==", ["get", "is_charter"], True],
            ),
        ], attribution, source_id=source_id,
        portolan_collection=portolan_collection,
    )

    frl_edges = stats["frl_edges"]
    frl = styles_lib.style_doc(
        pmtiles_name, "Free or reduced-price lunch share", [
            circle(
                "no-frl-share", source_id, layer,
                color="#5b5f66", radius=1.5,
                filter_=["!", ["has", "frl_share_pct"]],
            ),
            circle(
                "frl-share", source_id, layer,
                color=step("frl_share_pct", frl_edges[0][1], frl_edges[1:]),
                radius=size_radius,
                filter_=["has", "frl_share_pct"],
            ),
        ], attribution, source_id=source_id,
        portolan_collection=portolan_collection,
    )

    locale_colors = [
        ("City: Large", "#134e4a"), ("City: Mid-size", "#0f766e"),
        ("City: Small", "#14b8a6"), ("Suburb: Large", "#2dd4bf"),
        ("Suburb: Mid-size", "#5eead4"), ("Suburb: Small", "#99f6e4"),
        ("Town: Fringe", "#fcd34d"), ("Town: Distant", "#f59e0b"),
        ("Town: Remote", "#d97706"), ("Rural: Fringe", "#b45309"),
        ("Rural: Distant", "#92400e"), ("Rural: Remote", "#78350f"),
    ]
    locale = styles_lib.style_doc(
        pmtiles_name, "Locale", [
            circle(
                "schools", source_id, layer,
                color=match("locale", locale_colors, fallback="#94a3b8"),
                radius=size_radius,
            ),
        ], attribution, source_id=source_id,
        portolan_collection=portolan_collection,
    )

    return {
        "school-level.json": level,
        "enrollment.json": enrollment,
        "charter-schools.json": charter,
        "lunch-eligibility.json": frl,
        "locale.json": locale,
    }


def _count(value) -> str:
    """A grouped count, or a dash when the sum is NULL.

    ``sum()`` over a group whose every member is NULL returns NULL, which
    happens for a school level where no school reported a membership.
    """
    return "-" if value is None else f"{int(value):,}"


def _measure_edges(values: pd.Series, colors: list) -> list:
    """Quantile-break ``step()`` edges over the non-null values."""
    clean = values.dropna()
    if clean.empty:
        return [(None, colors[0])]
    n = len(colors)
    breaks = [round(float(clean.quantile((i + 1) / n)), 1) for i in range(n - 1)]
    return [(None, colors[0])] + list(zip(breaks, colors[1:]))


# --- Measurement -------------------------------------------------------------
def _measure_common(con, stamps: dict) -> dict:
    """Measure every fact the docs state about the GeoParquet file.

    ``con`` has the view ``t`` over the file.
    """
    def one(sql: str):
        return con.execute(sql).fetchone()[0]

    def rows(sql: str) -> list:
        return con.execute(sql).fetchall()

    reason_group = rows(
        "SELECT "
        + ", ".join(
            f"count(*) FILTER (WHERE {col} IS NULL) AS {col}"
            for col in ENROLLMENT_GROUP
        )
        + " FROM t"
    )[0]
    return {
        "n_total": one("SELECT count(*) FROM t"),
        "n_ncessch": one("SELECT count(DISTINCT ncessch) FROM t"),
        "n_leaid": one("SELECT count(DISTINCT leaid) FROM t"),
        "n_states": one("SELECT count(DISTINCT state) FROM t"),
        "n_street_2": one("SELECT count(*) FROM t WHERE street_2 IS NOT NULL"),
        "n_charter": one("SELECT count(*) FROM t WHERE is_charter"),
        "n_grade_spans": one("SELECT count(DISTINCT grade_span) FROM t"),
        "n_no_coords": one("SELECT count(*) FROM t WHERE geometry IS NULL"),
        "n_null_county": one("SELECT count(*) FROM t WHERE county_geoid IS NULL"),
        "n_enrollment": one(
            "SELECT count(*) FROM t WHERE enrollment_total IS NOT NULL"
        ),
        "n_frl": one("SELECT count(*) FROM t WHERE frl_eligible IS NOT NULL"),
        "n_frl_share": one(
            "SELECT count(*) FROM t WHERE frl_share_pct IS NOT NULL"
        ),
        "level_counts": rows(
            "SELECT school_level, count(*) c, sum(enrollment_total) e FROM t "
            "GROUP BY 1 ORDER BY c DESC, 1"
        ),
        "status_counts": rows(
            "SELECT status_code, status, count(*) FROM t "
            "GROUP BY 1, 2 ORDER BY 3 DESC"
        ),
        "locale_counts": rows(
            "SELECT locale_code, locale, count(*) FROM t "
            "WHERE locale IS NOT NULL GROUP BY 1, 2 ORDER BY 1"
        ),
        "reason_counts": rows(
            "SELECT enrollment_missing_reason, count(*) FROM t "
            "WHERE enrollment_missing_reason IS NOT NULL "
            "GROUP BY 1 ORDER BY 2 DESC"
        ),
        "frl_reason_counts": rows(
            "SELECT frl_missing_reason, count(*) FROM t "
            "WHERE frl_missing_reason IS NOT NULL GROUP BY 1 ORDER BY 2 DESC"
        ),
        "reason_group": dict(zip(ENROLLMENT_GROUP, reason_group)),
        "ratio_range": con.execute(
            "SELECT min(student_teacher_ratio), max(student_teacher_ratio) "
            "FROM t WHERE student_teacher_ratio IS NOT NULL"
        ).fetchone(),
        "n_ratio_over_100": one(
            "SELECT count(*) FROM t WHERE student_teacher_ratio > 100"
        ),
        "county_diff": {
            "agree": one(
                "SELECT count(*) FROM t WHERE county_fips_ccd = county_geoid"
            ),
            "disagree": one(
                "SELECT count(*) FROM t WHERE county_fips_ccd != county_geoid"
            ),
            "ccd_only": one(
                "SELECT count(*) FROM t WHERE county_fips_ccd IS NOT NULL "
                "AND county_geoid IS NULL"
            ),
            "spatial_only": one(
                "SELECT count(*) FROM t WHERE county_fips_ccd IS NULL "
                "AND county_geoid IS NOT NULL"
            ),
        },
        "tiger_vintage": stamps["ccd:county_spatial_join"]["tiger_vintage"],
        "bbox": con.execute(
            "SELECT min(ST_X(geometry)), min(ST_Y(geometry)), "
            "max(ST_X(geometry)), max(ST_Y(geometry)) FROM t "
            "WHERE geometry IS NOT NULL"
        ).fetchone(),
        "top_enroll": rows(
            "SELECT school_name, city, state, enrollment_total FROM t "
            "WHERE enrollment_total IS NOT NULL "
            "ORDER BY enrollment_total DESC, school_name LIMIT 5"
        ),
        "stl_counts": rows(
            "SELECT school_level, count(*) c, sum(enrollment_total) e FROM t "
            f"WHERE county_geoid IN ({STL_COUNTY_SQL}) "
            "GROUP BY 1 ORDER BY c DESC, 1"
        ),
        "stl_total": one(
            f"SELECT count(*) FROM t WHERE county_geoid IN ({STL_COUNTY_SQL})"
        ),
    }


# The St. Louis region: the city of St. Louis and St. Louis County in
# Missouri, plus St. Charles, Jefferson and Franklin counties, and the
# Illinois counties of St. Clair, Madison, Monroe, Clinton, Bond,
# Calhoun, Jersey and Macoupin. These are the counties of the St.
# Louis, MO-IL Metropolitan Statistical Area.
STL_COUNTIES = [
    "29510", "29189", "29183", "29099", "29071", "29219", "29113",
    "17163", "17119", "17133", "17027", "17005", "17013", "17083", "17117",
]
STL_COUNTY_SQL = ", ".join(f"'{g}'" for g in STL_COUNTIES)


# --- build -------------------------------------------------------------------
def build() -> None:
    log(COLLECTION_ID, f"building CCD public schools for {SURVEY_YEAR}")

    item = item_json()
    csv_path = download_csv()
    lid = layer_id()
    reported = service_count(lid)
    schools = load_schools(csv_path)
    log(COLLECTION_ID, f"{len(schools)} CSV rows; service reports {reported}")
    if len(schools) != reported:
        raise SystemExit(
            f"the CSV has {len(schools)} rows and the service reports "
            f"{reported}; the download may be truncated"
        )

    import geopandas as gpd
    from shapely.geometry import Point

    no_coords = schools["longitude"].isna() | schools["latitude"].isna()
    geometry = [
        None if bad else Point(lon, lat)
        for bad, lon, lat in zip(
            no_coords, schools["longitude"], schools["latitude"],
        )
    ]
    gdf = gpd.GeoDataFrame(
        schools.drop(columns=["longitude", "latitude"]),
        geometry=geometry, crs="EPSG:4326",
    )

    gdf, sj_report = tiger_lib.spatial_join(gdf, level="county")
    log(COLLECTION_ID, f"spatial_join report: {sj_report}")

    COLL_DIR.mkdir(parents=True, exist_ok=True)
    STAGE.mkdir(parents=True, exist_ok=True)
    unsorted = STAGE / "unsorted.parquet"
    gdf.to_parquet(unsorted)
    final_parquet = STAGE / f"{COLLECTION_ID}.parquet"
    check = tiles_lib.gpio_sort(unsorted, final_parquet)
    log(COLLECTION_ID, f"gpio check: {check}")

    import duckdb
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    con.execute(f"CREATE VIEW t AS SELECT * FROM read_parquet('{final_parquet}')")

    frl_colors = ["#ccfbf1", "#5eead4", "#2dd4bf", "#0d9488", "#115e59"]
    frl_edges = _measure_edges(
        schools["frl_share_pct"].astype("Float64").astype("float64"), frl_colors,
    )
    log(COLLECTION_ID, f"lunch-share edges: {frl_edges}")
    stats = {"frl_edges": frl_edges}

    include_props = [
        "ncessch", "leaid", "school_name", "agency_name", "city", "state",
        "school_level", "school_type", "status", "grade_span", "locale",
        "is_charter", "enrollment_total", "teachers_fte",
        "student_teacher_ratio", "frl_share_pct", "county_geoid",
        "state_geoid",
    ]
    pmtiles_path = COLL_DIR / f"{COLLECTION_ID}.pmtiles"
    tile_stats = tiles_lib.tylertoo(
        final_parquet, pmtiles_path,
        layer="schools", name="Public schools",
        description="US public elementary and secondary schools from the "
                     "NCES Common Core of Data, with grade span, enrollment "
                     "and locale",
        attribution="NCES Common Core of Data (public domain)",
        include=include_props,
    )
    log(COLLECTION_ID, f"tylertoo: {tile_stats}")

    styles_lib.write_style_files(COLL_DIR, _style_docs(pmtiles_path.name, stats))

    import shutil
    shutil.copy2(final_parquet, COLL_DIR / final_parquet.name)
    data_path = COLL_DIR / final_parquet.name

    thumb_lib.render_thumbnail(
        COLL_DIR / "styles" / "school-level.json", data_path,
        COLL_DIR / "thumbnail.png", point_size=0.6,
    )

    stamps = {
        "ccd:survey_year": SURVEY_YEAR,
        "ccd:item_id": ITEM_ID,
        "ccd:item_modified": item.get("modified"),
        "ccd:layer_id": lid,
        "ccd:service_feature_count": reported,
        "ccd:county_spatial_join": sj_report,
        "ccd:extracted": now_iso(),
    }
    stats_rows = _measure_common(con, stamps)
    stamps["ccd:county_fips_vs_geoid"] = stats_rows["county_diff"]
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


# --- docs --------------------------------------------------------------------
def _stamps() -> dict:
    coll = json.loads((COLL_DIR / "collection.json").read_text())
    stamps = {k: v for k, v in coll.items() if k.startswith("ccd:")}
    stamps["temporal"] = coll["extent"]["temporal"]["interval"][0]
    return stamps


def _tile_fields(pmtiles_path: Path) -> list:
    layers = tiles_lib.pmtiles_layers(pmtiles_path)
    return next(iter(layers.values()))


def docs() -> None:
    """Write the docs again from the published file.

    This path makes no network call and changes no data file.

    Run: python3 tools/build_ccd_schools.py --docs-only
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
    a ``ccd:`` field."""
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


# --- collection.json text ------------------------------------------------
def _collection_text(s: dict, stamps: dict, tile_fields: list) -> dict:
    return {
        "title": TITLE,
        "description": _description(s),
        "keywords": [
            "education", "schools", "K-12", "public schools",
            "Common Core of Data", "CCD", "NCES", "enrollment",
            "grade span", "charter schools",
        ],
        "columns": _table_columns(s),
        "data_title": f"{TITLE}, GeoParquet (points)",
        "data_description": (
            f"One row for each public school in the {SURVEY_YEAR} CCD "
            "collection, with grade span, enrollment, staff and lunch "
            "eligibility columns and a point geometry in OGC:CRS84. See "
            "AGENTS.md for tested queries."
        ),
        "pmtiles_title": f"{TITLE}, PMTiles (layer: schools)",
        "pmtiles_description": (
            "Vector tiles of the same points. The layer `schools` has "
            f"{len(tile_fields)} attributes: {', '.join(tile_fields)}."
        ),
        "thumbnail_description": (
            "Preview rendered from the default School level style, one dot "
            "for each school, colored by `school_level`."
        ),
        "styles": [
            {"file": "school-level.json", "title": "School level",
             "default": True, "description": (
                 "Circles colored by `school_level` and sized by "
                 "`enrollment_total`."
             )},
            {"file": "enrollment.json", "title": "Enrollment",
             "default": False, "description": (
                 "Circles in one color, sized by `enrollment_total`."
             )},
            {"file": "charter-schools.json", "title": "Charter schools",
             "default": False, "description": (
                 "Only the schools where `is_charter` is true, sized by "
                 "`enrollment_total`."
             )},
            {"file": "lunch-eligibility.json",
             "title": "Free or reduced-price lunch share", "default": False,
             "description": (
                 "Circles colored by `frl_share_pct` on a sequential ramp "
                 "with measured quantile breaks. A grey layer shows the "
                 "schools where the share is NULL."
             )},
            {"file": "locale.json", "title": "Locale", "default": False,
             "description": (
                 "Circles colored by `locale`, the urban-centric locale "
                 "class, from city to remote rural."
             )},
        ],
    }


def _description(s: dict) -> str:
    body = (
        "Public elementary and secondary schools from the NCES Common Core "
        f"of Data, school year {SURVEY_YEAR}: {s['n_total']:,} rows, one "
        "for each school in the current CCD collection, as points with "
        "directory, grade span, school level, locale, enrollment, staff "
        "and lunch-eligibility columns. "
        f"{s['n_enrollment']:,} rows have a student membership value and "
        f"{s['n_frl']:,} a free or reduced-price lunch count. "
        f"`is_charter` is true on {s['n_charter']:,} rows. The "
        "[AGENTS.md](AGENTS.md) guide lists the keys, the codes for a "
        "missing value and tested queries."
    )
    return meta_lib.render_description(
        meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID), body,
    )


# --- README body ---------------------------------------------------------
def _data_url() -> str:
    return (
        "https://data.source.coop/portolan-mirrors/us-federal-data/"
        f"{SUB_CATALOG}/{COLLECTION_ID}/{COLLECTION_ID}.parquet"
    )


def _readme_body(s: dict, stamps: dict) -> str:
    data_url = _data_url()
    total = s["n_total"]
    row_count_check = readme_lib.claim_check(
        "ccd-row-count",
        f"SELECT count(*) AS n FROM read_parquet('{data_url}') "
        f"HAVING n != {total};",
    )
    level_check = readme_lib.claim_check(
        "ccd-school-level-counts",
        "SELECT school_level, count(*) AS n FROM read_parquet('"
        f"{data_url}') GROUP BY school_level HAVING (school_level, n) NOT IN ("
        + ", ".join(
            "('" + label.replace("'", "''") + f"', {n})"
            for label, n, _ in s["level_counts"]
        ) + ");",
    )
    charter_check = readme_lib.claim_check(
        "ccd-charter-count",
        f"SELECT count(*) AS n FROM read_parquet('{data_url}') "
        f"WHERE is_charter HAVING n != {s['n_charter']};",
    )
    stl_check = readme_lib.claim_check(
        "ccd-st-louis-region-count",
        f"SELECT count(*) AS n FROM read_parquet('{data_url}') "
        f"WHERE county_geoid IN ({STL_COUNTY_SQL}) HAVING n != "
        f"{s['stl_total']};",
    )
    level_rows = "\n".join(
        f"| `{label}` | {n:,} | {_count(e)} |" for label, n, e in s["level_counts"]
    )
    top_rows = "\n".join(
        f"| `{name}` | {city}, {state} | {n:,} |"
        for name, city, state, n in s["top_enroll"]
    )
    bbox = s["bbox"]
    return f"""
Public elementary and secondary schools from the NCES
[Common Core of Data]({CCD_FILES_PAGE}) collection for school year
{SURVEY_YEAR}:
**{total:,} rows**, one for each school in the current CCD collection, as
points. The source item says: "{ITEM_POINT_QUOTE}" Every row has
directory columns, a grade span, a school level, a locale class,
enrollment by grade and by race, staff counts and lunch eligibility.
{row_count_check}

## One row for each school

Every row is one school, keyed on `ncessch`. Rows and student membership
by `school_level`:

| `school_level` | Rows | Students |
|---|---:|---:|
{level_rows}
{level_check}

`is_charter` is true on {s['n_charter']:,} rows.
{charter_check}

## Coverage

- {s['n_enrollment']:,} rows have an `enrollment_total`, {s['n_frl']:,} a
  `frl_eligible` and {s['n_frl_share']:,} a `frl_share_pct`.
- The measured extent in longitude and latitude order is
  `[{bbox[0]:.4f}, {bbox[1]:.4f}, {bbox[2]:.4f}, {bbox[3]:.4f}]`. It covers the states, the District of Columbia and the
  territories the CCD collects.
- `county_geoid` is NULL on {s['n_null_county']:,} rows.
  [AGENTS.md](AGENTS.md#county-columns) compares it with
  `county_fips_ccd`.

## Quick start

The largest schools by student membership:

```sql
SELECT school_name, city, state, enrollment_total
FROM read_parquet('{data_url}')
ORDER BY enrollment_total DESC NULLS LAST, school_name
LIMIT 5;
```

Result:

| School | Place | Students |
|---|---|---:|
{top_rows}

Schools in the St. Louis, MO-IL metropolitan counties, by level:

```sql
SELECT school_level, count(*) AS schools, sum(enrollment_total) AS students
FROM read_parquet('{data_url}')
WHERE county_geoid IN ({STL_COUNTY_SQL})
GROUP BY school_level
ORDER BY schools DESC;
```

It returns {s['stl_total']:,} schools across the 15 counties of that
metropolitan area.
{stl_check}

## Suggested uses

{meta_lib.render_suggested_uses(meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID))}

Other uses:

- A map of schools by `school_level` or by `locale`.
- A count of charter schools for each state.
- A join to [`ipeds_institutions`](../ipeds_institutions/README.md) on
  `county_geoid`, which puts school and college coverage in one county
  side by side.

## Limitations

- The enrollment columns are counts the state education agency reported.
  The source marks a value it cannot publish with a code, and this
  mirror writes NULL for each one. A NULL is not a zero. See
  [AGENTS.md](AGENTS.md#codes-for-a-value-that-is-not-a-count).
- `student_teacher_ratio` is published, not recomputed. Its measured
  range reaches {s['ratio_range'][1]:,.0f}, and
  {s['n_ratio_over_100']:,} rows hold a value above 100. Check it before
  you average it.
- A row with `status` of 'Inactive', 'Future' or 'New' is in the file.
  Filter on `status_code` for the schools that were open.
""".strip()


# --- AGENTS.md -------------------------------------------------------------
def _tiger_catalog_url() -> str:
    return tiger_lib.tiger_base_url().rstrip("/") + "/catalog.json"


def _modified_iso(stamps: dict) -> str:
    """The item's ``modified`` stamp as a UTC date.

    ArcGIS reports it as milliseconds since the epoch, which reads as a
    long number in prose. The raw value stays in collection.json, where
    ``probe()`` compares it.
    """
    import datetime as dt

    raw = stamps.get("ccd:item_modified")
    if raw is None:
        return "an unrecorded date"
    return dt.datetime.fromtimestamp(
        int(raw) / 1000, dt.timezone.utc,
    ).strftime("%Y-%m-%d")


def _county_section(s: dict, stamps: dict) -> str:
    diff = s["county_diff"]
    both = diff["agree"] + diff["disagree"]
    join = stamps["ccd:county_spatial_join"]
    check = readme_lib.claim_check(
        "ccd-county-agreement",
        "SELECT count(*) FILTER (WHERE county_fips_ccd = county_geoid) AS "
        "agree, count(*) FILTER (WHERE county_fips_ccd != county_geoid) AS "
        "disagree, count(*) FILTER (WHERE county_fips_ccd IS NOT NULL AND "
        "county_geoid IS NULL) AS ccd_only, count(*) FILTER (WHERE "
        "county_fips_ccd IS NULL AND county_geoid IS NOT NULL) AS "
        f"spatial_only FROM read_parquet('{_data_url()}') HAVING agree != "
        f"{diff['agree']} OR disagree != {diff['disagree']} OR ccd_only != "
        f"{diff['ccd_only']} OR spatial_only != {diff['spatial_only']};",
    )
    return f"""## County columns

`county_fips_ccd` is CNTY of the source layer. `county_geoid` is from a
point-in-polygon join of the school point to the
[us-census-tiger]({_tiger_catalog_url()}) county polygons of TIGER
{join['tiger_vintage']}. They differ on
{diff['disagree']:,} of the {both:,} rows that have both.

| | Rows |
|---|---:|
| Both columns have a value, and the values are equal | {diff['agree']:,} |
| Both columns have a value, and the values differ | {diff['disagree']:,} |
| Only `county_fips_ccd` has a value | {diff['ccd_only']:,} |
| Only `county_geoid` has a value | {diff['spatial_only']:,} |
{check}

The build measured {join['unmatched']['count']:,} points outside all
county polygons and {join['multi_match']:,} points that matched more
than one polygon, where it kept the first match. `state_geoid` is NULL
wherever `county_geoid` is.

Use `county_geoid` for a join to another collection. The
[catalog AGENTS.md](../../AGENTS.md) lists the collections in this
catalog that have a county GEOID.
"""


def _agents_md(s: dict, stamps: dict, tile_fields: list) -> str:
    data_url = _data_url()
    total = s["n_total"]
    start, end = (value[:10] for value in stamps["temporal"])
    reason_rows = "\n".join(
        f"| `{reason}` | {n:,} |" for reason, n in s["reason_counts"]
    )
    frl_reason_rows = "\n".join(
        f"| `{reason}` | {n:,} |" for reason, n in s["frl_reason_counts"]
    )
    group_rows = "\n".join(
        f"| `{col}` | {n:,} |" for col, n in s["reason_group"].items()
    )
    locale_rows = "\n".join(
        f"| {code} | `{label}` | {n:,} |" for code, label, n in s["locale_counts"]
    )
    status_rows = "\n".join(
        f"| {code} | `{label}` | {n:,} |" for code, label, n in s["status_counts"]
    )
    reason_check = readme_lib.claim_check(
        "ccd-missing-reason-counts",
        "SELECT enrollment_missing_reason, count(*) AS n FROM read_parquet('"
        f"{data_url}') WHERE enrollment_missing_reason IS NOT NULL GROUP BY 1 "
        "HAVING (enrollment_missing_reason, n) NOT IN ("
        + ", ".join(
            "('" + reason.replace("'", "''") + f"', {n})"
            for reason, n in s["reason_counts"]
        ) + ");",
    )
    leaid_check = readme_lib.claim_check(
        "ccd-leaid-prefix",
        f"SELECT ncessch, leaid FROM read_parquet('{data_url}') "
        "WHERE substr(ncessch, 1, 7) != leaid LIMIT 10;",
    )
    stl_rows = "\n".join(
        f"| `{label}` | {n:,} | {_count(e)} |" for label, n, e in s["stl_counts"]
    )
    text = f"""# Agent guide: public schools

One row for each public school in the NCES Common Core of Data
collection for school year {SURVEY_YEAR}. The file is GeoParquet 1.1 with
WKB points in OGC:CRS84, a `bbox` covering column and zstd compression.

Data: `{data_url}`

## Keys

| Column | Use |
|---|---|
| `ncessch` | NCES school id, 12 characters. The file has {s['n_ncessch']:,} distinct values in {total:,} rows. |
| `leaid` | NCES agency id, 7 characters, and the first 7 characters of `ncessch`. The file has {s['n_leaid']:,} distinct values. Join a school district on it. |
| `st_leaid` | The state's own agency id. It is not `leaid`. |
| `county_geoid` | County GEOID from a spatial join. See [County columns](#county-columns). |
| `state_geoid` | The first two characters of `county_geoid`. |

`leaid` is the prefix of `ncessch` on every row:
{leaid_check}

## Source and vintage

The layer is "Public School Characteristics - Current" on the NCES ArcGIS
Hub ([item page]({ITEM_PAGE})), item id `{ITEM_ID}`. The build read it on
{stamps['ccd:extracted'][:10]}. The item's own `modified` stamp was
{_modified_iso(stamps)}, and `ccd:item_modified` in
[collection.json](collection.json) holds the raw value that `probe()`
compares. The service reported
{stamps['ccd:service_feature_count']:,} features, and the CSV had the
same row count.

`survey_year` is `{SURVEY_YEAR}` on every row. The temporal extent in
collection.json is {start} to {end}, the school year that string names.
For the point locations the item says: "{ITEM_POINT_QUOTE}" The
[EDGE school locations page]({EDGE_PAGE}) describes the point program,
and the [page of CCD data files]({CCD_FILES_PAGE}) serves the flat files
of the same collection.

The download comes from the ArcGIS Hub download API with the layer id in
the query string. The service publishes one layer, and its id is
`{stamps['ccd:layer_id']}`. A request with `layers=0` answers 404. The
builder reads the id from the service root rather than an assumption.

## Codes for a value that is not a count

The item description gives three codes for a value that is not a count:

| Code | Meaning |
|---|---|
{chr(10).join(f"| {code} | {text} |" for code, text in sorted(MISSING_CODES.items(), reverse=True))}

This mirror writes NULL in place of each one, in every count column. A
NULL is not a zero. Reason columns say why one headline value is NULL.

`enrollment_missing_reason` reads the same source column as
`enrollment_total`, so it explains that column and no other:

| `enrollment_missing_reason` | Rows |
|---|---:|
{reason_rows}
{reason_check}

The remaining enrollment columns use their own codes. Their NULL counts
come close to the one above without matching it. Do not read
`enrollment_missing_reason` as the reason for a NULL in one of these:

| Column | NULL rows |
|---|---:|
{group_rows}

`frl_missing_reason` gives the reason for `frl_eligible`:

| `frl_missing_reason` | Rows |
|---|---:|
{frl_reason_rows}

The per-grade columns ({_grade_column_rows()}) and the staff columns
hold NULL for the same codes and have no reason column. For a per-grade
column the code `-2` means the school does not offer that grade. A NULL
there is common, and it marks an absent grade rather than a data gap.

A text column uses the letter `M` for a missing value and `N` for one
that is not applicable. This mirror writes NULL for both in
`st_leaid`, `virtual_status`, `grade_lowest_code` and
`grade_highest_code`. `school_level` keeps the labels `Not Reported`
and `Not Applicable`, because the source writes them as words there.

## Status and locale

| `status_code` | `status` | Rows |
|---|---|---:|
{status_rows}

| `locale_code` | `locale` | Rows |
|---|---|---:|
{locale_rows}

{_county_section(s, stamps)}
## Quirks a query will hit

- `student_teacher_ratio` is the published ratio. Its measured range is
  {s['ratio_range'][0]:,.1f} to {s['ratio_range'][1]:,.0f}, and
  {s['n_ratio_over_100']:,} rows hold a value above 100. A virtual or
  adult-education school can reach a ratio in the thousands.
- `students_total` includes adult education and `enrollment_total` does
  not. The source labels them 'Total Students (Includes AE)' and 'Total
  Student (Excludes AE)'.
- The source CSV also has `X` and `Y`, the same point in Web
  Mercator metres. The builder reads LONCOD and LATCOD, the degree pair,
  and drops both projected columns.
- The layer gives a male and a female count for each race and
  ethnicity group as well as the total. This mirror keeps the totals.
- The geometry is in degrees. Use `ST_Distance_Sphere` for a distance in
  metres.

## Recipes

Schools and students for each county in one state:

```sql
SELECT county_geoid, count(*) AS schools, sum(enrollment_total) AS students
FROM read_parquet('{data_url}')
WHERE state_geoid = '29'
GROUP BY county_geoid
ORDER BY students DESC NULLS LAST
LIMIT 10;
```

The St. Louis region, by school level. The 15 GEOIDs are the counties of
the St. Louis, MO-IL Metropolitan Statistical Area:

```sql
SELECT school_level, count(*) AS schools, sum(enrollment_total) AS students
FROM read_parquet('{data_url}')
WHERE county_geoid IN ({STL_COUNTY_SQL})
GROUP BY school_level
ORDER BY schools DESC;
```

Result:

| `school_level` | Schools | Students |
|---|---:|---:|
{stl_rows}

Schools within 10 km of a point. The `bbox` filter comes first, so DuckDB
reads only the row groups near the point:

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT school_name, city, enrollment_total,
       round(ST_Distance_Sphere(geometry, ST_Point(-90.1994, 38.6270)) / 1000, 2) AS km
FROM read_parquet('{data_url}')
WHERE bbox.xmin BETWEEN -90.4 AND -90.0 AND bbox.ymin BETWEEN 38.4 AND 38.8
  AND ST_Distance_Sphere(geometry, ST_Point(-90.1994, 38.6270)) < 10000
ORDER BY km
LIMIT 10;
```

High-poverty high schools, by the lunch-eligibility share:

```sql
SELECT school_name, city, state, enrollment_total, frl_share_pct
FROM read_parquet('{data_url}')
WHERE school_level = 'High' AND enrollment_total >= 500
  AND frl_share_pct IS NOT NULL
ORDER BY frl_share_pct DESC, school_name
LIMIT 10;
```

## Build steps

`tools/build_ccd_schools.py` reads the layer id from the feature service
root. It then downloads the layer as CSV through the ArcGIS Hub download
API. Each code for a value that is not a count becomes NULL, and the
reason columns record why. ULOCALE splits into a code and a label. The
point comes from LONCOD and LATCOD. A point-in-polygon join against the
TIGER county polygons adds `county_geoid`. `gpio sort hilbert` then
orders the rows.

The PMTiles layer is `schools`. It has {len(tile_fields)} attributes:
{", ".join(f"`{f}`" for f in tile_fields)}.
"""
    return text.strip() + "\n"


if __name__ == "__main__":
    import sys

    if "--docs-only" in sys.argv:
        docs()
    else:
        build()
