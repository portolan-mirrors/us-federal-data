# AGENTS.md — Energy and minerals

Guidance for AI agents working with this sub-catalog of [US Federal
Data](../AGENTS.md).

**Every claim here is quoted from a source, measured from the data, or
true of the builder code.** A collection's own `AGENTS.md` carries its
join keys, quirks and tested queries. This file covers the sub-catalog as
a whole.

## Collections

- [`eia860m_generators`](eia860m_generators/AGENTS.md): US electric
  generators from EIA-860M, as points. `status` is `operating`, `planned`,
  `retired` or `canceled`. The collection has no county GEOID column. Read
  its guide for its keys (`plant_id`, `generator_id`), the rows with no
  coordinates and tested queries.
- [`msha_mines`](msha_mines/AGENTS.md): one row for each mine in MSHA's
  open government data, with related employment, production and safety
  tables keyed on `mine_id`. `county_geoid` comes from a spatial join, not
  from MSHA's own county code. Read its guide for the coordinate checks,
  the rows with no usable geometry and tested queries.

See the [root AGENTS.md](../AGENTS.md) for the catalog's conventions: join
keys, the TIGER vintage, reason columns for NULL values and partitioned
collections.
