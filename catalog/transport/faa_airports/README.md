# FAA airports

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/collection.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)

US airports with FAA Calendar Year 2025 passenger boarding (enplanement)
and all-cargo landed-weight statistics, from the FAA
[Passenger Boarding and All-Cargo Data](https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats/passenger) workbooks. Point
locations come from the BTS [NTAD Aviation Facilities](https://geodata.bts.gov/datasets/usdot::aviation-facilities)
layer, joined on the FAA Location Identifier. The table holds
**1,677 airports**. **155** have
all-cargo statistics. FAA states that the database behind these workbooks
"supports the FAA's airport categories for use in apportionment formula
calculations under the Airport Improvement Program (AIP) and Infrastructure
Investment and Jobs Act programs." Read [AGENTS.md](AGENTS.md) for the
`locid` join key, the code lists, the source of each year and tested
queries.

## What a row is

One row for each airport with a row in the CY2025 all-enplanements
workbook or the CY2025 all-cargo workbook.

| `service_level` | `hub_class` | Airports |
|---|---|---:|
| P | L | 30 |
| P | M | 35 |
| P | S | 79 |
| P | N | 258 |
| CS | NULL | 114 |
| GA | NULL | 1,161 |

FAA defines the service levels as "P = Primary, CS = Commercial Service,
GA = General Aviation" and the hub classes as "L = Large, M = Medium,
S = Small, N = Nonhub Primary, and None = All airports but Primary". This
table stores NULL where the workbook has no hub class.
0 row(s) have a hub class and a service level
that is not P.
<!-- claim-check: faa-hub-class-only-for-primary
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/faa_airports.parquet') WHERE hub_class IS NOT NULL AND (service_level IS NULL OR service_level != 'P') HAVING n != 0;
-->

**1** row(s) have a NULL `enplanements`, because
the airport has no row in the CY2025 all-enplanements workbook.
<!-- claim-check: faa-no-enplanement-count
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/faa_airports.parquet') WHERE enplanements IS NULL HAVING n != 1;
-->

## Coverage

**0** airport(s) have no NTAD record. Such a row has a NULL
geometry and is not in the PMTiles. The extent of the points is
[-176.6425, -14.3317, 166.6367, 71.2849] (longitude,
latitude). The `state` column holds 56 distinct
codes, which include AK, HI, PR, VI, GU, AS, MP.
<!-- claim-check: faa-no-coords-count
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/faa_airports.parquet') WHERE geometry IS NULL HAVING n != 0;
-->

## Quick Start

```sql
INSTALL spatial; LOAD spatial;
SELECT locid, airport_name, state, hub_class, enplanements, cargo_landed_weight_lbs
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/faa_airports.parquet')
ORDER BY enplanements DESC NULLS LAST
LIMIT 10;
```

## Statistics by year

`faa_airports_by_year.parquet` holds 9,205 rows, one
for each airport and calendar year.

```sql
SELECT year, count(*) AS airports, sum(enplanements) AS total_enplanements
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/faa_airports_by_year.parquet')
GROUP BY year
ORDER BY year;
```

| Column | Type | Description |
|---|---|---|
| `locid` | string | FAA Location Identifier. Join key to the point table. |
| `year` | int32 | Calendar year. |
| `region_code` | string | FAA workbook `RO` column, from the workbook that supplies the row. |
| `state` | string | FAA workbook `ST` column, from the workbook that supplies the row. |
| `city` | string | City, from the workbook that supplies the row. |
| `airport_name` | string | Airport name, from the workbook that supplies the row. |
| `service_level` | string | FAA workbook `S/L` column (P, CS or GA), from the workbook that supplies the row. AGENTS.md shows which workbook supplies each year. |
| `hub_class` | string | FAA workbook `Hub` column (L, M, S or N), from the workbook that supplies the row. NULL where the workbook writes `None` or `-`. |
| `enplanements` | int64 | Passenger boardings in that year. NULL where the airport has no value in the all-enplanements workbook that supplies the row. |
| `cargo_landed_weight_lbs` | int64 | Landed weight of all-cargo aircraft in pounds in that year. NULL where the airport has no value in the all-cargo workbook that supplies the row. |

The **2020** rows do not come from a CY2020 workbook. They come from the prior-year columns of the CY2021 workbooks. A workbook has one `S/L` column and one `Hub` column, so the 2020 rows have the CY2021 `service_level` and `hub_class`: 1,326 of the 1,326 rows for 2020 have the same two values as the 2021 row of the same airport. 47 of the 2020 rows have service level P and 10,000 or fewer enplanements in 2020. 232 of the 2020 rows have `enplanements` = 0. Use the 2020 enplanement and landed-weight values. Do not use the 2020 classes as CY2020 classes. FAA links workbooks for earlier years on its [previous years page](https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats/passenger/previous_years). This release does not read them.
<!-- claim-check: faa-2020-classes-equal-2021
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/faa_airports_by_year.parquet') d WHERE d.year = 2020 AND NOT EXISTS (SELECT 1 FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/faa_airports_by_year.parquet') w WHERE w.year = 2021 AND w.locid = d.locid AND w.service_level IS NOT DISTINCT FROM d.service_level AND w.hub_class IS NOT DISTINCT FROM d.hub_class) HAVING n != 0;
-->
<!-- claim-check: faa-2020-primary-small
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/faa_airports_by_year.parquet') WHERE year = 2020 AND service_level = 'P' AND enplanements <= 10000 HAVING n != 47;
-->
<!-- claim-check: faa-2020-zero-enplanements
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/faa_airports_by_year.parquet') WHERE year = 2020 AND enplanements = 0 HAVING n != 232;
-->

