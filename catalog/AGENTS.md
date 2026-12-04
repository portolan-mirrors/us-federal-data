# AGENTS.md — US Federal Data

Guidance for AI agents and automated clients working with this catalog.

**One rule survives every edit to this file.** Every claim here is either
quoted from a source or measured from the data. If you cannot point at
where a fact came from, it does not belong in this file. An agent acting on
an invented join key or an invented column name produces a confident wrong
answer, and nothing downstream catches it.

## What this catalog holds

US federal statistical and geospatial data, mirrored as GeoParquet and
PMTiles, organized into eight themed sub-catalogs: `economy/`, `energy/`
(titled "Energy and minerals"), `health/`, `hazards/`, `education/`,
`public-lands/`, `transport/` and `defense/`. The public root is
`https://data.source.coop/portolan-mirrors/us-federal-data/catalog.json`
(`catalog.publish.yaml`'s `public_base`).

All 18 collections across the eight sub-catalogs are built. Three are
published so far: `energy/eia860m_generators` (Phase 1 of the build
plan), plus `economy/qcew_county` and `economy/bea_regional_accounts`
(Phase 2). The 15 Phase 3 collections await publication. Each
sub-catalog's own README lists its collections. Check a sub-catalog's
`links` for `rel:child` entries before assuming a collection exists: a
sub-catalog with none has an empty child list.

## Where facts live

Three homes, never a fourth. Authored facts (producer, license, citation,
the tagline and suggested uses) live in a collection's own
`.portolan/metadata.yaml`, gated by `tests/test_no_data_numbers.py`
against a hand-typed measured number. Measured facts (row counts, extents,
column stats) are stamped into that collection's `collection.json` at
build time, for example `eia860m:extracted`. Method narrative (how a
builder produced the file, the exact commands run) lives in that
collection's own `AGENTS.md`. A new collection's builder writes to these
three places and nowhere else.

## Join keys

Once a GEOID-keyed collection lands, it carries one of these columns, per
the plan's design and `tools/lib/tiger_join.py`:

- `geoid` — joins one-to-one to a Census TIGER/Line feature at that
  collection's own geography (county, tract, place or ZCTA).
- `county_geoid` — joins many-to-one to a county, for a collection reported
  at a finer geography or as an event (a disaster declaration, a mine).
- `cbsa_geoid` — joins many-to-one to a Core-Based Statistical Area, for a
  collection reported at the metro level (BEA's metro series).

Every GEOID join in this catalog uses one pinned TIGER/Line vintage, read
from `tiger_vintage` in `tools/sources.yaml` (this repository), not
hand-typed per collection. `tools/lib/tiger_join.py` reads that value at
build time. Phase 2 implemented the join, and
`economy/qcew_county` and `economy/bea_regional_accounts` are the first
two collections to use it. The same vintage
is the one
[us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json)
and
[us-census-catalog](https://data.source.coop/portolan-mirrors/us-census-catalog/catalog.json)
pin, so a join across all three catalogs never silently crosses a
boundary-vintage line. A collection's own `AGENTS.md`, once it exists,
states which side of its join is unique and the unmatched-row count,
measured against the published files.

## Suppression: NULL, never 0

A withheld value is always NULL in this catalog, never a source's own
zero-filled placeholder. This rule is universal: `tools/lib/nulls.py`'s
`assert_no_zero_filled` runs during every build to make sure a literal
`0` in a suppression-eligible column is always a real measured zero.

Where the source itself publishes a disclosure flag alongside the
withheld value (BLS QCEW, BEA regional accounts), this catalog nulls the
value from that flag via `suppress_to_null` and adds a sibling
`<column>_suppressed` column giving the withholding reason, so a query
can tell "withheld" apart from "not applicable." A query that `GROUP BY`s
or averages such a column without checking its `_suppressed` sibling for
NULLs is reading right past that reason. Not every source publishes a
flag to carry over: CDC PLACES' small-sample rule leaves a withheld
estimate blank in the source file with no accompanying flag, so
`health/places_county` (and the other three PLACES geographies) cast
that blank straight to NULL and ship no `_suppressed` column at all — see
its own AGENTS.md. Check a collection's own AGENTS.md before assuming a
`_suppressed` sibling exists.

## Partitioned collections: HTTPS does not glob

A collection published as Hive `year=YYYY/` partitions (`economy/qcew_county`
is the first) cannot be read with a `year=*` wildcard over plain HTTPS:
HTTPS offers no directory listing, so DuckDB requests the literal `*`
path and gets a 404, not an expansion. Every published recipe that reads
"every partition" instead builds the list of partition URLs explicitly
with `generate_series` + `list_transform`, and reads `year` back out of
each one with `hive_partitioning = true`:

```sql
SELECT year, count(*) AS rows
FROM read_parquet(
  list_transform(
    generate_series(2015, 2025),
    y -> 'https://.../collection/year=' || y || '/collection.parquet'
  ),
  hive_partitioning = true
)
GROUP BY year ORDER BY year;
```

`tools/lib/readme.py`'s `partition_list_expr` and `partition_glob_query`
render exactly this idiom; a builder for a new partitioned collection
calls one of those, so a later collection's docs copy the helper, not a
hand-typed copy of this SQL that can quietly drift from what actually
works against plain HTTPS. See `economy/qcew_county`'s own README and
AGENTS.md for both forms in use.

## Quirks that produce silently wrong answers

Each collection's own `AGENTS.md` carries its quirks (a non-WGS84
projection, a renamed column, inconsistent casing) once it is built; this
file stays about conventions that hold across the whole catalog. See
[`energy/eia860m_generators`'s AGENTS.md](energy/eia860m_generators/AGENTS.md)
for the first example: preliminary-data revisions, a status column whose
code set depends on another column, and rows with no coordinates. Both
economy collections carry a Connecticut quirk: the state replaced its
eight counties with nine planning regions, and each source switched on
its own date.

## Structure

Assets and structural links resolve relative to the object that carries
them. Only the root `catalog.json` carries a `self` link; a sub-catalog or
collection's location is tracked by whoever is reading it, not hardcoded,
so the catalog can be mirrored or moved without rewriting every file.
