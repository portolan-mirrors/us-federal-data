# AGENTS.md — Hazards

Guidance for AI agents working with this sub-catalog of [US Federal
Data](../AGENTS.md).

**Every claim here is either quoted from a source or measured from the
data.** A collection's own `AGENTS.md` carries its join keys, quirks and
tested queries; this file stays about the sub-catalog as a whole.

## What this sub-catalog holds

FEMA's OpenFEMA disaster declarations, plus a derived county-level rollup.

## Status

- [`fema_disaster_declarations`](fema_disaster_declarations/AGENTS.md):
  built. The declarations table essentially as FEMA publishes it (two
  derived columns, `county_geoid` and `area_scope`, resolve FEMA's own
  overload of the placeholder county FIPS `000` between a true statewide
  declaration and a tribal/village area), plus a derived county rollup
  with TIGER geometry pre-joined, six map styles and a Connecticut/
  Alaska geoid crosswalk. See its own `AGENTS.md` for the county-000
  overload, the New England duplicate-row dedup, and which Connecticut/
  Alaska codes resolve to a current TIGER county and which do not.

See the [root AGENTS.md](../AGENTS.md) for the catalog's conventions:
GEOID joins, the pinned TIGER vintage, the NULL suppression rule, and the
phased order collections arrive in.
