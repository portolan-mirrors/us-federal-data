# us-federal-data

A [Portolan](https://www.portolan-sdi.org/) catalog mirroring statistical
and geospatial datasets published by US federal agencies, as cloud-native
GeoParquet and PMTiles on Source Cooperative. Built from
[portolan-catalog-template](https://github.com/portolan-sdi/portolan-catalog-template);
see [SETUP.md history](https://github.com/portolan-mirrors/us-federal-data/commits/main/SETUP.md)
for how this repository was bootstrapped. Scope and the build plan are
tracked at [portolan-sdi/portolan-data#91](https://github.com/portolan-sdi/portolan-data/issues/91).

**The published catalog is [catalog/](catalog/README.md)**, served at
`https://data.source.coop/portolan-mirrors/us-federal-data/catalog.json`.
Everything in `catalog/` is published 1:1 to that bucket prefix; nothing
outside it ever is. See [catalog/AGENTS.md](catalog/AGENTS.md) for how an
agent should read the published catalog, and this file for how the
repository that builds it is organized.

## Repository layout

| Path | What it is |
|---|---|
| `catalog/` | The published tree — see [catalog/README.md](catalog/README.md) |
| `catalog.publish.yaml` | Where it publishes, and under what public URL |
| `tools/lib/` | Shared builder library: paths, provenance, tiling, styles, suppression handling, the catalog-tree link scan |
| `tools/sources.yaml` | Per-source refresh cadence, probe type and tier; the pinned TIGER vintage |
| `tools/build_<source>.py` | One builder per dataset, each exposing `probe()` and `build()` |
| `tools/refresh.py` | The phase CLI `.github/workflows/refresh.yml` drives: probe, build, pack, merge, publish, git-commit |
| `tools/requirements-refresh.txt` | The pinned packages the builders and `refresh.py` need |
| `tools/publish.py`, `tools/upload_data.py` | The sync to object storage; dry run by default |
| `staging/` | Per-source scratch and downloads, one directory per source, gitignored |
| `tests/` | The gates CI runs on every pull request |
| `docs/conformance.md` | Any validator finding this catalog accepts, and why |
| `tools/check_quotes.py` | Opt-in pre-publish check: fetches each quoted span's cited page and reports whether it occurs verbatim |

## How a build works

Each dataset builder under `tools/build_<source>.py` exposes `probe()`
(cheap: has the upstream changed since the last build?) and `build()`
(download to `staging/<source>/`, convert, tile, write
`catalog/<sub_catalog>/<collection_id>/`).
`tools/lib/` holds everything a builder should not re-implement: paths and
identity (`fedcommon.py`), the tylertoo wrapper and tiling defaults
(`tiles.py`), suppression-to-NULL handling (`nulls.py`), the pinned TIGER
join (`tiger_join.py`, a stub until Phase 2), `collection.json` writing and
the child-link scan (`stac.py`), metadata loading and README rendering
(`metadata.py`, `readme.py`), the `versions/` archive (`versions.py`), and
MapLibre style helpers (`styles.py`).

To run a builder by hand, install its packages first:

```bash
python3 -m venv .venv
.venv/bin/pip install -r tools/requirements-refresh.txt
```

A collection's authored facts — producer, license, attribution, source
page — live once, in its own `.portolan/metadata.yaml`; `README.md`,
`AGENTS.md`'s descriptive sections and the STAC `description` are rendered
from it, never typed twice.

## Publish

```bash
python3 tools/publish.py            # dry run: what would change
python3 tools/publish.py --confirm  # upload; needs AWS credentials
```

It never deletes. `.github/workflows/publish.yml` runs this on every merge
to `main` that touches `catalog/`, and `.github/workflows/refresh.yml` runs
the same scripts on a schedule, for the "scheduled" tier in
`tools/sources.yaml`. Both authenticate through Source Cooperative's OIDC
exchange into the AWS profile `catalog.publish.yaml` already names; no
stored key.

## Test

```bash
python3 tests/run_all.py
```

See [catalog/AGENTS.md](catalog/AGENTS.md) for the conformance and
STAC-validity gates this runs, and
[portolan-sdi/portolan-data#91](https://github.com/portolan-sdi/portolan-data/issues/91)
and this repository's [issues](https://github.com/portolan-mirrors/us-federal-data/issues)
for build status.

`tools/check_quotes.py` is a separate, opt-in pre-publish check: it fetches
every page a `.portolan/metadata.yaml` cites for a quoted span and reports
whether the span occurs verbatim. It is network-dependent and slow, so it
is not in `run_all.py` -- run it by hand before a publish:

```bash
python3 tools/check_quotes.py
```

## License

Apache-2.0, covering the tooling in this repository. Each collection's data
carries its own license, stated in its `collection.json` and README once it
is built.
