#!/usr/bin/env python3
"""Builder for hazards/fema_disaster_declarations.

FEMA publishes OpenFEMA Disaster Declarations Summaries v2 as a keyless
REST API (https://www.fema.gov/openfema-data-page/disaster-declarations-summaries-v2)
that also offers a full-file download in CSV, JSON or Parquet, refreshed
roughly every 20 minutes. This builder uses the full-file Parquet download
(https://www.fema.gov/api/open/v2/DisasterDeclarationsSummaries.parquet),
never the paged API, per the issue's own guidance ("The full dataset is
small... prefer the full-file... download").

Two assets ship, per portolan-sdi/portolan-data#94:

(a) ``fema_disaster_declarations.parquet`` -- the declarations table
    essentially as FEMA publishes it (snake_case column names, two
    derived columns: ``county_geoid`` and ``area_scope``), full history
    since 1953.
(b) ``fema_disaster_declarations_county_rollup.parquet`` -- a DERIVED
    county rollup keyed on ``county_geoid``, TIGER geometry pre-joined
    (the catalog's "middle path" joined copy, same pattern as
    economy/bea_regional_accounts' county-joined asset): declarations
    per county since 2000, a last-12-months count, years since the last
    declaration, the most frequent incident type, and hurricane/flood
    counts -- each measured both including and excluding the 2020
    biological (COVID-19) declarations, because COVID-19 was declared in
    nearly every county at once and would otherwise swamp every other
    hazard signal (the issue's own point).

Research facts recorded here, each with its source (attested/cited/derived
per the bootstrap discipline):

- **Attested** (OpenFEMA's own "Fields" table on the dataset page
  https://www.fema.gov/openfema-data-page/disaster-declarations-summaries-v2,
  read at build time): ``fipsCountyCode``'s own description reads, in
  full, "FIPS three-digit numeric code used to identify counties and
  county equivalents in the United States, the District of Columbia, US
  territories, outlying areas of the US and freely associated states.
  Please note that Indian Reservations are not counties and thus will
  not have a FIPS county code, please utilize the placeCode field
  instead. If the designation is made for the entire state, this value
  will be 000 as multiple (all) counties cannot be entered." Measured in
  this release: the published description undersells the overload.
  ``fipsCountyCode='000'``
  covers *two* structurally different things -- a true statewide
  declaration (``designatedArea='Statewide'``, ``placeCode='0'``) and a
  specific tribal/village designated area that simply has no standard
  county FIPS (a nonzero ``placeCode``, a named area like an Oklahoma
  Tribal Statistical Area or an Alaska Native Village). This builder
  tells the two apart by ``designatedArea == 'Statewide'``, not by the
  ``tribalRequest`` flag: that flag means something narrower (a request
  submitted directly to the President by a Tribal Nation, independent of
  a state) and most tribal-area rows do not carry it.
- **Attested** (the issue itself, and measured): a disaster's county-level
  rows can repeat the same FIPS code under a different ``designatedArea``
  -- New England towns under Maine's Somerset County being the largest
  single case measured in this release, but not the only one (a handful
  of independent-city-style duplicates elsewhere too). This builder
  deduplicates by (``disasterNumber``, resolved county geoid) before
  counting, exactly as the issue asks.
- **Derived** (measured, this release): a handful of Alaska
  ``fipsCountyCode`` values are retired census-area codes that FEMA
  keeps using indefinitely for a Regional Educational Attendance Area or
  city school district keyed to the old boundary, not just for
  historical rows before a cutover date (unlike BEA's Connecticut/
  Wisconsin quirks, which *are* a clean before/after split). Resolved
  where the name identifies a single current TIGER county-equivalent
  unambiguously (an RETIRED_AREA_CROSSWALK entry below); left unmatched,
  counted, and documented where it does not (an REAA whose service area
  spans more than one current county-equivalent).
- **Cited** (https://www.bls.gov/cew/classifications/areas/new-2024-connecticut-counties.htm,
  the Bureau of Labor Statistics' own technical note on the same
  Connecticut switch BEA's AGENTS.md documents -- OMB approved the move
  from 8 legacy counties to 9 planning regions in 2022, effective in
  published data starting with 2024): "There is no direct
  mapping between the old and new counties." Unlike BEA (whose own
  Connecticut codes are complementary in time -- legacy counties stop,
  planning regions start), FEMA keeps using the 8 legacy county codes
  indefinitely (measured: as late as this release's own most recent
  Connecticut row), and there is no town-level reassignment this builder
  can resolve them through. Those rows are kept, counted, and left
  unmatched against TIGER -- never forced onto an invented crosswalk.
- **Cited** (https://www.fema.gov/about/openfema/terms-conditions, Citing
  Data section): the exact citation and no-endorsement wording, copied
  verbatim into metadata.yaml's ``license_note``/``citation``.

Probe type in tools/sources.yaml is "row-count" (weekly cadence); this
builder's probe() compares the live API's own inline row count against
``fema:row_count`` last stamped into collection.json.
"""
from __future__ import annotations

import datetime as dt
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
from lib.fedcommon import STAGING, log, now_iso

SUB_CATALOG = "hazards"
COLLECTION_ID = "fema_disaster_declarations"
API_BASE = "https://www.fema.gov/api/open/v2/DisasterDeclarationsSummaries"
PARQUET_URL = f"{API_BASE}.parquet"
COUNT_URL = f"{API_BASE}?%24top=1&%24inlinecount=allpages&%24select=disasterNumber"
USER_AGENT = (
    "portolan-mirrors-us-federal-data "
    "(+https://github.com/portolan-mirrors/us-federal-data)"
)

STAGE = STAGING / "openfema"
COLL_DIR = stac_lib.CATALOG / SUB_CATALOG / COLLECTION_ID

COLUMN_RENAME = {
    "id": "id",
    "disasterNumber": "disaster_number",
    "state": "state",
    "femaDeclarationString": "fema_declaration_string",
    "declarationType": "declaration_type",
    "declarationDate": "declaration_date",
    "fyDeclared": "fy_declared",
    "incidentType": "incident_type",
    "declarationTitle": "declaration_title",
    "ihProgramDeclared": "ih_program_declared",
    "iaProgramDeclared": "ia_program_declared",
    "paProgramDeclared": "pa_program_declared",
    "hmProgramDeclared": "hm_program_declared",
    "incidentBeginDate": "incident_begin_date",
    "incidentEndDate": "incident_end_date",
    "disasterCloseoutDate": "disaster_closeout_date",
    "tribalRequest": "tribal_request",
    "fipsStateCode": "fips_state_code",
    "fipsCountyCode": "fips_county_code",
    "placeCode": "place_code",
    "designatedArea": "designated_area",
    "declarationRequestNumber": "declaration_request_number",
    "declarationRequestDate": "declaration_request_date",
    "lastIAFilingDate": "last_ia_filing_date",
    "incidentId": "incident_id",
    "region": "region",
    "designatedIncidentTypes": "designated_incident_types",
    "lastRefresh": "last_refresh",
    "hash": "hash",
}
RAW_COLUMN_ORDER = [
    "id", "disaster_number", "fema_declaration_string", "declaration_type",
    "state", "fips_state_code", "fips_county_code", "place_code",
    "designated_area", "county_geoid", "area_scope", "declaration_date",
    "fy_declared", "incident_type", "declaration_title", "tribal_request",
    "ih_program_declared", "ia_program_declared", "pa_program_declared",
    "hm_program_declared", "incident_begin_date", "incident_end_date",
    "disaster_closeout_date", "declaration_request_number",
    "declaration_request_date", "last_ia_filing_date", "incident_id",
    "region", "designated_incident_types", "last_refresh", "hash",
]

HURRICANE = "Hurricane"
FLOOD = "Flood"
BIOLOGICAL = "Biological"

# Alaska retired-code resolutions, measured against this release's own
# (fips_state_code, fips_county_code, designated_area) combinations -- see
# this module's docstring. Only a name that identifies one current TIGER
# county-equivalent unambiguously gets a target; every other combination
# observed for these four retired codes ships in the crosswalk asset with
# a NULL target and a reason, never a guess. Connecticut's 8 legacy county
# codes carry no resolution at all (see CROSSWALK_ROWS below): BLS's own
# technical note on the 2024 switch states "there is no direct mapping
# between the old and new counties."
CROSSWALK_ROWS = [
    # (fips_state_code, fips_county_code, designated_area_or_None, quirk,
    #  tiger_geoid_or_None, tiger_name_or_None, note)
    ("09", "001", None, "ct_legacy_county", None, None,
     "Connecticut's 8 legacy counties; no resolution exists (see note)."),
    ("09", "003", None, "ct_legacy_county", None, None, "See 09001."),
    ("09", "005", None, "ct_legacy_county", None, None, "See 09001."),
    ("09", "007", None, "ct_legacy_county", None, None, "See 09001."),
    ("09", "009", None, "ct_legacy_county", None, None, "See 09001."),
    ("09", "011", None, "ct_legacy_county", None, None, "See 09001."),
    ("09", "013", None, "ct_legacy_county", None, None, "See 09001."),
    ("09", "015", None, "ct_legacy_county", None, None, "See 09001."),
    ("02", "201", "Prince of Wales-Outer Ketchikan (Census Area)",
     "ak_retired_code", "02198", "Prince of Wales-Hyder Census Area",
     "Renamed/reorganized 2008 (Wikipedia: List of boroughs and census "
     "areas in Alaska); FEMA still uses the retired code for this name."),
    ("02", "201", "Annette Island Regional Educational Attendance Area",
     "ak_retired_code", None, None,
     "REAA serving the Annette Island Reserve; no single current "
     "county-equivalent identified with confidence, left unmatched."),
    ("02", "201", "Southeast Islands Regional Educational Attendance Ar",
     "ak_retired_code", None, None,
     "REAA spanning multiple modern census areas; left unmatched."),
    ("02", "261", "Valdez City School District", "ak_retired_code",
     "02063", "Chugach Census Area",
     "Valdez is within Chugach Census Area after the 2019 Valdez-Cordova "
     "split (Wikipedia)."),
    ("02", "261", "Chugach Regional Educational Attendance Area",
     "ak_retired_code", "02063", "Chugach Census Area",
     "REAA name matches the current census area directly."),
    ("02", "261", "Valdez-Cordova (Census Area)", "ak_retired_code", None,
     None,
     "Pre-2019 name split into Chugach (02063) and Copper River (02066); "
     "this row's own name does not say which, left unmatched."),
    ("02", "270", "Wade Hampton (Census Area)", "ak_retired_code", "02158",
     "Kusilvak Census Area",
     "Renamed 2015, same boundary (Wikipedia); FEMA still uses the "
     "retired name/code for some rows."),
    ("02", "270", "Kashunamiut Regional Educational Attendance Area",
     "ak_retired_code", "02158", "Kusilvak Census Area",
     "Serves Chevak, within Kusilvak Census Area."),
    ("02", "270", "St. Marys City School District", "ak_retired_code",
     "02158", "Kusilvak Census Area",
     "St. Marys, AK is within Kusilvak Census Area."),
    ("02", "280", "Wrangell City School District", "ak_retired_code",
     "02275", "Wrangell City and Borough",
     "Name identifies Wrangell directly."),
    ("02", "280", "Wrangell-Petersburg (Census Area)", "ak_retired_code",
     None, None,
     "Pre-2008/2013 name split into Wrangell (02275) and Petersburg "
     "(02195); this row's own name does not say which, left unmatched."),
    ("02", "280", "Chatham Regional Educational Attendance Area",
     "ak_retired_code", None, None,
     "REAA spanning several modern boroughs/census areas; left "
     "unmatched."),
]
RESOLUTIONS = {
    (r[0], r[1], r[2]): r[4] for r in CROSSWALK_ROWS if r[4] is not None
}

