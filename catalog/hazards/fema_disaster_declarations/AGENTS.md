# Agent guide: FEMA disaster declarations

FEMA's OpenFEMA Disaster Declarations Summaries v2 table, a derived
county rollup with geometry and a crosswalk for retired Alaska and
Connecticut codes.
Row counts and the date range are in [collection.json](collection.json).

| File | URL |
|---|---|
| Declarations, no geometry | `https://data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/fema_disaster_declarations.parquet` |
| County rollup, with geometry | `https://data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/fema_disaster_declarations_county_rollup.parquet` |
| Crosswalk | `https://data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/fema_tiger_crosswalk.parquet` |

## Keys

| Column | Use |
|---|---|
| `disaster_number` | FEMA's number of the declaration. Not unique in the declarations table: one row per designated area. |
| `area_scope` | Derived: `county`, `statewide` or `tribal`. |
| `county_geoid` (declarations) | `fips_state_code` + `fips_county_code` where `area_scope = 'county'`, else NULL. It is FEMA's code, and it is not always a [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json) county GEOID. |
| `county_geoid` (rollup) | Unique. The same code, or the crosswalk's `tiger_geoid` where the crosswalk has one. |

## `fips_county_code = '000'`: statewide or tribal

FEMA describes `fipsCountyCode` as: "FIPS three-digit numeric code used to identify counties and county equivalents in the United States, the District of Columbia, US territories, outlying areas of the US and freely associated states. Please note that Indian Reservations are not counties and thus will not have a FIPS county code, please utilize the placeCode field instead. If the designation is made for the entire state, this value will be 000 as multiple (all) counties cannot be entered."

In this table `000` is on two kinds of row. A `statewide` row has
`designated_area = 'Statewide'` and `place_code = '0'`. A `tribal` row
has another `designated_area` and another `place_code`.

| `area_scope` | Rows | Rows with `tribal_request` |
|---|---:|---:|
| `county` | 69,076 | 8 |
| `statewide` | 464 | 0 |
| `tribal` | 1,159 | 181 |

`tribal_request` is not the test for a tribal area. FEMA describes it
as: "Denotes that a declaration request was submitted directly to the President, independently of a state, by a Tribal Nation." Use `area_scope = 'tribal'`.
<!-- claim-check: fema-place-code-0-marks-statewide
SELECT area_scope, place_code, count(*) FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/fema_disaster_declarations.parquet') WHERE (area_scope = 'statewide') != (place_code = '0') GROUP BY 1, 2 LIMIT 10;
-->

## Duplicate county rows

113 groups of (`disaster_number`, county code)
have more than one row. The rows of a group differ in `designated_area`
or `place_code`. They add
823 rows. The states with the most added rows:
`ME` 16 groups and 580 rows, `SD` 24 groups and 132 rows, `AK` 32 groups and 57 rows. Count `DISTINCT disaster_number` per county. Do not count
rows:

```sql
SELECT count(*) AS n_rows, count(DISTINCT disaster_number) AS declarations
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/fema_disaster_declarations.parquet')
WHERE county_geoid = '23025';
```

Result: 172 rows, 29 declarations.

## How the rollup counts

- It reads the `area_scope = 'county'` rows. It replaces the code with
  the crosswalk's `tiger_geoid` where the crosswalk has one
  (20 rows).
- It adds each `statewide` declaration to each TIGER/Line 2026
  county of the state (45,837 added
  rows).
- It does not count the `tribal` rows.
- It counts distinct `disaster_number` per code.
- `declarations_last_12mo*` and `years_since_last_declaration*` count
  back from `fema:as_of` = `2026-12-03`, the latest
  `last_refresh` date of the table.

### Biological declarations

The table has 167 disaster numbers with
`incident_type = 'Biological'`: 59 `DR` and 108 `EM`, declared
2020-03-13 to 2021-03-28. Each has "COVID-19"
in `declaration_title`, and no other disaster number does. The
`_excl_biological` columns leave them out. The difference per rollup
row:

```sql
SELECT declarations_since_2000 - declarations_since_2000_excl_biological
         AS biological_declarations,
       count(*) AS rollup_rows
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/fema_disaster_declarations_county_rollup.parquet')
GROUP BY 1 ORDER BY 1;
```

Result:

| `biological_declarations` | `rollup_rows` |
|---:|---:|
| 0 | 39 |
| 1 | 7 |
| 2 | 3,231 |
<!-- claim-check: fema-biological-is-covid-19
SELECT DISTINCT disaster_number, incident_type, declaration_title FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/fema_disaster_declarations.parquet') WHERE (incident_type = 'Biological') != (declaration_title ILIKE '%COVID-19%') LIMIT 10;
-->

## Codes with no TIGER county

42 rollup rows have a NULL `geometry`, because
TIGER/Line 2026 has no county with their code. Filter
`geometry IS NOT NULL` before a map. By `state`:

| `state` | Codes | Code range | Rows in the declarations table | Latest `declaration_date` | `designated_area` |
|---|---:|---|---:|---|---|
| `AK` | 3 | `02201` to `02280` | 22 | 2024-04-06 | 9 names |
| `CT` | 8 | `09001` to `09015` | 244 | 2024-10-24 | 8 names |
| `SD` | 1 | `46113` | 16 | 2023-02-27 | Oglala Lakota (County) |
| `VA` | 1 | `51515` | 19 | 2026-01-23 | Bedford |
| `FM` | 4 | `64002` to `64060` | 27 | 2007-07-31 | 7 names |
| `MH` | 24 | `68010` to `68430` | 50 | 1998-03-20 | 25 names |
| `MP` | 1 | `69010` | 6 | 2026-07-03 | Northern Mariana Islands (County-equivalent) |

