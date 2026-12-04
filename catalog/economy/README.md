# Economy

Part of the [US Federal Data catalog](../README.md).

Mirrors county- and area-level economic statistics from two federal statistical agencies. The [Bureau of Labor Statistics Quarterly Census of Employment and Wages (QCEW)](https://www.bls.gov/cew/downloadable-data-files.htm) counts establishments, employment and wages by county and industry every quarter, with cells below a disclosure threshold suppressed rather than estimated. The [Bureau of Economic Analysis regional accounts](https://apps.bea.gov/regional/downloadzip.cfm) publish personal income, GDP by county and metro area, and other regional measures, revised in full on each annual release. Both join to US Census TIGER/Line county geometry on their county FIPS codes. Planned collections: `qcew_county` (BLS QCEW, county, quarterly) and `bea_regional_accounts` (BEA regional accounts, county and metro, annual). Neither is built yet.

## Collections

| Collection | Source | Geometry | Status |
|---|---|---|---|
| `qcew_county` | BLS QCEW | polygon (county, TIGER-joined) | planned |
| `bea_regional_accounts` | BEA regional accounts | polygon (county/metro, TIGER-joined) | planned |

No collection in this sub-catalog is published yet. See the [catalog
AGENTS.md](../AGENTS.md) for the conventions collections here will follow,
and the [repository](https://github.com/portolan-mirrors/us-federal-data)
for build status.
