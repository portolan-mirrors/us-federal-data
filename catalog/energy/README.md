# Energy and minerals

Part of the [US Federal Data catalog](../README.md).

Mirrors two federal safety and generation datasets, grouped together because both describe the physical infrastructure of energy and mineral extraction rather than economic activity. [EIA-860M](https://www.eia.gov/electricity/data/eia860m/), the Energy Information Administration's monthly supplement to Form EIA-860, lists every utility-scale generator in the United States with its plant location, fuel type, nameplate capacity and operating status, updated monthly. The [Mine Safety and Health Administration's open mine data](https://www.msha.gov/data-and-reports/mine-data-retrieval-system) covers every active and inactive mine MSHA regulates, with location, commodity and operator.

## Collections

Geometry and row count are measured from each built collection's own
published data and `collection.json`, never hand-typed, via
`lib.stac.catalog_table_row`:

| Collection | Geometry | Rows | Description |
|---|---|---:|---|
<!-- generated:collections-table:start -->
| [`eia860m_generators`](eia860m_generators/README.md) | point | 40,194 | Every US electric generator at a plant of 1 MW or greater combined nameplate capacity, from EIA's monthly preliminary inventory. |
<!-- generated:collections-table:end -->

### Planned

| Collection | Source | Geometry | Status |
|---|---|---|---|
| `msha_mines` | MSHA mine data retrieval system | point | planned |

See [`eia860m_generators`](eia860m_generators/README.md) for the generator
collection's full schema and map styles. `msha_mines` is not built yet;
see the [catalog AGENTS.md](../AGENTS.md) for the conventions it will
follow, and the [repository](https://github.com/portolan-mirrors/us-federal-data)
for build status.
