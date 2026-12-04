#!/usr/bin/env python3
"""Every ```sql block in a built collection's README.md/AGENTS.md runs.

A published recipe that was never actually run against real data is a
trap: a column rename, a join-key change, or a typo ships silently and
the first person to hit it is a reader, not CI. This gate extracts every
fenced ```sql block from each built collection's README.md and AGENTS.md,
rewrites the published base URL (`PUBLIC_BASE`) to the local `catalog/`
path (the same bytes, read off disk instead of over HTTPS), and runs the
block with DuckDB, installing both `httpfs` and `spatial` first so a
block that needs either one (a bare `read_parquet` or an `ST_*` call)
just works. A block that is intentionally illustrative — not meant to run
as shown, a fragment, a future API — gets a literal `<!-- not-runnable -->`
line immediately before its fence and this gate skips it.

Needs the real Parquet/PMTiles bytes `.gitignore` keeps out of git, so
CI_LIGHT=1 skips this whole gate (see tests/test_links.py's docstring for
the same split).

Run: python3 tests/test_doc_sql.py
"""
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from publish import load_config  # noqa: E402
from lib.fedcommon import PUBLIC_BASE  # noqa: E402

if os.environ.get("CI_LIGHT") == "1":
    print("SKIP: CI_LIGHT=1 (published data bytes are gitignored, absent in CI)")
    raise SystemExit(0)

import duckdb  # noqa: E402

config = load_config()
BASE = ROOT / config["publish_dir"]

FENCE = re.compile(r"```sql\n(.*?)\n```", re.DOTALL)
NOT_RUNNABLE = "<!-- not-runnable -->"


def runnable_blocks(text: str) -> list[str]:
    """Every fenced ```sql block in `text`, skipping one immediately
    preceded by a lone ``<!-- not-runnable -->`` line."""
    blocks = []
    for match in FENCE.finditer(text):
        before = text[: match.start()].rstrip("\n")
        prev_line = before.rsplit("\n", 1)[-1].strip()
        if prev_line == NOT_RUNNABLE:
            continue
        blocks.append(match.group(1))
    return blocks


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
            local_sql = block.replace(PUBLIC_BASE, str(BASE))
            con = duckdb.connect()
            try:
                con.execute("INSTALL httpfs; LOAD httpfs;")
                con.execute("INSTALL spatial; LOAD spatial;")
                con.execute(local_sql)
                ran += 1
                ran_here += 1
            except Exception as exc:  # noqa: BLE001 - report every failure, keep scanning
                errors.append(f"{rel_coll}/{doc_name} block {i}: {exc}")
            finally:
                con.close()
        per_doc.append(f"{rel_coll}/{doc_name}: {ran_here}/{len(blocks)} block(s) ran")

if not found:
    errors.append("no ```sql block found in any built collection's docs")

print("\n".join(per_doc))

if errors:
    print("\n".join(f"error  {e}" for e in errors))
    raise SystemExit(1)
print(f"OK: {ran}/{found} ```sql block(s) across built collections ran against local data")
