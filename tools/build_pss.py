#!/usr/bin/env python3
"""Builder for education/private_schools.

NCES runs the Private School Universe Survey (PSS) every two years and
publishes a public-use file for each collection. The program page is
https://nces.ed.gov/surveys/pss/. The builder reads two downloads of the
same collection:

- ``pss{YEARS}_pu_csv.zip``, the public-use data file, one row for each
  school.
- ``pss{YEARS}_pu_sas.zip``, two SAS programs. One creates the
  user-defined formats (the code-to-label table of every coded column),
  and one creates the data set (the variable labels and the mapping from
  a variable to its format).

``read_sas_formats`` and ``read_sas_labels`` parse those two programs, so
this builder types no code list and no variable label by hand.
``check_format_names`` stops the build when a decoded column no longer
uses the format this builder names, which would otherwise decode with the
wrong label table. The measured counts of each decoded column go into
AGENTS.md.

Probe type in tools/sources.yaml is "manual". ``probe()`` checks whether
the next collection's public-use zip has appeared.
"""
from __future__ import annotations

import json
import re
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
from lib.fedcommon import HOST_PROVIDER, STAGING, USER_AGENT, log, now_iso

SUB_CATALOG = "education"
COLLECTION_ID = "private_schools"
TITLE = "Private schools"

STAGE = STAGING / "pss"
COLL_DIR = stac_lib.CATALOG / SUB_CATALOG / COLLECTION_ID

# The collection this build reads. PSS runs every two years, so the next
# file is the one two years on.
SCHOOL_YEAR = "2023-24"
FILE_YEARS = "2324"
NEXT_FILE_YEARS = "2526"
BASE_URL = "https://nces.ed.gov/surveys/pss"
PROGRAM_PAGE = "https://nces.ed.gov/surveys/pss/"
CODEBOOK_URL = f"{BASE_URL}/pdf/codebook2023_24.pdf"

# The decoded columns: output stem -> (source column, SAS format name).
# The format name is read back from the SAS data-set program and checked
# against this table, so a renamed format stops the build.
DECODED = {
    "region": ("REGION", "REGIONF"),
    "locale": ("ULOCALE24", "ULOCALE24F"),
    "community_type": ("UCOMMTYP", "UCOMMTYPF"),
    "grade_lowest": ("LOGR2024", "LOGR2024F"),
    "grade_highest": ("HIGR2024", "HIGR2024F"),
    "level": ("LEVEL", "LEVELF"),
    "level_4cat": ("GRADE2", "GRADE2F"),
    "size_class": ("SIZE", "SIZEF"),
    "affiliation": ("RELIG", "RELIGF"),
    "orientation": ("ORIENT", "ORIENTF"),
    "typology": ("TYPOLOGY", "TYPOLOGYF"),
    "interview_method": ("CSOURCE", "CSOURCEF"),
}
# The two coded columns whose source value is text, not a number.
TEXT_DECODED = {
    "frame": ("FRAME", "$FRAMEF"),
    "diocese": ("DIOCESE", "$DIOCESEF"),
}
# The alternative level recodes the source carries and this mirror does
# not keep. AGENTS.md states how far each one agrees with `level_code`.
ALTERNATIVE_LEVELS = ("LEVEL2", "LEVEL3", "LEVEL4")

# Enrollment by grade: source column -> output column.
GRADE_COLUMNS = {
    "P140": "enrollment_ungraded",
    "P150": "enrollment_prekindergarten",
    "P160": "enrollment_kindergarten",
    "P170": "enrollment_transitional_kindergarten",
    "P180": "enrollment_transitional_first",
    "P190": "enrollment_g01", "P200": "enrollment_g02",
    "P210": "enrollment_g03", "P220": "enrollment_g04",
    "P230": "enrollment_g05", "P240": "enrollment_g06",
    "P250": "enrollment_g07", "P260": "enrollment_g08",
    "P270": "enrollment_g09", "P280": "enrollment_g10",
    "P290": "enrollment_g11", "P300": "enrollment_g12",
}
# Students by race and ethnicity: source column -> output column.
RACE_COLUMNS = {
    "P320": "students_hispanic",
    "P330": "students_white",
    "P325": "students_black",
    "P316": "students_asian",
    "P318": "students_pacific_islander",
    "P310": "students_american_indian_alaska_native",
    "P332": "students_two_or_more_races",
}


def _fetch(url: str) -> bytes:
    req = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(req, timeout=600) as resp:  # noqa: S310 - fixed https NCES URL
        return resp.read()


def _zip_url(kind: str, years: str = FILE_YEARS) -> str:
    return f"{BASE_URL}/zip/pss{years}_pu_{kind}.zip"


def download(url: str, dest: Path) -> Path:
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    part.write_bytes(_fetch(url))
    part.rename(dest)
    return dest


def _extract(kind: str) -> Path:
    """Download and unzip one of the two public-use zips, once."""
    extract_dir = STAGE / kind
    marker = extract_dir / ".extracted"
    if marker.is_file():
        return extract_dir
    zip_path = download(_zip_url(kind), STAGE / f"pss{FILE_YEARS}_pu_{kind}.zip")
    extract_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(extract_dir)
    marker.write_text("")
    return extract_dir


def data_csv() -> Path:
    csvs = sorted(_extract("csv").glob("*.csv"))
    if len(csvs) != 1:
        raise SystemExit(f"expected one CSV in the PSS data zip, found {csvs}")
    return csvs[0]


def sas_programs() -> tuple[Path, Path]:
    """``(formats program, data-set program)`` from the SAS zip."""
    files = sorted(_extract("sas").glob("*.sas"))
    formats = [p for p in files if "Formats" in p.name]
    dataset = [p for p in files if "Dataset" in p.name]
    if len(formats) != 1 or len(dataset) != 1:
        raise SystemExit(f"unexpected SAS programs in the PSS zip: {files}")
    return formats[0], dataset[0]


# --- SAS parsing -------------------------------------------------------------
# A format value pair. The key is a quoted string for a character format
# and a bare token for a numeric one; the label is always quoted, and a
# doubled quote inside it is one literal quote.
_PAIR = re.compile(r"('(?:[^']|'')*'|[^\s=]+)\s*=\s*'((?:[^']|'')*)'")
_VALUE_BLOCK = re.compile(r"value\s+(\$?[A-Za-z0-9_]+)\s+(.*?);", re.DOTALL)


def _unquote(token: str) -> str:
    if token.startswith("'") and token.endswith("'"):
        return token[1:-1].replace("''", "'").strip()
    return token.strip()


