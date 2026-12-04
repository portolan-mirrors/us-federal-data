# Energy and minerals

Part of the [US Federal Data catalog](../README.md).

Mirrors two federal safety and generation datasets, grouped together because both describe the physical infrastructure of energy and mineral extraction rather than economic activity. [EIA-860M](https://www.eia.gov/electricity/data/eia860m/), the Energy Information Administration's monthly supplement to Form EIA-860, lists every utility-scale generator in the United States with its plant location, fuel type, nameplate capacity and operating status, updated monthly. The [Mine Safety and Health Administration's open mine data](https://www.msha.gov/data-and-reports/mine-data-retrieval-system) covers every active and inactive mine MSHA regulates, with location, commodity, operator and, in two related tables, employment/production and accident/violation counts rolled up per mine.

## Collections

Geometry and row count are measured from each built collection's own
published data and `collection.json`, never hand-typed, via
`lib.stac.catalog_table_row`:

<!-- generated:collections-table:start -->
| Collection | Geometry | Rows | Description |
|---|---|---:|---|
| [`eia860m_generators`](eia860m_generators/README.md) | point | 40,194 | Every US electric generator at a plant of 1 MW or greater combined nameplate capacity, from EIA's monthly preliminary inventory. |
| [`msha_mines`](msha_mines/README.md) | point | 92,144 | Every mine the Mine Safety and Health Administration regulates, active and historical, with employment, production, accident and violation counts rolled up per mine. |
<!-- generated:collections-table:end -->

See [`eia860m_generators`](eia860m_generators/README.md) and
[`msha_mines`](msha_mines/README.md) for each collection's full schema,
map styles and related tables.
