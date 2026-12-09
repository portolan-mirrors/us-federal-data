#!/usr/bin/env python3
"""Builder for hazards/fema_disaster_declarations.

The source is FEMA's OpenFEMA Disaster Declarations Summaries v2
(https://www.fema.gov/openfema-data-page/disaster-declarations-summaries-v2).
The builder downloads the full-file Parquet
(https://www.fema.gov/api/open/v2/DisasterDeclarationsSummaries.parquet).
It does not use the paged API.

The collection has three data files:

- ``fema_disaster_declarations.parquet``: FEMA's table with snake_case
  column names and two derived columns, ``county_geoid`` and
  ``area_scope``.
- ``fema_disaster_declarations_county_rollup.parquet``: a derived county
  rollup with TIGER/Line county geometry. It counts distinct disaster
  numbers per county, with and without ``incident_type = 'Biological'``.
- ``fema_tiger_crosswalk.parquet``: the hand-made rows of
  ``CROSSWALK_ROWS``.

Facts that the code depends on:

- ``fipsCountyCode = '000'`` is on two kinds of row. A statewide row has
  ``designatedArea = 'Statewide'``. Each other ``000`` row names a tribal
  or village area. ``_derive_scope`` separates them. It does not use
  ``tribalRequest``, which FEMA defines as a request that a Tribal Nation
  submits directly to the President.
- FEMA repeats a county code in one disaster under more than one
  ``designatedArea``. The rollup counts distinct disaster numbers.
- FEMA uses some retired Alaska codes. ``CROSSWALK_ROWS`` gives a TIGER
  GEOID where the designated area names one current county equivalent.
- FEMA uses the 8 legacy Connecticut county codes. TIGER/Line has the 9
  planning regions. ``CROSSWALK_ROWS`` gives no target for these codes,
  so the rollup rows of the planning regions hold only the statewide
  declarations. ``_measure_docs`` measures this and the docs state it.

The probe type in tools/sources.yaml is "row-count". ``probe()`` compares
the row count of the live API with ``fema:row_count`` in collection.json.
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
from lib.fedcommon import PUBLIC_BASE, STAGING, log, now_iso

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

# The published URLs that the docs print.
PUBLIC_COLL = f"{PUBLIC_BASE}/{SUB_CATALOG}/{COLLECTION_ID}"
DATA_URL = f"{PUBLIC_COLL}/{COLLECTION_ID}.parquet"
ROLLUP_URL = f"{PUBLIC_COLL}/{COLLECTION_ID}_county_rollup.parquet"
CROSSWALK_URL = f"{PUBLIC_COLL}/fema_tiger_crosswalk.parquet"
BEA_COLL_DIR = stac_lib.CATALOG / "economy" / "bea_regional_accounts"
BEA_DATA_URL = (
    f"{PUBLIC_BASE}/economy/bea_regional_accounts/bea_regional_accounts.parquet"
)

# Text that the docs quote from FEMA's dataset page. A plain HTTPS request
# read the page on 2026-12-08.
DATASET_PAGE = (
    "https://www.fema.gov/openfema-data-page/disaster-declarations-summaries-v2"
)
QUOTE_DATASET = (
    "This dataset lists all official FEMA Disaster Declarations, beginning "
    "with the first disaster declaration in 1953 and features all three "
    "disaster declaration types: major disaster, emergency, and fire "
    "management assistance."
)
QUOTE_PARTIAL = (
    "The dataset includes declared recovery programs and geographic areas "
    "(county not available before 1964; Fire Management records are "
    "considered partial due to historical nature of the dataset)."
)
# FEMA's description of each field, keyed on the column name of this table.
FEMA_FIELDS = {
    "id": "Unique ID assigned to the record",
    "disaster_number": "Sequentially assigned number used to designate an "
        "event or incident declared as a disaster.",
    "fema_declaration_string": "Agency standard method for uniquely "
        "identifying Stafford Act declarations - Concatenation of "
        "declaration type, disaster number and state code. Ex: DR-4393-NC",
    "declaration_type": "Two character code that defines if this is a "
        "major disaster, fire management, or emergency declaration.",
    "state": "The name or phrase describing the U.S. state, district, or "
        "territory",
    "fips_state_code": "FIPS two-digit numeric code used to identify the "
        "United States, the District of Columbia, US territories, outlying "
        "areas of the US and freely associated states",
    "fips_county_code": "FIPS three-digit numeric code used to identify "
        "counties and county equivalents in the United States, the District "
        "of Columbia, US territories, outlying areas of the US and freely "
        "associated states. Please note that Indian Reservations are not "
        "counties and thus will not have a FIPS county code, please utilize "
        "the placeCode field instead. If the designation is made for the "
        "entire state, this value will be 000 as multiple (all) counties "
        "cannot be entered.",
    "place_code": "A unique code system FEMA uses internally to recognize "
        "locations that takes the numbers '99' + the 3-digit county FIPS "
        "code. There are some declared locations that dont have recognized "
        "FIPS county codes in which case we assigned a unique identifier",
    "designated_area": "The name or phrase describing the geographic area "
        "that was included in the declaration",
    "declaration_date": "Date the disaster was declared",
    "fy_declared": "Fiscal year in which the disaster was declared",
    "incident_type": "The primary or official type of incident such as fire "
        "or flood. Secondary incident types may have been designated. See "
        "the designatedIncidentTypes field.",
    "declaration_title": "Title for the disaster",
    "tribal_request": "Denotes that a declaration request was submitted "
        "directly to the President, independently of a state, by a Tribal "
        "Nation.",
    "ih_program_declared": "Denotes whether the Individuals and Households "
        "program was declared for this disaster.",
    "ia_program_declared": "Denotes whether the Individual Assistance "
        "program was declared for this disaster.",
    "pa_program_declared": "Denotes whether the Public Assistance program "
        "was declared for this disaster.",
    "hm_program_declared": "Denotes whether the Hazard Mitigation program "
        "was declared for this disaster.",
    "incident_begin_date": "Date the incident itself began",
    "incident_end_date": "Date the incident itself ended",
    "disaster_closeout_date": "Date all financial transactions for all "
        "programs are completed",
    "declaration_request_number": "Number assigned to the declaration "
        "request",
    "declaration_request_date": "The date when the declaration request was "
        "made",
    "last_ia_filing_date": "Last date when IA requests can be filed. Data "
        "available after 1998 only. The date only applies if IA has been "
        "approved for the disaster.",
    "incident_id": "Unique identifier for an incident. Incidents are events "
        "that may or may not become declared disasters.",
    "region": "Number (1-10) used to represent the FEMA region where the "
        "disaster occurred.",
    "designated_incident_types": "A comma-separated list of incident types "
        "designated for the disaster. The primary incident type is "
        "described in the incidentType field.",
    "last_refresh": "Date the record was last updated in the API data store",
    "hash": "MD5 Hash of the fields and values of the record",
}
# FEMA's code list in its description of designatedIncidentTypes.
QUOTE_INCIDENT_CODES = (
    "Codes are: 0: Not applicable; 1: Explosion; 2: Straight-Line Winds; "
    "3: Tidal Wave; 4: Tropical Storm; 5: Winter Storm; 8: Tropical "
    "Depression; A: Tsunami; B: Biological; C: Coastal Storm; D: Drought; "
    "E: Earthquake; F: Flood; G: Freezing; H: Hurricane; I: Terrorist; "
    "J: Typhoon; K: Dam/Levee Break; L: Chemical; M: Mud/Landslide; "
    "N: Nuclear; O: Severe Ice Storm; P: Fishing Losses; Q: Crop Losses; "
    "R: Fire; S: Snowstorm; T: Tornado; U: Civil Unrest; V: Volcanic "
    "Eruption; W: Severe Storm; X: Toxic Substances; Y: Human Cause; "
    "Z: Other"
)
INCIDENT_CODE_MEANINGS = dict(
    item.split(": ", 1)
    for item in QUOTE_INCIDENT_CODES.removeprefix("Codes are: ").split("; ")
)

# Sentences that the docs quote from a BLS page. www.bls.gov answers 403
# to a script. The sentences are in the Internet Archive copy of the page:
# https://web.archive.org/web/20261128035457/https://www.bls.gov/cew/classifications/areas/new-2024-connecticut-counties.htm
BLS_CT_NOTE_URL = (
    "https://www.bls.gov/cew/classifications/areas/"
    "new-2024-connecticut-counties.htm"
)
QUOTE_CT_REQUEST = (
    "In 2022, the State of Connecticut requested that The U.S. Census "
    "Bureau adopt its nine planning regions as county-equivalents."
)
QUOTE_CT_MAPPING = "There is no direct mapping between the old and new counties."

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

# The crosswalk rows. A retired Alaska code gets a target only where the
# designated area names one current TIGER county equivalent. Each other
# row has a NULL target and a reason. The 8 legacy Connecticut county
# codes have no target. These rows are published data. Do not change a
# row without a data rebuild.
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

# The sequential ramp of the count styles, pale orange to dark red.
HAZARD_SEQUENTIAL = [
    "#fff3e0", "#ffd8a8", "#ffab66", "#f57c20", "#c2410c", "#7f1d1d",
]
# One color per incident type for the categorical style.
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


def _style_asset_docs(breaks: dict) -> list:
    """The style asset entries. Each count in a description comes from
    ``breaks`` (see ``_measured_breaks``)."""

    occurring = breaks["occurring_incident_types"]
    n_colored = sum(1 for t in occurring if t in INCIDENT_COLORS)
    incident_text = (
        f"One color for each of the {n_colored} incident types that occur "
        "in the column."
    )
    if n_colored < len(occurring):
        incident_text += (
            f" {len(occurring) - n_colored} more types share one gray."
        )
    return [
        {"file": "declarations-since-2000-excl-biological.json",
         "title": "Declarations since 2000 (excluding COVID-19)",
         "default": True, "description": (
             "Count of distinct disaster numbers per county since 2000, "
             "without incident_type 'Biological' "
             "(declarations_since_2000_excl_biological). Sequential "
             "orange-red at quantile breaks."
         )},
        {"file": "declarations-since-2000-incl-biological.json",
         "title": "Declarations since 2000 (including COVID-19)",
         "default": False, "description": (
             "The same count with incident_type 'Biological' "
             "(declarations_since_2000). "
             f"{breaks['covid_delta_mode_count']:,} of "
             f"{breaks['covid_delta_total']:,} rollup rows are higher by "
             f"{breaks['covid_delta_mode']} than in the default style."
         )},
        {"file": "most-frequent-hazard.json",
         "title": "Most frequent hazard (excluding COVID-19)",
         "default": False, "description": (
             "Categorical: the incident type with the most distinct "
             "disaster numbers per county, without 'Biological' "
             "(most_frequent_incident_type_excl_biological). "
             f"{incident_text}"
         )},
        {"file": "years-since-last-declaration.json",
         "title": "Years since last declaration (excluding COVID-19)",
         "default": False, "description": (
             "Years from the latest declaration of the county to "
             "fema:as_of, without 'Biological' "
             "(years_since_last_declaration_excl_biological). Reversed "
             "orange-red at quantile breaks: the lowest value has the "
             "darkest color."
         )},
        {"file": "recent-declarations-12mo.json",
         "title": "Declared in the last 12 months (excluding COVID-19)",
         "default": False, "description": (
             "Count of distinct disaster numbers in the 365 days before "
             "fema:as_of, without 'Biological' "
             "(declarations_last_12mo_excl_biological). Sequential "
             "orange-red at quantile breaks."
         )},
        {"file": "hurricanes-only.json", "title": "Hurricane declarations",
         "default": False, "description": (
             "Count of distinct disaster numbers with incident_type "
             "'Hurricane' per county (hurricanes_count). Sequential "
             "orange-red at quantile breaks."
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

    facts = _measure_docs(data_path, rollup_path, crosswalk_df, breaks, as_of)
    columns = _raw_table_columns(stats, facts)
    vintage_date = stats["date_max"]

    extra_assets = {
        "crosswalk": stac_lib.data_asset(
            crosswalk_path,
            "Connecticut/Alaska-to-TIGER GEOID crosswalk",
            row_count=len(crosswalk_df),
            description=_crosswalk_asset_description(facts),
            primary_geometry=None, key="crosswalk",
        )[1],
        "county-rollup": stac_lib.data_asset(
            rollup_path,
            "County rollup, joined to TIGER county geometry (GeoParquet)",
            row_count=rollup_stats["n_rollup_counties"],
            description=_rollup_asset_description(facts),
            primary_geometry="geometry", key="county-rollup",
        )[1],
    }
    extra_assets["crosswalk"]["table:columns"] = _crosswalk_columns()
    extra_assets["county-rollup"]["table:columns"] = _rollup_table_columns(facts)

    stac_lib.write_collection(
        sub_catalog=SUB_CATALOG,
        collection_id=COLLECTION_ID,
        title="FEMA disaster declarations",
        description=_description(stats, facts),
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
        data_description=_data_description(),
        primary_geometry=None,
        extra_assets=extra_assets,
        pmtiles_path=pmtiles_path,
        pmtiles_title="FEMA disaster declarations, county rollup PMTiles (layer: counties)",
        pmtiles_description=_pmtiles_description(),
        styles=_style_asset_docs(breaks),
        thumbnail_description=_thumbnail_description(breaks),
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

    body = _readme_body(stats, facts)
    readme_lib.write_readme(SUB_CATALOG, COLLECTION_ID, body)
    _write_agents_md(stats, rollup_stats, crosswalk_df, facts)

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
    """Regenerate README.md and AGENTS.md with no network call and no rebuild.

    Run: python3 tools/build_fema.py --docs-only
    """
    coll = json.loads((COLL_DIR / "collection.json").read_text())
    data_path = COLL_DIR / f"{COLLECTION_ID}.parquet"
    rollup_path = COLL_DIR / f"{COLLECTION_ID}_county_rollup.parquet"
    stats = _measure(pd.read_parquet(data_path))
    as_of = dt.date.fromisoformat(coll["fema:as_of"])
    crosswalk_df = _build_crosswalk()
    breaks = _measured_breaks(pd.read_parquet(rollup_path, columns=[
        "county_geoid", "declarations_since_2000",
        "declarations_since_2000_excl_biological",
        "declarations_last_12mo_excl_biological",
        "years_since_last_declaration_excl_biological",
        "hurricanes_count", "most_frequent_incident_type_excl_biological",
    ]))
    facts = _measure_docs(data_path, rollup_path, crosswalk_df, breaks, as_of)
    rollup_stats = {
        "n_ak_resolved_rows": coll["fema:ak_resolved_rows"],
        "n_statewide_fanout_rows": coll["fema:statewide_fanout_rows"],
        "n_dedup_removed": coll["fema:rollup_dedup_removed"],
        "n_rollup_counties": facts["rollup_rows"],
    }
    body = _readme_body(stats, facts)
    readme_lib.write_readme(SUB_CATALOG, COLLECTION_ID, body)
    _write_agents_md(stats, rollup_stats, crosswalk_df, facts)
    # The description text has the same generator as the README intro.
    description = _description(stats, facts)
    if coll.get("description") != description:
        coll["description"] = description
        (COLL_DIR / "collection.json").write_text(
            json.dumps(coll, indent=2, ensure_ascii=False) + "\n"
        )
    log(COLLECTION_ID, "README.md/AGENTS.md regenerated (docs-only; no network, no rebuild)")


def _declared_crs(path: Path) -> tuple[str, str]:
    """The CRS that a GeoParquet file declares, as (name, 'AUTHORITY:code').

    GeoParquet sets OGC:CRS84 as the CRS of a column that declares none.
    """
    import pyarrow.parquet as pq

    geo = json.loads(pq.read_schema(path).metadata[b"geo"])
    crs = geo["columns"][geo["primary_column"]].get("crs")
    if crs is None:
        return "WGS 84", "OGC:CRS84"
    ident = crs.get("id") or {}
    return crs.get("name", ""), f"{ident.get('authority')}:{ident.get('code')}"


def _run_doc_sql(sql: str) -> list:
    """Run a documented query on the local copy of the catalog.

    The docs print the published URL. This function replaces that URL
    prefix with the local directory and runs the same text. A stated
    result is then the output of the printed query.
    """
    import duckdb

    con = duckdb.connect()
    con.execute("LOAD spatial")
    try:
        return con.execute(
            sql.replace(f"{PUBLIC_BASE}/", f"{stac_lib.CATALOG}/")
        ).fetchall()
    finally:
        con.close()


def _measure_docs(
    data_path: Path, rollup_path: Path, crosswalk_df: pd.DataFrame,
    breaks: dict, as_of: dt.date,
) -> dict:
    """Measure the facts that the published docs state.

    The function reads the local declarations table and the local county
    rollup. It makes no network call.
    """
    import duckdb

    con = duckdb.connect()
    con.execute("LOAD spatial")
    con.execute(f"CREATE VIEW d AS SELECT * FROM read_parquet('{data_path}')")
    con.execute(f"CREATE VIEW r AS SELECT * FROM read_parquet('{rollup_path}')")
    con.register("x", crosswalk_df)
    one = lambda sql: con.execute(sql).fetchone()
    rows = lambda sql: con.execute(sql).fetchall()

    rollup_rows, n_geom, n_codes = one(
        "SELECT count(*), count(geometry), count(DISTINCT county_geoid) FROM r"
    )
    n_states = one("SELECT count(DISTINCT state) FROM d")[0]
    states_no_tiger = [s for (s,) in rows("""
        SELECT DISTINCT state FROM d WHERE fips_state_code NOT IN (
          SELECT left(county_geoid, 2) FROM r WHERE geometry IS NOT NULL)
        ORDER BY 1
    """)]
    (n_statewide_place_other, n_tribal_place_0, n_county_formula,
     n_county) = one("""
        SELECT count(*) FILTER (WHERE area_scope = 'statewide' AND place_code != '0'),
               count(*) FILTER (WHERE area_scope = 'tribal' AND place_code = '0'),
               count(*) FILTER (WHERE area_scope = 'county'
                                AND place_code = '99' || fips_county_code),
               count(*) FILTER (WHERE area_scope = 'county')
        FROM d
    """)
    biological = rows("""
        SELECT declaration_type, count(DISTINCT disaster_number),
               min(declaration_date), max(declaration_date)
        FROM d WHERE incident_type = 'Biological' GROUP BY 1 ORDER BY 1
    """)
    n_covid_mismatch = one("""
        SELECT count(DISTINCT disaster_number) FROM d
        WHERE (incident_type = 'Biological')
              != (declaration_title ILIKE '%COVID-19%')
    """)[0]
    unmatched = rows("""
        SELECT d.state, count(DISTINCT d.county_geoid), min(d.county_geoid),
               max(d.county_geoid), count(*), max(d.declaration_date),
               list(DISTINCT d.designated_area ORDER BY d.designated_area)
        FROM d JOIN r ON r.county_geoid = d.county_geoid
        WHERE r.geometry IS NULL
        GROUP BY d.state, d.fips_state_code ORDER BY d.fips_state_code
    """)
    no_own_rows = rows("""
        SELECT county_geoid, NAMELSAD, declarations_total, declarations_since_2000
        FROM r WHERE geometry IS NOT NULL AND county_geoid NOT IN (
          SELECT county_geoid FROM d WHERE county_geoid IS NOT NULL)
        ORDER BY 1
    """)
    ct_regions = one("""
        SELECT count(*), min(county_geoid), max(county_geoid),
               max(declarations_since_2000)
        FROM r WHERE county_geoid LIKE '09%' AND geometry IS NOT NULL
    """)
    ct_legacy = one("""
        SELECT count(*), min(county_geoid), max(county_geoid),
               min(declarations_since_2000), max(declarations_since_2000)
        FROM r WHERE county_geoid LIKE '09%' AND geometry IS NULL
    """)
    ct_last, n_ct_rows_with_geometry_code = one("""
        SELECT max(declaration_date), count(*) FILTER (WHERE county_geoid IN (
                 SELECT county_geoid FROM r WHERE geometry IS NOT NULL))
        FROM d WHERE fips_state_code = '09' AND area_scope = 'county'
    """)
    n_zero_default = one("""
        SELECT count(*) FROM r WHERE geometry IS NOT NULL
          AND declarations_since_2000_excl_biological = 0
    """)[0]
    ak = crosswalk_df[crosswalk_df["quirk"] == "ak_retired_code"]
    ak_codes = sorted(set(ak["fips_state_code"] + ak["fips_county_code"]))
    ak_list = ", ".join(f"'{c}'" for c in ak_codes)
    ak_last, n_ak_rows = one(
        f"SELECT max(declaration_date), count(*) FROM d "
        f"WHERE county_geoid IN ({ak_list})"
    )
    tribal_request = rows("""
        SELECT area_scope, count(*), count(*) FILTER (WHERE tribal_request)
        FROM d GROUP BY 1 ORDER BY 1
    """)
    dup_states = rows("""
        WITH g AS (
          SELECT state, disaster_number, county_geoid, count(*) AS n
          FROM d WHERE area_scope = 'county'
          GROUP BY ALL HAVING count(*) > 1)
        SELECT state, count(*), sum(n - 1) FROM g
        GROUP BY 1 ORDER BY 3 DESC, 1 LIMIT 3
    """)
    dup_top_geoid = one("""
        SELECT county_geoid FROM d WHERE area_scope = 'county'
        GROUP BY 1 ORDER BY count(*) - count(DISTINCT disaster_number) DESC, 1
        LIMIT 1
    """)[0]
    incident_codes = rows("""
        SELECT trim(code), count(*) FROM (
          SELECT unnest(string_split(designated_incident_types, ',')) AS code
          FROM d)
        GROUP BY 1 ORDER BY 2 DESC, 1
    """)
    n_incident_codes_null = one(
        "SELECT count(*) FROM d WHERE designated_incident_types IS NULL"
    )[0]
    con.close()

    broken = []
    if n_codes != rollup_rows:
        broken.append("county_geoid is not unique in the rollup")
    if sum(u[1] for u in unmatched) != rollup_rows - n_geom:
        broken.append("a rollup row with no geometry has no declarations row")
    if n_statewide_place_other or n_tribal_place_0:
        broken.append("place_code '0' no longer marks the statewide rows")
    if n_covid_mismatch:
        broken.append(
            f"{n_covid_mismatch} disaster(s) are Biological without COVID-19 "
            "in the title, or the reverse. The style titles name COVID-19."
        )
    if ct_regions[3] != 0 or n_ct_rows_with_geometry_code:
        broken.append(
            "a Connecticut code with geometry has declarations since 2000. "
            "The docs describe a false zero for these rows."
        )
    if broken:
        raise SystemExit("assumption broken: " + " | ".join(broken))

    crs_name, crs_code = _declared_crs(rollup_path)
    return {
        "rollup_rows": rollup_rows, "n_geom": n_geom,
        "n_null_geom": rollup_rows - n_geom, "n_states": n_states,
        "states_no_tiger": states_no_tiger,
        "n_county_formula": n_county_formula, "n_county": n_county,
        "biological": biological, "unmatched": unmatched,
        "no_own_rows": no_own_rows, "ct_regions": ct_regions,
        "ct_legacy": ct_legacy, "ct_last": ct_last,
        "n_zero_default": n_zero_default,
        "first_break": breaks["since2000_nb_edges"][1][0],
        "ak_codes": ak_codes, "ak_last": ak_last, "n_ak_rows": n_ak_rows,
        "n_ak_combos": len(ak),
        "n_ak_resolved": int(ak["tiger_geoid"].notna().sum()),
        "n_ct_crosswalk": int((crosswalk_df["quirk"] == "ct_legacy_county").sum()),
        "tribal_request": tribal_request, "dup_states": dup_states,
        "dup_top_geoid": dup_top_geoid, "incident_codes": incident_codes,
        "n_incident_codes_null": n_incident_codes_null,
        "crs_name": crs_name, "crs_code": crs_code, "as_of": as_of,
        "breaks": breaks,
    }


def _number(value) -> str:
    """A break value with no trailing '.0'."""
    return f"{value:g}"


# --- styles-only -------------------------------------------------------------
def styles_only() -> None:
    """Rebuild the map styles, the thumbnail and their collection.json
    entries from the local county rollup. No network call, no PMTiles
    rebuild.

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


