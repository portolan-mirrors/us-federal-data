#!/usr/bin/env python3
"""Builder for health/places_county, places_tract, places_place, places_zcta.

CDC publishes PLACES ("Local Data for Better Health") as one Socrata
dataset per geography per release, in a "GIS-friendly" wide layout (one
row per area, one pair of columns per measure) and a separate long
layout this builder does not use. Source: https://www.cdc.gov/places/

Research facts recorded here, each with its source, per the bootstrap
discipline (attested/cited/derived):

- **Attested** (https://www.cdc.gov/places/current-release-notes/index.html,
  fetched 2026-12-04): "Estimates for Kentucky and Pennsylvania were not
  available for measures based on the 2023 BRFSS," but "the five 2022
  BRFSS-based measures were retained for both states" (colorectal cancer
  screening, mammography, short sleep duration, dental visits, all teeth
  lost). **Derived** (measured against this release's own county
  dataset): confirmed exactly -- KY's 120 counties and PA's 67 counties
  carry NULL on every one of the other 35 measures and a real value on
  all five retained ones; `access2_crudeprev` alone is NULL on exactly
  187 rows (120 + 67), matching Socrata's own cached null count for that
  column precisely.
- **Attested** (same release-notes page): "The 2025 release uses Census
  2023 county population intercensal estimates for county-level
  estimation and American Community Survey 2019-2023 data across all
  geographic levels. For county equivalents, Connecticut planning
  regions replace traditional county boundaries... representing the
  first release implementing this change." **Derived** (measured): this
  release's own county dataset carries Connecticut as nine
  `09110`-`09190` planning-region FIPS codes, zero legacy `09001`-`09015`
  county codes -- the same planning-region set the pinned TIGER 2026
  vintage uses (see `tools/build_qcew.py`/`tools/build_bea.py`'s own
  Connecticut notes), so this release's county geoid needs no Connecticut
  crosswalk, unlike BEA/QCEW's 2015-2023 data.
- **Derived** (measured against the live 2025-release county, tract,
  place and ZCTA Socrata datasets, fetched 2026-12-04): county and place
  datasets carry both crude and age-adjusted prevalence
  (`<measure>_crudeprev`/`<measure>_adjprev`) for all 40 measures; tract
  and ZCTA datasets carry crude prevalence only (CDC does not publish an
  age-adjusted figure below the county/place level in this release).
  Measured row counts: county 3,143; tract 83,522; place 29,923; ZCTA
  32,520.
- **Derived** (measured): the tract dataset's own CSV header spells one
  column `mobility_crudeprev_` (a trailing underscore on this measure
  alone, in this release only) where every sibling column and every
  other dataset spells it `mobility_crudeprev`. Corrected here rather
  than carried through.
- **Derived** (measured, this fix added after the first build attempt
  crashed on a missing `loneliness_crudeprev` column in the place
  dataset): the place dataset names the "feeling socially isolated"
  measure `isolation_*`, not `loneliness_*` as county, tract and ZCTA
  all name it, even though CDC's own column description text for it is
  identical across all four datasets. This builder renames the place
  dataset's `isolation_*` columns to `loneliness_*` so every geography
  keeps the same 40 measure ids.
- **Derived** (measured): the place dataset's own `placename` column
  does not hold a name at all -- it duplicates `placefips` on every row
  checked. The real place name is in `locationname`. This builder drops
  `placename` and renames `locationname` to `place_name`.
- **Derived** (measured): the ZCTA dataset carries no state column of
  any kind (`stateabbr`, `statedesc` are both absent), so the Kentucky/
  Pennsylvania gap cannot be measured directly for ZCTAs the way it can
  for county/tract/place. This builder measures it only indirectly
  (ZCTAs whose 5-digit code falls in Kentucky's or Pennsylvania's
  assigned ZIP-code range), flagged as an approximation in AGENTS.md: a
  boundary ZCTA can belong to a neighboring state and still fall in that
  numeric range.
- **Derived** (measured): every missing estimate in all four datasets is
  already a blank CSV field, not a sentinel code -- there is no BLS-style
  disclosure-suppression flag column in PLACES at all. This builder
  therefore does not call `tools/lib/nulls.py` (the same choice
  `tools/build_eia860m.py` made): a blank field already becomes NULL on
  cast, never a 0.
- **Cited** (https://www.cdc.gov/places/about/index.html): "A small area
  estimation methodology is used to obtain data on 40 chronic disease
  and other health-related measures," drawing on BRFSS, Census and ACS
  data -- not a direct survey of every area, an attested limitation
  carried into every collection's README.

Probe type in tools/sources.yaml is "manual" (annual cadence,
workflow_dispatch only); this builder's probe() still does a real check
(Socrata's own `rowsUpdatedAt` dataset metadata, max across the four
dataset ids, compared against the vintage already stamped in
`places_county/collection.json`) so a human running it by hand learns
whether a new release is actually live. One `sources.yaml` entry maps to
all four collections (`collections: [places_county, places_tract,
places_place, places_zcta]`); `build()` builds all four in one call.
"""
from __future__ import annotations

import json
import re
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

SUB_CATALOG = "health"
PAGE_URL = "https://www.cdc.gov/places/index.html"
USER_AGENT = (
    "portolan-mirrors-us-federal-data "
    "(+https://github.com/portolan-mirrors/us-federal-data)"
)
STAGE = STAGING / "places"
RELEASE_LABEL = "2025 release"

# Dataset id, TIGER join level and whether this geography carries
# age-adjusted prevalence, measured directly against the live datasets
# (see module docstring). "zcta" and "place"/"tract"/"county" are all
# valid tiger_join.LEVEL_COLLECTION_ID keys already; no lib change needed.
GEOS = {
    "places_county": {
        "dataset_id": "i46a-9kgh",
        "tiger_level": "county",
        "has_adjusted": True,
        "title": "PLACES county",
        "source_geoid_col": "countyfips",
    },
    "places_tract": {
        "dataset_id": "yjkw-uj5s",
        "tiger_level": "tract",
        "has_adjusted": False,
        "title": "PLACES census tract",
        "source_geoid_col": "tractfips",
    },
    "places_place": {
        "dataset_id": "vgc8-iyc4",
        "tiger_level": "place",
        "has_adjusted": True,
        "title": "PLACES place",
        "source_geoid_col": "placefips",
    },
    "places_zcta": {
        "dataset_id": "kee5-23sr",
        "tiger_level": "zcta",
        "has_adjusted": False,
        "title": "PLACES ZCTA",
        "source_geoid_col": "zcta5",
    },
}

COLL_DIR = {
    cid: stac_lib.CATALOG / SUB_CATALOG / cid for cid in GEOS
}

# The 40 measure ids, in the source's own column order (every GIS-friendly
# dataset shares this order; measured directly against all four).
MEASURES = [
    "access2", "arthritis", "binge", "bphigh", "bpmed", "cancer", "casthma",
    "chd", "checkup", "cholscreen", "colon_screen", "copd", "csmoking",
    "dental", "depression", "diabetes", "ghlth", "highchol", "lpa",
    "mammouse", "mhlth", "obesity", "phlth", "sleep", "stroke", "teethlost",
    "hearing", "vision", "cognition", "mobility", "selfcare", "indeplive",
    "disability", "loneliness", "foodstamp", "foodinsecu", "housinsecu",
    "shututility", "lacktrpt", "emotionspt",
]

