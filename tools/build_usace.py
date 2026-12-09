#!/usr/bin/env python3
"""Builder for transport/usace_ports.

The US Army Corps of Engineers (USACE) compiles the Principal Ports
dataset. The Bureau of Transportation Statistics (BTS) distributes it in
the National Transportation Atlas Database (NTAD). This builder reads the
"Principal Ports 2013-Present" archive of the National Transportation
Library (https://doi.org/10.21949/1520847). The archive holds one zip
file for each NTAD edition. The builder publishes the newest edition.
The NTAD catalog entry is https://doi.org/10.21949/1522248.

Facts that this builder relies on, each with its source:

- Edition metadata (`Principal_Ports.xml` in the edition package). The
  abstract holds the text of `ABSTRACT_DEFINITION` and a sentence in the
  form "Data as of CY ####." The Entity and Attribute Overview of the
  same file holds a second sentence in that form. `_data_year_facts`
  reads the two years. The year in the abstract becomes
  `usace:data_year` and the temporal extent. The other year becomes
  `usace:data_year_entity_attribute`. AGENTS.md states the two years
  when they are different.
- `usace:ntad_edition` is the `NTAD<year>` label in the name of the
  edition file. It is not the tonnage year.
- Data dictionary (`Principal_Ports.xlsx` in the edition package). The
  unit of TOTAL, FOREIGN_, DOMESTIC, IMPORTS and EXPORTS is "short
  tons". The TYPE codes are C = "Coastal", I = "Inland" and L = "Lake".
  RANK is "Numerical rank denoting the top 150 ports in total tonnage".
  The dictionary lists no code for a missing value.
- `port_type`. This catalog writes `great_lakes` for the TYPE code L.
  `_measure` reads the states of the `great_lakes` ports from the data,
  and AGENTS.md lists them.
- `state`. The newest edition has no state column. `derive_state` takes the
  first two-letter USPS code after a comma in `port_name`.
  `STATE_SPECIAL_CASE` holds the names that have no comma before the
  code. `_measure` finds the names with more than one code, and
  AGENTS.md lists them.
- Import and export columns. `import_export_check` compares the sign of
  EXPORTS - IMPORTS between the newest edition and the edition before
  it. For the NTAD 2024 edition, the sign is opposite for most of the
  ports in the two editions. The build writes the counts into
  `usace:import_export_check`, and the documentation prints them. This
  builder publishes the two columns as the edition has them.
- Other editions. `archive_editions` reads each edition in the archive
  and measures the row count, an example `PORT` value and the count of
  `PORT_NAME` values that are also in the newest edition. The build
  writes the result into `usace:archive_editions`. AGENTS.md prints it.
  The form of the `PORT` code and the port names change between
  editions, so this builder does not make a by-year table.
- `state` and `county_geoid`. `_measure` compares `state` with the USPS
  code of the first two characters of `county_geoid` (`STATE_FIPS_USPS`).
  AGENTS.md lists the ports where the two are different.
- Live source. `live_source_check` reads the summary of the NTAD catalog
  entry and the totals of the BTS feature service, and compares them with
  this collection. `--live-source-facts-only` writes the result and the
  time of the check into `usace:live_source_check`. The documentation
  prints it. This builder does not publish the data of the live service.

`probe()` reads the Last-Modified header of the archive. The probe type
in tools/sources.yaml is "manual".
"""
from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path
from urllib.parse import quote as url_quote
from urllib.request import Request, urlopen

import pandas as pd

from lib import metadata as meta_lib
from lib import readme as readme_lib
from lib import stac as stac_lib
from lib import styles as styles_lib
from lib import thumbnails as thumb_lib
from lib import tiles as tiles_lib
from lib import tiger_join as tiger_lib
from lib.fedcommon import HOST_PROVIDER, REPO, STAGING, log, now_iso

SUB_CATALOG = "transport"
COLLECTION_ID = "usace_ports"
ARCHIVE_URL = (
    "https://ntlrepository.blob.core.windows.net/lib/81000/81000/81040/"
    "Principal_Ports_NTAD2013_Present.zip"
)
NTAD_CATALOG_PAGE = "https://doi.org/10.21949/1522248"
ARCHIVE_DOI = "https://doi.org/10.21949/1520847"
DATA_URL = (
    f"{stac_lib.coll_url(SUB_CATALOG, COLLECTION_ID)}/{COLLECTION_ID}.parquet"
)
TIGER_CATALOG_URL = tiger_lib.tiger_base_url().rstrip("/") + "/catalog.json"
BUILDER_URL = f"{REPO}/blob/main/tools/build_usace.py"
METADATA_URL = (
    f"{REPO}/blob/main/catalog/{SUB_CATALOG}/{COLLECTION_ID}/"
    ".portolan/metadata.yaml"
)
# Two sentences of the abstract in the edition metadata file
# (`Principal_Ports.xml`). `_check_abstract` stops the build when the file
# does not hold this text or a quotation in `.portolan/metadata.yaml`.
ABSTRACT_DEFINITION = (
    "The ports are defined by port limits or Corps projects. The "
    "determination for the published Principal Ports is based upon the "
    "total tonnage for the port for the particular year, therefore the top "
    "150 list can vary from year to year."
)
USER_AGENT = (
    "portolan-mirrors-us-federal-data "
    "(+https://github.com/portolan-mirrors/us-federal-data)"
)

STAGE = STAGING / "usace"
COLL_DIR = stac_lib.CATALOG / SUB_CATALOG / COLLECTION_ID

# The TYPE codes of the data dictionary: C = "Coastal", I = "Inland",
# L = "Lake". This catalog writes `great_lakes` for L.
TYPE_LABELS = {"C": "coastal", "I": "inland", "L": "great_lakes"}

USPS_CODES = set(
    "AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN "
    "MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA "
    "WA WV WI WY PR DC VI GU AS MP".split()
)
STATE_PATTERN = re.compile(r",\s*([A-Z]{2})\b")
# The port names that have no comma before the state code.
STATE_SPECIAL_CASE = {"Coos Bay OR, Port of": "OR"}

VINTAGE_DIR_PATTERN = re.compile(r"^NTAD(\d{4})_")
# The edition metadata holds this sentence in the abstract and in the
# Entity and Attribute Overview. The two years can be different.
DATA_YEAR_PATTERN = re.compile(r"Data as of CY\s*(\d{4})\.")

COLUMN_ORDER = [
    "port_code", "port_name", "port_type", "state", "rank",
    "total_tons", "foreign_tons", "domestic_tons", "import_tons",
    "export_tons", "net_export_share", "county_geoid", "state_geoid",
]
# State codes outside the 48 contiguous states and DC. The documentation
# names the ones that the data holds.
NON_CONTIGUOUS = ["AK", "HI", "PR", "VI", "GU", "AS", "MP"]
USPS_TOKEN_PATTERN = re.compile(r"\b[A-Z]{2}\b")
# State code (the first two characters of a county GEOID) to USPS code.
# The pairs are the `STATEFP` and `STUSPS` columns of the TIGER/Line state
# file that `lib.tiger_join` reads.
STATE_FIPS_USPS = {
    "01": "AL", "02": "AK", "04": "AZ", "05": "AR", "06": "CA", "08": "CO",
    "09": "CT", "10": "DE", "11": "DC", "12": "FL", "13": "GA", "15": "HI",
    "16": "ID", "17": "IL", "18": "IN", "19": "IA", "20": "KS", "21": "KY",
    "22": "LA", "23": "ME", "24": "MD", "25": "MA", "26": "MI", "27": "MN",
    "28": "MS", "29": "MO", "30": "MT", "31": "NE", "32": "NV", "33": "NH",
    "34": "NJ", "35": "NM", "36": "NY", "37": "NC", "38": "ND", "39": "OH",
    "40": "OK", "41": "OR", "42": "PA", "44": "RI", "45": "SC", "46": "SD",
    "47": "TN", "48": "TX", "49": "UT", "50": "VT", "51": "VA", "53": "WA",
    "54": "WV", "55": "WI", "56": "WY", "60": "AS", "66": "GU", "69": "MP",
    "72": "PR", "78": "VI",
}
# The key of the live feature service in the `source_links` of
# `.portolan/metadata.yaml`.
LIVE_SERVICE_KEY = "source-live-service"
# The page that NTAD_CATALOG_PAGE redirects to: an ArcGIS Hub dataset page.
HUB_PAGE_PATTERN = re.compile(r"^https://([^/]+)/datasets/([^/?#]+)")
# The summary of the NTAD catalog entry names the tonnage year in this form.
LIVE_YEAR_PATTERN = re.compile(r"for CY\s*(\d{4})")