# Sequential orange-to-red "hazard" ramp, pale to intense, this collection's
# own hue family -- distinct from every sibling GEOID-table collection's
# ramp (BEA: blue/green, QCEW: pink-purple, EIA-860M: warm energy colors).
HAZARD_SEQUENTIAL = [
    "#fff3e0", "#ffd8a8", "#ffab66", "#f57c20", "#c2410c", "#7f1d1d",
]
# Conventional hazard colors for the categorical "most frequent incident
# type" style -- a categorical legend needs genuinely distinguishable
# hues, which a single hue family cannot give 8+ categories; this stays
# the one style in this collection that is not orange/red.
INCIDENT_COLORS = {
    "Severe Storm": "#6b7280", "Hurricane": "#7c3aed", "Flood": "#2563eb",
    "Biological": "#059669", "Fire": "#ea580c", "Snowstorm": "#93c5fd",
    "Severe Ice Storm": "#38bdf8", "Tornado": "#0d9488",
    "Winter Storm": "#60a5fa", "Drought": "#ca8a04",
    "Typhoon": "#be185d", "Tropical Storm": "#c4b5fd",
    "Earthquake": "#78350f", "Coastal Storm": "#0891b2",
    "Mud/Landslide": "#92400e",
}
INCIDENT_FALLBACK = "#9aa0a6"


def tiger_catalog_url() -> str:
    return tiger_lib.tiger_base_url().rstrip("/") + "/catalog.json"


# --- Fetching ---------------------------------------------------------
def _fetch(url: str) -> bytes:
    req = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(req, timeout=180) as resp:  # noqa: S310 - fixed https FEMA URL
        return resp.read()


def live_row_count() -> int:
    """The live OpenFEMA API's own inline row count, via its $inlinecount
    metadata (one tiny request, no paging)."""
    payload = json.loads(_fetch(COUNT_URL).decode("utf-8"))
    return int(payload["metadata"]["count"])


def download() -> Path:
    STAGE.mkdir(parents=True, exist_ok=True)
    dest = STAGE / "DisasterDeclarationsSummaries.parquet"
    part = dest.with_suffix(dest.suffix + ".part")
    part.write_bytes(_fetch(PARQUET_URL))
    part.rename(dest)
    return dest


# --- probe / build ----------------------------------------------------
def probe() -> bool:
    """True when the live OpenFEMA row count differs from the last
    published ``fema:row_count``."""
    live = live_row_count()
    coll_path = COLL_DIR / "collection.json"
    recorded = None
    if coll_path.is_file():
        recorded = json.loads(coll_path.read_text()).get("fema:row_count")
    due = recorded is None or live != recorded
    log(COLLECTION_ID, f"live OpenFEMA row count {live}; recorded "
        f"{recorded}; due={due}")
    return due


def _derive_scope(df: pd.DataFrame) -> pd.DataFrame:
    is_statewide = (df["fips_county_code"] == "000") & (
        df["designated_area"] == "Statewide"
    )
    is_tribal = (df["fips_county_code"] == "000") & ~is_statewide
    df["area_scope"] = "county"
    df.loc[is_statewide, "area_scope"] = "statewide"
    df.loc[is_tribal, "area_scope"] = "tribal"
    df["county_geoid"] = df["fips_state_code"] + df["fips_county_code"]
    df.loc[df["area_scope"] != "county", "county_geoid"] = None
    return df


def load_raw(parquet_path: Path) -> pd.DataFrame:
    df = pd.read_parquet(parquet_path)
    df = df.rename(columns=COLUMN_RENAME)
    df = _derive_scope(df)
    return df[RAW_COLUMN_ORDER]


def _measure(df: pd.DataFrame) -> dict:
    n_disasters = df["disaster_number"].nunique()
    multi_type = (
        df.groupby("disaster_number")["incident_type"].nunique() > 1
    ).sum()
    multi_date = (
        df.groupby("disaster_number")["declaration_date"].nunique() > 1
    ).sum()
    if multi_type or multi_date:
        raise SystemExit(
            f"assumption broken: {multi_type} disaster(s) carry >1 "
            f"incident_type, {multi_date} carry >1 declaration_date; "
            "the rollup's per-disaster dimension table needs a rethink"
        )

    by_scope = df["area_scope"].value_counts().to_dict()
    by_decl_type = df["declaration_type"].value_counts().sort_index().to_dict()
    by_incident = df["incident_type"].value_counts().to_dict()
    by_incident_disasters = (
        df.groupby("incident_type")["disaster_number"].nunique().to_dict()
    )

    non000 = df[df["fips_county_code"] != "000"]
    dup_groups = non000.groupby(
        ["disaster_number", "fips_state_code", "fips_county_code"]
    ).size()
    dup_groups = dup_groups[dup_groups > 1]
    ne_extra_rows = int((dup_groups - 1).sum())
    ne_group_count = int(len(dup_groups))

    tribal = df[df["area_scope"] == "tribal"]
    n_tribal_request_true = int(df["tribal_request"].sum())
    n_tribal_request_true_in_tribal_scope = int(tribal["tribal_request"].sum())
    statewide = df[df["area_scope"] == "statewide"]
    ct_legacy = df[
        (df["fips_state_code"] == "09") & (df["area_scope"] == "county")
    ]
    compact_nations = df[df["state"].isin(["FM", "MH", "PW"])]

    expected_place_code = "99" + df["fips_county_code"]
    place_code_matches_formula = (
        (df["place_code"] == expected_place_code) | (df["place_code"] == "0")
    )
    place_code_exceptions = df[~place_code_matches_formula]
    n_place_code_exceptions = int(len(place_code_exceptions))
    n_tribal_distinct_place_codes = int(tribal["place_code"].nunique())

    return {
        "row_count": len(df),
        "n_disasters": n_disasters,
        "date_min": df["declaration_date"].min(),
        "date_max": df["declaration_date"].max(),
        "by_scope": by_scope,
        "by_declaration_type": by_decl_type,
        "by_incident_type": by_incident,
        "by_incident_type_disasters": by_incident_disasters,
        "ne_group_count": ne_group_count,
        "ne_extra_rows": ne_extra_rows,
        "n_tribal_rows": len(tribal),
        "n_tribal_disasters": tribal["disaster_number"].nunique(),
        "n_tribal_request_true": n_tribal_request_true,
        "n_tribal_request_true_in_tribal_scope": n_tribal_request_true_in_tribal_scope,
        "n_statewide_rows": len(statewide),
        "n_statewide_disasters": statewide["disaster_number"].nunique(),
        "n_ct_legacy_rows": len(ct_legacy),
        "n_ct_legacy_disasters": ct_legacy["disaster_number"].nunique(),
        "n_compact_nation_rows": len(compact_nations),
        "n_place_code_exceptions": n_place_code_exceptions,
        "n_tribal_distinct_place_codes": n_tribal_distinct_place_codes,
        "last_refresh_max": df["last_refresh"].max(),
    }


def _tiger_county_list() -> pd.DataFrame:
    """Every TIGER/Line county-equivalent GEOID with its 2-digit STATEFP,
    for fanning a statewide declaration out to every county in that
    state. Reads only the two needed columns over HTTPS (no geometry
    download)."""
    import duckdb

    url = tiger_lib.level_assets("county")["data"]
    con = duckdb.connect()
    con.execute("INSTALL httpfs; LOAD httpfs;")
    out = con.execute(
        f"SELECT GEOID AS candidate_geoid, STATEFP AS fips_state_code "
        f"FROM read_parquet('{url}')"
    ).fetchdf()
    con.close()
    return out