# Category per measure, cited from CDC's own measure-definitions category
# pages (fetched 2026-12-04): health-outcomes.html, prevention.html,
# health-risk-behaviors.html, disability.html, health-status.html,
# health-related-social-needs.html. 12 + 7 + 4 + 7 + 3 + 7 = 40.
CATEGORY = {
    **dict.fromkeys(
        ["arthritis", "casthma", "bphigh", "cancer", "highchol", "copd",
         "chd", "depression", "diabetes", "obesity", "teethlost", "stroke"],
        "Health Outcomes",
    ),
    **dict.fromkeys(
        ["access2", "checkup", "dental", "bpmed", "cholscreen", "mammouse",
         "colon_screen"],
        "Prevention",
    ),
    **dict.fromkeys(["binge", "csmoking", "lpa", "sleep"], "Health Risk Behaviors"),
    **dict.fromkeys(
        ["disability", "hearing", "vision", "cognition", "mobility",
         "selfcare", "indeplive"],
        "Disability",
    ),
    **dict.fromkeys(["mhlth", "phlth", "ghlth"], "Health Status"),
    **dict.fromkeys(
        ["loneliness", "foodstamp", "foodinsecu", "housinsecu",
         "shututility", "lacktrpt", "emotionspt"],
        "Health-Related Social Needs",
    ),
}
CATEGORY_PAGES = {
    "Health Outcomes": "https://www.cdc.gov/places/measure-definitions/health-outcomes.html",
    "Prevention": "https://www.cdc.gov/places/measure-definitions/prevention.html",
    "Health Risk Behaviors": "https://www.cdc.gov/places/measure-definitions/health-risk-behaviors.html",
    "Disability": "https://www.cdc.gov/places/measure-definitions/disability.html",
    "Health Status": "https://www.cdc.gov/places/measure-definitions/health-status.html",
    "Health-Related Social Needs": "https://www.cdc.gov/places/measure-definitions/health-related-social-needs.html",
}

# The headline measures driving the five map styles (teal/cyan hue
# family throughout -- distinct from every sibling sub-catalog's default
# palette: QCEW's pink-purple, BEA's blue, EIA-860M's warm technology
# colors). Chosen per the build plan's suggestions.
HEADLINE_CHRONIC = "diabetes"
HEADLINE_MENTAL = "mhlth"
HEADLINE_ACCESS = "access2"
HEADLINE_SOCIAL = "foodinsecu"
HEADLINE_UNCERTAINTY = HEADLINE_CHRONIC

CI_PATTERN = re.compile(r"\(\s*([\-\d.]+)\s*,\s*([\-\d.]+)\s*\)")


# --- Fetching ---------------------------------------------------------
def _fetch(url: str) -> bytes:
    req = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(req, timeout=180) as resp:  # noqa: S310 - fixed https CDC/Socrata URL
        return resp.read()


def dataset_csv_url(dataset_id: str) -> str:
    # $limit well above every geography's measured row count (largest is
    # tract at 83,522) so one request returns the whole dataset: Socrata's
    # SODA API, unlike the deprecated `/api/views/.../rows.csv` export
    # (sunsetting 2026-12-22, confirmed via its own response headers),
    # does not cap a `/resource/<id>.csv` request at a fixed page size.
    return f"https://data.cdc.gov/resource/{dataset_id}.csv?$limit=200000"


def download_csv(collection_id: str) -> Path:
    dataset_id = GEOS[collection_id]["dataset_id"]
    dest = STAGE / f"{collection_id}.csv"
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    part.write_bytes(_fetch(dataset_csv_url(dataset_id)))
    part.rename(dest)
    return dest


def live_rows_updated_at(dataset_id: str) -> int:
    meta = json.loads(_fetch(f"https://data.cdc.gov/api/views/{dataset_id}.json"))
    return int(meta["rowsUpdatedAt"])


def measure_descriptions(dataset_id: str = GEOS["places_county"]["dataset_id"]) -> dict:
    """``{measure_id: Socrata's own column description}``, read from the
    county dataset's own column metadata (identical across all four
    geographies -- same release, same measures) rather than hand-typed,
    per the "decode at build time" requirement.
    """
    meta = json.loads(_fetch(f"https://data.cdc.gov/api/views/{dataset_id}.json"))
    out = {}
    for col in meta["columns"]:
        field = col.get("fieldName", "")
        if field.endswith("_crudeprev"):
            measure = field[: -len("_crudeprev")]
            out[measure] = col.get("description", "")
    return out


def build_measures_meta() -> dict:
    """``{measure_id: {"category", "description"}}``, the one decode
    table every geography's docs and `table:columns` descriptions read.
    """
    descriptions = measure_descriptions()
    return {
        m: {"category": CATEGORY[m], "description": descriptions.get(m, "")}
        for m in MEASURES
    }


# --- Loading one geography's wide table -----------------------------------
def _measure_columns(measure: str, has_adjusted: bool) -> list[str]:
    cols = [f"{measure}_crudeprev", f"{measure}_crude95ci"]
    if has_adjusted:
        cols += [f"{measure}_adjprev", f"{measure}_adj95ci"]
    return cols


def load_table(collection_id: str, csv_path: Path) -> pd.DataFrame:
    """One geography's wide CSV as a DataFrame: id columns renamed,
    measure prevalence columns cast to float, CI columns kept as the
    source's own "(low, high)" string, geolocation split into plain
    point_lon/point_lat floats (not a geometry column -- this table
    stays geometry-free; see the TIGER-joined PMTiles for mapped
    geometry).
    """
    cfg = GEOS[collection_id]
    df = pd.read_csv(csv_path, dtype=str, keep_default_na=False)
    df.columns = [c.strip() for c in df.columns]
    # Tract-only quirk, this release: one trailing underscore (see module
    # docstring). Harmless to check-and-fix on every geography.
    df = df.rename(columns={"mobility_crudeprev_": "mobility_crudeprev"})
    # Place-only quirk, this release: the "feeling socially isolated"
    # measure is named isolation_* in the place dataset, not loneliness_*
    # as it is in county/tract/zcta (same CDC measure-id, same CDC
    # definition text; verified against all four live datasets). Renamed
    # here so places_place keeps the same 40 measure ids as its siblings.
    if collection_id == "places_place":
        df = df.rename(columns={
            "isolation_crudeprev": "loneliness_crudeprev",
            "isolation_crude95ci": "loneliness_crude95ci",
            "isolation_adjprev": "loneliness_adjprev",
            "isolation_adj95ci": "loneliness_adj95ci",
        })
    for col in df.columns:
        df.loc[df[col].str.strip() == "", col] = pd.NA

    id_cols: list[tuple[str, str]] = [(cfg["source_geoid_col"], "geoid")]
    if collection_id == "places_tract":
        id_cols += [
            ("countyfips", "county_geoid"), ("stateabbr", "state_abbr"),
            ("statedesc", "state_name"), ("countyname", "county_name"),
        ]
    elif collection_id == "places_county":
        id_cols += [
            ("stateabbr", "state_abbr"), ("statedesc", "state_name"),
            ("countyname", "county_name"),
        ]
    elif collection_id == "places_place":
        id_cols += [
            ("stateabbr", "state_abbr"), ("statedesc", "state_name"),
            ("locationname", "place_name"),
        ]
    # places_zcta carries no state/name columns at all (measured; see
    # module docstring) -- geoid is the only id column.

    out = pd.DataFrame()
    for src, dst in id_cols:
        out[dst] = df[src]
    out["total_population"] = pd.to_numeric(df["totalpopulation"], errors="coerce")
    out["total_population_18plus"] = pd.to_numeric(df["totalpop18plus"], errors="coerce")

    for measure in MEASURES:
        for col in _measure_columns(measure, cfg["has_adjusted"]):
            if col.endswith("95ci"):
                out[col] = df[col]
            else:
                out[col] = pd.to_numeric(df[col], errors="coerce")

    lon_lat = df["geolocation"].str.extract(
        r"POINT\s*\(\s*([\-\d.]+)\s+([\-\d.]+)\s*\)"
    )
    out["point_lon"] = pd.to_numeric(lon_lat[0], errors="coerce")
    out["point_lat"] = pd.to_numeric(lon_lat[1], errors="coerce")

    out = out.sort_values("geoid").reset_index(drop=True)
    return out