# --- Fetching -------------------------------------------------------------
def _fetch(url: str) -> bytes:
    req = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(req, timeout=120) as resp:  # noqa: S310 - fixed https URL
        return resp.read()


def _head_last_modified(url: str) -> str | None:
    req = Request(url, headers={"User-Agent": USER_AGENT}, method="HEAD")
    try:
        with urlopen(req, timeout=30) as resp:  # noqa: S310 - fixed https URL
            return resp.headers.get("Last-Modified")
    except Exception as exc:  # noqa: BLE001 - probe must never crash a manual run
        log(COLLECTION_ID, f"HEAD {url} failed: {exc}")
        return None


def download_archive() -> Path:
    dest = STAGE / "Principal_Ports_NTAD2013_Present.zip"
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    part.write_bytes(_fetch(ARCHIVE_URL))
    part.rename(dest)
    return dest


def latest_vintage_entry(archive: Path) -> tuple[int, str]:
    """(year, member name) of the newest `NTAD<year>_*.zip` member.

    Each edition is one zip file in the top folder of the archive.
    """
    years = _edition_members(archive)
    if not years:
        raise SystemExit(f"no NTAD<year>_*.zip member found in {archive}")
    newest = max(years)
    return newest, years[newest]


def _extract_nested_zips(root: Path) -> None:
    """Extract each `.zip` file below `root` in place, one time.

    The depth of the nested zip files is not the same in all editions.
    """
    for _ in range(3):
        found = list(root.rglob("*.zip"))
        if not found:
            return
        for zpath in found:
            out = zpath.with_suffix("")
            if out.exists():
                continue
            with zipfile.ZipFile(zpath) as zf:
                zf.extractall(out)


def find_vector_source(root: Path) -> Path:
    """The `.gdb` directory below `root` that holds `.gdbtable` files. If
    there is none, the first `.shp` file.

    An extracted `.gdb.zip` gives a folder with the suffix `.gdb` that
    holds the geodatabase folder. GDAL does not read the outer folder.
    """
    gdbs = [p for p in sorted(root.rglob("*.gdb")) if any(p.glob("*.gdbtable"))]
    if gdbs:
        return gdbs[0]
    shapefiles = sorted(root.rglob("*.shp"))
    if shapefiles:
        return shapefiles[0]
    raise SystemExit(f"no .gdb (with .gdbtable files) or .shp found under {root}")


def _xml_metadata_path(extract_root: Path) -> Path:
    found = sorted(extract_root.rglob("Principal_Ports.xml"))
    if not found:
        raise SystemExit(f"no Principal_Ports.xml found under {extract_root}")
    return found[0]


def _data_year_facts(xml_path: Path) -> dict:
    """The years of the "Data as of CY ####." sentences in the edition
    metadata, in document order. The first is in the abstract. The second
    is in the Entity and Attribute Overview."""
    text = xml_path.read_text(encoding="utf-8", errors="replace")
    matches = DATA_YEAR_PATTERN.findall(text)
    if not matches:
        raise SystemExit(f"no 'Data as of CY ####.' claim found in {xml_path}")
    abstract_year = int(matches[0])
    eao_year = int(matches[1]) if len(matches) > 1 else None
    return {
        "data_year": abstract_year,
        "abstract_quote": f"Data as of CY {abstract_year}.",
        "eao_year": eao_year,
        "eao_quote": f"Data as of CY {eao_year}." if eao_year is not None else None,
    }


def _check_abstract(xml_path: Path) -> None:
    """Stop when the edition metadata does not hold a text that the
    documentation quotes from it.

    The texts are ABSTRACT_DEFINITION and each quotation of 5 words or
    more in the `license_note` and the provider descriptions of
    `.portolan/metadata.yaml`.
    """
    text = " ".join(xml_path.read_text(encoding="utf-8", errors="replace").split())
    meta = meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID)
    authored = [meta["license_note"], *[p["description"] for p in meta["providers"]]]
    quotes = [ABSTRACT_DEFINITION]
    for entry in authored:
        quotes += [
            " ".join(q.split()) for q in re.findall(r'"([^"]+)"', entry)
            if len(q.split()) >= 5
        ]
    for quote in quotes:
        if quote not in text:
            raise SystemExit(
                f"{xml_path} does not hold this quoted text: {quote!r}. "
                "Correct the quotation."
            )


def _edition_members(archive: Path) -> dict[int, str]:
    """{edition year: member name} for each `NTAD<year>_*.zip` member."""
    with zipfile.ZipFile(archive) as zf:
        names = zf.namelist()
    members = {}
    for name in names:
        match = VINTAGE_DIR_PATTERN.match(Path(name).name)
        if match and name.lower().endswith(".zip"):
            members[int(match.group(1))] = name
    return members


def _extract_edition(archive: Path, member: str) -> Path:
    """Extract one edition below STAGE and return its folder."""
    root = STAGE / "extracted" / Path(member).stem
    if not root.exists():
        root.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(archive) as zf:
            with zf.open(member) as handle:
                with zipfile.ZipFile(handle) as inner:
                    inner.extractall(root)
    _extract_nested_zips(root)
    return root


def _read_editions(archive: Path) -> tuple[dict, dict]:
    """({edition year: member name}, {edition year: table}) for the
    archive. Each table has upper-case column names."""
    import geopandas as gpd

    members = _edition_members(archive)
    frames = {}
    for year, member in sorted(members.items()):
        frame = gpd.read_file(find_vector_source(_extract_edition(archive, member)))
        frame.columns = [str(c).upper() for c in frame.columns]
        frame["PORT_NAME"] = frame["PORT_NAME"].astype(str).str.strip()
        frames[year] = frame
    return members, frames


def archive_editions(members: dict, frames: dict) -> list[dict]:
    """One record for each edition in the archive, oldest first.

    Each record has the edition label, the member file name, the row
    count, the `PORT` value of the first port in name order as text, and
    the count of distinct `PORT_NAME` values that are also in the newest
    edition.
    """
    latest_names = set(frames[max(frames)]["PORT_NAME"])
    out = []
    for year, frame in frames.items():
        out.append({
            "edition": str(year),
            "file": Path(members[year]).name,
            "rows": int(len(frame)),
            "port_code_example": str(
                frame.sort_values("PORT_NAME")["PORT"].iloc[0]
            ).strip(),
            "names_in_latest": len(set(frame["PORT_NAME"]) & latest_names),
        })
    return out


def import_export_check(frames: dict) -> dict | None:
    """Compare the sign of EXPORTS - IMPORTS between the newest edition
    and the edition before it, for the port names in the two editions.

    A large count of opposite signs shows that the two columns do not
    have the same meaning in the two editions. None if the archive has
    one edition.
    """
    years = sorted(frames)
    if len(years) < 2:
        return None

    def balance(frame) -> pd.Series:
        tons = {
            col: pd.to_numeric(
                frame[col].astype(str).str.replace(",", ""), errors="coerce",
            )
            for col in ("IMPORTS", "EXPORTS")
        }
        diff = tons["EXPORTS"] - tons["IMPORTS"]
        diff.index = frame["PORT_NAME"]
        return diff[~diff.index.duplicated()]

    new, old = balance(frames[years[-1]]), balance(frames[years[-2]])
    shared = new.index.intersection(old.index)
    new, old = new.loc[shared], old.loc[shared]
    comparable = (new != 0) & (old != 0) & new.notna() & old.notna()
    return {
        "edition": str(years[-1]),
        "compared_edition": str(years[-2]),
        "shared_names": int(len(shared)),
        "comparable": int(comparable.sum()),
        "opposite_sign": int(((new * old) < 0)[comparable].sum()),
    }


def stamp_archive_facts() -> None:
    """Measure the editions of the staged archive and write the result
    into collection.json. Then write the documentation again.

    Run: python3 tools/build_usace.py --archive-facts-only
    """
    archive = STAGE / "Principal_Ports_NTAD2013_Present.zip"
    if not archive.is_file():
        raise SystemExit(f"{archive} is absent. Run a full build first.")
    path = COLL_DIR / "collection.json"
    coll = json.loads(path.read_text())
    members, frames = _read_editions(archive)
    editions = archive_editions(members, frames)
    newest = editions[-1]["edition"]
    if newest != str(coll["usace:ntad_edition"]):
        raise SystemExit(
            f"the newest edition in the staged archive is {newest}, but "
            f"collection.json has edition {coll['usace:ntad_edition']}"
        )
    _check_abstract(_xml_metadata_path(
        STAGE / "extracted" / Path(editions[-1]["file"]).stem
    ))
    coll["usace:archive_editions"] = editions
    coll["usace:import_export_check"] = import_export_check(frames)
    path.write_text(json.dumps(coll, indent=2, ensure_ascii=False) + "\n")
    log(COLLECTION_ID, f"usace:archive_editions written ({len(editions)} editions)")
    docs()