def _build_rollup(df: pd.DataFrame, as_of: dt.date) -> tuple[pd.DataFrame, dict]:
    """The county rollup: deduplicated by (disaster_number, resolved
    county geoid), statewide declarations fanned out to every county in
    that state, tribal-area rows excluded. Returns (rollup_df, measured).
    """
    import duckdb

    county_rows = df[df["area_scope"] == "county"][
        ["disaster_number", "county_geoid", "fips_state_code",
         "fips_county_code", "designated_area"]
    ].copy()
    county_rows["candidate_geoid"] = [
        RESOLUTIONS.get((s, c, a), county_geoid)
        for s, c, a, county_geoid in zip(
            county_rows["fips_state_code"], county_rows["fips_county_code"],
            county_rows["designated_area"], county_rows["county_geoid"],
        )
    ]
    n_ak_resolved = int(
        (county_rows["candidate_geoid"] != county_rows["county_geoid"]).sum()
    )

    statewide = df[df["area_scope"] == "statewide"][
        ["disaster_number", "fips_state_code"]
    ].copy()
    tiger_counties = _tiger_county_list()
    fanout = statewide.merge(tiger_counties, on="fips_state_code", how="inner")
    n_statewide_fanout_rows = len(fanout)

    exploded = pd.concat(
        [county_rows[["disaster_number", "candidate_geoid"]],
         fanout[["disaster_number", "candidate_geoid"]]],
        ignore_index=True,
    )
    before_dedup = len(exploded)
    exploded = exploded.drop_duplicates()
    after_dedup = len(exploded)

    dim = df.drop_duplicates(subset=["disaster_number"])[
        ["disaster_number", "incident_type", "declaration_date"]
    ].copy()
    dim["is_biological"] = dim["incident_type"] == BIOLOGICAL

    exploded = exploded.merge(dim, on="disaster_number", how="left")

    con = duckdb.connect()
    con.register("e", exploded)
    agg = con.execute(f"""
        SELECT
          candidate_geoid AS county_geoid,
          count(DISTINCT disaster_number) AS declarations_total,
          count(DISTINCT disaster_number) FILTER (WHERE NOT is_biological)
            AS declarations_total_excl_biological,
          count(DISTINCT disaster_number)
            FILTER (WHERE declaration_date >= DATE '2000-01-01')
            AS declarations_since_2000,
          count(DISTINCT disaster_number)
            FILTER (WHERE declaration_date >= DATE '2000-01-01'
                    AND NOT is_biological)
            AS declarations_since_2000_excl_biological,
          count(DISTINCT disaster_number)
            FILTER (WHERE declaration_date >= DATE '{as_of.isoformat()}' - INTERVAL 365 DAY)
            AS declarations_last_12mo,
          count(DISTINCT disaster_number)
            FILTER (WHERE declaration_date >= DATE '{as_of.isoformat()}' - INTERVAL 365 DAY
                    AND NOT is_biological)
            AS declarations_last_12mo_excl_biological,
          max(declaration_date) AS last_declaration_date,
          max(declaration_date) FILTER (WHERE NOT is_biological)
            AS last_declaration_date_excl_biological,
          count(DISTINCT disaster_number) FILTER (WHERE incident_type = 'Hurricane')
            AS hurricanes_count,
          count(DISTINCT disaster_number) FILTER (WHERE incident_type = 'Flood')
            AS floods_count
        FROM e
        GROUP BY 1
    """).fetchdf()

    def _top_type(exclude_biological: bool) -> pd.DataFrame:
        clause = "WHERE NOT is_biological" if exclude_biological else ""
        return con.execute(f"""
            WITH counts AS (
              SELECT candidate_geoid AS county_geoid, incident_type,
                     count(DISTINCT disaster_number) AS n
              FROM e {clause}
              GROUP BY 1, 2
            ),
            ranked AS (
              SELECT county_geoid, incident_type,
                     row_number() OVER (
                       PARTITION BY county_geoid ORDER BY n DESC, incident_type
                     ) AS rn
              FROM counts
            )
            SELECT county_geoid, incident_type FROM ranked WHERE rn = 1
        """).fetchdf()

    top_all = _top_type(False).rename(
        columns={"incident_type": "most_frequent_incident_type"}
    )
    top_nb = _top_type(True).rename(
        columns={"incident_type": "most_frequent_incident_type_excl_biological"}
    )
    con.close()

    rollup = agg.merge(top_all, on="county_geoid", how="left")
    rollup = rollup.merge(top_nb, on="county_geoid", how="left")

    def _years(col: str) -> pd.Series:
        last = pd.to_datetime(rollup[col])
        return ((pd.Timestamp(as_of) - last).dt.days / 365.25).round(2)

    rollup["years_since_last_declaration"] = _years("last_declaration_date")
    rollup["years_since_last_declaration_excl_biological"] = _years(
        "last_declaration_date_excl_biological"
    )

    rollup = rollup[[
        "county_geoid", "declarations_total", "declarations_total_excl_biological",
        "declarations_since_2000", "declarations_since_2000_excl_biological",
        "declarations_last_12mo", "declarations_last_12mo_excl_biological",
        "last_declaration_date", "last_declaration_date_excl_biological",
        "years_since_last_declaration", "years_since_last_declaration_excl_biological",
        "most_frequent_incident_type", "most_frequent_incident_type_excl_biological",
        "hurricanes_count", "floods_count",
    ]]

    measured = {
        "n_ak_resolved_rows": n_ak_resolved,
        "n_statewide_fanout_rows": n_statewide_fanout_rows,
        "n_exploded_before_dedup": before_dedup,
        "n_exploded_after_dedup": after_dedup,
        "n_dedup_removed": before_dedup - after_dedup,
        "n_rollup_counties": len(rollup),
    }
    return rollup, measured


def _measured_breaks(rollup: pd.DataFrame) -> dict:
    qs = [0.10, 0.30, 0.50, 0.70, 0.90]

    def seq_edges(col: str, colors: list) -> tuple[list, list]:
        """Measured quantile breaks for a MapLibre ``step`` expression.
        Quantiles can collapse to the same value when a column is mostly
        zeros (e.g. a 12-month count); MapLibre's ``step`` requires
        strictly ascending stops, so a collapsed quantile is dropped here
        along with the color bucket it would have introduced, rather than
        shipped as a duplicate (invalid) stop."""
        vals = rollup[col].dropna()
        raw_breaks = [round(float(vals.quantile(q)), 2) for q in qs]
        breaks: list = []
        kept_colors = [colors[0]]
        for i, b in enumerate(raw_breaks):
            if breaks and b <= breaks[-1]:
                continue
            breaks.append(b)
            kept_colors.append(colors[i + 1])
        edges = [(None, kept_colors[0])] + list(zip(breaks, kept_colors[1:]))
        return edges, breaks

    since2000_nb_edges, since2000_nb_breaks = seq_edges(
        "declarations_since_2000_excl_biological", HAZARD_SEQUENTIAL
    )
    since2000_all_edges, since2000_all_breaks = seq_edges(
        "declarations_since_2000", HAZARD_SEQUENTIAL
    )
    last12mo_edges, last12mo_breaks = seq_edges(
        "declarations_last_12mo_excl_biological", HAZARD_SEQUENTIAL
    )
    hurricanes_edges, hurricanes_breaks = seq_edges(
        "hurricanes_count", HAZARD_SEQUENTIAL
    )
    # Years-since: low (recent) = hottest color, high (long ago) = palest,
    # so the hottest-colored counties are the ones hit most recently.
    years_colors_recent_first = list(reversed(HAZARD_SEQUENTIAL))
    years_edges, years_breaks = seq_edges(
        "years_since_last_declaration_excl_biological", years_colors_recent_first
    )

    occurring_incident_types = sorted(
        rollup["most_frequent_incident_type_excl_biological"].dropna().unique().tolist()
    )

    delta = rollup["declarations_since_2000"] - rollup["declarations_since_2000_excl_biological"]
    delta_counts = delta.value_counts()
    covid_delta_mode = int(delta_counts.idxmax())
    covid_delta_mode_count = int(delta_counts.max())
    covid_delta_total = int(len(delta))
    covid_delta_mean = round(float(delta.mean()), 2)

    log(COLLECTION_ID,
        f"measured breaks: since2000_excl_bio={since2000_nb_breaks} "
        f"since2000_incl_bio={since2000_all_breaks} "
        f"last12mo_excl_bio={last12mo_breaks} hurricanes={hurricanes_breaks} "
        f"years_since_excl_bio={years_breaks}")
    log(COLLECTION_ID,
        f"measured COVID-19 delta: mode={covid_delta_mode} "
        f"({covid_delta_mode_count}/{covid_delta_total} counties), "
        f"mean={covid_delta_mean}; occurring incident types "
        f"(excl-biological) = {occurring_incident_types}")

    return {
        "since2000_nb_edges": since2000_nb_edges,
        "since2000_all_edges": since2000_all_edges,
        "last12mo_edges": last12mo_edges,
        "hurricanes_edges": hurricanes_edges,
        "years_edges": years_edges,
        "occurring_incident_types": occurring_incident_types,
        "covid_delta_mode": covid_delta_mode,
        "covid_delta_mode_count": covid_delta_mode_count,
        "covid_delta_total": covid_delta_total,
        "covid_delta_mean": covid_delta_mean,
    }


def _style_docs(pmtiles_name: str, breaks: dict) -> dict:
    step = styles_lib.step
    fill, circle = styles_lib.fill_layer, styles_lib.circle_layer
    source_id = "counties"
    layer = "counties"
    portolan_collection = f"{SUB_CATALOG}/{COLLECTION_ID}"
    attribution = "Federal Emergency Management Agency (public domain)"

    def doc(name: str, color) -> dict:
        return styles_lib.style_doc(
            pmtiles_name, name, [
                fill(layer, source_id, layer, color=color),
                circle(layer + "-pt", source_id, layer, color=color, radius=3, collapsed=True),
            ], attribution, source_id=source_id,
            portolan_collection=portolan_collection,
        )

    def style(name: str, field: str, edges: list) -> dict:
        color = step(field, edges[0][1], edges[1:])
        return doc(name, color)

    since2000_nb = style(
        "Declarations since 2000 (excluding COVID-19)",
        "declarations_since_2000_excl_biological", breaks["since2000_nb_edges"],
    )
    since2000_all = style(
        "Declarations since 2000 (including COVID-19)",
        "declarations_since_2000", breaks["since2000_all_edges"],
    )
    last12mo = style(
        "Declared in the last 12 months (excluding COVID-19)",
        "declarations_last_12mo_excl_biological", breaks["last12mo_edges"],
    )
    hurricanes = style(
        "Hurricane declarations", "hurricanes_count", breaks["hurricanes_edges"],
    )
    years_since = style(
        "Years since last declaration (excluding COVID-19)",
        "years_since_last_declaration_excl_biological", breaks["years_edges"],
    )

    occurring = set(breaks["occurring_incident_types"])
    incident_pairs = [
        (k, v) for k, v in INCIDENT_COLORS.items() if k in occurring
    ]
    incident_color = styles_lib.match(
        "most_frequent_incident_type_excl_biological", incident_pairs,
        fallback=INCIDENT_FALLBACK,
    )
    most_frequent = styles_lib.style_doc(
        pmtiles_name, "Most frequent hazard (excluding COVID-19)", [
            fill(layer, source_id, layer, color=incident_color),
            circle(layer + "-pt", source_id, layer, color=incident_color, radius=3, collapsed=True),
        ], attribution, source_id=source_id,
        portolan_collection=portolan_collection,
    )

    return {
        "declarations-since-2000-excl-biological.json": since2000_nb,
        "declarations-since-2000-incl-biological.json": since2000_all,
        "most-frequent-hazard.json": most_frequent,
        "years-since-last-declaration.json": years_since,
        "recent-declarations-12mo.json": last12mo,
        "hurricanes-only.json": hurricanes,
    }


