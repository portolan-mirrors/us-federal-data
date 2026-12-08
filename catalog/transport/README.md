# Transport

Part of the [US Federal Data catalog](../README.md).

<!-- generated:nav:start -->
[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/transport/catalog.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)
<!-- generated:nav:end -->

`faa_airports` holds the Federal Aviation Administration's [passenger boarding and all-cargo data](https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats/passenger). Its airport locations come from the Bureau of Transportation Statistics' [National Transportation Atlas Database (NTAD) Aviation Facilities](https://geodata.bts.gov/datasets/usdot::aviation-facilities) layer. `usace_ports` mirrors the [NTAD Principal Ports](https://doi.org/10.21949/1522248) layer, with tonnage from the US Army Corps of Engineers. `faf5_zones`, `faf5_flows` and `faf5_network` mirror the [Freight Analysis Framework version 5 (FAF5)](https://faf.ornl.gov/faf5/). They hold its domestic zones, its zone-to-zone flows by commodity and mode, and its highway network with assigned truck tonnage. The `faf5_flows` README describes those flows as modeled estimates, not observed shipments.

## Collections

`tools/lib/stac.py` in the
[source repository](https://github.com/portolan-mirrors/us-federal-data)
generates this table from each collection's data and `collection.json`.

<!-- generated:collections-table:start -->
| Collection | Geometry | Rows | Description | Browser |
|---|---|---:|---|---|
| [`faa_airports`](faa_airports/README.md) | point | 1,677 | US airports with FAA calendar-year enplanement and all-cargo landed-weight statistics, hub classification, joined to BTS NTAD locations. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/collection.json) |
| [`faf5_flows`](faf5_flows/README.md) | none (linestring in a joined copy) | 34,728,018 | Freight flows between FAF5 zones by commodity and mode: estimated tons, value and ton-miles for the base year, the annual years and the forecast years. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_flows/collection.json) |
| [`faf5_network`](faf5_network/README.md) | linestring, multilinestring | 487,394 | The FAF5 highway network links, with the assigned truck tons and trips of the assignment model years joined to each link. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_network/collection.json) |
| [`faf5_zones`](faf5_zones/README.md) | multipolygon, polygon | 132 | The domestic zones of the Freight Analysis Framework, version 5: the origin and destination areas of its freight flows, as polygons with a county crosswalk. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/collection.json) |
| [`usace_ports`](usace_ports/README.md) | point | 150 | US ports of the USACE Principal Ports dataset in BTS NTAD, ranked by total tonnage, with domestic, foreign, import and export tonnage in short tons. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/transport/usace_ports/collection.json) |
<!-- generated:collections-table:end -->

See this sub-catalog's [AGENTS.md](AGENTS.md) for its agent guide, and
the [catalog AGENTS.md](../AGENTS.md) for catalog-wide conventions.