def _resolved_url(url: str) -> str:
    """The URL after the redirects of `url`."""
    req = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(req, timeout=120) as resp:  # noqa: S310 - fixed https URL
        return resp.geturl()


def _live_service_url() -> str:
    """The feature service that `.portolan/metadata.yaml` links to."""
    meta = meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID)
    return next(
        link["href"] for link in meta["source_links"]
        if link["key"] == LIVE_SERVICE_KEY
    )


def live_source_check(data_path: Path) -> dict:
    """Compare the live source with the GeoParquet file at `data_path`.

    Reads two things from the network. The first is the summary of the
    NTAD catalog entry (NTAD_CATALOG_PAGE), which names a tonnage year.
    The second is the `port` and `total` fields of the feature service
    that `.portolan/metadata.yaml` links to. The result holds the time of
    the check. It does not hold the rows of the service.
    """
    import duckdb

    page = _resolved_url(NTAD_CATALOG_PAGE)
    hub = HUB_PAGE_PATTERN.match(page)
    if not hub:
        raise ValueError(f"{NTAD_CATALOG_PAGE} resolved to {page}, not a dataset page")
    host, slug = hub.groups()
    found = json.loads(_fetch(
        f"https://{host}/api/v3/datasets?filter%5Bslug%5D={url_quote(slug, safe='')}"
    ))["data"]
    if len(found) != 1:
        raise ValueError(f"{len(found)} catalog entries have the slug {slug}")
    summary = " ".join(found[0]["attributes"]["snippet"].split())
    year = LIVE_YEAR_PATTERN.search(summary)
    if not year:
        raise ValueError(f"no tonnage year in the catalog summary: {summary!r}")

    service = _live_service_url()
    reply = json.loads(_fetch(
        f"{service}/query?where=1%3D1&outFields=port,portname,total"
        "&returnGeometry=false&f=json"
    ))
    if "features" not in reply or reply.get("exceededTransferLimit"):
        raise ValueError(f"{service} did not return all rows in one reply")
    live = {
        str(f["attributes"]["port"]).strip(): f["attributes"]
        for f in reply["features"]
    }
    con = duckdb.connect()
    here = con.execute(
        "SELECT port_code, port_name, total_tons FROM read_parquet(?) "
        "ORDER BY total_tons DESC, port_code", [str(data_path)],
    ).fetchall()
    con.close()
    shared = [(code, name, tons) for code, name, tons in here if code in live]
    largest = None
    if here and here[0][0] in live:
        code, name, tons = here[0]
        largest = {
            "port_code": code,
            "port_name": name,
            "total_tons": int(tons),
            "service_total": int(live[code]["total"]),
        }
    return {
        "checked": now_iso(),
        "catalog_page": page,
        "catalog_summary": summary,
        "catalog_year_text": year.group(0),
        "catalog_year": year.group(1),
        "service": service,
        "service_rows": len(reply["features"]),
        "shared_port_codes": len(shared),
        "total_differs": sum(
            1 for code, _name, tons in shared if live[code]["total"] != tons
        ),
        "largest_port": largest,
    }


def stamp_live_source_facts() -> None:
    """Measure the live source and write the result into collection.json.
    Then write the documentation again. No data rebuild.

    Run: python3 tools/build_usace.py --live-source-facts-only
    """
    path = COLL_DIR / "collection.json"
    check = live_source_check(COLL_DIR / f"{COLLECTION_ID}.parquet")
    coll = json.loads(path.read_text())
    coll["usace:live_source_check"] = check
    path.write_text(json.dumps(coll, indent=2, ensure_ascii=False) + "\n")
    log(COLLECTION_ID, f"usace:live_source_check written: {check}")
    docs()


def derive_state(port_name: str) -> str | None:
    if port_name in STATE_SPECIAL_CASE:
        return STATE_SPECIAL_CASE[port_name]
    codes = [c for c in STATE_PATTERN.findall(port_name) if c in USPS_CODES]
    return codes[0] if codes else None


# --- probe / build --------------------------------------------------------
def probe() -> bool:
    """Log the Last-Modified header of the archive and the recorded
    edition. Always True, because the header does not show the edition."""
    coll_path = COLL_DIR / "collection.json"
    if not coll_path.is_file():
        log(COLLECTION_ID, "no collection.json yet; due=True")
        return True
    recorded_vintage = json.loads(coll_path.read_text()).get("usace:ntad_edition")
    last_modified = _head_last_modified(ARCHIVE_URL)
    log(
        COLLECTION_ID,
        f"recorded vintage: {recorded_vintage}; archive Last-Modified: "
        f"{last_modified or 'unknown (HEAD failed)'}",
    )
    # The archive has no HTTP signal for a new edition. A manual run
    # always does a rebuild.
    return True


def _connect(data_path: Path):
    """A DuckDB connection with view `t` on the GeoParquet file."""
    import duckdb

    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    con.execute(f"CREATE VIEW t AS SELECT * FROM read_parquet('{data_path}')")
    return con


def docs() -> None:
    """Write README.md, AGENTS.md and the documentation fields of
    collection.json again. No network call and no data rebuild.

    Run: python3 tools/build_usace.py --docs-only
    """
    coll = json.loads((COLL_DIR / "collection.json").read_text())
    vintage = coll["usace:ntad_edition"]
    data_year = coll["usace:data_year"]
    eao_year = coll.get("usace:data_year_entity_attribute")
    editions = coll.get("usace:archive_editions")
    trade_check = coll.get("usace:import_export_check")
    live_check = coll.get("usace:live_source_check")
    data_path = COLL_DIR / f"{COLLECTION_ID}.parquet"

    con = _connect(data_path)
    stats = _measure(con)
    con.close()
    _check_declared_types(data_path, _table_columns(stats))

    _sync_collection_json(vintage, data_year, stats)
    readme_lib.write_readme(
        SUB_CATALOG, COLLECTION_ID,
        _readme_body(
            vintage, data_year, stats, editions, trade_check, live_check,
        ),
    )
    _write_agents_md(
        vintage, data_year, eao_year, stats, editions, trade_check, live_check,
    )
    log(COLLECTION_ID,
        "README.md, AGENTS.md and collection.json documentation fields "
        "written (docs-only; no network, no rebuild)")


def styles_only() -> None:
    """Write styles/*.json and the thumbnail again from the built
    GeoParquet file.

    Run: python3 tools/build_usace.py --styles-only
    """
    coll = json.loads((COLL_DIR / "collection.json").read_text())
    vintage = coll["usace:ntad_edition"]
    data_path = COLL_DIR / f"{COLLECTION_ID}.parquet"
    pmtiles_path = COLL_DIR / f"{COLLECTION_ID}.pmtiles"

    con = _connect(data_path)
    stats = _measure(con)
    con.close()

    styles_lib.write_style_files(COLL_DIR, _style_docs(pmtiles_path.name, stats))
    styles_lib.polish_styles(COLL_DIR)
    thumb_lib.render_default_thumbnail(
        COLL_DIR, data_path, COLL_DIR / "thumbnail.png", sized_points=True,
    )
    log(COLLECTION_ID, f"styles rebuilt for vintage {vintage} (no rebuild, no network)")