12 rollup rows with geometry have no county row
of their code in the declarations table. Their counts come from
statewide declarations and from the crosswalk only:

| `county_geoid` | `NAMELSAD` | `declarations_total` | `declarations_since_2000` |
|---|---|---:|---:|
| `02063` | Chugach Census Area | 16 | 5 |
| `02066` | Copper River Census Area | 11 | 0 |
| `09110` | Capitol Planning Region | 2 | 0 |
| `09120` | Greater Bridgeport Planning Region | 2 | 0 |
| `09130` | Lower Connecticut River Valley Planning Region | 2 | 0 |
| `09140` | Naugatuck Valley Planning Region | 2 | 0 |
| `09150` | Northeastern Connecticut Planning Region | 2 | 0 |
| `09160` | Northwest Hills Planning Region | 2 | 0 |
| `09170` | South Central Connecticut Planning Region | 2 | 0 |
| `09180` | Southeastern Connecticut Planning Region | 2 | 0 |
| `09190` | Western Connecticut Planning Region | 2 | 0 |
| `46102` | Oglala Lakota County | 11 | 0 |

- **Connecticut.** The rollup has 9 Connecticut rows with geometry (`09110` to `09190`). Each has `declarations_since_2000 = 0`, and the default style draws a value below 5 in its lowest class. That 0 is false. FEMA's Connecticut county rows use other codes (`09001` to `09015`): 8 rollup rows with no geometry and a `declarations_since_2000` of 20 to 27. The latest of FEMA's Connecticut county rows has the declaration date 2024-10-24. For a Connecticut count, read the rows with no geometry. The crosswalk has no
  target for the 8 legacy codes. BLS's note [New
  2024 Connecticut Counties](https://www.bls.gov/cew/classifications/areas/new-2024-connecticut-counties.htm) says:
  "In 2022, the State of Connecticut requested that The U.S. Census Bureau adopt its nine planning regions as county-equivalents." It also says: "There is no direct mapping between the old and new counties."
- **Alaska.** The crosswalk covers 4 retired
  codes (`02201`, `02261`, `02270`, `02280`) in 12 combinations of code and
  `designated_area`. 7 combinations have a
  `tiger_geoid`. The rows of the other combinations stay under the
  retired code. The declarations table has 34 rows
  with one of these codes, the latest with the declaration date
  2025-10-22. The crosswalk's `note` column gives
  the builder author's reason for each row.
- **`FM`, `MH`, `PW`.** The rollup has no row with geometry for these
  `state` values.
<!-- claim-check: fema-null-geometry-count
WITH t AS (SELECT count(*) - count(geometry) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/fema_disaster_declarations_county_rollup.parquet')) SELECT n FROM t WHERE n != 42;
-->

## CRS

The rollup declares NAD83 (`EPSG:4269`), not
OGC:CRS84. DuckDB 1.5 and 2.0 read the column as
`GEOMETRY('EPSG:4269')`. They read a GeoParquet column with no
declared CRS as `GEOMETRY('OGC:CRS84')`. `ST_Intersects` between the two
stops with a Binder Error. `ST_SetCRS(geometry, 'OGC:CRS84')` changes
the declared CRS and moves no coordinate, and the comparison then runs.
This query uses it:

```sql
INSTALL spatial; LOAD spatial;
SELECT county_geoid, NAMELSAD, ST_CRS(geometry) AS declared_crs
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/fema_disaster_declarations_county_rollup.parquet')
WHERE ST_Contains(ST_SetCRS(geometry, 'OGC:CRS84'),
                  ST_SetCRS(ST_Point(-118.24, 34.05), 'OGC:CRS84'));
```
<!-- claim-check: fema-rollup-declared-crs
SELECT 'https://data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/fema_disaster_declarations_county_rollup.parquet' AS file WHERE NOT EXISTS (SELECT 1 FROM parquet_kv_metadata('https://data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/fema_disaster_declarations_county_rollup.parquet') WHERE decode(key) = 'geo' AND json_extract_string(decode(value), '$.columns.geometry.crs.id.authority') || ':' || json_extract_string(decode(value), '$.columns.geometry.crs.id.code') = 'EPSG:4269');
-->
<!-- claim-check: fema-setcrs-keeps-coordinates
SELECT county_geoid FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/fema_disaster_declarations_county_rollup.parquet') WHERE ST_AsWKB(geometry) != ST_AsWKB(ST_SetCRS(geometry, 'OGC:CRS84')) LIMIT 10;
-->

## Recipes

The crosswalk rows that have a target:

```sql
SELECT fips_state_code, fips_county_code, designated_area, tiger_geoid, tiger_name, note
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/fema_tiger_crosswalk.parquet')
WHERE tiger_geoid IS NOT NULL;
```

Tribal-area rows of one state. The rollup does not count them:

```sql
SELECT disaster_number, designated_area, declaration_date, incident_type
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/fema_disaster_declarations.parquet')
WHERE area_scope = 'tribal' AND fips_state_code = '40'
ORDER BY declaration_date DESC
LIMIT 10;
```

## How this file was built

`tools/build_fema.py` downloads FEMA's full-file Parquet. It renames the
columns to snake_case and derives `county_geoid` and `area_scope`. It
builds the rollup as "How the rollup counts" describes, and joins it to
TIGER/Line 2026 county geometry with
`tools/lib/tiger_join.write_joined_copy`.

## Related collections

- [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json): the source of the county
  geometry.
- [`economy/bea_regional_accounts`](../../economy/bea_regional_accounts/AGENTS.md):
  county income and GDP by `geoid`. This collection's README has a join.
