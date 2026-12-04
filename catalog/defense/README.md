# Defense

Part of the [US Federal Data catalog](../README.md).

<!-- generated:nav:start -->
[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/defense/catalog.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)
<!-- generated:nav:end -->

Mirrors the Department of Defense's [DISDI Military Installations, Ranges and Training Areas (MIRTA) dataset](https://www.acq.osd.mil/eie/imr/rpid/disdi/index.html), the public point and boundary dataset for major US military sites. Two collections: `mirta_installations` (point locations) and `mirta_ranges` (installation, range and training-area boundaries). MIRTA documents itself as neither a complete list of DoD property nor a legal boundary record; each collection's own `AGENTS.md` repeats that caveat with the exact measured counts.

## Collections

Geometry and row count are measured from each collection's own
published data and `collection.json`, never hand-typed:

<!-- generated:collections-table:start -->
| Collection | Geometry | Rows | Description | Browser |
|---|---|---:|---|---|
| [`mirta_installations`](mirta_installations/README.md) | point | 737 | Point locations of DoD installations, ranges and training areas, by service component, operational status and joint-base flag. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_installations/collection.json) |
| [`mirta_ranges`](mirta_ranges/README.md) | multipolygon, polygon | 825 | Boundary polygons of DoD installations, ranges and training areas, by service component, operational status and joint-base flag. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_ranges/collection.json) |
<!-- generated:collections-table:end -->

Both collections are built. `mirta_installations` carries a `county_geoid`
from a spatial join to US Census TIGER counties; `mirta_ranges` does not,
because a range can span more than one county. Neither collection shares
an ID column with the other; each README and AGENTS.md carries the
measured name-match and spatial-join recipes that link them.

See the [catalog AGENTS.md](../AGENTS.md) for the conventions collections
here follow, and the
[repository](https://github.com/portolan-mirrors/us-federal-data) for
build status.
