# AGENTS.md — Public lands

Guidance for AI agents working with this sub-catalog of [US Federal
Data](../AGENTS.md).

**Every claim here is either quoted from a source or measured from the
data.** Each collection's own `AGENTS.md` carries its join keys, quirks
and tested queries; this file stays about the sub-catalog as a whole.

## What this sub-catalog holds

- [`nps_parks`](nps_parks/AGENTS.md): built. NPS unit boundary polygons
  from the Land Resources Division with annual and monthly recreation
  visits from the IRMA visitor use statistics, keyed on the 4-letter
  unit code, plus a measured unit-to-county overlap crosswalk. Read that
  collection's own `AGENTS.md` for the multi-polygon unit keying, the
  units without boundaries, and tested queries.

## Status

One collection is built. See the [root AGENTS.md](../AGENTS.md) for
the catalog's conventions: GEOID joins, the pinned TIGER vintage, the NULL
suppression rule, and the phased order collections arrive in.