def read_sas_formats(path: Path) -> dict[str, dict[str, str]]:
    """``{format name: {code: label}}`` from the PSS SAS formats program."""
    text = path.read_text(errors="replace")
    if "proc format" not in text:
        raise SystemExit(f"{path} holds no proc format block")
    body = text.split("proc format", 1)[1]
    out: dict[str, dict[str, str]] = {}
    for name, block in _VALUE_BLOCK.findall(body):
        table = {}
        for code, label in _PAIR.findall(block):
            key = _unquote(code)
            if key:
                table[key] = _unquote(f"'{label}'")
        out[name] = table
    return out


def read_sas_labels(path: Path) -> dict[str, str]:
    """``{variable: label}`` from the PSS SAS data-set program."""
    text = path.read_text(errors="replace")
    marker = "/* Create variable labels */"
    if marker not in text:
        raise SystemExit(f"{path} holds no variable-label block")
    block = re.search(r"label\s+(.*?);", text.split(marker, 1)[1], re.DOTALL)
    return {
        name: _unquote(f"'{label}'")
        for name, label in _PAIR.findall(block.group(1))
        if not name.startswith("'")
    }


def read_sas_var_formats(path: Path) -> dict[str, str]:
    """``{variable: format name}`` from the PSS SAS data-set program."""
    text = path.read_text(errors="replace")
    marker = "/* Permanently apply user-defined formats to the data */"
    if marker not in text:
        raise SystemExit(f"{path} holds no format-assignment block")
    block = re.search(r"format\s+(.*?);", text.split(marker, 1)[1], re.DOTALL)
    tokens = block.group(1).split()
    out: dict[str, str] = {}
    index = 0
    while index < len(tokens) - 1:
        if tokens[index + 1].endswith("."):
            out[tokens[index]] = tokens[index + 1].rstrip(".")
            index += 2
        else:
            index += 1
    return out


def check_format_names(var_formats: dict[str, str]) -> None:
    """Stop when a decoded column no longer uses the format this builder
    names, which would silently decode with the wrong label table."""
    wanted = {**DECODED, **TEXT_DECODED}
    for stem, (source, format_name) in wanted.items():
        actual = var_formats.get(source)
        if actual != format_name:
            raise SystemExit(
                f"{source} ({stem}) uses the SAS format {actual!r}, not "
                f"{format_name!r}. Update DECODED in tools/build_pss.py."
            )


# --- Reading -----------------------------------------------------------------
def _decode(series: pd.Series, table: dict[str, str]) -> pd.Series:
    return series.map(
        lambda v: table.get(str(v).strip()) if pd.notna(v) else None
    ).astype("string")


def clean_text(series: pd.Series) -> pd.Series:
    out = series.astype("string").str.strip()
    return out.replace({"": None})


def load_schools(csv_path: Path, formats: dict) -> pd.DataFrame:
    """One row for each school of the public-use file."""
    source_columns = [
        "PPIN", "PINST", "PADDRS", "PCITY", "PSTABB", "PZIP", "PPHONE",
        "PL_ADD", "PL_CIT", "PL_STABB", "PL_ZIP",
        "PSTANSI", "PCNTY", "PCNTY24", "PCNTNM", "LATITUDE24", "LONGITUDE24",
        "STCD24", "SLDLST24", "SLDUST24",
        "NUMSTUDS", "P305", "MALES", "S_KG", "NUMTEACH", "P410",
        "STTCH_RT", "TOTHRS", "PFNLWT",
        *(src for src, _ in DECODED.values()),
        *(src for src, _ in TEXT_DECODED.values()),
        *ALTERNATIVE_LEVELS,
        *GRADE_COLUMNS, *RACE_COLUMNS,
    ]
    df = pd.read_csv(
        csv_path, dtype=str, encoding="utf-8-sig", low_memory=False,
        usecols=source_columns,
    )

    out = pd.DataFrame()
    out["ppin"] = df["PPIN"].str.strip()
    out["school_name"] = df["PINST"].str.strip()
    out["mailing_address"] = clean_text(df["PADDRS"])
    out["mailing_city"] = clean_text(df["PCITY"])
    out["mailing_state"] = df["PSTABB"].str.strip()
    out["mailing_zip"] = clean_text(df["PZIP"])
    out["phone"] = clean_text(df["PPHONE"])
    out["location_address"] = clean_text(df["PL_ADD"])
    out["location_city"] = clean_text(df["PL_CIT"])
    out["location_state"] = clean_text(df["PL_STABB"])
    out["location_zip"] = clean_text(df["PL_ZIP"])

    out["state_fips"] = clean_text(df["PSTANSI"])
    # PCNTY24 writes the county code before the state code ("07301" for
    # Jefferson County, Alabama), so it is not a GEOID. The standard
    # order is the state code first; see the AGENTS.md quirk.
    out["county_fips_pss"] = (
        clean_text(df["PSTANSI"]) + clean_text(df["PCNTY"])
    ).astype("string")
    out["county_code_pss_source"] = clean_text(df["PCNTY24"])
    out["county_name_pss"] = clean_text(df["PCNTNM"])
    out["congressional_district"] = clean_text(df["STCD24"])
    out["state_leg_lower"] = clean_text(df["SLDLST24"])
    out["state_leg_upper"] = clean_text(df["SLDUST24"])

    for stem, (source, format_name) in DECODED.items():
        out[f"{stem}_code"] = pd.to_numeric(
            df[source], errors="coerce"
        ).astype("Int32")
        out[stem] = _decode(df[source].str.strip(), formats[format_name])
    for stem, (source, format_name) in TEXT_DECODED.items():
        out[f"{stem}_code"] = clean_text(df[source])
        out[stem] = _decode(df[source].str.strip(), formats[format_name])

    out["students_k12_ug"] = pd.to_numeric(
        df["NUMSTUDS"], errors="coerce"
    ).astype("Int32")
    out["students_total"] = pd.to_numeric(
        df["P305"], errors="coerce"
    ).astype("Int32")
    out["students_male"] = pd.to_numeric(
        df["MALES"], errors="coerce"
    ).astype("Int32")
    out["students_kindergarten"] = pd.to_numeric(
        df["S_KG"], errors="coerce"
    ).astype("Int32")

    for source, name in GRADE_COLUMNS.items():
        out[name] = pd.to_numeric(df[source], errors="coerce").astype("Int32")
    for source, name in RACE_COLUMNS.items():
        out[name] = pd.to_numeric(df[source], errors="coerce").astype("Int32")

    out["teachers_fte"] = pd.to_numeric(df["NUMTEACH"], errors="coerce")
    out["teachers_headcount"] = pd.to_numeric(
        df["P410"], errors="coerce"
    ).astype("Int32")
    out["student_teacher_ratio"] = pd.to_numeric(df["STTCH_RT"], errors="coerce")
    out["school_day_hours"] = pd.to_numeric(df["TOTHRS"], errors="coerce")
    out["final_weight"] = pd.to_numeric(df["PFNLWT"], errors="coerce")

    out["longitude"] = pd.to_numeric(df["LONGITUDE24"], errors="coerce")
    out["latitude"] = pd.to_numeric(df["LATITUDE24"], errors="coerce")

    # Kept only to measure how far the alternative level recodes agree
    # with the one this mirror ships; dropped before the file is written.
    for name in ALTERNATIVE_LEVELS:
        out[f"_{name.lower()}"] = pd.to_numeric(
            df[name], errors="coerce"
        ).astype("Int32")
    return out


