# AGENTS.md — Economy

Guidance for AI agents working with this sub-catalog of [US Federal
Data](../AGENTS.md).

**Every claim here is quoted from a source, measured from the data, or
true of the builder code.** A collection's own `AGENTS.md` carries its
join keys, quirks and tested queries. This file covers the sub-catalog as
a whole.

## Collections

- [`bea_regional_accounts`](bea_regional_accounts/AGENTS.md): BEA GDP and
  personal income for counties, states, BEA regions and the nation, in
  long format. Its assets include county and state copies joined to TIGER
  geometry and a crosswalk for BEA's combined area codes.
- [`qcew_county`](qcew_county/AGENTS.md): BLS QCEW annual averages by
  county, Hive-partitioned by year. `qcew:first_year` and
  `qcew:latest_year` in its `collection.json` give the range. Its assets
  include county and state copies joined to TIGER geometry.

## Joining the collections

Both tables carry `geoid` and `year`. Each row of `bea_regional_accounts`
also carries a `geo_level`, so filter to `geo_level = 'county'` before a
county join. `qcew_county` repeats a county at more than one aggregation
level, so filter on `agglvl_code` as its guide describes. Both collections change
Connecticut's area codes inside their series, and each guide gives the
measured switch year.

See the [root AGENTS.md](../AGENTS.md) for the catalog's conventions: join
keys, the TIGER vintage, reason columns for NULL values and partitioned
collections.