## Suggested uses

- FAA states that the database behind this data "supports the FAA's airport categories for use in apportionment formula calculations under the Airport Improvement Program (AIP) and Infrastructure Investment and Jobs Act programs" ([source](https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats/passenger)). See the FAA page [Airport Improvement Program (AIP) Grant / Apportionment Data](https://www.faa.gov/airports/aip/grantapportion_data/).

Other uses: rank airports by enplanements or by landed weight, compare an
airport with an earlier year in the by-year table, or join
`county_geoid` to the `geoid` column of
[qcew_county](../../economy/qcew_county/README.md).

## Limitations

Enplanements are passenger boardings. They are not the sum of the
passengers who board and the passengers who leave an aircraft. Cargo
values are the landed weight of all-cargo aircraft in pounds. They are not
cargo tonnage. This table holds only the airports in the FAA workbooks. It
is not a list of all US airports. [AGENTS.md](AGENTS.md) lists the
columns that hold an empty string where the source has no value.

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`faa_airports.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/faa_airports.parquet) | 0.2 MB |
| PMTiles | [`faa_airports.pmtiles`](https://data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/faa_airports.pmtiles) | 0.5 MB |
| Parquet | [`faa_airports_by_year.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/faa_airports_by_year.parquet) | 0.1 MB |

Row count: 1,677 (`table:row_count` in
[collection.json](collection.json)).

## Schema