# --- probe -------------------------------------------------------------------
def _zip_exists(url: str) -> bool:
    import urllib.error

    req = Request(url, method="HEAD", headers={"User-Agent": USER_AGENT})
    try:
        with urlopen(req, timeout=60) as resp:  # noqa: S310 - fixed https URL
            return resp.status == 200
    except urllib.error.HTTPError:
        return False


def probe() -> bool:
    """True when the next PSS collection's public-use zip has appeared."""
    coll_path = COLL_DIR / "collection.json"
    recorded = None
    if coll_path.is_file():
        recorded = json.loads(coll_path.read_text()).get("pss:school_year")
    due = recorded is None or _zip_exists(_zip_url("csv", NEXT_FILE_YEARS))
    log(COLLECTION_ID, f"recorded school year {recorded}; due={due}")
    return due


# --- Column docs --------------------------------------------------------------
def _value_list(s: dict, column: str) -> str:
    return ", ".join(
        f"`{label}` ({code})" for code, label, _ in s["value_lists"][column]
    )


def _table_columns(s: dict) -> list:
    total = s["n_total"]
    labels = s["labels"]

    def source(name: str) -> str:
        return f"`{labels.get(name, name)}` ({name})."

    descriptions = {
        "ppin": "Permanent identification number of the school (PPIN), 8 "
            f"characters. The file has {s['n_ppin']:,} distinct values in "
            f"{total:,} rows.",
        "school_name": source("PINST"),
        "mailing_address": source("PADDRS"),
        "mailing_city": source("PCITY"),
        "mailing_state": source("PSTABB"),
        "mailing_zip": source("PZIP"),
        "phone": source("PPHONE"),
        "location_address": "Street address of the school building "
            f"(PL_ADD). It has a value on {s['n_location']:,} rows, where "
            "the source gives one that differs from the mailing address.",
        "location_city": source("PL_CIT"),
        "location_state": source("PL_STABB"),
        "location_zip": source("PL_ZIP"),
        "state_fips": source("PSTANSI"),
        "county_fips_pss": "Derived. The state ANSI code (PSTANSI) "
            "followed by the county ANSI code (PCNTY), 5 characters, in "
            "the order a county GEOID uses.",
        "county_code_pss_source": "The source's own combined code "
            "(PCNTY24), which writes the county code before the state "
            "code. It is not a county GEOID. See AGENTS.md.",
        "county_name_pss": source("PCNTNM"),
        "congressional_district": source("STCD24"),
        "state_leg_lower": source("SLDLST24"),
        "state_leg_upper": source("SLDUST24"),
        "county_geoid": "Derived. County GEOID from a point-in-polygon "
            "join to the US Census TIGER county polygons of TIGER "
            f"{s['tiger_vintage']}. NULL for a point outside all county "
            f"polygons. NULL on {s['n_null_county']:,} rows.",
        "state_geoid": "Derived. The first two characters of "
            "`county_geoid` (state FIPS). NULL where `county_geoid` is NULL.",
        "students_k12_ug": "Students in kindergarten through grade 12 and "
            "ungraded (NUMSTUDS). It does not count prekindergarten.",
        "students_total": "Total student enrollment (P305), which counts "
            "prekindergarten as well.",
        "students_male": source("MALES"),
        "students_kindergarten": source("S_KG"),
        "teachers_fte": "Teachers in full-time equivalents (NUMTEACH).",
        "teachers_headcount": "Teachers as a headcount (P410). It is not "
            "`teachers_fte`.",
        "student_teacher_ratio": "Student/teacher ratio (STTCH_RT) as "
            "published. It is not recomputed here.",
        "school_day_hours": source("TOTHRS"),
        "final_weight": "Final sampling weight of the school (PFNLWT). A "
            "national total needs this weight. See AGENTS.md.",
        "geometry": "Derived. Point (WKB, OGC:CRS84) from LONGITUDE24 and "
            f"LATITUDE24. NULL on {s['n_no_coords']:,} of {total:,} rows.",
        "bbox": "Derived. GeoParquet 1.1 bounding-box covering column "
            "(xmin, ymin, xmax, ymax). For a point it repeats the "
            "coordinates.",
    }
    type_map = {
        "ppin": "string", "school_name": "string",
        "mailing_address": "string", "mailing_city": "string",
        "mailing_state": "string", "mailing_zip": "string",
        "phone": "string",
        "location_address": "string", "location_city": "string",
        "location_state": "string", "location_zip": "string",
        "state_fips": "string", "county_fips_pss": "string",
        "county_code_pss_source": "string",
        "county_name_pss": "string", "congressional_district": "string",
        "state_leg_lower": "string", "state_leg_upper": "string",
    }
    for stem, (src, _) in DECODED.items():
        type_map[f"{stem}_code"] = "int32"
        type_map[stem] = "string"
        descriptions[f"{stem}_code"] = source(src)
        descriptions[stem] = (
            f"Derived. `{stem}_code` decoded with the SAS format table of "
            f"the source. Values: {_value_list(s, stem)}."
            if stem in s["value_lists"]
            else f"Derived. `{stem}_code` decoded with the SAS format table "
                 "of the source."
        )
    for stem, (src, _) in TEXT_DECODED.items():
        type_map[f"{stem}_code"] = "string"
        type_map[stem] = "string"
        descriptions[f"{stem}_code"] = source(src)
        descriptions[stem] = (
            f"Derived. `{stem}_code` decoded with the SAS format table of "
            "the source."
        )
    type_map["county_geoid"] = "string"
    type_map["state_geoid"] = "string"
    for name in ("students_k12_ug", "students_total", "students_male",
                 "students_kindergarten"):
        type_map[name] = "int32"
    for source_col, name in GRADE_COLUMNS.items():
        type_map[name] = "int32"
        descriptions[name] = source(source_col)
    for source_col, name in RACE_COLUMNS.items():
        type_map[name] = "int32"
        descriptions[name] = source(source_col)
    type_map["teachers_fte"] = "double"
    type_map["teachers_headcount"] = "int32"
    type_map["student_teacher_ratio"] = "double"
    type_map["school_day_hours"] = "double"
    type_map["final_weight"] = "double"

    cols = [
        {"name": name, "type": type_map[name], "description": descriptions[name]}
        for name in type_map
    ]
    cols.append({"name": "geometry", "type": "geometry",
                 "description": descriptions["geometry"]})
    cols.append({"name": "bbox", "type": "struct",
                 "description": descriptions["bbox"]})
    return cols