def _incident_code_text(facts: dict) -> str:
    """The codes that occur in designated_incident_types, with FEMA's meaning."""
    return "; ".join(
        f"{code}: {INCIDENT_CODE_MEANINGS.get(code, 'not in FEMA code list')}"
        for code, _n in facts["incident_codes"]
    )


def _raw_table_columns(stats: dict, facts: dict) -> list:
    no_tiger = ", ".join(facts["states_no_tiger"])
    notes = {
        "disaster_number": "Not unique in this table: one row per "
            "designated area.",
        "state": f"{facts['n_states']} distinct values. The county rollup "
            f"has no row with geometry for {no_tiger}.",
        "fips_county_code": "'000' is on statewide rows and on tribal-area "
            "rows. See area_scope.",
        "place_code": "'0' on each statewide row. '99' + fips_county_code "
            f"on {facts['n_county_formula']:,} of {facts['n_county']:,} "
            "county rows.",
        "incident_type": "One value per disaster_number.",
        "tribal_request": "Not the test for a tribal area. See area_scope.",
        "designated_incident_types": f"FEMA's code list gives these "
            f"meanings for the codes in this table, most frequent first: "
            f"{_incident_code_text(facts)}. NULL on "
            f"{facts['n_incident_codes_null']:,} rows.",
    }
    derived = {
        "county_geoid": "Derived. fips_state_code + fips_county_code where "
            "area_scope = 'county', else NULL. FEMA's code as published: "
            "the crosswalk asset is not applied here.",
        "area_scope": "Derived. 'county' (fips_county_code is not '000'), "
            "'statewide' (fips_county_code '000' and designated_area "
            "'Statewide') or 'tribal' (fips_county_code '000' and another "
            "designated_area).",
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

    def describe(name: str) -> str:
        if name in derived:
            return derived[name]
        text = f"FEMA: \"{FEMA_FIELDS[name]}\""
        return f"{text} {notes[name]}" if name in notes else text

    return [
        {"name": name, "type": type_map[name], "description": describe(name)}
        for name in RAW_COLUMN_ORDER
    ]


def _rollup_table_columns(facts: dict) -> list:
    vintage = tiger_lib.tiger_vintage()
    crs = f"{facts['crs_name']} ({facts['crs_code']})"
    descriptions = {
        "county_geoid": "County code, unique in this file. It is the "
            "county_geoid of the declarations table, or the tiger_geoid of "
            "the crosswalk asset where the crosswalk has one. A statewide "
            f"declaration adds each TIGER/Line {vintage} county GEOID of "
            "the state.",
        "declarations_total": "Derived. Count of distinct disaster_number, "
            "all dates. A statewide declaration counts for each county of "
            "the state. Tribal-area rows are not counted.",
        "declarations_total_excl_biological": "Derived. The same count "
            "without incident_type 'Biological'.",
        "declarations_since_2000": "Derived. Count of distinct "
            "disaster_number with declaration_date on or after 2000-01-01.",
        "declarations_since_2000_excl_biological": "Derived. The same "
            "count without incident_type 'Biological'. The default map "
            "style uses this column.",
        "declarations_last_12mo": "Derived. Count of distinct "
            "disaster_number with declaration_date in the 365 days before "
            f"fema:as_of ({facts['as_of'].isoformat()}), the latest "
            "last_refresh date of the declarations table.",
        "declarations_last_12mo_excl_biological": "Derived. The same count "
            "without incident_type 'Biological'.",
        "last_declaration_date": "Derived. Latest declaration_date.",
        "last_declaration_date_excl_biological": "Derived. Latest "
            "declaration_date without incident_type 'Biological'.",
        "years_since_last_declaration": "Derived. Days from "
            "last_declaration_date to fema:as_of, divided by 365.25, 2 "
            "decimals.",
        "years_since_last_declaration_excl_biological": "Derived. The same "
            "value from last_declaration_date_excl_biological.",
        "most_frequent_incident_type": "Derived. The incident_type with "
            "the most distinct disaster_number values. The first type in "
            "alphabetical order wins a tie.",
        "most_frequent_incident_type_excl_biological": "Derived. The same "
            "value without incident_type 'Biological'.",
        "hurricanes_count": "Derived. Count of distinct disaster_number "
            "with incident_type 'Hurricane'.",
        "floods_count": "Derived. Count of distinct disaster_number with "
            "incident_type 'Flood'.",
        "NAMELSAD": f"The NAMELSAD of the TIGER/Line {vintage} county "
            "feature.",
        "geometry": f"Derived. TIGER/Line {vintage} county polygon, joined "
            f"on county_geoid. The file declares the CRS as {crs}. NULL on "
            f"{facts['n_null_geom']} rows, where TIGER/Line {vintage} has "
            "no county with the code.",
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
        "NAMELSAD": "string", "geometry": "geometry", "bbox": "struct",
    }
    return [
        {"name": name, "type": type_map[name], "description": descriptions[name]}
        for name in type_map
    ]


def _crosswalk_columns() -> list:
    return [
        {"name": "fips_state_code", "type": "string",
         "description": "FEMA's fips_state_code."},
        {"name": "fips_county_code", "type": "string",
         "description": "FEMA's fips_county_code: a retired Alaska code or "
             "a Connecticut legacy county code."},
        {"name": "designated_area", "type": "string",
         "description": "FEMA's designated_area that the row applies to. "
             "NULL on a Connecticut row, which applies to each "
             "designated_area of the code."},
        {"name": "quirk", "type": "string",
         "description": "'ct_legacy_county' or 'ak_retired_code'."},
        {"name": "tiger_geoid", "type": "string",
         "description": "The TIGER/Line county GEOID that the county "
             "rollup uses for the row. NULL where the builder sets none."},
        {"name": "tiger_name", "type": "string",
         "description": "The name of that TIGER county, or NULL."},
        {"name": "note", "type": "string",
         "description": "The reason that the builder's author wrote for "
             "the row. It is not FEMA text."},
    ]


def _data_description() -> str:
    return (
        "FEMA's table with snake_case column names and two derived "
        "columns, county_geoid and area_scope. No geometry."
    )


def _crosswalk_asset_description(facts: dict) -> str:
    return (
        f"{facts['n_ct_crosswalk']} Connecticut legacy county codes and "
        f"{facts['n_ak_combos']} combinations of a retired Alaska code and "
        f"a designated_area. {facts['n_ak_resolved']} Alaska rows have a "
        "tiger_geoid, which the county rollup uses. Each other row has a "
        "NULL tiger_geoid."
    )


def _rollup_asset_description(facts: dict) -> str:
    return (
        "Derived. One row per county code: counts of distinct disaster "
        "numbers (all dates, since 2000, last 365 days), the latest "
        "declaration date and the most frequent incident type, each with "
        "and without incident_type 'Biological', plus Hurricane and Flood "
        "counts. A statewide declaration counts for each TIGER county of "
        "the state. Tribal-area rows (area_scope = 'tribal') are not "
        f"counted. {facts['rollup_rows']:,} rows, {facts['n_geom']:,} with "
        f"TIGER/Line {tiger_lib.tiger_vintage()} county geometry. The "
        f"geometry column declares {facts['crs_name']} "
        f"({facts['crs_code']}). Source of the PMTiles and of the map "
        "styles."
    )


def _pmtiles_description() -> str:
    return (
        "Vector tiles of the county rollup rows that have geometry, with "
        "the properties that the map styles use."
    )


def _thumbnail_description(breaks: dict) -> str:
    default = next(s for s in _style_asset_docs(breaks) if s["default"])
    return (
        f"County choropleth rendered from the default style, "
        f"\"{default['title']}\", and the county rollup."
    )


def _description(stats: dict, facts: dict) -> str:
    body = (
        f"FEMA's [OpenFEMA Disaster Declarations Summaries v2]"
        f"({DATASET_PAGE}): {stats['row_count']:,} rows, "
        f"{stats['n_disasters']:,} distinct disaster numbers, declaration "
        f"dates {stats['date_min'].isoformat()} to "
        f"{stats['date_max'].isoformat()}. FEMA's dataset page says: "
        f"\"{QUOTE_DATASET}\" The collection adds a derived county rollup "
        f"({facts['rollup_rows']:,} rows, {facts['n_geom']:,} with "
        f"[us-census-tiger]({tiger_catalog_url()}) county geometry) that "
        f"counts declarations with and without the Biological incident "
        f"type, and a crosswalk for retired Alaska and Connecticut codes. Read "
        f"[AGENTS.md](AGENTS.md) for the `000` county code, the duplicate "
        f"county rows, the codes with no TIGER county, the false zero on "
        f"Connecticut and the CRS of the rollup."
    )
    return meta_lib.render_description(
        meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID), body,
    )