def _measure(con) -> dict:
    row_count = con.execute("SELECT count(*) FROM t").fetchone()[0]
    bbox_row = con.execute(
        "SELECT min(ST_X(geometry)), min(ST_Y(geometry)), "
        "max(ST_X(geometry)), max(ST_Y(geometry)) FROM t"
    ).fetchone()
    top_tonnage = con.execute(
        "SELECT port_name, state, total_tons FROM t ORDER BY total_tons DESC LIMIT 5"
    ).fetchall()
    type_counts = con.execute(
        "SELECT port_type, count(*) FROM t GROUP BY port_type ORDER BY 1"
    ).fetchall()
    no_state = con.execute("SELECT count(*) FROM t WHERE state IS NULL").fetchone()[0]
    no_foreign = con.execute(
        "SELECT count(*) FROM t WHERE foreign_tons = 0"
    ).fetchone()[0]
    no_county = con.execute("SELECT count(*) FROM t WHERE county_geoid IS NULL").fetchone()[0]
    no_foreign_by_type = con.execute(
        "SELECT port_type, count(*) FROM t WHERE foreign_tons = 0 "
        "GROUP BY port_type ORDER BY 2 DESC, 1"
    ).fetchall()
    identity_fail = con.execute(
        "SELECT count(*) FROM t WHERE total_tons != domestic_tons + foreign_tons "
        "OR foreign_tons != import_tons + export_tons"
    ).fetchone()[0]
    keys = con.execute(
        "SELECT count(DISTINCT port_code), count(DISTINCT port_name), "
        "count(DISTINCT rank), min(rank), max(rank), "
        "count(*) FILTER (WHERE regexp_full_match(port_code, '[0-9]+')) FROM t"
    ).fetchone()
    states = [
        r[0] for r in con.execute(
            "SELECT DISTINCT state FROM t WHERE state IS NOT NULL ORDER BY 1"
        ).fetchall()
    ]
    type_states = {
        r[0]: r[1] for r in con.execute(
            "SELECT port_type, list(DISTINCT state ORDER BY state) FROM t "
            "WHERE state IS NOT NULL GROUP BY port_type"
        ).fetchall()
    }
    # The port names that hold more than one USPS code.
    multi_state = [
        (name, state) for name, state in con.execute(
            "SELECT port_name, state FROM t ORDER BY port_name"
        ).fetchall()
        if len({c for c in USPS_TOKEN_PATTERN.findall(name) if c in USPS_CODES}) > 1
    ]
    # The ports where `state` is not the state of `county_geoid`.
    state_mismatch = [
        (name, state, geoid, STATE_FIPS_USPS.get(geoid[:2]))
        for name, state, geoid in con.execute(
            "SELECT port_name, state, county_geoid FROM t WHERE state IS NOT "
            "NULL AND county_geoid IS NOT NULL ORDER BY port_name"
        ).fetchall()
        if STATE_FIPS_USPS.get(geoid[:2]) != state
    ]
    share = con.execute(
        "SELECT net_export_share FROM t WHERE net_export_share IS NOT NULL"
    ).df()["net_export_share"]
    # Diverging edges with the break at 0. Three colors are below 0 and
    # three colors are at 0 or above.
    export_edges, export_breaks = styles_lib.diverging_edges(
        share,
        neg_colors=["#7f2704", "#d94801", "#fd8d3c"],
        pos_colors=["#9ecae1", "#4292c6", "#08519c"],
        round_to=3,
    )
    # The breaks of the default style are quantiles of `total_tons` in
    # this edition.
    totals = con.execute("SELECT total_tons FROM t").df()["total_tons"]
    tonnage_breaks = [int(totals.quantile(q)) for q in (0.25, 0.5, 0.75, 0.9)]
    tonnage_colors = ["#c9d6e3", "#8ca7bf", "#5c7f9e", "#2f5f7e", "#0b2e4a"]
    total_tons_edges = [(None, tonnage_colors[0])] + list(
        zip(tonnage_breaks, tonnage_colors[1:])
    )
    return {
        "row_count": row_count,
        "bbox": bbox_row,
        "top_tonnage": top_tonnage,
        "type_counts": type_counts,
        "no_state": no_state,
        "no_foreign": no_foreign,
        "no_county": no_county,
        "no_foreign_by_type": no_foreign_by_type,
        "identity_fail": identity_fail,
        "port_code_distinct": keys[0],
        "port_name_distinct": keys[1],
        "rank_distinct": keys[2],
        "rank_min": keys[3],
        "rank_max": keys[4],
        "port_code_digits": keys[5],
        "states": states,
        "type_states": type_states,
        "multi_state": multi_state,
        "state_mismatch": state_mismatch,
        "total_tons_edges": total_tons_edges,
        "total_tons_breaks": tonnage_breaks,
        "export_share_edges": export_edges,
        "export_share_breaks": export_breaks,
    }


def build() -> None:
    log(COLLECTION_ID, "downloading the ROSA P Principal Ports archive")
    archive = download_archive()
    vintage_year, vintage_entry = latest_vintage_entry(archive)
    log(COLLECTION_ID, f"latest vintage in archive: {vintage_year} ({vintage_entry})")

    extract_root = _extract_edition(archive, vintage_entry)
    vector_path = find_vector_source(extract_root)
    log(COLLECTION_ID, f"reading {vector_path}")

    xml_path = _xml_metadata_path(extract_root)
    _check_abstract(xml_path)
    data_year_facts = _data_year_facts(xml_path)
    data_year = data_year_facts["data_year"]
    log(
        COLLECTION_ID,
        f"data year in the abstract: {data_year}. Data year in the Entity "
        f"and Attribute Overview: {data_year_facts['eao_year']}",
    )
    members, frames = _read_editions(archive)
    editions = archive_editions(members, frames)
    trade_check = import_export_check(frames)
    log(COLLECTION_ID, f"archive editions: {editions}")
    log(COLLECTION_ID, f"import and export check: {trade_check}")

    import geopandas as gpd

    gdf = gpd.read_file(vector_path)
    if gdf.crs is not None and gdf.crs.to_epsg() != 4326:
        gdf = gdf.to_crs(4326)
    log(COLLECTION_ID, f"{len(gdf)} port rows, columns: {list(gdf.columns)}")

    port_code = gdf["PORT"].astype(str).str.strip()
    port_name = gdf["PORT_NAME"].astype(str).str.strip()
    type_col = gdf["TYPE"].astype(str).str.strip() if "TYPE" in gdf.columns else None
    rank_col = pd.to_numeric(gdf["RANK"], errors="coerce").astype("Int64") if "RANK" in gdf.columns else pd.array([pd.NA] * len(gdf), dtype="Int64")
    foreign_col = "FOREIGN_" if "FOREIGN_" in gdf.columns else "FOREIGN"

    out = pd.DataFrame({
        "port_code": port_code,
        "port_name": port_name,
        "port_type": type_col.map(TYPE_LABELS) if type_col is not None else pd.NA,
        "state": port_name.map(derive_state),
        "rank": rank_col,
        "total_tons": pd.to_numeric(gdf["TOTAL"], errors="coerce").astype("int64"),
        "foreign_tons": pd.to_numeric(gdf[foreign_col], errors="coerce").astype("int64"),
        "domestic_tons": pd.to_numeric(gdf["DOMESTIC"], errors="coerce").astype("int64"),
        "import_tons": pd.to_numeric(gdf["IMPORTS"], errors="coerce").astype("int64"),
        "export_tons": pd.to_numeric(gdf["EXPORTS"], errors="coerce").astype("int64"),
    })
    # Derived: (exports - imports) / foreign tonnage. NULL where the
    # foreign tonnage is 0.
    foreign = out["foreign_tons"].astype("float64")
    share = (out["export_tons"] - out["import_tons"]).astype("float64") / foreign
    out["net_export_share"] = share.where(foreign != 0)
    n_no_type = int(out["port_type"].isna().sum())
    n_no_rank = int(out["rank"].isna().sum())
    log(COLLECTION_ID, f"{n_no_type} row(s) with no port_type, {n_no_rank} with no rank")

    gdf_out = gpd_from(out, gdf.geometry.values)

    # county_geoid: point-in-polygon join to the TIGER counties. The join
    # does not move a point. A point in no county polygon gets NULL.
    gdf_out = gdf_out.set_index("port_name", drop=False)
    gdf_out, county_join_report = tiger_lib.spatial_join(gdf_out, level="county")
    gdf_out = gdf_out.reset_index(drop=True)
    log(COLLECTION_ID, f"county_geoid spatial join: {county_join_report}")
    gdf_out = gdf_out[COLUMN_ORDER + ["geometry"]]

    COLL_DIR.mkdir(parents=True, exist_ok=True)
    unsorted = STAGE / "unsorted.parquet"
    gdf_out.to_parquet(unsorted)
    final_parquet = STAGE / f"{COLLECTION_ID}.parquet"
    check = tiles_lib.gpio_sort(unsorted, final_parquet)
    log(COLLECTION_ID, f"gpio check: {check}")

    import shutil
    shutil.copy2(final_parquet, COLL_DIR / final_parquet.name)
    data_path = COLL_DIR / final_parquet.name

    con = _connect(data_path)
    stats = _measure(con)
    con.close()
    log(COLLECTION_ID, f"top 5 by total tonnage: {stats['top_tonnage']}")
    columns = _table_columns(stats)
    _check_declared_types(data_path, columns)

    include_props = [
        "port_code", "port_name", "port_type", "state", "rank",
        "total_tons", "foreign_tons", "domestic_tons", "import_tons",
        "export_tons", "net_export_share",
    ]
    pmtiles_path = COLL_DIR / f"{COLLECTION_ID}.pmtiles"
    tile_stats = tiles_lib.tylertoo(
        final_parquet, pmtiles_path,
        layer="ports", name="USACE Principal Ports",
        description=f"The {stats['row_count']} largest US ports by total "
                     f"tonnage ({vintage_year} vintage), from USACE's "
                     "Waterborne Commerce Statistics Center via BTS NTAD.",
        attribution="USACE / BTS NTAD (public domain)",
        include=include_props,
    )
    log(COLLECTION_ID, f"tylertoo: {tile_stats}")

    styles_lib.write_style_files(COLL_DIR, _style_docs(pmtiles_path.name, stats))

    thumb_lib.render_thumbnail(
        COLL_DIR / "styles" / "total-tonnage.json", data_path,
        COLL_DIR / "thumbnail.png", sized_points=True,
    )

    try:
        live_check = live_source_check(data_path)
    except Exception as exc:  # noqa: BLE001 - the live source is not the data source
        log(COLLECTION_ID, f"live source check failed: {exc}")
        live_check = None
    log(COLLECTION_ID, f"live source check: {live_check}")

    extra_fields = {
        "usace:ntad_edition": str(vintage_year),
        "usace:data_year": str(data_year),
        "usace:data_year_entity_attribute": (
            str(data_year_facts["eao_year"])
            if data_year_facts["eao_year"] is not None else None
        ),
        "usace:archive_editions": editions,
        "usace:import_export_check": trade_check,
        "usace:live_source_check": live_check,
        "usace:extracted": now_iso(),
    }
    stac_lib.write_collection(
        sub_catalog=SUB_CATALOG,
        collection_id=COLLECTION_ID,
        title="USACE Principal Ports",
        description=_description(str(vintage_year), data_year, stats),
        keywords=[
            "ports", "maritime", "shipping", "tonnage", "waterborne commerce",
            "USACE", "NTAD", "harbors", "coastal", "inland waterways",
            "Great Lakes",
        ],
        bbox=list(stats["bbox"]),
        # The temporal extent is the tonnage year. It is not the NTAD
        # edition year.
        temporal=(f"{data_year}-01-01T00:00:00Z", f"{data_year}-12-31T23:59:59Z"),
        row_count=stats["row_count"],
        columns=columns,
        data_path=data_path,
        data_title="USACE Principal Ports, GeoParquet (points)",
        data_description=DATA_DESCRIPTION,
        pmtiles_path=pmtiles_path,
        pmtiles_title="USACE Principal Ports, PMTiles (layer: ports)",
        pmtiles_description=PMTILES_DESCRIPTION,
        thumbnail_description=THUMBNAIL_DESCRIPTION,
        styles=_style_entries(),
        extra_fields=extra_fields,
    )

    readme_lib.write_readme(
        SUB_CATALOG, COLLECTION_ID,
        _readme_body(
            str(vintage_year), data_year, stats, editions, trade_check,
            live_check,
        ),
    )
    _write_agents_md(
        str(vintage_year), data_year, data_year_facts["eao_year"], stats,
        editions, trade_check, live_check,
    )

    touched = stac_lib.regenerate_links()
    log(COLLECTION_ID, f"regenerated child links in {len(touched)} catalog.json file(s)")
    doc_touched = stac_lib.regenerate_catalog_docs()
    log(COLLECTION_ID, f"regenerated collections table in {len(doc_touched)} README(s)")
    log(COLLECTION_ID, "build complete")