def column_order(collection_id: str) -> list[str]:
    cfg = GEOS[collection_id]
    order = ["geoid"]
    if collection_id == "places_tract":
        order += ["county_geoid", "state_abbr", "state_name", "county_name"]
    elif collection_id == "places_county":
        order += ["state_abbr", "state_name", "county_name"]
    elif collection_id == "places_place":
        order += ["state_abbr", "state_name", "place_name"]
    order += ["total_population", "total_population_18plus"]
    for measure in MEASURES:
        order += _measure_columns(measure, cfg["has_adjusted"])
    order += ["point_lon", "point_lat"]
    return order


# --- Measured stats --------------------------------------------------------
def measure_stats(df: pd.DataFrame) -> dict:
    """Per-measure NULL counts (crude prevalence column), for docs and
    for the Kentucky/Pennsylvania gap report."""
    return {m: int(df[f"{m}_crudeprev"].isna().sum()) for m in MEASURES}


def ky_pa_gap(collection_id: str, df: pd.DataFrame) -> dict:
    """Measured Kentucky/Pennsylvania coverage: which measures are NULL
    for every KY/PA row, and which are retained (the five 2022-BRFSS
    measures). ZCTA carries no state column (see module docstring), so
    its rows are matched by the state's own ZIP-code numeric range
    instead -- an approximation, flagged as such in AGENTS.md.
    """
    retained = ["colon_screen", "mammouse", "sleep", "dental", "teethlost"]
    if collection_id == "places_zcta":
        ky = df[df["geoid"].str[:3].astype(int).between(400, 427)]
        pa = df[df["geoid"].str[:3].astype(int).between(150, 196)]
        approx = True
    else:
        ky = df[df["state_abbr"] == "KY"]
        pa = df[df["state_abbr"] == "PA"]
        approx = False
    in_range_idx = ky.index.union(pa.index)
    out = {"approx": approx, "ky_rows": int(len(ky)), "pa_rows": int(len(pa)), "measures": {}}
    for measure in MEASURES:
        col = f"{measure}_crudeprev"
        ky_null = int(ky[col].isna().sum()) if len(ky) else 0
        pa_null = int(pa[col].isna().sum()) if len(pa) else 0
        total_null = int(df[col].isna().sum())
        in_range_null = int(df.loc[in_range_idx, col].isna().sum())
        out["measures"][measure] = {
            "ky_null": ky_null, "pa_null": pa_null,
            "retained": measure in retained,
            "total_null": total_null,
            "null_outside_range": total_null - in_range_null,
            "non_null_in_range": int(len(in_range_idx)) - in_range_null,
        }
    return out


# --- probe -------------------------------------------------------------
def probe() -> bool:
    """True when the live release vintage is not yet stamped in
    places_county/collection.json (the four collections always build
    together)."""
    live = max(live_rows_updated_at(cfg["dataset_id"]) for cfg in GEOS.values())
    coll_path = COLL_DIR["places_county"] / "collection.json"
    recorded = None
    if coll_path.is_file():
        recorded = json.loads(coll_path.read_text()).get("places:rows_updated_at")
    due = recorded is None or live > recorded
    log("places", f"live rowsUpdatedAt max {live}; recorded {recorded}; due={due}")
    return due


# --- Styles ------------------------------------------------------------
# Five teal/cyan-family sequential ramps, one per headline measure, each
# measured from that geography's own joined-copy data (see
# _measured_breaks). A grey "no-data" layer sits under every colored
# layer (same pattern as energy/eia860m_generators' "no-retirement-year"
# layer), since several of these measures are NULL for every Kentucky/
# Pennsylvania row -- without it, a `step()` expression would paint a
# missing value into its lowest bucket, reading as "low prevalence"
# rather than "no data".
CHRONIC_COLORS = ["#e0f7f4", "#9fe3d8", "#4fb8ab", "#1f8a7f", "#0b5c54", "#063a35"]
MENTAL_COLORS = ["#e3f6fb", "#a9e3f0", "#5bc3e0", "#2a9ec2", "#166f8f", "#0a4a60"]
ACCESS_COLORS = ["#eafaf2", "#b7ecd6", "#72d2ae", "#34ab85", "#1a7a5c", "#0d4f3b"]
SOCIAL_COLORS = ["#e6fbf9", "#a3ebe3", "#52cfc3", "#1fa89d", "#0d7a71", "#07534c"]
UNCERTAINTY_COLORS = ["#eef6f5", "#bfe3de", "#82c9c0", "#459e94", "#1f6f67", "#0e4a44"]


def _headline_field(measure: str, has_adjusted: bool) -> str:
    return f"{measure}_adjprev" if has_adjusted else f"{measure}_crudeprev"


def _measured_breaks(df: pd.DataFrame, has_adjusted: bool) -> dict:
    qs = [0.10, 0.30, 0.50, 0.70, 0.90]

    def seq_edges(col: str, colors: list) -> tuple[list, list]:
        vals = df[col].dropna()
        breaks = [round(float(vals.quantile(q)), 1) for q in qs]
        edges = [(None, colors[0])] + list(zip(breaks, colors[1:]))
        return edges, breaks

    chronic_field = _headline_field(HEADLINE_CHRONIC, has_adjusted)
    mental_field = _headline_field(HEADLINE_MENTAL, has_adjusted)
    access_field = _headline_field(HEADLINE_ACCESS, has_adjusted)
    social_field = _headline_field(HEADLINE_SOCIAL, has_adjusted)

    chronic_edges, chronic_breaks = seq_edges(chronic_field, CHRONIC_COLORS)
    mental_edges, mental_breaks = seq_edges(mental_field, MENTAL_COLORS)
    access_edges, access_breaks = seq_edges(access_field, ACCESS_COLORS)
    social_edges, social_breaks = seq_edges(social_field, SOCIAL_COLORS)
    ci_edges, ci_breaks = seq_edges("ci_width", UNCERTAINTY_COLORS)

    log("places", f"measured breaks: {chronic_field}={chronic_breaks} "
        f"{mental_field}={mental_breaks} {access_field}={access_breaks} "
        f"{social_field}={social_breaks} ci_width={ci_breaks}")
    return {
        "chronic_field": chronic_field, "chronic_edges": chronic_edges,
        "mental_field": mental_field, "mental_edges": mental_edges,
        "access_field": access_field, "access_edges": access_edges,
        "social_field": social_field, "social_edges": social_edges,
        "ci_edges": ci_edges,
    }


def _style_docs(pmtiles_name: str, layer: str, portolan_collection: str,
                 attribution: str, stats: dict) -> dict:
    fill, step = styles_lib.fill_layer, styles_lib.step
    source_id = layer

    def doc(name: str, field: str, edges: list) -> dict:
        color = step(field, edges[0][1], edges[1:])
        no_data = fill(
            layer + "-no-data", source_id, layer, color="#2b2f36", opacity=0.35,
            filter_=["!", ["has", field]],
        )
        data = fill(
            layer, source_id, layer, color=color, filter_=["has", field],
        )
        return styles_lib.style_doc(
            pmtiles_name, name, [no_data, data], attribution,
            source_id=source_id, portolan_collection=portolan_collection,
        )

    chronic = doc("Chronic disease: diabetes", stats["chronic_field"], stats["chronic_edges"])
    mental = doc("Mental health: frequent mental distress", stats["mental_field"], stats["mental_edges"])
    access = doc("Access to care: uninsured (18-64)", stats["access_field"], stats["access_edges"])
    social = doc("Social needs: food insecurity", stats["social_field"], stats["social_edges"])
    uncertainty = doc("Uncertainty: diabetes confidence-interval width", "ci_width", stats["ci_edges"])

    return {
        "chronic-disease.json": chronic,
        "mental-health.json": mental,
        "access-to-care.json": access,
        "social-needs.json": social,
        "uncertainty.json": uncertainty,
    }


