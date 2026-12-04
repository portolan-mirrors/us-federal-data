# Transport

Part of the [US Federal Data catalog](../README.md).

<!-- generated:nav:start -->
[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/transport/catalog.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)
<!-- generated:nav:end -->

Gathers four federal transportation data programs under one theme. The [FAA's National Airspace System Resources (NASR) subscription](https://www.faa.gov/air_traffic/flight_info/aeronav/aero_data/NASR_Subscription/) publishes every airport, heliport and seaplane base in the National Airspace System on a 28-day cycle, and the FAA's [passenger boarding statistics](https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats) rank commercial airports by enplanements. The [US Army Corps of Engineers Navigation Data Center](https://www.navigationdatacenter.us/) publishes the public port and waterway facility inventory. The [Freight Analysis Framework version 5 (FAF5)](https://faf.ornl.gov/faf5/), built by Oak Ridge National Laboratory for the Bureau of Transportation Statistics' [National Transportation Atlas Database (NTAD)](https://geodata.bts.gov/), models freight flows between zones over the highway, rail, water, air and pipeline network; it is a modeled estimate, not an observed shipment count.

## Collections

<!-- generated:collections-table:start -->
| Collection | Geometry | Rows | Description | Browser |
|---|---|---:|---|---|
| [`faa_airports`](faa_airports/README.md) | point | 1,677 | US airports with FAA calendar-year enplanement and all-cargo landed-weight statistics, hub classification, joined to BTS NTAD locations. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/collection.json) |
| [`faf5_flows`](faf5_flows/README.md) | none (linestring in a joined copy) | 34,728,018 | Zone-to-zone freight flows by commodity and mode, FAF5's base year 2017 through annual estimates to 2024 and decadal forecasts to 2050: tons, value and ton-miles, modeled, not observed. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_flows/collection.json) |
| [`faf5_network`](faf5_network/README.md) | linestring, multilinestring | 487,394 | The FAF5 highway network, with FHWA's own truck-tonnage assignment for 2017, 2022 and 2050 joined on. Measured on this release's 2022 tonnage, summed by signed route and excluding centroid connectors: I-80, I-10 and I-40 are the heaviest corridors. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_network/collection.json) |
| [`faf5_zones`](faf5_zones/README.md) | multipolygon, polygon | 132 | The 132 domestic zones FAF5's origin-destination freight flows are keyed to: metro CFS areas and state remainders, carried over unchanged from the 2017 Commodity Flow Survey geography. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/collection.json) |
| [`usace_ports`](usace_ports/README.md) | point | 150 | The 150 largest US ports, ranked by total tonnage, with domestic, foreign, import and export tons from USACE's Waterborne Commerce Statistics Center. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/transport/usace_ports/collection.json) |
<!-- generated:collections-table:end -->

See the [catalog AGENTS.md](../AGENTS.md) for the conventions every
collection here follows, and the
[repository](https://github.com/portolan-mirrors/us-federal-data) for
build status.
