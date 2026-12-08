# AGENTS.md — Public lands

Guidance for AI agents working with this sub-catalog of [US Federal
Data](../AGENTS.md).

**Every claim here is quoted from a source, measured from the data, or
true of the builder code.** A collection's own `AGENTS.md` carries its
join keys, quirks and tested queries. This file covers the sub-catalog as
a whole.

## Collections

- [`nps_parks`](nps_parks/AGENTS.md): NPS unit boundary polygons and a
  monthly recreation-visits table, keyed on the 4-letter `unit_code`. A
  crosswalk asset maps each unit to the counties it overlaps, with the
  measured overlap area. `unit_code` is not unique in the boundary table.
  Read the collection's guide for the units with more than one polygon,
  the units with visits and no boundary, and tested queries.

See the [root AGENTS.md](../AGENTS.md) for the catalog's conventions: join
keys, the TIGER vintage, reason columns for NULL values and partitioned
collections.
