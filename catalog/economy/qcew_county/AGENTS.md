# Agent guide: QCEW county

BLS QCEW annual averages by county, ownership and NAICS sector,
2015-2025. One Parquet file per year, no geometry. The row
count is `table:row_count` in [collection.json](collection.json).

| File | URL |
|---|---|
| One year | `https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/year=2025/qcew_county.parquet` |
| County copy, 2025, with geometry | `https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/qcew_county_county_joined.parquet` |
| State copy, 2025, with geometry | `https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/qcew_county_state_joined.parquet` |

## Read every year

HTTPS cannot expand a `*`, so build the list of partition URLs:

```sql
SELECT year, count(*) FROM read_parquet(list_transform(generate_series(2015, 2025), lambda y: 'https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county' || '/year=' || y || '/qcew_county.parquet'), hive_partitioning = true) GROUP BY year ORDER BY year;
```

On object storage (`s3://`, `gs://`, `az://`), `partition:glob` expands
directly. Anonymous access to this bucket needs the Source Cooperative
endpoint:

```sql
SET s3_endpoint = 'data.source.coop';
SET s3_url_style = 'path';
SELECT year, count(*)
FROM read_parquet('s3://portolan-mirrors/us-federal-data/economy/qcew_county/year=*/qcew_county.parquet')
GROUP BY year ORDER BY year;
```

## Keys

| Column | Use |
|---|---|
| `geoid` | BLS's 5-character county code (`area_fips`). |
| `year` | The Hive partition key. One directory per year. |
| `agglvl_code` | The aggregation level. Filter on it in each query: a sum across levels counts each job more than once. |
| `own_code` + `industry_code` | The ownership and industry of a '71' or '74' row. Each '70' row has `own_code = '0'` and `industry_code = '10'`, and `own_code = '0'` occurs on no other level. |
<!-- claim-check: qcew-own-code-0-only-on-level-70
SELECT geoid, year, agglvl_code, own_code, industry_code FROM read_parquet(list_transform(generate_series(2015, 2025), lambda y: 'https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county' || '/year=' || y || '/qcew_county.parquet'), hive_partitioning = true) WHERE (own_code = '0') != (agglvl_code = '70') OR (agglvl_code = '70' AND industry_code != '10') LIMIT 10;
-->

Rows per level in 2025:

| `agglvl_code` | `agglvl_title` | Rows |
|---|---|---:|
| `70` | County, Total Covered | 3,224 |
| `71` | County, Total -- by ownership sector | 12,824 |
| `74` | County, NAICS Sector -- by ownership sector | 100,869 |

## Quirks

