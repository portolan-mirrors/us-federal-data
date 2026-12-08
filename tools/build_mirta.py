#!/usr/bin/env python3
"""Builder for defense/mirta_installations and defense/mirta_ranges.

The DISDI Program publishes the Military Installations, Ranges and
Training Areas (MIRTA) dataset as one ArcGIS feature service with two
layers. Layer 0 is "DoD Sites - Point". Layer 1 is "DoD Sites - Boundary".
The program page is
https://www.acq.osd.mil/eie/imr/rpid/disdi/index.html.

``mirta_installations`` holds layer 0. ``mirta_ranges`` holds layer 1. The
id ``mirta_ranges`` is a path name. The collection holds every site
boundary in layer 1, not only ranges. Its title is ``RANGES_TITLE``.

Sources for the facts in the generated docs. Each one was read on
2026-12-08.

- The service root JSON (``SERVICE_URL`` with ``?f=json``) gives the
  ``serviceDescription``, the ``description`` and the ``copyrightText``
  "DOD Components".
- The layer JSON of each layer gives ``editingInfo.dataLastEditDate``.
  The two layers have different dates. Each collection records the date
  of its own layer in ``mirta:source_modified``.
- Layer 0 publishes coded-value domains for SITEREPORTINGCOMPONENT and
  SITEOPERATIONALSTATUS. Layer 1 publishes no domain. The builder decodes
  both layers with the layer 0 domains.
- The program page titles the dataset "Geospatial Information for U.S.
  Military Installations, Ranges, and Training Areas (2024)". The page
  does not say that the year is a fiscal year. ``program_page_year``
  reads the year at build time.
- The release notes PDF (``RELEASE_NOTES_URL``) has the date "November
  16, 2026" and describes the "Fiscal Year 2025 DoW Real Property
  Inventory". The page, the notes and the layer dates do not give one
  release year, so the docs quote each source and assign no year.
- The ArcGIS Online item fc0f38c5a19a46dbacd92f2fb823ef8c has an empty
  ``licenseInfo`` field.

Facts that the builder measures at build time and records in
collection.json, because the published files do not hold them:

- ``mirta:dropped_column_values`` counts the rows with a value in each
  source column that the builder drops.
- ``mirta:repaired_geometries`` counts the boundary polygons that were
  invalid in the source. The builder repairs them with a zero-width
  buffer before it computes ``area_km2``.
- ``mirta:county_spatial_join`` is the report of the TIGER county join.

The docs path (``--docs-only``) measures all other facts from the two
published GeoParquet files.

Probe type in tools/sources.yaml is "manual". ``probe()`` compares the
``dataLastEditDate`` of each layer with ``mirta:source_modified`` in the
collection.json of the matching collection.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import ssl
import html
import subprocess
from urllib.error import URLError
from urllib.request import Request, urlopen

import pandas as pd

from lib import metadata as meta_lib
from lib import readme as readme_lib
from lib import stac as stac_lib
from lib import styles as styles_lib
from lib import thumbnails as thumb_lib
from lib import tiger_join as tiger_lib
from lib import tiles as tiles_lib
from lib.fedcommon import HOST_PROVIDER, STAGING, log, now_iso

SUB_CATALOG = "defense"
INSTALLATIONS_ID = "mirta_installations"
RANGES_ID = "mirta_ranges"

SERVICE_URL = (
    "https://services7.arcgis.com/n1YM8pTrFmm7L4hs/ArcGIS/rest/services/"
    "mirta/FeatureServer"
)
POINTS_LAYER_URL = f"{SERVICE_URL}/0"
BOUNDARY_LAYER_URL = f"{SERVICE_URL}/1"
DISDI_PAGE_URL = "https://www.acq.osd.mil/eie/imr/rpid/disdi/index.html"
RELEASE_NOTES_URL = (
    "https://www.acq.osd.mil/eie/imr/rpid/disdi/Downloads/release_notes.pdf"
)
ISSUE_URL = "https://github.com/portolan-sdi/portolan-data/issues/99"

INSTALLATIONS_TITLE = "MIRTA installations"
# The id "mirta_ranges" is a path name. The title describes the data.
RANGES_TITLE = "MIRTA site boundaries"

# The date on which a person read the release notes PDF and the issue.
# The builder cannot read a PDF, so it does not check these quotes.
QUOTES_READ = "2026-12-08"

# Quotes from the release notes PDF (RELEASE_NOTES_URL).
RELEASE_NOTES_DATE = "November 16, 2026"
RELEASE_NOTES_RPI_QUOTE = (
    "as reported in the Fiscal Year 2025 DoW Real Property Inventory"
)
JOINT_BASE_QUOTE = (
    "If a site is part of a Joint Base as established under the 2005 Base "
    "Realignment and Closure process, it is attributed with the name of the "
    "Joint Base."
)
FIRRMA_QUOTE = (
    "The yes or no indicator of whether or not a DoW site is listed in the "
    "FIRRMA Act Parts 1 or 2."
)
CUI_QUOTE = (
    "The yes or no indicator of whether or not the feature contains "
    "Controlled Unclassified Information (CUI)"
)
NOT_INCLUDED_QUOTE = (
    "Some sites were not included due to national security concerns, "
    "because geospatial data were not available, or it is a leased site."
)
GUARD_RESERVE_QUOTE = (
    "Many National Guard and Reserve sites are not included due to their "
    "small size or other criteria."
)
SCALE_QUOTE = (
    "While every attempt has been made to provide the best available data "
    "quality, this data set is intended for use at mapping scales between "
    "1:50,000 and 1:3,000,000. For this reason, boundaries in this data set "
    "may not perfectly align with DoW site boundaries depicted in other "
    "federal data sources."
)

# Quote from the dataset proposal (ISSUE_URL).
RENAME_QUOTE = (
    "The 2025 Army renames (e.g. Fort Cavazos back to Fort Hood) may lag in "
    "the source."
)

# Quotes from the service JSON. `build()` stops if the live JSON does not
# contain each one.
SERVICE_COVERAGE_QUOTE = (
    "Publicly releasable locations of DoD Sites in the 50 states, Puerto "
    "Rico, and Guam available through data.gov."
)
BOUNDARY_LAYER_QUOTE = (
    "This geospatial dataset contains the authoritative boundaries of "
    "Department of Defense sites, commonly referred to as installations, "
    "ranges, training areas, bases, forts, camps, armories, centers, etc."
)
NOT_COMPLETE_QUOTE = (
    "This list does not necessarily represent a comprehensive collection of "
    "all Department of Defense facilities, and only those reported in the "
    "2015 Base Structure Report (BSR) were considered for inclusion."
)
POINT_PLACEMENT_QUOTE = (
    "Points are placed either at or near the center of each site and do not "
    "reflect any particular landmark."
)
PLANNING_QUOTE = (
    "The point and boundary location datasets are intended for planning "
    "purposes only, and do not represent the legal or surveyed land parcel "
    "boundaries."
)
SERVICE_QUOTES = {
    f"{SERVICE_URL}?f=json": (SERVICE_COVERAGE_QUOTE,),
    f"{POINTS_LAYER_URL}?f=json": (
        NOT_COMPLETE_QUOTE, POINT_PLACEMENT_QUOTE, PLANNING_QUOTE,
    ),
    f"{BOUNDARY_LAYER_URL}?f=json": (
        BOUNDARY_LAYER_QUOTE, NOT_COMPLETE_QUOTE, PLANNING_QUOTE,
    ),
}

# The source columns that the published files use.
USED_COLUMNS = (
    "OBJECTID", "SITENAME", "FEATURENAME", "SITEREPORTINGCOMPONENT",
    "SITEOPERATIONALSTATUS", "ISJOINTBASE", "ISFIRRMASITE", "ISCUI",
    "STATENAMECODE", "COUNTRYNAME",
)

# The `area_km2` quantiles that class the "Large ranges" style.
AREA_QUANTILES = (0.5, 0.8, 0.93, 0.98)

# The TIGER county file that the county recipe in AGENTS.md reads.
TIGER_COUNTY_VINTAGE = 2026
TIGER_COUNTY_COLLECTION_URL = (
    "https://parquetry.geomermaids.com/census/catalog/"
    "tiger-2026-substategeo/county/collection.json"
)
TIGER_COUNTY_URL = (
    "https://parquetry.geomermaids.com/census/tiger/2026/substategeo/"
    "county.parquet"
)

USER_AGENT = (
    "portolan-mirrors-us-federal-data "
    "(+https://github.com/portolan-mirrors/us-federal-data)"
)

STAGE = STAGING / "mirta"
INSTALL_DIR = stac_lib.CATALOG / SUB_CATALOG / INSTALLATIONS_ID
RANGES_DIR = stac_lib.CATALOG / SUB_CATALOG / RANGES_ID

# WGS 84 / NSIDC EASE-Grid 2.0 Global. It is a global equal-area
# projection. The builder uses it only to compute `area_km2`.
AREA_CRS = "EPSG:6933"

BOOL_MAP = {"yes": True, "no": False, "tbd": None}

# The colors of the MIRTA styles are olive, khaki and sage. A person
# chose them. The keys are the SITEREPORTINGCOMPONENT codes of the
# layer 0 domain. The codes are case-sensitive.
COMPONENT_COLORS = [
    ("usa", "#6b6b2a"),
    ("usn", "#5f7a52"),
    ("usaf", "#8a8c3f"),
    ("usmc", "#4a5d3a"),
    ("armyNationalGuard", "#c3b091"),
    ("airNationalGuard", "#d8c28a"),
    ("usar", "#9c8f5e"),
    ("afr", "#b7a97a"),
    ("usmcr", "#7d8f6a"),
    ("usnr", "#8fae7f"),
    ("whs", "#777a6e"),
    ("other", "#a89f85"),
]
COMPONENT_FALLBACK = "#a89f85"

# The SITEOPERATIONALSTATUS codes of the layer 0 domain, and the code
# "excs", which the data has and the domain does not.
STATUS_COLORS = [
    ("act", "#6b7f3a"),
    ("semi", "#a9a05a"),
    ("care", "#c9bd8f"),
    ("excs", "#b06a3a"),
    ("envh", "#9c6b3a"),
    ("tba", "#7a8f8a"),
    ("disp", "#8a7f6a"),
    ("clsd", "#5a5a52"),
]
STATUS_FALLBACK = "#9a9a90"


def _status_pairs(present_codes) -> list:
    """Return the STATUS_COLORS pairs for the codes that the data has.

    A legend lists each label of a `match` expression. A label for a
    code with no row shows a class that the map does not paint.
    """
    present = set(present_codes)
    return [(code, color) for code, color in STATUS_COLORS if code in present]


# --- Fetching ---------------------------------------------------------
def _fetch(url: str) -> bytes:
    """GET `url` with certificate checks.

    The certificate chain of acq.osd.mil passes the check of curl and
    fails the check of the Python `certifi` bundle. On that failure
    only, the function uses curl. curl also checks the certificate.
    """
    req = Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urlopen(req, timeout=120) as resp:  # noqa: S310 - fixed https URLs
            return resp.read()
    except URLError as exc:
        if not isinstance(exc.reason, ssl.SSLCertVerificationError):
            raise
        proc = subprocess.run(
            ["curl", "-sS", "-L", "--max-time", "120",
             "-A", USER_AGENT, url],
            capture_output=True, check=True,
        )
        return proc.stdout


def _fetch_json(url: str) -> dict:
    return json.loads(_fetch(url).decode("utf-8"))


def _plain_text(value: str) -> str:
    """Remove the HTML tags and the extra white space from `value`."""
    text = html.unescape(re.sub(r"<[^>]+>", " ", value))
    return re.sub(r"\s+", " ", text).strip()


def program_page_year() -> str:
    """Return the year in the dataset title on the DISDI program page.

    The page titles the dataset "Geospatial Information for U.S. Military
    Installations, Ranges, and Training Areas (YYYY)". The page does not
    say that the year is a fiscal year.
    """
    page = _fetch(DISDI_PAGE_URL).decode("utf-8", errors="replace")
    match = re.search(
        r"Geospatial Information for U\.S\. Military Installations, "
        r"Ranges, and Training Areas\s*\((\d{4})\)",
        page,
    )
    if not match:
        raise SystemExit(
            f"could not find the MIRTA title year on {DISDI_PAGE_URL}"
        )
    return match.group(1)


def check_service_quotes() -> None:
    """Stop if the service JSON does not contain a quote that the docs use."""
    for url, quotes in SERVICE_QUOTES.items():
        doc = _fetch_json(url)
        text = " ".join(
            _plain_text(doc.get(key) or "")
            for key in ("serviceDescription", "description")
        )
        for quote in quotes:
            if quote not in text:
                raise SystemExit(
                    f"{url} does not contain the quote {quote!r}. "
                    "Update the quote in tools/build_mirta.py."
                )


def layer_domains(layer_url: str) -> dict[str, dict[str, str]]:
    """Return ``{field_name: {code: label}}`` for each coded-value
    domain that `layer_url` publishes."""
    doc = _fetch_json(f"{layer_url}?f=json")
    out: dict[str, dict[str, str]] = {}
    for field in doc["fields"]:
        domain = field.get("domain")
        if domain and domain.get("codedValues"):
            out[field["name"]] = {
                c["code"]: c["name"] for c in domain["codedValues"]
            }
    return out


def source_modified(layer_url: str) -> int:
    """Return ``editingInfo.dataLastEditDate`` of one layer (epoch ms).

    The service root JSON has no ``editingInfo``. Each layer has its own,
    and the two layers have different dates.
    """
    doc = _fetch_json(f"{layer_url}?f=json")
    return doc.get("editingInfo", {}).get("dataLastEditDate") or 0


def _iso_from_epoch_ms(value: int) -> str:
    """Return `value` (epoch milliseconds) as an ISO 8601 UTC timestamp
    with a precision of one second."""
    return (
        dt.datetime.fromtimestamp(value / 1000, tz=dt.timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def fetch_layer_features(layer_url: str, page_size: int = 1000) -> list:
    """Return each feature of `layer_url` as a GeoJSON feature dict.

    The function reads the layer in pages, so a layer with more rows
    than one page is read in full.
    """
    features: list = []
    offset = 0
    while True:
        url = (
            f"{layer_url}/query?where=1%3D1&outFields=*&outSR=4326"
            f"&f=geojson&resultRecordCount={page_size}&resultOffset={offset}"
        )
        batch = _fetch_json(url).get("features", [])
        features.extend(batch)
        if len(batch) < page_size:
            break
        offset += page_size
    return features


# --- probe --------------------------------------------------------------
def probe() -> bool:
    """Return True when a layer has a new last edit date.

    The function compares ``editingInfo.dataLastEditDate`` of each layer
    with ``mirta:source_modified`` in the collection.json of the matching
    collection. A collection with no collection.json is due.
    """
    due = False
    for layer_url, coll_dir in (
        (POINTS_LAYER_URL, INSTALL_DIR), (BOUNDARY_LAYER_URL, RANGES_DIR),
    ):
        live = _iso_from_epoch_ms(source_modified(layer_url))
        coll_path = coll_dir / "collection.json"
        if not coll_path.is_file():
            log("mirta", f"{coll_dir.name}: no collection.json; due "
                f"(live source edit {live})")
            due = True
            continue
        recorded = json.loads(coll_path.read_text()).get(
            "mirta:source_modified"
        )
        layer_due = recorded != live
        log("mirta", f"{coll_dir.name}: live source edit {live}; recorded "
            f"{recorded}; due={layer_due}")
        due = due or layer_due
    return due


# --- Normalization --------------------------------------------------------
def _normalize(gdf, component_domain: dict, status_domain: dict):
    """Convert one raw layer to the schema that both collections share.

    The function does not change the case of SITEREPORTINGCOMPONENT,
    because the domain codes are case-sensitive (`armyNationalGuard`).
    It converts SITEOPERATIONALSTATUS and the three flag columns to
    lower case, because the point layer mixes the case of those values.
    It converts STATENAMECODE to upper case. It does not change a
    geometry.
    """
    df = gdf.copy()
    df["SITEREPORTINGCOMPONENT"] = df["SITEREPORTINGCOMPONENT"].astype(str).str.strip()
    df["SITEOPERATIONALSTATUS"] = (
        df["SITEOPERATIONALSTATUS"].astype(str).str.strip().str.lower()
    )
    for col in ("ISJOINTBASE", "ISFIRRMASITE", "ISCUI"):
        df[col] = df[col].astype(str).str.strip().str.lower()

    df["component_code"] = df["SITEREPORTINGCOMPONENT"]
    df["component"] = df["component_code"].map(component_domain)
    df["operational_status_code"] = df["SITEOPERATIONALSTATUS"]
    df["operational_status"] = df["operational_status_code"].map(status_domain)
    df["is_joint_base"] = df["ISJOINTBASE"].map(BOOL_MAP)
    df["is_firrma_site"] = df["ISFIRRMASITE"].map(BOOL_MAP)
    df["is_cui"] = df["ISCUI"].map(BOOL_MAP)
    df["state"] = df["STATENAMECODE"].astype(str).str.strip().str.upper()
    df["country"] = df["COUNTRYNAME"].astype(str).str.strip()
    df["site_name"] = df["SITENAME"].astype(str).str.strip()
    df["feature_name"] = df["FEATURENAME"].astype(str).str.strip()
    df["source_object_id"] = pd.array(df["OBJECTID"], dtype="Int64")

    keep = [
        "source_object_id", "site_name", "feature_name", "component_code",
        "component", "operational_status_code", "operational_status",
        "is_joint_base", "is_firrma_site", "is_cui", "state", "country",
        "geometry",
    ]
    return df[keep]


def tiger_catalog_url() -> str:
    return tiger_lib.tiger_base_url().rstrip("/") + "/catalog.json"


# --- Styles ---------------------------------------------------------------
def _style_docs_installations(pmtiles_name: str, status_codes) -> dict:
    match = styles_lib.match
    circle = styles_lib.circle_layer
    source_id = "mirta"
    layer = "installations"
    portolan_collection = f"{SUB_CATALOG}/{INSTALLATIONS_ID}"
    attribution = "DoD DISDI MIRTA (public domain)"

    component_color = match(
        "component_code", COMPONENT_COLORS, fallback=COMPONENT_FALLBACK,
    )
    status_color = match(
        "operational_status_code", _status_pairs(status_codes),
        fallback=STATUS_FALLBACK,
    )

    component = styles_lib.style_doc(
        pmtiles_name, "Component", [
            circle("installations", source_id, layer, color=component_color, radius=4),
        ], attribution, source_id=source_id, portolan_collection=portolan_collection,
    )

    joint_base = styles_lib.style_doc(
        pmtiles_name, "Joint bases", [
            circle(
                "other-sites", source_id, layer, color="#c3b091", radius=2.5,
                filter_=["!=", ["get", "is_joint_base"], True],
            ),
            circle(
                "joint-bases", source_id, layer, color="#6b6b2a", radius=7,
                filter_=["==", ["get", "is_joint_base"], True],
            ),
        ], attribution, source_id=source_id, portolan_collection=portolan_collection,
    )

    status = styles_lib.style_doc(
        pmtiles_name, "Operational status", [
            circle("installations-status", source_id, layer, color=status_color, radius=4),
        ], attribution, source_id=source_id, portolan_collection=portolan_collection,
    )

    density = styles_lib.style_doc(
        pmtiles_name, "Density", [
            {
                "id": "installations-heat",
                "type": "heatmap",
                "source": source_id,
                "source-layer": layer,
                "maxzoom": 9,
                "paint": {
                    "heatmap-weight": 1,
                    "heatmap-intensity": [
                        "interpolate", ["linear"], ["zoom"], 0, 1, 9, 3,
                    ],
                    "heatmap-color": [
                        "interpolate", ["linear"], ["heatmap-density"],
                        0, "rgba(0,0,0,0)",
                        0.2, "#dedfc4",
                        0.4, "#c3b091",
                        0.6, "#8a8c3f",
                        0.8, "#6b6b2a",
                        1, "#3f3f14",
                    ],
                    "heatmap-radius": [
                        "interpolate", ["linear"], ["zoom"], 0, 4, 9, 20,
                    ],
                    "heatmap-opacity": 0.85,
                },
            },
            {**circle("installations-points", source_id, layer, color="#6b6b2a", radius=3),
             "minzoom": 7},
        ], attribution, source_id=source_id, portolan_collection=portolan_collection,
    )

    return {
        "component.json": component,
        "joint-bases.json": joint_base,
        "status.json": status,
        "density.json": density,
    }


def _style_docs_ranges(pmtiles_name: str, area_edges: list, status_codes) -> dict:
    match, step = styles_lib.match, styles_lib.step
    fill = styles_lib.fill_layer
    circle = styles_lib.circle_layer
    source_id = "mirta"
    layer = "ranges"
    portolan_collection = f"{SUB_CATALOG}/{RANGES_ID}"
    attribution = "DoD DISDI MIRTA (public domain)"

    component_color = match(
        "component_code", COMPONENT_COLORS, fallback=COMPONENT_FALLBACK,
    )
    component = styles_lib.style_doc(
        pmtiles_name, "Component", [
            fill("ranges-component", source_id, layer, color=component_color),
            circle("ranges-component-pt", source_id, layer, color=component_color,
                   radius=4, collapsed=True),
        ], attribution, source_id=source_id, portolan_collection=portolan_collection,
    )

    area_color = step("area_km2", area_edges[0][1], area_edges[1:])
    large = styles_lib.style_doc(
        pmtiles_name, "Large ranges", [
            fill("ranges-area", source_id, layer, color=area_color),
            circle("ranges-area-pt", source_id, layer, color=area_color,
                   radius=4, collapsed=True),
        ], attribution, source_id=source_id, portolan_collection=portolan_collection,
    )

    status_color = match(
        "operational_status_code", _status_pairs(status_codes),
        fallback=STATUS_FALLBACK,
    )
    status = styles_lib.style_doc(
        pmtiles_name, "Status", [
            fill("ranges-status", source_id, layer, color=status_color),
            circle("ranges-status-pt", source_id, layer, color=status_color,
                   radius=4, collapsed=True),
        ], attribution, source_id=source_id, portolan_collection=portolan_collection,
    )

    return {
        "component.json": component,
        "large-ranges.json": large,
        "status.json": status,
    }


# --- Measured facts --------------------------------------------------------
def _dropped_column_values(raw) -> dict:
    """Count the rows of one raw layer that have a value in each column
    that the builder drops.

    NULL, blank text and the text "na" are not values. The docs use the
    counts to say what the builder drops.
    """
    out = {}
    for col in raw.columns:
        if col in USED_COLUMNS or col == "geometry":
            continue
        text = raw[col].astype("string").str.strip()
        has_value = text.notna() & (text != "") & (text.str.lower() != "na")
        out[col] = int(has_value.sum())
    return out


def _measure(data_path, collection_id: str) -> dict:
    """Measure the facts that the docs state about one GeoParquet file."""
    import duckdb

    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    con.execute(f"CREATE VIEW t AS SELECT * FROM read_parquet('{data_path}')")

    def one(sql: str):
        return con.execute(sql).fetchone()[0]

    def rows(sql: str) -> list:
        return con.execute(sql).fetchall()

    s = {
        "row_count": one("SELECT count(*) FROM t"),
        "component_counts": rows(
            "SELECT component, component_code, count(*) c FROM t "
            "GROUP BY 1, 2 ORDER BY c DESC, 2"
        ),
        "mixed_case_codes": [r[0] for r in rows(
            "SELECT DISTINCT component_code FROM t "
            "WHERE component_code != lower(component_code) ORDER BY 1"
        )],
        "status_counts": rows(
            "SELECT operational_status_code, operational_status, count(*) c "
            "FROM t GROUP BY 1, 2 ORDER BY c DESC, 1"
        ),
        "joint_count": one("SELECT count(*) FROM t WHERE is_joint_base"),
        "firrma_count": one("SELECT count(*) FROM t WHERE is_firrma_site"),
        "cui_count": one("SELECT count(*) FROM t WHERE is_cui"),
        "flag_nulls": one(
            "SELECT count(*) FROM t WHERE is_joint_base IS NULL "
            "OR is_firrma_site IS NULL OR is_cui IS NULL"
        ),
        "feature_same": one(
            "SELECT count(*) FROM t WHERE feature_name = site_name"
        ),
        "countries": rows(
            "SELECT country, count(*) c FROM t GROUP BY 1 ORDER BY c DESC, 1"
        ),
        "n_states": one("SELECT count(DISTINCT state) FROM t"),
        "bbox": con.execute(
            "SELECT min(bbox.xmin), min(bbox.ymin), max(bbox.xmax), "
            "max(bbox.ymax) FROM t"
        ).fetchone(),
    }
    s["undecoded"] = [
        (code, n) for code, label, n in s["status_counts"] if label is None
    ]
    if collection_id == INSTALLATIONS_ID:
        s["county_matched"] = one(
            "SELECT count(*) FROM t WHERE county_geoid IS NOT NULL"
        )
        s["state_geoid_differs"] = one(
            "SELECT count(*) FROM t "
            "WHERE state_geoid IS DISTINCT FROM county_geoid[1:2]"
        )
        s["state_counts"] = rows(
            "SELECT state, count(*) c FROM t GROUP BY 1 ORDER BY c DESC, 1 "
            "LIMIT 5"
        )
        s["n_cavazos"] = one(
            "SELECT count(*) FROM t WHERE lower(site_name) = 'fort cavazos'"
        )
        s["n_hood"] = one(
            "SELECT count(*) FROM t WHERE lower(site_name) = 'fort hood'"
        )
    else:
        s["area_stats"] = con.execute(
            "SELECT min(area_km2), median(area_km2), max(area_km2) FROM t"
        ).fetchone()
        s["top_ranges"] = rows(
            "SELECT site_name, round(area_km2) FROM t "
            "ORDER BY area_km2 DESC LIMIT 5"
        )
        s["multi_row_names"] = [r[0] for r in rows(
            "SELECT min(site_name) FROM t GROUP BY lower(site_name) "
            "HAVING count(*) > 1 ORDER BY 1"
        )]
        # Rows that are equal in each column but source_object_id.
        s["duplicate_names"] = [r[0] for r in rows(
            "SELECT site_name FROM t GROUP BY site_name, feature_name, "
            "component_code, operational_status_code, is_joint_base, "
            "is_firrma_site, is_cui, area_km2, state, country, "
            "ST_AsWKB(geometry) HAVING count(*) > 1 ORDER BY 1"
        )]
    con.close()
    return s


def _measure_join(pts_path, poly_path) -> dict:
    """Measure the join between the point file and the boundary file.

    The two layers share no ID. This function counts the equal site names
    and the point-in-polygon matches, each from the two GeoParquet files.
    """
    import duckdb

    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    con.execute(f"CREATE VIEW p AS SELECT * FROM read_parquet('{pts_path}')")
    con.execute(f"CREATE VIEW b AS SELECT * FROM read_parquet('{poly_path}')")
    con.execute(
        "CREATE VIEW pn AS SELECT lower(site_name) AS k, min(site_name) AS "
        "site_name, min(component) AS component FROM p GROUP BY 1"
    )
    con.execute(
        "CREATE VIEW bn AS SELECT lower(site_name) AS k, min(site_name) AS "
        "site_name, min(component) AS component FROM b GROUP BY 1"
    )

    def one(sql: str):
        return con.execute(sql).fetchone()[0]

    pairs, points, same_name = con.execute(
        "SELECT count(*), count(DISTINCT p.source_object_id), "
        "count(*) FILTER (WHERE lower(p.site_name) = lower(b.site_name)) "
        "FROM p JOIN b ON ST_Within(p.geometry, b.geometry)"
    ).fetchone()
    oid_pairs, oid_same_name = con.execute(
        "SELECT count(*), "
        "count(*) FILTER (WHERE lower(p.site_name) = lower(b.site_name)) "
        "FROM p JOIN b ON p.source_object_id = b.source_object_id"
    ).fetchone()
    report = {
        "pts_rows": one("SELECT count(*) FROM p"),
        "poly_rows": one("SELECT count(*) FROM b"),
        "pts_names": one("SELECT count(*) FROM pn"),
        "poly_names": one("SELECT count(*) FROM bn"),
        "name_match": one("SELECT count(*) FROM pn JOIN bn USING (k)"),
        "pts_only": one("SELECT count(*) FROM pn ANTI JOIN bn USING (k)"),
        "pts_only_examples": [r[0] for r in con.execute(
            "SELECT pn.site_name FROM pn ANTI JOIN bn USING (k) "
            "ORDER BY 1 LIMIT 5"
        ).fetchall()],
        "poly_only": one("SELECT count(*) FROM bn ANTI JOIN pn USING (k)"),
        "poly_only_by_component": con.execute(
            "SELECT bn.component, count(*) c FROM bn ANTI JOIN pn USING (k) "
            "GROUP BY 1 ORDER BY c DESC, 1"
        ).fetchall(),
        "spatial_pairs": pairs,
        "spatial_points": points,
        "spatial_same_name": same_name,
        "oid_pairs": oid_pairs,
        "oid_same_name": oid_same_name,
    }
    con.close()
    return report


def _stamps(collection_id: str) -> dict:
    """Return the ``mirta:`` fields of one committed collection.json."""
    coll_dir = stac_lib.CATALOG / SUB_CATALOG / collection_id
    coll = json.loads((coll_dir / "collection.json").read_text())
    return {k: v for k, v in coll.items() if k.startswith("mirta:")}


# --- docs-only ------------------------------------------------------------
def docs() -> None:
    """Write the docs of both collections again from the published files.

    This path makes no network call and changes no data file. It writes
    README.md and AGENTS.md, the generated text in collection.json and
    the description in each style file. It keeps ``updated``, the bbox
    and the ``mirta:`` fields of collection.json. It sets the start of
    the temporal extent to ``mirta:source_modified``, as ``build()`` does.

    Run: python3 tools/build_mirta.py --docs-only
    """
    pts_path = INSTALL_DIR / f"{INSTALLATIONS_ID}.parquet"
    poly_path = RANGES_DIR / f"{RANGES_ID}.parquet"
    stats = {
        INSTALLATIONS_ID: _measure(pts_path, INSTALLATIONS_ID),
        RANGES_ID: _measure(poly_path, RANGES_ID),
    }
    stamps = {cid: _stamps(cid) for cid in stats}
    for cid, coll_dir in ((INSTALLATIONS_ID, INSTALL_DIR), (RANGES_ID, RANGES_DIR)):
        fields = _tile_fields(coll_dir / f"{cid}.pmtiles")
        _refresh_collection_text(
            cid, _collection_text(cid, stats[cid], stamps[cid], fields),
        )
    _write_docs(stats, stamps, _measure_join(pts_path, poly_path))
    log("mirta", "docs regenerated (docs-only; no network, no rebuild)")


def _tile_fields(pmtiles_path) -> list:
    """Return the attribute names of the one vector layer in a PMTiles file."""
    layers = tiles_lib.pmtiles_layers(pmtiles_path)
    return next(iter(layers.values()))


def _refresh_collection_text(collection_id: str, text: dict) -> None:
    """Write the generated text of one collection.json again.

    ``text`` is the result of ``_collection_text``. The function also
    reads metadata.yaml again for the providers, the attribution and the
    authored links. It does not change ``updated``, the bbox, the row
    count or a ``mirta:`` field. It changes no data file.
    """
    meta = meta_lib.load_metadata(SUB_CATALOG, collection_id)
    cpath = stac_lib.coll_path(SUB_CATALOG, collection_id)
    path = stac_lib.CATALOG / cpath / "collection.json"
    coll = json.loads(path.read_text())

    coll["title"] = text["title"]
    coll["description"] = text["description"]
    coll["license"] = meta["license"]
    coll["keywords"] = text["keywords"]
    coll["providers"] = [*meta["providers"], HOST_PROVIDER]
    coll["attribution"] = meta["attribution"]
    coll["table:columns"] = text["columns"]
    coll["extent"]["temporal"]["interval"] = [
        [coll["mirta:source_modified"], None]
    ]

    assets = coll["assets"]
    assets["data"]["title"] = text["data_title"]
    assets["data"]["description"] = text["data_description"]
    assets["pmtiles"]["title"] = text["pmtiles_title"]
    assets["pmtiles"]["description"] = text["pmtiles_description"]
    assets["thumbnail"]["description"] = text["thumbnail_description"]
    # style_asset also writes the description into the style file, so
    # the size and the checksum of each style asset can change.
    for style in text["styles"]:
        key = "style-" + style["file"].removesuffix(".json")
        assets[key] = styles_lib.style_asset(
            path.parent, style["file"], style["title"], style["default"],
            style["description"],
        )

    # The link order is the order that lib.stac.write_collection writes.
    _, source_links = stac_lib.source_asset_links(meta)
    authored = [*source_links, *meta.get("links", [])]
    generated_rels = {
        "via", "license", "pmtiles", *stac_lib.NAV_CONTRACT_RELS,
    }
    authored_keys = {(link["rel"], link["href"]) for link in authored}
    structural = [
        link for link in coll["links"]
        if link.get("rel") in ("root", "parent", "describedby", "agents")
    ]
    pmtiles_links = [
        {**link, "title": text["pmtiles_title"]}
        for link in coll["links"] if link.get("rel") == "pmtiles"
    ]
    other = [
        link for link in coll["links"]
        if link not in structural
        and link.get("rel") not in generated_rels
        and (link.get("rel"), link.get("href")) not in authored_keys
        and link.get("rel") != "related"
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
        *other,
    ]
    path.write_text(json.dumps(coll, indent=2, ensure_ascii=False) + "\n")


def _write_docs(stats: dict, stamps: dict, join_report: dict) -> None:
    """Write README.md and AGENTS.md for both collections."""
    readme_lib.write_readme(
        SUB_CATALOG, INSTALLATIONS_ID,
        _readme_body_installations(
            stats[INSTALLATIONS_ID], stamps[INSTALLATIONS_ID],
        ),
    )
    readme_lib.write_readme(
        SUB_CATALOG, RANGES_ID,
        _readme_body_ranges(stats[RANGES_ID], stamps[RANGES_ID]),
    )
    (INSTALL_DIR / "AGENTS.md").write_text(_agents_md_installations(
        stats[INSTALLATIONS_ID], stamps[INSTALLATIONS_ID], join_report,
        _tile_fields(INSTALL_DIR / f"{INSTALLATIONS_ID}.pmtiles"),
    ))
    (RANGES_DIR / "AGENTS.md").write_text(_agents_md_ranges(
        stats[RANGES_ID], stamps[RANGES_ID],
        _tile_fields(RANGES_DIR / f"{RANGES_ID}.pmtiles"),
    ))


# --- build ----------------------------------------------------------------
def build() -> None:
    import geopandas as gpd
    import shutil

    log("mirta", "fetching MIRTA point and boundary layers")
    check_service_quotes()
    pts_modified = _iso_from_epoch_ms(source_modified(POINTS_LAYER_URL))
    poly_modified = _iso_from_epoch_ms(source_modified(BOUNDARY_LAYER_URL))
    page_year = program_page_year()
    log("mirta", f"program page year {page_year}; point layer last edit "
        f"{pts_modified}; boundary layer last edit {poly_modified}")

    domains = layer_domains(POINTS_LAYER_URL)
    component_domain = domains.get("SITEREPORTINGCOMPONENT", {})
    status_domain = domains.get("SITEOPERATIONALSTATUS", {})

    pts_raw = gpd.GeoDataFrame.from_features(
        fetch_layer_features(POINTS_LAYER_URL), crs="EPSG:4326",
    )
    poly_raw = gpd.GeoDataFrame.from_features(
        fetch_layer_features(BOUNDARY_LAYER_URL), crs="EPSG:4326",
    )
    log("mirta", f"{len(pts_raw)} point rows, {len(poly_raw)} boundary rows")

    pts = _normalize(pts_raw, component_domain, status_domain)
    poly = _normalize(poly_raw, component_domain, status_domain)

    # The county join is for points only. A boundary can intersect more
    # than one county, so mirta_ranges has no county_geoid.
    pts, county_report = tiger_lib.spatial_join(pts, level="county")
    log("mirta", f"county spatial join: {county_report}")
    pts = pts[[
        "source_object_id", "site_name", "feature_name", "component_code",
        "component", "operational_status_code", "operational_status",
        "is_joint_base", "is_firrma_site", "is_cui", "state", "country",
        "county_geoid", "state_geoid", "geometry",
    ]]

    invalid = ~poly.geometry.is_valid
    n_repaired = int(invalid.sum())
    poly.loc[invalid, "geometry"] = poly.loc[invalid, "geometry"].buffer(0)
    log("mirta", f"{n_repaired} boundary polygon(s) repaired (zero-width buffer)")

    area_gdf = poly.to_crs(AREA_CRS)
    poly = poly.copy()
    poly["area_km2"] = area_gdf.geometry.area.values / 1e6
    poly = poly[[
        "source_object_id", "site_name", "feature_name", "component_code",
        "component", "operational_status_code", "operational_status",
        "is_joint_base", "is_firrma_site", "is_cui", "area_km2", "state",
        "country", "geometry",
    ]]

    STAGE.mkdir(parents=True, exist_ok=True)
    INSTALL_DIR.mkdir(parents=True, exist_ok=True)
    RANGES_DIR.mkdir(parents=True, exist_ok=True)

    pts_unsorted = STAGE / "installations_unsorted.parquet"
    pts.to_parquet(pts_unsorted)
    pts_final = STAGE / f"{INSTALLATIONS_ID}.parquet"
    log(INSTALLATIONS_ID, f"gpio check: {tiles_lib.gpio_sort(pts_unsorted, pts_final)}")

    poly_unsorted = STAGE / "ranges_unsorted.parquet"
    poly.to_parquet(poly_unsorted)
    poly_final = STAGE / f"{RANGES_ID}.parquet"
    log(RANGES_ID, f"gpio check: {tiles_lib.gpio_sort(poly_unsorted, poly_final)}")

    stats = {
        INSTALLATIONS_ID: _measure(pts_final, INSTALLATIONS_ID),
        RANGES_ID: _measure(poly_final, RANGES_ID),
    }
    extracted = now_iso()
    stamps = {
        INSTALLATIONS_ID: {
            "mirta:program_page_year": page_year,
            "mirta:source_modified": pts_modified,
            "mirta:extracted": extracted,
            "mirta:dropped_column_values": _dropped_column_values(pts_raw),
            "mirta:county_spatial_join": county_report,
        },
        RANGES_ID: {
            "mirta:program_page_year": page_year,
            "mirta:source_modified": poly_modified,
            "mirta:extracted": extracted,
            "mirta:dropped_column_values": _dropped_column_values(poly_raw),
            "mirta:repaired_geometries": n_repaired,
        },
    }

    # --- installations (points) ---
    pts_pmtiles = INSTALL_DIR / f"{INSTALLATIONS_ID}.pmtiles"
    pts_tile_stats = tiles_lib.tylertoo(
        pts_final, pts_pmtiles, layer="installations",
        name=INSTALLATIONS_TITLE,
        description=(
            "DoD site point locations from MIRTA, by component, "
            "operational status and joint-base flag"
        ),
        attribution="DoD DISDI MIRTA (public domain)",
        include=[
            "site_name", "component_code", "component",
            "operational_status_code", "operational_status",
            "is_joint_base", "is_firrma_site", "state", "county_geoid",
        ],
    )
    log(INSTALLATIONS_ID, f"tylertoo: {pts_tile_stats}")
    install_status_codes = [
        r[0] for r in stats[INSTALLATIONS_ID]["status_counts"]
    ]
    styles_lib.write_style_files(
        INSTALL_DIR,
        _style_docs_installations(pts_pmtiles.name, install_status_codes),
    )
    thumb_lib.render_thumbnail(
        INSTALL_DIR / "styles" / "component.json", pts_final,
        INSTALL_DIR / "thumbnail.png",
    )
    shutil.copy2(pts_final, INSTALL_DIR / pts_final.name)
    stac_lib.write_collection(
        sub_catalog=SUB_CATALOG,
        collection_id=INSTALLATIONS_ID,
        bbox=list(stats[INSTALLATIONS_ID]["bbox"]),
        temporal=(pts_modified, None),
        row_count=stats[INSTALLATIONS_ID]["row_count"],
        data_path=INSTALL_DIR / pts_final.name,
        pmtiles_path=pts_pmtiles,
        extra_fields=stamps[INSTALLATIONS_ID],
        **_collection_text(
            INSTALLATIONS_ID, stats[INSTALLATIONS_ID],
            stamps[INSTALLATIONS_ID], _tile_fields(pts_pmtiles),
        ),
    )

    # --- ranges (boundaries) ---
    area_breaks = _area_breaks(poly_final)
    area_colors = ["#ded6b8", "#c3b091", "#9c8f5e", "#6b6b2a", "#3f3f14"]
    area_edges = [(None, area_colors[0])] + [
        (round(b, 1), area_colors[i + 1]) for i, b in enumerate(area_breaks)
    ]
    poly_pmtiles = RANGES_DIR / f"{RANGES_ID}.pmtiles"
    poly_tile_stats = tiles_lib.tylertoo(
        poly_final, poly_pmtiles, layer="ranges",
        name=RANGES_TITLE,
        description=(
            "DoD site boundaries from MIRTA, by component, operational "
            "status and area"
        ),
        attribution="DoD DISDI MIRTA (public domain)",
        include=[
            "site_name", "component_code", "component",
            "operational_status_code", "operational_status",
            "is_joint_base", "area_km2", "state",
        ],
    )
    log(RANGES_ID, f"tylertoo: {poly_tile_stats}")
    ranges_status_codes = [r[0] for r in stats[RANGES_ID]["status_counts"]]
    styles_lib.write_style_files(
        RANGES_DIR,
        _style_docs_ranges(poly_pmtiles.name, area_edges, ranges_status_codes),
    )
    thumb_lib.render_thumbnail(
        RANGES_DIR / "styles" / "component.json", poly_final,
        RANGES_DIR / "thumbnail.png",
    )
    shutil.copy2(poly_final, RANGES_DIR / poly_final.name)
    stac_lib.write_collection(
        sub_catalog=SUB_CATALOG,
        collection_id=RANGES_ID,
        bbox=list(stats[RANGES_ID]["bbox"]),
        temporal=(poly_modified, None),
        row_count=stats[RANGES_ID]["row_count"],
        data_path=RANGES_DIR / poly_final.name,
        pmtiles_path=poly_pmtiles,
        extra_fields=stamps[RANGES_ID],
        **_collection_text(
            RANGES_ID, stats[RANGES_ID], stamps[RANGES_ID],
            _tile_fields(poly_pmtiles),
        ),
    )

    _write_docs(stats, stamps, _measure_join(pts_final, poly_final))

    touched = stac_lib.regenerate_links()
    doc_touched = stac_lib.regenerate_catalog_docs()
    log("mirta", f"regenerated child links in {len(touched)} catalog.json "
        f"file(s), collections tables in {len(doc_touched)} README.md "
        "file(s)")
    log("mirta", "build complete")


def _area_breaks(poly_path) -> tuple:
    """Return the ``area_km2`` quantiles that class the area style."""
    import duckdb

    con = duckdb.connect()
    breaks = con.execute(
        "SELECT " + ", ".join(
            f"quantile_cont(area_km2, {q})" for q in AREA_QUANTILES
        ) + f" FROM read_parquet('{poly_path}')"
    ).fetchone()
    con.close()
    return breaks


# --- Text helpers -----------------------------------------------------------
def _data_url(collection_id: str) -> str:
    return (
        "https://data.source.coop/portolan-mirrors/us-federal-data/"
        f"{SUB_CATALOG}/{collection_id}/{collection_id}.parquet"
    )


def _n_of(count: int, total: int) -> str:
    """Return "all N rows" or "X of N rows"."""
    if count == total:
        return f"all {total:,} rows"
    return f"{count:,} of {total:,} rows"


def _code_list(values: list) -> str:
    return ", ".join(f"`{v}`" for v in values)


def _component_rows(component_counts: list) -> str:
    return "\n".join(
        f"| {name or code} | {c:,} |" for name, code, c in component_counts
    )


def _dropped_sentence(dropped: dict, total: int) -> str:
    """Say how many rows have a value in each dropped source column."""
    parts = [f"{col} {n:,}" for col, n in dropped.items()]
    return (
        "The builder drops these source columns. The number after each "
        f"name is the count of rows, of {total:,}, with a value other than "
        f"NULL, blank text or \"na\": {', '.join(parts)}."
    )


# --- Column docs ------------------------------------------------------------
def _shared_descriptions(s: dict) -> dict:
    """Return the descriptions of the columns that both collections have."""
    total = s["row_count"]
    decoded = ", ".join(
        f"'{code}' ({label})" for code, label, _ in s["status_counts"]
        if label is not None
    )
    undecoded = ", ".join(f"'{code}'" for code, _ in s["undecoded"])
    n_undecoded = sum(n for _, n in s["undecoded"])
    countries = ", ".join(f"'{c}' on {n:,} rows" for c, n in s["countries"])
    return {
        "source_object_id": (
            "OBJECTID of the row in its FeatureServer layer. Each layer "
            "has its own OBJECTID values, so this column does not join the "
            "point collection to the boundary collection. See AGENTS.md of "
            "`defense/mirta_installations` for the measured join."
        ),
        "site_name": "Site name (SITENAME in the source).",
        "feature_name": (
            "Feature name (FEATURENAME in the source). Equal to site_name "
            f"on {_n_of(s['feature_same'], total)}."
        ),
        "component_code": (
            "Service reporting component code (SITEREPORTINGCOMPONENT in "
            "the source), in the case that the source gives. The value is "
            "case-sensitive, for example 'armyNationalGuard'."
        ),
        "component": (
            "Derived. component_code decoded with the coded-value domain "
            "that FeatureServer layer 0 (DoD Sites - Point) publishes for "
            "SITEREPORTINGCOMPONENT. Layer 1 publishes no domain, so the "
            "builder uses the layer 0 domain for both layers."
        ),
        "operational_status_code": (
            "Operational status code (SITEOPERATIONALSTATUS in the "
            f"source), in lower case. Codes with a label: {decoded}."
            + (f" Codes with no label: {undecoded}." if undecoded else "")
        ),
        "operational_status": (
            "Derived. operational_status_code decoded with the coded-value "
            "domain that FeatureServer layer 0 (DoD Sites - Point) "
            "publishes for SITEOPERATIONALSTATUS. Layer 1 publishes no "
            f"domain. NULL on {n_undecoded:,} rows, where the domain has "
            "no label for the code."
        ),
        "is_joint_base": (
            "Derived. ISJOINTBASE in the source, a yes/no/tbd code. 'yes' "
            "is true, 'no' is false and 'tbd' is NULL. True on "
            f"{s['joint_count']:,} rows."
        ),
        "is_firrma_site": (
            "Derived. ISFIRRMASITE in the source, a yes/no/tbd code "
            "converted as is_joint_base. The release notes define the "
            f"attribute: \"{FIRRMA_QUOTE}\" True on "
            f"{s['firrma_count']:,} rows."
        ),
        "is_cui": (
            "Derived. ISCUI in the source, a yes/no/tbd code converted as "
            "is_joint_base. The release notes define the attribute: "
            f"\"{CUI_QUOTE}\". True on {s['cui_count']:,} rows."
        ),
        "state": (
            "State or territory postal code (STATENAMECODE in the source, "
            "in upper case)."
        ),
        "country": f"Country code (COUNTRYNAME in the source): {countries}.",
    }


def _table_columns_installations(s: dict, stamps: dict) -> list:
    shared = _shared_descriptions(s)
    vintage = stamps["mirta:county_spatial_join"]["tiger_vintage"]
    cols = [
        {"name": name, "type": t, "description": shared[name]}
        for name, t in [
            ("source_object_id", "int64"), ("site_name", "string"),
            ("feature_name", "string"), ("component_code", "string"),
            ("component", "string"), ("operational_status_code", "string"),
            ("operational_status", "string"), ("is_joint_base", "boolean"),
            ("is_firrma_site", "boolean"), ("is_cui", "boolean"),
            ("state", "string"), ("country", "string"),
        ]
    ]
    cols.append({
        "name": "county_geoid", "type": "string",
        "description": (
            "Derived. Census county GEOID (state FIPS and county FIPS), "
            "from a point-in-polygon join to the us-census-tiger county "
            f"polygons of TIGER {vintage}. NULL for a point outside all "
            "county polygons."
        ),
    })
    cols.append({
        "name": "state_geoid", "type": "string",
        "description": (
            "Derived. The first two characters of county_geoid (state "
            "FIPS). NULL where county_geoid is NULL."
        ),
    })
    cols.append({
        "name": "geometry", "type": "geometry",
        "description": "Point (WKB, OGC:CRS84), as the source gives it.",
    })
    cols.append({
        "name": "bbox", "type": "struct",
        "description": (
            "Derived. GeoParquet 1.1 bounding-box covering column (xmin, "
            "ymin, xmax, ymax). For a point it repeats the coordinates."
        ),
    })
    return cols


def _table_columns_ranges(s: dict) -> list:
    shared = _shared_descriptions(s)
    cols = [
        {"name": name, "type": t, "description": shared[name]}
        for name, t in [
            ("source_object_id", "int64"), ("site_name", "string"),
            ("feature_name", "string"), ("component_code", "string"),
            ("component", "string"), ("operational_status_code", "string"),
            ("operational_status", "string"), ("is_joint_base", "boolean"),
            ("is_firrma_site", "boolean"), ("is_cui", "boolean"),
        ]
    ]
    cols.append({
        "name": "area_km2", "type": "float64",
        "description": (
            "Derived. Polygon area in square kilometers, computed in "
            "EPSG:6933 (WGS 84 / NSIDC EASE-Grid 2.0 Global, an equal-area "
            "projection) after the repair of invalid polygons. The source "
            "columns Shape__Area and Shape__Length are dropped. The layer "
            "gives their units as esriDecimalDegrees."
        ),
    })
    cols += [
        {"name": name, "type": t, "description": shared[name]}
        for name, t in [("state", "string"), ("country", "string")]
    ]
    cols.append({
        "name": "geometry", "type": "geometry",
        "description": (
            "Polygon or MultiPolygon (WKB, OGC:CRS84). The builder repairs "
            "a polygon that is invalid in the source with a zero-width "
            "buffer. `mirta:repaired_geometries` in collection.json holds "
            "the number of repaired polygons."
        ),
    })
    cols.append({
        "name": "bbox", "type": "struct",
        "description": (
            "Derived. GeoParquet 1.1 bounding-box covering column (xmin, "
            "ymin, xmax, ymax)."
        ),
    })
    return cols


# --- collection.json text ---------------------------------------------------
def _collection_text(
    collection_id: str, s: dict, stamps: dict, tile_fields: list,
) -> dict:
    """Return the generated text of one collection.json.

    The keys are argument names of ``lib.stac.write_collection``. The
    build path gives them to that function. The docs path gives them to
    ``_refresh_collection_text``. The two paths write the same text.
    """
    status_codes = _code_list(sorted(r[0] for r in s["status_counts"]))
    fields = ", ".join(tile_fields)
    if collection_id == INSTALLATIONS_ID:
        return {
            "title": INSTALLATIONS_TITLE,
            "description": _description_installations(s),
            "keywords": [
                "defense", "military", "DoD", "MIRTA", "installations",
                "bases", "DISDI", "joint base", "service component",
            ],
            "columns": _table_columns_installations(s, stamps),
            "data_title": f"{INSTALLATIONS_TITLE}, GeoParquet (points)",
            "data_description": (
                "One row for each point in the MIRTA layer \"DoD Sites - "
                "Point\", with service reporting component, operational "
                "status, joint-base flag, FIRRMA flag and county GEOID. "
                "See AGENTS.md for tested queries."
            ),
            "pmtiles_title": (
                f"{INSTALLATIONS_TITLE}, PMTiles (layer: installations)"
            ),
            "pmtiles_description": (
                "Vector tiles of the same points. The layer "
                f"`installations` has {len(tile_fields)} attributes: "
                f"{fields}."
            ),
            "thumbnail_description": (
                "Preview rendered from the default Component style, one "
                "dot for each site, colored by service reporting component."
            ),
            "styles": [
                {"file": "component.json", "title": "Component",
                 "default": True, "description": (
                     "Circles colored by service reporting component "
                     "(`component_code`)."
                 )},
                {"file": "joint-bases.json", "title": "Joint bases",
                 "default": False, "description": (
                     "Sites where `is_joint_base` is true, in dark olive "
                     "and enlarged. All other sites in pale khaki."
                 )},
                {"file": "status.json", "title": "Operational status",
                 "default": False, "description": (
                     "Circles colored by `operational_status_code`: "
                     f"{status_codes}."
                 )},
                {"file": "density.json", "title": "Density",
                 "default": False, "description": (
                     "A heatmap of point density up to zoom 9. Single "
                     "points show from zoom 7."
                 )},
            ],
        }
    quantiles = ", ".join(str(q) for q in AREA_QUANTILES)
    return {
        "title": RANGES_TITLE,
        "description": _description_ranges(s, stamps),
        "keywords": [
            "defense", "military", "DoD", "MIRTA", "installations", "ranges",
            "training areas", "boundaries", "DISDI", "service component",
        ],
        "columns": _table_columns_ranges(s),
        "data_title": f"{RANGES_TITLE}, GeoParquet (polygons)",
        "data_description": (
            "One row for each polygon in the MIRTA layer \"DoD Sites - "
            "Boundary\", with service reporting component, operational "
            "status, joint-base flag and a derived area_km2. See AGENTS.md "
            "for tested queries."
        ),
        "pmtiles_title": f"{RANGES_TITLE}, PMTiles (layer: ranges)",
        "pmtiles_description": (
            "Vector tiles of the same boundaries. The layer `ranges` has "
            f"{len(tile_fields)} attributes: {fields}. A small polygon "
            "collapses to a point at low zoom, so each style pairs its "
            "fill layer with a circle layer."
        ),
        "thumbnail_description": (
            "Preview rendered from the default Component style, polygons "
            "filled by service reporting component."
        ),
        "styles": [
            {"file": "component.json", "title": "Component", "default": True,
             "description": (
                 "Fill colored by service reporting component "
                 "(`component_code`), with a circle layer for polygons "
                 "that collapse to a point."
             )},
            {"file": "large-ranges.json", "title": "Large ranges",
             "default": False, "description": (
                 "Fill by `area_km2` class, from pale khaki for the "
                 "smallest sites to dark olive for the largest. The class "
                 f"breaks are the {quantiles} quantiles of `area_km2`."
             )},
            {"file": "status.json", "title": "Status", "default": False,
             "description": (
                 f"Fill colored by `operational_status_code`: "
                 f"{status_codes}. A circle layer shows polygons that "
                 "collapse to a point."
             )},
        ],
    }


def _description_installations(s: dict) -> str:
    body = (
        "Point locations of Department of Defense (DoD) sites from the "
        "Military Installations, Ranges and Training Areas (MIRTA) "
        "feature service of the [DISDI "
        f"Program]({DISDI_PAGE_URL}): {s['row_count']:,} rows from the "
        "layer \"DoD Sites - Point\", with service reporting component, "
        "operational status, joint-base and FIRRMA flags, and a "
        "`county_geoid` from a spatial join to US Census TIGER counties. "
        "The source says that the list is not a complete collection of "
        "DoD facilities and that the locations are for planning purposes "
        "only. The boundary polygons are in "
        "[`defense/mirta_ranges`](../mirta_ranges/README.md). The two "
        "collections share no ID column, and [AGENTS.md](AGENTS.md) gives "
        "the measured join."
    )
    return meta_lib.render_description(
        meta_lib.load_metadata(SUB_CATALOG, INSTALLATIONS_ID), body,
    )


def _description_ranges(s: dict, stamps: dict) -> str:
    top = ", ".join(
        f"{name} ({area:,.0f} km2)" for name, area in s["top_ranges"][:3]
    )
    body = (
        "Boundary polygons of Department of Defense (DoD) sites from the "
        "Military Installations, Ranges and Training Areas (MIRTA) "
        "feature service of the [DISDI "
        f"Program]({DISDI_PAGE_URL}): {s['row_count']:,} rows from the "
        "layer \"DoD Sites - Boundary\", with service reporting component, "
        "operational status, joint-base flag and a derived `area_km2`. "
        "The id `mirta_ranges` is a path name: the collection holds the "
        "boundary of each site in the layer, not only the ranges. The "
        f"largest boundaries by measured area are {top}. The builder "
        f"repaired {stamps['mirta:repaired_geometries']:,} polygons that "
        "were invalid in the source. The source says that the list is not "
        "a complete collection of DoD facilities and that the boundaries "
        "are for planning purposes only. The point locations are in "
        "[`defense/mirta_installations`](../mirta_installations/README.md), "
        "and its [AGENTS.md](../mirta_installations/AGENTS.md) gives the "
        "measured join between the two collections."
    )
    return meta_lib.render_description(
        meta_lib.load_metadata(SUB_CATALOG, RANGES_ID), body,
    )


# --- README bodies ----------------------------------------------------------
def _readme_body_installations(s: dict, stamps: dict) -> str:
    data_url = _data_url(INSTALLATIONS_ID)
    total = s["row_count"]
    checks = "\n".join([
        readme_lib.claim_check(
            "mirta-installations-row-count",
            f"SELECT count(*) AS n FROM read_parquet('{data_url}') "
            f"HAVING n != {total};",
        ),
        readme_lib.claim_check(
            "mirta-installations-county-matched",
            f"SELECT count(*) AS n FROM read_parquet('{data_url}') WHERE "
            f"county_geoid IS NOT NULL HAVING n != {s['county_matched']};",
        ),
    ])
    flag_check = readme_lib.claim_check(
        "mirta-installations-flag-counts",
        "SELECT count(*) FILTER (WHERE is_joint_base) AS joint, "
        "count(*) FILTER (WHERE is_firrma_site) AS firrma "
        f"FROM read_parquet('{data_url}') "
        f"HAVING joint != {s['joint_count']} OR firrma != {s['firrma_count']};",
    )
    extracted_date = stamps["mirta:extracted"][:10]
    return f"""
