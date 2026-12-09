#!/usr/bin/env python3
"""Phase CLI for the scheduled refresh pipeline (refresh.yml).

Four jobs in refresh.yml: probe (cheap, every scheduled source, daily
cron) -> build (only sources that are due) -> publish (one job,
catalog-write concurrency group) -> git-commit (separate job, no cloud
credentials).

Each job runs on a fresh runner, so a build's output reaches the later jobs
only as an artifact. Two more phases carry it across:

- ``pack`` (end of each build job) writes every file under ``catalog/`` the
  build changed or created, gitignored data included, to
  ``staging/refresh/built-<source>.tar``.
- ``merge`` (start of the publish job) extracts every ``built-*.tar``,
  regenerates the files several builds share (child links, collections
  tables), and writes the committable metadata to
  ``staging/refresh/metadata.tar`` for the git-commit job.

A source with no ``tools/build_<id>.py`` module (``probe()`` and
``build()``) is a guarded no-op in every phase.

Run:
    python3 tools/refresh.py --phase probe   --source eia860m
    python3 tools/refresh.py --phase build   --source eia860m
    python3 tools/refresh.py --phase pack    --source eia860m
    python3 tools/refresh.py --phase merge
    python3 tools/refresh.py --phase publish
    python3 tools/refresh.py --phase git-commit
    python3 tools/refresh.py --list-scheduled        # JSON array, for the
                                                       # refresh.yml matrix

Every builder imports pandas at module level, so every phase that loads a
builder (probe, build) needs ``tools/requirements-refresh.txt``.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import subprocess
import sys
import tarfile
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ROOT / "tools" / "sources.yaml"
# Where pack writes and merge reads. Under staging/, so it is gitignored and
# never published.
HANDOFF = ROOT / "staging" / "refresh"
METADATA_TAR = HANDOFF / "metadata.tar"


def load_sources() -> dict:
    import yaml

    return yaml.safe_load(SOURCES.read_text())


def scheduled_sources() -> list:
    """Source ids in the 'scheduled' tier, sorted, for the refresh.yml matrix."""
    config = load_sources()
    return sorted(
        sid for sid, spec in config["sources"].items()
        if spec["tier"] == "scheduled"
    )


def builder_module_path(source_id: str) -> Path:
    return ROOT / "tools" / f"build_{source_id}.py"


def load_builder(source_id: str) -> ModuleType | None:
    """The source's build_<id> module, or None if it has not been written yet."""
    path = builder_module_path(source_id)
    if not path.is_file():
        return None
    spec = importlib.util.spec_from_file_location(f"build_{source_id}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def probe(source_id: str) -> int:
    """Cheap check: has the source's data changed since the last build?

    Prints the result and returns 0. A missing builder is not an error at
    this phase — it is the expected state for every one of the 12 sources
    today — so this always exits 0.
    """
    module = load_builder(source_id)
    if module is None:
        print(f"[{source_id}] no builder at "
              f"{builder_module_path(source_id).relative_to(ROOT)} yet; "
              "skipping probe")
        return 0
    if not hasattr(module, "probe"):
        raise SystemExit(f"build_{source_id}.py has no probe() function")
    due = bool(module.probe())
    print(f"[{source_id}] due: {due}")
    return 0


def build(source_id: str) -> int:
    """Re-probe, and build only if due.

    Re-checking here (rather than trusting a value passed from the probe
    job) keeps refresh.yml's probe and build jobs independent: no output
    has to cross a job boundary, and running `build` on its own (say, by
    hand) still does the right thing.
    """
    module = load_builder(source_id)
    if module is None:
        print(f"[{source_id}] no builder at "
              f"{builder_module_path(source_id).relative_to(ROOT)} yet; "
              "skipping build")
        return 0
    if not hasattr(module, "probe") or not hasattr(module, "build"):
        raise SystemExit(f"build_{source_id}.py needs both probe() and build()")
    if not module.probe():
        print(f"[{source_id}] not due; skipping build")
        return 0
    module.build()
    return 0


def changed_catalog_files(include_ignored: bool) -> list[str]:
    """Files under ``catalog/`` that differ from the checked-out commit.

    Returns repository-relative POSIX paths: tracked files whose content
    changed, plus new files. `include_ignored` also counts new gitignored
    files (GeoParquet, PMTiles, ``versions/`` snapshots), which publish
    needs and git must never see.
    """
    modified = subprocess.run(
        ["git", "diff", "--name-only", "-z", "--", "catalog"],
        cwd=ROOT, capture_output=True, text=True, check=True,
    ).stdout
    others_cmd = ["git", "ls-files", "-z", "--others"]
    if not include_ignored:
        others_cmd.append("--exclude-standard")
    others = subprocess.run(
        [*others_cmd, "--", "catalog"],
        cwd=ROOT, capture_output=True, text=True, check=True,
    ).stdout
    paths = {p for p in (modified + others).split("\0") if p}
    return sorted(p for p in paths if (ROOT / p).is_file())


def _write_tar(dest: Path, paths: list[str]) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(dest, "w") as tar:
        for rel in paths:
            tar.add(ROOT / rel, arcname=rel, recursive=False)


def _extract_tar(src: Path) -> int:
    """Extract `src` over the checkout. Refuses any member outside catalog/."""
    with tarfile.open(src) as tar:
        members = tar.getmembers()
        for member in members:
            if not member.name.startswith("catalog/") or not member.isfile():
                raise SystemExit(f"{src.name}: refusing member {member.name!r}")
        tar.extractall(ROOT, members=members, filter="data")
    return len(members)


def pack(source_id: str) -> int:
    """Write what this build changed under catalog/ to built-<source>.tar.

    Writes nothing when the build changed nothing (not due, or no builder),
    so the workflow uploads no artifact for that source.
    """
    paths = changed_catalog_files(include_ignored=True)
    if not paths:
        print(f"[{source_id}] catalog/ unchanged; nothing to pack")
        return 0
    dest = HANDOFF / f"built-{source_id}.tar"
    _write_tar(dest, paths)
    print(f"[{source_id}] packed {len(paths)} file(s) into "
          f"{dest.relative_to(ROOT)}")
    for rel in paths:
        print(f"  {rel}")
    return 0


def merge_phase() -> int:
    """Combine every build's output into this checkout's catalog/.

    Each build regenerated the shared files (catalog.json child links, the
    collections tables in catalog/README.md and the sub-catalog READMEs)
    against a tree that held only its own rebuild. Extracting the tars one
    after another leaves whichever came last, so this regenerates those
    files once more over the combined tree. No builder rolls a rebuilt
    collection's ``updated`` up into its parent catalogs, so this does
    that too (``tests/test_catalog_links.py`` fails otherwise). It then
    writes the files git should commit (everything changed, minus
    gitignored data) to metadata.tar for the git-commit job.
    """
    tars = sorted(HANDOFF.glob("built-*.tar"))
    if not tars:
        print("merge: no source built anything; nothing to merge")
        return 0
    for src in tars:
        print(f"merge: {src.name}: {_extract_tar(src)} file(s)")

    from lib import stac as stac_lib

    stac_lib.regenerate_links()
    stac_lib.rollup_updated()
    stac_lib.regenerate_catalog_docs()

    committable = changed_catalog_files(include_ignored=False)
    _write_tar(METADATA_TAR, committable)
    print(f"merge: {len(committable)} committable file(s) in "
          f"{METADATA_TAR.relative_to(ROOT)}")
    for rel in committable:
        print(f"  {rel}")
    return 0


def publish_phase() -> int:
    """Publish staged metadata and data, the same way a human would.

    Delegates to tools/publish.py rather than reimplementing it. Run after
    ``merge``, so catalog/ holds every rebuilt data file next to its
    metadata. publish.py uploads only what differs from the bucket.
    """
    subprocess.run(
        [sys.executable, str(ROOT / "tools" / "publish.py"), "--confirm"],
        check=True,
    )
    return 0


def git_commit_phase() -> int:
    """Commit any change `build` staged under catalog/, if there is one.

    refresh.yml's git-commit job calls this with no cloud credentials, by
    design (contents:write only): it touches git and nothing else. It runs
    on a fresh checkout, so it first extracts the metadata.tar that
    ``merge`` wrote in the publish job, when there is one.
    """
    if METADATA_TAR.is_file():
        print(f"git-commit: {METADATA_TAR.relative_to(ROOT)}: "
              f"{_extract_tar(METADATA_TAR)} file(s)")
    status = subprocess.run(
        ["git", "status", "--porcelain", "--", "catalog"],
        cwd=ROOT, capture_output=True, text=True, check=True,
    )
    if not status.stdout.strip():
        print("git-commit: catalog/ is unchanged; nothing to commit")
        return 0
    subprocess.run(["git", "add", "catalog"], cwd=ROOT, check=True)
    subprocess.run(
        ["git", "commit", "-m", "Refresh catalog metadata from the scheduled build"],
        cwd=ROOT, check=True,
    )
    subprocess.run(["git", "push"], cwd=ROOT, check=True)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--phase",
        choices=["probe", "build", "pack", "merge", "publish", "git-commit"],
    )
    parser.add_argument("--source", help="source id from tools/sources.yaml")
    parser.add_argument(
        "--list-scheduled", action="store_true",
        help="print the scheduled-tier source ids as a JSON array and exit",
    )
    args = parser.parse_args()

    if args.list_scheduled:
        print(json.dumps(scheduled_sources()))
        return 0

    if not args.phase:
        parser.error("--phase is required unless --list-scheduled is given")
    if args.phase in ("probe", "build", "pack") and not args.source:
        parser.error(f"--phase {args.phase} requires --source")

    if args.phase == "probe":
        return probe(args.source)
    if args.phase == "build":
        return build(args.source)
    if args.phase == "pack":
        return pack(args.source)
    if args.phase == "merge":
        return merge_phase()
    if args.phase == "publish":
        return publish_phase()
    return git_commit_phase()


if __name__ == "__main__":
    raise SystemExit(main())
