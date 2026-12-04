#!/usr/bin/env python3
"""README.md's generated chrome matches what lib.readme would render today.

``tools/lib/readme.py``'s ``write_readme`` wraps a builder-authored body
paragraph with a navigation line, a files table, a styles table and a
source/license footer — all read from the collection's committed
``collection.json`` and ``.portolan/metadata.yaml``, never hand-typed.
This is the "drift between prose and metadata" failure documentation.md
warns about, turned into a gate: for every collection, this test extracts
the body it was last built with (the text between the nav line and
"## Files" in the committed README.md), re-renders README.md from it
against the *committed* collection.json and metadata.yaml, and diffs.

A mismatch means collection.json or metadata.yaml changed (a license
edit, a new style, a resized asset) without re-running the collection's
builder to pick it up in README.md.

This does not re-derive the body paragraph itself from the raw data —
that requires the GeoParquet, which `.gitignore` keeps out of this
repository, and re-measuring it is what the collection's own
`tools/build_<source>.py` does at build time, not a CI gate. What this
gate guarantees is narrower and still load-bearing: given the same body,
the generated wrapper around it is exactly what is committed.

No network, no data bytes.

Run: python3 tests/test_docs_generated.py
"""
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from publish import load_config  # noqa: E402
from lib import readme as readme_lib  # noqa: E402
from lib import stac as stac_lib  # noqa: E402

config = load_config()
BASE = ROOT / config["publish_dir"]

errors: list[str] = []
checked = 0


def extract_body(readme_text: str) -> str | None:
    """The body write_readme was called with, read back out of README.md.

    write_readme's template is ``{nav}\\n\\n{body}\\n\\n## Files\\n...``.
    Splitting on the first blank-line-delimited "## Files" heading
    recovers `body` exactly as long as the body itself contains no line
    reading literally "## Files", which none of this catalog's bodies do.
    """
    marker = "\n## Files\n"
    if marker not in readme_text:
        return None
    before = readme_text.split(marker, 1)[0]
    parts = before.split("\n\n", 2)
    if len(parts) < 3:
        return None
    return parts[2]


for collection_json in sorted(BASE.glob("*/*/collection.json")):
    coll_dir = collection_json.parent
    readme_path = coll_dir / "README.md"
    meta_path = coll_dir / ".portolan" / "metadata.yaml"
    if not readme_path.is_file() or not meta_path.is_file():
        continue
    checked += 1
    sub_catalog, collection_id = coll_dir.parent.name, coll_dir.name
    committed = readme_path.read_text()
    body = extract_body(committed)
    if body is None:
        errors.append(
            f"{sub_catalog}/{collection_id}: could not find the '## Files' "
            "marker lib.readme.write_readme always writes; README.md may "
            "be hand-edited"
        )
        continue

    with tempfile.TemporaryDirectory() as tmp:
        scratch_root = Path(tmp) / "catalog"
        shutil.copytree(BASE, scratch_root)
        real_catalog = stac_lib.CATALOG
        stac_lib.CATALOG = scratch_root
        readme_lib.CATALOG = scratch_root
        try:
            readme_lib.write_readme(sub_catalog, collection_id, body)
            rendered = (
                scratch_root / sub_catalog / collection_id / "README.md"
            ).read_text()
        finally:
            stac_lib.CATALOG = real_catalog
            readme_lib.CATALOG = real_catalog

    if rendered != committed:
        errors.append(
            f"{sub_catalog}/{collection_id}: README.md is stale against "
            "collection.json/metadata.yaml; re-run "
            f"tools/build_{sub_catalog.rstrip('s')}*.py (or the matching "
            "builder) and commit the result"
        )

if not checked:
    errors.append("no collection with both a README.md and a collection.json "
                   "was found to check")

if errors:
    print("\n".join(f"error  {e}" for e in errors))
    raise SystemExit(1)
print(f"OK: {checked} README.md file(s) match a fresh render")