Point locations of Department of Defense (DoD) sites from the
[Military Installations, Ranges and Training Areas (MIRTA)]({DISDI_PAGE_URL})
feature service of the DISDI Program: **{total:,} rows**, one for each
point in the layer "DoD Sites - Point". Each row has the service reporting
component, the operational status, a joint-base flag, a FIRRMA flag, and a
`county_geoid` from a spatial join to
[us-census-tiger]({tiger_catalog_url()}) counties. `county_geoid` is not
NULL on {_n_of(s['county_matched'], total)}.
{checks}

The boundary polygons of the sites are in
[`defense/mirta_ranges`](../mirta_ranges/README.md). The two files share no
ID column. The [AGENTS.md](AGENTS.md) guide gives the measured join.

## What a row is

One row for each MIRTA site point. Rows by service reporting component:

| Component | Rows |
|---|---:|
{_component_rows(s['component_counts'])}

The [Schema](#schema) section gives the row count of each flag. The
[release notes]({RELEASE_NOTES_URL}) say this about joint bases:
"{JOINT_BASE_QUOTE}"
{flag_check}

## Release and dates

- The [DISDI program page]({DISDI_PAGE_URL}) titles the dataset
  "Geospatial Information for U.S. Military Installations, Ranges, and
  Training Areas ({stamps['mirta:program_page_year']})".
- The [release notes]({RELEASE_NOTES_URL}) that the page links, read on
  {QUOTES_READ}, have the date "{RELEASE_NOTES_DATE}". They describe
  boundaries "{RELEASE_NOTES_RPI_QUOTE}".
- Layer 0 of the feature service gives {stamps['mirta:source_modified']}
  as its last data edit (`editingInfo.dataLastEditDate`). The builder read
  the layer on {extracted_date}.

These sources do not give one release year for the points, and this
catalog does not assign one. `mirta:source_modified` and `mirta:extracted`
in [collection.json](collection.json) hold the two dates. The temporal
extent of the collection starts at the last data edit.

## Coverage

The measured extent is
[{s['bbox'][0]:.4f}, {s['bbox'][1]:.4f}, {s['bbox'][2]:.4f}, {s['bbox'][3]:.4f}]
(longitude, latitude). `state` has {s['n_states']} values. The
[service metadata]({SERVICE_URL}?f=json) describes the content as
"{SERVICE_COVERAGE_QUOTE}"

## Quick Start

```sql
SELECT site_name, component, operational_status, state
FROM read_parquet('{data_url}')
LIMIT 10;
```

## Installations by component and state

```sql
SELECT state, component, count(*) AS installations
FROM read_parquet('{data_url}')
GROUP BY state, component
ORDER BY installations DESC
LIMIT 10;
```

## Installations by county

```sql
SELECT county_geoid, count(*) AS installations
FROM read_parquet('{data_url}')
WHERE county_geoid IS NOT NULL
GROUP BY county_geoid
ORDER BY installations DESC
LIMIT 10;
```

`county_geoid` joins to [us-census-tiger]({tiger_catalog_url()}) counties.
The [catalog AGENTS.md](../../AGENTS.md) lists the collections in this
catalog that have a county GEOID.

## Suggested uses

{meta_lib.render_suggested_uses(meta_lib.load_metadata(SUB_CATALOG, INSTALLATIONS_ID))}

Other uses: a map of sites by service component or joint-base flag, and a
join of `county_geoid` to county data.

## Limitations

- The list is not complete. The
  [layer metadata]({POINTS_LAYER_URL}?f=json)
  says: "{NOT_COMPLETE_QUOTE}" The [release notes]({RELEASE_NOTES_URL})
  say: "{NOT_INCLUDED_QUOTE}" They also say: "{GUARD_RESERVE_QUOTE}"
- The locations are not survey data. The layer metadata says:
  "{PLANNING_QUOTE}" It also says: "{POINT_PLACEMENT_QUOTE}"
- The file has no personnel column.
""".strip()


def _readme_body_ranges(s: dict, stamps: dict) -> str:
    data_url = _data_url(RANGES_ID)
    total = s["row_count"]
    top_rows = "\n".join(
        f"| {name} | {area:,.0f} |" for name, area in s["top_ranges"]
    )
    area_min, area_median, area_max = s["area_stats"]
    area_min_text = (
        "less than 0.001 km2" if area_min < 0.001 else f"{area_min:.4f} km2"
    )
    row_count_check = readme_lib.claim_check(
        "mirta-ranges-row-count",
        f"SELECT count(*) AS n FROM read_parquet('{data_url}') "
        f"HAVING n != {total};",
    )
    area_bounds_check = readme_lib.claim_check(
        "mirta-ranges-area-bounds",
        f"SELECT site_name, area_km2 FROM read_parquet('{data_url}') WHERE "
        f"area_km2 <= 0 OR area_km2 < {area_min} OR area_km2 > {area_max} "
        "LIMIT 10;",
    )
    joint_check = readme_lib.claim_check(
        "mirta-ranges-joint-base-count",
        f"SELECT count(*) AS n FROM read_parquet('{data_url}') "
        f"WHERE is_joint_base HAVING n != {s['joint_count']};",
    )
    extracted_date = stamps["mirta:extracted"][:10]
    return f"""
Boundary polygons of Department of Defense (DoD) sites from the
[Military Installations, Ranges and Training Areas (MIRTA)]({DISDI_PAGE_URL})
feature service of the DISDI Program: **{total:,} rows**, one for each
polygon in the layer "DoD Sites - Boundary". The id `mirta_ranges` is a
path name. The file holds the boundary of each site in the layer, not only
the ranges. The [layer metadata]({BOUNDARY_LAYER_URL}?f=json) describes
the content as "{BOUNDARY_LAYER_QUOTE}" The file has no column for the
type of a site, so a query cannot select only the ranges.
{row_count_check}

Each row has the service reporting component, the operational status, a
joint-base flag and a derived `area_km2`. The point locations are in
[`defense/mirta_installations`](../mirta_installations/README.md). The two
files share no ID column. The
[AGENTS.md of that collection](../mirta_installations/AGENTS.md) gives the
measured join.

## What a row is

One row for each MIRTA boundary polygon. Rows by service reporting
component:

| Component | Rows |
|---|---:|
{_component_rows(s['component_counts'])}

The measured area is
from {area_min_text} to {area_max:,.0f} km2, with a median of
{area_median:.2f} km2. The five largest boundaries by measured area:

| Site | Area (km2) |
|---|---:|
{top_rows}
{area_bounds_check}
{joint_check}

## Release and dates

Layer 1 of the feature service gives {stamps['mirta:source_modified']} as
its last data edit (`editingInfo.dataLastEditDate`). The builder read the
layer on {extracted_date}. Each layer has its own last data edit. The
[`mirta_installations` README](../mirta_installations/README.md#release-and-dates)
gives the date of the point layer, and quotes the DISDI program page and
the release notes. The temporal extent of this collection starts at the
last data edit of layer 1.

## Coverage

The measured extent is
[{s['bbox'][0]:.4f}, {s['bbox'][1]:.4f}, {s['bbox'][2]:.4f}, {s['bbox'][3]:.4f}]
(longitude, latitude). `state` has {s['n_states']} values.

## Quick Start

```sql
SELECT site_name, component, round(area_km2) AS area_km2
FROM read_parquet('{data_url}')
ORDER BY area_km2 DESC
LIMIT 10;
```

## Boundary area by component

```sql
SELECT component, count(*) AS sites, round(sum(area_km2)) AS total_km2
FROM read_parquet('{data_url}')
GROUP BY component
ORDER BY total_km2 DESC;
```

## Suggested uses

{meta_lib.render_suggested_uses(meta_lib.load_metadata(SUB_CATALOG, RANGES_ID))}

Other uses: a map of site footprints by component or by area, and an
overlay of the boundaries on county, land-use or environmental layers.
The [county recipe in AGENTS.md](AGENTS.md#recipes) computes the counties
that each boundary intersects.

## Limitations

- The source gives a range of map scales for the data. The
  [release notes]({RELEASE_NOTES_URL}) say: "{SCALE_QUOTE}"
- The list is not complete and the boundaries are not survey data. The
  [`mirta_installations` README](../mirta_installations/README.md#limitations)
  quotes the source statements. They apply to both layers.
- {stamps['mirta:repaired_geometries']:,} polygons were invalid in the
  source. The builder repaired them with a zero-width buffer, so those
  polygons differ from the source polygons.
- The file has no `county_geoid` and no personnel column. See
  [AGENTS.md](AGENTS.md#no-county_geoid-on-this-collection) for the county
  overlap.
""".strip()


# --- AGENTS.md --------------------------------------------------------------
def _join_section(j: dict) -> str:
    """Return the section about the join between the two collections.

    Only AGENTS.md of mirta_installations has this section. AGENTS.md of
    mirta_ranges links to it.
    """
    pts_url = _data_url(INSTALLATIONS_ID)
    poly_url = _data_url(RANGES_ID)
    by_component = ", ".join(
        f"{name} {n:,}" for name, n in j["poly_only_by_component"]
    )
    top_component, top_n = j["poly_only_by_component"][0]
    name_check = readme_lib.claim_check(
        "mirta-join-name-match",
        "WITH p AS (SELECT DISTINCT lower(site_name) AS k FROM "
        f"read_parquet('{pts_url}')), b AS (SELECT DISTINCT "
        f"lower(site_name) AS k FROM read_parquet('{poly_url}')) "
        "SELECT (SELECT count(*) FROM p) AS pts, (SELECT count(*) FROM b) "
        "AS poly, (SELECT count(*) FROM p JOIN b USING (k)) AS matched "
        f"WHERE pts != {j['pts_names']} OR poly != {j['poly_names']} "
        f"OR matched != {j['name_match']};",
    )
    component_check = readme_lib.claim_check(
        "mirta-join-boundary-only-top-component",
        "WITH p AS (SELECT DISTINCT lower(site_name) AS k FROM "
        f"read_parquet('{pts_url}')), b AS (SELECT lower(site_name) AS k, "
        f"min(component) AS component FROM read_parquet('{poly_url}') "
        "GROUP BY 1) SELECT count(*) AS total, count(*) FILTER (WHERE "
        f"component = '{top_component}') AS top FROM b ANTI JOIN p USING (k) "
        f"HAVING total != {j['poly_only']} OR top != {top_n};",
    )
    spatial_check = readme_lib.claim_check(
        "mirta-join-point-in-polygon",
        "SELECT count(*) AS pairs, count(DISTINCT p.source_object_id) AS "
        "points, count(*) FILTER (WHERE lower(p.site_name) = "
        f"lower(b.site_name)) AS same_name FROM read_parquet('{pts_url}') p "
        f"JOIN read_parquet('{poly_url}') b ON ST_Within(p.geometry, "
        f"b.geometry) HAVING pairs != {j['spatial_pairs']} OR points != "
        f"{j['spatial_points']} OR same_name != {j['spatial_same_name']};",
    )
    oid_check = readme_lib.claim_check(
        "mirta-join-object-id",
        "SELECT count(*) AS pairs, count(*) FILTER (WHERE lower(p.site_name) "
        f"= lower(b.site_name)) AS same_name FROM read_parquet('{pts_url}') p "
        f"JOIN read_parquet('{poly_url}') b ON p.source_object_id = "
        f"b.source_object_id HAVING pairs != {j['oid_pairs']} OR same_name "
        f"!= {j['oid_same_name']};",
    )
    return f"""## Keys between the two MIRTA collections

No column joins a point in `mirta_installations` to its boundary in
[`mirta_ranges`](../mirta_ranges/AGENTS.md). `source_object_id` is the
OBJECTID of the row in its own layer. A join on `source_object_id` gives
{j['oid_pairs']:,} pairs, and {j['oid_same_name']:,} of them have the same
site name.
{oid_check}

Join on `site_name` or with a point-in-polygon test. Measured on the two
published files:

- **Name.** {j['name_match']:,} of {j['pts_names']:,} distinct point names
  have an equal boundary name, with case ignored. {j['pts_only']:,} point
  names have no boundary. Examples: {", ".join(j['pts_only_examples'])}.
  {j['poly_only']:,} of {j['poly_names']:,} distinct boundary names have no
  point. {top_n:,} of those {j['poly_only']:,} are {top_component} sites.
  All components: {by_component}.
- **Point in polygon.** {j['spatial_points']:,} of {j['pts_rows']:,} points
  are within one boundary or more. The join gives {j['spatial_pairs']:,}
  pairs, because boundaries overlap. {j['spatial_same_name']:,} pairs have
  the same site name.
{name_check}
{component_check}
{spatial_check}

Join on the name:

```sql
SELECT i.site_name, i.state, r.area_km2
FROM read_parquet('{pts_url}') i
JOIN read_parquet('{poly_url}') r
  ON lower(i.site_name) = lower(r.site_name)
ORDER BY r.area_km2 DESC
LIMIT 10;
```

Join with a point-in-polygon test:

```sql
INSTALL spatial; LOAD spatial;
SELECT i.site_name, r.site_name AS boundary_name, r.area_km2
FROM read_parquet('{pts_url}') i
JOIN read_parquet('{poly_url}') r
  ON ST_Within(i.geometry, r.geometry)
ORDER BY i.site_name
LIMIT 10;
```
"""


def _status_quirk(s: dict) -> str:
    """Return the bullet about status codes that have no label."""
    codes = _code_list([code for code, _ in s["undecoded"]])
    n = sum(n for _, n in s["undecoded"])
    return (
        f"- `operational_status` is NULL on {n:,} rows. Their\n"
        f"  `operational_status_code` is {codes}. The builder decodes the\n"
        "  code with the coded-value domain that FeatureServer layer 0\n"
        "  publishes for SITEOPERATIONALSTATUS, and the domain has no label\n"
        "  for that code. Layer 1 publishes no domain."
    )


def _agents_md_installations(
    s: dict, stamps: dict, j: dict, tile_fields: list,
) -> str:
    data_url = _data_url(INSTALLATIONS_ID)
    total = s["row_count"]
    county = stamps["mirta:county_spatial_join"]
    state_rows = "\n".join(f"| {st} | {c:,} |" for st, c in s["state_counts"])
    dropped = _dropped_sentence(stamps["mirta:dropped_column_values"], total)
    status_check = readme_lib.claim_check(
        "mirta-installations-status-null",
        f"SELECT count(*) AS n FROM read_parquet('{data_url}') WHERE "
        "operational_status IS NULL HAVING n != "
        f"{sum(n for _, n in s['undecoded'])};",
    )
    text = f"""# Agent guide: {INSTALLATIONS_TITLE}

One row for each point in the MIRTA layer "DoD Sites - Point". The file is
GeoParquet 1.1 with WKB points in OGC:CRS84, a `bbox` covering column and
zstd compression.

Data: `{data_url}`

{_join_section(j)}
## County and state columns

`county_geoid` and `state_geoid` come from a point-in-polygon join to the
[us-census-tiger]({tiger_catalog_url()}) county polygons of TIGER
{county['tiger_vintage']}. The build measured {county['matched']:,} of
{county['points']:,} points with a county, {county['no_geometry']:,} with
no geometry, {county['unmatched']['count']:,} outside all county polygons
and {county['multi_match']:,} in more than one polygon.
`mirta:county_spatial_join` in [collection.json](collection.json) holds
this report. `state_geoid` is the first two characters of `county_geoid`.

## Quirks a query will hit

{_status_quirk(s)}
{status_check}
- `component_code` is case-sensitive. Do not change its case before a
  comparison. Values with an upper-case letter in this file:
  {_code_list(s['mixed_case_codes'])}.
- The three flag columns are true, false or NULL. {s['flag_nulls']:,} rows
  have a NULL flag in this file.
- `site_name` holds the name that the source gives. Rows with the name
  'Fort Cavazos': {s['n_cavazos']:,}. Rows with the name 'Fort Hood':
  {s['n_hood']:,}. The [dataset proposal]({ISSUE_URL}) says:
  "{RENAME_QUOTE}"
- `feature_name` equals `site_name` on {_n_of(s['feature_same'], total)}.

## Recipes

Installations by component:

```sql
SELECT component, count(*) AS installations
FROM read_parquet('{data_url}')
GROUP BY component ORDER BY installations DESC LIMIT 5;
```

Joint bases ({s['joint_count']:,} rows):

```sql
SELECT site_name, component, state
FROM read_parquet('{data_url}')
WHERE is_joint_base
ORDER BY site_name;
```

Installations by state:

```sql
SELECT state, count(*) AS installations
FROM read_parquet('{data_url}')
GROUP BY state ORDER BY installations DESC LIMIT 5;
```

Result:

| State | Installations |
|---|---:|
{state_rows}

## How this file was built

`tools/build_mirta.py` reads each row of FeatureServer layer 0
(`{POINTS_LAYER_URL}`). It decodes `component_code` and
`operational_status_code` with the coded-value domains of that layer,
converts the three yes/no/tbd flags to booleans, adds the county columns,
and sorts the rows with `gpio sort hilbert`.

{dropped}

The PMTiles layer is `installations`. It has {len(tile_fields)}
attributes: {_code_list(tile_fields)}.
"""
    return text.strip() + "\n"


def _agents_md_ranges(s: dict, stamps: dict, tile_fields: list) -> str:
    data_url = _data_url(RANGES_ID)
    total = s["row_count"]
    n_repaired = stamps["mirta:repaired_geometries"]
    dropped = _dropped_sentence(stamps["mirta:dropped_column_values"], total)
    duplicates = s["duplicate_names"]
    differ = [n for n in s["multi_row_names"] if n not in duplicates]
    n_undecoded = sum(n for _, n in s["undecoded"])
    status_check = readme_lib.claim_check(
        "mirta-ranges-status-null",
        f"SELECT count(*) AS n FROM read_parquet('{data_url}') WHERE "
        f"operational_status IS NULL HAVING n != {n_undecoded};",
    )
    multi_check = readme_lib.claim_check(
        "mirta-ranges-multi-row-names",
        "SELECT count(*) AS n FROM (SELECT lower(site_name) FROM "
        f"read_parquet('{data_url}') GROUP BY 1 HAVING count(*) > 1) "
        f"HAVING n != {len(s['multi_row_names'])};",
    )
    text = f"""# Agent guide: {RANGES_TITLE}

One row for each polygon in the MIRTA layer "DoD Sites - Boundary". The id
`mirta_ranges` is a path name. The file holds the boundary of each site in
the layer, not only the ranges. The file is GeoParquet 1.1 with WKB
polygons and multipolygons in OGC:CRS84, a `bbox` covering column and zstd
compression.

Data: `{data_url}`

## Keys

No column joins a boundary here to its point in `mirta_installations`.
Join on `site_name` or with a point-in-polygon test. The measured match
counts and the join queries are in
[Keys between the two MIRTA collections](../mirta_installations/AGENTS.md#keys-between-the-two-mirta-collections).

## No county_geoid on this collection

A boundary can intersect more than one county, and one `county_geoid`
column cannot hold more than one county. This collection has no
`county_geoid` and no county crosswalk file. Use the county recipe in
[Recipes](#recipes).

## Quirks a query will hit

- {n_repaired:,} polygons were invalid in the source. The builder repaired
  them with a zero-width buffer before it computed `area_km2`, so those
  polygons differ from the source polygons.
- `operational_status` is NULL on {n_undecoded:,} rows, and
  `component_code` is case-sensitive. The
  [`mirta_installations` guide](../mirta_installations/AGENTS.md#quirks-a-query-will-hit)
  explains both quirks.
{status_check}
- {len(s['multi_row_names']):,} site names have more than one row:
  {", ".join(s['multi_row_names'])}. For {len(duplicates):,} of them
  ({", ".join(duplicates)}) the rows are equal in each column but
  `source_object_id`. For {len(differ):,} ({", ".join(differ)}) the rows
  differ. The builder keeps each row of the source.
{multi_check}
- `area_km2` is computed in EPSG:6933, an equal-area projection. The
  source columns Shape__Area and Shape__Length are dropped. The layer
  gives their units as esriDecimalDegrees.

## Recipes

The five largest boundaries (the README shows the result):

```sql
SELECT site_name, component, round(area_km2) AS area_km2
FROM read_parquet('{data_url}')
ORDER BY area_km2 DESC LIMIT 5;
```

Boundary area by component:

```sql
SELECT component, round(sum(area_km2)) AS total_km2
FROM read_parquet('{data_url}')
GROUP BY component ORDER BY total_km2 DESC;
```

Joint-base boundaries ({s['joint_count']:,} rows):

```sql
SELECT site_name, round(area_km2) AS area_km2
FROM read_parquet('{data_url}')
WHERE is_joint_base
ORDER BY area_km2 DESC;
```

Counties that each boundary intersects. The query reads the
{TIGER_COUNTY_VINTAGE} TIGER county file that
[us-census-tiger]({TIGER_COUNTY_COLLECTION_URL}) publishes. The county file
declares NAD83 (EPSG:4269) and this collection declares OGC:CRS84. DuckDB
does not compare geometries with different declared CRS values.
`ST_SetCRS` changes the declared CRS of the county geometry and moves no
coordinate, so the join treats the two datums as equal:

```sql
INSTALL spatial; LOAD spatial;
SELECT r.site_name, c.GEOID AS county_geoid, c.NAMELSAD AS county
FROM read_parquet('{data_url}') r
JOIN read_parquet('{TIGER_COUNTY_URL}') c
  ON ST_Intersects(r.geometry, ST_SetCRS(c.geometry, 'OGC:CRS84'))
ORDER BY r.site_name, county_geoid;
```

## How this file was built

`tools/build_mirta.py` reads each row of FeatureServer layer 1
(`{BOUNDARY_LAYER_URL}`). It makes the changes that the
[`mirta_installations` guide](../mirta_installations/AGENTS.md#how-this-file-was-built)
lists, with the coded-value domains of layer 0 and without the county
columns. It also repairs invalid polygons and computes `area_km2`.

{dropped}

The PMTiles layer is `ranges`. It has {len(tile_fields)} attributes:
{_code_list(tile_fields)}.
"""
    return text.strip() + "\n"


if __name__ == "__main__":
    import sys

    if "--docs-only" in sys.argv:
        docs()
    else:
        build()
