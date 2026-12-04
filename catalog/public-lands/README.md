# Public lands

Part of the [US Federal Data catalog](../README.md).

Mirrors National Park Service data served through [NPS IRMA, the Integrated Resource Management Applications data store](https://irma.nps.gov/DataStore/): park unit boundaries from the [NPS Land Resources Division's boundary and tract data service](https://services1.arcgis.com/fBc8EJBxQRMcHlei/arcgis/rest/services/NPS_Land_Resources_Division_Boundary_and_Tract_Data_Service/FeatureServer) paired with monthly recreation-visit counts from [NPS Visitor Use Statistics](https://www.nps.gov/subjects/socialscience/visitor-use-statistics.htm) ([IRMA Stats](https://irma.nps.gov/Stats/)). The one collection, `nps_parks`, pairs polygon boundaries with a visits table asset and a joined copy carrying each unit's latest-year visits; see its own [AGENTS.md](nps_parks/AGENTS.md) for the unit_code join key, the county crosswalk and every quirk. NPS boundaries are administrative (legislated), not a record of land ownership — the collection's own AGENTS.md says so plainly, quoting NPS's own service description.

## Collections

<!-- generated:collections-table:start -->
| Collection | Geometry | Rows | Description |
|---|---|---:|---|
| [`nps_parks`](nps_parks/README.md) | multipolygon, polygon | 437 | Every National Park Service unit's legislated boundary, paired with its monthly recreation-visit history back to 1979. |
<!-- generated:collections-table:end -->

See [`nps_parks`](nps_parks/README.md) for the collection's full schema
and map styles, and the [catalog AGENTS.md](../AGENTS.md) for the
conventions it follows, and the [repository](https://github.com/portolan-mirrors/us-federal-data)
for build status.
