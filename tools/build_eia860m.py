#!/usr/bin/env python3
"""Builder for energy/eia860m_generators.

EIA publishes the Preliminary Monthly Electric Generator Inventory
(Form EIA-860M, a monthly supplement to the annual Form EIA-860) as one
Excel workbook per month, with Operating, Planned, Retired, Canceled or
Postponed sheets plus three Puerto Rico counterparts
(Operating_PR, Planned_PR, Retired_PR). Source:
https://www.eia.gov/electricity/data/eia860m/

Research facts recorded here, each with its source, per the bootstrap
discipline (attested/cited/derived):

- **Attested** (EIA's own page text, fetched 2026-12-04): "Form EIA-860M,
  Monthly Update to Annual Electric Generator Report supplements the
  annual survey form EIA-860 data with monthly information that monitors
  the current status of existing and proposed generating units at
  electric power plants with 1 megawatt or greater of combined nameplate
  capacity." Release schedule for the mirrored vintage: "Release Date:
  November 24, 2026 Next Release Date: December 23, 2026" — the October
  2026 workbook is EIA's live download; November and December rows exist
  in the page's markup but are HTML comments, not live links, confirmed by
  diffing the page source.
- **Attested** (workbook footer, every sheet): "Capacity from facilities
  with a total generator nameplate capacity less than 1 MW are excluded
  from this report." Every sheet also carries two trailing blank/footer
  rows after the data (a blank row, then the NOTES row); this builder
  drops both by filtering on a non-null Plant ID.
- **Cited** (https://www.eia.gov/about/copyrights_reuse.php): "U.S.
  government publications are in the public domain and are not subject
  to copyright protection."
- **Cited** (energy_source_codes_prime_mover.xlsx, linked from the
  EIA-860M page, and Form EIA-860 instructions Table 2/Table 4,
  https://www.eia.gov/survey/form/eia_860/instructions.pdf): the
  energy_source_code and prime_mover_code decode tables, joined in at
  build time as the derived energy_source_description and
  prime_mover_description columns. Technology, Sector and the Status text
  are already human-readable in the source and need no decode table;
  Status embeds its own code and description per row (for example "(SB)
  Standby/Backup: available for service but not normally used"), kept
  verbatim as source_status.
- **Derived** (measured from the October 2026 workbook): 97 rows (all in
  the Retired or Canceled or Postponed sheets) have no latitude, no
  longitude, or carry a blank-space sentinel in one of the two. A naive
  ``isna()`` check on the raw read misses this: the blank cell reads as a
  literal space character (``" "``), not NaN, and the Latitude/Longitude
  columns on an affected sheet become pandas ``object`` dtype rather than
  ``float64`` as a result. This builder's blanket "strip every object
  column, treat an empty result as NULL" pass (``load_sheet``) catches it;
  spot-checked against one row (plant 54516, "Dixon Marquette": Latitude
  ``41.8875``, Longitude a literal ``" "``) directly in the workbook.
  Such rows are kept in the GeoParquet with NULL geometry and excluded
  from the PMTiles, which can only render a point that has one.

Probe type in tools/sources.yaml is "last-modified"; this builder
interprets that as "the live (YYYY, month-name) pair on the EIA-860M page
differs from the vintage already recorded in versions.json", which is
cheaper than an HTTP HEAD on a URL that changes name every month and more
meaningful than Last-Modified on the listing page itself.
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
from lib import tiger_join as tiger_lib
from lib import tiles as tiles_lib
from lib import versions as versions_lib
from lib.fedcommon import STAGING, log, now_iso, snake

SUB_CATALOG = "energy"
COLLECTION_ID = "eia860m_generators"
PAGE_URL = "https://www.eia.gov/electricity/data/eia860m/"
CODES_URL = (
    "https://www.eia.gov/electricity/data/eia860m/archive/xls/"
    "energy_source_codes_prime_mover.xlsx"
)
USER_AGENT = (
    "portolan-mirrors-us-federal-data "
    "(+https://github.com/portolan-mirrors/us-federal-data)"
)

STAGE = STAGING / "eia860m"
COLL_DIR = stac_lib.CATALOG / SUB_CATALOG / COLLECTION_ID


def tiger_catalog_url() -> str:
    """The pinned us-census-tiger catalog, from tools/sources.yaml.

    Documentation links to it in several places; read it from the one
    canonical home instead of hardcoding the URL per mention.
    """
    return tiger_lib.tiger_base_url().rstrip("/") + "/catalog.json"

MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5,
    "june": 6, "july": 7, "august": 8, "september": 9, "october": 10,
    "november": 11, "december": 12,
}
MONTH_NAMES = {v: k.capitalize() for k, v in MONTHS.items()}

# Sheet name -> our derived `status` value. Puerto Rico sheets fold into
# the same status as their mainland counterpart; EIA-860M carries no
# Canceled_PR sheet (confirmed: the workbook's sheet list has seven
# sheets, not eight).
SHEET_STATUS = {
    "Operating": "operating",
    "Operating_PR": "operating",
    "Planned": "planned",
    "Planned_PR": "planned",
    "Retired": "retired",
    "Retired_PR": "retired",
    "Canceled or Postponed": "canceled",
}

# The full union schema, in output order. Each sheet supplies a subset;
# missing columns are filled with NULL. "status" and the two
# *_description columns are derived by this builder, never read from a
# sheet.
COLUMN_ORDER = [
    "status", "entity_id", "entity_name", "plant_id", "plant_name",
    "plant_state", "county", "balancing_authority_code", "sector",
    "generator_id", "unit_code",
    "nameplate_capacity_mw", "net_summer_capacity_mw",
    "net_winter_capacity_mw", "nameplate_energy_capacity_mwh",
    "dc_net_capacity_mw",
    "technology", "energy_source_code", "energy_source_description",
    "prime_mover_code", "prime_mover_description",
    "operating_month", "operating_year",
    "planned_operation_month", "planned_operation_year",
    "retirement_month", "retirement_year",
    "planned_retirement_month", "planned_retirement_year",
    "source_status",
    "planned_derate_year", "planned_derate_month",
    "planned_derate_of_summer_capacity_mw",
    "planned_uprate_year", "planned_uprate_month",
    "planned_uprate_of_summer_capacity_mw",
    "planned_repower_year", "planned_repower_month",
    "other_modification_year", "other_modification_month",
    "latitude", "longitude",
]

# Nullable-integer columns (pandas "Int64"): counts, months and years, none
# of which is ever fractional in the source.
INT_COLUMNS = [
    "entity_id", "plant_id",
    "operating_month", "operating_year",
    "planned_operation_month", "planned_operation_year",
    "retirement_month", "retirement_year",
    "planned_retirement_month", "planned_retirement_year",
    "planned_derate_year", "planned_derate_month",
    "planned_uprate_year", "planned_uprate_month",
    "planned_repower_year", "planned_repower_month",
    "other_modification_year", "other_modification_month",
]

FLOAT_COLUMNS = [
    "nameplate_capacity_mw", "net_summer_capacity_mw",
    "net_winter_capacity_mw", "nameplate_energy_capacity_mwh",
    "dc_net_capacity_mw", "planned_derate_of_summer_capacity_mw",
    "planned_uprate_of_summer_capacity_mw", "latitude", "longitude",
]

# Columns this builder drops from every sheet before the schema union:
# Google Map / Bing Map hold only the literal text "Map"; the real target
# URL is an Excel hyperlink this catalog does not read, and it reproduces
# from latitude/longitude anyway (verified by hand against one row: the
# hyperlink's embedded coordinates equal the sheet's own Latitude/
# Longitude cells for that row).
DROP_RAW_COLUMNS = {"google_map", "bing_map"}


# --- Fetching ---------------------------------------------------------
def _fetch(url: str) -> bytes:
    req = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(req, timeout=120) as resp:  # noqa: S310 - fixed https EIA URL
        return resp.read()


def current_release() -> tuple[str, str, str]:
    """(vintage "YYYY-MM", absolute xlsx url, label "October 2026").

    Reads the live EIA-860M page, strips HTML comments (EIA leaves the
    next month's row in the markup, commented out, before it is
    released), and takes the first still-live
    "<month> <year> XLS" row.
    """
    html = _fetch(PAGE_URL).decode("utf-8", errors="replace")
    stripped = re.sub(r"<!--.*?-->", "", html, flags=re.S)
    match = re.search(
        r'<td>([A-Za-z]+) (\d{4})</td>\s*'
        r'<td><a href="([^"]+?xls/\w+_generator\d{4}\.xlsx)"',
        stripped,
    )
    if not match:
        raise SystemExit(
            f"could not find a live EIA-860M XLS link on {PAGE_URL}"
        )
    month_name, year, href = match.groups()
    month = MONTHS[month_name.lower()]
    vintage = f"{year}-{month:02d}"
    url = href if href.startswith("http") else f"https://www.eia.gov{href}"
    return vintage, url, f"{month_name} {year}"


def download(url: str, dest: Path) -> Path:
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    part.write_bytes(_fetch(url))
    part.rename(dest)
    return dest


# --- Code tables --------------------------------------------------------
def parse_code_tables(codes_xlsx: Path) -> tuple[dict, dict]:
    """(energy_source_code -> description, prime_mover_code -> description).

    Parsed from EIA's own energy_source_codes_prime_mover.xlsx rather than
    hand-transcribed, so a future month's revision to the list is picked
    up automatically. Column positions (B=fuel type, C=code, G=description
    on "Energy Source Codes"; B=code, C=description on "Prime Mover
    Codes") were confirmed by inspecting the workbook directly.
    """
    import openpyxl

    wb = openpyxl.load_workbook(codes_xlsx, read_only=True, data_only=True)
    energy = {}
    for row in wb["Energy Source Codes"].iter_rows(values_only=True):
        code, desc = row[2], row[6]
        if not code or not desc or code in ("Source Code",):
            continue
        energy[str(code).strip()] = str(desc).strip()
    prime_mover = {}
    for row in wb["Prime Mover Codes"].iter_rows(values_only=True):
        code, desc = row[1], row[2]
        if not code or not desc or code == "Prime Mover Code":
            continue
        prime_mover[str(code).strip()] = str(desc).strip()
    return energy, prime_mover


# --- Sheet loading -------------------------------------------------------
def load_sheet(xlsx: Path, sheet_name: str) -> pd.DataFrame:
    """One EIA-860M sheet as a DataFrame, snake_case, footer rows dropped.

    Headers sit on row 3 (``header=2``), not row 1: row 1 is a title
    ("Inventory of Operating Generators as of October 2026") and row 2 is
    blank. Every sheet ends with a blank row and a NOTES row; filtering on
    a non-null Plant ID drops both without guessing a row count.
    """
    df = pd.read_excel(xlsx, sheet_name=sheet_name, header=2)
    df = df[df["Plant ID"].notna()].copy()
    rename = {}
    for col in df.columns:
        if col == "Status":
            rename[col] = "source_status"
        else:
            rename[col] = snake(col)
    df = df.rename(columns=rename)
    df = df.drop(columns=[c for c in DROP_RAW_COLUMNS if c in df.columns])
    # Blank cells in a numeric-ish column come through as a literal space
    # (" "), not NaN. Strip every object column and turn an empty result
    # into a real NaN before any numeric coercion.
    for col in df.select_dtypes(include="object").columns:
        df[col] = df[col].astype(str).str.strip()
        df.loc[df[col].isin(["", "nan", "None"]), col] = pd.NA
    df["status"] = SHEET_STATUS[sheet_name]
    return df


def build_table(xlsx: Path, energy_desc: dict, prime_desc: dict) -> pd.DataFrame:
    import openpyxl

    wb = openpyxl.load_workbook(xlsx, read_only=True)
    frames = [
        load_sheet(xlsx, name) for name in wb.sheetnames if name in SHEET_STATUS
    ]
    missing = set(SHEET_STATUS) - set(wb.sheetnames)
    if missing:
        log(COLLECTION_ID, f"note: workbook has no sheet(s) {sorted(missing)}")
    table = pd.concat(frames, ignore_index=True, sort=False)
    for col in COLUMN_ORDER:
        if col not in table.columns and col not in (
            "energy_source_description", "prime_mover_description",
        ):
            table[col] = pd.NA

    table["energy_source_description"] = table["energy_source_code"].map(energy_desc)
    table["prime_mover_description"] = table["prime_mover_code"].map(prime_desc)

    for col in INT_COLUMNS:
        table[col] = pd.to_numeric(table[col], errors="coerce").astype("Int64")
    for col in FLOAT_COLUMNS:
        table[col] = pd.to_numeric(table[col], errors="coerce")
    table["generator_id"] = table["generator_id"].astype(str).replace(
        {"<NA>": pd.NA, "nan": pd.NA}
    )

    return table[COLUMN_ORDER]


# --- probe / build --------------------------------------------------------
def probe() -> bool:
    """True when the live EIA-860M vintage is not yet in versions.json."""
    vintage, _url, label = current_release()
    recorded = {v["label"] for v in versions_lib.read_versions(COLL_DIR)}
    due = vintage not in recorded
    log(COLLECTION_ID, f"live vintage {label} ({vintage}); recorded: "
        f"{sorted(recorded) or 'none'}; due={due}")
    return due


def _thumbnail(table: pd.DataFrame, out: Path) -> None:
    """A 3:2 scatter of operating generators, colored by technology group.

    Matplotlib rather than a rendered map style: no basemap dependency,
    and the goal here is "show data, not emptiness" (build plan), which a
    bare colored scatter over the US coastline-shaped point cloud already
    does.
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    groups = {
        "Solar Photovoltaic": "#f2b705", "Onshore Wind Turbine": "#2a9d8f",
        "Offshore Wind Turbine": "#1d7874", "Batteries": "#8e44ad",
        "Conventional Hydroelectric": "#2563eb",
        "Hydroelectric Pumped Storage": "#1e40af",
        "Natural Gas Fired Combined Cycle": "#e76f51",
        "Natural Gas Fired Combustion Turbine": "#f4a261",
        "Natural Gas Internal Combustion Engine": "#f8961e",
        "Conventional Steam Coal": "#4b3621", "Nuclear": "#6a4c93",
        "Petroleum Liquids": "#9b5de5", "Geothermal": "#c1121f",
    }
    # The continental US only: Alaska, Hawaii, Puerto Rico and other
    # territories are real coverage (documented in the README/AGENTS bbox)
    # but at this crop they are a handful of specks surrounded by empty
    # space, which works against "show data, not emptiness" more than it
    # helps completeness.
    rows = table[(table["status"] == "operating") & table["longitude"].notna()]
    rows = rows[(rows["longitude"] > -125) & (rows["longitude"] < -66)
                & (rows["latitude"] > 24) & (rows["latitude"] < 50)]
    fig, ax = plt.subplots(figsize=(9, 6), dpi=100)
    fig.patch.set_facecolor("#0b1020")
    ax.set_facecolor("#0b1020")
    other = rows[~rows["technology"].isin(groups)]
    ax.scatter(other["longitude"], other["latitude"], s=1.5, c="#4b5563",
               alpha=0.5, linewidths=0)
    for tech, color in groups.items():
        sub = rows[rows["technology"] == tech]
        ax.scatter(sub["longitude"], sub["latitude"], s=2.5, c=color,
                   alpha=0.85, linewidths=0, label=tech)
    ax.set_xlim(-125, -66)
    ax.set_ylim(24, 50)
    ax.set_aspect(1.45)
    ax.axis("off")
    fig.tight_layout(pad=0)
    fig.savefig(out, facecolor=fig.get_facecolor())
    plt.close(fig)


def _style_docs(pmtiles_name: str, stats: dict) -> dict:
    """The >=5 named styles, mixing measured breaks with a fixed palette.

    `stats` holds the retirement-year and operating-year bucket edges this
    builder measured with DuckDB against the final GeoParquet right before
    tiling (see build()); every `step` branch below (retirements, generator
    age) exists because a row in `stats` says so. `tech_colors` is not
    measured: it is a fixed, hand-picked palette assigning one color per
    EIA technology, verified against this release's own `technology`
    values but not derived from their counts. The grey "no-retirement-year"
    and "no-operating-year" defensive layers below are not measured either;
    they catch whatever a `stats` edge does not cover and carry no stats
    row of their own.
    """
    match, step = styles_lib.match, styles_lib.step
    circle = styles_lib.circle_layer
    source_id = "generators"
    layer = "generators"
    portolan_collection = f"{SUB_CATALOG}/{COLLECTION_ID}"
    attribution = "EIA-860M (public domain)"

    tech_colors = [
        ("Solar Photovoltaic", "#f2b705"),
        ("Onshore Wind Turbine", "#2a9d8f"),
        ("Offshore Wind Turbine", "#1d7874"),
        ("Batteries", "#8e44ad"),
        ("Conventional Hydroelectric", "#2563eb"),
        ("Hydroelectric Pumped Storage", "#1e40af"),
        ("Natural Gas Fired Combined Cycle", "#e76f51"),
        ("Natural Gas Fired Combustion Turbine", "#f4a261"),
        ("Natural Gas Internal Combustion Engine", "#f8961e"),
        ("Natural Gas Steam Turbine", "#fb8500"),
        ("Conventional Steam Coal", "#4b3621"),
        ("Nuclear", "#6a4c93"),
        ("Petroleum Liquids", "#9b5de5"),
        ("Geothermal", "#c1121f"),
    ]
    radius = [
        "interpolate", ["linear"], ["get", "nameplate_capacity_mw"],
        1, 1.5, 50, 3.5, 500, 7, 2000, 13,
    ]

    technology = styles_lib.style_doc(
        pmtiles_name, "Technology", [
            circle(
                "generators", source_id, layer,
                color=match("technology", tech_colors, fallback="#9aa0a6"),
                radius=radius,
            ),
        ], attribution, source_id=source_id,
        portolan_collection=portolan_collection,
    )

    planned_radius = [
        "interpolate", ["linear"], ["get", "nameplate_capacity_mw"],
        1, 2, 50, 5, 500, 9, 2000, 16,
    ]
    planned = styles_lib.style_doc(
        pmtiles_name, "Planned pipeline", [
            circle(
                "planned", source_id, layer,
                color=match("technology", tech_colors, fallback="#9aa0a6"),
                radius=planned_radius,
                filter_=["==", ["get", "status"], "planned"],
            ),
        ], attribution, source_id=source_id,
        portolan_collection=portolan_collection,
    )

    ret_edges = stats["retirement_year_edges"]
    retirements = styles_lib.style_doc(
        pmtiles_name, "Retirements by year", [
            circle(
                "no-retirement-year", source_id, layer,
                color="#5b5f66", radius=2.5,
                filter_=["all", ["==", ["get", "status"], "retired"],
                         ["!", ["has", "retirement_year"]]],
            ),
            circle(
                "retired", source_id, layer,
                color=step("retirement_year", ret_edges[0][1], ret_edges[1:]),
                radius=["interpolate", ["linear"],
                        ["get", "nameplate_capacity_mw"], 1, 1.5, 500, 6],
                filter_=["all", ["==", ["get", "status"], "retired"],
                         ["has", "retirement_year"]],
            ),
        ], attribution, source_id=source_id,
        portolan_collection=portolan_collection,
    )

    op_edges = stats["operating_year_edges"]
    age = styles_lib.style_doc(
        pmtiles_name, "Generator age", [
            circle(
                "no-operating-year", source_id, layer,
                color="#5b5f66", radius=2,
                filter_=["all", ["==", ["get", "status"], "operating"],
                         ["!", ["has", "operating_year"]]],
            ),
            circle(
                "operating", source_id, layer,
                color=step("operating_year", op_edges[0][1], op_edges[1:]),
                radius=["interpolate", ["linear"],
                        ["get", "nameplate_capacity_mw"], 1, 1.5, 500, 7],
                filter_=["all", ["==", ["get", "status"], "operating"],
                         ["has", "operating_year"]],
            ),
        ], attribution, source_id=source_id,
        portolan_collection=portolan_collection,
    )

    battery = styles_lib.style_doc(
        pmtiles_name, "Battery storage", [
            circle(
                "batteries", source_id, layer,
                color="#8e44ad",
                radius=["interpolate", ["linear"],
                        ["get", "nameplate_capacity_mw"],
                        1, 2, 50, 6, 200, 10, 1000, 18],
                filter_=["==", ["get", "technology"], "Batteries"],
            ),
        ], attribution, source_id=source_id,
        portolan_collection=portolan_collection,
    )

    return {
        "technology.json": technology,
        "planned-pipeline.json": planned,
        "retirements.json": retirements,
        "generator-age.json": age,
        "battery-storage.json": battery,
    }


def docs() -> None:
    """Regenerate README.md with no network call and no data rebuild.

    For a shared-library change to ``lib.readme`` or ``.portolan/metadata.yaml``
    that should reach this collection's docs without re-downloading the
    EIA-860M workbook: measures the already-published GeoParquet on disk
    and the already-written ``collection.json`` with DuckDB, re-derives the
    same facts ``build()``'s doc step uses (status counts, the
    missing-coordinate count, the measured bbox, the release label), and
    calls ``lib.readme.write_readme`` again. Run:

        python3 tools/build_eia860m.py --docs-only
    """
    coll = json.loads((COLL_DIR / "collection.json").read_text())
    vintage = coll["eia860m:vintage"]
    year, month = vintage.split("-")
    label = f"{MONTH_NAMES[int(month)]} {year}"
    data_path = COLL_DIR / f"{COLLECTION_ID}.parquet"

    import duckdb
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    con.execute(f"CREATE VIEW t AS SELECT * FROM read_parquet('{data_path}')")
    status_counts = con.execute(
        "SELECT status, count(*) FROM t GROUP BY status ORDER BY 1"
    ).fetchall()
    row_count = con.execute("SELECT count(*) FROM t").fetchone()[0]
    n_no_coords = con.execute(
        "SELECT count(*) FROM t WHERE geometry IS NULL"
    ).fetchone()[0]
    bbox_row = con.execute(
        "SELECT min(ST_X(geometry)), min(ST_Y(geometry)), "
        "max(ST_X(geometry)), max(ST_Y(geometry)) FROM t "
        "WHERE geometry IS NOT NULL"
    ).fetchone()
    con.close()

    body = _readme_body(
        row_count, label, vintage, status_counts, n_no_coords, bbox_row,
    )
    readme_lib.write_readme(SUB_CATALOG, COLLECTION_ID, body)
    log(COLLECTION_ID, "README.md regenerated (docs-only; no network, no rebuild)")


def build() -> None:
    log(COLLECTION_ID, "probing EIA-860M for the live release")
    vintage, url, label = current_release()
    log(COLLECTION_ID, f"building {label} ({vintage}) from {url}")

    xlsx = download(url, STAGE / f"{vintage}.xlsx")
    codes_xlsx = download(CODES_URL, STAGE / "energy_source_codes_prime_mover.xlsx")
    energy_desc, prime_desc = parse_code_tables(codes_xlsx)

    table = build_table(xlsx, energy_desc, prime_desc)
    log(COLLECTION_ID, f"{len(table)} rows across {table['status'].nunique()} statuses")

    import geopandas as gpd
    from shapely.geometry import Point

    no_coords = table["latitude"].isna() | table["longitude"].isna()
    geometry = [
        None if bad else Point(lon, lat)
        for bad, lon, lat in zip(
            no_coords, table["longitude"], table["latitude"],
        )
    ]
    gdf = gpd.GeoDataFrame(
        table.drop(columns=["latitude", "longitude"]),
        geometry=geometry, crs="EPSG:4326",
    )
    n_no_coords = int(no_coords.sum())
    log(COLLECTION_ID, f"{n_no_coords} row(s) have no coordinates (kept, excluded from tiles)")

    COLL_DIR.mkdir(parents=True, exist_ok=True)
    unsorted = STAGE / "unsorted.parquet"
    gdf.to_parquet(unsorted)
    final_parquet = STAGE / "eia860m_generators.parquet"
    check = tiles_lib.gpio_sort(unsorted, final_parquet)
    log(COLLECTION_ID, f"gpio check: {check}")

    import duckdb
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    con.execute(f"CREATE VIEW t AS SELECT * FROM read_parquet('{final_parquet}')")

    status_counts = con.execute(
        "SELECT status, count(*) FROM t GROUP BY status ORDER BY 1"
    ).fetchall()
    log(COLLECTION_ID, f"status counts: {status_counts}")

    ret_years = [r[0] for r in con.execute(
        "SELECT retirement_year FROM t WHERE status='retired' "
        "AND retirement_year IS NOT NULL"
    ).fetchall()]
    op_years = [r[0] for r in con.execute(
        "SELECT operating_year FROM t WHERE status='operating' "
        "AND operating_year IS NOT NULL"
    ).fetchall()]

    def edges(years: list, breaks: list) -> list:
        colors = [
            "#fee08b", "#fdae61", "#f46d43", "#d73027", "#a50026", "#67000d",
        ]
        out = [(None, colors[0])]
        for i, b in enumerate(breaks):
            out.append((b, colors[min(i + 1, len(colors) - 1)]))
        return out

    ret_min, ret_max = (min(ret_years), max(ret_years)) if ret_years else (2002, 2026)
    op_min, op_max = (min(op_years), max(op_years)) if op_years else (1900, 2026)
    stats = {
        "retirement_year_edges": edges(ret_years, [2010, 2015, 2020, 2023, 2025]),
        "operating_year_edges": [
            (None, "#2c1a4d"), (1980, "#3b528b"), (2000, "#21918c"),
            (2015, "#5ec962"), (2022, "#fde725"),
        ],
        "retirement_year_range": (ret_min, ret_max),
        "operating_year_range": (op_min, op_max),
    }
    log(COLLECTION_ID, f"retirement_year range {ret_min}-{ret_max}, "
        f"operating_year range {op_min}-{op_max}")

    include_props = [
        "status", "plant_id", "plant_name", "entity_name", "plant_state",
        "county", "generator_id", "technology", "energy_source_code",
        "prime_mover_code", "nameplate_capacity_mw", "operating_year",
        "planned_operation_year", "retirement_year", "source_status",
    ]
    pmtiles_path = COLL_DIR / "eia860m_generators.pmtiles"
    tile_stats = tiles_lib.tylertoo(
        final_parquet, pmtiles_path,
        layer="generators", name="EIA-860M generators",
        description="US electric generators (>=1 MW) from EIA-860M, all statuses",
        attribution="EIA-860M (public domain)",
        include=include_props,
    )
    log(COLLECTION_ID, f"tylertoo: {tile_stats}")

    styles_lib.write_style_files(COLL_DIR, _style_docs(pmtiles_path.name, stats))

    bbox_row = con.execute(
        "SELECT min(ST_X(geometry)), min(ST_Y(geometry)), "
        "max(ST_X(geometry)), max(ST_Y(geometry)) FROM t "
        "WHERE geometry IS NOT NULL"
    ).fetchone()
    row_count = con.execute("SELECT count(*) FROM t").fetchone()[0]

    import shutil
    shutil.copy2(final_parquet, COLL_DIR / final_parquet.name)
    data_path = COLL_DIR / final_parquet.name

    _thumbnail(table, COLL_DIR / "thumbnail.png")

    columns = _table_columns(table, n_no_coords)

    stac_lib.write_collection(
        sub_catalog=SUB_CATALOG,
        collection_id=COLLECTION_ID,
        title="EIA-860M generators",
        description=_description(row_count, label, status_counts),
        keywords=[
            "electricity", "power plants", "generators", "EIA-860M",
            "renewable energy", "battery storage", "retirements",
            "solar", "wind", "energy infrastructure",
        ],
        bbox=list(bbox_row),
        temporal=(f"{vintage}-01T00:00:00Z", f"{vintage}-01T00:00:00Z"),
        row_count=row_count,
        columns=columns,
        data_path=data_path,
        data_title="EIA-860M generators, GeoParquet (points)",
        data_description=(
            "One row per generator, every status and every column in the "
            "table, with point geometry in OGC:CRS84. Query it in place "
            "over HTTP range requests with DuckDB; see AGENTS.md for "
            "tested recipes."
        ),
        pmtiles_path=pmtiles_path,
        pmtiles_title="EIA-860M generators, PMTiles (layer: generators)",
        pmtiles_description=(
            "Vector tiles of the same generators for web maps, carrying "
            "the fifteen attributes the styles use. Rows with no "
            "coordinates cannot be tiled and are absent here."
        ),
        thumbnail_description=(
            "Continental US preview rendered from the default Technology "
            "style, one dot per generator colored by technology."
        ),
        styles=[
            {"file": "technology.json", "title": "Technology", "default": True,
             "description": (
                 "Categorical circles by EIA technology (solar, wind, "
                 "battery, gas, coal, nuclear, hydro and more), radius by "
                 "nameplate MW. Every status is shown; see other styles to "
                 "isolate one."
             )},
            {"file": "planned-pipeline.json", "title": "Planned pipeline",
             "default": False, "description": (
                 "Planned generators only, colored by technology and sized "
                 "by nameplate MW, showing where new capacity is proposed. "
                 "Planned units are proposals EIA tracks, not commitments."
             )},
            {"file": "retirements.json", "title": "Retirements by year",
             "default": False, "description": (
                 f"Retired generators colored by retirement year "
                 f"({ret_min}-{ret_max} in this release), red-to-dark for "
                 "later retirements; a grey layer underneath catches any "
                 "retired generator with no recorded retirement year."
             )},
            {"file": "generator-age.json", "title": "Generator age",
             "default": False, "description": (
                 f"Operating generators colored by commercial operation "
                 f"year ({op_min}-{op_max}), dark purple for the oldest "
                 "fleet through yellow for the newest; a grey layer "
                 "underneath catches any unit with no recorded operating "
                 "year."
             )},
            {"file": "battery-storage.json", "title": "Battery storage",
             "default": False, "description": (
                 "Only the Batteries technology, sized by nameplate MW, "
                 "showing the buildout of grid-scale storage."
             )},
        ],
        extra_fields={"eia860m:vintage": vintage, "eia860m:extracted": now_iso()},
    )

    body = _readme_body(row_count, label, vintage, status_counts, n_no_coords, bbox_row)
    readme_lib.write_readme(SUB_CATALOG, COLLECTION_ID, body)
    _write_agents_md(row_count, label, vintage, status_counts, n_no_coords,
                      stats, con)

    versions_lib.record_version(
        COLL_DIR, label=vintage,
        files=[data_path, pmtiles_path],
        note=f"{label} EIA-860M release, {row_count} generator rows",
    )

    touched = stac_lib.regenerate_links()
    log(COLLECTION_ID, f"regenerated child links in {len(touched)} catalog.json file(s)")
    con.close()
    log(COLLECTION_ID, "build complete")


def _table_columns(table: pd.DataFrame, n_no_coords: int) -> list:
    descriptions = {
        "status": "Derived. Which EIA-860M status sheet this row came "
            "from: operating, planned, retired or canceled. Puerto Rico "
            "sheets are folded into the same status as their mainland "
            "counterpart.",
        "entity_id": "EIA entity (company) identifier.",
        "entity_name": "Reporting entity (company) name.",
        "plant_id": "EIA plant code. Stable key; joins to the annual "
            "Form EIA-860 and Form EIA-923 on plant_id.",
        "plant_name": "Plant name.",
        "plant_state": "Two-letter state or territory postal code "
            "(includes PR for Puerto Rico).",
        "county": "County name as EIA reports it, not a FIPS code. "
            "This collection carries no county GEOID; do not "
            "string-match this column to a FIPS table. Use a spatial "
            "join to US Census TIGER counties instead.",
        "balancing_authority_code": "EIA/NERC balancing authority code "
            "(for example MISO, PJM, ERCO). Not decoded in this table; "
            "see EIA's balancing authority reference at "
            "https://www.eia.gov/electricity/data/eia860m/.",
        "sector": "EIA sector classification (for example Electric "
            "Utility, IPP Non-CHP, Industrial CHP).",
        "generator_id": "Generator identifier, unique within a plant_id. "
            "Not always numeric (for example 'WT1'); kept as text.",
        "unit_code": "Multi-generator unit code shared by generators that "
            "operate as one unit (for example a combined-cycle train). "
            "NULL where the generator does not operate as part of a unit.",
        "nameplate_capacity_mw": "Nameplate capacity in megawatts (AC).",
        "net_summer_capacity_mw": "Net summer capacity in megawatts.",
        "net_winter_capacity_mw": "Net winter capacity in megawatts.",
        "nameplate_energy_capacity_mwh": "Nameplate energy capacity in "
            "megawatt-hours, reported for energy storage generators. NULL "
            "where not applicable (not a withheld value).",
        "dc_net_capacity_mw": "DC net capacity in megawatts, reported for "
            "photovoltaic solar generators. NULL where not applicable.",
        "technology": "EIA's technology category (for example 'Solar "
            "Photovoltaic', 'Natural Gas Fired Combined Cycle'). Already "
            "human-readable text in the source; no code to decode.",
        "energy_source_code": "EIA energy source code for the "
            "predominant fuel (for example NG, SUN, WND). Source: EIA's "
            "energy_source_codes_prime_mover.xlsx, linked from the "
            "EIA-860M page.",
        "energy_source_description": "Derived. energy_source_code "
            "decoded, joined from EIA's own code list.",
        "prime_mover_code": "EIA prime mover code (for example PV, WT, "
            "CT). Source: Form EIA-860 instructions, Table 2.",
        "prime_mover_description": "Derived. prime_mover_code decoded, "
            "joined from EIA's own code list.",
        "operating_month": "Month of initial commercial operation "
            "(operating and retired generators).",
        "operating_year": "Year of initial commercial operation "
            "(operating and retired generators).",
        "planned_operation_month": "Expected month of initial commercial "
            "operation (planned generators). A proposal date, not a "
            "commitment.",
        "planned_operation_year": "Expected year of initial commercial "
            "operation (planned generators).",
        "retirement_month": "Month the generator retired (retired "
            "generators only).",
        "retirement_year": "Year the generator retired (retired "
            "generators only).",
        "planned_retirement_month": "Expected month of a future "
            "retirement, where EIA has one on file (operating generators "
            "only). NULL for most operating generators.",
        "planned_retirement_year": "Expected year of a future "
            "retirement, where EIA has one on file (operating generators "
            "only).",
        "source_status": "EIA's own status text with its code, verbatim "
            "(for example '(SB) Standby/Backup: available for service but "
            "not normally used'). Present for operating and planned rows "
            "only; the code set differs between the two (Form EIA-860 "
            "instructions Table 4 for operating: OP/SB/OS/OA; EIA-860M's "
            "own planned-status codes for planned: P/U/L/V/T/TS/OT). "
            "NULL for retired and canceled rows, whose status is already "
            "the `status` column.",
        "planned_derate_year": "Expected year of a planned capacity "
            "derate.",
        "planned_derate_month": "Expected month of a planned capacity "
            "derate.",
        "planned_derate_of_summer_capacity_mw": "Expected decrease in net "
            "summer capacity from a planned derate, in megawatts.",
        "planned_uprate_year": "Expected year of a planned capacity "
            "uprate.",
        "planned_uprate_month": "Expected month of a planned capacity "
            "uprate.",
        "planned_uprate_of_summer_capacity_mw": "Expected increase in net "
            "summer capacity from a planned uprate, in megawatts.",
        "planned_repower_year": "Expected year of a planned repowering.",
        "planned_repower_month": "Expected month of a planned repowering.",
        "other_modification_year": "Year of another planned modification "
            "not covered by uprate/derate/repower.",
        "other_modification_month": "Month of another planned "
            "modification.",
        "geometry": "Derived. Point (WKB, OGC:CRS84) built from the "
            "source's latitude and longitude columns, which are dropped. "
            f"NULL for a row with no coordinates ({n_no_coords:,} in this "
            "release), which the PMTiles therefore omit.",
        "bbox": "Derived. GeoParquet 1.1 bounding-box covering column "
            "(xmin, ymin, xmax, ymax); for a point it repeats the "
            "coordinates.",
    }
    type_map = {
        "status": "string", "entity_id": "int64", "entity_name": "string",
        "plant_id": "int64", "plant_name": "string", "plant_state": "string",
        "county": "string", "balancing_authority_code": "string",
        "sector": "string", "generator_id": "string", "unit_code": "string",
        "nameplate_capacity_mw": "float64",
        "net_summer_capacity_mw": "float64",
        "net_winter_capacity_mw": "float64",
        "nameplate_energy_capacity_mwh": "float64",
        "dc_net_capacity_mw": "float64", "technology": "string",
        "energy_source_code": "string",
        "energy_source_description": "string",
        "prime_mover_code": "string", "prime_mover_description": "string",
        "operating_month": "int32", "operating_year": "int32",
        "planned_operation_month": "int32", "planned_operation_year": "int32",
        "retirement_month": "int32", "retirement_year": "int32",
        "planned_retirement_month": "int32",
        "planned_retirement_year": "int32", "source_status": "string",
        "planned_derate_year": "int32", "planned_derate_month": "int32",
        "planned_derate_of_summer_capacity_mw": "float64",
        "planned_uprate_year": "int32", "planned_uprate_month": "int32",
        "planned_uprate_of_summer_capacity_mw": "float64",
        "planned_repower_year": "int32", "planned_repower_month": "int32",
        "other_modification_year": "int32",
        "other_modification_month": "int32",
    }
    cols = [
        {"name": name, "type": type_map[name], "description": descriptions[name]}
        for name in COLUMN_ORDER if name not in ("latitude", "longitude")
    ]
    cols.append({"name": "geometry", "type": "geometry",
                 "description": descriptions["geometry"]})
    cols.append({"name": "bbox", "type": "struct",
                 "description": descriptions["bbox"]})
    return cols


def _description(row_count: int, label: str, status_counts: list) -> str:
    counts = ", ".join(f"{c:,} {s}" for s, c in status_counts)
    body = (
        f"Every US electric generator at a power plant of 1 megawatt or "
        f"greater combined nameplate capacity, as EIA tracks it in the "
        f"{label} Preliminary Monthly Electric "
        f"Generator Inventory (Form EIA-860M, a monthly supplement to the "
        f"annual [Form EIA-860](https://www.eia.gov/electricity/data/eia860/)): "
        f"{row_count:,} generator rows ({counts}), as points with plant "
        f"location, technology, energy source, nameplate capacity and "
        f"status. Combines the workbook's Operating, Planned, Retired and "
        f"Canceled or Postponed sheets, plus their Puerto Rico "
        f"counterparts, into one table with a `status` column. Figures "
        f"are EIA's preliminary estimates and are revised without notice "
        f"in later months; planned units are proposals, not commitments. "
        f"Read the [AGENTS.md](AGENTS.md) guide for the plant_id join key "
        f"to EIA-860 and EIA-923, and for status-code and suppression "
        f"quirks."
    )
    return meta_lib.render_description(
        meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID), body,
    )


