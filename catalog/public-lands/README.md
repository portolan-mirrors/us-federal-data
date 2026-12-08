# Public lands

Part of the [US Federal Data catalog](../README.md).

<!-- generated:nav:start -->
[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/public-lands/catalog.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)
<!-- generated:nav:end -->

Mirrors National Park Service boundaries and visit counts. Unit boundaries come from the [NPS Land Resources Division boundary and tract data service](https://services1.arcgis.com/fBc8EJBxQRMcHlei/arcgis/rest/services/NPS_Land_Resources_Division_Boundary_and_Tract_Data_Service/FeatureServer). Monthly recreation-visit counts come from NPS Visitor Use Statistics ([IRMA Stats](https://irma.nps.gov/Stats/)). `nps_parks` holds boundary polygons, a visits table, a copy of the polygons with each unit's latest-year visits and a unit-to-county crosswalk. Some units have visits and no boundary, and some have a boundary and no visits. The collection's [AGENTS.md](nps_parks/AGENTS.md) counts both and gives the `unit_code` join key. The same guide quotes the NPS statement that a boundary is not a record of land ownership.

## Collections

`tools/lib/stac.py` in the
[source repository](https://github.com/portolan-mirrors/us-federal-data)
generates this table from each collection's data and `collection.json`.

<!-- generated:collections-table:start -->
| Collection | Geometry | Rows | Description | Browser |
|---|---|---:|---|---|
| [`nps_parks`](nps_parks/README.md) | multipolygon, polygon | 437 | National Park Service unit boundaries from the Land Resources Division, with monthly recreation visits from NPS Visitor Use Statistics. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/public-lands/nps_parks/collection.json) |
<!-- generated:collections-table:end -->

See this sub-catalog's [AGENTS.md](AGENTS.md) for its agent guide, and
the [catalog AGENTS.md](../AGENTS.md) for catalog-wide conventions.