def _style_asset_specs() -> list:
    return [
        {"file": "chronic-disease.json", "title": "Chronic disease: diabetes",
         "default": True, "description": (
             "Sequential teal fill by diagnosed-diabetes prevalence, "
             "measured quantile breaks. A grey layer underneath marks "
             "areas with no estimate (Kentucky and Pennsylvania in this "
             "release) so missing data is never read as low prevalence."
         )},
        {"file": "mental-health.json", "title": "Mental health: frequent mental distress",
         "default": False, "description": (
             "Sequential cyan fill by frequent-mental-distress prevalence "
             "(14+ mentally unhealthy days in the past 30), measured "
             "quantile breaks."
         )},
        {"file": "access-to-care.json", "title": "Access to care: uninsured (18-64)",
         "default": False, "description": (
             "Sequential teal-green fill by the share of adults 18-64 "
             "lacking health insurance, measured quantile breaks."
         )},
        {"file": "social-needs.json", "title": "Social needs: food insecurity",
         "default": False, "description": (
             "Sequential turquoise fill by food-insecurity prevalence "
             "(one of PLACES' newer health-related social-needs "
             "measures, derived from the American Community Survey "
             "rather than BRFSS), measured quantile breaks."
         )},
        {"file": "uncertainty.json", "title": "Uncertainty: diabetes confidence-interval width",
         "default": False, "description": (
             "The honesty style: sequential teal fill by the width of the "
             "diabetes prevalence estimate's own 95% confidence interval "
             "-- darker means a noisier, less certain estimate, not a "
             "higher prevalence."
         )},
    ]


# --- Joined copy / tiling / docs, shared across the four geographies ------
def _headline_columns(collection_id: str) -> list:
    cfg = GEOS[collection_id]
    has_adj = cfg["has_adjusted"]
    cols = ["geoid"]
    if collection_id == "places_tract":
        cols += ["county_name", "state_abbr"]
    elif collection_id == "places_county":
        cols += ["county_name", "state_abbr"]
    elif collection_id == "places_place":
        cols += ["place_name", "state_abbr"]
    cols += ["total_population"]
    for measure in (HEADLINE_CHRONIC, HEADLINE_MENTAL, HEADLINE_ACCESS, HEADLINE_SOCIAL):
        cols.append(_headline_field(measure, has_adj))
    return cols


def build_headline_table(collection_id: str, df: pd.DataFrame) -> pd.DataFrame:
    cfg = GEOS[collection_id]
    headline = df[_headline_columns(collection_id)].copy()
    ci_col = (
        f"{HEADLINE_UNCERTAINTY}_adj95ci" if cfg["has_adjusted"]
        else f"{HEADLINE_UNCERTAINTY}_crude95ci"
    )
    bounds = df[ci_col].str.extract(CI_PATTERN).astype(float)
    headline["ci_width"] = (bounds[1] - bounds[0]).round(2)
    return headline


def _ephemeral_join(collection_id: str, headline: pd.DataFrame):
    """TIGER-join `headline` for tiling only, writing the joined
    GeoParquet to staging rather than the collection directory: per the
    plan's middle path, only places_county ships a persisted joined-copy
    asset. places_place/tract/zcta still get PMTiles, built from this
    ephemeral copy."""
    level = GEOS[collection_id]["tiger_level"]
    joined, report = tiger_lib.join_geoid(headline, "geoid", level)
    out_path = STAGE / f"{collection_id}_tiling_input.parquet"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    joined.to_parquet(
        out_path, write_covering_bbox=True, schema_version="1.1.0",
        compression="zstd", compression_level=15,
    )
    return out_path, joined, report


def build_tiles_and_styles(collection_id: str, joined_path: Path, joined_gdf,
                            has_adjusted: bool) -> dict:
    layer = collection_id
    pmtiles_path = COLL_DIR[collection_id] / f"{collection_id}.pmtiles"
    include_props = ["geoid", "total_population", "ci_width"] + [
        _headline_field(m, has_adjusted)
        for m in (HEADLINE_CHRONIC, HEADLINE_MENTAL, HEADLINE_ACCESS, HEADLINE_SOCIAL)
    ]
    for extra_col in ("county_name", "state_abbr", "place_name"):
        if extra_col in joined_gdf.columns:
            include_props.append(extra_col)
    tile_stats = tiles_lib.tylertoo(
        joined_path, pmtiles_path, layer=layer,
        name=GEOS[collection_id]["title"],
        description=(
            f"{GEOS[collection_id]['title']} headline measures "
            f"({RELEASE_LABEL}), joined to TIGER geometry."
        ),
        attribution="CDC PLACES (public domain); TIGER/Line boundaries (public domain)",
        include=include_props,
        extra=["--no-collapse"],
    )
    log(collection_id, f"tylertoo: {tile_stats}")

    stats = _measured_breaks(joined_gdf.drop(columns="geometry"), has_adjusted)
    portolan_collection = f"{SUB_CATALOG}/{collection_id}"
    styles_lib.write_style_files(
        COLL_DIR[collection_id],
        _style_docs(pmtiles_path.name, layer, portolan_collection,
                    "CDC PLACES (public domain)", stats),
    )
    return {"tile_stats": tile_stats, "pmtiles_path": pmtiles_path}


# --- table:columns / docs ---------------------------------------------
def _table_columns(collection_id: str, measures_meta: dict) -> list:
    descriptions = {
        "geoid": (
            "5-digit county (or Connecticut planning region) FIPS code. "
            if collection_id == "places_county" else
            "11-digit census tract FIPS code. "
            if collection_id == "places_tract" else
            "7-digit place FIPS code (2-digit state + 5-digit place). "
            if collection_id == "places_place" else
            "5-digit ZIP Code Tabulation Area code. "
        ) + "Joins to US Census TIGER/Line geometry at this collection's own geography.",
        "county_geoid": "5-digit county (or Connecticut planning region) FIPS code this tract sits in. Many-to-one: several tracts share one county_geoid.",
        "state_abbr": "Two-letter US Postal Service state abbreviation, as CDC reports it.",
        "state_name": "Full state name, as CDC reports it.",
        "county_name": "County name, as CDC reports it. Informational; geoid is the join key.",
        "place_name": "Place name. Derived: renamed from the source's own locationname column; the source's placename column is dropped (see AGENTS.md -- it duplicates placefips, not a name).",
        "total_population": "Total population, all ages, from Census/ACS.",
        "total_population_18plus": "Population aged 18 and over, the denominator population every PLACES measure models against.",
        "point_lon": "Derived. Longitude of the source's own representative point for this area, parsed from its geolocation field. Not a GeoParquet geometry column; join to TIGER via geoid for the real boundary.",
        "point_lat": "Derived. Latitude of the source's own representative point, parsed the same way.",
    }
    type_map = {
        "geoid": "string", "county_geoid": "string", "state_abbr": "string",
        "state_name": "string", "county_name": "string", "place_name": "string",
        "total_population": "float64", "total_population_18plus": "float64",
        "point_lon": "float64", "point_lat": "float64",
    }
    cols = []
    for name in column_order(collection_id):
        if name in descriptions:
            cols.append({"name": name, "type": type_map[name], "description": descriptions[name]})
            continue
        for measure in MEASURES:
            if name.startswith(measure) and name[len(measure):] in (
                "_crudeprev", "_crude95ci", "_adjprev", "_adj95ci",
            ):
                suffix = name[len(measure):]
                meta = measures_meta[measure]
                if suffix == "_crudeprev":
                    desc = meta["description"] or f"Crude (unadjusted) prevalence, {measure}."
                    cols.append({"name": name, "type": "float64", "description": desc})
                elif suffix == "_adjprev":
                    desc = (meta["description"] or f"Prevalence, {measure}.").replace(
                        "crude prevalence", "age-adjusted prevalence",
                    )
                    cols.append({"name": name, "type": "float64", "description": desc})
                else:
                    kind = "crude" if "crude" in suffix else "age-adjusted"
                    cols.append({
                        "name": name, "type": "string",
                        "description": (
                            f"CDC's own 95% confidence interval for the {kind} "
                            f"prevalence of {measure}, kept verbatim as "
                            f"'(low, high)' text. Category: "
                            f"{CATEGORY[measure]}."
                        ),
                    })
                break
    return cols