def gpd_from(df: pd.DataFrame, geometry):
    import geopandas as gpd
    return gpd.GeoDataFrame(df, geometry=geometry, crs="EPSG:4326")


# --- Styles -----------------------------------------------------------------
def _style_docs(pmtiles_name: str, stats: dict) -> dict:
    match, step = styles_lib.match, styles_lib.step
    circle = styles_lib.circle_layer
    source_id = "ports"
    layer = "ports"
    portolan_collection = f"{SUB_CATALOG}/{COLLECTION_ID}"
    attribution = "USACE / BTS NTAD (public domain)"

    total_radius = [
        "interpolate", ["linear"], ["get", "total_tons"],
        1_000_000, 4, 20_000_000, 9, 60_000_000, 15, 300_000_000, 26,
    ]
    tonnage_edges = stats["total_tons_edges"]
    total_tonnage = styles_lib.style_doc(
        pmtiles_name, "Total tonnage", [
            circle(
                "ports", source_id, layer,
                color=step("total_tons", tonnage_edges[0][1], tonnage_edges[1:]),
                radius=total_radius,
            ),
        ], attribution, source_id=source_id,
        portolan_collection=portolan_collection,
    )

    foreign_share_expr = [
        "/", ["*", ["get", "foreign_tons"], 1.0], ["max", ["get", "total_tons"], 1],
    ]
    foreign_domestic = styles_lib.style_doc(
        pmtiles_name, "Foreign vs domestic", [
            circle(
                "ports", source_id, layer,
                color=[
                    "interpolate", ["linear"], foreign_share_expr,
                    0, "#08306b", 0.25, "#4292c6", 0.5, "#9ecae1",
                    0.75, "#fdae6b", 1, "#a63603",
                ],
                radius=["interpolate", ["linear"], ["get", "total_tons"],
                        1_000_000, 4, 300_000_000, 22],
            ),
        ], attribution, source_id=source_id,
        portolan_collection=portolan_collection,
    )

    export_edges = stats["export_share_edges"]
    import_export = styles_lib.style_doc(
        pmtiles_name, "Import vs export balance", [
            circle(
                "no-foreign", source_id, layer, color="#6b7280", radius=2.5,
                filter_=["==", ["get", "foreign_tons"], 0],
            ),
            circle(
                "balance", source_id, layer,
                color=step(
                    "net_export_share", export_edges[0][1], export_edges[1:],
                ),
                radius=["interpolate", ["linear"], ["get", "total_tons"],
                        1_000_000, 4, 300_000_000, 22],
                filter_=["!=", ["get", "foreign_tons"], 0],
            ),
        ], attribution, source_id=source_id,
        portolan_collection=portolan_collection,
    )

    port_type = styles_lib.style_doc(
        pmtiles_name, "Port type", [
            circle(
                "ports", source_id, layer,
                color=match("port_type", [
                    ("coastal", "#1b4965"), ("inland", "#62929e"),
                    ("great_lakes", "#bee9e8"),
                ], fallback="#9aa0a6"),
                radius=["interpolate", ["linear"], ["get", "total_tons"],
                        1_000_000, 4, 300_000_000, 20],
            ),
        ], attribution, source_id=source_id,
        portolan_collection=portolan_collection,
    )

    great_lakes_inland = styles_lib.style_doc(
        pmtiles_name, "Great Lakes & inland highlight", [
            circle(
                "coastal-dim", source_id, layer, color="#4b5563", radius=3,
                filter_=["==", ["get", "port_type"], "coastal"],
            ),
            circle(
                "noncoastal", source_id, layer,
                color=match("port_type", [
                    ("inland", "#2a9d8f"), ("great_lakes", "#118ab2"),
                ], fallback="#9aa0a6"),
                radius=["interpolate", ["linear"], ["get", "total_tons"],
                        1_000_000, 5, 60_000_000, 16],
                filter_=["!=", ["get", "port_type"], "coastal"],
            ),
        ], attribution, source_id=source_id,
        portolan_collection=portolan_collection,
    )

    return {
        "total-tonnage.json": total_tonnage,
        "foreign-domestic-share.json": foreign_domestic,
        "import-export-balance.json": import_export,
        "port-type.json": port_type,
        "great-lakes-inland.json": great_lakes_inland,
    }


# --- Documentation ----------------------------------------------------------
def _check_declared_types(parquet_path: Path, columns: list) -> None:
    """Stop when a declared column type does not match the Parquet file."""
    import pyarrow.parquet as pq

    arrow_names = {
        "string": {"string", "large_string"},
        "int32": {"int32"},
        "int64": {"int64"},
        "float64": {"double"},
        "bool": {"bool"},
        "geometry": {"binary", "large_binary"},
    }
    schema = pq.read_schema(parquet_path)
    declared = {c["name"]: c["type"] for c in columns}
    if list(declared) != schema.names:
        raise SystemExit(
            f"{parquet_path.name}: declared columns {list(declared)} do not "
            f"match the file columns {schema.names}"
        )
    for field in schema:
        want, have = declared[field.name], str(field.type)
        ok = have.startswith("struct") if want == "struct" else have in arrow_names[want]
        if not ok:
            raise SystemExit(
                f"{parquet_path.name}: column {field.name} is {have} in the "
                f"file but {want} in table:columns"
            )