# --- Styles ------------------------------------------------------------------
def _style_docs(pmtiles_name: str, stats: dict) -> dict:
    """The style documents. The colors are rose and slate."""
    match, step = styles_lib.match, styles_lib.step
    circle = styles_lib.circle_layer
    source_id = "private-schools"
    layer = "private_schools"
    portolan_collection = f"{SUB_CATALOG}/{COLLECTION_ID}"
    attribution = "NCES Private School Universe Survey (public domain)"

    size_radius = [
        "interpolate", ["linear"], ["coalesce", ["get", "students_k12_ug"], 0],
        0, 1.4, 50, 2.2, 150, 3.2, 500, 6, 1500, 10,
    ]

    affiliation = styles_lib.style_doc(
        pmtiles_name, "Affiliation", [
            circle(
                "private-schools", source_id, layer,
                color=match("affiliation_code", [
                    (1, "#9f1239"), (2, "#fb7185"), (3, "#475569"),
                ], fallback="#94a3b8"),
                radius=size_radius,
            ),
        ], attribution, source_id=source_id,
        portolan_collection=portolan_collection,
    )

    enrollment = styles_lib.style_doc(
        pmtiles_name, "Enrollment", [
            circle(
                "private-schools", source_id, layer,
                color="#e11d48", radius=size_radius,
            ),
        ], attribution, source_id=source_id,
        portolan_collection=portolan_collection,
    )

    level = styles_lib.style_doc(
        pmtiles_name, "Level of instruction", [
            circle(
                "private-schools", source_id, layer,
                color=match("level_code", [
                    (1, "#fda4af"), (2, "#9f1239"), (3, "#64748b"),
                ], fallback="#94a3b8"),
                radius=size_radius,
            ),
        ], attribution, source_id=source_id,
        portolan_collection=portolan_collection,
    )

    typology = styles_lib.style_doc(
        pmtiles_name, "Typology", [
            circle(
                "private-schools", source_id, layer,
                color=match("typology_code", [
                    (1, "#881337"), (2, "#9f1239"), (3, "#be123c"),
                    (4, "#f43f5e"), (5, "#fb7185"), (6, "#fda4af"),
                    (7, "#334155"), (8, "#64748b"), (9, "#94a3b8"),
                ], fallback="#cbd5e1"),
                radius=size_radius,
            ),
        ], attribution, source_id=source_id,
        portolan_collection=portolan_collection,
    )

    ratio_edges = stats["ratio_edges"]
    ratio = styles_lib.style_doc(
        pmtiles_name, "Student teacher ratio", [
            circle(
                "no-ratio", source_id, layer,
                color="#5b5f66", radius=1.5,
                filter_=["!", ["has", "student_teacher_ratio"]],
            ),
            circle(
                "ratio", source_id, layer,
                color=step("student_teacher_ratio", ratio_edges[0][1],
                           ratio_edges[1:]),
                radius=size_radius,
                filter_=["has", "student_teacher_ratio"],
            ),
        ], attribution, source_id=source_id,
        portolan_collection=portolan_collection,
    )

    return {
        "affiliation.json": affiliation,
        "enrollment.json": enrollment,
        "level.json": level,
        "typology.json": typology,
        "student-teacher-ratio.json": ratio,
    }


def _measure_edges(values: pd.Series, colors: list) -> list:
    clean = values.dropna()
    if clean.empty:
        return [(None, colors[0])]
    n = len(colors)
    breaks = [round(float(clean.quantile((i + 1) / n)), 1) for i in range(n - 1)]
    return [(None, colors[0])] + list(zip(breaks, colors[1:]))


# --- The St. Louis region ----------------------------------------------------
# The counties of the St. Louis, MO-IL Metropolitan Statistical Area, as
# county GEOIDs.
STL_COUNTIES = [
    "29510", "29189", "29183", "29099", "29071", "29219", "29113",
    "17163", "17119", "17133", "17027", "17005", "17013", "17083", "17117",
]
STL_COUNTY_SQL = ", ".join(f"'{g}'" for g in STL_COUNTIES)


