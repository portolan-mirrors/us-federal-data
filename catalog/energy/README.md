# Energy and minerals

Part of the [US Federal Data catalog](../README.md).

<!-- generated:nav:start -->
[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/energy/catalog.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)
<!-- generated:nav:end -->

`eia860m_generators` holds US electric generators from [EIA-860M](https://www.eia.gov/electricity/data/eia860m/), the Energy Information Administration's Preliminary Monthly Electric Generator Inventory. Each row carries technology, nameplate capacity and a status of operating, planned, retired or canceled. Its README quotes EIA's plant-size floor. `msha_mines` holds one row for each mine in the [Mine Safety and Health Administration's open government data](https://arlweb.msha.gov/OpenGovernmentData/OGIMSHA.asp), with status, operator and county. Related tables keyed on `mine_id` carry employment and production, and accidents and violations.

## Collections

`tools/lib/stac.py` in the
[source repository](https://github.com/portolan-mirrors/us-federal-data)
generates this table from each collection's data and `collection.json`.

<!-- generated:collections-table:start -->
| Collection | Geometry | Rows | Description | Browser |
|---|---|---:|---|---|
| [`eia860m_generators`](eia860m_generators/README.md) | point | 40,194 | Generating units at US electric power plants with 1 megawatt or greater of combined nameplate capacity, from EIA's Preliminary Monthly Electric Generator Inventory. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/energy/eia860m_generators/collection.json) |
| [`msha_mines`](msha_mines/README.md) | point | 92,144 | Coal and metal/non-metal mines from the Mine Safety and Health Administration's Mines data set, with employment, production, accident and violation figures rolled up per mine. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/energy/msha_mines/collection.json) |
<!-- generated:collections-table:end -->

See this sub-catalog's [AGENTS.md](AGENTS.md) for its agent guide, and
the [catalog AGENTS.md](../AGENTS.md) for catalog-wide conventions.
