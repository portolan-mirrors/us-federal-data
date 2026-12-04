"""The versions/ archive and its manifest, for versioned collections.

Per the build plan, three sources keep a snapshot on every rebuild instead
of publishing current-only: EIA-860M (monthly fleet snapshots), BEA (full
revisions replace the prior release in place), and FAF5 (model releases).
Every other collection is current-only and relies on `file:checksum` in
`collection.json` for change detection; this module is only for the three
that are not.

A snapshot is a copy of the published data files as they stood at one
build, kept under ``catalog/<sub_catalog>/<id>/versions/<label>/``, indexed
by one ``versions.json`` manifest in the collection directory. ``versions/``
holds real data files, so it is gitignored the same as the current files;
only the manifest (JSON metadata) and the structure are ever committed by a
human — everything else is published straight to object storage like the
rest of ``catalog/``.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from .fedcommon import checksum, now_iso

MANIFEST_NAME = "versions.json"


def versions_dir(coll_dir: Path) -> Path:
    d = coll_dir / "versions"
    d.mkdir(parents=True, exist_ok=True)
    return d


def read_versions(coll_dir: Path) -> list[dict]:
    """The manifest's entries, oldest first, or [] if none exists yet."""
    manifest = coll_dir / MANIFEST_NAME
    if not manifest.is_file():
        return []
    return json.loads(manifest.read_text())


def record_version(
    coll_dir: Path, *, label: str, files: list, note: str = ""
) -> dict:
    """Copy `files` into ``versions/<label>/`` and append a manifest entry.

    `label` is the snapshot's own name (a date or a release tag — the
    builder decides, since what identifies a release differs by source).
    Refuses to overwrite an existing `label`, so a re-run of the same build
    does not quietly replace a snapshot someone might be citing.
    """
    manifest = coll_dir / MANIFEST_NAME
    entries = read_versions(coll_dir)
    if any(entry["label"] == label for entry in entries):
        raise ValueError(
            f"version {label!r} already recorded in {manifest}; "
            "choose a label that has not been used"
        )

    snapshot_dir = versions_dir(coll_dir) / label
    snapshot_dir.mkdir(parents=True, exist_ok=False)
    recorded_files = []
    for src in files:
        dest = snapshot_dir / src.name
        shutil.copy2(src, dest)
        recorded_files.append({
            "name": dest.name,
            "size": dest.stat().st_size,
            "checksum": checksum(dest),
        })

    entry = {
        "label": label,
        "recorded": now_iso(),
        "note": note,
        "files": recorded_files,
    }
    entries.append(entry)
    manifest.write_text(json.dumps(entries, indent=2, ensure_ascii=False) + "\n")
    return entry