# --- Measurement -------------------------------------------------------------
def _measure_common(con, stamps: dict) -> dict:
    def one(sql: str):
        return con.execute(sql).fetchone()[0]

    def rows(sql: str) -> list:
        return con.execute(sql).fetchall()

    value_lists = {
        stem: rows(
            f"SELECT {stem}_code, {stem}, count(*) FROM t "
            "GROUP BY 1, 2 ORDER BY 1 NULLS LAST"
        )
        for stem in DECODED
    }
    return {
        "n_total": one("SELECT count(*) FROM t"),
        "n_ppin": one("SELECT count(DISTINCT ppin) FROM t"),
        "n_states": one("SELECT count(DISTINCT mailing_state) FROM t"),
        "n_location": one(
            "SELECT count(*) FROM t WHERE location_address IS NOT NULL"
        ),
        "n_diocese": one("SELECT count(*) FROM t WHERE diocese IS NOT NULL"),
        "n_no_coords": one("SELECT count(*) FROM t WHERE geometry IS NULL"),
        "n_null_county": one("SELECT count(*) FROM t WHERE county_geoid IS NULL"),
        "value_lists": value_lists,
        "affiliation_counts": rows(
            "SELECT affiliation, count(*) c, sum(students_k12_ug) e FROM t "
            "GROUP BY 1 ORDER BY c DESC, 1"
        ),
        "level_counts": rows(
            "SELECT level, count(*) c, sum(students_k12_ug) e FROM t "
            "GROUP BY 1 ORDER BY c DESC, 1"
        ),
        "frame_counts": rows(
            "SELECT frame_code, frame, count(*), round(sum(final_weight), 1) "
            "FROM t GROUP BY 1, 2 ORDER BY 3 DESC"
        ),
        "weighted_total": one("SELECT round(sum(final_weight), 1) FROM t"),
        "students_sum": one("SELECT sum(students_k12_ug) FROM t"),
        "pk_check": one(
            "SELECT count(*) FROM t WHERE students_total - "
            "enrollment_prekindergarten != students_k12_ug"
        ),
        "n_total_differs": one(
            "SELECT count(*) FROM t WHERE students_total != students_k12_ug"
        ),
        "ratio_range": con.execute(
            "SELECT min(student_teacher_ratio), max(student_teacher_ratio) "
            "FROM t WHERE student_teacher_ratio IS NOT NULL"
        ).fetchone(),
        "county_diff": {
            "agree": one(
                "SELECT count(*) FROM t WHERE county_fips_pss = county_geoid"
            ),
            "disagree": one(
                "SELECT count(*) FROM t WHERE county_fips_pss != county_geoid"
            ),
            "pss_only": one(
                "SELECT count(*) FROM t WHERE county_fips_pss IS NOT NULL "
                "AND county_geoid IS NULL"
            ),
            "spatial_only": one(
                "SELECT count(*) FROM t WHERE county_fips_pss IS NULL "
                "AND county_geoid IS NOT NULL"
            ),
        },
        "tiger_vintage": stamps["pss:county_spatial_join"]["tiger_vintage"],
        "bbox": con.execute(
            "SELECT min(ST_X(geometry)), min(ST_Y(geometry)), "
            "max(ST_X(geometry)), max(ST_Y(geometry)) FROM t "
            "WHERE geometry IS NOT NULL"
        ).fetchone(),
        "top_enroll": rows(
            "SELECT school_name, mailing_city, mailing_state, students_k12_ug "
            "FROM t WHERE students_k12_ug IS NOT NULL "
            "ORDER BY students_k12_ug DESC, school_name LIMIT 5"
        ),
        "stl_counts": rows(
            "SELECT affiliation, count(*) c, sum(students_k12_ug) e FROM t "
            f"WHERE county_geoid IN ({STL_COUNTY_SQL}) "
            "GROUP BY 1 ORDER BY c DESC, 1"
        ),
        "stl_total": one(
            f"SELECT count(*) FROM t WHERE county_geoid IN ({STL_COUNTY_SQL})"
        ),
        "orientation_top": rows(
            "SELECT orientation, count(*) c FROM t WHERE orientation IS NOT "
            "NULL GROUP BY 1 ORDER BY c DESC, 1 LIMIT 8"
        ),
    }


# --- build --------------------------------------------------------------------
def build() -> None:
    log(COLLECTION_ID, f"building PSS private schools for {SCHOOL_YEAR}")

    csv_path = data_csv()
    formats_path, dataset_path = sas_programs()
    formats = read_sas_formats(formats_path)
    labels = read_sas_labels(dataset_path)
    var_formats = read_sas_var_formats(dataset_path)
    check_format_names(var_formats)
    log(COLLECTION_ID, f"{len(formats)} SAS formats, {len(labels)} labels")

    schools = load_schools(csv_path, formats)
    log(COLLECTION_ID, f"{len(schools)} schools")

    level_agreement = {
        name: int((schools["level_code"] == schools[f"_{name.lower()}"]).sum())
        for name in ALTERNATIVE_LEVELS
    }
    schools = schools.drop(
        columns=[f"_{name.lower()}" for name in ALTERNATIVE_LEVELS]
    )
    log(COLLECTION_ID, f"alternative level agreement: {level_agreement}")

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
    unsorted = STAGE / "unsorted.parquet"
    gdf.to_parquet(unsorted)
    final_parquet = STAGE / f"{COLLECTION_ID}.parquet"
    check = tiles_lib.gpio_sort(unsorted, final_parquet)
    log(COLLECTION_ID, f"gpio check: {check}")

    import duckdb
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    con.execute(f"CREATE VIEW t AS SELECT * FROM read_parquet('{final_parquet}')")

    ratio_colors = ["#ffe4e6", "#fda4af", "#fb7185", "#e11d48", "#881337"]
    ratio_edges = _measure_edges(
        schools["student_teacher_ratio"].astype("float64"), ratio_colors,
    )
    log(COLLECTION_ID, f"ratio edges: {ratio_edges}")
    stats = {"ratio_edges": ratio_edges}

    include_props = [
        "ppin", "school_name", "mailing_city", "mailing_state",
        "affiliation", "affiliation_code", "orientation", "typology",
        "typology_code", "level", "level_code", "size_class", "locale",
        "students_k12_ug", "teachers_fte", "student_teacher_ratio",
        "county_geoid", "state_geoid",
    ]
    pmtiles_path = COLL_DIR / f"{COLLECTION_ID}.pmtiles"
    tile_stats = tiles_lib.tylertoo(
        final_parquet, pmtiles_path,
        layer="private_schools", name="Private schools",
        description="US private schools from the NCES Private School "
                     "Universe Survey, with affiliation, level and enrollment",
        attribution="NCES Private School Universe Survey (public domain)",
        include=include_props,
    )
    log(COLLECTION_ID, f"tylertoo: {tile_stats}")

    styles_lib.write_style_files(COLL_DIR, _style_docs(pmtiles_path.name, stats))

    import shutil
    shutil.copy2(final_parquet, COLL_DIR / final_parquet.name)
    data_path = COLL_DIR / final_parquet.name

    thumb_lib.render_thumbnail(
        COLL_DIR / "styles" / "affiliation.json", data_path,
        COLL_DIR / "thumbnail.png", point_size=1.2,
    )

    stamps = {
        "pss:school_year": SCHOOL_YEAR,
        "pss:file_years": FILE_YEARS,
        "pss:sas_formats": len(formats),
        "pss:sas_labels": len(labels),
        "pss:alternative_level_agreement": level_agreement,
        "pss:county_spatial_join": sj_report,
        "pss:extracted": now_iso(),
    }
    stats_rows = _measure_common(con, stamps)
    stats_rows["labels"] = labels
    stats_rows["level_agreement"] = level_agreement
    stamps["pss:county_fips_vs_geoid"] = stats_rows["county_diff"]
    temporal = ("2023-08-01T00:00:00Z", "2024-07-31T00:00:00Z")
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


# --- docs ---------------------------------------------------------------------
def _stamps() -> dict:
    coll = json.loads((COLL_DIR / "collection.json").read_text())
    stamps = {k: v for k, v in coll.items() if k.startswith("pss:")}
    stamps["temporal"] = coll["extent"]["temporal"]["interval"][0]
    return stamps


def _tile_fields(pmtiles_path: Path) -> list:
    layers = tiles_lib.pmtiles_layers(pmtiles_path)
    return next(iter(layers.values()))


