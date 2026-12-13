# US Federal Data

<!-- generated:nav:start -->
[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/catalog.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)
<!-- generated:nav:end -->

Cloud-native mirrors of statistical and geospatial datasets that US federal
agencies publish, organized into themed sub-catalogs. Each collection's
`collection.json` lists a Parquet or [GeoParquet](https://geoparquet.org/)
data asset, a [PMTiles](https://docs.protomaps.com/pmtiles/) archive and
named map styles. See [AGENTS.md](AGENTS.md) for the join keys, the
suppression columns and how to read a partitioned collection.

## Sub-catalogs

Producers are the `providers` that each collection's `collection.json`
names. Each source link is a `via` or `related` link from the same file.

| Sub-catalog | Producers | Source |
|---|---|---|
| [Economy](economy/README.md) | Bureau of Labor Statistics, Bureau of Economic Analysis | [QCEW](https://www.bls.gov/cew/), [BEA Regional Economic Accounts](https://apps.bea.gov/regional/downloadzip.htm) |
| [Energy and minerals](energy/README.md) | Energy Information Administration, Mine Safety and Health Administration | [EIA-860M](https://www.eia.gov/electricity/data/eia860m/), [MSHA open government data](https://arlweb.msha.gov/OpenGovernmentData/OGIMSHA.asp) |
| [Health](health/README.md) | Centers for Disease Control and Prevention | [PLACES](https://www.cdc.gov/places/index.html) |
| [Hazards](hazards/README.md) | Federal Emergency Management Agency | [OpenFEMA Disaster Declarations Summaries](https://www.fema.gov/openfema-data-page/disaster-declarations-summaries-v2) |
| [Education](education/README.md) | National Center for Education Statistics | [IPEDS](https://nces.ed.gov/ipeds/use-the-data), [Common Core of Data](https://nces.ed.gov/ccd/files.asp), [Private School Universe Survey](https://nces.ed.gov/surveys/pss/), [EDGE school district boundaries](https://nces.ed.gov/programs/edge/Geographic/DistrictBoundaries) |
| [Public lands](public-lands/README.md) | National Park Service | [IRMA Stats](https://irma.nps.gov/Stats/) |
| [Transport](transport/README.md) | Federal Aviation Administration, US Army Corps of Engineers, Bureau of Transportation Statistics, Oak Ridge National Laboratory, Federal Highway Administration | [FAA passenger boarding and all-cargo data](https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats/passenger), [NTAD Principal Ports](https://doi.org/10.21949/1522248), [FAF5](https://faf.ornl.gov/faf5/) |
| [Defense](defense/README.md) | Department of Defense, DISDI Program | [MIRTA](https://www.acq.osd.mil/eie/imr/rpid/disdi/index.html) |

This catalog does not collect or survey anything. The builders in the
[source repository](https://github.com/portolan-mirrors/us-federal-data)
convert formats, build geometry from source coordinates and join to Census
boundaries. No agency named here endorses this mirror. Each collection
gives its license in `collection.json` and its attribution in its README.
The catalog was proposed in
[portolan-sdi/portolan-data#91](https://github.com/portolan-sdi/portolan-data/issues/91).

## Collections

`tools/lib/stac.py` in the source repository generates this table from the
catalog tree. It measures the geometry type from each data file, reads the
row count from `collection.json` and takes the description from the
collection's tagline.

<!-- generated:collections-table:start -->
| Collection | Geometry | Rows | Description | Browser |
|---|---|---:|---|---|
| [`defense/mirta_installations`](defense/mirta_installations/README.md) | point | 737 | Point locations of DoD installations, ranges and training areas, by service component, operational status and joint-base flag. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_installations/collection.json) |
| [`defense/mirta_ranges`](defense/mirta_ranges/README.md) | multipolygon, polygon | 825 | Boundary polygons of DoD installations, ranges and training areas, by service component, operational status and joint-base flag. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_ranges/collection.json) |
| [`economy/bea_regional_accounts`](economy/bea_regional_accounts/README.md) | none (multipolygon in a joined copy) | 13,831,898 | County, state and region GDP and personal income from BEA's regional accounts, reshaped from wide bulk tables into one long table. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/collection.json) |
| [`economy/qcew_county`](economy/qcew_county/README.md) | none (multipolygon in a joined copy) | 1,281,324 | County establishments, employment and wages by NAICS sector and ownership, from the annual averages of the BLS Quarterly Census of Employment and Wages. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/collection.json) |
| [`education/ipeds_institutions`](education/ipeds_institutions/README.md) | point | 6,072 | Postsecondary institutions in the IPEDS directory file, as points with sector, 12-month enrollment, completions and a graduation rate. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/education/ipeds_institutions/collection.json) |
| [`education/private_schools`](education/private_schools/README.md) | point | 22,510 | Private schools in the NCES Private School Universe Survey public-use file, as points with affiliation, typology, level, grade range and enrollment. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/education/private_schools/collection.json) |
| [`education/public_schools`](education/public_schools/README.md) | point | 101,110 | Public elementary and secondary schools in the current NCES Common Core of Data collection, as points with grade span, level, locale and enrollment. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/education/public_schools/collection.json) |
| [`education/school_districts`](education/school_districts/README.md) | multipolygon, polygon | 13,368 | Public school district boundaries from NCES EDGE, with the Common Core of Data directory, enrollment and staff columns joined on the agency id. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/education/school_districts/collection.json) |
| [`energy/eia860m_generators`](energy/eia860m_generators/README.md) | point | 40,194 | Generating units at US electric power plants with 1 megawatt or greater of combined nameplate capacity, from EIA's Preliminary Monthly Electric Generator Inventory. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/energy/eia860m_generators/collection.json) |
| [`energy/msha_mines`](energy/msha_mines/README.md) | point | 92,144 | Coal and metal/non-metal mines from the Mine Safety and Health Administration's Mines data set, with employment, production, accident and violation figures rolled up per mine. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/energy/msha_mines/collection.json) |
| [`hazards/fema_disaster_declarations`](hazards/fema_disaster_declarations/README.md) | none (multipolygon in a joined copy) | 70,699 | Federal disaster, emergency and fire-management declarations from FEMA's OpenFEMA Disaster Declarations Summaries, plus a derived county rollup keyed on GEOID that counts declarations with and without the Biological incident type. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/collection.json) |
| [`health/places_county`](health/places_county/README.md) | none (multipolygon in a joined copy) | 3,143 | Forty modeled chronic-disease, risk-behavior and health-outcome measures by county or county equivalent, with a copy joined to TIGER county geometry. Some measures have no estimate in some states. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/health/places_county/collection.json) |
| [`health/places_place`](health/places_place/README.md) | none (point in a joined copy) | 29,923 | Forty modeled chronic-disease and health-outcome measures by incorporated or census-designated place, with a point copy for maps. Some measures have no estimate in some states. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/health/places_place/collection.json) |
| [`health/places_tract`](health/places_tract/README.md) | none (point in a joined copy) | 83,522 | Forty modeled chronic-disease and health-outcome measures by census tract, with the county GEOID of each tract. Some measures have no estimate in some states. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/health/places_tract/collection.json) |
| [`health/places_zcta`](health/places_zcta/README.md) | none (point in a joined copy) | 32,520 | Forty modeled chronic-disease and health-outcome measures by ZIP Code Tabulation Area. The table has no state column, and some measures have no estimate on many rows. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/health/places_zcta/collection.json) |
| [`public-lands/nps_parks`](public-lands/nps_parks/README.md) | multipolygon, polygon | 437 | National Park Service unit boundaries from the Land Resources Division, with monthly recreation visits from NPS Visitor Use Statistics. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/public-lands/nps_parks/collection.json) |
| [`transport/faa_airports`](transport/faa_airports/README.md) | point | 1,677 | US airports with FAA calendar-year enplanement and all-cargo landed-weight statistics, hub classification, joined to BTS NTAD locations. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/collection.json) |
| [`transport/faf5_flows`](transport/faf5_flows/README.md) | none (linestring in a joined copy) | 34,728,018 | Freight flows between FAF5 zones by commodity and mode: estimated tons, value and ton-miles for the base year, the annual years and the forecast years. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_flows/collection.json) |
| [`transport/faf5_network`](transport/faf5_network/README.md) | linestring, multilinestring | 487,394 | The FAF5 highway network links, with the assigned truck tons and trips of the assignment model years joined to each link. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_network/collection.json) |
| [`transport/faf5_zones`](transport/faf5_zones/README.md) | multipolygon, polygon | 132 | The domestic zones of the Freight Analysis Framework, version 5: the origin and destination areas of its freight flows, as polygons with a county crosswalk. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/collection.json) |
| [`transport/usace_ports`](transport/usace_ports/README.md) | point | 150 | US ports of the USACE Principal Ports dataset in BTS NTAD, ranked by total tonnage, with domestic, foreign, import and export tonnage in short tons. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/transport/usace_ports/collection.json) |
<!-- generated:collections-table:end -->

