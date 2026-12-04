# Hazards

Part of the [US Federal Data catalog](../README.md).

Will mirror FEMA's [OpenFEMA disaster declarations data](https://www.fema.gov/about/openfema/data-sets), the authoritative record of every federal disaster, emergency and fire-management declaration since 1953, with the counties and tribal areas each declaration covers. The planned collection, `fema_disaster_declarations`, ships the declarations table plus a county-level rollup asset with TIGER geometry pre-joined. Connecticut's 2022 switch from counties to planning regions and the all-counties placeholder FIPS `000` are quirks the collection's own `AGENTS.md` will document once it exists. Not built yet.

## Collections

<!-- generated:collections-table:start -->
<!-- generated:collections-table:end -->

### Planned

| Collection | Source | Geometry | Status |
|---|---|---|---|
| `fema_disaster_declarations` | FEMA OpenFEMA | table + polygon (county rollup, TIGER-joined) | planned |

No collection in this sub-catalog is published yet. See the [catalog
AGENTS.md](../AGENTS.md) for the conventions collections here will follow,
and the [repository](https://github.com/portolan-mirrors/us-federal-data)
for build status.