def _style_asset_docs(breaks: dict | None = None) -> list:
    """Style asset docs. ``breaks`` (from ``_measured_breaks``) is optional
    only so a caller that just needs the file list (e.g. to find the
    default style's filename) can omit it; every description below is
    rendered from the measured values in ``breaks``, never hand-typed,
    because a quantile can collapse (see ``_measured_breaks``'s
    ``seq_edges``) and change the real bucket count from build to build."""
    if breaks is None:
        breaks = {}

    def n_buckets(key: str) -> int:
        edges = breaks.get(key)
        return len(edges) if edges else 6

    n_incident_occurring = len(breaks.get("occurring_incident_types", []))
    n_incident_total = len(INCIDENT_COLORS)
    covid_mode = breaks.get("covid_delta_mode")
    covid_mode_count = breaks.get("covid_delta_mode_count")
    covid_total = breaks.get("covid_delta_total")
    covid_mean = breaks.get("covid_delta_mean")
    if covid_mode is not None and covid_total:
        covid_pct = round(100 * covid_mode_count / covid_total, 1)
        covid_sentence = (
            f"Compare against the excl-COVID-19 default style: "
            f"{covid_mode_count:,} of {covid_total:,} counties "
            f"({covid_pct}%) jump by exactly {covid_mode} declarations "
            f"(mean +{covid_mean}), because the 2020 biological "
            "declaration landed as both a DR and an EM number almost "
            "everywhere -- the distortion this pair is built to make "
            "visible, not an interesting hazard pattern."
        )
    else:
        covid_sentence = (
            "Compare against the excl-COVID-19 default style: most "
            "counties jump by a measured, not assumed, number of "
            "declarations when COVID-19 is included."
        )

    return [
        {"file": "declarations-since-2000-excl-biological.json",
         "title": "Declarations since 2000 (excluding COVID-19)",
         "default": True, "description": (
             "Count of distinct disaster declarations per county since "
             "2000, excluding the 2020 biological (COVID-19) declarations "
             "that hit nearly every county at once. Sequential orange-red, "
             f"{n_buckets('since2000_nb_edges')} buckets at measured "
             "quantile breaks."
         )},
        {"file": "declarations-since-2000-incl-biological.json",
         "title": "Declarations since 2000 (including COVID-19)",
         "default": False, "description": (
             f"The same count, including COVID-19. {covid_sentence}"
         )},
        {"file": "most-frequent-hazard.json",
         "title": "Most frequent hazard (excluding COVID-19)",
         "default": False, "description": (
             "Categorical: the incident type with the most distinct "
             "declarations per county, excluding biological declarations. "
             f"One color per hazard type that actually occurs: "
             f"{n_incident_occurring} of {n_incident_total} defined hazard "
             "colors are measured as some county's top type in this "
             "release (biological can never appear here by construction); "
             "unused colors are left out of the style rather than shipped "
             "as dead legend entries."
         )},
        {"file": "years-since-last-declaration.json",
         "title": "Years since last declaration (excluding COVID-19)",
         "default": False, "description": (
             "Years since each county's most recent non-biological "
             "declaration, sequential orange-red reversed: counties hit "
             "most recently are the hottest color. "
             f"{n_buckets('years_edges')} buckets at measured quantile "
             "breaks."
         )},
        {"file": "recent-declarations-12mo.json",
         "title": "Declared in the last 12 months (excluding COVID-19)",
         "default": False, "description": (
             "Count of distinct non-biological declarations in the 12 "
             "months before this release's own latest record, sequential "
             f"orange-red, {n_buckets('last12mo_edges')} buckets (most "
             "counties have 0-2 recent declarations, so several quantiles "
             "collapse to the same break and are dropped rather than "
             "shipped as duplicate, MapLibre-invalid stops)."
         )},
        {"file": "hurricanes-only.json", "title": "Hurricane declarations",
         "default": False, "description": (
             "Count of distinct Hurricane-type declarations per county, "
             f"sequential orange-red, {n_buckets('hurricanes_edges')} "
             "buckets at measured quantile breaks (a collapsed quantile "
             "is dropped, not shipped as a duplicate stop). Picked over a "
             "floods-only style for its sharper coastal-band spatial "
             "story; see AGENTS.md for the measured comparison."
         )},
    ]


def _build_crosswalk() -> pd.DataFrame:
    return pd.DataFrame(
        CROSSWALK_ROWS,
        columns=[
            "fips_state_code", "fips_county_code", "designated_area",
            "quirk", "tiger_geoid", "tiger_name", "note",
        ],
    )


def _write_versions_current(stats: dict, files: list[Path]) -> None:
    """A single-entry, overwritten-every-build versions.json: this source
    is current-only (``versioned: false`` in tools/sources.yaml), so there
    is no versions/ snapshot archive, unlike BEA/EIA-860M/FAF5. The one
    entry records what IS currently published, replaced wholesale on
    every build -- never appended to, since there is no history to keep.
    """
    from lib.fedcommon import checksum

    entry = {
        "label": "current",
        "recorded": now_iso(),
        "note": f"{stats['row_count']:,} rows, {stats['n_disasters']:,} "
                "distinct disasters, current-only (no snapshot history).",
        "files": [
            {"name": f.name, "size": f.stat().st_size, "checksum": checksum(f)}
            for f in files
        ],
    }
    (COLL_DIR / "versions.json").write_text(
        json.dumps([entry], indent=2, ensure_ascii=False) + "\n"
    )


