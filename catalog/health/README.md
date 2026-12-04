# Health

Part of the [US Federal Data catalog](../README.md).

<!-- generated:nav:start -->
[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/health/catalog.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)
<!-- generated:nav:end -->

Mirrors the Centers for Disease Control and Prevention's [PLACES project](https://www.cdc.gov/places/index.html), the 2025 release, which models 40 chronic-disease, risk-behavior and health-outcome measures down to small areas using Behavioral Risk Factor Surveillance System data and census estimates. PLACES ships the same 40 measures at four geographies, so this sub-catalog carries four collections: `places_county`, `places_tract`, `places_place` and `places_zcta`, each joined to US Census TIGER/Line boundaries on its own GEOID.

## Collections

Geometry and row count are measured from each collection's own
published data and `collection.json`, never hand-typed:

<!-- generated:collections-table:start -->
| Collection | Geometry | Rows | Description | Browser |
|---|---|---:|---|---|
| [`places_county`](places_county/README.md) | none (multipolygon in a joined copy) | 3,143 | Forty modeled chronic-disease, risk-behavior and health-outcome measures for every US county, joined to TIGER county geometry. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/health/places_county/collection.json) |
| [`places_place`](places_place/README.md) | none (point in a joined copy) | 29,923 | Forty modeled chronic-disease and health-outcome measures for every US incorporated and census-designated place, joined to TIGER place geometry. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/health/places_place/collection.json) |
| [`places_tract`](places_tract/README.md) | none (point in a joined copy) | 83,522 | Forty modeled chronic-disease and health-outcome measures for every US census tract, the finest geography PLACES publishes. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/health/places_tract/collection.json) |
| [`places_zcta`](places_zcta/README.md) | none (point in a joined copy) | 32,520 | Forty modeled chronic-disease and health-outcome measures for every US ZIP Code Tabulation Area. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/health/places_zcta/collection.json) |
<!-- generated:collections-table:end -->

All four collections are built and share the same 40 measure ids and
the same `2025 release` vintage. `places_tract` carries its own county's
GEOID in `county_geoid`, so one join against `places_county` compares a
neighborhood estimate against its county baseline; each collection's
AGENTS.md carries the recipe. Each collection's main table stays
geometry-free. `places_county` ships a persisted GeoParquet joined to
TIGER polygon geometry; `places_tract`, `places_place` and `places_zcta`
instead ship a lighter `*_points.parquet` asset (five headline measures,
the source's own representative point as real point geometry) and get
their PMTiles and map styles from a TIGER polygon join done at build
time, not published as a separate polygon asset.

See the [catalog AGENTS.md](../AGENTS.md) for the conventions collections
here follow, and the
[repository](https://github.com/portolan-mirrors/us-federal-data) for
build status.
