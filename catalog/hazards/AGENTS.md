# AGENTS.md — Hazards

Guidance for AI agents working with this sub-catalog of [US Federal
Data](../AGENTS.md).

**Every claim here is quoted from a source, measured from the data, or
true of the builder code.** A collection's own `AGENTS.md` carries its
join keys, quirks and tested queries. This file covers the sub-catalog as
a whole.

## Collections

- [`fema_disaster_declarations`](fema_disaster_declarations/AGENTS.md):
  the OpenFEMA declarations table with the derived columns
  `county_geoid` and `area_scope`. `area_scope` separates the `county`,
  `statewide` and `tribal` rows, and `county_geoid` is NULL outside
  `county` rows. Its assets include a county rollup with TIGER geometry
  and a crosswalk for Connecticut and Alaska codes. Read its guide for the
  county `000` overload, the duplicate-row dedup and which codes resolve
  to a TIGER county.

See the [root AGENTS.md](../AGENTS.md) for the catalog's conventions: join
keys, the TIGER vintage, reason columns for NULL values and partitioned
collections.