def _bea_latest_year() -> int:
    """The last year of the BEA collection's temporal extent."""
    coll = json.loads((BEA_COLL_DIR / "collection.json").read_text())
    return int(coll["extent"]["temporal"]["interval"][0][1][:4])


def _connecticut_text(facts: dict) -> str:
    n_regions, region_lo, region_hi, _max = facts["ct_regions"]
    n_legacy, legacy_lo, legacy_hi, legacy_min, legacy_max = facts["ct_legacy"]
    return (
        f"The rollup has {n_regions} Connecticut rows with geometry "
        f"(`{region_lo}` to `{region_hi}`). Each has "
        f"`declarations_since_2000 = 0`, and the default style draws a "
        f"value below {_number(facts['first_break'])} in its lowest class. "
        f"That 0 is false. FEMA's Connecticut county rows use other codes "
        f"(`{legacy_lo}` to `{legacy_hi}`): {n_legacy} rollup rows with no "
        f"geometry and a `declarations_since_2000` of {legacy_min} to "
        f"{legacy_max}. The latest of FEMA's Connecticut county rows has "
        f"the declaration date {facts['ct_last'].isoformat()}. For a "
        f"Connecticut count, read the rows with no geometry."
    )


def _readme_body(stats: dict, facts: dict) -> str:
    decl_type_rows = "\n".join(
        f"| `{t}` | {c:,} |" for t, c in stats["by_declaration_type"].items()
    )
    incident_rows = "\n".join(
        f"| {t} | {c:,} | {stats['by_incident_type_disasters'][t]:,} |"
        for t, c in sorted(
            stats["by_incident_type"].items(), key=lambda kv: -kv[1]
        )[:10]
    )
    top_sql = f"""SELECT county_geoid, NAMELSAD, declarations_since_2000_excl_biological
FROM read_parquet('{ROLLUP_URL}')
ORDER BY declarations_since_2000_excl_biological DESC, county_geoid
LIMIT 5;"""
    top_result = ", ".join(
        f"{name} (`{geoid}`) {n}" for geoid, name, n in _run_doc_sql(top_sql)
    )
    bea_year = _bea_latest_year()
    no_tiger = ", ".join(f"`{s}`" for s in facts["states_no_tiger"])
    return f"""
FEMA's [OpenFEMA Disaster Declarations Summaries v2]({DATASET_PAGE}):
**{stats['row_count']:,} rows**, **{stats['n_disasters']:,} distinct
disaster numbers**, declaration dates **{stats['date_min'].isoformat()}**
to **{stats['date_max'].isoformat()}**. FEMA's dataset page says:
"{QUOTE_DATASET}" The collection adds a derived county rollup with
geometry and a crosswalk for retired Alaska and Connecticut codes. Read
[AGENTS.md](AGENTS.md) before a count or a join. It covers the `000`
county code, the duplicate county rows, the codes with no TIGER county
and the CRS of the rollup.

## What a row is

One row per disaster number and designated area. FEMA describes
`declaration_type` as: "{FEMA_FIELDS['declaration_type']}"

| `declaration_type` | Rows |
|---|---:|
{decl_type_rows}

## Top 10 incident types

Sorted by rows. One disaster number can have many rows, so the two
counts differ.

| `incident_type` | Rows | Distinct disaster numbers |
|---|---:|---:|
{incident_rows}

`fema:by_incident_type` in [collection.json](collection.json) has each
type.

## `fips_county_code = '000'`

`000` is on {stats['by_scope'].get('statewide', 0):,} rows with
`designated_area = 'Statewide'` and on
{stats['by_scope'].get('tribal', 0):,} rows with another
`designated_area`. The derived `area_scope` column separates them:
`county`, `statewide` or `tribal`. `county_geoid` is NULL on `statewide`
and `tribal` rows.
{readme_lib.claim_check(
    "fema-county-000-split",
    f"SELECT fips_county_code, area_scope, designated_area, count(*) FROM "
    f"read_parquet('{DATA_URL}') WHERE (fips_county_code = '000') != "
    "(area_scope IN ('statewide', 'tribal')) OR (area_scope = 'statewide') "
    "!= (fips_county_code = '000' AND designated_area = 'Statewide') "
    "GROUP BY 1, 2, 3 LIMIT 10;",
)}
{readme_lib.claim_check(
    "fema-county-geoid-null-for-noncounty",
    f"SELECT disaster_number, designated_area, area_scope, county_geoid "
    f"FROM read_parquet('{DATA_URL}') WHERE (area_scope != 'county' AND "
    "county_geoid IS NOT NULL) OR (area_scope = 'county' AND county_geoid "
    "IS NULL) LIMIT 10;",
)}

## Quick Start

```sql
INSTALL httpfs; LOAD httpfs;
SELECT disaster_number, declaration_title, incident_type, declaration_date,
       state, designated_area
FROM read_parquet('{DATA_URL}')
WHERE incident_type = 'Hurricane'
ORDER BY declaration_date DESC
LIMIT 10;
```

## County rollup and map

`{COLLECTION_ID}_county_rollup.parquet` has {facts['rollup_rows']:,}
rows, one per county code. {facts['n_geom']:,} rows have TIGER/Line
{tiger_lib.tiger_vintage()} county geometry. The file counts distinct
disaster numbers per county, with and without
`incident_type = 'Biological'`. A statewide declaration counts for each
TIGER county of the state. Rows with `area_scope = 'tribal'` are not
counted. The geometry column declares {facts['crs_name']}
({facts['crs_code']}), not OGC:CRS84. The rollup is the source of the
PMTiles and of the map styles in the table below.

```sql
{top_sql}
```

Result: {top_result}.

**Connecticut shows a false zero on the map.** {_connecticut_text(facts)}
{readme_lib.claim_check(
    "fema-connecticut-rows-with-geometry-are-zero",
    f"SELECT county_geoid, declarations_since_2000 FROM "
    f"read_parquet('{ROLLUP_URL}') WHERE county_geoid LIKE '09%' AND "
    "(geometry IS NULL) = (declarations_since_2000 = 0) LIMIT 10;",
)}

## Suggested uses

{meta_lib.render_suggested_uses(meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID))}

## Declarations joined to county income

[`economy/bea_regional_accounts`](../../economy/bea_regional_accounts/README.md)
has per capita personal income by county code. Read both agent guides
before a join on the code.

```sql
WITH hazards AS (
  SELECT county_geoid, declarations_since_2000_excl_biological
  FROM read_parquet('{ROLLUP_URL}')
),
income AS (
  SELECT geoid, value AS per_capita_income
  FROM read_parquet('{BEA_DATA_URL}')
  WHERE "table" = 'CAINC1' AND line_code = '3' AND geo_level = 'county'
    AND year = {bea_year}
)
SELECT h.county_geoid, h.declarations_since_2000_excl_biological, i.per_capita_income
FROM hazards h JOIN income i ON i.geoid = h.county_geoid
ORDER BY h.declarations_since_2000_excl_biological DESC
LIMIT 10;
```

## Limitations

- The table records declarations and the programs declared. It has no
  column for damage, cost or deaths.
- FEMA's dataset page says: "{QUOTE_PARTIAL}"
- {facts['n_null_geom']} rollup rows have a code with no TIGER/Line
  {tiger_lib.tiger_vintage()} county and a NULL geometry. AGENTS.md lists
  them by state.
- The rollup has no row with geometry for the `state` values
  {no_tiger}.
""".strip()