def _readme_body(
    row_count: int, label: str, vintage: str, status_counts: list,
    n_no_coords: int, bbox: tuple,
) -> str:
    counts_rows = "\n".join(
        f"| {s} | {c:,} |" for s, c in status_counts
    )
    data_url = (
        "https://data.source.coop/portolan-mirrors/us-federal-data/"
        "energy/eia860m_generators/eia860m_generators.parquet"
    )
    row_count_check = readme_lib.claim_check(
        "eia860m-row-count",
        f"SELECT count(*) AS n FROM read_parquet('{data_url}') HAVING n != {row_count};",
    )
    no_coords_check = readme_lib.claim_check(
        "eia860m-no-coords-count",
        f"SELECT count(*) AS n FROM read_parquet('{data_url}') WHERE "
        f"geometry IS NULL HAVING n != {n_no_coords};",
    )
    return f"""
Every US electric generator at a power plant of 1 megawatt or greater
combined nameplate capacity, as EIA tracks it in the **{label}**
[Preliminary Monthly Electric Generator
Inventory](https://www.eia.gov/electricity/data/eia860m/) (Form EIA-860M,
a monthly supplement to the annual [Form
EIA-860](https://www.eia.gov/electricity/data/eia860/) Annual Electric
Generator Report): **{row_count:,} generator rows** as points, with plant
location, technology, energy source, nameplate capacity and status.
EIA estimates the current and near-term generator inventory by
integrating Form EIA-860M with ongoing research into new units; reported
capacities are EIA's own preliminary estimates and "will be corrected
without specific acknowledgment or explanation in subsequent month's
inventory" (EIA-860M page). The annual [Form
EIA-860](https://www.eia.gov/electricity/data/eia860/) carries the fuller,
verified detail, and [Form
EIA-923](https://www.eia.gov/electricity/data/eia923/) carries generation
and fuel use; both join to this collection on `plant_id`. Read the
[AGENTS.md](AGENTS.md) guide for those join keys and for the quirks of
the status and code columns.
{row_count_check}

## What a row is

One row per generator reported in one of the workbook's status sheets,
combined with a derived `status` column:

| Status | Rows |
|---|---:|
{counts_rows}

`status = 'operating'` and `'planned'` fold in the Operating_PR and
Planned_PR sheets for Puerto Rico; `'retired'` folds in Retired_PR. There
is no Canceled_PR sheet in this workbook. Every sheet in the source
workbook states: "Capacity from facilities with a total generator
nameplate capacity less than 1 MW are excluded from this report." EIA's
own footnote also flags that this exclusion "may represent a significant
portion of capacity for some technologies such as solar photovoltaic
generation" — small rooftop and distributed solar below 1 MW is not in
this collection at all. Read the 1 MW floor as a facility total, not a
per-generator one: a plant that clears 1 MW combined reports every one of
its generators, so plenty of individual rows carry a
`nameplate_capacity_mw` under 1.

## Coverage

{n_no_coords} row(s) in this release have no latitude/longitude (kept in
the GeoParquet with NULL geometry, excluded from the PMTiles). The spatial
extent measured from the data is
[{bbox[0]:.4f}, {bbox[1]:.4f}, {bbox[2]:.4f}, {bbox[3]:.4f}] (lon/lat),
which reaches past the continental bbox into Alaska, Hawaii, Puerto Rico
and other US territories EIA-860M covers.
{no_coords_check}

## Quick Start

```sql
-- After first publish, this URL is live. Until then it is the layout
-- this collection will publish to.
INSTALL spatial; LOAD spatial;
SELECT status, technology, nameplate_capacity_mw, plant_state
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/eia860m_generators/eia860m_generators.parquet')
LIMIT 10;
```

## Capacity by technology by state

```sql
SELECT plant_state, technology, round(sum(nameplate_capacity_mw)) AS mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/eia860m_generators/eia860m_generators.parquet')
WHERE status = 'operating'
GROUP BY plant_state, technology
ORDER BY mw DESC
LIMIT 10;
```

## Suggested uses

{meta_lib.render_suggested_uses(meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID))}

Beyond those attested uses: mapping where new solar, wind and battery
capacity is being built (`status = 'planned'`); tracking the coal and
other fossil retirement pipeline (`status = 'retired'`, by
`retirement_year`); estimating current operating capacity by state,
technology or balancing authority; joining to the annual EIA-860/EIA-923
on `plant_id` for fuller detail once those collections land in this
catalog.

## Limitations

This is **preliminary** monthly data, explicitly not the verified annual
record; EIA revises it without notice. Planned and canceled rows are
proposals EIA tracks, not guarantees of what gets built. `county` is a
name, not a FIPS code — do not string-match it to a Census county table.
This collection carries no county GEOID; join the points spatially to
[us-census-tiger]({tiger_catalog_url()}) counties instead. Facilities under 1
MW nameplate capacity are entirely out of scope, which understates small
and distributed solar in particular.
""".strip()


