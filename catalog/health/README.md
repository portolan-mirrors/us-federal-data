# Health

Part of the [US Federal Data catalog](../README.md).

Will mirror the Centers for Disease Control and Prevention's [PLACES project](https://www.cdc.gov/places/index.html), which models 40 chronic-disease, risk-behavior and health-outcome measures down to small areas using Behavioral Risk Factor Surveillance System data and census estimates. PLACES ships the same measures at four geographies, so this sub-catalog is planned to carry four collections: `places_county`, `places_tract`, `places_place` and `places_zcta`, each joined to US Census TIGER/Line boundaries on its own GEOID. None is built yet.

## Collections

<!-- generated:collections-table:start -->
<!-- generated:collections-table:end -->

### Planned

| Collection | Source | Geometry | Status |
|---|---|---|---|
| `places_county` | CDC PLACES | polygon (county, TIGER-joined) | planned |
| `places_tract` | CDC PLACES | polygon (tract) | planned |
| `places_place` | CDC PLACES | polygon (place) | planned |
| `places_zcta` | CDC PLACES | polygon (ZCTA) | planned |

No collection in this sub-catalog is published yet. See the [catalog
AGENTS.md](../AGENTS.md) for the conventions collections here will follow,
and the [repository](https://github.com/portolan-mirrors/us-federal-data)
for build status.