## Conventions

[AGENTS.md](AGENTS.md) gives the detail for each of these.

- **GEOID joins.** A collection with a `geoid` or `county_geoid` column
  joins to
  [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json)
  boundaries and to
  [us-census-catalog](https://data.source.coop/portolan-mirrors/us-census-catalog/catalog.json)
  statistics.
- **NULL means withheld.** Where BLS or BEA withholds a value, the economy
  collections hold NULL and a separate column gives the reason. That
  column has a different name in each collection. The other collections
  have no such column.
- **PMTiles and styles.** Each `collection.json` lists a PMTiles archive,
  built with [tylertoo](https://github.com/geoparquet-io/tylertoo). It
  lists each map style as an asset with the `style` role, and one style
  also carries the `default` role.
- **Copies with geometry.** A collection whose main table has no geometry
  column lists extra data assets that carry geometry. The generated table
  above marks these collections with "in a joined copy".

## Quick start

```sql
-- US electric generators from EIA-860M, by technology and status.
SELECT status, technology, count(*) AS n, round(sum(nameplate_capacity_mw)) AS mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/eia860m_generators/eia860m_generators.parquet')
GROUP BY status, technology
ORDER BY mw DESC
LIMIT 10;
```

See [`energy/eia860m_generators`](energy/eia860m_generators/README.md) for
more queries. Read [AGENTS.md](AGENTS.md) before you query this catalog or
any collection in it.
