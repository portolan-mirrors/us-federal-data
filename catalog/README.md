# US Federal Data

<!-- generated:nav:start -->
[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/catalog.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)
<!-- generated:nav:end -->

Cloud-native mirrors of statistical and geospatial datasets published by US
federal agencies, organized into eight themed sub-catalogs and keyed to
Census GEOIDs so collections join to each other and to Census statistics.
Every collection is converted to [GeoParquet](https://geoparquet.org/) and,
where it has geometry worth a map, [PMTiles](https://docs.protomaps.com/pmtiles/),
with documentation and at least five named map styles. See
[AGENTS.md](AGENTS.md) for how an automated client should read this
catalog, including the join keys and the suppression convention below.

## Sub-catalogs

| Sub-catalog | Agencies | Collections |
|---|---|---|
| [Economy](economy/README.md) | Bureau of Labor Statistics, Bureau of Economic Analysis | `qcew_county`, `bea_regional_accounts` |
| [Energy and minerals](energy/README.md) | Energy Information Administration, Mine Safety and Health Administration | `eia860m_generators`, `msha_mines` |
| [Health](health/README.md) | Centers for Disease Control and Prevention | `places_county`, `places_tract`, `places_place`, `places_zcta` |
| [Hazards](hazards/README.md) | Federal Emergency Management Agency | `fema_disaster_declarations` |
| [Education](education/README.md) | National Center for Education Statistics | `ipeds_institutions` |
| [Public lands](public-lands/README.md) | National Park Service | `nps_parks` |
| [Transport](transport/README.md) | FAA, US Army Corps of Engineers, Bureau of Transportation Statistics / ORNL | `faa_airports`, `usace_ports`, `faf5_zones`, `faf5_flows`, `faf5_network` |
| [Defense](defense/README.md) | Department of Defense (DISDI) | `mirta_installations`, `mirta_ranges` |

All 18 collections are built. `energy/eia860m_generators` came first
(Phase 1 of the build plan). `economy/qcew_county` and
`economy/bea_regional_accounts` followed in Phase 2, which also added the
shared TIGER GEOID join every later collection uses. Phase 3 added the
remaining 15 collections across the other six themes. The build plan
tracks status at [portolan-sdi/portolan-data#91](https://github.com/portolan-sdi/portolan-data/issues/91).

## Built collections

Geometry and row count are measured from each collection's own
published data and `collection.json`, never hand-typed:

<!-- generated:collections-table:start -->
| Collection | Geometry | Rows | Description | Browser |
|---|---|---:|---|---|
| [`defense/mirta_installations`](defense/mirta_installations/README.md) | point | 737 | Point locations of DoD installations, ranges and training areas, by service component, operational status and joint-base flag. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_installations/collection.json) |
| [`defense/mirta_ranges`](defense/mirta_ranges/README.md) | multipolygon, polygon | 825 | Boundary polygons of DoD installations, ranges and training areas, by service component, operational status and joint-base flag. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_ranges/collection.json) |
| [`economy/bea_regional_accounts`](economy/bea_regional_accounts/README.md) | none (multipolygon in a joined copy) | 13,831,898 | County, state and region GDP and personal income from BEA's regional accounts, reshaped from five wide bulk tables into one long table. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/collection.json) |
| [`economy/qcew_county`](economy/qcew_county/README.md) | none (multipolygon in a joined copy) | 1,281,324 | County establishments, employment and wages by NAICS sector and ownership, from BLS's quarterly census covering more than 95 percent of US jobs. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/collection.json) |
| [`education/ipeds_institutions`](education/ipeds_institutions/README.md) | point | 6,072 | Every institution in the IPEDS universe (not only Title IV participants), located and sized from IPEDS's own directory, enrollment, completions and graduation-rate files. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/education/ipeds_institutions/collection.json) |
| [`energy/eia860m_generators`](energy/eia860m_generators/README.md) | point | 40,194 | Every US electric generator at a plant of 1 MW or greater combined nameplate capacity, from EIA's monthly preliminary inventory. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/energy/eia860m_generators/collection.json) |
| [`energy/msha_mines`](energy/msha_mines/README.md) | point | 92,144 | Every mine the Mine Safety and Health Administration regulates, active and historical, with employment, production, accident and violation counts rolled up per mine. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/energy/msha_mines/collection.json) |
| [`hazards/fema_disaster_declarations`](hazards/fema_disaster_declarations/README.md) | none (multipolygon in a joined copy) | 70,699 | Every federally declared disaster since 1953, plus a derived county rollup keyed on GEOID, with and without the 2020 biological (COVID-19) declarations that hit every county at once. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/collection.json) |
| [`health/places_county`](health/places_county/README.md) | none (multipolygon in a joined copy) | 3,143 | Forty modeled chronic-disease, risk-behavior and health-outcome measures for every US county, joined to TIGER county geometry. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/health/places_county/collection.json) |
| [`health/places_place`](health/places_place/README.md) | none (point in a joined copy) | 29,923 | Forty modeled chronic-disease and health-outcome measures for every US incorporated and census-designated place, joined to TIGER place geometry. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/health/places_place/collection.json) |
| [`health/places_tract`](health/places_tract/README.md) | none (point in a joined copy) | 83,522 | Forty modeled chronic-disease and health-outcome measures for every US census tract, the finest geography PLACES publishes. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/health/places_tract/collection.json) |
| [`health/places_zcta`](health/places_zcta/README.md) | none (point in a joined copy) | 32,520 | Forty modeled chronic-disease and health-outcome measures for every US ZIP Code Tabulation Area. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/health/places_zcta/collection.json) |
| [`public-lands/nps_parks`](public-lands/nps_parks/README.md) | multipolygon, polygon | 437 | Every National Park Service unit's legislated boundary, paired with its monthly recreation-visit history back to 1979. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/public-lands/nps_parks/collection.json) |
| [`transport/faa_airports`](transport/faa_airports/README.md) | point | 1,677 | US airports with FAA calendar-year enplanement and all-cargo landed-weight statistics, hub classification, joined to BTS NTAD locations. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/collection.json) |
| [`transport/faf5_flows`](transport/faf5_flows/README.md) | none (linestring in a joined copy) | 34,728,018 | Zone-to-zone freight flows by commodity and mode, FAF5's base year 2017 through annual estimates to 2024 and decadal forecasts to 2050: tons, value and ton-miles, modeled, not observed. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_flows/collection.json) |
| [`transport/faf5_network`](transport/faf5_network/README.md) | linestring, multilinestring | 487,394 | The FAF5 highway network, with FHWA's own truck-tonnage assignment for 2017, 2022 and 2050 joined on. Measured on this release's 2022 tonnage, summed by signed route and excluding centroid connectors: I-80, I-10 and I-40 are the heaviest corridors. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_network/collection.json) |
| [`transport/faf5_zones`](transport/faf5_zones/README.md) | multipolygon, polygon | 132 | The 132 domestic zones FAF5's origin-destination freight flows are keyed to: metro CFS areas and state remainders, carried over unchanged from the 2017 Commodity Flow Survey geography. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/collection.json) |
| [`transport/usace_ports`](transport/usace_ports/README.md) | point | 150 | The 150 largest US ports, ranked by total tonnage, with domestic, foreign, import and export tons from USACE's Waterborne Commerce Statistics Center. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/transport/usace_ports/collection.json) |
<!-- generated:collections-table:end -->

