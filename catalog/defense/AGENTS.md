# AGENTS.md — Defense

Guidance for AI agents working with this sub-catalog of [US Federal
Data](../AGENTS.md).

**Every claim here is quoted from a source, measured from the data, or
true of the builder code.** A collection's own `AGENTS.md` carries its
join keys, quirks and tested queries. This file covers the sub-catalog as
a whole.

## Collections

Both collections mirror the DoD DISDI MIRTA dataset. In each
`collection.json`, `mirta:source_modified` gives the last edit date of the
source layer and `mirta:extracted` gives the date of this copy.

- [`mirta_installations`](mirta_installations/AGENTS.md): point
  locations, with `county_geoid` and `state_geoid` from a spatial join to
  US Census TIGER counties.
- [`mirta_ranges`](mirta_ranges/AGENTS.md): boundary polygons, with a
  derived `area_km2`. It has no `county_geoid`, and its guide explains
  why.

## Joining the collections

The collections share no ID column. Join on `site_name` with a
case-insensitive match, or use a point-in-polygon spatial join. The
[`mirta_installations` guide](mirta_installations/AGENTS.md) gives the
measured match counts for both methods.

See the [root AGENTS.md](../AGENTS.md) for the catalog's conventions: join
keys, the TIGER vintage, reason columns for NULL values and partitioned
collections.
