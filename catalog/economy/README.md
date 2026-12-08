# Economy

Part of the [US Federal Data catalog](../README.md).

<!-- generated:nav:start -->
[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/economy/catalog.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)
<!-- generated:nav:end -->

Economic statistics from the Bureau of Labor Statistics and the Bureau of Economic Analysis. `qcew_county` holds annual averages from the [Quarterly Census of Employment and Wages (QCEW)](https://www.bls.gov/cew/): establishments, employment and wages by county, ownership and NAICS sector. `bea_regional_accounts` holds annual GDP and personal income from the [BEA regional accounts](https://apps.bea.gov/regional/downloadzip.htm) for counties, states, BEA regions and the nation. Both carry a `geoid` column that joins to US Census TIGER/Line county geometry, with the exceptions that each collection's AGENTS.md lists.

## Collections

`tools/lib/stac.py` in the
[source repository](https://github.com/portolan-mirrors/us-federal-data)
generates this table from each collection's data and `collection.json`.

<!-- generated:collections-table:start -->
| Collection | Geometry | Rows | Description | Browser |
|---|---|---:|---|---|
| [`bea_regional_accounts`](bea_regional_accounts/README.md) | none (multipolygon in a joined copy) | 13,831,898 | County, state and region GDP and personal income from BEA's regional accounts, reshaped from wide bulk tables into one long table. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/collection.json) |
| [`qcew_county`](qcew_county/README.md) | none (multipolygon in a joined copy) | 1,281,324 | County establishments, employment and wages by NAICS sector and ownership, from the annual averages of the BLS Quarterly Census of Employment and Wages. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/collection.json) |
<!-- generated:collections-table:end -->

The collections share `geoid` and `year`, so one join gives GDP per
covered job by county. Each collection README carries the query.

See this sub-catalog's [AGENTS.md](AGENTS.md) for its agent guide, and
the [catalog AGENTS.md](../AGENTS.md) for catalog-wide conventions.
