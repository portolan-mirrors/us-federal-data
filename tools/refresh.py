#!/usr/bin/env python3
"""Phase CLI for the scheduled refresh pipeline (refresh.yml).

Four phases, run as separate jobs in refresh.yml: probe (cheap, every
scheduled source, daily cron) -> build (only sources that are due) ->
publish (one job, catalog-write concurrency group) -> git-commit (separate
job, no cloud credentials).

No dataset builder exists yet; the first one lands in Phase 1 of the build
plan, energy/eia860m_generators. Until a source has a
``tools/build_<id>.py`` module exposing ``probe()`` and ``build()``, every
phase for that source is a guarded no-op: this script checks for the module
before doing anything else, so the workflow it drives is syntactically
complete today and starts doing something the day a builder exists, with no
workflow edit required.

Run:
    python3 tools/refresh.py --phase probe   --source eia860m
    python3 tools/refresh.py --phase build   --source eia860m
    python3 tools/refresh.py --phase publish
    python3 tools/refresh.py --phase git-commit
    python3 tools/refresh.py --list-scheduled        # JSON array, for the
                                                       # refresh.yml matrix
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ROOT / "tools" / "sources.yaml"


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


def publish_phase() -> int:
    """Publish staged metadata and data, the same way a human would.

    Delegates to tools/publish.py rather than reimplementing it. A no-op
    today: with no builder, nothing changed, so it has nothing to upload.
    """
    subprocess.run(
        [sys.executable, str(ROOT / "tools" / "publish.py"), "--confirm"],
        check=True,
    )
    return 0


def git_commit_phase() -> int:
    """Commit any change `build` staged under catalog/, if there is one.

    refresh.yml's git-commit job calls this with no cloud credentials, by
    design (contents:write only): it touches git and nothing else. With no
    builder yet there is nothing to check or commit, so it exits cleanly.
    """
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
        "--phase", choices=["probe", "build", "publish", "git-commit"],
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
    if args.phase in ("probe", "build") and not args.source:
        parser.error(f"--phase {args.phase} requires --source")

    if args.phase == "probe":
        return probe(args.source)
    if args.phase == "build":
        return build(args.source)
    if args.phase == "publish":
        return publish_phase()
    return git_commit_phase()


if __name__ == "__main__":
    raise SystemExit(main())