| Column | Type | Description |
|---|---|---|
| `locid` | string | FAA Location Identifier, from the workbook `Locid` column. Unique in this table. Join key to the by-year table and to NTAD `ARPT_ID`. |
| `icao_id` | string | ICAO identifier, from NTAD `ICAO_ID`. Empty string, not NULL, in 227 row(s). |
| `airport_name` | string | Airport name, from the FAA workbook. |
| `city` | string | City, from the FAA workbook. |
| `state` | string | FAA workbook `ST` column. FAA defines it as "Abbreviation for U.S. State or Territory". |
| `county_name` | string | County name, from NTAD `COUNTY_NAME`. It is a name, not a FIPS code. Use `county_geoid` for a join to Census geography. |
| `region_code` | string | FAA workbook `RO` column ("FAA Regional Office"). Values in this release: AL, CE, EA, GL, NE, NM, SO, SW, WP. |
| `service_level` | string | FAA workbook `S/L` column. FAA defines the codes as "P = Primary, CS = Commercial Service, GA = General Aviation". Values in this release: GA, P, CS. |
| `hub_class` | string | FAA workbook `Hub` column. FAA defines the codes as "L = Large, M = Medium, S = Small, N = Nonhub Primary, and None = All airports but Primary". The workbooks write `None` or `-` for an airport with no hub class. This catalog stores NULL for these two values. |
| `enplanements` | int64 | Passenger boardings in calendar year 2025, from the all-enplanements workbook. NULL where the airport has no row in that workbook (1 row(s)). A missing value is not stored as 0. 1 row(s) hold a 0 that the workbook reports. |
| `enplanements_prior_year` | int64 | Enplanements in calendar year 2024, from the 2024 rows of the by-year table. NULL in 224 row(s). |
| `enplanements_pct_change` | float64 | Derived. (enplanements - enplanements_prior_year) / enplanements_prior_year. The value is a fraction: 0.05 is 5 percent growth. NULL where one of the two values is NULL or the prior-year value is 0 (225 row(s)). |
| `cargo_landed_weight_lbs` | int64 | Landed weight of all-cargo aircraft in pounds in calendar year 2025, from the all-cargo workbook. NULL where the airport has no row in that workbook. 2 row(s) hold a 0 that the workbook reports. |
| `cargo_landed_weight_prior_lbs` | int64 | Landed weight in calendar year 2024, from the 2024 rows of the by-year table. |
| `cargo_pct_change` | float64 | Derived. The same method as `enplanements_pct_change`, for landed weight. The value is a fraction. |
| `is_cargo_airport` | bool | Derived. True where the airport has a row in the calendar year 2025 all-cargo workbook. |
| `site_type_code` | string | NTAD `SITE_TYPE_CODE` ("Landing Facility Type"). Values in this release: A = Airport Facility; C = Facility for sea plane operations; H = Facility for helicopter operations. |
| `ownership_type_code` | string | NTAD `OWNERSHIP_TYPE_CODE` ("Owner type"). Values in this release: PU = Publicly owned; PR = Privately owned; MA = Air Force owned; MN = Navy owned; MR = Army owned; CG = Coast Guard owned. |
| `facility_use_code` | string | NTAD `FACILITY_USE_CODE` ("Facility use code"). Values in this release: PU = Open to the public; PR = Private. |
| `elevation_ft` | float64 | Airport elevation in feet above mean sea level, from NTAD `ELEV`. |
| `far_139_type_code` | string | NTAD `FAR_139_TYPE_CODE` ("Airport ARFF Certification Type Code"). The NTAD data dictionary states: "Format is the class code ('I', 'II', 'III', or 'IV') followed by a one character code A, B, C, D, E, or L." and "Blank indicates the Facility is not certificated." Example value: `I B`. Empty string, not NULL, in 1,170 row(s). |
| `far_139_carrier_ser_code` | string | NTAD `FAR_139_CARRIER_SER_CODE` ("Airport ARFF Certification Carrier Service Code"). Values in this release: S = Airports receiving scheduled Air Carrier Service from carriers certified by the Civil Aeronautics Board.; U = Airports not receiving scheduled service. Empty string, not NULL, in 1,170 row(s). |
| `activation_date` | string | NTAD `ACTIVATION_DATE`, text in YYYY/MM form. Empty string, not NULL, in 195 row(s). |
| `arpt_status` | string | NTAD `ARPT_STATUS` ("Airport status code"). Values in this release: O = Operational. |
| `nasr_eff_date` | string | NTAD `EFF_DATE`, text in YYYY/MM/DD form. Values in this release: 2026/11/26. |
| `county_geoid` | string | Derived. Census county GEOID from a point-in-polygon join to US Census TIGER/Line counties. NULL where the point is in no county polygon (2 row(s): `4Z7`, `AWK`). |
| `state_geoid` | string | Derived. The first two characters of `county_geoid`. |
| `geometry` | geometry | Derived. Point (WKB, OGC:CRS84) from the point geometry of the NTAD feature service. NULL where the airport has no NTAD record (0 row(s)). |
| `bbox` | struct | Derived. GeoParquet 1.1 bounding-box covering column (xmin, ymin, xmax, ymax). For a point, it repeats the coordinates. |