def _unmatched_rows(facts: dict) -> str:
    lines = []
    for state, n, lo, hi, n_rows, last, areas in facts["unmatched"]:
        codes = f"`{lo}`" if lo == hi else f"`{lo}` to `{hi}`"
        names = (
            ", ".join(areas) if len(areas) <= 2 else f"{len(areas)} names"
        )
        lines.append(
            f"| `{state}` | {n} | {codes} | {n_rows:,} | {last.isoformat()} "
            f"| {names} |"
        )
    return "\n".join(lines)


def _write_agents_md(
    stats: dict, rollup_stats: dict, crosswalk_df: pd.DataFrame, facts: dict,
) -> None:
    vintage = tiger_lib.tiger_vintage()
    scope_rows = "\n".join(
        f"| `{scope}` | {n:,} | {n_request:,} |"
        for scope, n, n_request in facts["tribal_request"]
    )
    dup_text = ", ".join(
        f"`{state}` {groups:,} groups and {int(extra):,} rows"
        for state, groups, extra in facts["dup_states"]
    )
    dup_sql = f"""SELECT count(*) AS n_rows, count(DISTINCT disaster_number) AS declarations
FROM read_parquet('{DATA_URL}')
WHERE county_geoid = '{facts['dup_top_geoid']}';"""
    dup_rows, dup_declarations = _run_doc_sql(dup_sql)[0]
    bio_total = sum(n for _t, n, _a, _b in facts["biological"])
    bio_types = " and ".join(
        f"{n} `{t}`" for t, n, _a, _b in facts["biological"]
    )
    bio_first = min(a for _t, _n, a, _b in facts["biological"])
    bio_last = max(b for _t, _n, _a, b in facts["biological"])
    delta_sql = f"""SELECT declarations_since_2000 - declarations_since_2000_excl_biological
         AS biological_declarations,
       count(*) AS rollup_rows
FROM read_parquet('{ROLLUP_URL}')
GROUP BY 1 ORDER BY 1;"""
    delta_rows = "\n".join(
        f"| {delta} | {n:,} |" for delta, n in _run_doc_sql(delta_sql)
    )
    no_own_rows = "\n".join(
        f"| `{geoid}` | {name} | {total} | {since} |"
        for geoid, name, total, since in facts["no_own_rows"]
    )
    ak_codes = ", ".join(f"`{c}`" for c in facts["ak_codes"])
    no_tiger = ", ".join(f"`{s}`" for s in facts["states_no_tiger"])
    crs_checks = "\n".join([
        readme_lib.crs_claim_check(
            "fema-rollup-declared-crs", [ROLLUP_URL], facts["crs_code"],
        ),
        readme_lib.claim_check(
            "fema-setcrs-keeps-coordinates",
            f"SELECT county_geoid FROM read_parquet('{ROLLUP_URL}') WHERE "
            "ST_AsWKB(geometry) != ST_AsWKB(ST_SetCRS(geometry, "
            "'OGC:CRS84')) LIMIT 10;",
        ),
    ])
    text = f"""# Agent guide: FEMA disaster declarations

FEMA's OpenFEMA Disaster Declarations Summaries v2 table, a derived
county rollup with geometry and a crosswalk for retired Alaska and
Connecticut codes.
Row counts and the date range are in [collection.json](collection.json).

| File | URL |
|---|---|
| Declarations, no geometry | `{DATA_URL}` |
| County rollup, with geometry | `{ROLLUP_URL}` |
| Crosswalk | `{CROSSWALK_URL}` |

## Keys

| Column | Use |
|---|---|
| `disaster_number` | FEMA's number of the declaration. Not unique in the declarations table: one row per designated area. |
| `area_scope` | Derived: `county`, `statewide` or `tribal`. |
| `county_geoid` (declarations) | `fips_state_code` + `fips_county_code` where `area_scope = 'county'`, else NULL. It is FEMA's code, and it is not always a [us-census-tiger]({tiger_catalog_url()}) county GEOID. |
| `county_geoid` (rollup) | Unique. The same code, or the crosswalk's `tiger_geoid` where the crosswalk has one. |

## `fips_county_code = '000'`: statewide or tribal

FEMA describes `fipsCountyCode` as: "{FEMA_FIELDS['fips_county_code']}"

In this table `000` is on two kinds of row. A `statewide` row has
`designated_area = 'Statewide'` and `place_code = '0'`. A `tribal` row
has another `designated_area` and another `place_code`.

| `area_scope` | Rows | Rows with `tribal_request` |
|---|---:|---:|
{scope_rows}

`tribal_request` is not the test for a tribal area. FEMA describes it
as: "{FEMA_FIELDS['tribal_request']}" Use `area_scope = 'tribal'`.
{readme_lib.claim_check(
    "fema-place-code-0-marks-statewide",
    f"SELECT area_scope, place_code, count(*) FROM "
    f"read_parquet('{DATA_URL}') WHERE (area_scope = 'statewide') != "
    "(place_code = '0') GROUP BY 1, 2 LIMIT 10;",
)}

## Duplicate county rows

{stats['ne_group_count']:,} groups of (`disaster_number`, county code)
have more than one row. The rows of a group differ in `designated_area`
or `place_code`. They add
{stats['ne_extra_rows']:,} rows. The states with the most added rows:
{dup_text}. Count `DISTINCT disaster_number` per county. Do not count
rows:

```sql
{dup_sql}
```

Result: {dup_rows:,} rows, {dup_declarations:,} declarations.

## How the rollup counts

- It reads the `area_scope = 'county'` rows. It replaces the code with
  the crosswalk's `tiger_geoid` where the crosswalk has one
  ({rollup_stats['n_ak_resolved_rows']:,} rows).
- It adds each `statewide` declaration to each TIGER/Line {vintage}
  county of the state ({rollup_stats['n_statewide_fanout_rows']:,} added
  rows).
- It does not count the `tribal` rows.
- It counts distinct `disaster_number` per code.
- `declarations_last_12mo*` and `years_since_last_declaration*` count
  back from `fema:as_of` = `{facts['as_of'].isoformat()}`, the latest
  `last_refresh` date of the table.

### Biological declarations

The table has {bio_total} disaster numbers with
`incident_type = 'Biological'`: {bio_types}, declared
{bio_first.isoformat()} to {bio_last.isoformat()}. Each has "COVID-19"
in `declaration_title`, and no other disaster number does. The
`_excl_biological` columns leave them out. The difference per rollup
row:

```sql
{delta_sql}
```

Result:

| `biological_declarations` | `rollup_rows` |
|---:|---:|
{delta_rows}
{readme_lib.claim_check(
    "fema-biological-is-covid-19",
    f"SELECT DISTINCT disaster_number, incident_type, declaration_title "
    f"FROM read_parquet('{DATA_URL}') WHERE (incident_type = 'Biological') "
    "!= (declaration_title ILIKE '%COVID-19%') LIMIT 10;",
)}

## Codes with no TIGER county

{facts['n_null_geom']} rollup rows have a NULL `geometry`, because
TIGER/Line {vintage} has no county with their code. Filter
`geometry IS NOT NULL` before a map. By `state`:

| `state` | Codes | Code range | Rows in the declarations table | Latest `declaration_date` | `designated_area` |
|---|---:|---|---:|---|---|
{_unmatched_rows(facts)}

{len(facts['no_own_rows'])} rollup rows with geometry have no county row
of their code in the declarations table. Their counts come from
statewide declarations and from the crosswalk only:

| `county_geoid` | `NAMELSAD` | `declarations_total` | `declarations_since_2000` |
|---|---|---:|---:|
{no_own_rows}

- **Connecticut.** {_connecticut_text(facts)} The crosswalk has no
  target for the {facts['n_ct_crosswalk']} legacy codes. BLS's note [New
  2024 Connecticut Counties]({BLS_CT_NOTE_URL}) says:
  "{QUOTE_CT_REQUEST}" It also says: "{QUOTE_CT_MAPPING}"
- **Alaska.** The crosswalk covers {len(facts['ak_codes'])} retired
  codes ({ak_codes}) in {facts['n_ak_combos']} combinations of code and
  `designated_area`. {facts['n_ak_resolved']} combinations have a
  `tiger_geoid`. The rows of the other combinations stay under the
  retired code. The declarations table has {facts['n_ak_rows']:,} rows
  with one of these codes, the latest with the declaration date
  {facts['ak_last'].isoformat()}. The crosswalk's `note` column gives
  the builder author's reason for each row.
- **{no_tiger}.** The rollup has no row with geometry for these
  `state` values.
{readme_lib.claim_check(
    "fema-null-geometry-count",
    f"WITH t AS (SELECT count(*) - count(geometry) AS n FROM "
    f"read_parquet('{ROLLUP_URL}')) SELECT n FROM t WHERE n != "
    f"{facts['n_null_geom']};",
)}

## CRS

The rollup declares {facts['crs_name']} (`{facts['crs_code']}`), not
OGC:CRS84. DuckDB 1.5 and 2.0 read the column as
`GEOMETRY('{facts['crs_code']}')`. They read a GeoParquet column with no
declared CRS as `GEOMETRY('OGC:CRS84')`. `ST_Intersects` between the two
stops with a Binder Error. `ST_SetCRS(geometry, 'OGC:CRS84')` changes
the declared CRS and moves no coordinate, and the comparison then runs.
This query uses it:

```sql
INSTALL spatial; LOAD spatial;
SELECT county_geoid, NAMELSAD, ST_CRS(geometry) AS declared_crs
FROM read_parquet('{ROLLUP_URL}')
WHERE ST_Contains(ST_SetCRS(geometry, 'OGC:CRS84'),
                  ST_SetCRS(ST_Point(-118.24, 34.05), 'OGC:CRS84'));
```
{crs_checks}

## Recipes

The crosswalk rows that have a target:

```sql
SELECT fips_state_code, fips_county_code, designated_area, tiger_geoid, tiger_name, note
FROM read_parquet('{CROSSWALK_URL}')
WHERE tiger_geoid IS NOT NULL;
```

Tribal-area rows of one state. The rollup does not count them:

```sql
SELECT disaster_number, designated_area, declaration_date, incident_type
FROM read_parquet('{DATA_URL}')
WHERE area_scope = 'tribal' AND fips_state_code = '40'
ORDER BY declaration_date DESC
LIMIT 10;
```

## How this file was built

`tools/build_fema.py` downloads FEMA's full-file Parquet. It renames the
columns to snake_case and derives `county_geoid` and `area_scope`. It
builds the rollup as "How the rollup counts" describes, and joins it to
TIGER/Line {vintage} county geometry with
`tools/lib/tiger_join.write_joined_copy`.

## Related collections

- [us-census-tiger]({tiger_catalog_url()}): the source of the county
  geometry.
- [`economy/bea_regional_accounts`](../../economy/bea_regional_accounts/AGENTS.md):
  county income and GDP by `geoid`. This collection's README has a join.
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