def build() -> None:
    log(COLLECTION_ID, "downloading the OpenFEMA full-file Parquet")
    parquet_path = download()
    df = load_raw(parquet_path)
    log(COLLECTION_ID, f"{len(df):,} rows loaded")

    stats = _measure(df)
    log(COLLECTION_ID, f"date range {stats['date_min']}..{stats['date_max']}, "
        f"{stats['n_disasters']:,} distinct disasters")
    log(COLLECTION_ID, f"area_scope: {stats['by_scope']}")
    log(COLLECTION_ID, f"New England / duplicate-FIPS dedup effect: "
        f"{stats['ne_group_count']} group(s), {stats['ne_extra_rows']} "
        "extra row(s)")

    as_of = stats["last_refresh_max"]
    if hasattr(as_of, "date"):
        as_of = as_of.date()

    import pyarrow as pa
    import pyarrow.parquet as pq

    COLL_DIR.mkdir(parents=True, exist_ok=True)
    df_sorted = df.sort_values(["disaster_number", "county_geoid"]).reset_index(drop=True)
    data_path = COLL_DIR / f"{COLLECTION_ID}.parquet"
    arrow_table = pa.Table.from_pandas(df_sorted, preserve_index=False)
    pq.write_table(arrow_table, data_path, compression="zstd", row_group_size=20_000)
    log(COLLECTION_ID, f"wrote {data_path} ({data_path.stat().st_size / 1e6:.1f} MB)")

    rollup, rollup_stats = _build_rollup(df, as_of)
    log(COLLECTION_ID, f"rollup: {rollup_stats}")

    crosswalk_df = _build_crosswalk()
    crosswalk_path = COLL_DIR / "fema_tiger_crosswalk.parquet"
    crosswalk_df.to_parquet(crosswalk_path, index=False, compression="zstd")
    log(COLLECTION_ID, f"wrote {crosswalk_path} ({len(crosswalk_df)} rows)")

    ak_combos = crosswalk_df[crosswalk_df["quirk"] == "ak_retired_code"]
    n_ak_combinations_resolved = int((ak_combos["tiger_geoid"].notna()).sum())
    n_ak_combinations_unresolved = int(len(ak_combos) - n_ak_combinations_resolved)

    rollup_path = COLL_DIR / f"{COLLECTION_ID}_county_rollup.parquet"
    report, write_summary = tiger_lib.write_joined_copy(
        rollup, "county_geoid", "county", rollup_path,
    )
    log(COLLECTION_ID, f"county TIGER join: {report['matched']}/"
        f"{report['df_rows']} matched, "
        f"{report['unmatched_df']['count']} unmatched county_geoid(s), "
        f"{report['unmatched_tiger']['count']} unreferenced TIGER county "
        "feature(s)")

    pmtiles_path = COLL_DIR / f"{COLLECTION_ID}.pmtiles"
    include_props = [
        "county_geoid", "NAMELSAD", "declarations_since_2000",
        "declarations_since_2000_excl_biological", "declarations_last_12mo",
        "declarations_last_12mo_excl_biological",
        "years_since_last_declaration",
        "years_since_last_declaration_excl_biological",
        "most_frequent_incident_type",
        "most_frequent_incident_type_excl_biological",
        "hurricanes_count", "floods_count",
    ]
    tile_stats = tiles_lib.tylertoo(
        rollup_path, pmtiles_path,
        layer="counties", name="FEMA disaster declarations, county rollup",
        description=(
            "US county-level rollup of FEMA disaster declarations since "
            "1953: counts since 2000, last 12 months, years since last "
            "declaration and most frequent hazard, each measured with and "
            "without the 2020 biological (COVID-19) declarations."
        ),
        attribution="Federal Emergency Management Agency (public domain)",
        include=include_props,
    )
    log(COLLECTION_ID, f"tylertoo: {tile_stats}")

    breaks = _measured_breaks(rollup)
    styles_lib.write_style_files(COLL_DIR, _style_docs(pmtiles_path.name, breaks))

    default_spec = next(s for s in _style_asset_docs(breaks) if s["default"])
    thumb_lib.render_thumbnail(
        COLL_DIR / "styles" / default_spec["file"], rollup_path,
        COLL_DIR / "thumbnail.png",
    )
    log(COLLECTION_ID, f"thumbnail rendered from {default_spec['file']}")

    columns = _raw_table_columns(stats)
    rollup_columns = _rollup_table_columns()
    crosswalk_columns = [
        {"name": "fips_state_code", "type": "string",
         "description": "FEMA's 2-digit state FIPS code for this quirky "
             "area."},
        {"name": "fips_county_code", "type": "string",
         "description": "FEMA's 3-digit county FIPS code, as published "
             "(the retired Alaska code, or one of Connecticut's 8 legacy "
             "counties)."},
        {"name": "designated_area", "type": "string",
         "description": "FEMA's own designatedArea text this row applies "
             "to; NULL for a Connecticut row, which applies regardless of "
             "designatedArea (every Connecticut legacy-county row is "
             "unmatched, not just some)."},
        {"name": "quirk", "type": "string",
         "description": "'ct_legacy_county' or 'ak_retired_code'."},
        {"name": "tiger_geoid", "type": "string",
         "description": "The TIGER/Line county-equivalent GEOID this row "
             "resolves to, or NULL where no single current geoid could be "
             "identified with confidence."},
        {"name": "tiger_name", "type": "string",
         "description": "That TIGER unit's own NAMELSAD, or NULL."},
        {"name": "note", "type": "string",
         "description": "Why this row resolves, or does not, with a "
             "citation."},
    ]
    vintage_date = stats["date_max"]

    extra_assets = {
        "crosswalk": stac_lib.data_asset(
            crosswalk_path,
            "Connecticut/Alaska-to-TIGER GEOID crosswalk",
            row_count=len(crosswalk_df),
            description=(
                "Every Connecticut legacy-county and retired-Alaska-code "
                "combination this release's own declarations carry, "
                "mapped to a current TIGER/Line county-equivalent GEOID "
                "where one can be identified with confidence, NULL "
                "otherwise. See AGENTS.md for the full reasoning and "
                "citations."
            ),
            primary_geometry=None, key="crosswalk",
        )[1],
        "county-rollup": stac_lib.data_asset(
            rollup_path,
            "County rollup, joined to TIGER county geometry (GeoParquet)",
            row_count=rollup_stats["n_rollup_counties"],
            description=(
                "The derived county rollup (the plan's 'middle path' "
                "joined copy): declarations since 2000, last-12-months "
                "count, years since last declaration and most frequent "
                "hazard, each measured with and without the 2020 "
                "biological (COVID-19) declarations, one row per TIGER/"
                "Line county, geometry included. Statewide declarations "
                "are fanned out to every county in that state; tribal-"
                "area declarations are excluded (counted in "
                "fema:tribal_excluded_rows); deduplicated by disaster "
                "number and resolved county geoid. This is the source "
                "for this collection's PMTiles and map styles."
            ),
            primary_geometry="geometry", key="county-rollup",
        )[1],
    }
    extra_assets["crosswalk"]["table:columns"] = crosswalk_columns
    extra_assets["county-rollup"]["table:columns"] = rollup_columns

    stac_lib.write_collection(
        sub_catalog=SUB_CATALOG,
        collection_id=COLLECTION_ID,
        title="FEMA disaster declarations",
        description=_description(stats, rollup_stats, report),
        keywords=[
            "disasters", "emergency management", "FEMA", "OpenFEMA",
            "hazards", "hurricanes", "floods", "wildfires", "COVID-19",
            "Stafford Act",
        ],
        bbox=stac_lib.measured_bbox_union(rollup_path, pmtiles_path),
        temporal=(
            f"{stats['date_min'].isoformat()}T00:00:00Z",
            f"{stats['date_max'].isoformat()}T23:59:59Z",
        ),
        row_count=stats["row_count"],
        columns=columns,
        data_path=data_path,
        data_title="FEMA disaster declarations, as published (no geometry)",
        data_description=(
            "One row per disaster/county/area, essentially as FEMA "
            "publishes it, plus two derived columns (county_geoid, "
            "area_scope). Non-spatial: county_geoid joins to US Census "
            "TIGER county geometry for area_scope='county' rows only. "
            "See AGENTS.md for the join, the county-000 overload and "
            "tested queries."
        ),
        primary_geometry=None,
        extra_assets=extra_assets,
        pmtiles_path=pmtiles_path,
        pmtiles_title="FEMA disaster declarations, county rollup PMTiles (layer: counties)",
        pmtiles_description=(
            "County rollup, vector-tiled from the TIGER-joined county "
            "rollup, carrying the properties this collection's six map "
            "styles use."
        ),
        styles=_style_asset_docs(breaks),
        thumbnail_description=(
            "County choropleth of declarations since 2000 (excluding "
            "COVID-19), rendered from the TIGER-joined county rollup."
        ),
        extra_fields={
            "fema:row_count": stats["row_count"],
            "fema:n_disasters": stats["n_disasters"],
            "fema:vintage": vintage_date.isoformat(),
            "fema:as_of": as_of.isoformat(),
            "fema:extracted": now_iso(),
            "fema:by_area_scope": {
                k: int(v) for k, v in stats["by_scope"].items()
            },
            "fema:by_declaration_type": {
                k: int(v) for k, v in stats["by_declaration_type"].items()
            },
            "fema:by_incident_type": {
                k: int(v) for k, v in stats["by_incident_type"].items()
            },
            "fema:by_incident_type_disasters": {
                k: int(v) for k, v in stats["by_incident_type_disasters"].items()
            },
            "fema:ne_dedup": {
                "group_count": stats["ne_group_count"],
                "extra_rows": stats["ne_extra_rows"],
            },
            "fema:tribal_excluded_rows": stats["n_tribal_rows"],
            "fema:tribal_excluded_disasters": stats["n_tribal_disasters"],
            "fema:statewide_rows": stats["n_statewide_rows"],
            "fema:statewide_disasters": stats["n_statewide_disasters"],
            "fema:ct_legacy_rows": stats["n_ct_legacy_rows"],
            "fema:ct_legacy_disasters": stats["n_ct_legacy_disasters"],
            "fema:compact_nation_rows": stats["n_compact_nation_rows"],
            "fema:ak_resolved_rows": rollup_stats["n_ak_resolved_rows"],
            "fema:ak_combinations_resolved": n_ak_combinations_resolved,
            "fema:ak_combinations_unresolved": n_ak_combinations_unresolved,
            "fema:statewide_fanout_rows": rollup_stats["n_statewide_fanout_rows"],
            "fema:rollup_dedup_removed": rollup_stats["n_dedup_removed"],
            "fema:tiger_join": {"county_rollup": report},
        },
    )

    body = _readme_body(stats, rollup_stats, report, as_of)
    readme_lib.write_readme(SUB_CATALOG, COLLECTION_ID, body)
    _write_agents_md(stats, rollup_stats, report, crosswalk_df, as_of)

    _write_versions_current(
        stats, [data_path, crosswalk_path, rollup_path, pmtiles_path],
    )

    touched = stac_lib.regenerate_links()
    log(COLLECTION_ID, f"regenerated child links in {len(touched)} catalog.json file(s)")
    touched_docs = stac_lib.regenerate_catalog_docs()
    log(COLLECTION_ID, f"regenerated collections tables in {len(touched_docs)} README(s)")
    log(COLLECTION_ID,
        "build complete: declarations table + crosswalk + county rollup + "
        "PMTiles + 6 styles + docs.")


def docs() -> None:
    """Regenerate README.md/AGENTS.md with no network call and no rebuild."""
    coll = json.loads((COLL_DIR / "collection.json").read_text())

    import duckdb
    con = duckdb.connect()
    data_path = COLL_DIR / f"{COLLECTION_ID}.parquet"
    df = pd.read_parquet(data_path)
    stats = _measure(df)
    as_of = dt.date.fromisoformat(coll["fema:as_of"])

    rollup_path = COLL_DIR / f"{COLLECTION_ID}_county_rollup.parquet"
    crosswalk_df = _build_crosswalk()
    report = coll["fema:tiger_join"]["county_rollup"]
    rollup_stats = {
        "n_ak_resolved_rows": coll["fema:ak_resolved_rows"],
        "n_statewide_fanout_rows": coll["fema:statewide_fanout_rows"],
        "n_dedup_removed": coll["fema:rollup_dedup_removed"],
        "n_rollup_counties": con.execute(
            f"SELECT count(*) FROM read_parquet('{rollup_path}')"
        ).fetchone()[0],
    }

    body = _readme_body(stats, rollup_stats, report, as_of)
    readme_lib.write_readme(SUB_CATALOG, COLLECTION_ID, body)
    _write_agents_md(stats, rollup_stats, report, crosswalk_df, as_of)
    con.close()
    log(COLLECTION_ID, "README.md/AGENTS.md regenerated (docs-only; no network, no rebuild)")


# --- styles-only -------------------------------------------------------------
def styles_only() -> None:
    """Rebuild the 6 map styles, the thumbnail, and their collection.json
    asset entries from the already-written county rollup GeoParquet. No
    network call, no re-download, no PMTiles rebuild: the styled columns
    are already in the tiles, only the style JSON (break values, colors),
    the thumbnail.png rendered from the default style, and the matching
    collection.json asset descriptions/checksums change.

    Run: python3 tools/build_fema.py --styles-only
    """
    coll_path = COLL_DIR / "collection.json"
    coll = json.loads(coll_path.read_text())
    pmtiles_name = Path(coll["assets"]["pmtiles"]["href"]).name
    rollup_path = COLL_DIR / f"{COLLECTION_ID}_county_rollup.parquet"
    rollup = pd.read_parquet(rollup_path, columns=[
        "county_geoid", "declarations_since_2000",
        "declarations_since_2000_excl_biological",
        "declarations_last_12mo_excl_biological",
        "years_since_last_declaration_excl_biological",
        "hurricanes_count", "most_frequent_incident_type_excl_biological",
    ])

    breaks = _measured_breaks(rollup)
    styles_lib.write_style_files(COLL_DIR, _style_docs(pmtiles_name, breaks))
    styles_lib.polish_styles(COLL_DIR)

    for spec in _style_asset_docs(breaks):
        key = "style-" + Path(spec["file"]).stem
        coll["assets"][key] = styles_lib.style_asset(
            COLL_DIR, spec["file"], spec["title"], spec["default"],
            spec["description"],
        )

    default_spec = next(s for s in _style_asset_docs(breaks) if s["default"])
    thumb_path = COLL_DIR / "thumbnail.png"
    thumb_lib.render_thumbnail(
        COLL_DIR / "styles" / default_spec["file"], rollup_path, thumb_path,
    )
    coll["assets"]["thumbnail"]["file:size"] = thumb_path.stat().st_size
    coll["assets"]["thumbnail"]["file:checksum"] = stac_lib.checksum(thumb_path)

    coll["updated"] = now_iso()
    coll_path.write_text(json.dumps(coll, indent=2, ensure_ascii=False) + "\n")
    log(COLLECTION_ID,
        "styles + thumbnail regenerated from the local county rollup "
        "(styles-only; no network, no PMTiles rebuild); collection.json "
        "asset entries refreshed")


