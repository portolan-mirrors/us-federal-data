# Defense

Part of the [US Federal Data catalog](../README.md).

<!-- generated:nav:start -->
[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/defense/catalog.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)
<!-- generated:nav:end -->

Mirrors the Department of Defense's [DISDI Military Installations, Ranges and Training Areas (MIRTA) dataset](https://www.acq.osd.mil/eie/imr/rpid/disdi/index.html). `mirta_installations` holds point locations and `mirta_ranges` holds boundary polygons. Each collection's README quotes the source's own caveats on completeness and on boundary accuracy.

## Collections

`tools/lib/stac.py` in the
[source repository](https://github.com/portolan-mirrors/us-federal-data)
generates this table from each collection's data and `collection.json`.

<!-- generated:collections-table:start -->
| Collection | Geometry | Rows | Description | Browser |
|---|---|---:|---|---|
| [`mirta_installations`](mirta_installations/README.md) | point | 737 | Point locations of DoD installations, ranges and training areas, by service component, operational status and joint-base flag. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_installations/collection.json) |
| [`mirta_ranges`](mirta_ranges/README.md) | multipolygon, polygon | 825 | Boundary polygons of DoD installations, ranges and training areas, by service component, operational status and joint-base flag. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_ranges/collection.json) |
<!-- generated:collections-table:end -->

`mirta_installations` carries a `county_geoid` from a spatial join to US
Census TIGER counties. `mirta_ranges` does not, and its AGENTS.md explains
why. The collections share no ID column. Each collection's AGENTS.md
gives the measured `site_name` match and point-in-polygon match, and the
`mirta_installations` guide carries the spatial-join query.

See this sub-catalog's [AGENTS.md](AGENTS.md) for its agent guide, and
the [catalog AGENTS.md](../AGENTS.md) for catalog-wide conventions.