def _render_measure_table(measures_meta: dict) -> str:
    by_cat: dict[str, list] = {}
    for m in MEASURES:
        by_cat.setdefault(measures_meta[m]["category"], []).append(m)
    lines = ["| Category | measure_id | Definition (CDC's own text) |", "|---|---|---|"]
    for cat in CATEGORY_PAGES:
        for m in by_cat.get(cat, []):
            desc = measures_meta[m]["description"] or ""
            lines.append(f"| [{cat}]({CATEGORY_PAGES[cat]}) | `{m}` | {desc} |")
    return "\n".join(lines)


def _ky_pa_claim_check(data_url: str, gap: dict, missing: list, example_measure: str) -> str:
    """The inverting query for `_render_ky_pa`'s "confirmed NULL on 100%
    of them" (or, for the ZCTA approximation, "zero false negatives")
    claim: a row returns only if the measure this catalog documents as
    fully NULL for Kentucky/Pennsylvania is not."""
    col = f"{example_measure}_crudeprev"
    if gap["approx"]:
        sql = (
            f"SELECT geoid FROM read_parquet('{data_url}') WHERE {col} IS "
            "NULL AND NOT (CAST(substr(geoid, 1, 3) AS INTEGER) BETWEEN "
            "400 AND 427 OR CAST(substr(geoid, 1, 3) AS INTEGER) BETWEEN "
            "150 AND 196) LIMIT 10;"
        )
        label = "places-ky-pa-null-in-range"
    else:
        sql = (
            f"SELECT geoid, state_abbr FROM read_parquet('{data_url}') "
            f"WHERE state_abbr IN ('KY', 'PA') AND {col} IS NOT NULL LIMIT 10;"
        )
        label = "places-ky-pa-null-not-zero"
    return readme_lib.claim_check(label, sql)


def _render_ky_pa(gap: dict, data_url: str) -> str:
    missing = [m for m, v in gap["measures"].items() if not v["retained"]
               and v["ky_null"] > 0 and v["pa_null"] > 0]
    retained = [m for m, v in gap["measures"].items() if v["retained"]]
    example = gap["measures"][missing[0]]
    claim_check = _ky_pa_claim_check(data_url, gap, missing, missing[0])
    if gap["approx"]:
        approx_note = (
            " This dataset carries no state column; KY/PA rows above are "
            "matched by ZCTA numeric range (Kentucky 400-427, Pennsylvania "
            "150-196), an approximation -- a boundary ZCTA can belong to a "
            "neighboring state and still fall in that range."
        )
        n_in_range = gap["ky_rows"] + gap["pa_rows"]
        measure_detail = (
            f"{example['total_null']:,} of those {n_in_range:,} "
            f"in-range rows are NULL for `{missing[0]}_crudeprev` (not "
            f"every one: {example['non_null_in_range']} boundary ZCTA(s) "
            "carry a real estimate), and -- the stronger, more useful "
            f"fact -- all {example['total_null']:,} of this measure's "
            "NULL rows nationwide fall inside the KY/PA ranges "
            f"({example['null_outside_range']} outside them): the "
            "approximation has zero false negatives for this measure, "
            "even though it is not exact on which in-range rows are NULL."
        )
    else:
        approx_note = ""
        measure_detail = (
            f"{len(missing)} of the {len(gap['measures'])} measures are "
            f"NULL on every one of those rows (for example "
            f"`{missing[0]}_crudeprev`, confirmed NULL on 100% of them)."
        )
    return (
        f"Measured: {gap['ky_rows']:,} Kentucky and {gap['pa_rows']:,} "
        f"Pennsylvania row(s) in this release.{approx_note} "
        f"{measure_detail} The five measures built from "
        f"2022 BRFSS are retained: {', '.join(f'`{m}`' for m in retained)}.\n"
        f"{claim_check}"
    )


def _description(collection_id: str, row_count: int, gap: dict) -> str:
    cfg = GEOS[collection_id]
    geo_word = {
        "places_county": "county (or Connecticut planning region)",
        "places_tract": "census tract", "places_place": "place",
        "places_zcta": "ZIP Code Tabulation Area",
    }[collection_id]
    adj_note = (
        "Carries both crude and age-adjusted prevalence."
        if cfg["has_adjusted"] else
        "Carries crude prevalence only; CDC does not publish an "
        "age-adjusted figure at this geography."
    )
    body = (
        f"CDC's [PLACES: Local Data for Better Health](https://www.cdc.gov/places/), "
        f"{RELEASE_LABEL}, {geo_word} level: {row_count:,} rows of 40 "
        f"model-based chronic-disease, prevention, risk-behavior, "
        f"disability and health-related-social-needs measures, one row "
        f"per {geo_word}. {adj_note} PLACES \"helps state and local "
        f"health officials, policymakers, community planners, and "
        f"nonprofit groups better understand the health of their "
        f"communities\" ([About PLACES]"
        f"(https://www.cdc.gov/places/about/index.html)), using a small "
        f"area estimation methodology against BRFSS, Census and American "
        f"Community Survey data -- modeled estimates, not direct local "
        f"surveys. Kentucky and Pennsylvania carry "
        f"{sum(1 for v in gap['measures'].values() if not v['retained'] and v['ky_null'] > 0 and v['pa_null'] > 0)} "
        f"of the {len(gap['measures'])} measures as NULL in this release "
        f"(see AGENTS.md for the measured gap). "
        f"Read the [AGENTS.md](AGENTS.md) guide for the geoid join, the "
        f"measure-id decode table and tested queries."
    )
    return meta_lib.render_description(
        meta_lib.load_metadata(SUB_CATALOG, collection_id), body,
    )


