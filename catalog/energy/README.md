# Energy and minerals

Part of the [US Federal Data catalog](../README.md).

Mirrors two federal safety and generation datasets, grouped together because both describe the physical infrastructure of energy and mineral extraction rather than economic activity. [EIA-860M](https://www.eia.gov/electricity/data/eia860m/), the Energy Information Administration's monthly supplement to Form EIA-860, lists every utility-scale generator in the United States with its plant location, fuel type, nameplate capacity and operating status, updated monthly. The [Mine Safety and Health Administration's open mine data](https://www.msha.gov/data-and-reports/mine-data-retrieval-system) covers every active and inactive mine MSHA regulates, with location, commodity and operator. Planned collections: `eia860m_generators` (point geometry, monthly fleet snapshots kept in `versions/`) and `msha_mines` (point geometry, built from MSHA's packed DMS coordinates). Neither is built yet.

## Collections

| Collection | Source | Geometry | Status |
|---|---|---|---|
| `eia860m_generators` | EIA-860M | point | planned |
| `msha_mines` | MSHA mine data retrieval system | point | planned |

No collection in this sub-catalog is published yet. See the [catalog
AGENTS.md](../AGENTS.md) for the conventions collections here will follow,
and the [repository](https://github.com/portolan-mirrors/us-federal-data)
for build status.
