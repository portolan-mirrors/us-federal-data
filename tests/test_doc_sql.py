#!/usr/bin/env python3
"""Every ```sql block in a built collection's README.md/AGENTS.md runs.

A published recipe that was never actually run against real data is a
trap: a column rename, a join-key change, or a typo ships silently and
the first person to hit it is a reader, not CI. This gate extracts every
fenced ```sql block from each built collection's README.md and AGENTS.md
and runs the block with DuckDB, installing both `httpfs` and `spatial`
first so a block that needs either one (a bare `read_parquet` or an
`ST_*` call) just works. A block that is intentionally illustrative — not
meant to run as shown, a fragment, a future API — gets a literal
`<!-- not-runnable -->` line immediately before its fence and this gate
skips it. A block that legitimately returns no rows (an arithmetic
identity check, a documented "0 of N" miss) gets a literal
`<!-- empty-ok -->` line immediately before its fence; every other block
must return at least one row.

Two modes:

* **Local (default).** Rewrites the published base URL (`PUBLIC_BASE`) to
  the local `catalog/` path, so each block reads the same bytes off disk
  instead of over HTTPS. Needs the real Parquet/PMTiles bytes
  `.gitignore` keeps out of git, so `CI_LIGHT=1` skips this whole gate
  (see `tests/test_links.py`'s docstring for the same split).
* **Live (`DOC_SQL_LIVE=1`).** Runs the same blocks unchanged, against the
  real published `PUBLIC_BASE` URLs over HTTPS. Needs no local data
  bytes and no AWS credentials, so it runs under `CI_LIGHT=1` too — this
  is the mode `.github/workflows/docs-check.yml` schedules. A transient
  gateway error (Source Cooperative's proxy occasionally returns a 503)
  gets a few retries with backoff before the block counts as failed.

Run: python3 tests/test_doc_sql.py
     DOC_SQL_LIVE=1 python3 tests/test_doc_sql.py
"""
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from publish import load_config  # noqa: E402
from lib.fedcommon import PUBLIC_BASE  # noqa: E402

LIVE = os.environ.get("DOC_SQL_LIVE") == "1"

if os.environ.get("CI_LIGHT") == "1" and not LIVE:
    print("SKIP: CI_LIGHT=1 (published data bytes are gitignored, absent in "
          "CI); set DOC_SQL_LIVE=1 to check the published URLs instead")
    raise SystemExit(0)

import duckdb  # noqa: E402

config = load_config()
BASE = ROOT / config["publish_dir"]

FENCE = re.compile(r"```sql\n(.*?)\n```", re.DOTALL)
NOT_RUNNABLE = "<!-- not-runnable -->"
EMPTY_OK = "<!-- empty-ok -->"

# Retried only in live mode, where a gateway hiccup (Source Cooperative's
# proxy occasionally 503s) is expected; local reads are off disk and never
# transient, so retrying there would only hide a real bug longer.
LIVE_ATTEMPTS = 4
LIVE_RETRY_WAIT_S = 3
HTTP_TIMEOUT_S = 60
TRANSIENT_HINTS = (
    "503", "Service Unavailable", "500", "502", "504",
    "timeout", "Timeout", "timed out",
    "Connection", "connection", "reset by peer", "Could not establish",
)


def _is_transient(exc: Exception) -> bool:
    msg = str(exc)
    return any(hint in msg for hint in TRANSIENT_HINTS)


def runnable_blocks(text: str) -> list[dict]:
    """Every fenced ```sql block in `text` as ``{"sql", "empty_ok"}``,
    skipping one immediately preceded by a lone ``<!-- not-runnable -->``
    line. A block immediately preceded by ``<!-- empty-ok -->`` is kept,
    but exempted from the zero-rows check below."""
    blocks = []
    for match in FENCE.finditer(text):
        before = text[: match.start()].rstrip("\n")
        prev_line = before.rsplit("\n", 1)[-1].strip()
        if prev_line == NOT_RUNNABLE:
            continue
        blocks.append({"sql": match.group(1), "empty_ok": prev_line == EMPTY_OK})
    return blocks


def run_block(sql: str) -> list:
    """Execute `sql` with DuckDB and return every row of its last
    statement's result. Retries a transient-looking error a few times in
    live mode; raises on the first error in local mode (no network, no
    transient failures to wait out)."""
    attempts = LIVE_ATTEMPTS if LIVE else 1
    last_exc: Exception | None = None
    for attempt in range(1, attempts + 1):
        con = duckdb.connect()
        try:
            con.execute("INSTALL httpfs; LOAD httpfs;")
            con.execute("INSTALL spatial; LOAD spatial;")
            if LIVE:
                con.execute(f"SET http_timeout={HTTP_TIMEOUT_S};")
                con.execute("SET http_retries=3;")
                con.execute("SET http_retry_wait_ms=1000;")
                con.execute("SET http_retry_backoff=2;")
            return con.execute(sql).fetchall()
        except Exception as exc:  # noqa: BLE001 - classify, maybe retry, else re-raise
            last_exc = exc
            if LIVE and attempt < attempts and _is_transient(exc):
                time.sleep(LIVE_RETRY_WAIT_S * attempt)
                continue
            raise
        finally:
            con.close()
    raise last_exc  # pragma: no cover - loop always returns or raises above


errors: list[str] = []
per_doc: list[str] = []
found = 0
ran = 0

for collection_json in sorted(BASE.glob("*/*/collection.json")):
    coll_dir = collection_json.parent
    rel_coll = coll_dir.relative_to(BASE).as_posix()
    for doc_name in ("README.md", "AGENTS.md"):
        doc_path = coll_dir / doc_name
        if not doc_path.is_file():
            continue
        blocks = runnable_blocks(doc_path.read_text())
        if not blocks:
            continue
        ran_here = 0
        for i, block in enumerate(blocks, start=1):
            found += 1
            sql = block["sql"]
            if not LIVE:
                sql = sql.replace(PUBLIC_BASE, str(BASE))
            try:
                rows = run_block(sql)
                if not rows and not block["empty_ok"]:
                    errors.append(
                        f"{rel_coll}/{doc_name} block {i}: returned zero rows "
                        "(mark the fence with <!-- empty-ok --> if that is "
                        "expected, or fix the doc)"
                    )
                    continue
                ran += 1
                ran_here += 1
            except Exception as exc:  # noqa: BLE001 - report every failure, keep scanning
                errors.append(f"{rel_coll}/{doc_name} block {i}: {exc}")
        per_doc.append(f"{rel_coll}/{doc_name}: {ran_here}/{len(blocks)} block(s) ran")

if not found:
    errors.append("no ```sql block found in any built collection's docs")

print("\n".join(per_doc))
print(f"mode: {'live (' + PUBLIC_BASE + ')' if LIVE else 'local (catalog/ bytes)'}")

if errors:
    print("\n".join(f"error  {e}" for e in errors))
    raise SystemExit(1)
print(f"OK: {ran}/{found} ```sql block(s) across built collections ran "
      f"({'against published URLs' if LIVE else 'against local data'})")