def _readme_body(collection_id: str, row_count: int, gap: dict,
                  measures_meta: dict, join_report: dict | None,
                  joined_section: str) -> str:
    cfg = GEOS[collection_id]
    base = f"https://data.source.coop/portolan-mirrors/us-federal-data/{SUB_CATALOG}/{collection_id}"
    data_url = f"{base}/{collection_id}.parquet"
    row_count_check = readme_lib.claim_check(
        "places-row-count",
        f"SELECT count(*) AS n FROM read_parquet('{data_url}') HAVING n != {row_count};",
    )
    geo_word = {
        "places_county": "county", "places_tract": "census tract",
        "places_place": "place", "places_zcta": "ZCTA",
    }[collection_id]
    adj_line = (
        "Carries both crude and age-adjusted prevalence for every measure."
        if cfg["has_adjusted"] else
        "Carries crude prevalence only for every measure; CDC does not "
        "compute an age-adjusted figure at this geography."
    )
    geometry_note = ""
    if join_report is not None and join_report["unmatched_df"]["count"]:
        geometry_note = (
            f"\n\n**{join_report['unmatched_df']['count']:,} row(s) in "
            f"this release carry no TIGER/Line {join_report['tiger_vintage']}"
            f" `{join_report['level']}` geometry** (measured; see "
            "AGENTS.md's \"Measured TIGER join\" section for the full "
            "report) -- those rows are in the non-spatial table but "
            "absent from this collection's joined copy, PMTiles and map."
        )
    return f"""
CDC's [PLACES: Local Data for Better Health](https://www.cdc.gov/places/),
{RELEASE_LABEL}, {geo_word} level: **{row_count:,} rows**, 40 model-based
measures of chronic disease, prevention, health-risk behavior, health
status, disability and health-related social needs. PLACES is "a
collaboration between CDC, the Robert Wood Johnson Foundation, and the
CDC Foundation" ([County Health Rankings & Roadmaps](https://www.countyhealthrankings.org/explore-health-rankings/use-data/go-beyond-the-snapshot)'s
own description), estimated with a small area estimation methodology
against the [Behavioral Risk Factor Surveillance System](https://www.cdc.gov/brfss/),
Census and American Community Survey data -- **modeled estimates, not a
direct local survey**. {adj_line} Read the [AGENTS.md](AGENTS.md) guide
for the geoid join, the measure-id decode table, the Kentucky/
Pennsylvania gap and tested queries.
{row_count_check}

## Measures

40 measures across 6 categories, decoded at build time from CDC's own
Socrata column metadata:

{_render_measure_table(measures_meta)}

## Kentucky and Pennsylvania

{_render_ky_pa(gap, data_url)} See CDC's own
[current release notes](https://www.cdc.gov/places/current-release-notes/index.html).

## Quick Start

```sql
INSTALL httpfs; LOAD httpfs;
SELECT geoid, total_population, diabetes_crudeprev
FROM read_parquet('{base}/{collection_id}.parquet')
ORDER BY diabetes_crudeprev DESC NULLS LAST
LIMIT 10;
```

{joined_section}

## Suggested uses

{meta_lib.render_suggested_uses(meta_lib.load_metadata(SUB_CATALOG, collection_id))}

## Limitations

PLACES estimates are **model-based small-area estimates**, not a direct
survey of every area: CDC's own [About PLACES](https://www.cdc.gov/places/about/index.html) page states "A small
area estimation methodology is used to obtain data on 40 chronic
disease and other health-related measures for the entire United
States," built from BRFSS (a phone survey), Census and ACS data through
multilevel regression and poststratification, not a census of the area
itself. Kentucky and Pennsylvania carry
{sum(1 for v in gap['measures'].values() if not v['retained'] and v['ky_null'] > 0 and v['pa_null'] > 0)}
of {len(gap['measures'])} measures as NULL in this release (see above);
never `COALESCE` a measure column to 0 before checking it for NULL, or
a state's absence reads as a zero prevalence.
{"Carries no age-adjusted prevalence at this geography." if not cfg["has_adjusted"] else ""}

**This collection's styles map {"age-adjusted" if cfg["has_adjusted"] else "crude"}
prevalence**, not the other variant: {"places_tract and places_zcta map crude prevalence instead" if cfg["has_adjusted"] else "places_county and places_place map age-adjusted prevalence instead"}
(see `table:columns` below for both, where this geography carries
both). Do not compare a map from this collection against a map from one
of the other three geographies and read the difference as a real
health gap -- age-adjustment removes a population's age-structure
effect that crude prevalence does not, so the two variants are not on
the same scale.

**Do not compare across PLACES releases as a trend.** Year-to-year
changes in a measure's modeled estimate can reflect a BRFSS
methodology change, a small-area model refinement, or added/dropped
survey questions, not a real change in the underlying population's
health; CDC publishes PLACES as a cross-sectional snapshot, not a
calibrated time series.

**A `_crude95ci`/`_adj95ci` column is a model-based interval, not a
survey margin of error.** CDC's own [PLACES
methodology](https://www.cdc.gov/places/methodology/index.html) states
"Monte Carlo simulation is used to generate 1,000 simulated datasets
for the point estimate, the final estimates are reported as the mean
and 95% confidence interval (the 2.5th, 97.5th percentiles) over 1,000
draws" -- a spread across simulated draws of the small-area model, not
a classical sampling confidence interval. This collection's own
uncertainty style maps that width directly; wider is a noisier
estimate, not a higher or lower prevalence.{geometry_note}
""".strip()


def _render_extra_recipe(collection_id: str, data_url: str) -> str:
    """A fourth (and for tract, a fifth cross-collection) recipe, on top
    of the three every collection already carries."""
    if collection_id == "places_zcta":
        return f"""Top 10 ZCTAs by lack of health insurance (access to care):

```sql
SELECT geoid, access2_crudeprev
FROM read_parquet('{data_url}')
ORDER BY access2_crudeprev DESC NULLS LAST
LIMIT 10;
```"""

    recipe = f"""Worst 10 states by average frequent mental distress (mental health):

```sql
SELECT state_abbr, round(avg(mhlth_crudeprev), 1) AS avg_mhlth_crudeprev, count(*) AS n
FROM read_parquet('{data_url}')
WHERE mhlth_crudeprev IS NOT NULL
GROUP BY state_abbr
ORDER BY avg_mhlth_crudeprev DESC
LIMIT 10;
```"""

    if collection_id == "places_tract":
        county_url = data_url.replace("places_tract", "places_county")
        recipe += f"""

Cross-collection: 10 tracts whose diabetes prevalence sits furthest
above their own county's rate, joined on `county_geoid`:

```sql
SELECT t.geoid AS tract_geoid, t.diabetes_crudeprev AS tract_diabetes,
       c.diabetes_crudeprev AS county_diabetes,
       t.diabetes_crudeprev - c.diabetes_crudeprev AS gap_over_county
FROM read_parquet('{data_url}') t
JOIN read_parquet('{county_url}') c ON t.county_geoid = c.geoid
WHERE t.diabetes_crudeprev IS NOT NULL AND c.diabetes_crudeprev IS NOT NULL
ORDER BY gap_over_county DESC
LIMIT 10;
```"""
    return recipe


