#!/usr/bin/env python3
"""Builder for defense/mirta_installations and defense/mirta_ranges.

DISDI (the Defense Installation Spatial Data Infrastructure Program)
publishes the Military Installations, Ranges and Training Areas (MIRTA)
dataset as two ArcGIS FeatureServer layers: "DoD Sites - Point" and
"DoD Sites - Boundary". Source:
https://www.acq.osd.mil/eie/imr/rpid/disdi/index.html, which links the
live service and names the release
"Geospatial Information for U.S. Military Installations, Ranges, and
Training Areas (2024)" -- this builder re-reads that page at build time
(``current_fy_vintage``) rather than hand-typing the year, the same
discipline ``build_eia860m.py`` uses for its own live-page scrape.

Research facts recorded here, each with its source, per the bootstrap
discipline (attested/cited/derived):

- **Attested** (the FeatureServer's own item page, arcgis.com content
  item fc0f38c5a19a46dbacd92f2fb823ef8c, owner usace_crrel_als, fetched
  2026-12-04): title "Military Installations, Ranges and Training Areas
  (MIRTA)"; description: "The dataset depicts the authoritative locations
  of the most commonly known Department of Defense (DoD) sites,
  installations, ranges, and training areas in the United States and
  Territories... This list does not necessarily represent a comprehensive
  collection of all Department of Defense facilities." `licenseInfo` is
  empty; `accessInformation`/`copyrightText` on the service itself reads
  "DOD Components".
- **Attested** (DISDI program page, acq.osd.mil, fetched 2026-12-04):
  "NOTE: The point and boundary location data in MITRA is intended for
  planning purposes only, and do not represent the legal or surveyed land
  parcel boundaries." (DISDI's own page carries this typo, "MITRA" for
  "MIRTA", kept here as a direct quote.)
- **Attested** (US DOT/BTS National Transportation Atlas Database's own
  republication of the same DISDI-compiled data, geodata.bts.gov,
  services.arcgis.com/xOi1kZaI0eWDREZv, fetched 2026-12-04): "This NTAD
  dataset is a work of the United States government as defined in 17
  U.S.C. section 101 and as such are not protected by any U.S.
  copyrights. This work is available for unrestricted public use."
- **Attested** (archived HIFLD Open listing for this same dataset,
  portal.datarescueproject.org, "Archived Aug 26, 2025"; the live HIFLD
  Open portal itself -- hifld-geoplatform.hub.arcgis.com -- was
  decommissioned by the government on 2025-08-25): HIFLD Open applied its
  standard CC BY 4.0 license overlay to its own copy of this dataset.
  This catalog mirrors the DISDI-run FeatureServer directly, not the
  HIFLD Open copy; both license facts are recorded, separately, in each
  collection's own metadata.yaml (`license_note`), per issue #99's
  explicit instruction not to blur them.
- **Derived** (measured against the 2026-12-04 pull of both layers):
  `MIRTALOCATIONSIDPK` ("Primary Key Identifier") is blank on every row
  of both layers, and `SDSID` (a GUID) is NULL on all but a handful of
  rows. Neither can serve as the join key between the two collections;
  `AGENTS.md` in each collection documents the measured name-match and
  spatial-join coverage this builder computes instead
  (``_measure_join``).
- **Derived**: `SITEOPERATIONALSTATUS` and the three yes/no/tbd flag
  columns (`ISJOINTBASE`, `ISFIRRMASITE`, `ISCUI`) carry inconsistent
  casing within the same release ("No" and "no" for the same value, for
  example); this builder lowercases both before decoding.
  `SITEOPERATIONALSTATUS` also carries a code, "excs", on four rows of
  each layer that is absent from the layer's own published coded-value
  domain (`act`, `care`, `clsd`, `disp`, `envh`, `semi`, `tba`); this
  builder keeps the raw code and leaves `operational_status` NULL for
  those rows rather than guessing a decoded label the source does not
  provide.
- **Derived**: 73 of the 825 boundary polygons in this release are
  topologically invalid (self-intersections) as the service delivers
  them; this builder repairs them with a zero-width buffer before
  computing `area_km2` or writing the file, and the boundary collection's
  README records the repaired count.

Probe type in tools/sources.yaml is "manual" (an annual cadence would hit
GitHub's 60-day workflow auto-disable before firing twice); this builder
still implements ``probe()`` by comparing the FeatureServer's own
``editingInfo.dataLastEditDate`` against the value this builder stamped
into `mirta_installations/collection.json` on the last build
(`mirta:source_modified`), so a `workflow_dispatch` run can skip a
no-op rebuild.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import ssl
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
from lib.fedcommon import STAGING, log, now_iso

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

USER_AGENT = (
    "portolan-mirrors-us-federal-data "
    "(+https://github.com/portolan-mirrors/us-federal-data)"
)

STAGE = STAGING / "mirta"
INSTALL_DIR = stac_lib.CATALOG / SUB_CATALOG / INSTALLATIONS_ID
RANGES_DIR = stac_lib.CATALOG / SUB_CATALOG / RANGES_ID

# WGS 84 / NSIDC EASE-Grid 2.0 Global: a global equal-area projection, used
# only to measure `area_km2` on the boundary polygons. (EPSG:9822, tried
# first, turned out to be a France-only Lambert conformal zone, not an
# equal-area CRS at all -- caught by cross-checking its measured areas
# against the publicly reported size of White Sands Missile Range and the
# Nevada Test and Training Range before trusting it.)
AREA_CRS = "EPSG:6933"

BOOL_MAP = {"yes": True, "no": False, "tbd": None}

# Hue family for every MIRTA style: olive / khaki / sage, kept out of every
# sibling collection's palette per the build plan. Fixed, hand-picked (not
# measured), the same kind of choice build_eia860m.py's tech_colors makes;
# verified against this release's own SITEREPORTINGCOMPONENT values, not
# derived from their counts. Keys are the FeatureServer's own domain codes,
# case-sensitive (the domain mixes case on purpose -- "armyNationalGuard",
# not "armynationalguard" -- so this builder never lowercases that column).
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

# SITEOPERATIONALSTATUS domain codes, plus the undocumented "excs" code
# this release carries (see module docstring). Colors run pale-khaki
# (healthy) to dark (closed/disposed), olive for active.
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
    """The STATUS_COLORS pairs for the codes that this release carries.

    A legend lists each label of a `match` expression. A label for a code
    with no row shows readers a class that the map never paints.
    """
    present = set(present_codes)
    return [(code, color) for code, color in STATUS_COLORS if code in present]


# --- Fetching ---------------------------------------------------------
def _fetch(url: str) -> bytes:
    """GET `url`, verifying certificates throughout.

    acq.osd.mil's certificate chain verifies fine against curl's (the
    OS's) trust store but not against the `certifi` bundle Python's own
    `ssl` module ships -- a missing-intermediate gap in that bundle, not
    a weaker check. This falls back to `curl` (still verifying, `-k` is
    never used) only on that specific failure, and only after the
    straightforward `urlopen` path -- which every other host this module
    talks to (services7.arcgis.com) verifies fine -- has already failed.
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


def current_fy_vintage() -> str:
    """The fiscal-year vintage named on the live DISDI program page.

    Scraped rather than hand-typed, the same discipline
    ``build_eia860m.py``'s ``current_release`` uses: the page titles its
    current release "Geospatial Information for U.S. Military
    Installations, Ranges, and Training Areas (YYYY)".
    """
    html = _fetch(DISDI_PAGE_URL).decode("utf-8", errors="replace")
    match = re.search(
        r"Geospatial Information for U\.S\. Military Installations, "
        r"Ranges, and Training Areas\s*\((\d{4})\)",
        html,
    )
    if not match:
        raise SystemExit(
            f"could not find the MIRTA FY vintage on {DISDI_PAGE_URL}"
        )
    return match.group(1)


def layer_domains(layer_url: str) -> dict[str, dict[str, str]]:
    """``field_name -> {code: human_name}`` for every coded-value domain
    on `layer_url`'s own fields, read live rather than hand-transcribed."""
    doc = _fetch_json(f"{layer_url}?f=json")
    out: dict[str, dict[str, str]] = {}
    for field in doc["fields"]:
        domain = field.get("domain")
        if domain and domain.get("codedValues"):
            out[field["name"]] = {
                c["code"]: c["name"] for c in domain["codedValues"]
            }
    return out


def source_modified() -> int:
    """The points layer's own ``editingInfo.dataLastEditDate`` (epoch ms).

    The FeatureServer root JSON carries no `editingInfo` of its own; each
    layer does. Layer 0 (points) is read as the one timestamp this
    builder tracks for both collections, since both layers come from the
    same release and are built together.
    """
    doc = _fetch_json(f"{POINTS_LAYER_URL}?f=json")
    return doc.get("editingInfo", {}).get("dataLastEditDate") or 0


def _iso_from_epoch_ms(value: int) -> str:
    """`value` (epoch milliseconds, as the FeatureServer's own
    ``editingInfo.dataLastEditDate`` reports it) as a STAC-style
    ISO-8601 UTC timestamp, seconds precision -- the format
    `mirta:source_modified` is stamped in, not a raw epoch-millisecond
    integer no reader can tell apart from any other number without
    consulting this docstring.
    """
    return (
        dt.datetime.fromtimestamp(value / 1000, tz=dt.timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def fetch_layer_features(layer_url: str, page_size: int = 1000) -> list:
    """Every feature of `layer_url`, as GeoJSON feature dicts, paginated
    past the service's own 1000-record page size (737/825 rows in the
    2026-12-04 pull, so one page each today; paginated anyway so a future,
    larger release is read in full rather than silently truncated)."""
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
    """True when the FeatureServer's own last-edit timestamp differs from
    the value this builder stamped into mirta_installations/collection.json
    on the last build, or when no build has happened yet."""
    live = _iso_from_epoch_ms(source_modified())
    coll_path = INSTALL_DIR / "collection.json"
    if not coll_path.is_file():
        log("mirta", f"no collection.json yet; due (live source edit {live})")
        return True
    recorded = json.loads(coll_path.read_text()).get("mirta:source_modified")
    due = recorded != live
    log("mirta", f"live source edit {live}; recorded {recorded}; due={due}")
    return due


# --- Normalization --------------------------------------------------------
def _normalize(gdf, component_domain: dict, status_domain: dict):
    """One shared schema for both layers: snake_case columns, decoded
    component/status, nullable booleans, geometry untouched.

    `SITEREPORTINGCOMPONENT` is stripped but never lowercased: its domain
    codes are case-significant (`armyNationalGuard`, not
    `armynationalguard`), and this release's own values already match the
    domain's case exactly. `SITEOPERATIONALSTATUS` and the three flag
    columns ARE lowercased first -- the one real casing bug this release
    carries (see module docstring).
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


def _measure_join(pts, poly) -> dict:
    """Measured coverage between the two layers, with no shared ID to join
    on (see module docstring): exact `site_name` match, and a point-in-
    polygon spatial join, each counted both ways."""
    import geopandas as gpd

    pts_names = set(pts["site_name"].str.lower())
    poly_names = set(poly["site_name"].str.lower())
    pts_only = sorted(pts_names - poly_names)
    poly_only = sorted(poly_names - pts_names)

    joined = gpd.sjoin(
        pts, poly[["geometry", "site_name"]], how="left",
        predicate="within", lsuffix="pt", rsuffix="poly",
    )
    # `spatial_matched_pairs` counts PAIRS (rows of the joined table), not
    # distinct points: a point inside two overlapping boundaries produces
    # two rows, both counted here. `spatial_matched_points` counts the
    # distinct point rows with at least one match, by the join's own
    # index (one entry per point in `pts`) -- the number comparable to
    # `pts_rows`.
    matched_mask = joined["site_name_poly"].notna()
    spatial_matched_pairs = int(matched_mask.sum())
    spatial_matched_points = int(joined.index[matched_mask].nunique())
    same_name = int(
        (joined["site_name_pt"].str.lower() == joined["site_name_poly"].str.lower())
        .sum()
    )
    return {
        "pts_rows": len(pts),
        "poly_rows": len(poly),
        "pts_unique_names": len(pts_names),
        "poly_unique_names": len(poly_names),
        "name_match": len(pts_names & poly_names),
        "pts_name_only_count": len(pts_only),
        "pts_name_only_examples": pts_only[:8],
        "poly_name_only_count": len(poly_only),
        "poly_name_only_examples": poly_only[:8],
        "spatial_matched_pairs": spatial_matched_pairs,
        "spatial_matched_points": spatial_matched_points,
        "spatial_same_name": same_name,
    }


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


# --- docs-only ------------------------------------------------------------
def docs() -> None:
    """Regenerate both README.md files with no network call and no rebuild.

    Run: python3 tools/build_mirta.py --docs-only
    """
    import duckdb

    for coll_dir, cid, body_fn in (
        (INSTALL_DIR, INSTALLATIONS_ID, None),
        (RANGES_DIR, RANGES_ID, None),
    ):
        coll = json.loads((coll_dir / "collection.json").read_text())
        fy_vintage = coll["mirta:fy_vintage"]
        data_path = coll_dir / f"{cid}.parquet"
        con = duckdb.connect()
        con.execute(f"CREATE VIEW t AS SELECT * FROM read_parquet('{data_path}')")
        row_count = con.execute("SELECT count(*) FROM t").fetchone()[0]
        component_counts = con.execute(
            "SELECT component, component_code, count(*) c FROM t "
            "GROUP BY 1, 2 ORDER BY c DESC"
        ).fetchall()
        joint_count = con.execute(
            "SELECT count(*) FROM t WHERE is_joint_base"
        ).fetchone()[0]
        bbox_row = con.execute(
            "SELECT min(bbox.xmin), min(bbox.ymin), max(bbox.xmax), max(bbox.ymax) "
            "FROM t"
        ).fetchone()
        if cid == INSTALLATIONS_ID:
            county_matched = con.execute(
                "SELECT count(*) FROM t WHERE county_geoid IS NOT NULL"
            ).fetchone()[0]
            body = _readme_body_installations(
                row_count, fy_vintage, component_counts, joint_count,
                bbox_row, county_matched,
            )
        else:
            area_stats = con.execute(
                "SELECT min(area_km2), median(area_km2), max(area_km2) FROM t"
            ).fetchone()
            top_ranges = con.execute(
                "SELECT site_name, round(area_km2) FROM t ORDER BY area_km2 DESC LIMIT 5"
            ).fetchall()
            body = _readme_body_ranges(
                row_count, fy_vintage, component_counts, joint_count, bbox_row,
                area_stats, top_ranges,
            )
        readme_lib.write_readme(SUB_CATALOG, cid, body)
        con.close()
        log(cid, "README.md regenerated (docs-only; no network, no rebuild)")


# --- build ----------------------------------------------------------------
def build() -> None:
    import duckdb
    import geopandas as gpd
    import shutil

    log("mirta", "fetching MIRTA point and boundary layers")
    live_modified = _iso_from_epoch_ms(source_modified())
    fy_vintage = current_fy_vintage()
    log("mirta", f"FY{fy_vintage} release; source last edited {live_modified}")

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

    # Point-in-polygon county join (tools/lib/tiger_join.py's spatial_join,
    # landed by a sibling collection's build after this module's own
    # research phase; see module docstring and AGENTS.md "County and
    # state join"). No polygon equivalent: a range can span more than one
    # county, so mirta_ranges deliberately carries no county_geoid -- see
    # that collection's own AGENTS.md.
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

    join_report = _measure_join(pts, poly)
    log("mirta", f"join coverage: {join_report}")

    STAGE.mkdir(parents=True, exist_ok=True)

    # --- installations (points) ---
    INSTALL_DIR.mkdir(parents=True, exist_ok=True)
    pts_unsorted = STAGE / "installations_unsorted.parquet"
    pts.to_parquet(pts_unsorted)
    pts_final = STAGE / f"{INSTALLATIONS_ID}.parquet"
    pts_check = tiles_lib.gpio_sort(pts_unsorted, pts_final)
    log(INSTALLATIONS_ID, f"gpio check: {pts_check}")

    con = duckdb.connect()
    con.execute(f"CREATE VIEW ti AS SELECT * FROM read_parquet('{pts_final}')")
    install_row_count = con.execute("SELECT count(*) FROM ti").fetchone()[0]
    install_component_counts = con.execute(
        "SELECT component, component_code, count(*) c FROM ti "
        "GROUP BY 1, 2 ORDER BY c DESC"
    ).fetchall()
    install_joint_count = con.execute(
        "SELECT count(*) FROM ti WHERE is_joint_base"
    ).fetchone()[0]
    install_bbox = con.execute(
        "SELECT min(bbox.xmin), min(bbox.ymin), max(bbox.xmax), max(bbox.ymax) "
        "FROM ti"
    ).fetchone()
    install_status_counts = con.execute(
        "SELECT operational_status_code, operational_status, count(*) c FROM ti "
        "GROUP BY 1, 2 ORDER BY c DESC"
    ).fetchall()
    install_county_matched = con.execute(
        "SELECT count(*) FROM ti WHERE county_geoid IS NOT NULL"
    ).fetchone()[0]
    install_state_counts = con.execute(
        "SELECT state, count(*) c FROM ti GROUP BY 1 ORDER BY c DESC LIMIT 5"
    ).fetchall()

    pts_pmtiles = INSTALL_DIR / f"{INSTALLATIONS_ID}.pmtiles"
    pts_include = [
        "site_name", "component_code", "component", "operational_status_code",
        "operational_status", "is_joint_base", "is_firrma_site", "state",
        "county_geoid",
    ]
    pts_tile_stats = tiles_lib.tylertoo(
        pts_final, pts_pmtiles, layer="installations",
        name="MIRTA installations",
        description=(
            "DoD installation point locations from MIRTA, by component, "
            "operational status and joint-base flag"
        ),
        attribution="DoD DISDI MIRTA (public domain)",
        include=pts_include,
    )
    log(INSTALLATIONS_ID, f"tylertoo: {pts_tile_stats}")

    styles_lib.write_style_files(
        INSTALL_DIR, _style_docs_installations(
            pts_pmtiles.name, [r[0] for r in install_status_counts],
        ),
    )
    default_install_style = INSTALL_DIR / "styles" / "component.json"
    thumb_lib.render_thumbnail(
        default_install_style, pts_final, INSTALL_DIR / "thumbnail.png",
    )

    shutil.copy2(pts_final, INSTALL_DIR / pts_final.name)
    install_data_path = INSTALL_DIR / pts_final.name

    stac_lib.write_collection(
        sub_catalog=SUB_CATALOG,
        collection_id=INSTALLATIONS_ID,
        title="MIRTA installations",
        description=_description_installations(
            install_row_count, fy_vintage, install_component_counts,
            install_joint_count,
        ),
        keywords=[
            "defense", "military", "DoD", "MIRTA", "installations",
            "bases", "DISDI", "joint base", "service component",
        ],
        bbox=list(install_bbox),
        temporal=(f"{fy_vintage}-10-01T00:00:00Z", None),
        row_count=install_row_count,
        columns=_table_columns_installations(install_component_counts),
        data_path=install_data_path,
        data_title="MIRTA installations, GeoParquet (points)",
        data_description=(
            "One row per DoD installation point MIRTA carries, with "
            "service component, operational status, joint-base and "
            "FIRRMA flags. Query it in place over HTTP range requests "
            "with DuckDB; see AGENTS.md for tested recipes."
        ),
        pmtiles_path=pts_pmtiles,
        pmtiles_title="MIRTA installations, PMTiles (layer: installations)",
        pmtiles_description=(
            "Vector tiles of the same installation points for web maps, "
            "carrying the eight attributes the styles use."
        ),
        thumbnail_description=(
            "Continental US preview rendered from the default Component "
            "style, one dot per installation colored by service "
            "component."
        ),
        styles=[
            {"file": "component.json", "title": "Component", "default": True,
             "description": (
                 "Categorical circles by DoD service reporting component "
                 "(Army, Navy, Air Force, Marine Corps, Army/Air National "
                 "Guard, the Reserve components, and Washington "
                 "Headquarters Service)."
             )},
            {"file": "joint-bases.json", "title": "Joint bases",
             "default": False, "description": (
                 "Installations MIRTA flags as part of a joint base "
                 "(established under the 2005 Base Realignment and "
                 "Closure process, effective 2010-10-01) highlighted in "
                 "dark olive and enlarged; every other installation in "
                 "pale khaki."
             )},
            {"file": "status.json", "title": "Operational status",
             "default": False, "description": (
                 "Categorical circles by MIRTA's own operational-status "
                 "code (active, semi-active, caretaker, closed, and the "
                 "small set of other codes this release carries)."
             )},
            {"file": "density.json", "title": "Density", "default": False,
             "description": (
                 "A heatmap of installation density, olive where "
                 "installations cluster most densely, fading out at "
                 "wider spacing; individual points appear once zoomed "
                 "in past the heatmap's own max zoom."
             )},
        ],
        extra_fields={
            "mirta:fy_vintage": fy_vintage,
            "mirta:source_modified": live_modified,
            "mirta:extracted": now_iso(),
        },
    )

    readme_lib.write_readme(
        SUB_CATALOG, INSTALLATIONS_ID,
        _readme_body_installations(
            install_row_count, fy_vintage, install_component_counts,
            install_joint_count, install_bbox, install_county_matched,
        ),
    )
    _write_agents_md_installations(
        install_row_count, fy_vintage, install_component_counts,
        install_joint_count, install_status_counts, install_state_counts,
        join_report, county_report, con,
    )
    con.close()

    # --- ranges (boundaries) ---
    RANGES_DIR.mkdir(parents=True, exist_ok=True)
    poly_unsorted = STAGE / "ranges_unsorted.parquet"
    poly.to_parquet(poly_unsorted)
    poly_final = STAGE / f"{RANGES_ID}.parquet"
    poly_check = tiles_lib.gpio_sort(poly_unsorted, poly_final)
    log(RANGES_ID, f"gpio check: {poly_check}")

    con = duckdb.connect()
    con.execute(f"CREATE VIEW tr AS SELECT * FROM read_parquet('{poly_final}')")
    ranges_row_count = con.execute("SELECT count(*) FROM tr").fetchone()[0]
    ranges_component_counts = con.execute(
        "SELECT component, component_code, count(*) c FROM tr "
        "GROUP BY 1, 2 ORDER BY c DESC"
    ).fetchall()
    ranges_joint_count = con.execute(
        "SELECT count(*) FROM tr WHERE is_joint_base"
    ).fetchone()[0]
    ranges_bbox = con.execute(
        "SELECT min(bbox.xmin), min(bbox.ymin), max(bbox.xmax), max(bbox.ymax) "
        "FROM tr"
    ).fetchone()
    ranges_status_counts = con.execute(
        "SELECT operational_status_code, operational_status, count(*) c FROM tr "
        "GROUP BY 1, 2 ORDER BY c DESC"
    ).fetchall()
    area_breaks = con.execute(
        "SELECT quantile_cont(area_km2, 0.5), quantile_cont(area_km2, 0.8), "
        "quantile_cont(area_km2, 0.93), quantile_cont(area_km2, 0.98) FROM tr"
    ).fetchone()
    area_stats = con.execute(
        "SELECT min(area_km2), median(area_km2), max(area_km2) FROM tr"
    ).fetchone()
    top_ranges = con.execute(
        "SELECT site_name, round(area_km2) FROM tr ORDER BY area_km2 DESC LIMIT 5"
    ).fetchall()

    area_colors = ["#ded6b8", "#c3b091", "#9c8f5e", "#6b6b2a", "#3f3f14"]
    area_edges = [(None, area_colors[0])] + [
        (round(b, 1), area_colors[i + 1]) for i, b in enumerate(area_breaks)
    ]

    poly_pmtiles = RANGES_DIR / f"{RANGES_ID}.pmtiles"
    poly_include = [
        "site_name", "component_code", "component", "operational_status_code",
        "operational_status", "is_joint_base", "area_km2", "state",
    ]
    poly_tile_stats = tiles_lib.tylertoo(
        poly_final, poly_pmtiles, layer="ranges",
        name="MIRTA ranges",
        description=(
            "DoD installation, range and training-area boundaries from "
            "MIRTA, by component, operational status and area"
        ),
        attribution="DoD DISDI MIRTA (public domain)",
        include=poly_include,
    )
    log(RANGES_ID, f"tylertoo: {poly_tile_stats}")

    styles_lib.write_style_files(
        RANGES_DIR, _style_docs_ranges(
            poly_pmtiles.name, area_edges, [r[0] for r in ranges_status_counts],
        ),
    )
    default_ranges_style = RANGES_DIR / "styles" / "component.json"
    thumb_lib.render_thumbnail(
        default_ranges_style, poly_final, RANGES_DIR / "thumbnail.png",
    )

    shutil.copy2(poly_final, RANGES_DIR / poly_final.name)
    ranges_data_path = RANGES_DIR / poly_final.name

    stac_lib.write_collection(
        sub_catalog=SUB_CATALOG,
        collection_id=RANGES_ID,
        title="MIRTA ranges",
        description=_description_ranges(
            ranges_row_count, fy_vintage, ranges_component_counts,
            n_repaired, top_ranges,
        ),
        keywords=[
            "defense", "military", "DoD", "MIRTA", "ranges",
            "training areas", "boundaries", "DISDI", "service component",
        ],
        bbox=list(ranges_bbox),
        temporal=(f"{fy_vintage}-10-01T00:00:00Z", None),
        row_count=ranges_row_count,
        columns=_table_columns_ranges(ranges_component_counts),
        data_path=ranges_data_path,
        data_title="MIRTA ranges, GeoParquet (polygons)",
        data_description=(
            "One row per DoD installation, range or training-area "
            "boundary MIRTA carries, with service component, "
            "operational status, joint-base flag and a derived "
            "area_km2. Query it in place over HTTP range requests with "
            "DuckDB; see AGENTS.md for tested recipes."
        ),
        pmtiles_path=poly_pmtiles,
        pmtiles_title="MIRTA ranges, PMTiles (layer: ranges)",
        pmtiles_description=(
            "Vector tiles of the same boundaries for web maps, carrying "
            "the eight attributes the styles use. Collapses to a point "
            "at coarse zooms (tools/lib/tiles.py's polygon default), so "
            "every style here pairs its fill layer with a matching "
            "circle layer."
        ),
        thumbnail_description=(
            "Continental US preview rendered from the default Component "
            "style, polygons filled by service component."
        ),
        styles=[
            {"file": "component.json", "title": "Component", "default": True,
             "description": (
                 "Categorical fill by DoD service reporting component, "
                 "with a matching circle layer for sites that collapse "
                 "to a point at coarse zooms."
             )},
            {"file": "large-ranges.json", "title": "Large ranges",
             "default": False, "description": (
                 "Area-classed fill from pale khaki (small sites) to "
                 "dark olive, breaks measured from this release's own "
                 "area_km2 quantiles -- the choropleth that shows the "
                 "vast Western test and training ranges against "
                 "hundreds of small sites."
             )},
            {"file": "status.json", "title": "Status", "default": False,
             "description": (
                 "Categorical fill by MIRTA's own operational-status "
                 "code, with a matching circle layer for collapsed sites."
             )},
        ],
        extra_fields={
            "mirta:fy_vintage": fy_vintage,
            "mirta:source_modified": live_modified,
            "mirta:extracted": now_iso(),
            "mirta:repaired_geometries": n_repaired,
        },
    )

    readme_lib.write_readme(
        SUB_CATALOG, RANGES_ID,
        _readme_body_ranges(
            ranges_row_count, fy_vintage, ranges_component_counts,
            ranges_joint_count, ranges_bbox, area_stats, top_ranges,
        ),
    )
    _write_agents_md_ranges(
        ranges_row_count, fy_vintage, ranges_component_counts,
        ranges_joint_count, ranges_status_counts, n_repaired, area_stats,
        top_ranges, join_report, con,
    )
    con.close()

    touched = stac_lib.regenerate_links()
    doc_touched = stac_lib.regenerate_catalog_docs()
    log("mirta", f"regenerated child links in {len(touched)} catalog.json "
        f"file(s), collections tables in {len(doc_touched)} README.md "
        "file(s)")
    log("mirta", "build complete")


# --- Column docs ------------------------------------------------------------
_SHARED_DESCRIPTIONS = {
    "source_object_id": (
        "The FeatureServer's own OBJECTID for this row. Not a stable "
        "cross-release identifier -- it is an Esri service-internal "
        "row id -- and not usable to join this collection to "
        "`defense/mirta_ranges`/`mirta_installations`; see AGENTS.md for "
        "the measured join this catalog uses instead."
    ),
    "site_name": "The MIRTA site name (SITENAME in the source).",
    "feature_name": (
        "The MIRTA feature name (FEATURENAME in the source). Measured: "
        "identical to site_name for the large majority of rows in this "
        "release; kept as its own column because the source ships both."
    ),
    "component_code": (
        "DoD service reporting-component code (SITEREPORTINGCOMPONENT in "
        "the source), exactly as the FeatureServer's own coded-value "
        "domain spells it (case-significant, for example "
        "'armyNationalGuard')."
    ),
    "component": (
        "Derived. component_code decoded against the FeatureServer "
        "layer's own published domain, joined in at build time."
    ),
    "operational_status_code": (
        "MIRTA's own operational-status code (SITEOPERATIONALSTATUS in "
        "the source), lowercased. This release carries one code, "
        "'excs', that is absent from the layer's own published domain; "
        "kept as the raw code regardless."
    ),
    "operational_status": (
        "Derived. operational_status_code decoded against the "
        "FeatureServer layer's own published domain. NULL for a code "
        "the domain does not define (see operational_status_code)."
    ),
    "is_joint_base": (
        "Derived. Whether MIRTA flags this site as part of a joint base "
        "(ISJOINTBASE in the source, a yes/no/tbd code converted to a "
        "nullable boolean; 'tbd' becomes NULL, not false)."
    ),
    "is_firrma_site": (
        "Derived. Whether this site was released in a map supplementing "
        "a Foreign Investment Risk Review Modernization Act (FIRRMA) "
        "Real Estate Regulation (31 CFR Part 802) review (ISFIRRMASITE "
        "in the source, converted to a nullable boolean)."
    ),
    "is_cui": (
        "Derived. Whether this row's own detail is marked Controlled "
        "Unclassified Information (ISCUI in the source, converted to a "
        "nullable boolean). Measured: false for every row in this "
        "public release -- a true value would not be publicly "
        "releasable in the first place."
    ),
    "state": (
        "Two-letter state/territory postal code (STATENAMECODE in the "
        "source, uppercased)."
    ),
    "country": "Country code (COUNTRYNAME in the source). 'usa' for every row in this release.",
}


def _table_columns_installations(component_counts: list) -> list:
    cols = [
        {"name": name, "type": t, "description": _SHARED_DESCRIPTIONS[name]}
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
            "Derived. Census county GEOID (state FIPS + county FIPS), "
            "from a point-in-polygon spatial join against "
            "us-census-tiger county geometry at this catalog's pinned "
            "TIGER vintage (`tools/lib/tiger_join.py`'s `spatial_join`). "
            "NULL for a point that falls outside every TIGER county "
            "polygon; see AGENTS.md for the measured match count."
        ),
    })
    cols.append({
        "name": "state_geoid", "type": "string",
        "description": (
            "Derived. The first two characters of county_geoid (state "
            "FIPS). NULL wherever county_geoid is NULL."
        ),
    })
    cols.append({
        "name": "geometry", "type": "geometry",
        "description": "Point (WKB, OGC:CRS84), as the source ships it.",
    })
    cols.append({
        "name": "bbox", "type": "struct",
        "description": (
            "Derived. GeoParquet 1.1 bounding-box covering column (xmin, "
            "ymin, xmax, ymax); for a point it repeats the coordinates."
        ),
    })
    return cols


def _table_columns_ranges(component_counts: list) -> list:
    cols = [
        {"name": name, "type": t, "description": _SHARED_DESCRIPTIONS[name]}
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
            "EPSG:6933 (WGS 84 / NSIDC EASE-Grid 2.0 Global, a global "
            "equal-area projection) after repairing any invalid "
            "geometry. Not in the source, which ships only "
            "Shape__Area/Shape__Length in its own storage spatial "
            "reference (degrees); those two raw columns are dropped."
        ),
    })
    cols += [
        {"name": name, "type": t, "description": _SHARED_DESCRIPTIONS[name]}
        for name, t in [("state", "string"), ("country", "string")]
    ]
    cols.append({
        "name": "geometry", "type": "geometry",
        "description": (
            "Polygon or MultiPolygon (WKB, OGC:CRS84). 73 of this "
            "release's rows arrived topologically invalid and were "
            "repaired with a zero-width buffer before this file was "
            "written; see AGENTS.md."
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


# --- Descriptions / README / AGENTS.md -------------------------------------
def _component_line(component_counts: list) -> str:
    return ", ".join(f"{c:,} {(name or code)}" for name, code, c in component_counts[:6])


def _description_installations(
    row_count: int, fy_vintage: str, component_counts: list, joint_count: int,
) -> str:
    body = (
        f"DoD installation point locations from the FY{fy_vintage} "
        f"Military Installations, Ranges and Training Areas (MIRTA) "
        f"release, compiled by the [DISDI "
        f"Program](https://www.acq.osd.mil/eie/imr/rpid/disdi/index.html) "
        f"from the four Military Service Component headquarters: "
        f"{row_count:,} point rows ({_component_line(component_counts)} and "
        f"others), with service component, operational status, "
        f"joint-base/FIRRMA flags, and a `county_geoid` from a spatial "
        f"join to US Census TIGER counties. MIRTA documents itself as not a "
        f"complete list of DoD property, and its point and boundary "
        f"locations are for planning purposes, not legal or surveyed "
        f"parcel boundaries. See [`defense/mirta_ranges`](../mirta_ranges/README.md) "
        f"for the matching boundary polygons, and the "
        f"[AGENTS.md](AGENTS.md) guide for how the two collections join "
        f"(there is no shared ID) and for status-code quirks."
    )
    return meta_lib.render_description(
        meta_lib.load_metadata(SUB_CATALOG, INSTALLATIONS_ID), body,
    )


def _description_ranges(
    row_count: int, fy_vintage: str, component_counts: list,
    n_repaired: int, top_ranges: list,
) -> str:
    top = ", ".join(f"{name} ({area:,.0f} km2)" for name, area in top_ranges[:3])
    body = (
        f"DoD installation, range and training-area boundaries from the "
        f"FY{fy_vintage} Military Installations, Ranges and Training "
        f"Areas (MIRTA) release, compiled by the [DISDI "
        f"Program](https://www.acq.osd.mil/eie/imr/rpid/disdi/index.html) "
        f"from the four Military Service Component headquarters: "
        f"{row_count:,} boundary rows ({_component_line(component_counts)} "
        f"and others), with a derived area_km2 and the same component, "
        f"status and joint-base attributes as the point collection. The "
        f"largest boundaries by measured area are {top} -- the vast "
        f"Western test and training ranges this dataset is best known "
        f"for. {n_repaired} polygon(s) in this release arrived "
        f"topologically invalid and were repaired before this file was "
        f"written. MIRTA documents itself as not a complete list of DoD "
        f"property, and its boundaries are for planning purposes, not "
        f"legal or surveyed parcel boundaries. See "
        f"[`defense/mirta_installations`](../mirta_installations/README.md) "
        f"for the matching points, and the [AGENTS.md](AGENTS.md) guide "
        f"for how the two collections join (there is no shared ID)."
    )
    return meta_lib.render_description(
        meta_lib.load_metadata(SUB_CATALOG, RANGES_ID), body,
    )


def _readme_body_installations(
    row_count: int, fy_vintage: str, component_counts: list,
    joint_count: int, bbox: tuple, county_matched: int,
) -> str:
    rows = "\n".join(f"| {name or code} | {c:,} |" for name, code, c in component_counts)
    data_url = (
        "https://data.source.coop/portolan-mirrors/us-federal-data/"
        "defense/mirta_installations/mirta_installations.parquet"
    )
    county_matched_check = readme_lib.claim_check(
        "mirta-installations-county-matched",
        f"SELECT count(*) AS n FROM read_parquet('{data_url}') WHERE "
        f"county_geoid IS NOT NULL HAVING n != {county_matched};",
    )
    row_count_check = readme_lib.claim_check(
        "mirta-installations-row-count",
        f"SELECT count(*) AS n FROM read_parquet('{data_url}') HAVING n != {row_count};",
    )
    return f"""
DoD installation point locations from the **FY{fy_vintage}** [Military
Installations, Ranges and Training Areas
(MIRTA)](https://www.acq.osd.mil/eie/imr/rpid/disdi/index.html) release,
compiled by the DISDI Program from the four Military Service Component
headquarters: **{row_count:,} point rows**, with service reporting
component, operational status, joint-base/FIRRMA flags, and a
`county_geoid` from a spatial join to
[us-census-tiger]({tiger_catalog_url()}) counties
({county_matched:,} of {row_count:,} points matched).
{county_matched_check}
{row_count_check}

The [AGENTS.md](AGENTS.md) guide carries the measured join to
[`defense/mirta_ranges`](../mirta_ranges/README.md) (there is no shared ID
column), the TIGER county join's measured coverage, the undocumented
status code this release carries, and tested queries.

## What a row is

One row per MIRTA site point, by service reporting component:

| Component | Rows |
|---|---:|
{rows}

{joint_count:,} of these {row_count:,} points are flagged as part of a
joint base.

## Coverage

The spatial extent measured from the data is
[{bbox[0]:.4f}, {bbox[1]:.4f}, {bbox[2]:.4f}, {bbox[3]:.4f}] (lon/lat).
The FeatureServer item's own listing describes this coverage as
"Publicly releasable locations of DoD Sites in the 50 states, Puerto
Rico, and Guam." MIRTA's own description is explicit that "this list
does not necessarily represent a comprehensive collection of all
Department of Defense facilities," and its locations are for planning
purposes, not legal or surveyed parcel boundaries.

## Quick Start

```sql
INSTALL spatial; LOAD spatial;
SELECT site_name, component, operational_status, state
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_installations/mirta_installations.parquet')
LIMIT 10;
```

## Installations by component and state

```sql
SELECT state, component, count(*) AS installations
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_installations/mirta_installations.parquet')
GROUP BY state, component
ORDER BY installations DESC
LIMIT 10;
```

## Installations by county

```sql
SELECT county_geoid, count(*) AS installations
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_installations/mirta_installations.parquet')
WHERE county_geoid IS NOT NULL
GROUP BY county_geoid
ORDER BY installations DESC
LIMIT 10;
```

`county_geoid` joins directly to [us-census-tiger]({tiger_catalog_url()})
counties and to any other GEOID-keyed collection in this catalog pinned to
the same TIGER vintage (`economy/qcew_county`, `economy/bea_regional_accounts`).

## Suggested uses

{meta_lib.render_suggested_uses(meta_lib.load_metadata(SUB_CATALOG, INSTALLATIONS_ID))}

Beyond those attested uses: mapping installations by service component or
joint-base status; joining `county_geoid` to QCEW or BEA county data in
this same catalog for a local economic-impact study; combined with
[DMDC's own personnel-by-state
reports](https://dwp.dmdc.osd.mil/dwp/app/dod-data-reports/workforce-reports)
(a separate, non-joinable table -- see Limitations) for a state-level
personnel estimate.

## Limitations

The source's own description is explicit: "this list does not
necessarily represent a comprehensive collection of all Department of
Defense facilities." Point locations are for planning purposes; they
are not legal or surveyed parcel boundaries. MIRTA carries **no personnel
counts** at the installation level; do not infer one from this
collection. DMDC's own Defense Workforce reports publish personnel by
state as a separate, non-joinable table (no shared key). This release's
site names may lag a 2025 service rename: see AGENTS.md's measured
example. `county_geoid` is NULL for a point outside every TIGER county
polygon (for example a point in open water); see AGENTS.md for the
measured match count.
""".strip()


def _readme_body_ranges(
    row_count: int, fy_vintage: str, component_counts: list,
    joint_count: int, bbox: tuple, area_stats: tuple, top_ranges: list,
) -> str:
    rows = "\n".join(f"| {name or code} | {c:,} |" for name, code, c in component_counts)
    top_rows = "\n".join(f"| {name} | {area:,.0f} |" for name, area in top_ranges)
    area_min, area_median, area_max = area_stats
    area_min_text = "under 0.001 km²" if area_min < 0.001 else f"{area_min:.4f} km2"
    data_url = (
        "https://data.source.coop/portolan-mirrors/us-federal-data/"
        "defense/mirta_ranges/mirta_ranges.parquet"
    )
    row_count_check = readme_lib.claim_check(
        "mirta-ranges-row-count",
        f"SELECT count(*) AS n FROM read_parquet('{data_url}') HAVING n != {row_count};",
    )
    area_bounds_check = readme_lib.claim_check(
        "mirta-ranges-area-bounds",
        f"SELECT site_name, area_km2 FROM read_parquet('{data_url}') WHERE "
        f"area_km2 <= 0 OR area_km2 < {area_min} OR area_km2 > {area_max} LIMIT 10;",
    )
    return f"""
DoD installation, range and training-area boundaries from the
**FY{fy_vintage}** [Military Installations, Ranges and Training Areas
(MIRTA)](https://www.acq.osd.mil/eie/imr/rpid/disdi/index.html) release,
compiled by the DISDI Program from the four Military Service Component
headquarters: **{row_count:,} boundary rows**, with service reporting
component, operational status, joint-base flag, and a derived
`area_km2`.

The [AGENTS.md](AGENTS.md) guide carries the measured join to
[`defense/mirta_installations`](../mirta_installations/README.md) (there
is no shared ID column), why this collection carries no `county_geoid`,
and tested queries.

## What a row is

One row per MIRTA boundary polygon, by service reporting component:

| Component | Rows |
|---|---:|
{rows}

{joint_count:,} of these {row_count:,} boundaries are flagged as part of
a joint base. Measured area ranges from {area_min_text} to
{area_max:,.0f} km2 (median {area_median:.2f} km2) -- hundreds of small
sites alongside a handful of vast Western test and training ranges. The
five largest boundaries by measured area:

| Site | Area (km2) |
|---|---:|
{top_rows}
{row_count_check}
{area_bounds_check}

## Coverage

The spatial extent measured from the data is
[{bbox[0]:.4f}, {bbox[1]:.4f}, {bbox[2]:.4f}, {bbox[3]:.4f}] (lon/lat).
MIRTA's own description is explicit that "this list does not
necessarily represent a comprehensive collection of all Department of
Defense facilities," and its boundaries are for planning purposes, not
legal or surveyed parcel boundaries -- DISDI's own release notes ask
readers to check them for fitness before relying on them.

## Quick Start

```sql
INSTALL spatial; LOAD spatial;
SELECT site_name, component, round(area_km2) AS area_km2
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_ranges/mirta_ranges.parquet')
ORDER BY area_km2 DESC
LIMIT 10;
```

## Boundary area by component

```sql
SELECT component, count(*) AS sites, round(sum(area_km2)) AS total_km2
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_ranges/mirta_ranges.parquet')
GROUP BY component
ORDER BY total_km2 DESC;
```

## Suggested uses

{meta_lib.render_suggested_uses(meta_lib.load_metadata(SUB_CATALOG, RANGES_ID))}

Beyond those attested uses: mapping the footprint of the large Western
test and training ranges; overlaying these boundaries against land-use,
environmental or [us-census-tiger]({tiger_catalog_url()}) county layers
for a local impact analysis (run the cross-collection recipe in the
[defense README](../README.md), locally -- it is not published as a
pre-joined table).

## Limitations

MIRTA's own description is explicit that "this list does not
necessarily represent a comprehensive collection of all Department of
Defense facilities," and these boundaries are generalized for planning
purposes, not legal or surveyed parcel boundaries. This collection
carries no `county_geoid`: a large range
(see the table above) typically spans more than one county, and a
single-county join key would misrepresent it; see AGENTS.md for why this
catalog skips that join here rather than fabricating one. MIRTA carries
**no personnel counts**.
""".strip()


def _render_join_section(join_report: dict) -> str:
    j = join_report
    return f"""## Keys between the two MIRTA collections

MIRTA ships no column that reliably joins a point in
`mirta_installations` to its boundary in `mirta_ranges`. Two columns look
like identifiers and are not: `MIRTALOCATIONSIDPK` ("Primary Key
Identifier") is blank on every one of the {j['pts_rows']:,} point rows and
every one of the {j['poly_rows']:,} boundary rows in this release; `SDSID`
(a GUID) is NULL on nearly every row of both. `OBJECTID` is present and
unique within each layer, but it is an Esri service-internal row id with
no guarantee of stability across a future release, and the two layers do
not share it.

The best available join is `site_name`, measured directly against this
release:

- **Name match**: {j['name_match']:,} of {j['pts_unique_names']:,} unique
  point site names ({j['name_match'] / j['pts_unique_names'] * 100:.1f}%)
  have an exact (case-insensitive) match among
  {j['poly_unique_names']:,} unique boundary site names.
  {j['pts_name_only_count']} point name(s) have no boundary counterpart
  (examples: {", ".join(j['pts_name_only_examples'][:5])}), and
  {j['poly_name_only_count']} boundary name(s) have no point counterpart
  (examples: {", ".join(j['poly_name_only_examples'][:5])}) -- mostly Army
  Reserve centers and similar sites MIRTA maps as a boundary with no
  matching point.
- **Spatial join**: a point-in-polygon join independently matches
  {j['spatial_matched_points']:,} of {j['pts_rows']:,} distinct point rows
  to at least one boundary, as {j['spatial_matched_pairs']:,}
  point-boundary pairs ({j['spatial_matched_pairs']} exceeds
  {j['spatial_matched_points']} because some points sit inside more than
  one overlapping boundary); {j['spatial_same_name']:,} of those
  point-boundary pairs share the point's own `site_name`, consistent with
  the name-based join above.

A query joining the two collections should use `site_name` (exact,
case-insensitive match) or a point-in-polygon spatial join -- never
`OBJECTID`, `MIRTALOCATIONSIDPK` or `SDSID`.
"""


def _write_agents_md_installations(
    row_count: int, fy_vintage: str, component_counts: list,
    joint_count: int, status_counts: list, state_counts: list,
    join_report: dict, county_report: dict, con,
) -> None:
    data_url = (
        "https://data.source.coop/portolan-mirrors/us-federal-data/"
        "defense/mirta_installations/mirta_installations.parquet"
    )
    state_rows = "\n".join(f"| {s} | {c:,} |" for s, c in state_counts)
    n_undecoded = sum(c for code, name, c in status_counts if name is None)
    n_cavazos = con.execute(
        "SELECT count(*) FROM ti WHERE lower(site_name) = 'fort cavazos'"
    ).fetchone()[0]
    n_hood = con.execute(
        "SELECT count(*) FROM ti WHERE lower(site_name) = 'fort hood'"
    ).fetchone()[0]
    text = f"""# Agent guide: MIRTA installations

Points, one row per DoD installation site MIRTA's "DoD Sites - Point"
layer carries ({row_count:,} rows, FY{fy_vintage} release). GeoParquet
1.1, WKB point geometry in OGC:CRS84, a `bbox` covering column,
Hilbert-sorted, zstd. Public domain (US government work); see
[metadata.yaml](https://github.com/portolan-mirrors/us-federal-data/blob/main/catalog/defense/mirta_installations/.portolan/metadata.yaml) for the separate CC BY 4.0 fact
about a different, decommissioned Esri-hosted copy of this dataset.

Data: `{data_url}`

{_render_join_section(join_report)}

## County and state join (TIGER spatial join)

`county_geoid` and `state_geoid` come from a point-in-polygon spatial
join against US Census TIGER county geometry
(`tools/lib/tiger_join.py`'s `spatial_join`), at this catalog's pinned
TIGER vintage ({county_report['tiger_vintage']}), measured directly
against this release: {county_report['matched']:,} of
{county_report['points']:,} points matched a TIGER county
({county_report['no_geometry']} point(s) had no geometry to join,
{county_report['unmatched']['count']} fell outside every county
polygon{', examples: ' + ', '.join(county_report['unmatched']['examples'][:5]) if county_report['unmatched']['examples'] else ''},
and {county_report['multi_match']} matched more than one polygon --
this builder keeps the first match for those). `county_geoid` joins
directly to [us-census-tiger]({tiger_catalog_url()}) and to any other
GEOID-keyed collection in this catalog pinned to the same vintage
(`economy/qcew_county`, `economy/bea_regional_accounts`).
`mirta_ranges` carries no equivalent column; see that collection's own
AGENTS.md for why a polygon-to-county join needs a crosswalk, not a
single column.

## Quirks a query will hit

- **{n_undecoded} row(s)** carry `operational_status_code = 'excs'`,
  which is not in the FeatureServer layer's own published coded-value
  domain (`act`, `care`, `clsd`, `disp`, `envh`, `semi`, `tba`).
  `operational_status` is NULL for these rows rather than a guessed
  label.
- `ISJOINTBASE`/`ISFIRRMASITE`/`ISCUI` mix casing in the raw source
  ("No" and "no" for the same value); this builder lowercases all three
  before converting to a nullable boolean (`tbd` becomes NULL, not
  false). A query filtering on the *raw* FeatureServer export directly
  (bypassing this catalog) needs a case-insensitive comparison; this
  collection's own `is_joint_base`/`is_firrma_site`/`is_cui` columns do
  not.
- 2025 Army base renames may lag in the source: measured directly,
  {n_cavazos} row(s) in this release carry `site_name = 'Fort Cavazos'`
  and {n_hood} carry `'Fort Hood'`. This collection reproduces whatever
  name the source carries as of each build, without editorializing.
- `component_code` is case-significant (`armyNationalGuard`, not
  `armynationalguard`); do not lowercase it before comparing to the
  values in the Quirks recipes below.
- No installation in this release carries `component_code` `ussf`
  (Space Force) or `uscg` (Coast Guard), though both codes exist in the
  FeatureServer's own domain -- a measured absence in this release, not
  a limitation of this catalog's schema.

## Recipes (all run against this release's output)

Installations by component, top 5:

```sql
SELECT component, count(*) AS installations
FROM read_parquet('{data_url}')
GROUP BY component ORDER BY installations DESC LIMIT 5;
```

Joint bases:

```sql
SELECT site_name, component, state
FROM read_parquet('{data_url}')
WHERE is_joint_base
ORDER BY site_name;
```

Result: {joint_count:,} joint-base installation(s).

Installations by state, top 5:

```sql
SELECT state, count(*) AS installations
FROM read_parquet('{data_url}')
GROUP BY state ORDER BY installations DESC LIMIT 5;
```

Result:

| State | Installations |
|---|---:|
{state_rows}

Spatial join to the matching boundary (point-in-polygon, local files):

```sql
INSTALL spatial; LOAD spatial;
SELECT i.site_name, r.area_km2
FROM read_parquet('{data_url}') i
JOIN read_parquet('{data_url.replace("mirta_installations", "mirta_ranges")}') r
  ON ST_Within(i.geometry, r.geometry)
ORDER BY i.site_name
LIMIT 10;
```

## How this file was built

`tools/build_mirta.py` queries both MIRTA FeatureServer layers directly
(`{POINTS_LAYER_URL}` for this collection), decodes `component_code`/
`operational_status_code` against the layer's own published coded-value
domains (never hand-transcribed), converts the three yes/no/tbd flag
columns to nullable booleans, then runs `gpio sort hilbert --add-bbox
--geoparquet-version 1.1 --compression zstd`. Tiling:

```
tylertoo tiles mirta_installations.parquet mirta_installations.pmtiles --layer-name installations --max-zoom auto:12 --name "MIRTA installations" --description "DoD installation point locations from MIRTA, by component, operational status and joint-base flag" --attribution "DoD DISDI MIRTA (public domain)" --no-density-drop --point-thinning 1 --include-property site_name --include-property component_code --include-property component --include-property operational_status_code --include-property operational_status --include-property is_joint_base --include-property is_firrma_site --include-property state
```

## Related collections

- [`defense/mirta_ranges`](../mirta_ranges/AGENTS.md): the matching
  boundary polygons, same release, no shared ID (see Keys above).
- [us-census-tiger]({tiger_catalog_url()}): the planned target for a
  future county spatial join.
- [DMDC Defense Workforce
  reports](https://dwp.dmdc.osd.mil/dwp/app/dod-data-reports/workforce-reports):
  personnel by state, a companion table this collection does not join to
  by any shared key.
"""
    (INSTALL_DIR / "AGENTS.md").write_text(text.strip() + "\n")


def _write_agents_md_ranges(
    row_count: int, fy_vintage: str, component_counts: list,
    joint_count: int, status_counts: list, n_repaired: int,
    area_stats: tuple, top_ranges: list, join_report: dict, con,
) -> None:
    data_url = (
        "https://data.source.coop/portolan-mirrors/us-federal-data/"
        "defense/mirta_ranges/mirta_ranges.parquet"
    )
    n_undecoded = sum(c for code, name, c in status_counts if name is None)
    top_rows = "\n".join(f"| {name} | {area:,.0f} |" for name, area in top_ranges)
    n_multipart = con.execute(
        "SELECT count(*) FROM ("
        "  SELECT lower(site_name) AS n, count(*) c FROM tr GROUP BY 1 HAVING c > 1"
        ")"
    ).fetchone()[0]
    text = f"""# Agent guide: MIRTA ranges

Polygons, one row per DoD installation/range/training-area boundary
MIRTA's "DoD Sites - Boundary" layer carries ({row_count:,} rows,
FY{fy_vintage} release). GeoParquet 1.1, WKB (Multi)Polygon geometry in
OGC:CRS84, a `bbox` covering column, Hilbert-sorted, zstd. Public domain
(US government work); see [metadata.yaml](https://github.com/portolan-mirrors/us-federal-data/blob/main/catalog/defense/mirta_ranges/.portolan/metadata.yaml) for
the separate CC BY 4.0 fact about a different, decommissioned
Esri-hosted copy of this dataset.

Data: `{data_url}`

{_render_join_section(join_report)}

## No county_geoid on this collection

Unlike a point, a MIRTA boundary often spans more than one county: the
five largest boundaries in this release alone cover thousands of square
kilometers each --

| Site | Area (km2) |
|---|---:|
{top_rows}

-- and a county-keyed table expects one `county_geoid` per row. Picking
the county that happens to contain a polygon's centroid would silently
misrepresent a multi-county range as a single-county site, and this
catalog's own convention (`catalog/AGENTS.md`) is a measured join, never
an invented one. This collection skips `county_geoid` rather than
fabricate it. The correct join is many-to-many (one range to every county
it overlaps), which needs a crosswalk table, not a single column; no
collection in this catalog has built that pattern yet. Do it yourself,
locally, with a spatial overlay against
[us-census-tiger]({tiger_catalog_url()}) counties -- the recipe below.

## Quirks a query will hit

- **{n_repaired} polygon(s)** in this release arrived topologically
  invalid (self-intersections) and were repaired with a zero-width
  buffer before this file was written. The repair can change a
  polygon's exact vertices at the self-intersection; it does not change
  which site a polygon represents.
- **{n_undecoded} row(s)** carry `operational_status_code = 'excs'`,
  absent from the point layer's published domain, which this builder
  also uses to decode the boundary layer (the boundary layer's own
  FeatureServer field publishes no coded-value domain at all);
  `operational_status` is NULL for these rows (see the installations
  collection's AGENTS.md for the same quirk on the point layer).
- **{n_multipart} site name(s)** have more than one boundary row in this
  release. Some are legitimate multi-part sites (Joint Base
  McGuire-Dix-Lakehurst's two rows have different measured areas, one
  per component installation); at least three (MCRD San Diego, NG Camp
  Fogarty Tng Site, NG MTA Limestone Hills) are byte-identical duplicate
  rows in the source. This catalog mirrors the source as published,
  including the duplicates, rather than silently deduplicating it.
- `area_km2` is computed in EPSG:6933 (a global equal-area projection),
  not the source's own `Shape__Area` (dropped): that column is in the
  service's storage spatial reference, degrees, which is not an area
  unit at all.
- `component_code` is case-significant (`armyNationalGuard`, not
  `armynationalguard`).

## Recipes (all run against this release's output)

The five largest boundaries:

```sql
SELECT site_name, component, round(area_km2) AS area_km2
FROM read_parquet('{data_url}')
ORDER BY area_km2 DESC LIMIT 5;
```

Result:

| Site | Area (km2) |
|---|---:|
{top_rows}

Boundary area by component:

```sql
SELECT component, round(sum(area_km2)) AS total_km2
FROM read_parquet('{data_url}')
GROUP BY component ORDER BY total_km2 DESC;
```

Joint-base boundaries:

```sql
SELECT site_name, round(area_km2) AS area_km2
FROM read_parquet('{data_url}')
WHERE is_joint_base
ORDER BY area_km2 DESC;
```

Result: {joint_count:,} joint-base boundary row(s).

Cross-collection recipe: ranges overlapping counties, joined to the 2026
TIGER county file that
[us-census-tiger](https://parquetry.geomermaids.com/census/catalog/tiger-2026-substategeo/county/collection.json)
publishes. This catalog publishes no pre-joined table; see "No
county_geoid" above. The county file declares NAD83 (EPSG:4269) and this
collection declares OGC:CRS84, and DuckDB refuses to compare the two.
`ST_SetCRS` relabels the county geometry without moving a coordinate, so
the join treats the two datums as equal:

```sql
INSTALL spatial; LOAD spatial;
SELECT r.site_name, c.GEOID AS county_geoid, c.NAMELSAD AS county
FROM read_parquet('{data_url}') r
JOIN read_parquet('https://parquetry.geomermaids.com/census/tiger/2026/substategeo/county.parquet') c
  ON ST_Intersects(r.geometry, ST_SetCRS(c.geometry, 'OGC:CRS84'))
ORDER BY r.site_name, county_geoid;
```

## How this file was built

`tools/build_mirta.py` queries both MIRTA FeatureServer layers directly
(`{BOUNDARY_LAYER_URL}` for this collection), decodes `component_code`/
`operational_status_code` against the layer's own published coded-value
domains, repairs invalid geometry with a zero-width buffer, computes
`area_km2` in EPSG:6933, then runs `gpio sort hilbert --add-bbox
--geoparquet-version 1.1 --compression zstd`. Tiling:

```
tylertoo tiles mirta_ranges.parquet mirta_ranges.pmtiles --layer-name ranges --max-zoom auto:12 --name "MIRTA ranges" --description "DoD installation, range and training-area boundaries from MIRTA, by component, operational status and area" --attribution "DoD DISDI MIRTA (public domain)" --collapse --polygon-visibility 0 --include-property site_name --include-property component_code --include-property component --include-property operational_status_code --include-property operational_status --include-property is_joint_base --include-property area_km2 --include-property state
```

## Related collections

- [`defense/mirta_installations`](../mirta_installations/AGENTS.md): the
  matching point locations, same release, no shared ID (see Keys above).
- [us-census-tiger]({tiger_catalog_url()}): the overlay target for the
  local cross-collection recipe above.
"""
    (RANGES_DIR / "AGENTS.md").write_text(text.strip() + "\n")


if __name__ == "__main__":
    import sys

    if "--docs-only" in sys.argv:
        docs()
    else:
        build()
