# Economy

Part of the [US Federal Data catalog](../README.md).

Mirrors county- and area-level economic statistics from two federal statistical agencies. The [Bureau of Labor Statistics Quarterly Census of Employment and Wages (QCEW)](https://www.bls.gov/cew/downloadable-data-files.htm) counts establishments, employment and wages by county and industry every quarter, with cells below a disclosure threshold suppressed rather than estimated. The [Bureau of Economic Analysis regional accounts](https://apps.bea.gov/regional/downloadzip.cfm) publish personal income, GDP and other regional measures by county, state and BEA region, revised in full on each annual release. Both join to US Census TIGER/Line county geometry on their county FIPS codes.

## Collections

| Collection | Source | Rows | Geometry | Status |
|---|---|---:|---|---|
| [`qcew_county`](qcew_county/README.md) | BLS QCEW | 1,281,324 | polygon (county/state, TIGER-joined copies) | built |
| [`bea_regional_accounts`](bea_regional_accounts/README.md) | BEA regional accounts | 13,831,898 | polygon (county/state, TIGER-joined copies) | built |

Both collections are built. They share `geoid` and `year`, so one join
gives GDP per covered job by county. Each README carries the recipe.

See the [catalog AGENTS.md](../AGENTS.md) for the conventions collections
here follow, and the
[repository](https://github.com/portolan-mirrors/us-federal-data) for
build status.