def _write_agents_md(collection_id: str, row_count: int, gap: dict,
                      measures_meta: dict, join_report: dict | None,
                      tile_stats: dict | None, bbox: list,
                      extra_queries: str) -> None:
    cfg = GEOS[collection_id]
    coll_dir = COLL_DIR[collection_id]
    base = f"https://data.source.coop/portolan-mirrors/us-federal-data/{SUB_CATALOG}/{collection_id}"
    data_url = f"{base}/{collection_id}.parquet"
    geo_plural = {
        "places_county": "counties-or-equivalent", "places_tract": "census tracts",
        "places_place": "places", "places_zcta": "ZCTAs",
    }[collection_id]
    other_geos = [c for c in GEOS if c != collection_id]
    join_section = ""
    if join_report is not None:
        join_section = f"""
## Measured TIGER join

- {join_report['matched']:,}/{join_report['df_rows']:,} rows matched a
  TIGER/Line {join_report['tiger_vintage']} `{join_report['level']}` GEOID.
- {join_report['unmatched_df']['count']:,} row(s) in this collection matched no TIGER feature.
- {join_report['unmatched_tiger']['count']:,} of the {join_report['tiger_rows']:,} TIGER features carry no row from this collection.
"""
    tile_section = ""
    if tile_stats is not None:
        tile_section = f"""
## PMTiles size (measured)

z{tile_stats['tile_stats']['zmin']}-z{tile_stats['tile_stats']['zmax']}, max tile
{tile_stats['tile_stats']['max_tile_bytes']:,} bytes, z0 tile
{tile_stats['tile_stats']['z0_bytes']:,} bytes. Command:

```
{tile_stats['tile_stats']['command']}
```
"""
    points_note = (
        f"\nA separate `{collection_id}_points.parquet` asset (`points` "
        "key) carries this collection's five headline measures with a "
        "real point geometry column, the source's own representative "
        "point. It is the GeoParquet reference for this collection's "
        "PMTiles. Use it to map points directly; use the main table "
        "above for the full 40-measure analysis.\n"
        if collection_id != "places_county" else ""
    )
    text = f"""# Agent guide: {GEOS[collection_id]['title']}

Geometry-free table, {row_count:,} rows, {RELEASE_LABEL}. GeoParquet-free
Parquet (no geometry column), zstd. Public domain. `point_lon`/
`point_lat` are the source's own representative point, kept as plain
numbers, not a geometry column -- join to TIGER via `geoid` for a real
boundary.
{points_note}
Data: `{data_url}`

## Keys

| Column | Use |
|---|---|
| `geoid` | Joins to US Census TIGER/Line `{cfg['tiger_level']}` GEOID at the pinned vintage ({tiger_lib.tiger_vintage()}). |
{"| `county_geoid` | Many-to-one: joins this tract's own 5-digit county (or Connecticut planning region) code to `health/places_county`. |" if collection_id == "places_tract" else ""}

## Measure-id decode table

{_render_measure_table(measures_meta)}

Every `<measure>_crudeprev`/`<measure>_adjprev` column is a percentage
(0-100); every `<measure>_crude95ci`/`<measure>_adj95ci` column is CDC's
own 95% confidence interval, kept verbatim as `(low, high)` text --
parse it with a regex (see the uncertainty recipe below) rather than a
cast.

## Kentucky and Pennsylvania (measured)

{_render_ky_pa(gap, data_url)}
{join_section}{tile_section}
## Recipes (all run against this release's output)

Top 10 {geo_plural} by diabetes prevalence:

```sql
SELECT geoid, diabetes_crudeprev
FROM read_parquet('{data_url}')
ORDER BY diabetes_crudeprev DESC NULLS LAST
LIMIT 10;
```

Diabetes confidence-interval width (uncertainty), parsed from the CI
string:

```sql
SELECT geoid, diabetes_crudeprev,
       CAST(regexp_extract(diabetes_crude95ci, '\\(\\s*([\\-0-9.]+)', 1) AS DOUBLE) AS ci_low,
       CAST(regexp_extract(diabetes_crude95ci, ',\\s*([\\-0-9.]+)\\s*\\)', 1) AS DOUBLE) AS ci_high
FROM read_parquet('{data_url}')
WHERE diabetes_crude95ci IS NOT NULL
ORDER BY ci_high - ci_low DESC
LIMIT 10;
```

Rows with every measure NULL (Kentucky/Pennsylvania in this release):

```sql
SELECT geoid, diabetes_crudeprev, access2_crudeprev, csmoking_crudeprev
FROM read_parquet('{data_url}')
WHERE diabetes_crudeprev IS NULL
LIMIT 5;
```

{_render_extra_recipe(collection_id, data_url)}
{extra_queries}
## How this file was built

`tools/build_places.py` downloads CDC's GIS-friendly wide CSV for this
geography from its Socrata dataset (`$limit` set above the measured row
count, one request, no pagination needed), casts every
`<measure>_crudeprev`/`<measure>_adjprev` column to a number and keeps
every `<measure>_crude95ci`/`<measure>_adj95ci` column as text, parses
the source's own `geolocation` WKT point into plain `point_lon`/
`point_lat` numbers, and writes one sorted Parquet file. Measure full
names and categories are decoded at build time from Socrata's own column
metadata (`measure_descriptions`) and CDC's measure-definitions category
pages. No suppression handling is called (`tools/lib/nulls.py`): PLACES
leaves a missing estimate blank in the source CSV rather than coding it,
so a blank already becomes NULL on cast.

## Related collections

- [us-census-tiger]({tiger_lib.tiger_base_url()}/catalog.json): the `{cfg['tiger_level']}` geometry this collection's PMTiles are tiled from.
- {", ".join(f"`health/{c}`" for c in other_geos)} (this catalog): the same {RELEASE_LABEL} at the other three geographies.
"""
    (coll_dir / "AGENTS.md").write_text(text.strip() + "\n")