def _raw_table_columns(stats: dict) -> list:
    descriptions = {
        "id": "FEMA's own UUID for this record.",
        "disaster_number": "Sequentially assigned number for the declared "
            "event (FEMA's disasterNumber).",
        "fema_declaration_string": "FEMA's own unique identifier: "
            "declarationType-disasterNumber-state, for example DR-4393-NC.",
        "declaration_type": "Two-character code: DR (major disaster), EM "
            "(emergency) or FM (fire management).",
        "state": "FEMA's state/territory/compact-nation postal "
            "abbreviation (50 states, DC, 5 US territories, and the "
            "freely-associated Pacific nations FM, MH and PW, none of "
            "which has TIGER county geometry).",
        "fips_state_code": "FEMA's 2-digit FIPS state code, as published.",
        "fips_county_code": "FEMA's 3-digit FIPS county code, as "
            "published. '000' is overloaded: see area_scope and AGENTS.md.",
        "place_code": "FEMA's internal location code: '0' for a true "
            "statewide declaration, '99' + the 3-digit county FIPS for "
            "most county rows, but a real, distinct place code (not a "
            f"formula) for every area_scope='tribal' row and for "
            f"{stats['n_place_code_exceptions']:,} rows measured in this "
            "release overall -- FEMA's own field guidance says to "
            "identify a reservation by placeCode, not fipsCountyCode "
            "(see AGENTS.md).",
        "designated_area": "FEMA's own name for the designated area: a "
            "county, a tribal/village area, or the literal text "
            "'Statewide'.",
        "county_geoid": "Derived. fips_state_code + fips_county_code, "
            "kept as published, for area_scope='county' rows only; NULL "
            "for 'statewide' and 'tribal' rows, which do not name a "
            "single county. Not resolved against the Alaska/Connecticut "
            "crosswalk here -- that resolution happens only in the county "
            "rollup asset; see AGENTS.md.",
        "area_scope": "Derived. 'county' (a normal county-level row), "
            "'statewide' (fips_county_code='000', designated_area="
            "'Statewide') or 'tribal' (fips_county_code='000', every "
            "other designated_area -- a tribal or village area with no "
            "standard county FIPS). See AGENTS.md for the measured split.",
        "declaration_date": "Date the disaster was declared.",
        "fy_declared": "Fiscal year in which the disaster was declared.",
        "incident_type": "FEMA's primary incident type (for example "
            "Hurricane, Flood, Biological). One value per disaster_number "
            "(measured, this release).",
        "declaration_title": "FEMA's own title for the disaster.",
        "tribal_request": "Whether this declaration was requested "
            "directly by a Tribal Nation, independent of a state. "
            "Narrower than, and not the same test as, area_scope='tribal' "
            "-- see AGENTS.md.",
        "ih_program_declared": "Whether the Individuals and Households "
            "program was declared.",
        "ia_program_declared": "Whether Individual Assistance was "
            "declared.",
        "pa_program_declared": "Whether Public Assistance was declared.",
        "hm_program_declared": "Whether Hazard Mitigation was declared.",
        "incident_begin_date": "Date the incident itself began.",
        "incident_end_date": "Date the incident itself ended; NULL for an "
            "ongoing or never-closed incident.",
        "disaster_closeout_date": "Date all financial transactions for "
            "every program closed; NULL until closeout.",
        "declaration_request_number": "FEMA's number for the declaration "
            "request.",
        "declaration_request_date": "Date the declaration request was "
            "made.",
        "last_ia_filing_date": "Last date Individual Assistance requests "
            "could be filed; populated for 1998 forward only.",
        "incident_id": "FEMA's identifier for the underlying incident, "
            "which may or may not become a declared disaster.",
        "region": "FEMA region (1-10) where the disaster occurred.",
        "designated_incident_types": "Comma-separated incident-type codes "
            "FEMA designated for this area (for example 'H' hurricane, "
            "'F' flood).",
        "last_refresh": "Timestamp FEMA last updated this record in the "
            "API data store (OpenFEMA refreshes roughly every 20 "
            "minutes).",
        "hash": "FEMA's own MD5 hash of this record's fields and values.",
    }
    type_map = {
        "id": "string", "disaster_number": "int16",
        "fema_declaration_string": "string", "declaration_type": "string",
        "state": "string", "fips_state_code": "string",
        "fips_county_code": "string", "place_code": "string",
        "designated_area": "string", "county_geoid": "string",
        "area_scope": "string", "declaration_date": "date32",
        "fy_declared": "int16", "incident_type": "string",
        "declaration_title": "string", "tribal_request": "bool",
        "ih_program_declared": "bool", "ia_program_declared": "bool",
        "pa_program_declared": "bool", "hm_program_declared": "bool",
        "incident_begin_date": "date32", "incident_end_date": "date32",
        "disaster_closeout_date": "date32",
        "declaration_request_number": "string",
        "declaration_request_date": "date32", "last_ia_filing_date": "date32",
        "incident_id": "string", "region": "int16",
        "designated_incident_types": "string", "last_refresh": "timestamp",
        "hash": "string",
    }
    return [
        {"name": name, "type": type_map[name], "description": descriptions[name]}
        for name in RAW_COLUMN_ORDER
    ]


def _rollup_table_columns() -> list:
    descriptions = {
        "county_geoid": f"TIGER/Line {tiger_lib.tiger_vintage()} county-"
            "equivalent GEOID. Resolved from the raw declarations' own "
            "county_geoid: Alaska retired codes resolved where possible "
            "(see the crosswalk asset), everything else kept as "
            "published, including Connecticut's unresolvable legacy "
            "counties (see AGENTS.md).",
        "declarations_total": "Derived. Distinct disaster_number count, "
            "all history, deduplicated and with statewide declarations "
            "fanned out to every county in that state.",
        "declarations_total_excl_biological": "Derived. Same, excluding "
            "Biological (COVID-19) declarations.",
        "declarations_since_2000": "Derived. Distinct disaster_number "
            "count, declaration_date 2000-01-01 or later.",
        "declarations_since_2000_excl_biological": "Derived. Same, "
            "excluding Biological declarations. This collection's default "
            "map style.",
        "declarations_last_12mo": "Derived. Distinct disaster_number "
            "count in the 12 months before fema:as_of (this release's own "
            "latest lastRefresh date, not wall-clock build time).",
        "declarations_last_12mo_excl_biological": "Derived. Same, "
            "excluding Biological declarations.",
        "last_declaration_date": "Derived. Latest declaration_date, all "
            "incident types.",
        "last_declaration_date_excl_biological": "Derived. Latest "
            "declaration_date, excluding Biological declarations.",
        "years_since_last_declaration": "Derived. "
            "(fema:as_of - last_declaration_date) / 365.25.",
        "years_since_last_declaration_excl_biological": "Derived. Same, "
            "using last_declaration_date_excl_biological.",
        "most_frequent_incident_type": "Derived. The incident_type with "
            "the most distinct disaster_numbers for this county, all "
            "history, ties broken alphabetically.",
        "most_frequent_incident_type_excl_biological": "Derived. Same, "
            "excluding Biological declarations. This collection's default "
            "categorical style.",
        "hurricanes_count": "Derived. Distinct disaster_number count "
            "where incident_type = 'Hurricane'.",
        "floods_count": "Derived. Distinct disaster_number count where "
            "incident_type = 'Flood'.",
        "NAMELSAD": f"TIGER/Line {tiger_lib.tiger_vintage()}'s own county "
            "name and legal/statistical area description, carried along "
            "by the join.",
        "geometry": f"Derived. TIGER/Line {tiger_lib.tiger_vintage()} "
            "polygon geometry (OGC:CRS84), joined on county_geoid.",
        "bbox": "Derived. GeoParquet 1.1 bounding-box covering column.",
    }
    type_map = {
        "county_geoid": "string", "declarations_total": "int64",
        "declarations_total_excl_biological": "int64",
        "declarations_since_2000": "int64",
        "declarations_since_2000_excl_biological": "int64",
        "declarations_last_12mo": "int64",
        "declarations_last_12mo_excl_biological": "int64",
        "last_declaration_date": "timestamp",
        "last_declaration_date_excl_biological": "timestamp",
        "years_since_last_declaration": "float64",
        "years_since_last_declaration_excl_biological": "float64",
        "most_frequent_incident_type": "string",
        "most_frequent_incident_type_excl_biological": "string",
        "hurricanes_count": "int64", "floods_count": "int64",
        "NAMELSAD": "string",
    }
    order = [
        "county_geoid", "declarations_total", "declarations_total_excl_biological",
        "declarations_since_2000", "declarations_since_2000_excl_biological",
        "declarations_last_12mo", "declarations_last_12mo_excl_biological",
        "last_declaration_date", "last_declaration_date_excl_biological",
        "years_since_last_declaration", "years_since_last_declaration_excl_biological",
        "most_frequent_incident_type", "most_frequent_incident_type_excl_biological",
        "hurricanes_count", "floods_count", "NAMELSAD",
    ]
    cols = [
        {"name": name, "type": type_map[name], "description": descriptions[name]}
        for name in order
    ]
    cols.append({"name": "geometry", "type": "geometry",
                 "description": descriptions["geometry"]})
    cols.append({"name": "bbox", "type": "struct",
                 "description": descriptions["bbox"]})
    return cols