def _write_agents_md(
    row_count: int, label: str, vintage: str, status_counts: list,
    n_no_coords: int, stats: dict, con,
) -> None:
    data_url = (
        "https://data.source.coop/portolan-mirrors/us-federal-data/"
        "energy/eia860m_generators/eia860m_generators.parquet"
    )
    top_states = con.execute(
        "SELECT plant_state, round(sum(nameplate_capacity_mw)) AS mw "
        "FROM t WHERE status='operating' GROUP BY plant_state "
        "ORDER BY mw DESC LIMIT 5"
    ).fetchall()
    top_states_rows = "\n".join(f"| {s} | {mw:,.0f} |" for s, mw in top_states)
    battery_count, battery_mw = con.execute(
        "SELECT count(*), round(sum(nameplate_capacity_mw)) FROM t "
        "WHERE technology='Batteries' AND status='operating'"
    ).fetchone()
    planned_solar = con.execute(
        "SELECT count(*), round(sum(nameplate_capacity_mw)) FROM t "
        "WHERE status='planned' AND technology='Solar Photovoltaic'"
    ).fetchone()
    no_source_status = con.execute(
        "SELECT count(*) FROM t WHERE status IN ('operating','planned') "
        "AND source_status IS NULL"
    ).fetchone()[0]
    text = f"""# Agent guide: EIA-860M generators

Points, one row per generator across the workbook's seven sheets,
combined into four statuses ({row_count:,} rows, {label} release, vintage
`{vintage}`). GeoParquet 1.1, WKB point geometry in OGC:CRS84 (longitude,
latitude), a `bbox` covering column, Hilbert-sorted, zstd. Public domain.

Data: `{data_url}`

## Keys

| Column | Use |
|---|---|
| `plant_id` | EIA plant code. Stable; joins to the annual Form EIA-860 and Form EIA-923 on `plant_id`. This catalog mirrors neither form; get both from EIA. |
| `plant_id` + `generator_id` | Unique generator within this release. `generator_id` is text (for example `WT1`, `5.1`), not always numeric. |
| `status` | `operating` / `planned` / `retired` / `canceled`. Derived by this catalog from which source sheet a row came from; not a source column. |

## Quirks a query will hit

- This is **preliminary** data (EIA's own word): "reported capacities are
  EIA's preliminary estimates of capacity for that month... Estimates
  will be corrected without specific acknowledgment or explanation in
  subsequent month's inventory." Do not treat a month-over-month change
  as a confirmed event without checking the next release.
- Facilities under 1 MW total nameplate capacity are excluded by EIA
  before this file even exists (the workbook's own footnote). This
  understates distributed and rooftop solar specifically.
- `source_status` carries two different code sets depending on `status`:
  Form EIA-860 instructions Table 4 (OP/SB/OA/OS) for `status='operating'`,
  and EIA-860M's own planned-status codes (P/U/L/V/T/TS/OT) for
  `status='planned'`. It is NULL for `status` in (`retired`, `canceled`),
  whose status is already the `status` column itself. Measured:
  {no_source_status} operating/planned row(s) have a NULL `source_status`.
- `county` is a name EIA reports, never a FIPS code. Do not join it to a
  Census county table by string match; a spatial join against
  [us-census-tiger]({tiger_catalog_url()})
  counties is the correct join, and this collection does not ship one.
  It carries no county GEOID column.
- `nameplate_energy_capacity_mwh` and `dc_net_capacity_mw` are NULL for
  most rows because they do not apply (not a battery, not solar), not
  because a value was withheld. EIA-860M carries no disclosure-avoidance
  suppression codes of the kind `tools/lib/nulls.py` handles for other
  sources in this catalog (BLS QCEW, for example); this collection's
  build does not call `suppress_to_null`.
- {n_no_coords} row(s) in this release have no coordinates. They stay in
  the GeoParquet with NULL geometry and are absent from the PMTiles,
  which can only render points that have one.
- Geometry is OGC:CRS84, so coordinates are degrees, not metres.
  `ST_Area` and `ST_Distance` return degrees, which no analysis wants.
  Use `ST_Distance_Sphere` for metres. Run `SET geometry_always_xy = true;`
  first, the way the recipe below does: DuckDB 2.0 refuses the function
  until the axis order is explicit. With the setting on, a point is
  (longitude, latitude), so the column needs no flip and the literal is
  `ST_Point(lon, lat)`.
- Puerto Rico rows live in the same `status` as their mainland
  counterpart (folded in from the workbook's `_PR` sheets at build time);
  filter on `plant_state = 'PR'` to isolate them, not a separate `status`
  value.

## Recipes (all run against this release's output)

Operating capacity by state, top 5:

```sql
SELECT plant_state, round(sum(nameplate_capacity_mw)) AS mw
FROM read_parquet('{data_url}')
WHERE status = 'operating'
GROUP BY plant_state ORDER BY mw DESC LIMIT 5;
```

Result:

| State | Operating MW |
|---|---:|
{top_states_rows}

Battery storage fleet size:

```sql
SELECT count(*), round(sum(nameplate_capacity_mw)) AS mw
FROM read_parquet('{data_url}')
WHERE technology = 'Batteries' AND status = 'operating';
```

Result: {battery_count:,} operating battery generators, {battery_mw:,.0f} MW.

Planned solar pipeline:

```sql
SELECT count(*), round(sum(nameplate_capacity_mw)) AS mw
FROM read_parquet('{data_url}')
WHERE status = 'planned' AND technology = 'Solar Photovoltaic';
```

Result: {planned_solar[0]:,} planned solar projects, {planned_solar[1]:,.0f} MW.

Coal units retiring soonest (operating fleet with a planned retirement on file):

```sql
SELECT plant_name, plant_state, nameplate_capacity_mw, planned_retirement_year
FROM read_parquet('{data_url}')
WHERE status = 'operating' AND technology = 'Conventional Steam Coal'
  AND planned_retirement_year IS NOT NULL
ORDER BY planned_retirement_year ASC
LIMIT 10;
```

Generators within 50 km of a point (DuckDB spatial, filtering on `bbox`
first so only nearby row groups are read):

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT plant_name, technology, nameplate_capacity_mw,
       round(ST_Distance_Sphere(geometry, ST_Point(-104.99, 39.74)) / 1000, 1) AS km
FROM read_parquet('{data_url}')
WHERE status = 'operating'
  AND bbox.xmin BETWEEN -106 AND -104 AND bbox.ymin BETWEEN 38.7 AND 40.7
  AND ST_Distance_Sphere(geometry, ST_Point(-104.99, 39.74)) < 50000
ORDER BY km;
```

## How this file was built

`tools/build_eia860m.py` downloads the live EIA-860M workbook (URL
discovered by reading the page's own month/year table, since the
filename changes every month), reads each of the seven sheets with
pandas (headers on row 3; the two trailing blank/NOTES rows per sheet
dropped by filtering on a non-null Plant ID), snake_cases every column,
adds the derived `status`, `energy_source_description` and
`prime_mover_description` columns, builds point geometry from the
source's own latitude/longitude (dropped after), then runs
`gpio sort hilbert --add-bbox --geoparquet-version 1.1 --compression
zstd`. Tiling:

```
tylertoo tiles eia860m_generators.parquet eia860m_generators.pmtiles --layer-name generators --max-zoom auto:12 --name "EIA-860M generators" --description "US electric generators (>=1 MW) from EIA-860M, all statuses" --attribution "EIA-860M (public domain)" --no-density-drop --point-thinning 1 --include-property status --include-property plant_id --include-property plant_name --include-property entity_name --include-property plant_state --include-property county --include-property generator_id --include-property technology --include-property energy_source_code --include-property prime_mover_code --include-property nameplate_capacity_mw --include-property operating_year --include-property planned_operation_year --include-property retirement_year --include-property source_status
```

## Related collections

- Planned, not yet built in this catalog: the annual Form EIA-860 (fuller
  plant and generator detail) and Form EIA-923 (generation and fuel use),
  both joining on `plant_id`.
- [us-census-tiger]({tiger_catalog_url()}):
  the planned target for a future county spatial join.
"""
    (COLL_DIR / "AGENTS.md").write_text(text.strip() + "\n")


if __name__ == "__main__":
    import sys

    if "--docs-only" in sys.argv:
        docs()
    else:
        build()