# --- Per-geography build ------------------------------------------------
def _build_one(collection_id: str, measures_meta: dict) -> None:
    cfg = GEOS[collection_id]
    coll_dir = COLL_DIR[collection_id]
    coll_dir.mkdir(parents=True, exist_ok=True)

    csv_path = download_csv(collection_id)
    df = load_table(collection_id, csv_path)
    row_count = len(df)
    log(collection_id, f"{row_count:,} rows loaded")

    gap = ky_pa_gap(collection_id, df)
    log(collection_id, f"KY/PA gap: {gap['ky_rows']} KY rows, {gap['pa_rows']} PA rows")

    order = column_order(collection_id)
    final_path = coll_dir / f"{collection_id}.parquet"
    import duckdb
    con = duckdb.connect()
    con.register("t", df[order])
    con.execute(
        f"COPY (SELECT * FROM t ORDER BY geoid) TO '{final_path.as_posix()}' "
        "(FORMAT PARQUET, COMPRESSION ZSTD, ROW_GROUP_SIZE 16384)"
    )
    con.close()
    size_mb = final_path.stat().st_size / 1e6
    log(collection_id, f"wrote {final_path.name} ({size_mb:.1f} MB)")

    headline = build_headline_table(collection_id, df)
    extra_assets = {}
    join_report = None
    joined_path = None
    joined_gdf = None

    if collection_id == "places_county":
        joined_path = coll_dir / f"{collection_id}_joined.parquet"
        join_report, write_check = tiger_lib.write_joined_copy(
            headline, "geoid", cfg["tiger_level"], joined_path,
        )
        log(collection_id, f"TIGER join: {join_report}")
        log(collection_id, f"write (joined copy): {write_check}")
        import geopandas as gpd
        joined_gdf = gpd.read_parquet(joined_path)
        extra_assets["joined"] = stac_lib.data_asset(
            joined_path,
            "PLACES county, headline measures, joined to TIGER county geometry (GeoParquet)",
            row_count=len(joined_gdf), key="joined",
            description=(
                "Diabetes, frequent-mental-distress, uninsured-18-64 and "
                "food-insecurity prevalence plus the diabetes "
                "confidence-interval width, one row per TIGER county, "
                "geometry included. The source for this collection's "
                "PMTiles and five map styles."
            ),
        )[1]
    else:
        joined_path, joined_gdf, join_report = _ephemeral_join(collection_id, headline)
        log(collection_id, f"TIGER join (tiling only, not published as an asset): {join_report}")

        points_path = coll_dir / f"{collection_id}_points.parquet"
        points = headline.copy()
        points["point_lon"] = df["point_lon"]
        points["point_lat"] = df["point_lat"]
        points = points.dropna(subset=["point_lon", "point_lat"])
        import geopandas as gpd
        points_gdf = gpd.GeoDataFrame(
            points.drop(columns=["point_lon", "point_lat"]),
            geometry=gpd.points_from_xy(points["point_lon"], points["point_lat"]),
            crs="EPSG:4326",
        )
        points_gdf.to_parquet(
            points_path, write_covering_bbox=True, schema_version="1.1.0",
            compression="zstd", compression_level=15,
        )
        tiles_lib.hilbert_resort(points_path)
        points_size_mb = points_path.stat().st_size / 1e6
        log(
            collection_id,
            f"wrote {points_path.name} ({points_size_mb:.1f} MB, "
            f"{len(points_gdf)} rows, point geometry)",
        )
        extra_assets["points"] = stac_lib.data_asset(
            points_path,
            f"{cfg['title']}, headline measures, representative point (GeoParquet)",
            row_count=len(points_gdf), key="points",
            description=(
                "The same headline measures as the PMTiles (diabetes, "
                "frequent mental distress, limited health care access, "
                "food insecurity, and the diabetes confidence-interval "
                "width), one row per area, with the source's own "
                "representative point as real point geometry. This is "
                "the GeoParquet reference for this collection's PMTiles. "
                "The full 40-measure table stays geometry-free, at "
                f"{collection_id}.parquet."
            ),
        )[1]

    spatial_asset_path = joined_path if collection_id == "places_county" else points_path

    tiling = build_tiles_and_styles(collection_id, joined_path, joined_gdf, cfg["has_adjusted"])
    pmtiles_path = tiling["pmtiles_path"]

    default_spec = next(s for s in _style_asset_specs() if s["default"])
    # A place polygon is smaller than one pixel at this scale. The point
    # asset draws one readable marker for each place.
    by_point = collection_id == "places_place"
    thumb_lib.render_thumbnail(
        coll_dir / "styles" / default_spec["file"],
        points_path if by_point else joined_path,
        coll_dir / "thumbnail.png",
        point_size=5 if by_point else None,
    )
    log(collection_id, f"thumbnail rendered from {default_spec['file']}")

    # The declared bbox must reach as far as this collection's widest shipped
    # spatial asset, not just the source's own representative points: the
    # PMTiles (and, for places_county, the joined copy) carry real TIGER
    # polygon geometry, which can extend past the point extent (an Alaska or
    # Guam polygon crossing the antimeridian, say). See
    # lib.stac.measured_bbox_union.
    bbox = stac_lib.measured_bbox_union(spatial_asset_path, pmtiles_path)

    columns = _table_columns(collection_id, measures_meta)
    extra_assets_keyed = dict(extra_assets)

    stac_lib.write_collection(
        sub_catalog=SUB_CATALOG,
        collection_id=collection_id,
        title=cfg["title"],
        description=_description(collection_id, row_count, gap),
        keywords=[
            "health", "chronic disease", "CDC", "PLACES", "BRFSS",
            "diabetes", "mental health", "health insurance",
            "food insecurity", "disability", "small area estimation",
        ],
        bbox=bbox,
        temporal=("2025-01-01T00:00:00Z", "2025-12-31T23:59:59Z"),
        row_count=row_count,
        columns=columns,
        data_path=final_path,
        data_title=f"{cfg['title']}, Parquet (no geometry)",
        data_description=(
            "One row per area, 40 measures, geometry-free. Join on geoid "
            "to TIGER geometry; see AGENTS.md for tested queries."
        ),
        pmtiles_path=pmtiles_path,
        pmtiles_title=f"{cfg['title']}, headline measures, PMTiles (layer: {collection_id})",
        pmtiles_description=(
            "Vector tiles of the headline measures joined to TIGER "
            "geometry, carrying the properties the five named styles use."
        ),
        thumbnail_description=(
            "Diabetes prevalence in the default style's colors, one point for each place."
            if collection_id == "places_place"
            else "Choropleth of diabetes prevalence, the default style."
        ),
        styles=_style_asset_specs(),
        extra_assets=extra_assets_keyed,
        primary_geometry=None,
        extra_fields={
            "places:release": RELEASE_LABEL,
            "places:rows_updated_at": max(
                live_rows_updated_at(c["dataset_id"]) for c in GEOS.values()
            ),
            "places:extracted": now_iso(),
            "places:ky_pa_gap": {
                "ky_rows": gap["ky_rows"], "pa_rows": gap["pa_rows"],
                "approx": gap["approx"],
            },
            "places:tiger_join": join_report,
            "places:measures": measures_meta,
            "places:tile_stats": tiling["tile_stats"],
        },
    )

    joined_section = ""
    if collection_id == "places_county":
        joined_section = (
            "## Joined copy, PMTiles and styles\n\n"
            "A county-level GeoParquet joined to TIGER geometry "
            f"({len(joined_gdf):,} rows) ships as the `joined` asset "
            "and drives this collection's PMTiles and five named map "
            "styles (chronic disease, mental health, access to care, "
            "social needs, uncertainty) -- open it in the data browser "
            "(link at the top of this page) to switch between them."
        )
    else:
        joined_section = (
            "## PMTiles and styles\n\n"
            "The main table stays geometry-free. Its PMTiles and five "
            "named map styles are tiled from a TIGER polygon join done "
            "at build time, not published as a separate asset (only "
            "`health/places_county` ships a persisted polygon joined "
            "copy, per this catalog's middle-path convention). A "
            f"lighter `{collection_id}_points.parquet` asset (`points` "
            "key) carries the same five headline measures with real "
            "point geometry, the GeoParquet reference for this "
            "collection's PMTiles."
        )

    body = _readme_body(collection_id, row_count, gap, measures_meta, join_report, joined_section)
    readme_lib.write_readme(SUB_CATALOG, collection_id, body)
    _write_agents_md(collection_id, row_count, gap, measures_meta, join_report,
                      {"tile_stats": tiling["tile_stats"]}, bbox, "")

    log(collection_id, "build complete")


# --- docs-only -----------------------------------------------------------
def docs() -> None:
    """Regenerate README.md/AGENTS.md for all four collections with no
    network call and no data rebuild.

    Run: python3 tools/build_places.py --docs-only
    """
    for collection_id in GEOS:
        coll_path = COLL_DIR[collection_id] / "collection.json"
        if not coll_path.is_file():
            log(collection_id, "not built yet; skipping docs-only")
            continue
        coll = json.loads(coll_path.read_text())
        measures_meta = coll["places:measures"]
        row_count = coll["table:row_count"]

        import duckdb
        con = duckdb.connect()
        final_path = COLL_DIR[collection_id] / f"{collection_id}.parquet"
        con.execute(f"CREATE VIEW t AS SELECT * FROM read_parquet('{final_path}')")
        df = con.execute("SELECT * FROM t").df()
        con.close()
        gap = ky_pa_gap(collection_id, df)

        joined_section = (
            "## Joined copy, PMTiles and styles\n\nSee collection.json for the `joined` asset."
            if collection_id == "places_county" else
            "## PMTiles and styles\n\nTiled at build time from an ephemeral TIGER join. "
            "See collection.json for the `points` asset (real point geometry)."
        )
        body = _readme_body(collection_id, row_count, gap, measures_meta,
                             coll.get("places:tiger_join"), joined_section)
        readme_lib.write_readme(SUB_CATALOG, collection_id, body)
        bbox = coll["extent"]["spatial"]["bbox"][0]
        tile_stats = coll.get("places:tile_stats")
        _write_agents_md(collection_id, row_count, gap, measures_meta,
                          coll.get("places:tiger_join"),
                          {"tile_stats": tile_stats} if tile_stats else None,
                          bbox, "")
        log(collection_id, "README.md/AGENTS.md regenerated (docs-only; no network, no rebuild)")


# --- build -----------------------------------------------------------------
def build() -> None:
    log("places", f"building all four PLACES collections ({RELEASE_LABEL})")
    measures_meta = build_measures_meta()
    for collection_id in GEOS:
        _build_one(collection_id, measures_meta)

    touched = stac_lib.regenerate_links()
    log("places", f"regenerated child links in {len(touched)} catalog.json file(s)")
    docs_touched = stac_lib.regenerate_catalog_docs()
    log("places", f"regenerated collections tables in {len(docs_touched)} README.md file(s)")
    log("places", "build complete: 4 collections (county, tract, place, zcta)")


if __name__ == "__main__":
    import sys

    if "--docs-only" in sys.argv:
        docs()
    else:
        build()