- **Some county codes do not cover each year.** The table below lists
  each group of codes that starts after 2015 or ends before
  2025. The last column counts the codes of the group that have a
  row in the county copy.

  | State | Codes | Code range | First year | Last year | In county copy |
  |---|---:|---|---|---|---:|
  | Alaska | 1 | `02261` | 2015 | 2019 | 0 |
  | Alaska | 1 | `02270` | 2015 | 2015 | 0 |
  | Alaska | 2 | `02063` to `02066` | 2020 | 2025 | 2 |
  | Connecticut | 8 | `09001` to `09015` | 2015 | 2023 | 0 |
  | Connecticut | 9 | `09110` to `09190` | 2024 | 2025 | 9 |
  | South Dakota | 1 | `46113` | 2015 | 2015 | 0 |

  For Connecticut, BLS's note [New 2024 Connecticut
  Counties](https://www.bls.gov/cew/classifications/areas/new-2024-connecticut-counties.htm) says: "In 2022, the State of Connecticut requested that The U.S. Census Bureau adopt its nine planning regions as county-equivalents." It also says:
  "There is no direct mapping between the old and new counties." and "QCEW data from 2024 forward use these new counties and the new statistical areas based on these counties. Data prior to 2024 use the historical counties."
- **A BLS code can cover two counties.** In 2025: `15009` is "Maui + Kalawao County, Hawaii".
- **The builder drops area codes that end in `999`.** BLS's
  area_titles.csv names them "Unknown Or Undefined".
- **Suppression has three flags.** BLS's [file layout](https://www.bls.gov/cew/about-data/downloadable-file-layouts/annual/naics-based-annual-layout.htm)
  describes `disclosure_code` as: "1-character disclosure code (either ' '(blank) or 'N' not disclosed)" The builder
  writes NULL in a group of value columns where the flag of that group
  is `N`: `disclosure_code` for `employment`, `total_wages`,
  `avg_weekly_wage` and `avg_annual_pay`, `lq_disclosure_code` for the
  `lq_*` columns, and `oty_disclosure_code` for the over-the-year
  columns. `value_suppressed`, `lq_suppressed` and `oty_suppressed` hold
  the reason.
- **A 0 is not a suppressed value.** 5,486 rows with
  no `value_suppressed` hold a 0 in `employment`, `total_wages`,
  `avg_weekly_wage` or `avg_annual_pay`.
- **`establishments` is NULL on no row**, also where `value_suppressed`
  is set.
- **`lq_*` columns are per ownership.** They are BLS's values for the
  `own_code` and `industry_code` of the row. The county copy's
  `dominant_sector_lq` is this catalog's value across ownership.

<!-- claim-check: qcew-no-999-area-codes
SELECT DISTINCT geoid FROM read_parquet(list_transform(generate_series(2015, 2025), lambda y: 'https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county' || '/year=' || y || '/qcew_county.parquet'), hive_partitioning = true) WHERE geoid LIKE '%999' LIMIT 10;
-->
<!-- claim-check: qcew-establishments-never-null
SELECT geoid, year FROM read_parquet(list_transform(generate_series(2015, 2025), lambda y: 'https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county' || '/year=' || y || '/qcew_county.parquet'), hive_partitioning = true) WHERE establishments IS NULL LIMIT 10;
-->

## Joined copies and CRS

County copy:

- 3,224 of 3,224 rows have a TIGER/Line 2026 `county` geometry. 0 rows have none.
- 11 of the 3,235 TIGER features have no row. They are: 15005 Kalawao County, 60010 Eastern District, 60020 Manu'a District, 60030 Rose Island, 60040 Swains Island, 60050 Western District, 66010 Guam, 69085 Northern Islands Municipality, 69100 Rota Municipality, 69110 Saipan Municipality, 69120 Tinian Municipality.

State copy:

- 53 of 53 rows have a TIGER/Line 2026 `state` geometry. 0 rows have none.
- 3 of the 56 TIGER features have no row. They are: 60 American Samoa, 66 Guam, 69 Commonwealth of the Northern Mariana Islands.

**CRS.** Both files declare NAD83 (`EPSG:4269`),
not OGC:CRS84. DuckDB 1.5 and 2.0 read the column as
`GEOMETRY('EPSG:4269')`. They read a GeoParquet column with no
declared CRS as `GEOMETRY('OGC:CRS84')`. `ST_Intersects` between the two
stops with a Binder Error. `ST_SetCRS(geometry, 'OGC:CRS84')` changes
the declared CRS and moves no coordinate, and the comparison then runs.
This query uses it:

```sql
INSTALL spatial; LOAD spatial;
SELECT geoid, area_title, ST_CRS(geometry) AS declared_crs
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/qcew_county_county_joined.parquet')
WHERE ST_Contains(ST_SetCRS(geometry, 'OGC:CRS84'),
                  ST_SetCRS(ST_Point(-118.24, 34.05), 'OGC:CRS84'));
```
<!-- claim-check: qcew-joined-copies-declared-crs
SELECT 'https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/qcew_county_county_joined.parquet' AS file WHERE NOT EXISTS (SELECT 1 FROM parquet_kv_metadata('https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/qcew_county_county_joined.parquet') WHERE decode(key) = 'geo' AND json_extract_string(decode(value), '$.columns.geometry.crs.id.authority') || ':' || json_extract_string(decode(value), '$.columns.geometry.crs.id.code') = 'EPSG:4269') UNION ALL SELECT 'https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/qcew_county_state_joined.parquet' AS file WHERE NOT EXISTS (SELECT 1 FROM parquet_kv_metadata('https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/qcew_county_state_joined.parquet') WHERE decode(key) = 'geo' AND json_extract_string(decode(value), '$.columns.geometry.crs.id.authority') || ':' || json_extract_string(decode(value), '$.columns.geometry.crs.id.code') = 'EPSG:4269');
-->
<!-- claim-check: qcew-setcrs-keeps-coordinates
SELECT geoid FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/qcew_county_county_joined.parquet') WHERE ST_AsWKB(geometry) != ST_AsWKB(ST_SetCRS(geometry, 'OGC:CRS84')) LIMIT 10;
-->

**Derived columns of the county copy.** The asset's `table:columns` in
collection.json defines each one. Three limits:

- `any_suppressed` is true on 169 rows. A
  withheld government row adds nothing to `public_employment`, so
  `public_share_pct` is a lower bound on those rows.
- `dominant_sector_code` is NULL on 29 rows.
- `employment_5yr_ago` and `emp_5yr_pct_change` are NULL on
  9 rows.

## Recipes

County totals for one year:

```sql
SELECT geoid, area_title, employment, avg_annual_pay
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/year=2025/qcew_county.parquet')
WHERE agglvl_code = '70';
```

Public-sector employment by county. `own_code = '0'` is on the '70' row
only, so the query reads levels 70 and 71:

```sql
SELECT geoid,
       sum(employment) FILTER (own_code IN ('1','2','3')) AS public_emp,
       sum(employment) FILTER (own_code = '0') AS total_emp
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/year=2025/qcew_county.parquet')
WHERE agglvl_code IN ('70','71')
GROUP BY geoid;
```

Private manufacturing employment by county, with the suppression reason:

```sql
SELECT geoid, area_title, employment, value_suppressed
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/year=2025/qcew_county.parquet')
WHERE agglvl_code = '74'
  AND industry_code = '31-33' AND own_code = '5';
```

The county copy:

```sql
SELECT geoid, area_title, avg_annual_pay, dominant_sector_title, public_share_pct
FROM read_parquet(
  'https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/qcew_county_county_joined.parquet'
)
ORDER BY avg_annual_pay DESC LIMIT 10;
```

## How this file was built

`tools/build_qcew.py` downloads BLS's annual single-file zip of each
year (11 files, 2015-2025). It keeps aggregation
levels 70, 71 and 74 and drops `%999` area codes. It reads the titles of
`own_code`, `industry_code`, `agglvl_code` and `area_fips` from BLS's
title CSVs. It writes NULL in a value group where the flag of that group
is `N`, and writes one `year=YYYY/qcew_county.parquet` per year, sorted
by `geoid`, `agglvl_code`, `own_code` and `industry_code`. The joined
copies go through `tools/lib/tiger_join.py`. Tiling passes
`--no-collapse` to `tylertoo`.

## Related collections

- [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json): the
  source of the county and state geometry.
- [`economy/bea_regional_accounts`](../bea_regional_accounts/AGENTS.md):
  county, state and region personal income and GDP, with `geoid` and
  `year`. This collection's README has an output-per-job query and the
  measured join loss.
