#!/usr/bin/env python3
"""regenerate_catalog_docs produces exactly the committed Built-collections tables.

``tools/lib/stac.py``'s ``regenerate_catalog_docs`` rewrites the
Built-collections table between
``<!-- generated:collections-table:start/end -->`` markers in
``catalog/README.md`` and every sub-catalog ``README.md``, from the
actual ``collection.json`` files and each collection's own published
data (measured geometry type, measured row count). This gate proves that
claim the same way ``test_catalog_links.py`` proves ``regenerate_links``:
run the regenerator into a throwaway copy of ``catalog/`` and diff every
README it touched against what is actually committed. A mismatch means a
README's generated table was hand-edited, or a collection landed/changed
without re-running the generator.

Needs the real Parquet bytes `.gitignore` keeps out of git (geometry type
is measured from each collection's own data file), so CI_LIGHT=1 skips
this gate — see tests/test_links.py's docstring for the same split.

Run: python3 tests/test_catalog_docs.py
"""
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from publish import load_config  # noqa: E402

if os.environ.get("CI_LIGHT") == "1":
    print("SKIP: CI_LIGHT=1 (geometry type is measured from gitignored data bytes)")
    raise SystemExit(0)

from lib import stac  # noqa: E402

config = load_config()
committed = ROOT / config["publish_dir"]

errors: list[str] = []

with tempfile.TemporaryDirectory() as tmp:
    scratch = Path(tmp) / "catalog"
    shutil.copytree(committed, scratch)
    real_catalog = stac.CATALOG
    stac.CATALOG = scratch
    try:
        touched = stac.regenerate_catalog_docs(scratch)
    finally:
        stac.CATALOG = real_catalog

    if not touched:
        errors.append("regenerate_catalog_docs found no README.md with a "
                       "generated-table marker pair at all")

    for path in touched:
        rel = path.relative_to(scratch)
        original = committed / rel
        if not original.is_file():
            errors.append(f"{rel}: regenerated but not committed")
            continue
        if path.read_text() != original.read_text():
            errors.append(
                f"{rel}: committed Built-collections table is stale; "
                "run lib.stac.regenerate_catalog_docs() and commit the result"
            )

if errors:
    print("\n".join(f"error  {e}" for e in errors))
    raise SystemExit(1)
print(f"OK: {len(touched)} README.md file(s) match their regenerated collections table")
