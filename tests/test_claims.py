#!/usr/bin/env python3
"""Every ``<!-- claim-check: ... -->`` block in a built collection's
README.md/AGENTS.md runs, and returns zero rows.

A data claim in a doc ("X of Y rows match", "a withheld cell is never a
zero") goes stale exactly like a code example does — a later rebuild can
change the measured numbers, or a bug can break the invariant the prose
promises — and nothing catches it unless something runs the check. Per
the git-backed-catalog skill's "Test the documented queries and claims",
each load-bearing claim carries an inverting query right beside it, in
an HTML comment, built with ``tools/lib/readme.claim_check`` so a
``--docs-only`` rerun of the collection's builder keeps the check next
to the claim it guards. The query returns rows only when the claim is
false. This gate extracts every one and fails if any query errors or
returns a row.

Two modes, the same split as ``tests/test_doc_sql.py``:

* **Local (default).** Rewrites the published base URL (`PUBLIC_BASE`)
  to the local `catalog/` path. Needs the real Parquet bytes
  `.gitignore` keeps out of git, so `CI_LIGHT=1` skips this gate.
* **Live (`DOC_SQL_LIVE=1`).** Runs the same queries unchanged against
  the real published `PUBLIC_BASE` URLs. Needs no local data bytes and
  no AWS credentials, so it runs under `CI_LIGHT=1` too. A transient
  gateway error gets a few retries with backoff.

Run: python3 tests/test_claims.py
     DOC_SQL_LIVE=1 python3 tests/test_claims.py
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

CLAIM_CHECK = re.compile(
    r"<!-- claim-check: (?P<label>[^\n]+)\n(?P<sql>.*?)\n-->", re.DOTALL
)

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


def claim_checks(text: str) -> list[dict]:
    """Every ``{"label", "sql"}`` claim-check block in `text`."""
    return [
        {"label": m.group("label").strip(), "sql": m.group("sql")}
        for m in CLAIM_CHECK.finditer(text)
    ]


def run_claim(sql: str) -> list:
    """Execute `sql` with DuckDB and return every row of its result.
    Retries a transient-looking error a few times in live mode."""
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
checked = 0

for collection_json in sorted(BASE.glob("*/*/collection.json")):
    coll_dir = collection_json.parent
    rel_coll = coll_dir.relative_to(BASE).as_posix()
    for doc_name in ("README.md", "AGENTS.md"):
        doc_path = coll_dir / doc_name
        if not doc_path.is_file():
            continue
        claims = claim_checks(doc_path.read_text())
        if not claims:
            continue
        checked_here = 0
        for claim in claims:
            found += 1
            sql = claim["sql"]
            if not LIVE:
                sql = sql.replace(PUBLIC_BASE, str(BASE))
            try:
                rows = run_claim(sql)
                if rows:
                    errors.append(
                        f"{rel_coll}/{doc_name} claim-check "
                        f"'{claim['label']}' is FALSE: {rows[:5]}"
                    )
                    continue
                checked_here += 1
            except Exception as exc:  # noqa: BLE001 - report every failure, keep scanning
                errors.append(
                    f"{rel_coll}/{doc_name} claim-check '{claim['label']}' "
                    f"errored: {exc}"
                )
        per_doc.append(
            f"{rel_coll}/{doc_name}: {checked_here}/{len(claims)} claim(s) hold"
        )
        checked += checked_here

if not found:
    errors.append("no claim-check block found in any built collection's docs")

print("\n".join(per_doc))
print(f"mode: {'live (' + PUBLIC_BASE + ')' if LIVE else 'local (catalog/ bytes)'}")

if errors:
    print("\n".join(f"error  {e}" for e in errors))
    raise SystemExit(1)
print(f"OK: {checked}/{found} claim-check(s) across built collections hold "
      f"({'against published URLs' if LIVE else 'against local data'})")