Generated from `table:columns` in [collection.json](collection.json); see
the [agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Passengers (default) | Circle size shows enplanements. Color shows hub class. Airports with no hub class are grey. |
| Cargo | Only airports with all-cargo statistics. Circle size shows landed weight in pounds. The three largest are Ted Stevens Anchorage International, Louisville Muhammad Ali International and Frederick W Smith International/Memphis. |
| Growth vs prior year | Diverging ramp of `enplanements_pct_change` with the break at 0: red for a decrease, blue for an increase. |
| Passenger vs cargo mix | Only airports with all-cargo statistics. Color shows landed weight divided by enplanements. |
| Small and nonhub airports | Small-hub airports, nonhub airports and airports with no hub class are in color. Large and medium hubs are grey. |

## Source and license

Producer: [Federal Aviation Administration](https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats/passenger), [Bureau of Transportation Statistics](https://geodata.bts.gov/datasets/usdot::aviation-facilities).
Original source: [FAA Passenger Boarding (Enplanement) and All-Cargo Data for U.S. Airports](https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats/passenger).
- [FAA Airport Categories](https://www.faa.gov/airports/planning_capacity/categories)
- [FAA Collection and Use of Passenger and All-Cargo Data](https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats/passenger/collection)
- [FAA Passenger Boarding and All-Cargo Data, previous years](https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats/passenger/previous_years)
- [BTS NTAD Aviation Facilities (location source)](https://geodata.bts.gov/datasets/usdot::aviation-facilities)
- [NTAD Aviation Facilities data dictionary](https://doi.org/10.21949/1529011)
- [FAA 28-Day NASR Subscription](https://www.faa.gov/air_traffic/flight_info/aeronav/aero_data/NASR_Subscription/)

License: [Public domain (US government work)](https://www.law.cornell.edu/uscode/text/17/105). [17 U.S.C. 105](https://www.law.cornell.edu/uscode/text/17/105) states "Copyright protection under this title is not available for any work of the United States Government". The [NTAD Aviation Facilities service](https://services.arcgis.com/xOi1kZaI0eWDREZv/ArcGIS/rest/services/NTAD_Aviation_Facilities/FeatureServer/0), the source of the locations, states "This NTAD dataset is a work of the United States government as defined in 17 U.S.C. § 101 and as such are not protected by any U.S. copyrights. This work is available for unrestricted public use." The STAC `license` field is `other`, and the license link goes to the statute.

Attribution: *Federal Aviation Administration, Passenger Boarding and All-Cargo Data; BTS National Transportation Atlas Database, Aviation Facilities*

Cite as: *Federal Aviation Administration, Passenger Boarding (Enplanement) and All-Cargo Data for U.S. Airports. https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats/passenger Locations: Bureau of Transportation Statistics, National Transportation Atlas Database, Aviation Facilities. https://geodata.bts.gov/datasets/usdot::aviation-facilities*

Changes from the source: the workbooks write `None` or `-` in the Hub column for an airport with no hub class, and this catalog stores NULL for the two values. Column names are in snake_case. The FAA workbooks have no coordinates, so the point geometry comes from the BTS NTAD Aviation Facilities layer. Columns marked *Derived.* are computed by this catalog. All other values are as published.
The producer does not endorse this mirror.
