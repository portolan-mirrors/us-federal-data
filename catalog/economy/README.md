# Economy

Part of the [US Federal Data catalog](../README.md).

Mirrors county- and area-level economic statistics from two federal statistical agencies. The [Bureau of Labor Statistics Quarterly Census of Employment and Wages (QCEW)](https://www.bls.gov/cew/downloadable-data-files.htm) counts establishments, employment and wages by county and industry every quarter, with cells below a disclosure threshold suppressed rather than estimated. The [Bureau of Economic Analysis regional accounts](https://apps.bea.gov/regional/downloadzip.cfm) publish personal income, GDP by county and metro area, and other regional measures, revised in full on each annual release. Both join to US Census TIGER/Line county geometry on their county FIPS codes.

## Collections

| Collection | Source | Geometry | Status |
|---|---|---|---|
| `qcew_county` | BLS QCEW | polygon (county, TIGER-joined) | in progress |
| [`bea_regional_accounts`](bea_regional_accounts/README.md) | BEA regional accounts | polygon (county/state, TIGER-joined) | built |

See the [catalog AGENTS.md](../AGENTS.md) for the conventions collections
here follow, and the
[repository](https://github.com/portolan-mirrors/us-federal-data) for
build status.
