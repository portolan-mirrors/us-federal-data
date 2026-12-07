"""Paths, identity and small helpers shared by every builder.

Adapted from the shared-lib pattern in
``portolan-mirrors/global-airports-catalog``'s ``tools/aircommon.py``: one
module holds the facts that must agree across the whole catalog, so a
builder imports them rather than re-declaring them. This catalog mixes
sources from many agencies with uniform public-domain-or-similar licensing
(unlike the airports catalog's per-source license mix), so the agency
producer, license and citation facts live per collection in
``.portolan/metadata.yaml`` (see ``lib.metadata``), not in a shared registry
here.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
TOOLS = ROOT / "tools"
STAGING = ROOT / "staging"
CATALOG = ROOT / "catalog"
BIN = Path(sys.executable).parent

# --- Where this catalog is published --------------------------------------
# Mirrors catalog.publish.yaml. Kept here too because builders need these as
# Python values, not as a line in a config file they would have to parse.
REPO = "https://github.com/portolan-mirrors/us-federal-data"
PUBLIC_BASE = "https://data.source.coop/portolan-mirrors/us-federal-data"
HOSTING_PAGE = "https://source.coop/portolan-mirrors/us-federal-data"
# The User-Agent every builder sends upstream. Some federal hosts refuse
# urllib's default one.
USER_AGENT = (
    "portolan-mirrors-us-federal-data "
    "(+https://github.com/portolan-mirrors/us-federal-data)"
)
# Same bucket as catalog.publish.yaml's write_prefix. A partition:glob must
# be an s3://, gs:// or az:// URL a client can list (DuckDB does not expand
# an https glob), so this is the base a Hive-partitioned collection's own
# partition:glob is built from, never PUBLIC_BASE.
S3_BASE = "s3://portolan-mirrors/us-federal-data"
BROWSER = "https://browser.portolan-sdi.org/#/external/"
ROOT_TITLE = "US Federal Data"

# The Portolan profile version every generated STAC object declares. rashid
# 0.4.0 bundles v0.3.0 and applies it by default (checked against the
# locally installed rashid before choosing this over the template's default
# v0.2.0). Bump this and the pin in tests/test_conformance.py together.
PORTOLAN_SCHEMA = "https://schemas.portolan-sdi.org/portolan/v0.3.0/schema.json"
TABLE_EXT = "https://stac-extensions.github.io/table/v1.2.0/schema.json"
FILE_EXT = "https://stac-extensions.github.io/file/v2.1.0/schema.json"
WEB_MAP_LINKS_EXT = (
    "https://stac-extensions.github.io/web-map-links/v1.3.0/schema.json"
)
# Incubating Portolan extension for a Hive-partitioned collection (rashid's
# PTL-PRT-001, ERROR severity, fires once any partition:* field exists and
# requires this URI in stac_extensions plus partition:scheme/keys/glob).
PARTITION_EXT = "https://schemas.portolan-sdi.org/incubating/partition/v1.0.0/schema.json"
STYLE_TYPE = "application/vnd.mapbox.style+json"
GLYPHS = (
    "https://protomaps.github.io/basemaps-assets/fonts/{fontstack}/{range}.pbf"
)

# Every collection's providers list ends with this one. It states what this
# catalog itself did to the data, as opposed to what the agency that
# produced it did.
HOST_PROVIDER = {
    "name": "Portolan Mirrors",
    "description": (
        "Republishes open federal statistical and geospatial data as "
        "cloud-native GeoParquet and PMTiles with documentation, map "
        "styles and GEOID joins to US Census TIGER/Line boundaries. "
        "Converts formats, builds geometry where a source ships "
        "coordinates or codes, and renames columns to snake_case; derived "
        "columns are marked 'Derived.' in their descriptions. Replaces a "
        "source's suppression codes with NULL plus a reason column; it "
        "never substitutes a zero for a withheld value."
    ),
    "roles": ["processor", "host"],
    "url": REPO,
}


def log(cid: str, msg: str) -> None:
    """Print one progress line, tagged with the collection id."""
    print(f"[{cid}] {msg}", flush=True)


def now_iso() -> str:
    """The current UTC time, STAC-style: seconds precision, trailing Z."""
    return (
        dt.datetime.now(dt.timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def checksum(path: Path) -> str:
    """``file:checksum`` for `path`: a sha2-256 multihash, hex encoded.

    ``1220`` is the multicodec prefix for sha2-256 with a 32-byte digest.
    """
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return "1220" + digest.hexdigest()


def snake(name: str) -> str:
    """A source column header, lowercased to snake_case.

    Ported from aircommon.py's helper of the same name: strips the unit in
    parentheses rather than keeping it (EIA-860M headers carry units like
    "Nameplate Capacity (MW)"), collapses runs of non-alphanumerics to one
    underscore, and trims leading/trailing underscores.
    """
    s = name.strip().lower()
    s = s.replace("%", "pct").replace("&", "and").replace("/", " ")
    s = re.sub(r"\(([^)]*)\)", r" \1 ", s)
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return re.sub(r"_+", "_", s)


def run(cmd: list, **kwargs) -> subprocess.CompletedProcess:
    """Run `cmd`, capturing output, and raise with the tail of stderr on failure."""
    proc = subprocess.run(
        [str(c) for c in cmd], capture_output=True, text=True, **kwargs
    )
    if proc.returncode != 0:
        shown = " ".join(str(c) for c in cmd)[:400]
        raise SystemExit(
            f"command failed ({proc.returncode}): {shown}\n{proc.stderr[-3000:]}"
        )
    return proc
