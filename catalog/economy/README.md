# Economy

Part of the [US Federal Data catalog](../README.md).

<!-- generated:nav:start -->
[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/economy/catalog.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)
<!-- generated:nav:end -->

Mirrors county- and area-level economic statistics from two federal statistical agencies. The [Bureau of Labor Statistics Quarterly Census of Employment and Wages (QCEW)](https://www.bls.gov/cew/downloadable-data-files.htm) counts establishments, employment and wages by county and industry every quarter, with cells below a disclosure threshold suppressed rather than estimated. The [Bureau of Economic Analysis regional accounts](https://apps.bea.gov/regional/downloadzip.htm) publish personal income, GDP and other regional measures by county, state and BEA region, revised in full on each annual release. Both join to US Census TIGER/Line county geometry on their county FIPS codes.

## Collections

Geometry and row count are measured from each collection's own
published data and `collection.json`, never hand-typed:

<!-- generated:collections-table:start -->
| Collection | Geometry | Rows | Description | Browser |
|---|---|---:|---|---|
| [`bea_regional_accounts`](bea_regional_accounts/README.md) | none (multipolygon in a joined copy) | 13,831,898 | County, state and region GDP and personal income from BEA's regional accounts, reshaped from five wide bulk tables into one long table. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/collection.json) |
| [`qcew_county`](qcew_county/README.md) | none (multipolygon in a joined copy) | 1,281,324 | County establishments, employment and wages by NAICS sector and ownership, from BLS's quarterly census covering more than 95 percent of US jobs. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/collection.json) |
<!-- generated:collections-table:end -->

Both collections are built. They share `geoid` and `year`, so one join
gives GDP per covered job by county. Each README carries the recipe.

See the [catalog AGENTS.md](../AGENTS.md) for the conventions collections
here follow, and the
[repository](https://github.com/portolan-mirrors/us-federal-data) for
build status.