def _table_columns(stats: dict) -> list:
    n = stats["row_count"]
    digits = (
        " All values in this edition have digits only."
        if stats["port_code_digits"] == n else ""
    )
    rank_note = (
        f" Values {stats['rank_min']} to {stats['rank_max']}, each one time."
        if stats["rank_distinct"] == n else ""
    )
    total_note = (
        " Equal to domestic_tons + foreign_tons in all rows of this edition."
        if stats["identity_fail"] == 0 else ""
    )
    foreign_note = (
        " Equal to import_tons + export_tons in all rows of this edition."
        if stats["identity_fail"] == 0 else ""
    )
    descriptions = {
        "port_code": "Source `PORT` column (\"USACE assigned port code "
            f"identifier\"), stored as text.{digits} The form of the code "
            "is not the same in all editions of the archive (see AGENTS.md).",
        "port_name": "Source `PORT_NAME` column. The data dictionary "
            "states \"Port name as deemed by legistlation or by "
            "municipality.\" (spelling as in the source).",
        "port_type": "Derived. `coastal`, `inland` or `great_lakes`, from "
            "the source `TYPE` codes C (\"Coastal\"), I (\"Inland\") and L "
            "(\"Lake\"). This catalog writes `great_lakes` for L.",
        "state": "Derived. The first two-letter USPS code in `port_name`. "
            "This edition has no state column. NULL where the name has no "
            f"code ({stats['no_state']} row(s)). Not the state of "
            f"`county_geoid` in {len(stats['state_mismatch'])} row(s) (see "
            "AGENTS.md).",
        "rank": "Source `RANK` column (\"Numerical rank denoting the top "
            f"150 ports in total tonnage\").{rank_note}",
        "total_tons": "Source `TOTAL` column (\"Commodity tonnage total.\"), "
            f"in short tons.{total_note}",
        "foreign_tons": "Source `FOREIGN_` column (\"Commodity tonnage "
            f"foreign\"), in short tons.{foreign_note}",
        "domestic_tons": "Source `DOMESTIC` column (\"Commodity tonnage "
            "domestic.\"), in short tons.",
        "import_tons": "Source `IMPORTS` column (\"Commodity tonnage imports "
            "to port.\"), in short tons.",
        "export_tons": "Source `EXPORTS` column (\"Commodity tonnage exports "
            "from port\"), in short tons.",
        "net_export_share": "Derived. (export_tons - import_tons) / "
            "foreign_tons. Positive where `export_tons` is larger than "
            "`import_tons`. See the import and export quirk in AGENTS.md. "
            f"NULL where foreign_tons is 0 ({stats['no_foreign']} row(s)).",
        "county_geoid": "Derived. Census county GEOID from a "
            "point-in-polygon join to US Census TIGER/Line counties. NULL "
            "where the point is in no county polygon "
            f"({stats['no_county']} row(s)).",
        "state_geoid": "Derived. The first two characters of `county_geoid`.",
        "geometry": "Point (WKB, OGC:CRS84). The source gives one point for "
            "each port. The builder reprojects the point if the source "
            "uses a different coordinate system.",
        "bbox": "Derived. GeoParquet 1.1 bounding-box covering column "
            "(xmin, ymin, xmax, ymax). For a point, it repeats the "
            "coordinates.",
    }
    type_map = {
        "port_code": "string", "port_name": "string", "port_type": "string",
        "state": "string", "rank": "int64", "total_tons": "int64",
        "foreign_tons": "int64", "domestic_tons": "int64",
        "import_tons": "int64", "export_tons": "int64",
        "net_export_share": "float64", "county_geoid": "string",
        "state_geoid": "string",
    }
    cols = [
        {"name": name, "type": type_map[name], "description": descriptions[name]}
        for name in COLUMN_ORDER
    ]
    cols.append({"name": "geometry", "type": "geometry",
                 "description": descriptions["geometry"]})
    cols.append({"name": "bbox", "type": "struct",
                 "description": descriptions["bbox"]})
    return cols


def _data_year_quote(data_year) -> str:
    """The sentence that `_data_year_facts` matches in the edition metadata."""
    return f"Data as of CY {data_year}."


def _description(vintage, data_year, stats: dict) -> str:
    top = "; ".join(name for name, _state, _tons in stats["top_tonnage"][:3])
    body = (
        f"US Principal Ports, NTAD {vintage} edition: {stats['row_count']} "
        "ports that the US Army Corps of Engineers (USACE) ranks by total "
        "tonnage, with total, domestic, foreign, import and export tonnage "
        "in short tons, a port type and a derived state. The edition "
        f"metadata states \"{_data_year_quote(data_year)}\" The three "
        f"ports with the most tonnage: {top}. Each port is one point. Read "
        "[AGENTS.md](AGENTS.md) for the units, the keys and the other "
        "editions in the archive."
    )
    return meta_lib.render_description(
        meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID), body,
    )


def _style_entries() -> list:
    return [
        {"file": "total-tonnage.json", "title": "Total tonnage", "default": True,
         "description": "Circle size and color show total tonnage."},
        {"file": "foreign-domestic-share.json", "title": "Foreign vs domestic",
         "default": False,
         "description": "Color shows the foreign share of total tonnage."},
        {"file": "import-export-balance.json", "title": "Import vs export balance",
         "default": False, "description": (
             "Diverging ramp of `net_export_share` with the break at 0: blue "
             "where `export_tons` is larger than `import_tons`, orange where "
             "`import_tons` is larger. Ports with no foreign tonnage are grey."
         )},
        {"file": "port-type.json", "title": "Port type", "default": False,
         "description": "One color for each `port_type`."},
        {"file": "great-lakes-inland.json", "title": "Great Lakes & inland highlight",
         "default": False, "description": (
             "`great_lakes` and `inland` ports are in color. `coastal` ports "
             "are grey."
         )},
    ]


DATA_DESCRIPTION = (
    "One row for each port, with a point in OGC:CRS84. AGENTS.md has tested "
    "DuckDB queries."
)
PMTILES_DESCRIPTION = (
    "Vector tiles of the same ports for web maps, with the attributes that "
    "the styles use."
)
THUMBNAIL_DESCRIPTION = (
    "Preview of the contiguous United States in the default Total tonnage "
    "style."
)


def _sync_collection_json(vintage, data_year, stats: dict) -> None:
    """Write the documentation fields of collection.json again.

    The data fields stay as they are: sizes, checksums, extent, row counts
    and `updated`. Use this after a change to a description in this file
    or to `.portolan/metadata.yaml`, when the data did not change.
    """
    path = COLL_DIR / "collection.json"
    before = path.read_text()
    coll = json.loads(before)
    meta = meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID)

    coll["description"] = _description(vintage, data_year, stats)
    coll["license"] = meta["license"]
    coll["providers"] = [*meta["providers"], HOST_PROVIDER]
    coll["attribution"] = meta["attribution"]
    coll["table:columns"] = _table_columns(stats)

    assets = coll["assets"]
    assets["data"]["description"] = DATA_DESCRIPTION
    assets["pmtiles"]["description"] = PMTILES_DESCRIPTION
    assets["thumbnail"]["description"] = THUMBNAIL_DESCRIPTION
    for style in _style_entries():
        asset = assets["style-" + Path(style["file"]).stem]
        asset["title"] = style["title"]
        asset["description"] = style["description"]

    # Link order follows lib.stac.write_collection.
    old = coll["links"]
    head_rels = ("root", "parent", "describedby", "agents")
    nav_rels = stac_lib.NAV_CONTRACT_RELS
    replaced = (*head_rels, *nav_rels, "via", "license", "related")
    _source_assets, source_links = stac_lib.source_asset_links(meta)
    coll["links"] = [
        *[link for link in old if link["rel"] in head_rels],
        {"rel": "via", "href": meta["source_page"], "type": "text/html",
         "title": f"{meta['source_name']} (original source)"},
        {"rel": "license", "href": meta["license_url"], "type": "text/html",
         "title": meta["license_title"]},
        *[link for link in old if link["rel"] in nav_rels],
        *source_links,
        *meta.get("links", []),
        *[link for link in old if link["rel"] not in replaced],
    ]

    after = json.dumps(coll, indent=2, ensure_ascii=False) + "\n"
    if after != before:
        path.write_text(after)