def docs() -> None:
    """Write the docs again from the published file and the cached SAS
    programs. It makes no network call and changes no data file.

    Run: python3 tools/build_pss.py --docs-only
    """
    import duckdb

    _, dataset_path = sas_programs()
    labels = read_sas_labels(dataset_path)

    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    data_path = COLL_DIR / f"{COLLECTION_ID}.parquet"
    con.execute(f"CREATE VIEW t AS SELECT * FROM read_parquet('{data_path}')")
    stamps = _stamps()
    stats = _measure_common(con, stamps)
    con.close()
    stats["labels"] = labels
    stats["level_agreement"] = stamps["pss:alternative_level_agreement"]
    tile_fields = _tile_fields(COLL_DIR / f"{COLLECTION_ID}.pmtiles")
    _refresh_collection_text(_collection_text(stats, stamps, tile_fields))
    _write_docs(stats, stamps, tile_fields)
    log(COLLECTION_ID, "docs regenerated (docs-only; no network, no rebuild)")


def _refresh_collection_text(text: dict) -> None:
    """Write the generated text of collection.json again, without a
    rebuild. It does not change ``updated``, the extent, the row count or
    a ``pss:`` field."""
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


# --- collection.json text -----------------------------------------------------
def _collection_text(s: dict, stamps: dict, tile_fields: list) -> dict:
    return {
        "title": TITLE,
        "description": _description(s),
        "keywords": [
            "education", "schools", "K-12", "private schools",
            "Private School Universe Survey", "PSS", "NCES", "enrollment",
            "religious affiliation", "grade span",
        ],
        "columns": _table_columns(s),
        "data_title": f"{TITLE}, GeoParquet (points)",
        "data_description": (
            f"One row for each school in the {SCHOOL_YEAR} PSS public-use "
            "file, with affiliation, typology, level, grade range, "
            "enrollment and staff columns and a point geometry in "
            "OGC:CRS84. See AGENTS.md for tested queries."
        ),
        "pmtiles_title": f"{TITLE}, PMTiles (layer: private_schools)",
        "pmtiles_description": (
            "Vector tiles of the same points. The layer `private_schools` "
            f"has {len(tile_fields)} attributes: {', '.join(tile_fields)}."
        ),
        "thumbnail_description": (
            "Preview rendered from the default Affiliation style, one dot "
            "for each school, colored by `affiliation_code`."
        ),
        "styles": [
            {"file": "affiliation.json", "title": "Affiliation",
             "default": True, "description": (
                 "Circles colored by `affiliation_code` (Catholic, other "
                 "religious, nonsectarian) and sized by `students_k12_ug`."
             )},
            {"file": "enrollment.json", "title": "Enrollment",
             "default": False, "description": (
                 "Circles in one color, sized by `students_k12_ug`."
             )},
            {"file": "level.json", "title": "Level of instruction",
             "default": False, "description": (
                 "Circles colored by `level_code`, the three-category "
                 "level recode of the source."
             )},
            {"file": "typology.json", "title": "Typology", "default": False,
             "description": (
                 "Circles colored by `typology_code`, the nine-category "
                 "typology that splits each affiliation further."
             )},
            {"file": "student-teacher-ratio.json",
             "title": "Student teacher ratio", "default": False,
             "description": (
                 "Circles colored by `student_teacher_ratio` on a "
                 "sequential ramp with measured quantile breaks. A grey "
                 "layer shows the schools where the ratio is NULL."
             )},
        ],
    }


def _description(s: dict) -> str:
    body = (
        "Private schools from the NCES Private School Universe Survey, "
        f"school year {SCHOOL_YEAR}: {s['n_total']:,} rows, one for each "
        "school in the public-use file, as points with affiliation, "
        "typology, level of instruction, grade range, enrollment by grade "
        "and by race, staff counts and a sampling weight. The survey "
        f"reports {s['students_sum']:,} students in kindergarten through "
        "grade 12 and ungraded across these rows. The "
        "[AGENTS.md](AGENTS.md) guide lists the keys, the two frames and "
        "tested queries."
    )
    return meta_lib.render_description(
        meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID), body,
    )


# --- README body --------------------------------------------------------------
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
    row_count_check = readme_lib.claim_check(
        "pss-row-count",
        f"SELECT count(*) AS n FROM read_parquet('{data_url}') "
        f"HAVING n != {total};",
    )
    affiliation_check = readme_lib.claim_check(
        "pss-affiliation-counts",
        "SELECT affiliation, count(*) AS n FROM read_parquet('"
        f"{data_url}') GROUP BY affiliation HAVING (affiliation, n) NOT IN ("
        + ", ".join(
            "('" + label.replace("'", "''") + f"', {n})"
            for label, n, _ in s["affiliation_counts"]
        ) + ");",
    )
    stl_check = readme_lib.claim_check(
        "pss-st-louis-region-count",
        f"SELECT count(*) AS n FROM read_parquet('{data_url}') "
        f"WHERE county_geoid IN ({STL_COUNTY_SQL}) HAVING n != "
        f"{s['stl_total']};",
    )
    affiliation_rows = "\n".join(
        f"| `{label}` | {n:,} | {_count(e)} |"
        for label, n, e in s["affiliation_counts"]
    )
    level_rows = "\n".join(
        f"| `{label}` | {n:,} | {_count(e)} |"
        for label, n, e in s["level_counts"]
    )
    top_rows = "\n".join(
        f"| `{name}` | {city}, {state} | {n:,} |"
        for name, city, state, n in s["top_enroll"]
    )
    bbox = s["bbox"]
    return f"""
Private schools from the NCES
[Private School Universe Survey]({PROGRAM_PAGE}), school year
{SCHOOL_YEAR}: **{total:,} rows**, one for each school in the public-use
file, as points. A row gives an affiliation, a nine-category typology,
a level of instruction, the lowest and highest grade, enrollment by
grade and by race, staff counts and the school's own sampling weight.
{row_count_check}

## One row for each school

Every row is one school, keyed on `ppin`. Rows and students in
kindergarten through grade 12 and ungraded, by `affiliation`:

| `affiliation` | Rows | Students |
|---|---:|---:|
{affiliation_rows}
{affiliation_check}

By `level`:

| `level` | Rows | Students |
|---|---:|---:|
{level_rows}

## Coverage

- The file has {s['n_ppin']:,} distinct `ppin` values and reports
  {s['students_sum']:,} students in kindergarten through grade 12 and
  ungraded.
- The measured extent in longitude and latitude order is
  `[{bbox[0]:.4f}, {bbox[1]:.4f}, {bbox[2]:.4f}, {bbox[3]:.4f}]`.
- `county_geoid` is NULL on {s['n_null_county']:,} rows.
  [AGENTS.md](AGENTS.md#county-columns) compares it with
  `county_fips_pss`.
- `diocese` has a value on {s['n_diocese']:,} rows, the Catholic schools.

## Quick start

The largest private schools by enrollment:

```sql
SELECT school_name, mailing_city, mailing_state, students_k12_ug
FROM read_parquet('{data_url}')
ORDER BY students_k12_ug DESC NULLS LAST, school_name
LIMIT 5;
```

Result:

| School | Place | Students |
|---|---|---:|
{top_rows}

Private schools in the St. Louis, MO-IL metropolitan counties, by
affiliation:

```sql
SELECT affiliation, count(*) AS schools, sum(students_k12_ug) AS students
FROM read_parquet('{data_url}')
WHERE county_geoid IN ({STL_COUNTY_SQL})
GROUP BY affiliation
ORDER BY schools DESC;
```

It returns {s['stl_total']:,} schools across the 15 counties of that
metropolitan area.
{stl_check}

## Suggested uses

{meta_lib.render_suggested_uses(meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID))}

Other uses: a map of private schools by affiliation or typology, a count
of private and public schools in one county by joining
[`public_schools`](../public_schools/README.md) on `county_geoid`, and a
measure of private-school capacity next to district enrollment from
[`school_districts`](../school_districts/README.md).

## Limitations

- A national total needs `final_weight`. The survey samples the area
  frame, so one row there stands for more than one school. See
  [AGENTS.md](AGENTS.md#the-two-frames-and-the-weight).
- `students_k12_ug` leaves out prekindergarten and `students_total`
  counts it. They differ on {s['n_total_differs']:,} rows.
- The survey runs every two years, so the next collection is two school
  years after this one.
""".strip()


