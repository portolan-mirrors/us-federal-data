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
- **Derived** (measured 2026-12-08 against the four built tables): the
  Kentucky/Pennsylvania gap is not the only one. The seven
  health-related-social-needs measures are NULL on every row of eleven
  states in the county, tract and place tables (Kentucky and Pennsylvania
  are two of them), and three of the five 2022 measures have a few NULL
  rows in the tract, place and ZCTA tables. `null_gaps` measures the
  pattern for every measure on each run, and the docs state what it
  finds. No doc states a reason for a gap.
- **Attested** (https://data.cdc.gov/api/views/<dataset id>.json, fetched
  2026-12-08 with a plain request): the dataset records give the data
  sources, the data years, the column descriptions and the license name.
  The docs quote these records (see `SOURCE_COLUMN_TEXT` and
  `COUNTY_RECORD_TEXT`). www.cdc.gov answered 403 to the same request,
  so the docs link the www.cdc.gov pages and do not quote them.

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
    county dataset's own column metadata rather than hand-typed, per the
    "decode at build time" requirement. The other three dataset records
    word a few descriptions differently (measured 2026-12-08: `access2`
    and `loneliness` in tract and ZCTA, `loneliness` and the year of
    `colon_screen` in place). The docs name the county record as the source.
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
    # The place docs state that placename repeats placefips. Stop the
    # build when a later release changes that.
    if collection_id == "places_place" and not (df["placename"] == df["placefips"]).all():
        raise ValueError(
            "places_place: the source field placename no longer repeats "
            "placefips; read both name fields again and correct the docs"
        )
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


