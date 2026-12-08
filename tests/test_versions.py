#!/usr/bin/env python3
"""Every versions.json record matches the bytes it describes.

A ``versions.json`` is published, so a stale size or checksum in it is a
published claim that disagrees with the published data. Two kinds of entry
exist, and each has its own source of truth:

- An entry labelled ``current`` (a current-only source) describes the
  collection's own data files. Each record must equal the ``file:size``
  and ``file:checksum`` of the ``collection.json`` asset with that file
  name. This needs no data bytes, so it runs in CI.
- Any other entry describes a snapshot under ``versions/<label>/``. Each
  record must equal the snapshot file on disk. Data bytes are gitignored,
  so this half is skipped for a file that is absent.

Run: python3 tests/test_versions.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ROOT / "catalog"
sys.path.insert(0, str(ROOT / "tools"))

from lib.fedcommon import checksum  # noqa: E402


def main() -> int:
    errors: list[str] = []
    manifests = sorted(CATALOG.rglob("versions.json"))
    checked = skipped = 0
    for manifest in manifests:
        coll_dir = manifest.parent
        rel = coll_dir.relative_to(CATALOG).as_posix()
        collection = json.loads((coll_dir / "collection.json").read_text())
        assets = {
            Path(asset["href"]).name: asset
            for asset in collection.get("assets", {}).values()
            if "href" in asset
        }
        for entry in json.loads(manifest.read_text()):
            label = entry["label"]
            for record in entry.get("files", []):
                name = record["name"]
                if label == "current":
                    asset = assets.get(name)
                    if asset is None:
                        errors.append(f"{rel}: 'current' names {name}, "
                                      "which no collection asset serves")
                        continue
                    want = (asset.get("file:size"), asset.get("file:checksum"))
                    source = "collection.json"
                else:
                    snapshot = coll_dir / "versions" / label / name
                    if not snapshot.is_file():
                        skipped += 1
                        continue
                    want = (snapshot.stat().st_size, checksum(snapshot))
                    source = f"versions/{label}/{name}"
                checked += 1
                got = (record["size"], record["checksum"])
                if got != want:
                    errors.append(
                        f"{rel}: versions.json '{label}' records {name} as "
                        f"{got[0]} bytes, {source} has {want[0]} bytes "
                        "(or the checksums differ)"
                    )
    for error in errors:
        print(f"error  {error}")
    if errors:
        return 1
    print(f"OK: {checked} version record(s) in {len(manifests)} manifest(s) "
          f"match their bytes ({skipped} snapshot file(s) not on disk, skipped)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