# --- AGENTS.md ----------------------------------------------------------------
def _tiger_catalog_url() -> str:
    return tiger_lib.tiger_base_url().rstrip("/") + "/catalog.json"


def _county_section(s: dict, stamps: dict) -> str:
    diff = s["county_diff"]
    both = diff["agree"] + diff["disagree"]
    join = stamps["pss:county_spatial_join"]
    check = readme_lib.claim_check(
        "pss-county-agreement",
        "SELECT count(*) FILTER (WHERE county_fips_pss = county_geoid) AS "
        "agree, count(*) FILTER (WHERE county_fips_pss != county_geoid) AS "
        "disagree, count(*) FILTER (WHERE county_fips_pss IS NOT NULL AND "
        "county_geoid IS NULL) AS pss_only, count(*) FILTER (WHERE "
        "county_fips_pss IS NULL AND county_geoid IS NOT NULL) AS "
        f"spatial_only FROM read_parquet('{_data_url()}') HAVING agree != "
        f"{diff['agree']} OR disagree != {diff['disagree']} OR pss_only != "
        f"{diff['pss_only']} OR spatial_only != {diff['spatial_only']};",
    )
    reversed_check = readme_lib.claim_check(
        "pss-county-code-order",
        "SELECT ppin, county_fips_pss, county_code_pss_source FROM "
        f"read_parquet('{_data_url()}') WHERE county_code_pss_source != "
        "substr(county_fips_pss, 3, 3) || substr(county_fips_pss, 1, 2) "
        "LIMIT 10;",
    )
    return f"""## County columns

### The source's own combined county code is reversed

The public-use file gives PCNTY24, which the SAS program labels "ANSI
County Code + State Code". It writes the county code first and the state
code second, so `07301` is Jefferson County, Alabama, and the string is
not a county GEOID. This mirror keeps it as `county_code_pss_source` and
derives `county_fips_pss` from PSTANSI followed by PCNTY, the order a
GEOID uses. Both are the same five characters in the other order on
every row:
{reversed_check}

`county_geoid` is from a point-in-polygon join of the school point to the
[us-census-tiger]({_tiger_catalog_url()}) county polygons of TIGER
{join['tiger_vintage']}. It differs from `county_fips_pss` on
{diff['disagree']:,} of the {both:,} rows that have both.

| | Rows |
|---|---:|
| Both columns have a value, and the values are equal | {diff['agree']:,} |
| Both columns have a value, and the values differ | {diff['disagree']:,} |
| Only `county_fips_pss` has a value | {diff['pss_only']:,} |
| Only `county_geoid` has a value | {diff['spatial_only']:,} |
{check}

The build measured {join['unmatched']['count']:,} points outside all
county polygons and {join['multi_match']:,} points that matched more
than one polygon, where it kept the first match. `state_geoid` is NULL
wherever `county_geoid` is.
"""