def _description(stats: dict, rollup_stats: dict, report: dict) -> str:
    body = (
        f"Every federal disaster, emergency and fire-management "
        f"declaration since 1953 from FEMA's [OpenFEMA Disaster "
        f"Declarations Summaries v2]"
        f"(https://www.fema.gov/openfema-data-page/disaster-declarations-summaries-v2): "
        f"{stats['row_count']:,} rows, {stats['n_disasters']:,} distinct "
        f"disasters, {stats['date_min'].isoformat()} through "
        f"{stats['date_max'].isoformat()}. A derived county rollup, "
        f"keyed on county_geoid and TIGER-joined "
        f"({report['matched']:,}/{report['df_rows']:,} counties "
        f"matched), counts declarations per county since 2000, in the "
        f"last 12 months, and by hazard type, each measured with and "
        f"without the 2020 biological (COVID-19) declarations that hit "
        f"nearly every county at once. Read [AGENTS.md](AGENTS.md) for "
        f"the county-000 overload (statewide vs. tribal), the New "
        f"England duplicate-row dedup, and the Connecticut/Alaska "
        f"geoid quirks. A declaration is an administrative act, not a "
        f"measure of damage."
    )
    return meta_lib.render_description(
        meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID), body,
    )


def _readme_body(stats: dict, rollup_stats: dict, report: dict, as_of: dt.date) -> str:
    decl_type_rows = "\n".join(
        f"| `{t}` | {c:,} |" for t, c in stats["by_declaration_type"].items()
    )
    incident_rows = "\n".join(
        f"| {t} | {c:,} | {stats['by_incident_type_disasters'][t]:,} |"
        for t, c in sorted(
            stats["by_incident_type"].items(), key=lambda kv: -kv[1]
        )[:10]
    )
    data_url = (
        "https://data.source.coop/portolan-mirrors/us-federal-data/"
        f"{SUB_CATALOG}/{COLLECTION_ID}/{COLLECTION_ID}.parquet"
    )
    rollup_url = (
        "https://data.source.coop/portolan-mirrors/us-federal-data/"
        f"{SUB_CATALOG}/{COLLECTION_ID}/{COLLECTION_ID}_county_rollup.parquet"
    )
    return f"""
Every federal disaster, emergency and fire-management declaration since
1953, from FEMA's [OpenFEMA Disaster Declarations Summaries v2](https://www.fema.gov/openfema-data-page/disaster-declarations-summaries-v2):
**{stats['row_count']:,} rows**, **{stats['n_disasters']:,} distinct
disasters**, **{stats['date_min'].isoformat()}** through
**{stats['date_max'].isoformat()}**. FEMA's [OpenFEMA API
documentation](https://www.fema.gov/about/openfema/api) and [how a
disaster gets declared](https://www.fema.gov/disaster/how-declared) (the
Stafford Act process) describe the program this data records. Read
[AGENTS.md](AGENTS.md) for the county-000 overload, the New England
duplicate-row dedup, and the Connecticut/Alaska geoid quirks.

**A declaration is an administrative act, not a measure of damage.** It
records that a program was authorized for an area, not how much damage
that area took; see Limitations below.

## Declaration types

| Type | Count |
|---|---:|
{decl_type_rows}

## Top 10 incident types (measured)

Ranked by area-rows (one row per disaster/designated-area, FEMA's own
granularity); the distinct-disaster count differs because one disaster
can name many areas. Fire leads by distinct disasters
({stats['by_incident_type_disasters'].get('Fire', 0):,}) despite ranking
lower here, because a fire declaration typically names few areas per
disaster while a storm or hurricane names many.

| Incident type | Area-rows | Distinct disasters |
|---|---:|---:|
{incident_rows}

Full distribution in `fema:by_incident_type` in
[collection.json](collection.json).

## The county-000 overload

FEMA's own field description for `fipsCountyCode` says it will be "000"
for a statewide designation and separately warns that "Indian
Reservations are not counties and thus will not have a FIPS county
code" (use `placeCode` instead) -- but that undersells the overload:
{stats['by_scope'].get('statewide', 0):,}
rows are a true statewide declaration (`designated_area = 'Statewide'`),
and {stats['by_scope'].get('tribal', 0):,} more share the same `000` code for a
tribal or village area that simply has no standard county FIPS. This
collection tells them apart with a derived `area_scope` column
('county', 'statewide' or 'tribal') rather than trusting `000` alone, and
the county rollup fans a statewide row out to every county in that state
while excluding tribal rows entirely (counted, not guessed at).
{readme_lib.claim_check(
    "fema-county-000-split",
    f"SELECT fips_county_code, area_scope, designated_area, count(*) FROM "
    f"read_parquet('{data_url}') WHERE (fips_county_code = '000' AND "
    "area_scope NOT IN ('statewide', 'tribal')) OR (fips_county_code != "
    "'000' AND area_scope IN ('statewide', 'tribal')) GROUP BY 1, 2, 3 "
    "LIMIT 10;",
)}
{readme_lib.claim_check(
    "fema-county-geoid-null-for-noncounty",
    f"SELECT disaster_number, designated_area, area_scope, county_geoid "
    f"FROM read_parquet('{data_url}') WHERE (area_scope != 'county' AND "
    "county_geoid IS NOT NULL) OR (area_scope = 'county' AND county_geoid "
    "IS NULL) LIMIT 10;",
)}
See
AGENTS.md for the full reasoning.

## Quick Start

```sql
INSTALL httpfs; LOAD httpfs;
SELECT disaster_number, declaration_title, incident_type, declaration_date,
       state, designated_area
FROM read_parquet('{data_url}')
WHERE incident_type = 'Hurricane'
ORDER BY declaration_date DESC
LIMIT 10;
```

## County rollup and map

The derived county rollup (`{COLLECTION_ID}_county_rollup.parquet`,
{rollup_stats['n_rollup_counties']:,} counties, TIGER/Line
{tiger_lib.tiger_vintage()} geometry joined) counts declarations since
2000, in the last 12 months, years since the last declaration, and the
most frequent hazard type -- each measured **with and without** the 2020
biological (COVID-19) declarations, because COVID-19 was declared in
nearly every county at once and would otherwise swamp every other hazard
signal. It also backs this collection's PMTiles and six named map styles
(declarations since 2000, excluding and including COVID-19 as a
deliberate before/after pair; most frequent hazard; years since last
declaration; recent 12-month activity; and hurricane declarations) --
open it in the data browser (link at the top of this page) to switch
between them.

```sql
SELECT county_geoid, declarations_since_2000_excl_biological
FROM read_parquet('{rollup_url}')
ORDER BY declarations_since_2000_excl_biological DESC
LIMIT 10;
```

## Suggested uses

{meta_lib.render_suggested_uses(meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID))}

Beyond those attested uses: mapping which counties are declared most
often and by what hazard; tracking years since a county's last
declaration as a crude recency signal; or joining the county rollup to
economy/bea_regional_accounts or health/places_county for a
hazard-frequency-against-income or hazard-frequency-against-health
comparison, as the next section shows.

## Declaration frequency joined to county income

[`economy/bea_regional_accounts`](../../economy/bea_regional_accounts/README.md)
(or, if that sub-catalog is not built yet when you read this,
[`economy/qcew_county`](../../economy/qcew_county/README.md)) shares
`county_geoid`/`geoid`. **Run this yourself** against the published
URLs; it is not pre-computed here.

<!-- not-runnable -->
```sql
WITH hazards AS (
  SELECT county_geoid, declarations_since_2000_excl_biological
  FROM read_parquet('{rollup_url}')
),
income AS (
  SELECT geoid, value AS per_capita_income
  FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.parquet')
  WHERE "table" = 'CAINC1' AND line_code = '3' AND geo_level = 'county'
    AND year = 2025
)
SELECT h.county_geoid, h.declarations_since_2000_excl_biological, i.per_capita_income
FROM hazards h JOIN income i ON i.geoid = h.county_geoid
ORDER BY h.declarations_since_2000_excl_biological DESC
LIMIT 10;
```

## Limitations

A declaration is an administrative act -- a program was authorized for
an area -- not a measure of physical damage, deaths or dollars lost; two
counties with the same declaration count can have taken very different
damage. FEMA's own designated-area list changes shape over time
(renamed boroughs, retired census areas, a state's own county
reorganization), and this collection's county_geoid resolves only the
cases AGENTS.md documents with a citation; everything else is left
unmatched rather than guessed at. The freely-associated Pacific nations
(FM, MH, PW) receive declarations too but have no TIGER county geometry
at all, so they never appear on the map, only in the raw declarations
table.

**Connecticut is a hole in the default map.** {report['unmatched_df']['count']:,}
county_geoid(s) measured this build never match a TIGER county and so
never render on the county rollup map, only in the raw declarations
table: all 8 Connecticut legacy counties (`09001`-`09015`, no
resolution exists -- see AGENTS.md), the unresolved Alaska retired-area
combinations, the old Shannon County, SD code (now Oglala Lakota
County) and the old Bedford City, VA code (now part of Bedford County),
and the Pacific compact-nation codes (FM, MH, PW). If your map looks
empty over Connecticut, this is why; join on `county_geoid` against the
raw declarations table, not the map, for a complete Connecticut count.
""".strip()


