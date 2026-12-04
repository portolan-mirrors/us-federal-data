# AGENTS.md — Economy

Guidance for AI agents working with this sub-catalog of [US Federal
Data](../AGENTS.md).

**Every claim here is either quoted from a source or measured from the
data.** A collection's own `AGENTS.md` carries its join keys, quirks and
tested queries; this file stays about the sub-catalog as a whole.

## What this sub-catalog holds

County- and area-level economic statistics from the Bureau of Labor
Statistics and the Bureau of Economic Analysis.

## Status

- [`bea_regional_accounts`](bea_regional_accounts/AGENTS.md): built. BEA
  county/state/region GDP and personal income, long-format, with
  TIGER-joined county and state copies, PMTiles and six map styles. See
  its own `AGENTS.md` for the GeoFIPS crosswalk and tested queries.
- [`qcew_county`](qcew_county/AGENTS.md): built. BLS QCEW annual
  averages for 2015-2025, Hive-partitioned by year, with TIGER-joined
  county and state copies, PMTiles and five map styles. See its own
  `AGENTS.md` for the Connecticut boundary change and tested queries.

See the [root AGENTS.md](../AGENTS.md) for the catalog's conventions:
GEOID joins, the pinned TIGER vintage, the NULL suppression rule, and the
phased order collections arrive in.