## Where the data comes from

Every collection in this catalog is a republished mirror of data a US
federal agency already publishes openly. This catalog does not collect,
survey or measure anything itself; it converts formats, builds geometry
where a source ships coordinates or codes instead, and joins to Census
boundaries. The agencies, in the order their sub-catalogs appear above:

- [Bureau of Labor Statistics](https://www.bls.gov/cew/downloadable-data-files.htm) — QCEW
- [Bureau of Economic Analysis](https://apps.bea.gov/regional/downloadzip.htm) — regional accounts
- [Energy Information Administration](https://www.eia.gov/electricity/data/eia860m/) — EIA-860M
- [Mine Safety and Health Administration](https://www.msha.gov/data-and-reports/mine-data-retrieval-system) — mine data retrieval system
- [Centers for Disease Control and Prevention](https://www.cdc.gov/places/index.html) — PLACES
- [Federal Emergency Management Agency](https://www.fema.gov/about/openfema/data-sets) — OpenFEMA
- [National Center for Education Statistics](https://nces.ed.gov/ipeds/use-the-data) — IPEDS
- [National Park Service](https://irma.nps.gov/DataStore/) — IRMA data store
- [Federal Aviation Administration](https://www.faa.gov/air_traffic/flight_info/aeronav/aero_data/NASR_Subscription/) — NASR, and [passenger boarding statistics](https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats)
- [US Army Corps of Engineers](https://www.navigationdatacenter.us/) — Navigation Data Center
- [Bureau of Transportation Statistics](https://geodata.bts.gov/) and [Oak Ridge National Laboratory](https://faf.ornl.gov/faf5/) — Freight Analysis Framework 5
- [Department of Defense, DISDI program](https://www.acq.osd.mil/eie/imr/rpid/disdi/index.html) — MIRTA

None of these agencies endorses this mirror. Each collection, once built,
carries a `rel:via` link to its own source page and states its license and
attribution in its `collection.json` and README.

## Conventions

These apply once collections start landing; see
[AGENTS.md](AGENTS.md) for the full, sourced version.

- **GEOID joins.** A collection reporting county, tract, place, ZCTA or CBSA
  data carries the matching Census GEOID column (`geoid`, `county_geoid`,
  `cbsa_geoid`), so it joins directly to
  [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json)
  boundaries and to
  [us-census-catalog](https://data.source.coop/portolan-mirrors/us-census-catalog/catalog.json)
  statistics. All three catalogs pin the same TIGER/Line vintage
  (`tools/sources.yaml` in this repository), so a join never silently
  crosses a boundary-vintage line.
- **NULL means withheld, never 0.** A source that suppresses a value below
  a disclosure threshold gets NULL in this catalog, plus a sibling
  `<column>_suppressed` column giving the reason. A literal 0 in a
  suppression-eligible column is always a real measured zero.
- **PMTiles everywhere there is geometry.** Every collection with geometry
  ships a PMTiles archive alongside its GeoParquet, built with
  [tylertoo](https://github.com/geoparquet-io/tylertoo), and at least five
  named MapLibre styles.
- **County/state joined copies.** A GEOID-keyed collection (QCEW, BEA,
  PLACES county, the FEMA county rollup) also ships a county- or
  state-level GeoParquet with TIGER geometry pre-joined, so a reader who
  only wants a map does not have to join it themselves. Finer geographies
  (tract, ZCTA, place) stay tables plus PMTiles, joined on request.

## Quick start

```sql
-- US electric generators from EIA-860M, by technology and status.
-- This URL goes live with this catalog's first publish to Source
-- Cooperative; until then it is the layout the collection will publish to.
INSTALL spatial; LOAD spatial;
SELECT status, technology, count(*) AS n, round(sum(nameplate_capacity_mw)) AS mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/eia860m_generators/eia860m_generators.parquet')
GROUP BY status, technology
ORDER BY mw DESC
LIMIT 10;
```

See [`energy/eia860m_generators`](energy/eia860m_generators/README.md) for
more queries, and its [AGENTS.md](energy/eia860m_generators/AGENTS.md) for
every recipe run against this release.

## For agents

Read [AGENTS.md](AGENTS.md) before querying this catalog or any collection
in it. Every claim there is quoted from a source or measured from the data.