def _type_rows(stats: dict) -> str:
    return "\n".join(f"| {t} | {c:,} |" for t, c in stats["type_counts"])


def _non_contiguous(stats: dict) -> str:
    return ", ".join(s for s in NON_CONTIGUOUS if s in stats["states"])


def _other_editions(editions: list | None, vintage) -> list:
    return [e for e in editions or [] if str(e["edition"]) != str(vintage)]


def _trade_check_sentence(check: dict | None) -> str:
    """The measured comparison of the import and export columns with the
    edition before. Empty when collection.json has no such value."""
    if not check or not check["opposite_sign"]:
        return ""
    return (
        f"{check['comparable']} port names are in the {check['edition']} "
        f"edition and in the {check['compared_edition']} edition with "
        "`EXPORTS` not equal to `IMPORTS` in each. For "
        f"{check['opposite_sign']} of them, the larger of the two columns "
        "is not the same column in the two editions. This catalog "
        f"publishes the two columns as the {check['edition']} edition has "
        "them. Compare with a second source before you use `import_tons`, "
        "`export_tons` or `net_export_share` for the direction of trade."
    )


def _live_source_text(check: dict | None, data_year) -> str:
    """The measured comparison with the live source, and a claim check on
    the value of this collection that it prints. Empty when collection.json
    has no `usace:live_source_check` value."""
    if not check:
        return ""
    day = check["checked"][:10]
    newer = int(check["catalog_year"]) > int(data_year)
    text = (
        "The live source now publishes a newer year than this collection. "
        if newer else ""
    )
    text += (
        f"On {day}, the summary of the [NTAD catalog entry]"
        f"({check['catalog_page']}) held the text "
        f"\"{check['catalog_year_text']}\". This collection holds "
        f"{data_year} tonnage. On the same date, "
        f"{check['shared_port_codes']} port codes were in the "
        f"[BTS feature service]({check['service']}) and in this collection, "
        f"and the total tonnage was different for {check['total_differs']} "
        "of them."
    )
    largest = check.get("largest_port")
    largest_check = ""
    if largest:
        text += (
            f" For `{largest['port_name']}`, the service gave "
            f"{largest['service_total']:,} short tons and this collection "
            f"gives {largest['total_tons']:,}."
        )
        largest_check = "\n" + readme_lib.claim_check(
            "usace-largest-port-total",
            f"SELECT count(*) AS n FROM read_parquet('{DATA_URL}') WHERE "
            f"port_code = '{largest['port_code']}' AND total_tons = "
            f"{largest['total_tons']} HAVING n != 1;",
        )
    if newer:
        text += " This collection does not hold the newer data."
    return text + largest_check


def _readme_body(
    vintage, data_year, stats: dict, editions: list | None,
    trade_check: dict | None, live_check: dict | None = None,
) -> str:
    n = stats["row_count"]
    top_rows = "\n".join(
        f"| {i + 1} | {name} | {state or ''} | {tons:,} |"
        for i, (name, state, tons) in enumerate(stats["top_tonnage"])
    )
    bbox = stats["bbox"]
    others = _other_editions(editions, vintage)
    other_text = (
        f" The archive holds {len(others)} more edition(s). Port codes and "
        "port names do not match across the editions. AGENTS.md shows the "
        "measured overlap."
        if others else ""
    )
    zero_foreign_check = readme_lib.claim_check(
        "usace-zero-foreign-count",
        f"SELECT count(*) AS n FROM read_parquet('{DATA_URL}') WHERE "
        f"foreign_tons = 0 HAVING n != {stats['no_foreign']};",
    )
    county_check = readme_lib.claim_check(
        "usace-no-county-count",
        f"SELECT count(*) AS n FROM read_parquet('{DATA_URL}') WHERE "
        f"county_geoid IS NULL HAVING n != {stats['no_county']};",
    )
    return f"""
The {n} US ports in the NTAD {vintage} edition of **Principal Ports**. The
US Army Corps of Engineers (USACE) compiles the dataset and the Bureau of
Transportation Statistics (BTS) distributes it in the
[National Transportation Atlas Database (NTAD)]({NTAD_CATALOG_PAGE}). The
edition metadata states: "{ABSTRACT_DEFINITION}" It also states
"{_data_year_quote(data_year)}" Each port has total, domestic, foreign,
import and export tonnage in **short tons**, a `port_type` and a derived
`state`. Read [AGENTS.md](AGENTS.md) for the units, the keys and tested
queries.

## Port type

| `port_type` | Ports |
|---|---:|
{_type_rows(stats)}

## Top 5 by total tonnage

| Rank | Port | `state` | Total tons |
|---|---|---|---:|
{top_rows}

## Coverage

The extent of the points is
[{bbox[0]:.4f}, {bbox[1]:.4f}, {bbox[2]:.4f}, {bbox[3]:.4f}] (longitude,
latitude). The `state` column holds {len(stats['states'])} distinct codes,
which include {_non_contiguous(stats)}. {stats['no_state']} port(s) have a
NULL `state`. {stats['no_foreign']} port(s) have `foreign_tons` = 0 and a
NULL `net_export_share`.
{zero_foreign_check}

## Quick Start

```sql
INSTALL spatial; LOAD spatial;
SELECT port_name, state, port_type, total_tons
FROM read_parquet('{DATA_URL}')
ORDER BY total_tons DESC
LIMIT 10;
```

## Foreign share of tonnage by state

```sql
SELECT state, round(sum(foreign_tons) * 100.0 / sum(total_tons), 1) AS foreign_pct
FROM read_parquet('{DATA_URL}')
WHERE state IS NOT NULL
GROUP BY state
ORDER BY foreign_pct DESC
LIMIT 10;
```

## Suggested uses

{meta_lib.render_suggested_uses(meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID))}

Other uses: compare ports that have a high foreign share with ports that
have domestic tonnage only.

## Limitations

{_live_source_text(live_check, data_year)}

This collection holds one edition: NTAD {vintage}, with {data_year}
tonnage.{other_text} The source gives one point for each port. Do not use
the point as the location of a dock or a terminal.

{_trade_check_sentence(trade_check)}

`county_geoid` comes
from a point-in-polygon join to
[us-census-tiger]({TIGER_CATALOG_URL}) counties.
{stats['no_county']} port(s) have a NULL `county_geoid`.
{county_check}
""".strip()


def _edition_rows(editions: list, vintage) -> str:
    lines = []
    for e in editions:
        mark = " (this collection)" if str(e["edition"]) == str(vintage) else ""
        if e.get("rows") is None:
            lines.append(
                f"| {e['edition']}{mark} | `{e['file']}` | not read | | |"
            )
            continue
        lines.append(
            f"| {e['edition']}{mark} | `{e['file']}` | {e['rows']} | "
            f"`{e['port_code_example']}` | {e['names_in_latest']} |"
        )
    return "\n".join(lines)


def _editions_section(editions: list | None, vintage) -> str:
    """The AGENTS.md section on the archive editions. Empty when
    collection.json has no `usace:archive_editions` value."""
    if not editions:
        return ""
    return f"""
## Editions in the archive

The [ROSA P archive]({ARCHIVE_DOI}) holds {len(editions)} editions. The
builder reads each one and measures the values below. The edition number
is the `NTAD<year>` label in the file name.

| Edition | File in the archive | Rows | `PORT` value of the first port in name order | `PORT_NAME` values also in the {vintage} edition |
|---|---|---:|---|---:|
{_edition_rows(editions, vintage)}

The form of the `PORT` code and the port names change between editions,
so this collection does not join them into one table by year.
"""


def _state_county_quirk(stats: dict) -> tuple[str, str]:
    """(quirk, claim check) on the ports where `state` is not the state
    of `county_geoid`. The check is on the count."""
    rows = stats["state_mismatch"]
    pairs = ", ".join(
        f"('{fips}', '{usps}')" for fips, usps in STATE_FIPS_USPS.items()
    )
    check = readme_lib.claim_check(
        "usace-state-county-mismatch-count",
        f"SELECT count(*) AS n FROM read_parquet('{DATA_URL}') AS p LEFT JOIN "
        f"(VALUES {pairs}) AS f(fips, usps) ON f.fips = left(p.county_geoid, 2) "
        "WHERE p.state IS NOT NULL AND p.county_geoid IS NOT NULL AND p.state "
        f"IS DISTINCT FROM f.usps HAVING n != {len(rows)};",
    )
    listed = "; ".join(
        f"`{name}` (`state` {state}, `county_geoid` {geoid} in "
        f"{county_state or 'no known state'})"
        for name, state, geoid, county_state in rows
    )
    text = (
        f"- For {len(rows)} port(s), `state` is not the state of "
        "`county_geoid`"
        + (f": {listed}. " if rows else ". ")
        + "`state` comes from the port name. `county_geoid` and `state_geoid` "
        "come from the point."
    )
    return text, check


