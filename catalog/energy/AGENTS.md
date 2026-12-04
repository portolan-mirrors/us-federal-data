# AGENTS.md — Energy and minerals

Guidance for AI agents working with this sub-catalog of [US Federal
Data](../AGENTS.md).

**Every claim here is either quoted from a source or measured from the
data.**

## What this sub-catalog holds

Generator and mine datasets from the Energy Information Administration
and the Mine Safety and Health Administration.

- [`eia860m_generators`](eia860m_generators/AGENTS.md): built. US electric
  generators at plants of 1 MW or greater combined capacity, from
  EIA-860M, all statuses (operating, planned, retired, canceled or
  postponed), as points. Read that collection's own
  `AGENTS.md` for its join keys (`plant_id`, future EIA-860/EIA-923
  joins), quirks and tested queries — this file does not repeat them.
- [`msha_mines`](msha_mines/AGENTS.md): built. US mines from MSHA's open
  government data, all statuses, as points, with related employment,
  production and safety tables keyed on `mine_id`. Read that collection's
  own `AGENTS.md` for the coordinate plausibility screen, the
  no-coordinate rows, and tested queries.

## Status

Both collections are built. See the [root
AGENTS.md](../AGENTS.md) for the catalog's conventions: GEOID joins, the
pinned TIGER vintage, the NULL suppression rule, and the phased order
collections arrive in.
