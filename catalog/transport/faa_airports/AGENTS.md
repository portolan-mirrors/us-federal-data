# Agent guide: FAA airports

GeoParquet 1.1 with WKB points in OGC:CRS84 (longitude, latitude) and a
`bbox` covering column. Statistics are for FAA Calendar Year 2025.

- Points: `https://data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/faa_airports.parquet`
- By year, no geometry: `https://data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/faa_airports_by_year.parquet`

## Keys

| Column | Use |
|---|---|
| `locid` | FAA Location Identifier. Joins the point table to the by-year table. Unique in the point table. |
| `county_geoid` | Census county GEOID. Joins to [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json) counties. |

1 (`locid`, `year`) pair(s) occur more than one time: `EWU` in 2022 (2 rows). The source workbook has these rows.
<!-- claim-check: faa-by-year-duplicate-keys
SELECT count(*) AS n FROM (SELECT locid, year FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/faa_airports_by_year.parquet') GROUP BY 1, 2 HAVING count(*) > 1) HAVING n != 1;
-->

## Code lists

`service_level` and `hub_class` come from the FAA workbooks. The FAA
[source page](https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats/passenger) defines them: "S/L = Service Level - These are
Airport Categories (P = Primary, CS = Commercial Service, GA = General
Aviation)." and "Hub = Hub Size and applies to Commercial Service Airport
Categories (L = Large, M = Medium, S = Small, N = Nonhub Primary, and
None = All airports but Primary) based on total CY enplanements."

The FAA [Airport Categories](https://www.faa.gov/airports/planning_capacity/categories) page gives the thresholds:

- Commercial Service: "Publicly owned airports with at least 2,500
  annual enplanements and scheduled air carrier service (§47102(7))."
- Primary: "Primary airports are a commercial service airport with more
  than 10,000 annual enplanements (§47102(16))."
- Large Hub: "Receives 1 percent or more of the annual U.S. commercial
  enplanements".
- Medium Hub: "Receives 0.25 to 1.0 percent of the annual U.S. commercial
  enplanements".
- Small Hub: "Receives 0.05 to 0.25 percent of the annual U.S. commercial
  enplanements".
- Nonhub: "Receives less than 0.05 percent but more than 10,000 of the
  annual U.S. commercial enplanements".

The other code columns come from NTAD. The definitions below are from the
[NTAD Aviation Facilities data dictionary](https://doi.org/10.21949/1529011). Each
table shows only the codes in this release.

`site_type_code` ("Landing Facility Type"):

| Code | NTAD data dictionary definition | Rows |
|---|---|---:|
| `A` | Airport Facility | 1,628 |
| `C` | Facility for sea plane operations | 45 |
| `H` | Facility for helicopter operations | 4 |

`ownership_type_code` ("Owner type"):

| Code | NTAD data dictionary definition | Rows |
|---|---|---:|
| `PU` | Publicly owned | 1,484 |
| `PR` | Privately owned | 106 |
| `MA` | Air Force owned | 54 |
| `MN` | Navy owned | 18 |
| `MR` | Army owned | 14 |
| `CG` | Coast Guard owned | 1 |

`facility_use_code` ("Facility use code"):

| Code | NTAD data dictionary definition | Rows |
|---|---|---:|
| `PU` | Open to the public | 1,566 |
| `PR` | Private | 111 |

`arpt_status` ("Airport status code"):

| Code | NTAD data dictionary definition | Rows |
|---|---|---:|
| `O` | Operational | 1,677 |

`far_139_carrier_ser_code` ("Airport ARFF Certification Carrier Service
Code"):

| Code | NTAD data dictionary definition | Rows |
|---|---|---:|
| (empty string) | | 1,170 |
| `S` | Airports receiving scheduled Air Carrier Service from carriers certified by the Civil Aeronautics Board. | 432 |
| `U` | Airports not receiving scheduled service. | 75 |

`far_139_type_code` ("Airport ARFF Certification Type Code"). The data
dictionary states: "Format is the class code ('I', 'II', 'III', or 'IV') followed by a one character code A, B, C, D, E, or L." and "Blank indicates the Facility is not certificated." The catalog
does not decode this column further.

| Value | Rows |
|---|---:|
| (empty string) | 1,170 |
| `I B` | 172 |
| `I A` | 101 |
| `I C` | 98 |
| `IV A` | 66 |
| `I E` | 27 |
| `I D` | 24 |
| `III A` | 9 |
| `II A` | 6 |
| `IV B` | 2 |
| `IV C` | 1 |
| `IV E` | 1 |

## Empty strings

These text columns hold an empty string, not NULL, where NTAD has no
value. Filter with `icao_id <> ''`, not with `IS NOT NULL`.

| Column | Rows with an empty string |
|---|---:|
| `icao_id` | 227 |
| `far_139_type_code` | 1,170 |
| `far_139_carrier_ser_code` | 1,170 |
| `activation_date` | 195 |
<!-- claim-check: faa-empty-string-icao-id
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/faa_airports.parquet') WHERE icao_id = '' HAVING n != 227;
-->
<!-- claim-check: faa-empty-string-far-139-type-code
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/faa_airports.parquet') WHERE far_139_type_code = '' HAVING n != 1170;
-->
<!-- claim-check: faa-empty-string-far-139-carrier-ser-code
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/faa_airports.parquet') WHERE far_139_carrier_ser_code = '' HAVING n != 1170;
-->
<!-- claim-check: faa-empty-string-activation-date
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/faa_airports.parquet') WHERE activation_date = '' HAVING n != 195;
-->

## Source of each year in the by-year table

| Year | Rows | Rows with enplanements | Rows with landed weight | Values from | `service_level` and `hub_class` from | FAA pages |
|---|---:|---:|---:|---|---|---|
| 2020 | 1,326 | 1,324 | 143 | CY2021 workbooks, prior-year columns | CY2021 workbooks (the CY2021 classes, not CY2020 classes) | [enplanements](https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats/passenger/cy21_all_enplanements), [cargo](https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats/passenger/cy21_cargo_airports) |
| 2021 | 1,326 | 1,324 | 143 | CY2021 workbooks, current-year columns | CY2021 workbooks | [enplanements](https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats/passenger/cy21_all_enplanements), [cargo](https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats/passenger/cy21_cargo_airports) |
| 2022 | 1,469 | 1,468 | 141 | CY2022 workbooks, current-year columns | CY2022 workbooks | [enplanements](https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats/passenger/cy22_all_enplanements), [cargo](https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats/passenger/cy22_cargo_airports) |
| 2023 | 1,708 | 1,707 | 151 | CY2023 workbooks, current-year columns | CY2023 workbooks | [enplanements](https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats/passenger/cy23_all_enplanements), [cargo](https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats/passenger/cy23_cargo_airports) |
| 2024 | 1,699 | 1,698 | 153 | CY2024 workbooks, current-year columns | CY2024 workbooks | [enplanements](https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats/passenger/cy24_all_enplanements), [cargo](https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats/passenger/cy24_cargo_airports) |
| 2025 | 1,677 | 1,676 | 155 | CY2025 workbooks, current-year columns | CY2025 workbooks | [page](https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats/passenger) |

- Where an airport has a row in the two workbooks of a year, the name,
  city, state, region, service level and hub class come from the
  all-enplanements workbook. The all-cargo workbook supplies a value only
  where the all-enplanements workbook has none. For 32 airport-year pair(s) in 2020-2025, the two workbooks give different hub classes (measured at build time from the workbooks).
- In the by-year table, 1 row(s) have a hub class and a service level that is not P: `BFM` in 2024 (CS, N). The builder takes the hub class from the all-cargo workbook where the all-enplanements workbook has none.
- The 2020 rows have the CY2021 classes. 1,326 of the 1,326 rows for 2020 have the same `service_level` and `hub_class` as the 2021 row of the same airport. 47 of the 2020 rows have service level P and 10,000 or fewer enplanements in 2020. 232 of the 2020 rows have `enplanements` = 0. The 2020 row set is the airport list of the CY2021 workbooks.
- FAA links workbooks for earlier years on its
  [previous years page](https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats/passenger/previous_years). This release does not read
  them.
<!-- claim-check: faa-by-year-hub-not-primary
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/faa_airports_by_year.parquet') WHERE hub_class IS NOT NULL AND (service_level IS NULL OR service_level != 'P') HAVING n != 1;
-->

## Quirks

- Enplanements are passenger boardings, not boardings plus
  deplanements. Cargo is the landed weight of all-cargo aircraft in
  pounds, not cargo tonnage.
- `enplanements` is NULL in 1 row(s) of the point
  table. Airports with all-cargo statistics and no enplanement row:
  Tucumcari Municipal (`TCC`).
- 2 airport(s) have
  `cargo_landed_weight_lbs` = 0: `BRO`, `TCC`.
  The all-cargo workbook reports this zero. It is not a missing value.
- `enplanements_pct_change` and `cargo_pct_change` are fractions, not
  percent values.
- FAA states the use of a year of data: "Passenger boarding and all-cargo
  data is collected for a full calendar year and is used in calculating
  airport categories and entitlements for the next full fiscal year (i.e.,
  Calendar Year 2025 data determines Fiscal Year 2027 category and
  funds)." ([source](https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats/passenger))
- `county_name` is the NTAD name. `county_geoid` comes from a
  point-in-polygon join to TIGER/Line 2026
  counties. Of 1,677 points,
  2 are in no county polygon
  (`4Z7`, `AWK`).
- 0 airport(s) have no NTAD record and a
  NULL geometry (none).
- Geometry is OGC:CRS84 in degrees. For a distance in metres, run
  `SET geometry_always_xy = true;` and then use `ST_Distance_Sphere`.
  DuckDB 2.0 stops with an error if the setting is absent.

## Recipes

Airports with the most enplanements:

```sql
SELECT airport_name, state, enplanements
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/faa_airports.parquet')
WHERE enplanements IS NOT NULL
ORDER BY enplanements DESC LIMIT 5;
```

Result:

| Airport | State | Enplanements |
|---|---|---:|
| Hartsfield/Jackson Atlanta International | GA | 51,459,786 |
| Dallas-Fort Worth International | TX | 41,297,009 |
| Chicago O'Hare International | IL | 40,680,735 |
| Denver International | CO | 39,976,695 |
| Los Angeles International | CA | 36,497,303 |

Airports with the most all-cargo landed weight:

```sql
SELECT airport_name, state, cargo_landed_weight_lbs
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/faa_airports.parquet')
WHERE is_cargo_airport
ORDER BY cargo_landed_weight_lbs DESC LIMIT 3;
```

Result:

| Airport | State | Landed weight (lbs) |
|---|---|---:|
| Ted Stevens Anchorage International | AK | 26,279,915,354 |
| Louisville Muhammad Ali International | KY | 19,673,037,330 |
| Frederick W Smith International/Memphis | TN | 16,272,459,740 |

Airports by service level and hub class:

```sql
SELECT service_level, hub_class, count(*) AS airports
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/faa_airports.parquet')
GROUP BY service_level, hub_class
ORDER BY service_level, hub_class;
```

History of one airport, 2020 to 2025:

```sql
SELECT year, enplanements, cargo_landed_weight_lbs, service_level, hub_class
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/faa_airports_by_year.parquet')
WHERE locid = 'ATL'
ORDER BY year;
```

Airports within 50 km of a point, with a `bbox` filter first:

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT airport_name, state, enplanements,
       round(ST_Distance_Sphere(geometry, ST_Point(-104.99, 39.74)) / 1000, 1) AS km
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/faa_airports.parquet')
WHERE geometry IS NOT NULL
  AND bbox.xmin BETWEEN -106 AND -104 AND bbox.ymin BETWEEN 38.7 AND 40.7
  AND ST_Distance_Sphere(geometry, ST_Point(-104.99, 39.74)) < 50000
ORDER BY km;
```

## How this collection is built

[`tools/build_faa_nasr.py`](https://github.com/portolan-mirrors/us-federal-data/blob/main/tools/build_faa_nasr.py) reads the FAA workbooks of the
years in the table above. It finds each workbook column by its header
text. It reads all records of the BTS NTAD Aviation Facilities feature
service and joins them on the FAA Location Identifier. Where NTAD has
more than one record for an identifier, it prefers the record with site
type A. It adds `county_geoid` with a point-in-polygon join, sorts the
rows with `gpio sort hilbert`, and makes the PMTiles with `tylertoo`. At
the build, the FAA NASR page gave 2026-11-26 as the
date of the current cycle.
The dataset request is [portolan-data issue 97](https://github.com/portolan-sdi/portolan-data/issues/97).

## Related collections

- [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json): the counties for `county_geoid` and
  `state_geoid`.
- [economy/qcew_county](../../economy/qcew_county/README.md): its
  `geoid` column holds the county code. Join it to `county_geoid`.
- [global-airports-catalog](https://data.source.coop/portolan-mirrors/global-airports-catalog/catalog.json):
  a different Portolan Mirrors catalog, titled "Global airports and
  airstrips".