def _write_agents_md(
    vintage, data_year, eao_year, stats: dict, editions: list | None,
    trade_check: dict | None, live_check: dict | None = None,
) -> None:
    n = stats["row_count"]
    top_rows = "\n".join(
        f"| {name} | {state or ''} | {tons:,} |"
        for name, state, tons in stats["top_tonnage"]
    )
    if eao_year is not None and str(eao_year) != str(data_year):
        year_conflict = (
            " The Entity and Attribute Overview in the same file states "
            f"\"{_data_year_quote(eao_year)}\" This catalog uses the year "
            "in the abstract."
        )
    else:
        year_conflict = ""

    multi = stats["multi_state"]
    multi_text = (
        f" {len(multi)} port name(s) hold more than one code, and `state` "
        "has the first: "
        + "; ".join(f"`{name}` -> `{state}`" for name, state in multi) + "."
        if multi else ""
    )
    lake_states = ", ".join(stats["type_states"].get("great_lakes", []))
    lake_text = (
        f" The `great_lakes` ports of this edition are in these states: "
        f"{lake_states}."
        if lake_states else ""
    )
    zero_by_type = ", ".join(
        f"{c} {t}" for t, c in stats["no_foreign_by_type"] if c
    )
    identity_rows = (
        "all rows" if stats["identity_fail"] == 0
        else f"all rows but {stats['identity_fail']}"
    )
    state_county_quirk, state_county_check = _state_county_quirk(stats)
    trade_sentence = _trade_check_sentence(trade_check)
    trade_quirk = f"- {trade_sentence}\n" if trade_sentence else ""
    unique = lambda count: "Unique in this edition." if count == n else "Not unique."  # noqa: E731
    identity_check = readme_lib.claim_check(
        "usace-tonnage-identities",
        f"SELECT count(*) AS n FROM read_parquet('{DATA_URL}') WHERE "
        "total_tons != domestic_tons + foreign_tons OR foreign_tons != "
        f"import_tons + export_tons HAVING n != {stats['identity_fail']};",
    )
    rank_check = readme_lib.claim_check(
        "usace-key-distinct-counts",
        f"SELECT count(DISTINCT port_code) AS codes, count(DISTINCT port_name) "
        f"AS names, count(DISTINCT rank) AS ranks FROM read_parquet('{DATA_URL}') "
        f"HAVING codes != {stats['port_code_distinct']} OR names != "
        f"{stats['port_name_distinct']} OR ranks != {stats['rank_distinct']};",
    )

    text = f"""# Agent guide: USACE Principal Ports

GeoParquet 1.1 with WKB points in OGC:CRS84 (longitude, latitude) and a
`bbox` covering column. One row for each of the {n} ports of the NTAD
{vintage} edition. Tonnage is in short tons.

{_live_source_text(live_check, data_year)}

Data: `{DATA_URL}`

## Keys

| Column | Use |
|---|---|
| `port_code` | USACE port code, as text. {unique(stats['port_code_distinct'])} |
| `port_name` | Port name. {unique(stats['port_name_distinct'])} |
| `rank` | Rank by total tonnage, {stats['rank_min']} to {stats['rank_max']}. {unique(stats['rank_distinct'])} |
| `county_geoid` | Census county GEOID. Joins to [us-census-tiger]({TIGER_CATALOG_URL}) counties. |
{rank_check}

## Source definitions

The edition has a metadata file (`Principal_Ports.xml`) and a data
dictionary (`Principal_Ports.xlsx`). They are in the edition package of
the [ROSA P archive]({ARCHIVE_DOI}).

- Abstract: "{ABSTRACT_DEFINITION}"
- Tonnage year: the abstract states "{_data_year_quote(data_year)}"{year_conflict}
  The `usace:data_year` field and the temporal extent of collection.json
  hold {data_year}. The `usace:ntad_edition` field holds {vintage}, the
  `NTAD<year>` label of the edition file.
- Unit: the data dictionary gives "short tons" as the unit of `TOTAL`,
  `FOREIGN_`, `DOMESTIC`, `IMPORTS` and `EXPORTS`.
- `TYPE`: "Port type as identified by its geography." with the values
  C = "Coastal", I = "Inland" and L = "Lake".
- Missing values: the data dictionary gives a numeric range for each
  tonnage column and lists no code for a missing value.

## Quirks

- The source gives one point for each port. Do not use the point as the
  location of a dock or a terminal.
- `state` is derived. This edition has no state column. The builder takes
  the first two-letter USPS code in `port_name`. {stats['no_state']}
  port(s) have a NULL `state`.{multi_text}
{state_county_quirk}
- `port_type` is `great_lakes` where the source `TYPE` is L.{lake_text}
{trade_quirk}- {stats['no_foreign']} port(s) have `foreign_tons` = 0 ({zero_by_type}).
  Their `net_export_share` is NULL.
- `total_tons` = `domestic_tons` + `foreign_tons` and `foreign_tons` =
  `import_tons` + `export_tons` in {identity_rows}.
- `county_geoid` comes from a point-in-polygon join to TIGER/Line
  counties. {stats['no_county']} port(s) have a NULL `county_geoid`.
- Geometry is OGC:CRS84 in degrees. For a distance in metres, run
  `SET geometry_always_xy = true;` and then use `ST_Distance_Sphere`.
{identity_check}
{state_county_check}
{_editions_section(editions, vintage)}
## Recipes

Ports with the most total tonnage:

```sql
SELECT port_name, state, total_tons
FROM read_parquet('{DATA_URL}')
ORDER BY total_tons DESC LIMIT 5;
```

Result:

| Port | `state` | Total tons |
|---|---|---:|
{top_rows}

Ports with the largest `export_tons` minus `import_tons`:

```sql
SELECT port_name, state, export_tons - import_tons AS net_export_tons
FROM read_parquet('{DATA_URL}')
WHERE foreign_tons > 0
ORDER BY net_export_tons DESC
LIMIT 10;
```

Great Lakes and inland ports:

```sql
SELECT port_name, state, port_type, total_tons
FROM read_parquet('{DATA_URL}')
WHERE port_type IN ('great_lakes', 'inland')
ORDER BY total_tons DESC
LIMIT 10;
```

Ports within 50 km of a point, with a `bbox` filter first:

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT port_name, state, total_tons,
       round(ST_Distance_Sphere(geometry, ST_Point(-95.37, 29.76)) / 1000, 1) AS km
FROM read_parquet('{DATA_URL}')
WHERE bbox.xmin BETWEEN -97 AND -93 AND bbox.ymin BETWEEN 27.7 AND 31.7
  AND ST_Distance_Sphere(geometry, ST_Point(-95.37, 29.76)) < 50000
ORDER BY km;
```

## How this collection is built

[`tools/build_usace.py`]({BUILDER_URL}) downloads the ROSA P archive,
finds the newest `NTAD<year>` edition in it, and reads the vector layer
of that edition. It changes the column names to snake_case, derives
`port_type`, `state` and `net_export_share`, and adds `county_geoid` with
a point-in-polygon join. It sorts the rows with `gpio sort hilbert` and
makes the PMTiles with `tylertoo`. The authored metadata is in
[`.portolan/metadata.yaml`]({METADATA_URL}).

## Related

- [World Port Index (NGA Pub. 150)](https://github.com/portolan-sdi/portolan-data/issues/62):
  a dataset request in portolan-data.
- [us-census-tiger]({TIGER_CATALOG_URL}): the counties for
  `county_geoid`.
"""
    import re as _re
    (COLL_DIR / "AGENTS.md").write_text(_re.sub(r"\n{3,}", "\n\n", text).strip() + "\n")


if __name__ == "__main__":
    import sys

    if "--docs-only" in sys.argv:
        docs()
    elif "--styles-only" in sys.argv:
        styles_only()
    elif "--archive-facts-only" in sys.argv:
        stamp_archive_facts()
    elif "--live-source-facts-only" in sys.argv:
        stamp_live_source_facts()
    else:
        build()