def _style_asset_specs(collection_id: str) -> list:
    """The five style assets, with a description for this geography.

    Each description names the tile property that the style reads. County
    and place styles read age-adjusted prevalence. Tract and ZCTA styles
    read crude prevalence. Each style has a grey layer for areas with no
    estimate, so a missing value does not read as a low prevalence.
    """
    has_adjusted = GEOS[collection_id]["has_adjusted"]
    variant = "age-adjusted" if has_adjusted else "crude"
    grey = "Grey: no estimate."

    def text(measure: str, colour: str, what: str) -> str:
        return (
            f"{colour} fill by `{_headline_field(measure, has_adjusted)}`, "
            f"the {variant} prevalence of {what}, in quantile classes. {grey}"
        )

    ci_column = (
        f"{HEADLINE_UNCERTAINTY}_adj95ci" if has_adjusted
        else f"{HEADLINE_UNCERTAINTY}_crude95ci"
    )
    return [
        {"file": "chronic-disease.json", "title": "Chronic disease: diabetes",
         "default": True,
         "description": text(HEADLINE_CHRONIC, "Teal", "diagnosed diabetes")},
        {"file": "mental-health.json", "title": "Mental health: frequent mental distress",
         "default": False,
         "description": text(HEADLINE_MENTAL, "Cyan", "frequent mental distress")},
        {"file": "access-to-care.json", "title": "Access to care: uninsured (18-64)",
         "default": False,
         "description": text(
             HEADLINE_ACCESS, "Teal-green",
             "current lack of health insurance among adults aged 18-64",
         )},
        {"file": "social-needs.json", "title": "Social needs: food insecurity",
         "default": False,
         "description": text(
             HEADLINE_SOCIAL, "Turquoise",
             "food insecurity in the past 12 months",
         )},
        {"file": "uncertainty.json", "title": "Uncertainty: diabetes confidence-interval width",
         "default": False, "description": (
             "Teal fill by `ci_width`, the upper bound minus the lower bound "
             f"of `{ci_column}`, in quantile classes. Darker is a wider "
             f"interval, not a higher prevalence. {grey}"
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


# --- Source text quoted in the docs ---------------------------------------
# Each string is a verbatim quote from a data.cdc.gov dataset record
# (SOURCE_RECORD_URL, fetched 2026-12-08). verify_source_text() compares
# each string with the live record. build() calls it before it writes a doc.
SOURCE_RECORD_URL = "https://data.cdc.gov/api/views/{dataset_id}.json"
SOURCE_COLUMN_TEXT = {
    "places_county": {
        "totalpopulation": "Total population of census 2023 estimates",
        "totalpop18plus": "Total population 18 and plus of census 2023 estimates",
        "geolocation": "Latitude, Longitude of county centroid (Format: Point(Longitude Latitude))",
    },
    "places_tract": {
        "totalpopulation": "Total population of Census 2020",
        "totalpop18plus": "Total population 18 and plus of Census 2020",
        "geolocation": "Latitude, Longitude of tract centroid (Format: Point(Longitude Latitude))",
    },
    "places_place": {
        "totalpopulation": "Total Population",
        "totalpop18plus": "Total population 18 and plus",
        "geolocation": "Latitude, Longitude of place centroid (Format: Point(Longitude Latitude))",
    },
    "places_zcta": {
        "totalpopulation": "Total population of Census 2020",
        "totalpop18plus": "Total population 18 and plus of Census 2020",
        "geolocation": "Latitude, Longitude of ZCTA centroid (Format: Point(Longitude Latitude))",
    },
}
# Sentences from the description of the county dataset record.
COUNTY_RECORD_TEXT = {
    "coverage": (
        "PLACES covers the entire United States—50 states and the District "
        "of Columbia—at county, place, census tract, and ZIP Code "
        "Tabulation Area levels."
    ),
    "sources": (
        "Data sources used to generate these model-based estimates are "
        "Behavioral Risk Factor Surveillance System (BRFSS) 2023 or 2022 "
        "data, Census Bureau 2023 county population estimates, and American "
        "Community Survey (ACS) 2019-2023 or 2018–2022 estimates."
    ),
    "years": (
        "The 2025 release uses 2023 BRFSS data for 35 measures and 2022 "
        "BRFSS data for 5 measures (all teeth lost, dental visits, "
        "mammograms, colorectal cancer screening, and short sleep duration) "
        "that the survey collects data on every other year."
    ),
}
# Each record gives this license name. Each `95ci` column description in
# each record starts with CI_COLUMN_TEXT.
SOURCE_LICENSE_NAME = "Public Domain"
CI_COLUMN_TEXT = "Estimated confidence interval"
# The long-format county dataset has the field data_value_unit. A grouped
# query on 2026-12-08 returned one value, "%", for all rows.
LONG_FORMAT_URL = "https://data.cdc.gov/d/swc5-untb"
# Fetched 2026-12-08. The page holds CHR_QUOTE.
CHR_URL = (
    "https://www.countyhealthrankings.org/explore-health-rankings/"
    "use-data/go-beyond-the-snapshot"
)
CHR_QUOTE = (
    "a collaboration between CDC, the Robert Wood Johnson Foundation, and "
    "the CDC Foundation"
)
# "TIGER/Line Shapefiles 2026 Technical Documentation", fetched 2026-12-09.
# The PDF holds each quote: NAMELSAD in the record layout of Appendix I-2
# (County and Equivalent Entity Shapefile), the ZCTA sentences in
# section 4.23. The NAMELSAD quote goes with one TIGER vintage only.
TIGER_DOC_VINTAGE = 2026
TIGER_DOC_URL = (
    "https://www2.census.gov/geo/pdfs/maps-data/data/tiger/tgrshp2026/"
    "TGRSHP2026_TechDoc.pdf"
)
TIGER_DOC_TITLE = "TIGER/Line Shapefiles 2026 Technical Documentation"
TIGER_NAMELSAD_QUOTE = "Name and the translated LSAD code for the county"
TIGER_ZCTA_CODE_QUOTE = (
    "The Census Bureau identifies ZCTAs using a 5-character code that "
    "represents the most frequently occurring USPS ZIP Code within that ZCTA."
)
TIGER_ZCTA_GAP_QUOTE = (
    "ZIP Codes that cover primarily nonresidential or post office box "
    "addresses may not have a corresponding ZCTA"
)
CDC_PAGES = {
    "about": "https://www.cdc.gov/places/about/index.html",
    "methodology": "https://www.cdc.gov/places/methodology/index.html",
    "release_notes": "https://www.cdc.gov/places/current-release-notes/index.html",
    "faq": "https://www.cdc.gov/places/faqs/index.html",
    "definitions": "https://www.cdc.gov/places/measure-definitions/index.html",
}


def record_url(collection_id: str) -> str:
    return SOURCE_RECORD_URL.format(dataset_id=GEOS[collection_id]["dataset_id"])


def verify_source_text() -> None:
    """Compare each quoted source string with the live dataset records.

    Raise ValueError when a record does not hold a quoted string. This
    function reads the network. build() calls it. docs() does not.
    """
    problems = []
    for collection_id in GEOS:
        record = json.loads(_fetch(record_url(collection_id)))
        columns = {
            c.get("fieldName", ""): (c.get("description") or "").strip()
            for c in record["columns"]
        }
        for field, text in SOURCE_COLUMN_TEXT[collection_id].items():
            if columns.get(field) != text:
                problems.append(
                    f"{collection_id}.{field}: record says {columns.get(field)!r}"
                )
        license_name = (record.get("license") or {}).get("name")
        if license_name != SOURCE_LICENSE_NAME:
            problems.append(f"{collection_id}: license name is {license_name!r}")
        for field, text in columns.items():
            if field.endswith("95ci") and not text.startswith(CI_COLUMN_TEXT):
                problems.append(f"{collection_id}.{field}: {text!r}")
        if collection_id != "places_county":
            continue
        for key, text in COUNTY_RECORD_TEXT.items():
            if text not in record.get("description", ""):
                problems.append(f"places_county description: no {key!r} sentence")
    if problems:
        raise ValueError(
            "a quoted source string is not in the live record: "
            + "; ".join(problems)
        )


# --- Measured facts for the docs ------------------------------------------
GEO_TEXT = {
    "places_county": {
        "level": "county", "one": "county or county equivalent",
        "many": "counties and county equivalents",
    },
    "places_tract": {
        "level": "census tract", "one": "census tract", "many": "census tracts",
    },
    "places_place": {
        "level": "place", "one": "incorporated or census-designated place",
        "many": "places",
    },
    "places_zcta": {
        "level": "ZCTA", "one": "ZIP Code Tabulation Area (ZCTA)",
        "many": "ZCTAs",
    },
}
# The ZCTA table has no state column. These 3-digit code ranges are an
# approximation of Pennsylvania and Kentucky. The docs say so.
ZCTA_PREFIX_RANGES = ((150, 196), (400, 427))


def _join_words(items: list) -> str:
    items = [str(i) for i in items]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def _data_url(collection_id: str, suffix: str = "") -> str:
    name = f"{collection_id}{suffix}.parquet"
    return f"{stac_lib.coll_url(SUB_CATALOG, collection_id)}/{name}"


def null_gaps(df: pd.DataFrame) -> dict:
    """Group the 40 measures by their measured NULL pattern.

    A group holds the measures that share two facts: the set of states
    where no row has an estimate, and the count of NULL rows. A table with
    no state column gets an empty state set for each measure. The function
    also checks that all columns of one measure are NULL on the same rows,
    and raises ValueError if they are not, because the docs state it.
    """
    has_state = "state_abbr" in df.columns
    has_adjusted = f"{MEASURES[0]}_adjprev" in df.columns
    keyed: dict[tuple, list] = {}
    for measure in MEASURES:
        crude = df[f"{measure}_crudeprev"]
        missing = crude.isna()
        for sibling in _measure_columns(measure, has_adjusted)[1:]:
            if not (df[sibling].isna() == missing).all():
                raise ValueError(
                    f"{sibling} is not NULL on the same rows as "
                    f"{measure}_crudeprev"
                )
        states: tuple = ()
        if has_state:
            estimates = crude.groupby(df["state_abbr"]).count()
            states = tuple(sorted(estimates[estimates == 0].index))
        keyed.setdefault((states, int(missing.sum())), []).append(measure)
    groups = []
    for (states, null_rows), measures in keyed.items():
        rows_in_states = (
            int(df["state_abbr"].isin(states).sum()) if states else 0
        )
        groups.append({
            "measures": sorted(measures), "states": list(states),
            "null_rows": null_rows, "rows_in_states": rows_in_states,
        })
    groups.sort(key=lambda g: (-len(g["states"]), -g["null_rows"], g["measures"]))
    any_null = df[[f"{m}_crudeprev" for m in MEASURES]].isna().any(axis=1)
    return {
        "has_state": has_state,
        "rows": int(len(df)),
        "rows_any_null": int(any_null.sum()),
        "state_count": int(df["state_abbr"].nunique()) if has_state else None,
        "groups": groups,
    }


def zcta_range_facts(df: pd.DataFrame, gaps: dict) -> list:
    """Count, for each gap group, the NULL rows inside ZCTA_PREFIX_RANGES.

    Return one dict for each group whose NULL rows are all inside the
    ranges and whose measures agree on the count. Other groups get no
    entry, because the ranges say nothing useful about them.
    """
    prefix = df["geoid"].str[:3].astype(int)
    in_range = pd.Series(False, index=df.index)
    for low, high in ZCTA_PREFIX_RANGES:
        in_range |= prefix.between(low, high)
    out = []
    for group in gaps["groups"]:
        if not group["null_rows"]:
            continue
        counts = {
            int((df[f"{m}_crudeprev"].isna() & in_range).sum())
            for m in group["measures"]
        }
        if counts != {group["null_rows"]}:
            continue
        out.append({
            "measures": group["measures"],
            "null_rows": group["null_rows"],
            "rows_in_range": int(in_range.sum()),
            "estimates_in_range": int(in_range.sum()) - group["null_rows"],
        })
    return out


def tiger_coverage(collection_id: str, df: pd.DataFrame, join_report: dict) -> dict | None:
    """Split the TIGER features that have no row by state FIPS prefix.

    Read the GEOID list from the TIGER file that the join used
    (`tiger_lib.cached_geometry_path`, a local cache; a missing cache file
    is one download). Return None for a table with no state column. Raise
    ValueError if the count does not agree with the stored join report.
    """
    if "state_abbr" not in df.columns:
        return None
    import pyarrow.parquet as pq

    path = tiger_lib.cached_geometry_path(GEOS[collection_id]["tiger_level"])
    names = pq.ParquetFile(path).schema_arrow.names
    name_col = "NAMELSAD" if "NAMELSAD" in names else "NAME"
    table = pq.read_table(path, columns=["GEOID", name_col]).to_pydict()
    ours = set(df["geoid"])
    prefixes = {g[:2] for g in ours}
    missing = sorted(
        (g, n) for g, n in zip(table["GEOID"], table[name_col]) if g not in ours
    )
    if len(missing) != join_report["unmatched_tiger"]["count"]:
        raise ValueError(
            f"{collection_id}: the TIGER cache gives {len(missing)} features "
            "with no row, and the stored join report gives "
            f"{join_report['unmatched_tiger']['count']}"
        )
    in_state = [(g, n) for g, n in missing if g[:2] in prefixes]
    return {
        "in_state": len(in_state),
        "in_state_examples": in_state[:3],
        "other": len(missing) - len(in_state),
        "other_prefixes": sorted({g[:2] for g, _ in missing} - prefixes),
    }


def spatial_facts(collection_id: str, df: pd.DataFrame) -> dict:
    """Measure the CRS and the columns of the GeoParquet asset.

    The county collection has a `joined` asset. The other three have a
    `points` asset. The function reads the declared CRS from the `geo`
    metadata of the file. For a `points` asset it also checks that each
    point equals (point_lon, point_lat) of the same geoid. It raises
    ValueError when point_lon or point_lat is NULL or out of range.
    """
    import pyarrow.parquet as pq

    key = "joined" if collection_id == "places_county" else "points"
    name = f"{collection_id}_{key}.parquet"
    path = COLL_DIR[collection_id] / name
    parquet = pq.ParquetFile(path)
    geo = json.loads(parquet.schema_arrow.metadata[b"geo"])
    primary = geo["primary_column"]
    column = geo["columns"][primary]
    crs = column.get("crs") or {}
    if "id" not in crs:
        raise ValueError(f"{name} declares no CRS id in its geo metadata")
    for col, low, high in (("point_lon", -180, 180), ("point_lat", -90, 90)):
        if df[col].isna().any() or not df[col].between(low, high).all():
            raise ValueError(f"{collection_id}.{col} has a NULL or a value out of range")
    facts = {
        "key": key, "file": name, "primary": primary,
        "crs_code": str(crs["id"]["code"]),
        "crs_label": f"{crs['id']['authority']}:{crs['id']['code']} ({crs['name']})",
        "geometry_types": column.get("geometry_types", []),
        "columns": [
            n for n in parquet.schema_arrow.names if n not in (primary, "bbox")
        ],
        "points_match": False,
    }
    if key == "points":
        import geopandas as gpd

        points = gpd.read_parquet(path, columns=["geoid", primary])
        merged = df[["geoid", "point_lon", "point_lat"]].merge(
            pd.DataFrame({
                "geoid": points["geoid"], "x": points.geometry.x,
                "y": points.geometry.y,
            }),
            on="geoid", how="outer",
        )
        facts["points_match"] = bool(
            len(merged) == len(df)
            and (merged["x"] == merged["point_lon"]).all()
            and (merged["y"] == merged["point_lat"]).all()
        )
    return facts


def _asset_key(collection_id: str) -> str:
    return "joined" if collection_id == "places_county" else "points"


def _ci_column(collection_id: str) -> str:
    """The confidence-interval column that `ci_width` comes from."""
    variant = "adj" if GEOS[collection_id]["has_adjusted"] else "crude"
    return f"{HEADLINE_UNCERTAINTY}_{variant}95ci"


def asset_facts(collection_id: str, df: pd.DataFrame) -> dict:
    """Measure the columns of the `joined` or `points` GeoParquet asset.

    Read the schema from the file. Compare each column that the asset and
    the main table share, row by row on `geoid`. Compute `ci_width` again
    from the main table. Raise ValueError when the asset does not hold
    what the docs state: one row for each row of the main table, the
    values of the main table in the shared columns, and the interval
    width in `ci_width`.
    """
    import duckdb
    import pyarrow.parquet as pq

    key = _asset_key(collection_id)
    path = COLL_DIR[collection_id] / f"{collection_id}_{key}.parquet"
    schema = pq.ParquetFile(path).schema_arrow
    geo = json.loads(schema.metadata[b"geo"])
    primary = geo["primary_column"]
    covering = (geo["columns"][primary].get("covering") or {}).get("bbox")
    if not geo.get("version", "").startswith("1.1") or not covering:
        raise ValueError(f"{path.name}: no GeoParquet 1.1 bbox covering column")
    bbox_column = covering["xmin"][0]
    fields = []
    for field in schema:
        if field.name == primary:
            fields.append((field.name, "geometry"))
        elif field.name == bbox_column:
            fields.append((field.name, "struct"))
        else:
            fields.append((field.name, PARQUET_TYPE_NAMES[str(field.type)]))

    plain = [n for n, t in fields if t not in ("geometry", "struct")]
    con = duckdb.connect()
    asset = con.execute(
        "SELECT " + ", ".join(f'"{n}"' for n in plain)
        + f" FROM read_parquet('{path.as_posix()}')"
    ).df()
    con.close()
    shared = [n for n in plain if n != "geoid" and n in df.columns]
    merged = df.merge(asset, on="geoid", how="outer", suffixes=("", "__asset"), indicator=True)
    if len(asset) != len(df) or not (merged["_merge"] == "both").all():
        raise ValueError(f"{path.name}: not one row for each row of the main table")
    for name in shared:
        ours, theirs = merged[name], merged[f"{name}__asset"]
        same = (ours == theirs) | (ours.isna() & theirs.isna())
        if not same.all():
            raise ValueError(f"{path.name}: {name} differs from the main table")
    ci_column = _ci_column(collection_id)
    bounds = merged[ci_column].str.extract(CI_PATTERN).astype(float)
    width = bounds[1] - bounds[0]
    close = ((merged["ci_width"] - width).abs() < 0.001) | (
        merged["ci_width"].isna() & width.isna()
    )
    if not close.all():
        raise ValueError(f"{path.name}: ci_width is not the width of {ci_column}")
    other = [n for n in plain if n not in shared and n not in ("geoid", "ci_width")]
    if other not in ([], ["NAMELSAD"]):
        raise ValueError(f"{path.name}: no description for the columns {other}")
    facts = {
        "key": key, "file": path.name, "fields": fields, "shared": shared,
        "ci_column": ci_column, "primary": primary, "bbox_column": bbox_column,
        "has_namelsad": "NAMELSAD" in plain,
    }
    if facts["has_namelsad"]:
        if asset["NAMELSAD"].isna().any():
            raise ValueError(f"{path.name}: NAMELSAD has a NULL")
        tiger = pq.read_table(
            tiger_lib.cached_geometry_path(GEOS[collection_id]["tiger_level"]),
            columns=["GEOID", "NAMELSAD"],
        ).to_pandas()
        names = dict(zip(tiger["GEOID"], tiger["NAMELSAD"]))
        if not (asset["geoid"].map(names) == asset["NAMELSAD"]).all():
            raise ValueError(f"{path.name}: NAMELSAD differs from the TIGER file")
    return facts


def county_join_facts(df: pd.DataFrame) -> dict:
    """Measure the `geoid` join of places_county to economy/qcew_county.

    Read the latest QCEW year from the committed collection.json of that
    collection and the Parquet file of that year. The county total rows
    have `agglvl_code = '70'`.
    """
    import duckdb

    qcew_dir = stac_lib.CATALOG / "economy" / "qcew_county"
    year = json.loads((qcew_dir / "collection.json").read_text())["qcew:latest_year"]
    path = qcew_dir / f"year={year}" / "qcew_county.parquet"
    con = duckdb.connect()
    totals = con.execute(
        f"SELECT geoid FROM read_parquet('{path.as_posix()}') WHERE agglvl_code = '70'"
    ).df()["geoid"]
    con.close()
    if totals.duplicated().any():
        raise ValueError("qcew_county: a geoid has two '70' rows in the latest year")
    matched = df["geoid"].isin(set(totals))
    return {
        "year": int(year),
        "url": f"{stac_lib.coll_url('economy', 'qcew_county')}/year={year}/qcew_county.parquet",
        "matched": int(matched.sum()),
        "unmatched": [
            (g, n) for g, n in zip(df.loc[~matched, "geoid"], df.loc[~matched, "county_name"])
        ],
    }


def zcta_join_facts(df: pd.DataFrame) -> dict:
    """Measure the join of education/ipeds_institutions to places_zcta.

    The join key is the first 5 characters of the IPEDS `zip` column.
    Raise ValueError when a `zip` value is not 5 digits or ZIP+4 text.
    """
    import duckdb

    path = (
        stac_lib.CATALOG / "education" / "ipeds_institutions"
        / "ipeds_institutions.parquet"
    )
    con = duckdb.connect()
    zips = con.execute(f"SELECT zip FROM read_parquet('{path.as_posix()}')").df()["zip"]
    con.close()
    if not zips.str.fullmatch(r"[0-9]{5}(-[0-9]{4})?").all():
        raise ValueError("ipeds_institutions: a zip value is not 5 digits or ZIP+4")
    return {
        "url": f"{stac_lib.coll_url('education', 'ipeds_institutions')}/ipeds_institutions.parquet",
        "institutions": int(len(zips)),
        "matched": int(zips.str[:5].isin(set(df["geoid"])).sum()),
    }


def prevalence_range(df: pd.DataFrame) -> tuple[float, float]:
    """The lowest and highest value over all prevalence columns."""
    cols = [c for c in df.columns if c.endswith(("_crudeprev", "_adjprev"))]
    return float(df[cols].min().min()), float(df[cols].max().max())


def data_years(measures_meta: dict) -> dict:
    """`{measure: year}`, read from the end of each CDC definition."""
    out = {}
    for measure in MEASURES:
        match = re.search(r",\s*(\d{4})\s*$", measures_meta[measure]["description"] or "")
        if match:
            out[measure] = match.group(1)
    return out


def narrow_population_measures(measures_meta: dict) -> list:
    """Measures whose CDC definition names a group narrower than all adults."""
    return sorted(
        m for m in MEASURES
        if measures_meta[m]["description"]
        and not re.search(r"among adults,\s*\d{4}\s*$", measures_meta[m]["description"])
    )


def collection_facts(collection_id: str) -> dict:
    """Everything the docs of one collection state, measured from disk.

    Read the committed collection.json and the local data files. Use no
    network when the TIGER cache file is on disk.
    """
    import duckdb

    coll = json.loads((COLL_DIR[collection_id] / "collection.json").read_text())
    final_path = COLL_DIR[collection_id] / f"{collection_id}.parquet"
    con = duckdb.connect()
    df = con.execute(f"SELECT * FROM read_parquet('{final_path.as_posix()}')").df()
    con.close()
    if len(df) != coll["table:row_count"]:
        raise ValueError(f"{collection_id}: collection.json row count is stale")
    gaps = null_gaps(df)
    return {
        "coll": coll,
        "coll_columns": list(df.columns),
        "row_count": int(len(df)),
        "measures_meta": coll["places:measures"],
        "gaps": gaps,
        "zcta_ranges": zcta_range_facts(df, gaps) if not gaps["has_state"] else [],
        "join_report": coll["places:tiger_join"],
        "coverage": tiger_coverage(collection_id, df, coll["places:tiger_join"]),
        "spatial": spatial_facts(collection_id, df),
        "asset": asset_facts(collection_id, df),
        "county_join": county_join_facts(df) if collection_id == "places_county" else None,
        "zcta_join": zcta_join_facts(df) if collection_id == "places_zcta" else None,
        "tile_stats": coll.get("places:tile_stats"),
        "prevalence_range": prevalence_range(df),
    }


# --- table:columns / collection.json text -----------------------------
PARQUET_TYPE_NAMES = {
    "string": "string", "large_string": "string", "int64": "int64",
    "double": "float64",
}


def _file_types(path: Path) -> dict:
    """`{column: type name}`, read from the schema of a Parquet file."""
    import pyarrow.parquet as pq

    return {
        field.name: PARQUET_TYPE_NAMES.get(str(field.type), str(field.type))
        for field in pq.ParquetFile(path).schema_arrow
    }


def _table_columns(collection_id: str, measures_meta: dict) -> list:
    """`table:columns` of the main table. Each type is the type in the file."""
    file_types = _file_types(COLL_DIR[collection_id] / f"{collection_id}.parquet")
    source = SOURCE_COLUMN_TEXT[collection_id]
    record = 'CDC\'s column description: "{text}"'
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
        "state_abbr": "State abbreviation, as CDC reports it.",
        "state_name": "State name, as CDC reports it.",
        "county_name": "County name, as CDC reports it. Informational; geoid is the join key.",
        "place_name": "Place name. Derived: renamed from the source field locationname. The source field placename is dropped (see AGENTS.md, Source handling).",
        "total_population": (
            "Total population, as CDC publishes it with this release. "
            + record.format(text=source["totalpopulation"]) + "."
        ),
        "total_population_18plus": (
            "Population aged 18 and over, as CDC publishes it with this release. "
            + record.format(text=source["totalpop18plus"])
            + ". Not the denominator of every measure: see the "
            f"[measure ids]({HEALTH_AGENTS}#{MEASURE_IDS_ANCHOR})."
        ),
        "point_lon": (
            "Derived. Longitude in degrees, parsed from the source geolocation field. "
            + record.format(text=source["geolocation"])
            + ". A plain number, not a geometry column."
        ),
        "point_lat": "Derived. Latitude in degrees, parsed from the same field as point_lon.",
    }
    cols = []
    for name in column_order(collection_id):
        if name in descriptions:
            cols.append({"name": name, "type": file_types[name], "description": descriptions[name]})
            continue
        for measure in MEASURES:
            suffix = name[len(measure):]
            if not name.startswith(measure) or suffix not in (
                "_crudeprev", "_crude95ci", "_adjprev", "_adj95ci",
            ):
                continue
            # The README folds these columns into one row for each suffix
            # (schema_families in metadata.yaml). The crude column of each
            # measure carries the CDC definition for a reader of the JSON.
            if suffix == "_crudeprev":
                desc = (
                    measures_meta[measure]["description"]
                    or f"Crude prevalence of {measure}, in percent."
                )
                cols.append({"name": name, "type": "float64", "description": desc})
            elif suffix == "_adjprev":
                cols.append({
                    "name": name, "type": "float64",
                    "description": f"Age-adjusted prevalence of {measure}, in percent.",
                })
            else:
                target = name.replace("95ci", "prev")
                cols.append({
                    "name": name, "type": "string",
                    "description": f"Confidence interval of {target}, as '(low, high)' text.",
                })
            break
    wrong = [c["name"] for c in cols if c["type"] != file_types[c["name"]]]
    if wrong or [c["name"] for c in cols] != list(file_types):
        raise ValueError(
            f"{collection_id}: table:columns does not match the file "
            f"(wrong type: {wrong})"
        )
    return cols


def _asset_columns(collection_id: str, asset: dict, spatial: dict, vintage: int) -> list:
    """`table:columns` of the `joined` or `points` asset.

    `asset` is the result of asset_facts, which reads the schema from the
    file and proves each statement here. `spatial` is the result of
    spatial_facts. `vintage` is the TIGER/Line year of the join report.
    """
    main = f"{collection_id}.parquet"
    level = GEOS[collection_id]["tiger_level"]
    namelsad = f"Copied from the NAMELSAD column of the TIGER/Line {vintage} {level} file."
    if vintage == TIGER_DOC_VINTAGE and level == "county":
        namelsad += (
            f' The Census Bureau\'s {TIGER_DOC_TITLE} ({TIGER_DOC_URL}, '
            f'Appendix I-2) describes the field: "{TIGER_NAMELSAD_QUOTE}".'
        )
    if asset["key"] == "joined":
        geometry = (
            f"Derived. TIGER/Line {vintage} {level} polygon geometry, joined "
            f"on geoid. The file declares CRS {spatial['crs_label']}."
        )
    else:
        geometry = (
            f"Derived. The point (point_lon, point_lat) of the same geoid in "
            f"{main}. The file declares CRS {spatial['crs_label']}."
        )
    special = {
        "geoid": f"The geoid of {main}. The file has one row for each row of {main}.",
        "ci_width": (
            f"Derived. The upper bound minus the lower bound of "
            f"{asset['ci_column']} in {main}. NULL where that column is NULL."
        ),
        "NAMELSAD": namelsad,
        asset["primary"]: geometry,
        asset["bbox_column"]: "Derived. GeoParquet 1.1 bounding-box covering column.",
    }
    cols = []
    for name, type_name in asset["fields"]:
        if name in special:
            description = special[name]
        else:
            description = f"Equal to {name} of the same geoid in {main}."
        cols.append({"name": name, "type": type_name, "description": description})
    return cols


def _asset_descriptions(collection_id: str) -> dict:
    """Asset descriptions that the builder writes into collection.json."""
    out = {
        "data": (
            "One row per area, 40 measures, no geometry column. Join on "
            "geoid to TIGER geometry. AGENTS.md has tested queries."
        ),
        "pmtiles": (
            "Vector tiles of the headline measures on TIGER polygons, with "
            "the properties that the five styles read."
        ),
    }
    if collection_id == "places_county":
        out["joined"] = (
            "The headline measures (diabetes, frequent mental distress, "
            "lack of health insurance at ages 18-64, food insecurity) and "
            "the width of the diabetes confidence interval, one row per "
            "matched county, with TIGER county polygons. The PMTiles and "
            "the five styles are built from this file."
        )
    else:
        out["points"] = (
            "The headline measures (diabetes, frequent mental distress, "
            "lack of health insurance at ages 18-64, food insecurity) and "
            "the width of the diabetes confidence interval, one row per "
            "area. The geometry is the point (point_lon, point_lat) of the "
            f"main table, {collection_id}.parquet, which has all 40 measures "
            "and no geometry."
        )
    return out


def _gap_labels(gaps: dict) -> list:
    """`(long, short)` label pairs, one for each gap group, in group order.

    A group that is one whole CDC category gets the category name. The
    largest other group gets a count, because its id list is long and the
    other rows of the table name the rest.
    """
    by_category: dict[str, set] = {}
    for measure in MEASURES:
        by_category.setdefault(CATEGORY[measure], set()).add(measure)
    plain = [g for g in gaps["groups"] if set(g["measures"]) not in by_category.values()]
    largest = max(plain, key=lambda g: len(g["measures"]), default=None)
    labels = []
    for group in gaps["groups"]:
        measures = group["measures"]
        ids = ", ".join(f"`{m}`" for m in measures)
        category = next(
            (c for c, members in by_category.items() if members == set(measures)), None
        )
        if category:
            labels.append((
                f"The {len(measures)} {category} measures: {ids}",
                f"the {len(measures)} {category} measures",
            ))
        elif group is largest and len(measures) > 8:
            labels.append((
                f"{len(measures)} measures: each measure that no other row names",
                f"the group of {len(measures)} measures",
            ))
        else:
            labels.append((ids, ids))
    return labels


def _state_phrase(states: list) -> str:
    if len(states) <= 2:
        return _join_words(states)
    return f"{len(states)} states ({', '.join(states)})"


def _gap_summary(gaps: dict) -> str:
    """One generated paragraph on the NULL gaps, for a README or a description."""
    labels = _gap_labels(gaps)
    total = len(MEASURES)
    if gaps["has_state"]:
        whole = [(g, s) for g, (_, s) in zip(gaps["groups"], labels) if g["states"]]
        count = sum(len(g["measures"]) for g, _ in whole)
        parts = [f"{s} in {_state_phrase(g['states'])}" for g, s in whole]
        text = (
            f"{count} of the {total} measures have no estimate in one or "
            f"more whole states: {'; '.join(parts)}."
        )
        rest = [
            (g, s) for g, (_, s) in zip(gaps["groups"], labels)
            if g["null_rows"] > g["rows_in_states"]
        ]
        if rest:
            text += " Outside those states, " + "; ".join(
                f"{s} is NULL on {g['null_rows'] - g['rows_in_states']:,} row(s)"
                for g, s in rest
            ) + "."
        return text
    parts = [
        f"{s} on {g['null_rows']:,} rows"
        for g, (_, s) in zip(gaps["groups"], labels) if g["null_rows"]
    ]
    count = sum(len(g["measures"]) for g in gaps["groups"] if g["null_rows"])
    return (
        f"{count} of the {total} measures are NULL on some of the "
        f"{gaps['rows']:,} rows: {'; '.join(parts)}."
    )


def _gap_claim_check(collection_id: str, gaps: dict, label: str) -> str:
    """One query that proves the whole gap table.

    The query measures, for each measure, the NULL row count and the states
    with no estimate. It groups the measures the same way null_gaps does
    and returns each group that the docs and the data do not share.
    """
    url = _data_url(collection_id)
    documented = ",\n  ".join(
        "('{}', '{}', {})".format(
            " ".join(g["measures"]), " ".join(g["states"]), g["null_rows"]
        )
        for g in gaps["groups"]
    )
    if gaps["has_state"]:
        by_measure = (
            "by_state AS (\n"
            "  SELECT col, state_abbr, count(*) AS n, count(v) AS est\n"
            "  FROM long GROUP BY col, state_abbr\n"
            "), by_measure AS (\n"
            "  SELECT replace(col, '_crudeprev', '') AS measure,\n"
            "         CAST(sum(n - est) AS BIGINT) AS null_rows,\n"
            "         coalesce(string_agg(state_abbr, ' ' ORDER BY state_abbr)\n"
            "                  FILTER (WHERE est = 0), '') AS states\n"
            "  FROM by_state GROUP BY col\n"
            ")"
        )
        select = "SELECT state_abbr, COLUMNS('_crudeprev$')"
    else:
        by_measure = (
            "by_measure AS (\n"
            "  SELECT replace(col, '_crudeprev', '') AS measure,\n"
            "         count(*) - count(v) AS null_rows, '' AS states\n"
            "  FROM long GROUP BY col\n"
            ")"
        )
        select = "SELECT COLUMNS('_crudeprev$')"
    sql = (
        "WITH long AS (\n"
        f"  FROM ({select} FROM read_parquet('{url}'))\n"
        "  UNPIVOT INCLUDE NULLS (v FOR col IN (COLUMNS('_crudeprev$')))\n"
        f"), {by_measure}, measured AS (\n"
        "  SELECT string_agg(measure, ' ' ORDER BY measure) AS measures,\n"
        "         states, null_rows\n"
        "  FROM by_measure GROUP BY states, null_rows\n"
        "), documented(measures, states, null_rows) AS (VALUES\n"
        f"  {documented}\n"
        ")\n"
        "(SELECT * FROM measured EXCEPT SELECT * FROM documented)\n"
        "UNION ALL\n"
        "(SELECT * FROM documented EXCEPT SELECT * FROM measured);"
    )
    return readme_lib.claim_check(label, sql)


def _description(collection_id: str, row_count: int, gaps: dict) -> str:
    cfg = GEOS[collection_id]
    words = GEO_TEXT[collection_id]
    adj_note = (
        "The table has crude and age-adjusted prevalence."
        if cfg["has_adjusted"] else
        "The table has crude prevalence only."
    )
    body = (
        f"CDC's [PLACES: Local Data for Better Health]({PAGE_URL}), "
        f"{RELEASE_LABEL}, {words['level']} level: {row_count:,} rows, one "
        f"per {words['one']}, with {len(MEASURES)} model-based health "
        f"measures. {adj_note} {_gap_summary(gaps)} A NULL is no estimate, "
        "not a zero. Read [AGENTS.md](AGENTS.md) for the keys, the measured "
        "gaps and tested queries, and the [Health agent guide](../AGENTS.md) "
        "for the measure ids."
    )
    meta = meta_lib.load_metadata(SUB_CATALOG, collection_id)
    if not meta["source_page"].endswith("/" + cfg["dataset_id"]):
        raise ValueError(
            f"{collection_id}: source_page in metadata.yaml must be the "
            f"dataset page of {cfg['dataset_id']}"
        )
    return meta_lib.render_description(meta, body)


# --- README.md / AGENTS.md of one collection -------------------------
HEALTH_README = "../README.md"
HEALTH_AGENTS = "../AGENTS.md"
SHARED_LIMITS_ANCHOR = "limits-shared-by-all-four-collections"
MEASURE_IDS_ANCHOR = "measure-ids"
# Sections of the health agent guide that hold text the four collections
# share. A collection doc links to the section and does not repeat it.
SUFFIXES_ANCHOR = "column-suffixes"
INTERVALS_ANCHOR = "confidence-intervals"
NULLS_ANCHOR = "null-values"
COORDINATES_ANCHOR = "coordinates"


def _assets_section(collection_id: str, facts: dict) -> str:
    """The README section on the GeoParquet asset, the PMTiles and the styles.

    The column list is the schema of the file. AGENTS.md states what the
    columns hold, with the check.
    """
    spatial = facts["spatial"]
    report = facts["join_report"]
    columns = ", ".join(f"`{c}`" for c in spatial["columns"])
    described = (
        f"`table:columns` of the `{spatial['key']}` asset in "
        "[collection.json](collection.json) describes each column."
    )
    if spatial["key"] == "joined":
        return (
            "## Joined copy, PMTiles and styles\n\n"
            f"The `joined` asset, `{spatial['file']}`, is a GeoParquet file "
            f"with TIGER/Line {report['tiger_vintage']} county polygons and "
            f"these columns: {columns}. {described} The PMTiles and the five "
            "map styles are built from it. Open the collection in the data "
            "browser (link at the top of this page) to switch styles."
        )
    return (
        "## Points copy, PMTiles and styles\n\n"
        f"The `points` asset, `{spatial['file']}`, is a GeoParquet file "
        f"with one point per row and these columns: {columns}. {described} "
        f"The PMTiles polygons come from a TIGER/Line {report['tiger_vintage']} "
        f"`{report['level']}` join that the build makes for the tiles and "
        "does not publish as a file. The five map styles draw those "
        "polygons."
    )


def _gaps_readme(collection_id: str, facts: dict) -> str:
    """The README view of the NULL gaps: by row and by state.

    AGENTS.md has the other view, a table by measure. Each number here has
    its own claim check.
    """
    gaps = facts["gaps"]
    url = _data_url(collection_id)
    total = len(MEASURES)
    complete = gaps["rows"] - gaps["rows_any_null"]
    text = (
        f"{gaps['rows_any_null']:,} of the {gaps['rows']:,} rows have no "
        "estimate for one or more measures.\n"
        + readme_lib.claim_check(
            "places-rows-with-a-null",
            f"SELECT n FROM (SELECT count(*) AS n FROM read_parquet('{url}') "
            f"WHERE COLUMNS('_crudeprev$') IS NOT NULL) WHERE n != {complete};",
        )
    )
    if gaps["has_state"]:
        by_count: dict[int, list] = {}
        per_state: dict[str, int] = {}
        for group in gaps["groups"]:
            for state in group["states"]:
                per_state[state] = per_state.get(state, 0) + len(group["measures"])
        for state, count in sorted(per_state.items()):
            by_count.setdefault(count, []).append(state)
        ordered = sorted(by_count.items(), reverse=True)
        if ordered:
            parts = [
                f"{_join_words(states)} have no estimate for {count} of the "
                f"{total} measures"
                for count, states in ordered
            ]
            cases = " ".join(
                "WHEN state_abbr IN ({}) THEN {}".format(
                    ", ".join(f"'{s}'" for s in states), count
                )
                for count, states in ordered
            )
            sentence = "; ".join(parts)
            text += (
                f"\n\nBy state: {sentence}. Each other state has an "
                "estimate for each measure.\n"
                + readme_lib.claim_check(
                    "places-measures-with-no-estimate-by-state",
                    "SELECT state_abbr, k FROM (\n"
                    "  SELECT state_abbr, len(list_filter([*COLUMNS('_crudeprev$')], lambda est: est = 0)) AS k\n"
                    "  FROM (SELECT state_abbr, count(COLUMNS('_crudeprev$'))\n"
                    f"        FROM read_parquet('{url}') GROUP BY state_abbr))\n"
                    f"WHERE k != CASE {cases} ELSE 0 END;",
                )
            )
    tail = (
        " and an approximation of the states by ZCTA code range"
        if facts["zcta_ranges"] else ""
    )
    return (
        text + f"\n\n[AGENTS.md](AGENTS.md#measured-gaps) has the table by "
        f"measure{tail}. Read the [NULL rule]({HEALTH_AGENTS}#{NULLS_ANCHOR}) "
        "before you fill or count a missing value."
    )


def _coverage_readme(collection_id: str, facts: dict) -> str:
    """The README view of coverage. AGENTS.md has the detail."""
    report, coverage = facts["join_report"], facts["coverage"]
    missing = report["unmatched_tiger"]["count"]
    tiger = (
        f"{missing:,} of the {report['tiger_rows']:,} TIGER/Line "
        f"{report['tiger_vintage']} `{report['level']}` features have no row"
    )
    unmatched = report["unmatched_df"]["count"]
    rows = (
        f" {unmatched:,} rows match no TIGER feature and have no polygon on "
        "the map."
        if unmatched else ""
    )
    more = " [AGENTS.md](AGENTS.md#measured-tiger-join) has the detail."
    if coverage is None:
        return f"This table has no state column. {tiger}.{rows}{more}"
    inside = (
        f", {coverage['in_state']:,} of them under a state FIPS prefix "
        "that has rows in this table"
        if coverage["in_state"] else ""
    )
    return f"{tiger}{inside}.{rows}{more}"


def _tiger_section(collection_id: str, facts: dict) -> str:
    """The AGENTS.md section on the measured TIGER join, in both directions."""
    report, coverage = facts["join_report"], facts["coverage"]
    url = _data_url(collection_id)
    level = f"TIGER/Line {report['tiger_vintage']} `{report['level']}`"
    checks = []
    unmatched = report["unmatched_df"]["count"]
    if unmatched:
        examples = report["unmatched_df"]["examples"][:5]
        geoids = ", ".join(f"'{g}'" for g in examples)
        first = (
            f"{unmatched:,} rows match no {level} GEOID (for example "
            f"{', '.join(f'`{g}`' for g in examples)}). These rows are in "
            "the main table. The PMTiles polygons come from the TIGER join, "
            "so these rows have no polygon on the map."
        )
        checks.append(
            f"SELECT 'example rows' FROM (SELECT count(*) AS n FROM "
            f"read_parquet('{url}') WHERE geoid IN ({geoids})) WHERE n != {len(examples)}"
        )
    else:
        first = f"Each row matches a {level} GEOID."
    second = (
        f"{report['unmatched_tiger']['count']:,} of the "
        f"{report['tiger_rows']:,} TIGER features have no row in this table."
    )

    def verb(count: int) -> str:
        return "is" if count == 1 else "are"

    if coverage is not None:
        examples = coverage["in_state_examples"]
        if coverage["in_state"]:
            shown = ", ".join(f"`{g}` {n}" for g, n in examples)
            lead = "" if coverage["in_state"] == len(examples) else "for example "
            second += (
                f" Of these, {coverage['in_state']:,} {verb(coverage['in_state'])} "
                "under a state FIPS prefix that has rows in this table "
                f"({lead}{shown})."
            )
            geoids = ", ".join(f"'{g}'" for g, _ in examples)
            checks.append(
                f"SELECT geoid FROM read_parquet('{url}') WHERE geoid IN ({geoids})"
            )
        if coverage["other"]:
            second += (
                f" The other {coverage['other']:,} {verb(coverage['other'])} "
                "under prefixes with no row here: "
                f"{', '.join(coverage['other_prefixes'])}."
            )
    text = f"{first}\n\n{second}"
    if checks:
        text += "\n" + readme_lib.claim_check(
            "places-tiger-join-examples", "\nUNION ALL\n".join(checks) + ";"
        )
    return text


def _variant_text(collection_id: str) -> str:
    link = (
        f"[Prevalence variants]({HEALTH_README}#{SHARED_LIMITS_ANCHOR}) "
        "gives the variant of each collection."
    )
    if GEOS[collection_id]["has_adjusted"]:
        return (
            "The map styles and the GeoParquet copy of this collection use "
            f"age-adjusted prevalence (`_adjprev`). {link}"
        )
    return (
        "This table has no `_adjprev` and no `_adj95ci` column, and its "
        f"maps use crude prevalence. {link}"
    )


QUICK_START_NAMES = {
    "places_county": ["county_name", "state_abbr", "total_population"],
    "places_tract": ["county_name", "state_abbr", "total_population"],
    "places_place": ["place_name", "state_abbr", "total_population"],
    "places_zcta": ["total_population"],
}


def _quick_start(collection_id: str) -> str:
    """The README query, with the rows that it returns on the local file.

    The claim check compares the `geoid` and the value of each printed row
    with the published file.
    """
    import duckdb

    data_url = _data_url(collection_id)
    names = QUICK_START_NAMES[collection_id]
    value = f"{HEADLINE_CHRONIC}_crudeprev"
    header = ["geoid", *names, value]
    query = (
        f"SELECT {', '.join(header)}\n"
        f"FROM read_parquet('{data_url}')\n"
        f"ORDER BY {value} DESC NULLS LAST, geoid\n"
        "LIMIT 10"
    )
    con = duckdb.connect()
    rows = con.execute(
        query.replace(stac_lib.PUBLIC_BASE, stac_lib.CATALOG.as_posix())
    ).fetchall()
    con.close()
    if len(rows) != 10 or any(row[-1] is None for row in rows):
        raise ValueError(f"{collection_id}: the Quick Start query gives no 10 values")

    def cell(v) -> str:
        return f"{v:,}" if isinstance(v, int) else str(v)

    table = "\n".join([
        "| " + " | ".join(header) + " |",
        "|" + "---|" * len(header),
        *("| " + " | ".join(cell(v) for v in row) + " |" for row in rows),
    ])
    documented = ", ".join(f"('{row[0]}', {row[-1]!r})" for row in rows)
    check = readme_lib.claim_check(
        "places-quick-start-result",
        f"SELECT geoid, {value} FROM (\n{query})\n"
        f"WHERE (geoid, {value}) NOT IN (VALUES {documented});",
    )
    return (
        f"```sql\nINSTALL httpfs; LOAD httpfs;\n{query};\n```\n\n"
        f"Result:\n\n{table}\n{check}"
    )


def _readme_body(collection_id: str, facts: dict) -> str:
    cfg = GEOS[collection_id]
    words = GEO_TEXT[collection_id]
    row_count = facts["row_count"]
    data_url = _data_url(collection_id)
    row_count_check = readme_lib.claim_check(
        "places-row-count",
        f"SELECT count(*) AS n FROM read_parquet('{data_url}') HAVING n != {row_count};",
    )
    adj_line = (
        "Each measure has a crude and an age-adjusted prevalence."
        if cfg["has_adjusted"] else
        "Each measure has a crude prevalence only."
    )
    limitations = [
        f"The [Health README]({HEALTH_README}#{SHARED_LIMITS_ANCHOR}) has "
        "the limits that the four PLACES tables share.",
        "**Coverage.** " + _coverage_readme(collection_id, facts),
        "**Measures with no estimate.** " + _gaps_readme(collection_id, facts),
        "**Prevalence variant.** " + _variant_text(collection_id),
    ]
    return f"""
CDC [PLACES: Local Data for Better Health]({PAGE_URL}), {RELEASE_LABEL},
{words['level']} level: **{row_count:,} rows**, one per {words['one']}, with
{len(MEASURES)} model-based health measures. {adj_line} The
[Health README]({HEALTH_README}) says what PLACES is, and the
[decode table]({HEALTH_AGENTS}#{MEASURE_IDS_ANCHOR}) defines each measure id.
{row_count_check}

## Quick Start

{_quick_start(collection_id)}

{_assets_section(collection_id, facts)}

## Suggested uses

{meta_lib.render_suggested_uses(meta_lib.load_metadata(SUB_CATALOG, collection_id))}

## Limitations

{chr(10).join(chr(10) + part for part in limitations).strip()}
""".strip()


def _source_handling(collection_id: str, facts: dict) -> str:
    """What the build does to this one source dataset, as a bullet list.

    The claim checks follow the list. A comment between two bullets would
    split the list in two.
    """
    source_col = GEOS[collection_id]["source_geoid_col"]
    data_url = _data_url(collection_id)
    lines = [f"- The source field `{source_col}` is `geoid`."]
    checks = []
    if collection_id == "places_county":
        lines.append(
            "- Connecticut rows use planning-region codes "
            "(`09110` to `09190`), as the source does."
        )
        checks.append(readme_lib.claim_check(
            "places-connecticut-planning-regions",
            f"SELECT geoid FROM read_parquet('{data_url}') WHERE state_abbr = 'CT' "
            "AND geoid NOT BETWEEN '09110' AND '09190';",
        ))
    if collection_id == "places_tract":
        lines.append(
            "- `county_geoid` is the source field `countyfips`. It equals "
            "the first 5 characters of `geoid` on every row."
        )
        checks.append(readme_lib.claim_check(
            "places-tract-county-prefix",
            f"SELECT geoid FROM read_parquet('{data_url}') "
            "WHERE substr(geoid, 1, 5) != county_geoid LIMIT 10;",
        ))
        lines.append(
            "- The source names one column `mobility_crudeprev_`, with an "
            "underscore at the end. This table names it `mobility_crudeprev`."
        )
    if collection_id == "places_place":
        lines.append(
            "- The source has two name fields. This table keeps "
            "`locationname` as `place_name` and drops `placename`, which "
            "repeats `placefips` on every source row. The build stops if "
            "that changes."
        )
        lines.append(
            "- The source names the social-isolation measure `isolation_*` "
            "in this dataset. This table names those columns "
            "`loneliness_*`, the name the other three tables use."
        )
    if collection_id == "places_zcta":
        lines.append(
            "- The source dataset has no state, county or name field, so "
            "this table has none."
        )
    if not GEOS[collection_id]["has_adjusted"]:
        lines.append(
            "- The source dataset has no age-adjusted column, so this "
            "table has no `_adjprev` and no `_adj95ci` column."
        )
    return "\n".join(lines + checks)


def _asset_check(collection_id: str, facts: dict) -> str:
    """One claim check for what the columns of the GeoParquet asset hold.

    The query takes each row of the main table, with the interval width
    computed from the text column, and removes the rows that the asset
    holds. No row stays when the docs are true. For a `points` asset the
    row also holds the point, read from the bbox covering column: the
    catalog grader runs a check with no spatial function.
    """
    asset, spatial = facts["asset"], facts["spatial"]
    data_url = _data_url(collection_id)
    asset_url = _data_url(collection_id, "_" + asset["key"])
    ci = asset["ci_column"]
    shared = ", ".join(["geoid", *asset["shared"]])
    width = (
        f"CAST(CAST(regexp_extract({ci}, ',\\s*([\\-0-9.]+)\\s*\\)', 1) AS DOUBLE) - "
        f"CAST(regexp_extract({ci}, '\\(\\s*([\\-0-9.]+)', 1) AS DOUBLE) AS DECIMAL(9, 2))"
    )
    main_point = asset_point = ""
    if spatial["points_match"]:
        bbox = asset["bbox_column"]
        main_point = ", point_lon, point_lat, point_lon, point_lat"
        asset_point = f", {bbox}.xmin, {bbox}.ymin, {bbox}.xmax, {bbox}.ymax"
    return readme_lib.claim_check(
        "places-asset-equals-table",
        "SELECT 'row count' FROM (SELECT "
        f"(SELECT count(*) FROM read_parquet('{asset_url}')) AS a, "
        f"(SELECT count(*) FROM read_parquet('{data_url}')) AS t) WHERE a != t\n"
        "UNION ALL\n"
        "SELECT geoid FROM (\n"
        f"  SELECT {shared}, {width}{main_point}\n"
        f"  FROM read_parquet('{data_url}')\n"
        "  EXCEPT\n"
        f"  SELECT {shared}, CAST(ci_width AS DECIMAL(9, 2)){asset_point}\n"
        f"  FROM read_parquet('{asset_url}'))\n"
        "LIMIT 10;",
    )


def _crs_section(collection_id: str, facts: dict) -> str:
    spatial, asset = facts["spatial"], facts["asset"]
    report = facts["join_report"]
    data_url = _data_url(collection_id)
    asset_url = _data_url(collection_id, "_" + spatial["key"])
    geometry = _join_words([f"`{t}`" for t in spatial["geometry_types"]])
    crs_check = readme_lib.claim_check(
        "places-asset-crs",
        "SELECT 'crs' WHERE NOT EXISTS (\n"
        f"  SELECT 1 FROM parquet_kv_metadata('{asset_url}')\n"
        "  WHERE decode(key) = 'geo' AND json_extract_string(decode(value), "
        f"'$.columns.{spatial['primary']}.crs.id.code') = '{spatial['crs_code']}');",
    )
    range_check = readme_lib.claim_check(
        "places-point-degrees",
        f"SELECT geoid FROM read_parquet('{data_url}') WHERE point_lon IS NULL "
        "OR point_lat IS NULL OR point_lon NOT BETWEEN -180 AND 180 "
        "OR point_lat NOT BETWEEN -90 AND 90 LIMIT 10;",
    )
    source_text = SOURCE_COLUMN_TEXT[collection_id]["geolocation"]
    holds = (
        f"The `{spatial['key']}` asset has one row for each row of the main "
        "table. "
    )
    if spatial["key"] == "points":
        if not spatial["points_match"]:
            raise ValueError(
                f"{collection_id}: a point of the points asset is not "
                "(point_lon, point_lat); correct the docs"
            )
        holds += "Its point is (`point_lon`, `point_lat`) of the same `geoid`. "
    holds += (
        f"{_join_words([f'`{c}`' for c in asset['shared']])} hold the values "
        "of the main table, and `ci_width` is the upper bound minus the "
        f"lower bound of `{asset['ci_column']}`."
    )
    if asset["has_namelsad"]:
        holds += (
            f" `NAMELSAD` is copied from the TIGER/Line "
            f"{report['tiger_vintage']} `{report['level']}` file."
        )
    parts = [
        f"`{spatial['file']}` (`{spatial['key']}` asset) has {geometry} "
        f"geometry. The file declares CRS {spatial['crs_label']}.\n{crs_check}",
        f"{holds}\n{_asset_check(collection_id, facts)}",
        "`point_lon` and `point_lat` in the main table are plain numbers in "
        "degrees, on every row. The file declares no CRS for them. CDC "
        f"describes the source field as \"{source_text}\" "
        f"([dataset record]({record_url(collection_id)})).\n{range_check}",
    ]
    if spatial["crs_code"] != "4326":
        parts.append(
            f"{spatial['crs_label'].split(' ')[0]} is not EPSG:4326: transform "
            "one side before a spatial overlay with WGS 84 data."
        )
    return "\n\n".join(parts)


def _gaps_section(collection_id: str, facts: dict) -> str:
    """The AGENTS.md table of NULL gaps by measure group, with its check."""
    gaps = facts["gaps"]
    labels = _gap_labels(gaps)
    if gaps["has_state"]:
        header = "| Measures | Whole states with no estimate | NULL rows |\n|---|---|---:|"
        rows = [
            f"| {long} | {', '.join(g['states']) or 'none'} | {g['null_rows']:,} |"
            for g, (long, _) in zip(gaps["groups"], labels)
        ]
    else:
        header = "| Measures | NULL rows |\n|---|---:|"
        rows = [
            f"| {long} | {g['null_rows']:,} |"
            for g, (long, _) in zip(gaps["groups"], labels)
        ]
    parts = [
        "All columns of one measure are NULL on the same rows. Counts are "
        "for the `_crudeprev` column.",
        "\n".join([header, *rows]) + "\n"
        + _gap_claim_check(collection_id, gaps, "places-gap-table"),
    ]
    years = data_years(facts["measures_meta"])
    if gaps["has_state"] and len(years) == len(MEASURES):
        whole = {m for g in gaps["groups"] if g["states"] for m in g["measures"]}
        whole_years = sorted({years[m] for m in whole})
        rest_years = sorted({years[m] for m in MEASURES if m not in whole})
        if len(whole_years) == 1 and len(rest_years) == 1 and whole_years != rest_years:
            parts.append(
                f"Each measure with a whole-state gap has data year "
                f"{whole_years[0]} in its CDC definition. Each other "
                f"measure has data year {rest_years[0]} (see the "
                f"[decode table]({HEALTH_AGENTS}#{MEASURE_IDS_ANCHOR}))."
            )
    for item in facts["zcta_ranges"]:
        label = next(
            short for g, (_, short) in zip(gaps["groups"], labels)
            if g["measures"] == item["measures"]
        )
        example = f"{item['measures'][0]}_crudeprev"
        in_range = " OR ".join(
            f"CAST(substr(geoid, 1, 3) AS INTEGER) BETWEEN {low} AND {high}"
            for low, high in ZCTA_PREFIX_RANGES
        )
        ranges = _join_words([f"{low} to {high}" for low, high in ZCTA_PREFIX_RANGES])
        url = _data_url(collection_id)
        check = readme_lib.claim_check(
            "places-zcta-null-in-range",
            f"SELECT 'null outside the ranges' FROM read_parquet('{url}') "
            f"WHERE {example} IS NULL AND NOT ({in_range})\n"
            "UNION ALL\n"
            f"SELECT 'counts' FROM (SELECT count(*) AS n, count({example}) AS est "
            f"FROM read_parquet('{url}') WHERE {in_range}) "
            f"WHERE n != {item['rows_in_range']} OR est != {item['estimates_in_range']};",
        )
        parts.append(
            "This table has no state column. Each of the "
            f"{item['null_rows']:,} NULL rows of {label} has a ZCTA code "
            f"whose first 3 digits are in {ranges.replace(' and ', ' or ')}. "
            f"{item['estimates_in_range']:,} of the "
            f"{item['rows_in_range']:,} rows in those ranges have an "
            "estimate. Those ranges are an approximation of Pennsylvania "
            "and Kentucky that this catalog made. The catalog did not check "
            "the state of each ZCTA. The ranges say nothing about the "
            f"other groups.\n{check}"
        )
    return "\n\n".join(parts)


def _interval_recipe() -> str:
    """The query that parses a confidence-interval column, on places_county.

    The health agent guide prints it one time for the four tables.
    tests/test_doc_sql.py does not read that guide, so this function runs
    the query on the local file and stops the docs if it returns no row.
    """
    import duckdb

    sql = f"""SELECT geoid, diabetes_crudeprev,
       CAST(regexp_extract(diabetes_crude95ci, '\\(\\s*([\\-0-9.]+)', 1) AS DOUBLE) AS ci_low,
       CAST(regexp_extract(diabetes_crude95ci, ',\\s*([\\-0-9.]+)\\s*\\)', 1) AS DOUBLE) AS ci_high
FROM read_parquet('{_data_url("places_county")}')
WHERE diabetes_crude95ci IS NOT NULL
ORDER BY ci_high - ci_low DESC
LIMIT 10;"""
    con = duckdb.connect()
    rows = con.execute(
        sql.replace(stac_lib.PUBLIC_BASE, stac_lib.CATALOG.as_posix())
    ).fetchall()
    con.close()
    if not rows or any(low is None or high is None or low > high for _, _, low, high in rows):
        raise ValueError("the confidence-interval recipe does not parse the local file")
    return sql


INTERVAL_FORM = r"(\(\s*[0-9.]+,\s*[0-9.]+\)\|?)*"


def _interval_form_check() -> str:
    """A claim check that each interval value has the `(low, high)` form.

    The query joins the interval columns of a row with `|` and matches the
    result with one pattern. A NULL adds no text. The function runs the
    query on the four local tables and stops the docs if a row fails.
    """
    import duckdb

    sql = "\nUNION ALL\n".join(
        f"SELECT geoid FROM (SELECT geoid, concat_ws('|', *COLUMNS('95ci$')) AS ci "
        f"FROM read_parquet('{_data_url(cid)}'))\n"
        f"  WHERE regexp_full_match(ci, '{INTERVAL_FORM}') = false"
        for cid in GEOS
    ) + ";"
    con = duckdb.connect()
    rows = con.execute(
        sql.replace(stac_lib.PUBLIC_BASE, stac_lib.CATALOG.as_posix())
    ).fetchall()
    con.close()
    if rows:
        raise ValueError(
            f"{len(rows)} rows have an interval value that is not `(low, high)`"
        )
    return readme_lib.claim_check("places-interval-text-form", sql)


def _join_recipe(collection_id: str, facts: dict) -> str | None:
    """A tested `geoid` join for the two tables that had none."""
    data_url = _data_url(collection_id)
    if collection_id == "places_county":
        join = facts["county_join"]
        rows = facts["row_count"]
        rest = named = ""
        if join["unmatched"] and len(join["unmatched"]) <= 3:
            shown = _join_words([f"`{g}` ({n})" for g, n in join["unmatched"]])
            verb = "matches" if len(join["unmatched"]) == 1 else "match"
            rest = f" {shown} {verb} none."
            listed = ", ".join(f"'{g}'" for g, _ in join["unmatched"])
            named = (
                "\nUNION ALL\n"
                f"SELECT p.geoid FROM read_parquet('{data_url}') p ANTI JOIN "
                f"read_parquet('{join['url']}') q ON q.geoid = p.geoid AND "
                f"q.agglvl_code = '70' WHERE p.geoid NOT IN ({listed})"
            )
        check = readme_lib.claim_check(
            "places-county-qcew-join",
            "SELECT 'matched' FROM (SELECT count(*) AS n FROM "
            f"read_parquet('{data_url}') p JOIN read_parquet('{join['url']}') q "
            "ON q.geoid = p.geoid AND q.agglvl_code = '70') "
            f"WHERE n != {join['matched']}\n"
            "UNION ALL\n"
            f"SELECT 'two total rows' FROM read_parquet('{join['url']}') "
            f"WHERE agglvl_code = '70' GROUP BY geoid HAVING count(*) > 1{named};",
        )
        return f"""Age-adjusted diabetes prevalence beside the {join['year']} average weekly wage of the same county, from [`economy/qcew_county`](../../economy/qcew_county/AGENTS.md), joined on `geoid`. {join['matched']:,} of the {rows:,} rows here match a {join['year']} county total row (`agglvl_code = '70'`) there, and no row matches two.{rest}
{check}

```sql
SELECT p.geoid, p.county_name, p.state_abbr, p.diabetes_adjprev, q.avg_weekly_wage
FROM read_parquet('{data_url}') p
JOIN read_parquet('{join['url']}') q
  ON q.geoid = p.geoid AND q.agglvl_code = '70'
ORDER BY q.avg_weekly_wage DESC NULLS LAST, p.geoid
LIMIT 10;
```"""
    if collection_id == "places_zcta":
        join = facts["zcta_join"]
        check = readme_lib.claim_check(
            "places-zcta-ipeds-join",
            "SELECT n, matched FROM (SELECT count(*) AS n, count(z.geoid) AS matched "
            f"FROM read_parquet('{join['url']}') i LEFT JOIN read_parquet('{data_url}') z "
            "ON z.geoid = substr(i.zip, 1, 5)) "
            f"WHERE n != {join['institutions']} OR matched != {join['matched']}\n"
            "UNION ALL\n"
            f"SELECT count(*), 0 FROM read_parquet('{join['url']}') "
            "WHERE NOT regexp_matches(zip, '^[0-9]{5}(-[0-9]{4})?$') HAVING count(*) > 0;",
        )
        return f"""Institutions of [`education/ipeds_institutions`](../../education/ipeds_institutions/AGENTS.md) with the crude diabetes prevalence of the ZCTA whose code is the first 5 characters of the institution's `zip`. Each `zip` value is 5 digits or ZIP+4 text, and {join['matched']:,} of the {join['institutions']:,} institutions match a row here. The join compares codes. This catalog did not check that each institution is inside the ZCTA polygon. The Census Bureau's [{TIGER_DOC_TITLE}]({TIGER_DOC_URL}) (section 4.23) states: "{TIGER_ZCTA_CODE_QUOTE}" It also states: "{TIGER_ZCTA_GAP_QUOTE}".
{check}

```sql
SELECT i.institution_name, i.state, z.geoid AS zcta, z.diabetes_crudeprev
FROM read_parquet('{join['url']}') i
JOIN read_parquet('{data_url}') z
  ON z.geoid = substr(i.zip, 1, 5)
ORDER BY z.diabetes_crudeprev DESC NULLS LAST, i.unitid
LIMIT 10;
```"""
    return None


def _recipes(collection_id: str, facts: dict) -> str:
    """Tested queries for this one table. Each runs in tests/test_doc_sql.py."""
    cfg = GEOS[collection_id]
    words = GEO_TEXT[collection_id]
    gaps = facts["gaps"]
    data_url = _data_url(collection_id)
    names = {
        "places_county": "county_name, state_abbr, ",
        "places_tract": "county_name, state_abbr, ",
        "places_place": "place_name, state_abbr, ",
        "places_zcta": "total_population, ",
    }[collection_id]
    rank_col = _headline_field(HEADLINE_CHRONIC, cfg["has_adjusted"])
    variant = "age-adjusted" if cfg["has_adjusted"] else "crude"
    recipes = [f"""Top 10 {words['many']} by {variant} diabetes prevalence:

```sql
SELECT geoid, {names}{rank_col}
FROM read_parquet('{data_url}')
ORDER BY {rank_col} DESC NULLS LAST
LIMIT 10;
```"""]

    if gaps["has_state"]:
        whole = [g for g in gaps["groups"] if g["states"]]
        if whole:
            measure = (
                HEADLINE_SOCIAL if HEADLINE_SOCIAL in whole[0]["measures"]
                else whole[0]["measures"][0]
            )
            recipes.append(f"""States with no estimate for one measure (here `{measure}`), with their row counts:

```sql
SELECT state_abbr, count(*) AS rows_in_state
FROM read_parquet('{data_url}')
GROUP BY state_abbr
HAVING count({measure}_crudeprev) = 0
ORDER BY state_abbr;
```""")
    else:
        recipes.append(f"""NULL rows of one measure (here `{HEADLINE_CHRONIC}`) by 3-digit ZCTA prefix:

```sql
SELECT substr(geoid, 1, 3) AS prefix, count(*) AS null_rows
FROM read_parquet('{data_url}')
WHERE {HEADLINE_CHRONIC}_crudeprev IS NULL
GROUP BY prefix
ORDER BY prefix;
```""")

    if collection_id == "places_county":
        recipes.append(f"""Unweighted mean of the county estimates of frequent mental distress, 10 highest states:

```sql
SELECT state_abbr, round(avg(mhlth_crudeprev), 1) AS mean_mhlth_crudeprev, count(*) AS counties
FROM read_parquet('{data_url}')
WHERE mhlth_crudeprev IS NOT NULL
GROUP BY state_abbr
ORDER BY mean_mhlth_crudeprev DESC
LIMIT 10;
```""")
    join_recipe = _join_recipe(collection_id, facts)
    if join_recipe:
        recipes.append(join_recipe)
    if collection_id == "places_place":
        points_url = _data_url(collection_id, "_points")
        extra = "obesity_crudeprev"
        if extra in facts["asset"]["shared"] or extra not in facts["coll_columns"]:
            raise ValueError(f"places_place: choose a different column than {extra}")
        recipes.append(f"""Places in a longitude and latitude box, read from the `points` asset with its `bbox` column. A join on `geoid` adds a column that only the main table has (here `{extra}`):

```sql
SELECT p.geoid, p.place_name, p.state_abbr, p.{rank_col}, t.{extra}
FROM read_parquet('{points_url}') p
JOIN read_parquet('{data_url}') t ON t.geoid = p.geoid
WHERE p.bbox.xmin BETWEEN -88.5 AND -87.5 AND p.bbox.ymin BETWEEN 41.5 AND 42.5
ORDER BY p.{rank_col} DESC NULLS LAST
LIMIT 10;
```""")
    if collection_id == "places_tract":
        county_url = _data_url("places_county")
        recipes.append(f"""The 10 tracts whose diabetes prevalence is furthest above the value of their county, joined to `health/places_county` on `county_geoid`:

```sql
SELECT t.geoid AS tract_geoid, t.diabetes_crudeprev AS tract_diabetes,
       c.diabetes_crudeprev AS county_diabetes,
       t.diabetes_crudeprev - c.diabetes_crudeprev AS gap_over_county
FROM read_parquet('{data_url}') t
JOIN read_parquet('{county_url}') c ON t.county_geoid = c.geoid
WHERE t.diabetes_crudeprev IS NOT NULL AND c.diabetes_crudeprev IS NOT NULL
ORDER BY gap_over_county DESC
LIMIT 10;
```""")
    return "\n\n".join(recipes)


def _write_agents_md(collection_id: str, facts: dict) -> None:
    cfg = GEOS[collection_id]
    words = GEO_TEXT[collection_id]
    key_rows = [
        f"| `geoid` | Joins to US Census TIGER/Line `{cfg['tiger_level']}` "
        f"GEOID at the pinned vintage ({tiger_lib.tiger_vintage()}). |"
    ]
    if collection_id == "places_tract":
        key_rows.append(
            "| `county_geoid` | Many-to-one: joins a tract to its row in "
            "`health/places_county`. |"
        )
    tile_section = ""
    if facts["tile_stats"]:
        stats = facts["tile_stats"]
        tile_section = f"""
## PMTiles size (measured)

z{stats['zmin']}-z{stats['zmax']}, max tile {stats['max_tile_bytes']:,} bytes,
z0 tile {stats['z0_bytes']:,} bytes. Command:

```
{stats['command']}
```
"""
    others = ", ".join(
        f"[`health/{c}`](../{c}/AGENTS.md)" for c in GEOS if c != collection_id
    )
    text = f"""# Agent guide: {cfg['title']}

One row per {words['one']}. The main table has no geometry column. The
[Health agent guide]({HEALTH_AGENTS}) holds what the four PLACES tables
share: the [measure ids]({HEALTH_AGENTS}#{MEASURE_IDS_ANCHOR}), the
[column suffixes]({HEALTH_AGENTS}#{SUFFIXES_ANCHOR}), the
[confidence-interval recipe]({HEALTH_AGENTS}#{INTERVALS_ANCHOR}), the
[NULL rule]({HEALTH_AGENTS}#{NULLS_ANCHOR}), the
[coordinate caution]({HEALTH_AGENTS}#{COORDINATES_ANCHOR}) and how the
tables are built.

Data: `{_data_url(collection_id)}`

## Keys

| Column | Use |
|---|---|
{chr(10).join(key_rows)}

## Source handling

{_source_handling(collection_id, facts)}

## Coordinates and CRS (measured)

{_crs_section(collection_id, facts)}

## Measured gaps

{_gaps_section(collection_id, facts)}

## Measured TIGER join

{_tiger_section(collection_id, facts)}
{tile_section}
## Recipes

{_recipes(collection_id, facts)}

## Related collections

- [us-census-tiger]({tiger_lib.tiger_base_url()}/catalog.json): the `{cfg['tiger_level']}` geometry of this collection's PMTiles.
- {others}: the same {RELEASE_LABEL} at the other three geographies.
"""
    (COLL_DIR[collection_id] / "AGENTS.md").write_text(
        re.sub(r"\n{3,}", "\n\n", text.strip()) + "\n"
    )


# --- README.md / AGENTS.md / catalog.json of the health sub-catalog ------
MODEL_TEXT = "Model-based estimate"
GENERATED_NOTE = (
    "<!-- Generated by tools/build_places.py (docs). Do not edit this file "
    "by hand. -->"
)
SUBCATALOG_DESCRIPTION = (
    "Mirrors the 2025 release of the Centers for Disease Control and "
    f"Prevention's [PLACES project]({PAGE_URL}): model-based estimates of "
    "40 chronic-disease, prevention, risk-behavior, disability, "
    "health-status and social-needs measures for small areas. PLACES "
    "publishes the same 40 measures at four geographies, so this "
    "sub-catalog carries four collections: `places_county`, "
    "`places_tract`, `places_place` and `places_zcta`. Each table joins to "
    "US Census TIGER/Line boundaries on `geoid`."
)


def _state_count_text(all_facts: dict) -> str:
    """Measured count of distinct state_abbr values, with its check."""
    with_state = {c: f for c, f in all_facts.items() if f["gaps"]["has_state"]}
    counts = {c: f["gaps"]["state_count"] for c, f in with_state.items()}
    names = _join_words([f"`{c}`" for c in counts])
    if len(set(counts.values())) == 1:
        measured = f"{names} each have rows for {next(iter(counts.values()))} `state_abbr` values"
    else:
        measured = "; ".join(f"`{c}` has rows for {n}" for c, n in counts.items())
    check = readme_lib.claim_check(
        "places-state-counts",
        "\nUNION ALL\n".join(
            f"SELECT '{c}' FROM (SELECT count(DISTINCT state_abbr) AS n FROM "
            f"read_parquet('{_data_url(c)}')) WHERE n != {n}"
            for c, n in counts.items()
        ) + ";",
    )
    no_state = [c for c, f in all_facts.items() if not f["gaps"]["has_state"]]
    tail = (
        f" {_join_words([f'`{c}`' for c in no_state])} has no state column."
        if no_state else ""
    )
    return f"Measured: {measured}.{tail}\n{check}"


def _write_subcatalog_readme(all_facts: dict) -> None:
    rows = "\n".join(
        stac_lib.catalog_table_row(SUB_CATALOG, cid) for cid in sorted(GEOS)
    )
    county_record = record_url("places_county")
    records = ", ".join(
        f"[{GEO_TEXT[c]['level']}]({record_url(c)})" for c in GEOS
    )
    measures_meta = all_facts["places_county"]["measures_meta"]
    years = sorted(set(data_years(measures_meta).values()))
    both = _join_words([f"`{c}`" for c, cfg in GEOS.items() if cfg["has_adjusted"]])
    crude = _join_words([f"`{c}`" for c, cfg in GEOS.items() if not cfg["has_adjusted"]])
    variants_text = (
        f"{both} have crude and age-adjusted prevalence, and their maps use "
        f"the age-adjusted value. {crude} have crude prevalence only."
    )
    if not all(measures_meta[m]["description"].startswith(MODEL_TEXT) for m in MEASURES):
        raise ValueError(f"a CDC definition does not start with {MODEL_TEXT!r}")
    text = f"""{GENERATED_NOTE}
# Health

Part of the [US Federal Data catalog](../README.md).

{readme_lib.GENERATED_NAV_START}
{readme_lib.nav_markdown(f"{SUB_CATALOG}/catalog.json")}
{readme_lib.GENERATED_NAV_END}

{SUBCATALOG_DESCRIPTION}

## Collections

Geometry and row count are measured from each collection's own
published data and `collection.json`, never hand-typed:

{stac_lib.GENERATED_TABLE_START}
{stac_lib.TABLE_HEADER}
{stac_lib.TABLE_SEPARATOR}
{rows}
{stac_lib.GENERATED_TABLE_END}

All four collections share the same {len(MEASURES)} measure ids and the same
`{RELEASE_LABEL}` vintage. `places_tract` carries its own county's GEOID
in `county_geoid`, so one join against `places_county` compares a tract
estimate against its county value; the `places_tract` AGENTS.md carries
the recipe. Each collection's main table has no geometry column.
`places_county` ships a GeoParquet copy joined to TIGER polygon geometry;
`places_tract`, `places_place` and `places_zcta` ship a `*_points.parquet`
asset instead (the headline measures on the source point) and get their
PMTiles and map styles from a TIGER polygon join done at build time, not
published as a separate polygon asset.

## What PLACES is

CDC's [county dataset record]({county_record}) states: "{COUNTY_RECORD_TEXT['sources']}"

The same record states: "{COUNTY_RECORD_TEXT['years']}"

County Health Rankings & Roadmaps describes PLACES as "{CHR_QUOTE}"
([Go beyond the snapshot]({CHR_URL})). See CDC's
[About PLACES]({CDC_PAGES['about']}) page for CDC's own description.

## Limits shared by all four collections

Each collection README lists the limits of its own table. These apply to
all four.

**Model-based estimates.** Each value is an estimate from CDC's model,
not a count from a survey of that area. Each CDC column description in the
[decode table](AGENTS.md#{MEASURE_IDS_ANCHOR}) starts with "{MODEL_TEXT}". See CDC's
[methodology]({CDC_PAGES['methodology']}) page for the model.

**Coverage.** CDC's county dataset record states: "{COUNTY_RECORD_TEXT['coverage']}"
{_state_count_text(all_facts)}
Some areas have no row, and some measures have no estimate in whole
states. Each collection README gives the measured numbers.

**One release.** This sub-catalog holds the {RELEASE_LABEL} and no earlier
release, so it supports no trend. Each CDC definition ends in its data
year ({_join_words(years)} in this release). Before you compare two
releases, see CDC's [methodology]({CDC_PAGES['methodology']}) and
[FAQ]({CDC_PAGES['faq']}) pages.

**Prevalence variants.** {variants_text} The two variants are not on the
same scale: do not compare a crude value with an age-adjusted value, in a
table or between two maps.

**Intervals.** Each of the four dataset records describes each `95ci`
column as an "{CI_COLUMN_TEXT}". CDC publishes the interval with the model-based
estimate. See CDC's [methodology]({CDC_PAGES['methodology']}) page for
how CDC computes it. A wider interval is a less certain estimate, not a
higher or a lower prevalence.

## License

Public domain (US government work). Each of the four data.cdc.gov dataset
records ({records}) gives the license name "{SOURCE_LICENSE_NAME}". See
[usa.gov on government works](https://www.usa.gov/government-copyright).

See the [catalog AGENTS.md](../AGENTS.md) for the conventions collections
here follow, and the
[repository](https://github.com/portolan-mirrors/us-federal-data) for
build status.
"""
    (stac_lib.CATALOG / SUB_CATALOG / "README.md").write_text(text)


def _measure_table(measures_meta: dict) -> str:
    lines = ["| measure_id | Category | CDC column description |", "|---|---|---|"]
    for category in CATEGORY_PAGES:
        for measure in MEASURES:
            if measures_meta[measure]["category"] != category:
                continue
            lines.append(
                f"| `{measure}` | {category} | {measures_meta[measure]['description']} |"
            )
    return "\n".join(lines)


def _write_subcatalog_agents(all_facts: dict) -> None:
    measures_meta = all_facts["places_county"]["measures_meta"]
    low = min(f["prevalence_range"][0] for f in all_facts.values())
    high = max(f["prevalence_range"][1] for f in all_facts.values())
    range_check = readme_lib.claim_check(
        "places-prevalence-range",
        "SELECT lo, hi FROM (SELECT min(lo) AS lo, max(hi) AS hi FROM (\n"
        + "\n  UNION ALL\n".join(
            "  SELECT min(least(*COLUMNS('_(crude|adj)prev$'))) AS lo, "
            "max(greatest(*COLUMNS('_(crude|adj)prev$'))) AS hi "
            f"FROM read_parquet('{_data_url(c)}')"
            for c in GEOS
        )
        + f"\n)) WHERE lo != {low} OR hi != {high};",
    )
    adjusted = _join_words([f"`{c}`" for c, cfg in GEOS.items() if cfg["has_adjusted"]])
    bullets = []
    for collection_id, cfg in GEOS.items():
        spatial = all_facts[collection_id]["spatial"]
        variant = "crude and age-adjusted" if cfg["has_adjusted"] else "crude prevalence only"
        extra = {
            "places_county": "",
            "places_tract": " Carries `county_geoid` for a join to `places_county`.",
            "places_place": " The source columns `isolation_*` are named `loneliness_*` here, as in the other three tables.",
            "places_zcta": " No state or county column.",
        }[collection_id]
        bullets.append(
            f"- [`{collection_id}`]({collection_id}/AGENTS.md): {variant}. "
            f"`{spatial['key']}` GeoParquet asset in {spatial['crs_label']}.{extra}"
        )
    categories = ", ".join(f"[{c}]({url})" for c, url in CATEGORY_PAGES.items())
    narrow = _join_words([f"`{m}`" for m in narrow_population_measures(measures_meta)])
    text = f"""{GENERATED_NOTE}
# AGENTS.md — Health

Guidance for AI agents working with this sub-catalog of [US Federal
Data](../AGENTS.md).

**Every claim here is either quoted from a source or measured from the
data.** A collection's own `AGENTS.md` carries its join keys, measured gaps,
CRS and tested queries. This file holds what the four collections share.

## What this sub-catalog holds

Model-based estimates of {len(MEASURES)} health measures from the CDC PLACES
project, {RELEASE_LABEL}, at four geographies. The
[README](README.md#{SHARED_LIMITS_ANCHOR}) has the limits that the four
tables share.

## Collections

{chr(10).join(bullets)}

Each main table has no geometry column. `places_county` ships a `joined`
GeoParquet asset on TIGER polygon geometry. `places_tract`,
`places_place` and `places_zcta` ship a `points` GeoParquet asset instead
(the GeoParquet reference that `rashid`'s PTL-AST-009 rule requires for a
PMTiles asset), and get their PMTiles and map styles from a TIGER polygon
join done at build time, not published as a separate polygon asset.

## Column suffixes

| Column | Type | Content |
|---|---|---|
| `<measure>_crudeprev` | number | Crude prevalence, in percent. |
| `<measure>_crude95ci` | text | Confidence interval of the crude prevalence, as `(low, high)`. |
| `<measure>_adjprev` | number | Age-adjusted prevalence, in percent. Only in {adjusted}. |
| `<measure>_adj95ci` | text | Confidence interval of the age-adjusted prevalence, as `(low, high)`. Only in {adjusted}. |

The unit is percent: CDC's [long-format county dataset]({LONG_FORMAT_URL})
gives the unit `%` for each value. Measured over the four tables, the
lowest prevalence value is {low:g} and the highest is {high:g}.
{range_check}

## Confidence intervals

A confidence-interval column is text. Parse it with a regular expression,
not a cast. Each value in the four tables has the `(low, high)` form.
{_interval_form_check()}

This query reads the width of the diabetes interval in `places_county`:

```sql
{_interval_recipe()}
```

## NULL values

A NULL is no estimate. The source has a blank cell there, and no
suppression code. Never `COALESCE` a measure column to 0. Each collection
guide has a "Measured gaps" table of the measures and states with no
estimate. For CDC's account of the gaps, see CDC's
[current release notes]({CDC_PAGES['release_notes']}) and
[health-related social needs definitions]({CATEGORY_PAGES['Health-Related Social Needs']}).

## Coordinates

Join the tables on `geoid`: a key join needs no CRS. `point_lon`,
`point_lat` and the geometry of each GeoParquet asset are in degrees, so
a distance or an area that you compute from them directly is in degrees,
not meters. Project the geometry first. Each collection guide has the
measured CRS of its asset.

## Measure ids

{len(MEASURES)} measures in {len(CATEGORY_PAGES)} categories. The description is CDC's column
description of `<measure>_crudeprev` in the
[county dataset record]({record_url('places_county')}), read at build
time. The category comes from CDC's measure-definition pages: {categories}.

The definitions of {narrow} name a group narrower than all adults, so
`total_population_18plus` is not the denominator of those measures.

{_measure_table(measures_meta)}

## How the four tables are built

`tools/build_places.py` downloads one CSV for each geography from the
Socrata dataset of that geography. It renames the id fields, casts each
prevalence column to a number, keeps each confidence-interval column as
text, splits the source `geolocation` point into `point_lon` and
`point_lat`, sorts the rows by `geoid` and writes one Parquet file. A
blank source cell becomes NULL. Each collection guide lists the steps
that apply to its source dataset only.

See the [root AGENTS.md](../AGENTS.md) for the catalog's conventions:
GEOID joins, the pinned TIGER vintage, and the NULL suppression rule.
"""
    (stac_lib.CATALOG / SUB_CATALOG / "AGENTS.md").write_text(text)


def _write_subcatalog_docs(all_facts: dict) -> None:
    """Write the README.md and AGENTS.md of the health sub-catalog, whole.

    Also keep the description in catalog.json equal to the README intro.
    Each number comes from `all_facts`, which collection_facts measures.
    """
    _write_subcatalog_readme(all_facts)
    _write_subcatalog_agents(all_facts)
    catalog_json = stac_lib.CATALOG / SUB_CATALOG / "catalog.json"
    doc = json.loads(catalog_json.read_text())
    if doc.get("description") != SUBCATALOG_DESCRIPTION:
        doc["description"] = SUBCATALOG_DESCRIPTION
        catalog_json.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")


def _write_collection_docs(collection_id: str) -> dict:
    """Write README.md and AGENTS.md of one collection from files on disk.

    build() and docs() both call this function, so the two paths write the
    same text. Return the measured facts.
    """
    facts = collection_facts(collection_id)
    readme_lib.write_readme(SUB_CATALOG, collection_id, _readme_body(collection_id, facts))
    _write_agents_md(collection_id, facts)
    return facts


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
    gaps = null_gaps(df)
    log(collection_id, f"NULL gap groups: {gaps['groups']}")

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
    asset_text = _asset_descriptions(collection_id)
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
            description=asset_text["joined"],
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
            description=asset_text["points"],
        )[1]

    spatial_asset_path = joined_path if collection_id == "places_county" else points_path
    extra_assets[_asset_key(collection_id)]["table:columns"] = _asset_columns(
        collection_id, asset_facts(collection_id, df),
        spatial_facts(collection_id, df), join_report["tiger_vintage"],
    )

    tiling = build_tiles_and_styles(collection_id, joined_path, joined_gdf, cfg["has_adjusted"])
    pmtiles_path = tiling["pmtiles_path"]

    style_specs = _style_asset_specs(collection_id)
    default_spec = next(s for s in style_specs if s["default"])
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
        description=_description(collection_id, row_count, gaps),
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
        data_description=asset_text["data"],
        pmtiles_path=pmtiles_path,
        pmtiles_title=f"{cfg['title']}, headline measures, PMTiles (layer: {collection_id})",
        pmtiles_description=asset_text["pmtiles"],
        thumbnail_description=(
            "Diabetes prevalence in the default style's colors, one point for each place."
            if collection_id == "places_place"
            else "Choropleth of diabetes prevalence, the default style."
        ),
        styles=style_specs,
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

    # The docs read collection.json and the data files that are now on disk.
    _write_collection_docs(collection_id)
    log(collection_id, "build complete")


# --- docs-only -----------------------------------------------------------
def _refreshed_links(links: list, meta: dict) -> list:
    """`links` with the `via` link and each `related` link read again
    from metadata.yaml.

    lib.stac.write_collection writes `via` from `source_page`, and each
    `related` link from `links` and `source_links`. All other links stay
    as they are and keep their order. The authored links go before the
    `pmtiles` link and the source links go last, the order that the
    committed files have.
    """
    authored = [dict(link) for link in meta.get("links", [])]
    _, source_links = stac_lib.source_asset_links(meta)
    out = []
    placed = False
    for link in links:
        rel = link.get("rel")
        if rel == "related":
            continue
        if rel == "via":
            link = {
                **link, "href": meta["source_page"],
                "title": f"{meta['source_name']} (original source)",
            }
        if rel == "pmtiles":
            out.extend(authored)
            placed = True
        out.append(link)
    if not placed:
        out.extend(authored)
    return out + source_links


def _refresh_collection_json(collection_id: str) -> None:
    """Write the generated text fields of collection.json again.

    The fields are the description, `table:columns`, the asset
    descriptions, the style assets and the `via` and `related` links. The
    function reads no network and changes no data field. A style
    description lives in the style file too, so a new description changes
    the size and the checksum of that style asset.
    """
    import duckdb

    coll_dir = COLL_DIR[collection_id]
    path = coll_dir / "collection.json"
    coll = json.loads(path.read_text())
    final_path = coll_dir / f"{collection_id}.parquet"
    con = duckdb.connect()
    df = con.execute(f"SELECT * FROM read_parquet('{final_path.as_posix()}')").df()
    con.close()
    gaps = null_gaps(df)

    coll["description"] = _description(collection_id, coll["table:row_count"], gaps)
    coll["table:columns"] = _table_columns(collection_id, coll["places:measures"])
    for key, text in _asset_descriptions(collection_id).items():
        if key in coll["assets"]:
            coll["assets"][key]["description"] = text
    coll["assets"][_asset_key(collection_id)]["table:columns"] = _asset_columns(
        collection_id, asset_facts(collection_id, df),
        spatial_facts(collection_id, df), coll["places:tiger_join"]["tiger_vintage"],
    )
    for spec in _style_asset_specs(collection_id):
        coll["assets"]["style-" + Path(spec["file"]).stem] = styles_lib.style_asset(
            coll_dir, spec["file"], spec["title"], spec["default"],
            spec["description"],
        )
    coll["links"] = _refreshed_links(
        coll["links"], meta_lib.load_metadata(SUB_CATALOG, collection_id),
    )
    path.write_text(json.dumps(coll, indent=2, ensure_ascii=False) + "\n")


def docs() -> None:
    """Write all generated docs again, with no data rebuild.

    For each collection: the generated text fields of collection.json, then
    README.md and AGENTS.md. Then the README.md, AGENTS.md and catalog.json
    description of the health sub-catalog. The function reads the local
    data files and the local TIGER cache, and no CDC endpoint.

    Run: python3 tools/build_places.py --docs-only
    """
    all_facts = {}
    for collection_id in GEOS:
        if not (COLL_DIR[collection_id] / "collection.json").is_file():
            log(collection_id, "not built yet; skipping docs-only")
            continue
        _refresh_collection_json(collection_id)
        all_facts[collection_id] = _write_collection_docs(collection_id)
        log(collection_id, "collection.json text, README.md and AGENTS.md regenerated (docs-only)")
    if len(all_facts) == len(GEOS):
        _write_subcatalog_docs(all_facts)
        log("places", "health README.md, AGENTS.md and catalog.json description regenerated")


# --- build -----------------------------------------------------------------
def build() -> None:
    log("places", f"building all four PLACES collections ({RELEASE_LABEL})")
    verify_source_text()
    measures_meta = build_measures_meta()
    for collection_id in GEOS:
        _build_one(collection_id, measures_meta)

    touched = stac_lib.regenerate_links()
    log("places", f"regenerated child links in {len(touched)} catalog.json file(s)")
    _write_subcatalog_docs({c: collection_facts(c) for c in GEOS})
    docs_touched = stac_lib.regenerate_catalog_docs()
    log("places", f"regenerated collections tables in {len(docs_touched)} README.md file(s)")
    log("places", "build complete: 4 collections (county, tract, place, zcta)")


if __name__ == "__main__":
    import sys

    if "--docs-only" in sys.argv:
        docs()
    else:
        build()