def _agents_md(s: dict, stamps: dict, tile_fields: list) -> str:
    data_url = _data_url()
    total = s["n_total"]
    start, end = (value[:10] for value in stamps["temporal"])
    frame_rows = "\n".join(
        f"| `{code}` | {label} | {n:,} | {w:,.1f} |"
        for code, label, n, w in s["frame_counts"]
    )
    typology_rows = "\n".join(
        f"| {code} | `{label}` | {n:,} |"
        for code, label, n in s["value_lists"]["typology"]
    )
    orientation_rows = "\n".join(
        f"| `{label}` | {n:,} |" for label, n in s["orientation_top"]
    )
    level_agreement_rows = "\n".join(
        f"| `{name}` | {n:,} | {total - n:,} |"
        for name, n in s["level_agreement"].items()
    )
    stl_rows = "\n".join(
        f"| `{label}` | {n:,} | {_count(e)} |" for label, n, e in s["stl_counts"]
    )
    weight_check = readme_lib.claim_check(
        "pss-frame-weight-totals",
        "SELECT frame_code, count(*) AS n, round(sum(final_weight), 1) AS w "
        f"FROM read_parquet('{data_url}') GROUP BY frame_code HAVING "
        "(frame_code, n, w) NOT IN ("
        + ", ".join(
            f"('{code}', {n}, {w})" for code, _, n, w in s["frame_counts"]
        ) + ");",
    )
    pk_check = readme_lib.claim_check(
        "pss-prekindergarten-identity",
        "SELECT ppin, students_total, enrollment_prekindergarten, "
        f"students_k12_ug FROM read_parquet('{data_url}') WHERE "
        "students_total - enrollment_prekindergarten != students_k12_ug "
        "LIMIT 10;",
    )
    diocese_check = readme_lib.claim_check(
        "pss-diocese-only-catholic",
        f"SELECT ppin, affiliation FROM read_parquet('{data_url}') WHERE "
        "diocese IS NOT NULL AND affiliation_code != 1 LIMIT 10;",
    )
    text = f"""# Agent guide: private schools

One row for each school in the public-use file of the NCES Private School
Universe Survey for school year {SCHOOL_YEAR}. The file is GeoParquet 1.1
with WKB points in OGC:CRS84, a `bbox` covering column and zstd
compression.

Data: `{data_url}`

## Keys

| Column | Use |
|---|---|
| `ppin` | Permanent identification number, 8 characters. The file has {s['n_ppin']:,} distinct values in {total:,} rows. |
| `county_geoid` | County GEOID from a spatial join. See [County columns](#county-columns). |
| `state_geoid` | The first two characters of `county_geoid`. |
| `county_fips_pss` | The county code the survey itself reports (PCNTY24). |

There is no shared key with `education/public_schools`: PSS keys on
`ppin` and the Common Core of Data keys on `ncessch`. Join the two
through `county_geoid` or through geometry.

## Source and vintage

Source files for this collection:

| File | What it gives |
|---|---|
| `pss{FILE_YEARS}_pu_csv.zip` | the public-use data file, one row for each school |
| `pss{FILE_YEARS}_pu_sas.zip` | the SAS formats program and the SAS data-set program |

The builder reads the code-to-label table of every coded column out of
the SAS formats program ({stamps['pss:sas_formats']} formats) and the
column descriptions out of the SAS data-set program
({stamps['pss:sas_labels']} labels), so no code list in this collection
is typed by hand. The build ran on {stamps['pss:extracted'][:10]}.

The temporal extent in collection.json is {start} to {end}, school year
{SCHOOL_YEAR}. The survey runs every two years.

## Frames and the weight

PSS covers a list frame and an area frame. The area frame is a sample. A
row there stands for more than one school, and `final_weight` rises
above one:

| `frame_code` | `frame` | Rows | Sum of `final_weight` |
|---|---|---:|---:|
{frame_rows}
{weight_check}

A count of rows gives the responding schools. For a national estimate,
sum `final_weight` in place of a row count, and weight any per-school
measure by it.

## Typology, affiliation and orientation

`affiliation` has three values and `typology` splits them into nine:

| `typology_code` | `typology` | Rows |
|---|---|---:|
{typology_rows}

Most common values of `orientation`:

| `orientation` | Rows |
|---|---:|
{orientation_rows}

`diocese` has a value only where `affiliation_code` is 1 (Catholic), on
{s['n_diocese']:,} rows:
{diocese_check}

## Level recodes in the source

The source includes four three-category level recodes. This mirror keeps
`LEVEL` as `level_code` and `GRADE2` as `level_4cat_code`, which adds the
class `K-Terminal`. The recodes this mirror leaves out agree with
`level_code` on these counts:

| Source column | Rows that agree | Rows that differ |
|---|---:|---:|
{level_agreement_rows}

Read the [codebook]({CODEBOOK_URL}) for how each recode treats a
transitional grade. `pss:alternative_level_agreement` in
[collection.json](collection.json) stores these counts.

## Quirks a query will hit

- `students_k12_ug` (NUMSTUDS) counts kindergarten through grade 12 and
  ungraded. `students_total` (P305) counts prekindergarten as well. The
  counts differ on {s['n_total_differs']:,} of {total:,} rows.
  `students_total` minus `enrollment_prekindergarten` equals
  `students_k12_ug` on every row:
{pk_check}
- Some labels in the source format table include the survey-item formula
  that defines the class. `affiliation` reads
  `{s['affiliation_counts'][0][0]}`, and each `community_type` label
  names the locale codes it groups. This mirror writes the label as the
  source does. Match on the `_code` column when you want a stable value.
- The `community_type` labels name `ULOCALE22` while the locale column
  of this collection is ULOCALE24. The source wrote the older name into
  the label and did not update it.
- `teachers_fte` is a full-time-equivalent count and
  `teachers_headcount` is a headcount. They are not the same number.
- `student_teacher_ratio` is published, not recomputed. Its measured
  range is {s['ratio_range'][0]:,.1f} to {s['ratio_range'][1]:,.1f}.
- The public-use file has an imputation flag column for each survey
  item, named with the prefix `F_`. This mirror keeps the values and not
  the flags. Read the public-use file itself when you need them.
- `location_address` has a value on {s['n_location']:,} rows only. The
  mailing address columns are populated on all {total:,} rows.
- The geometry is in degrees. Use `ST_Distance_Sphere` for a distance in
  metres.

{_county_section(s, stamps)}
## Recipes

Private schools and students for each state, weighted:

```sql
SELECT mailing_state,
       count(*) AS rows_in_file,
       round(sum(final_weight), 1) AS weighted_schools,
       sum(students_k12_ug) AS students
FROM read_parquet('{data_url}')
GROUP BY mailing_state
ORDER BY students DESC NULLS LAST
LIMIT 10;
```

The St. Louis region, by affiliation. The 15 GEOIDs are the counties of
the St. Louis, MO-IL Metropolitan Statistical Area:

```sql
SELECT affiliation, count(*) AS schools, sum(students_k12_ug) AS students
FROM read_parquet('{data_url}')
WHERE county_geoid IN ({STL_COUNTY_SQL})
GROUP BY affiliation
ORDER BY schools DESC;
```

Result:

| `affiliation` | Schools | Students |
|---|---:|---:|
{stl_rows}

Private schools within 10 km of a point. The `bbox` filter comes first,
so DuckDB reads only the row groups near the point:

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT school_name, mailing_city, students_k12_ug,
       round(ST_Distance_Sphere(geometry, ST_Point(-90.1994, 38.6270)) / 1000, 2) AS km
FROM read_parquet('{data_url}')
WHERE bbox.xmin BETWEEN -90.4 AND -90.0 AND bbox.ymin BETWEEN 38.4 AND 38.8
  AND ST_Distance_Sphere(geometry, ST_Point(-90.1994, 38.6270)) < 10000
ORDER BY km
LIMIT 10;
```

The largest Catholic secondary schools:

```sql
SELECT school_name, mailing_city, mailing_state, students_k12_ug, diocese
FROM read_parquet('{data_url}')
WHERE affiliation_code = 1 AND level_code = 2
ORDER BY students_k12_ug DESC, school_name
LIMIT 10;
```

## Build steps

`tools/build_pss.py` downloads both public-use zips. It parses the SAS
formats program into a code-to-label table, and the SAS data-set program
into variable labels and format assignments. A check then confirms that
each decoded column still uses the format this builder names. The coded
columns decode against that table. The point comes from LONGITUDE24 and
LATITUDE24. A point-in-polygon join against the TIGER county polygons
adds `county_geoid`. `gpio sort hilbert` then orders the rows.

The PMTiles layer is `private_schools`. It has {len(tile_fields)}
attributes: {", ".join(f"`{f}`" for f in tile_fields)}.
"""
    return text.strip() + "\n"


if __name__ == "__main__":
    import sys

    if "--docs-only" in sys.argv:
        docs()
    else:
        build()
