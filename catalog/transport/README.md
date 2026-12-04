# Transport

Part of the [US Federal Data catalog](../README.md).

Gathers four federal transportation data programs under one theme. The [FAA's National Airspace System Resources (NASR) subscription](https://www.faa.gov/air_traffic/flight_info/aeronav/aero_data/NASR_Subscription/) publishes every airport, heliport and seaplane base in the National Airspace System on a 28-day cycle, and the FAA's [passenger boarding statistics](https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats) rank commercial airports by enplanements. The [US Army Corps of Engineers Navigation Data Center](https://www.navigationdatacenter.us/) publishes the public port and waterway facility inventory. The [Freight Analysis Framework version 5 (FAF5)](https://faf.ornl.gov/faf5/), built by Oak Ridge National Laboratory for the Bureau of Transportation Statistics' [National Transportation Atlas Database (NTAD)](https://geodata.bts.gov/), models freight flows between zones over the highway, rail, water, air and pipeline network; it is a modeled estimate, not an observed shipment count. Planned collections: `faa_airports`, `usace_ports`, and `faf5_zones` / `faf5_flows` / `faf5_network`. None is built yet.

## Collections

<!-- generated:collections-table:start -->
| [`faa_airports`](faa_airports/README.md) | point | 1,677 | US airports with FAA calendar-year enplanement and all-cargo landed-weight statistics, hub classification, joined to BTS NTAD locations. |
| [`usace_ports`](usace_ports/README.md) | point | 150 | The 150 largest US ports, ranked by total tonnage, with domestic, foreign, import and export tons from USACE's Waterborne Commerce Statistics Center. |
<!-- generated:collections-table:end -->

### Planned

| Collection | Source | Geometry | Status |
|---|---|---|---|
| `faa_airports` | FAA NASR | point | planned |
| `usace_ports` | USACE Navigation Data Center | point | planned |
| `faf5_zones` | FAF5 (BTS/ORNL) | polygon | planned |
| `faf5_flows` | FAF5 (BTS/ORNL) | table (year-partitioned) | planned |
| `faf5_network` | FAF5 (BTS/ORNL) | line | planned |

No collection in this sub-catalog is published yet. See the [catalog
AGENTS.md](../AGENTS.md) for the conventions collections here will follow,
and the [repository](https://github.com/portolan-mirrors/us-federal-data)
for build status.
