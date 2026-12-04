#!/usr/bin/env python3
"""regenerate_links produces exactly the committed links, on every object.

``tools/lib/stac.py``'s ``regenerate_links`` is the only place a
``rel:child`` link or a navigation-contract link (``alternate``, ``vcs``,
``issues``, ``about``) is ever written: every catalog.json's child links
come from scanning its own directory, and every catalog.json/collection.json
carries the four-link navigation contract, never from a hand edit. This
gate proves that claim by running the regenerator into a throwaway copy of
``catalog/`` and diffing every file it touched against what is actually
committed. A mismatch here means someone hand-edited a link, or added a
sub-catalog/collection directory without running the regenerator.

It also checks the four-link contract explicitly (not only via the diff) so
a future object kind this test has not seen yet still gets caught, and that
no parent's ``updated`` is older than a child's (``rollup_updated``'s
invariant — see ``tools/lib/stac.max_updated``).

No network, no data bytes: this reads only the catalog.json/collection.json
files.

Run: python3 tests/test_catalog_links.py
"""
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from publish import load_config  # noqa: E402
from lib import stac  # noqa: E402

config = load_config()
committed = ROOT / config["publish_dir"]

errors: list[str] = []

with tempfile.TemporaryDirectory() as tmp:
    scratch = Path(tmp) / "catalog"
    shutil.copytree(committed, scratch)
    touched = stac.regenerate_links(scratch)

    if not touched:
        errors.append("regenerate_links scanned no catalog.json at all")

    for path in touched:
        rel = path.relative_to(scratch)
        original = committed / rel
        if not original.is_file():
            errors.append(f"{rel}: regenerated but not committed")
            continue
        if path.read_text() != original.read_text():
            errors.append(
                f"{rel}: committed links are stale; "
                "regenerate and commit the result"
            )

# The four-link navigation contract, checked directly against the committed
# tree: every catalog.json and collection.json must carry alternate/vcs/
# issues/about, each text/html. portolan-bootstrap's catalog-navigation
# reference.
import json  # noqa: E402

REQUIRED_NAV_RELS = {"alternate", "vcs", "issues", "about"}

for json_path in sorted([*committed.rglob("catalog.json"), *committed.rglob("collection.json")]):
    doc = json.loads(json_path.read_text())
    if doc.get("type") not in {"Catalog", "Collection"}:
        continue
    rel_path = json_path.relative_to(committed)
    by_rel = {link.get("rel"): link for link in doc.get("links", [])}
    missing = REQUIRED_NAV_RELS - by_rel.keys()
    if missing:
        errors.append(f"{rel_path}: missing navigation-contract link(s): {sorted(missing)}")
        continue
    for rel in REQUIRED_NAV_RELS:
        if by_rel[rel].get("type") != "text/html":
            errors.append(f"{rel_path}: rel:{rel} link's type is not text/html")

# updated roll-up: no catalog.json may be older than any of its descendants.
for catalog_json in sorted(committed.rglob("catalog.json")):
    doc = json.loads(catalog_json.read_text())
    if doc.get("type") != "Catalog":
        continue
    newest = stac.max_updated(catalog_json, committed)
    rel_path = catalog_json.relative_to(committed)
    if newest and doc.get("updated", "") < newest:
        errors.append(
            f"{rel_path}: updated ({doc.get('updated')!r}) is older than a "
            f"descendant's ({newest!r}); run lib.stac.rollup_updated()"
        )

if errors:
    print("\n".join(f"error  {e}" for e in errors))
    raise SystemExit(1)
print(f"OK: {len(touched)} catalog.json/collection.json file(s) match their "
      "regenerated links, carry the navigation contract, and roll up updated")