def _write_agents_md(
    stats: dict, rollup_stats: dict, report: dict, crosswalk_df: pd.DataFrame,
    as_of: dt.date,
) -> None:
    data_url = (
        "https://data.source.coop/portolan-mirrors/us-federal-data/"
        f"{SUB_CATALOG}/{COLLECTION_ID}/{COLLECTION_ID}.parquet"
    )
    rollup_url = (
        "https://data.source.coop/portolan-mirrors/us-federal-data/"
        f"{SUB_CATALOG}/{COLLECTION_ID}/{COLLECTION_ID}_county_rollup.parquet"
    )
    crosswalk_url = (
        "https://data.source.coop/portolan-mirrors/us-federal-data/"
        f"{SUB_CATALOG}/{COLLECTION_ID}/fema_tiger_crosswalk.parquet"
    )

    ak_rows = crosswalk_df[crosswalk_df["quirk"] == "ak_retired_code"]
    ct_rows = crosswalk_df[crosswalk_df["quirk"] == "ct_legacy_county"]
    n_resolved = int((ak_rows["tiger_geoid"].notna()).sum())
    n_unresolved = int(len(ak_rows) - n_resolved)

    text = f"""# Agent guide: FEMA disaster declarations

Declarations table essentially as published ({stats['row_count']:,} rows,
{stats['n_disasters']:,} distinct disasters, {stats['date_min'].isoformat()}
through {stats['date_max'].isoformat()}), plus a derived county rollup.
Public domain (US government work); OpenFEMA asks for a specific citation
and disclaimer -- see metadata.yaml and the README footer.

Declarations: `{data_url}`
County rollup: `{rollup_url}`
Crosswalk: `{crosswalk_url}`

## Keys

| Column | Use |
|---|---|
| `disaster_number` | FEMA's own sequential disaster id. Not unique alone: a disaster has one row per designated area. |
| `county_geoid` (declarations table) | fips_state_code+fips_county_code, as published, for `area_scope='county'` rows only. NULL for 'statewide'/'tribal'. Not resolved against the Alaska/Connecticut crosswalk -- see below. |
| `county_geoid` (county rollup) | [us-census-tiger]({tiger_catalog_url()}) county GEOID, Alaska retired codes resolved where the crosswalk asset has a target, everything else (including Connecticut) kept as published and therefore unmatched if TIGER has no such code. |
| `disaster_number` + resolved county geoid | Unique in the county rollup's own dedup step (see "New England and duplicate rows" below). |

## The county-000 overload: statewide vs. tribal

OpenFEMA's own field description for `fipsCountyCode` reads, in full:
"FIPS three-digit numeric code used to identify counties and county
equivalents in the United States, the District of Columbia, US
territories, outlying areas of the US and freely associated states.
Please note that Indian Reservations are not counties and thus will
not have a FIPS county code, please utilize the placeCode field
instead. If the designation is made for the entire state, this value
will be 000 as multiple (all) counties cannot be entered." But that
undersells the overload: measured against this release, `000` covers
two structurally different things:

- **Statewide** ({stats['by_scope'].get('statewide', 0):,} rows,
  {stats['n_statewide_disasters']:,} distinct disasters): `designated_area`
  is the literal text `'Statewide'`, and `place_code` is `'0'`.
- **Tribal/village area** ({stats['by_scope'].get('tribal', 0):,} rows): every
  other `000` row. `designated_area` names a specific tribal statistical
  area, Alaska Native village, or similar (for example an Oklahoma Tribal
  Statistical Area or an Alaska Native Village Statistical Area), with a
  nonzero `place_code` -- it is not a state-wide designation at all, it
  simply has no standard county FIPS.

**The `tribal_request` boolean is a different, narrower thing.** Measured,
this release: {stats['n_tribal_request_true']:,} rows carry
`tribal_request = true` catalog-wide, and only
{stats['n_tribal_request_true_in_tribal_scope']:,} of the
{stats['by_scope'].get('tribal', 0):,} `area_scope = 'tribal'` rows do --
most tribal-area rows do not carry it, because it flags a declaration
request submitted directly to the President by a Tribal Nation,
independent of a state, not every row whose area happens to be a tribal
or village area. Do not use `tribal_request` to detect a tribal-area row;
use `area_scope = 'tribal'` (derived here from the `designated_area`
pattern above).

This collection's county rollup excludes every `area_scope = 'tribal'`
row (there is no single TIGER county it belongs to) and fans every
`area_scope = 'statewide'` row out to every TIGER county in that state
({rollup_stats['n_statewide_fanout_rows']:,} fanned rows measured, this
build) before deduplicating by disaster number.

## New England and duplicate rows

FEMA repeats a disaster's county-level row under a different
`designated_area` when more than one named place shares the same FIPS
county code -- the issue's own example is New England towns, and the
largest single case measured in this release is Maine's unorganized
townships, all sharing Somerset County's FIPS code. Measured, this
release: {stats['ne_group_count']:,} (disaster_number, state, county) group(s)
repeat under more than one `designated_area`, adding {stats['ne_extra_rows']:,}
extra rows beyond one-row-per-group. The county rollup's own dedup step
(`DISTINCT disaster_number, county_geoid`) collapses every one of these
back to a single count per county per disaster, which is what the issue
asks for.

## Connecticut and Alaska: resolved and unresolved geoids

Unlike BEA's own Connecticut/Wisconsin quirks (a clean before/after
split -- see `economy/bea_regional_accounts`'s AGENTS.md), FEMA's quirks
here are not time-boundaried:

- **Connecticut's 8 legacy counties** ({stats['n_ct_legacy_rows']:,} rows,
  {stats['n_ct_legacy_disasters']:,} distinct disasters, measured through
  this release's own latest Connecticut row) are not superseded by
  planning-region codes in this data at any point -- FEMA keeps using
  `09001`-`09015` indefinitely. There is no resolution: the US Bureau of
  Labor Statistics' own technical note on the same Connecticut switch
  (OMB approved moving from 8 legacy counties to 9 planning regions in
  2022; it took effect in published data starting with 2024), [New 2024
  Connecticut counties](https://www.bls.gov/cew/classifications/areas/new-2024-connecticut-counties.htm),
  states plainly "there is no direct mapping between the old and new
  counties." These {len(ct_rows)} codes ship in the crosswalk asset with a
  NULL target, kept and counted, never forced onto an invented mapping.
- **4 retired Alaska census-area codes** ({len(ak_rows)} (code,
  designated_area) combinations measured in this release) are not
  historical-only either: FEMA keeps using them for a Regional
  Educational Attendance Area or city school district keyed to the old
  boundary, as late as this release's own most recent Alaska row.
  {n_resolved} of {len(ak_rows)} combinations resolve to a single current
  TIGER county-equivalent with confidence (named in the crosswalk asset);
  {n_unresolved} do not (an REAA whose service area spans more than one
  current county-equivalent) and are left unmatched. See this module's
  own docstring in `tools/build_fema.py` for the citation behind each
  resolved row.

### Measured TIGER join report, county rollup (this build)

{report['matched']:,}/{report['df_rows']:,} rollup rows matched a TIGER
county GEOID; {report['unmatched_df']['count']} unmatched (examples:
{', '.join(report['unmatched_df']['examples'][:8])}); {report['unmatched_tiger']['count']}
TIGER county feature(s) this rollup never references. `WHERE geometry IS
NOT NULL` before mapping the county-rollup asset, or the unmatched rows
render as a gap. The freely-associated Pacific nations (FM, MH, PW:
{stats['n_compact_nation_rows']:,} raw rows measured) are not US states
or territories and have no TIGER geometry at all. A county-scope row
for one of them is still built into the rollup like any other county
row -- it is one of the unmatched geoids counted above (see the
examples), not dropped. Only a *statewide* declaration for one of them
would be excluded from the fan-out step specifically (there is no TIGER
county list for that state to fan out against); the two are different
places in the pipeline, and neither is an oversight.

## Recipes (all run against this release's output)

Most-declared counties since 2000, excluding COVID-19:

```sql
SELECT county_geoid, declarations_since_2000_excl_biological
FROM read_parquet('{rollup_url}')
ORDER BY declarations_since_2000_excl_biological DESC
LIMIT 10;
```

The COVID-19 distortion, made visible (every county's count jumps by
about one declaration when biological declarations are included):

```sql
SELECT
  avg(declarations_since_2000) AS avg_incl_covid,
  avg(declarations_since_2000_excl_biological) AS avg_excl_covid
FROM read_parquet('{rollup_url}');
```

Resolve a retired Alaska code to its current TIGER county-equivalent:

```sql
SELECT fips_state_code, fips_county_code, designated_area, tiger_geoid, tiger_name, note
FROM read_parquet('{crosswalk_url}')
WHERE quirk = 'ak_retired_code' AND tiger_geoid IS NOT NULL;
```

Every tribal-area row for one state (excluded from the county rollup,
kept in the raw table):

```sql
SELECT disaster_number, designated_area, declaration_date, incident_type
FROM read_parquet('{data_url}')
WHERE area_scope = 'tribal' AND fips_state_code = '40'
ORDER BY declaration_date DESC
LIMIT 10;
```

## Joined copy, PMTiles and styles

`{COLLECTION_ID}_county_rollup.parquet` is the "middle path" joined copy
(`tools/lib/tiger_join.write_joined_copy`): the rollup joined to TIGER/
Line {tiger_lib.tiger_vintage()} polygon geometry, measured as of
`fema:as_of` = `{as_of.isoformat()}` (this release's own latest `lastRefresh`
date, not wall-clock build time, so "years since" and "last 12 months"
are reproducible from the data itself). It backs this collection's
PMTiles (layer `counties`) and its six named map styles, every
sequential/diverging one a measured-quantile orange-red "hazard" ramp
(this collection's own hue family, distinct from every sibling GEOID-
table collection's ramp): declarations since 2000 excluding COVID-19
(default), the same including COVID-19 (a deliberate before/after pair
making the distortion visible, not an interesting hazard pattern on its
own), most frequent hazard excluding COVID-19 (categorical, conventional
per-hazard colors since one hue family cannot carry 8+ categories),
years since last declaration excluding COVID-19 (reversed ramp: most
recently hit = hottest color), the last 12 months excluding COVID-19,
and hurricane declarations (picked over a floods-only style: both cover
a similar number of counties measured in this release, but hurricanes
trace a sharper, more legible coastal-band pattern).

## How this file was built

`tools/build_fema.py` downloads the OpenFEMA full-file Parquet (never
the paged API), derives `county_geoid`/`area_scope` on the raw table,
builds the county rollup by resolving Alaska retired codes where
possible, fanning statewide rows out to every county in that state,
excluding tribal rows, deduplicating by (disaster_number, resolved
county geoid), and aggregating with and without biological declarations,
then joins the rollup to TIGER/Line {tiger_lib.tiger_vintage()} county
geometry via `tools/lib/tiger_join.write_joined_copy`.

## Related collections

- [us-census-tiger]({tiger_catalog_url()}): the TIGER county geometry
  `county_geoid` joins to.
- `economy/bea_regional_accounts` / `economy/qcew_county` (built, same
  catalog): share `geoid`/`county_geoid` for a hazard-frequency-against-
  income comparison; see the README's own recipe.
- FEMA's National Flood Hazard Layer is mirrored elsewhere in the
  Portolan registry as `fema-nfhl-geoparquet` (search the registry for
  the current link); this collection covers declared disasters, not
  mapped flood zones.
- Other OpenFEMA datasets (Public Assistance funded projects, Individual
  Assistance, NFIP claims) join on `disaster_number` and county, and are
  natural future additions to this sub-catalog -- see the issue
  (portolan-sdi/portolan-data#94) for links.
"""
    (COLL_DIR / "AGENTS.md").write_text(text.strip() + "\n")


if __name__ == "__main__":
    import sys

    if "--docs-only" in sys.argv:
        docs()
    elif "--styles-only" in sys.argv:
        styles_only()
    else:
        build()
