# AGENTS.md — Defense

Guidance for AI agents working with this sub-catalog of [US Federal
Data](../AGENTS.md).

**Every claim here is either quoted from a source or measured from the
data.** A collection's own `AGENTS.md` carries its join keys, quirks and
tested queries; this file stays about the sub-catalog as a whole.

## What this sub-catalog holds

A mirror of DoD DISDI MIRTA installation and range locations.

## Collections

- [`mirta_installations`](mirta_installations/AGENTS.md): DoD
  installation point locations, FY2024 release, with a `county_geoid`
  from a spatial join to US Census TIGER counties. See its own
  `AGENTS.md` for the join to `mirta_ranges` and the county join's
  measured coverage.
- [`mirta_ranges`](mirta_ranges/AGENTS.md): Installation,
  range and training-area boundary polygons from the same FY2024
  release, with a derived `area_km2`. Carries no `county_geoid`; see its
  own `AGENTS.md` for why.

See the [root AGENTS.md](../AGENTS.md) for the catalog's conventions:
GEOID joins, the pinned TIGER vintage, and the NULL suppression rule.
