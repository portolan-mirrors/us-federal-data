# Agent guide: BEA regional economic accounts

One row per area, table, line and year, vintage `2026-12`.
[collection.json](collection.json) holds the release date in
`bea:release_date` and the row count in `table:row_count`.

| File | URL |
|---|---|
| Long table, no geometry | `https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.parquet` |
| Crosswalk for combination codes | `https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_tiger_crosswalk.parquet` |
| County copy, 2025, with geometry | `https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts_county.parquet` |
| State copy, 2025, with geometry | `https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts_state.parquet` |

## Keys

| Column | Use |
|---|---|
| `geoid` | BEA's GeoFIPS code, 5 characters. `geo_level` says if the code is a county, state, region or nation code. |
| `table` + `line_code` | Together they identify one BEA measure. `CAINC1` + `3` is "Per capita personal income (dollars)". 13 line codes have more than one `description` across tables, so filter on both columns. |
| `geoid` + `table` + `line_code` + `year` | Unique. |
<!-- claim-check: bea-row-key-is-unique
SELECT geoid, "table", line_code, year FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.parquet') GROUP BY ALL HAVING count(*) > 1 LIMIT 10;
-->

## County codes that are not one TIGER county

3,091 of the 3,149 county-level codes equal a
TIGER/Line 2026 county GEOID with geometry in the county copy. The
other 58 are the two groups below.

### 24 combination codes

`bea_tiger_crosswalk.parquet` maps each code to the TIGER counties and
cities that it combines (53 rows). Each code holds
values from 1969 through 2025.
No `tiger_geoid` of the crosswalk occurs as a `geoid` in the long table.
<!-- claim-check: bea-crosswalk-components-not-in-long-table
SELECT DISTINCT geoid FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.parquet') WHERE geoid IN (SELECT tiger_geoid FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_tiger_crosswalk.parquet')) LIMIT 10;
-->

BEA's [County Personal Income: Concepts and Methods](https://www.bea.gov/system/files/methodologies/BEA-County-Personal-Income-Concepts-and-Methods.pdf),
paragraph 1.49, gives the rule for both kinds:

- 23 Virginia codes (`519xx`): "The independent cities
  of Virginia with populations of less than 100,000 have been combined
  with an adjacent county and given codes starting at 901."
- `15901` (Maui + Kalawao, HI*): "Kalawao County, Hawaii is combined with Maui
  County and the combined area is designated 901."

### 34 codes with no 2025 value

| State | Codes | First code | Last code | Last year with a value |
|---|---:|---|---|---|
| AK | 25 | `02010` | `02929` | 1978 to 2019 |
| CT | 8 | `09001` | `09015` | 2023 |
| WI | 1 | `55901` | `55901` | 1988 |

Connecticut: BEA's footnote file says "Estimates for 2024 forward reflect Connecticut county-level statistics using the state’s nine planning regions." Measured: the 8 codes `09001` to `09015` hold values through 2023, and the 9 codes `09110` to `09190` hold values from 2024. The second set has geometry in the county copy.

Wisconsin: BEA's footnote file says "Shawano, WI and Menominee, WI are combined as Shawano (incl. Menominee), WI for the years prior to 1989." Measured: `55901` holds values through 1988, and `55078` (Menominee, WI) and `55115` (Shawano, WI) hold values from 1989.

Of the codes in this table, the county copy holds only the 8 CT codes (8 with a NULL geometry). The build does not join the other codes to TIGER.

### TIGER features with no BEA row

91 of the 3,235
TIGER/Line 2026 county features have no row in the county copy.
5 of the 56 TIGER state
features have no row in the state copy: American Samoa, Commonwealth of the Northern Mariana Islands, Guam, Puerto Rico, United States Virgin Islands. The long table has
51 state-level areas.

## Suppression

| Table | NULL `value` cells |
|---|---|
| `CAGDP2` | 17.7% (480,438 of 2,708,950) |
| `CAGDP9` | 17.7% (480,438 of 2,708,950) |
| `CAINC1` | 1.2% (6,690 of 548,739) |
| `CAINC30` | 1.2% (51,290 of 4,206,999) |
| `CAINC4` | 1.2% (44,600 of 3,658,260) |

| `value_suppressed_reason` | Rows |
|---|---:|
| withheld to avoid disclosure of confidential information; BEA includes the value in higher-level totals (source code D) | 936,532 |
| not available (source code NA) | 126,924 |

The reason text is this catalog's label and ends with BEA's source code.
The README quotes BEA's definition of each code. Do not `COALESCE`
`value` to 0: a suppressed cell then counts as a zero in a sum or a
mean.

## Joined copies and CRS

`bea_regional_accounts_county.parquet` and
`bea_regional_accounts_state.parquet` hold the 2025 headline
columns (`_headline_sql` in `tools/build_bea.py` gives each source line)
with TIGER/Line 2026 geometry.

**CRS.** Both files declare NAD83 (`EPSG:4269`), not
OGC:CRS84. DuckDB 1.5 and 2.0 read the column as
`GEOMETRY('EPSG:4269')`. They read a GeoParquet column with no
declared CRS as `GEOMETRY('OGC:CRS84')`. `ST_Intersects` between the two
stops with a Binder Error. `ST_SetCRS(geometry, 'OGC:CRS84')` changes
the declared CRS and moves no coordinate, and the comparison then runs.
This query uses it:

```sql
INSTALL spatial; LOAD spatial;
SELECT geoid, geo_name, ST_CRS(geometry) AS declared_crs
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts_county.parquet')
WHERE ST_Contains(ST_SetCRS(geometry, 'OGC:CRS84'),
                  ST_SetCRS(ST_Point(-118.24, 34.05), 'OGC:CRS84'));
```
<!-- claim-check: bea-joined-copies-declared-crs
SELECT 'https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts_county.parquet' AS file WHERE NOT EXISTS (SELECT 1 FROM parquet_kv_metadata('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts_county.parquet') WHERE decode(key) = 'geo' AND json_extract_string(decode(value), '$.columns.geometry.crs.id.authority') || ':' || json_extract_string(decode(value), '$.columns.geometry.crs.id.code') = 'EPSG:4269') UNION ALL SELECT 'https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts_state.parquet' AS file WHERE NOT EXISTS (SELECT 1 FROM parquet_kv_metadata('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts_state.parquet') WHERE decode(key) = 'geo' AND json_extract_string(decode(value), '$.columns.geometry.crs.id.authority') || ':' || json_extract_string(decode(value), '$.columns.geometry.crs.id.code') = 'EPSG:4269');
-->
<!-- claim-check: bea-setcrs-keeps-coordinates
SELECT geoid FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts_county.parquet') WHERE ST_AsWKB(geometry) != ST_AsWKB(ST_SetCRS(geometry, 'OGC:CRS84')) LIMIT 10;
-->

**County copy.** 3,144 of 3,152 rows have
geometry. 53 of them repeat the value of a combination
code on one TIGER county or city from the crosswalk, so a sum over this
file counts those values more than once. The other 8 rows are `09001`, `09003`, `09005`, `09007`, `09009`, `09011`, `09013`, `09015`. They have a NULL `geometry` and hold a value only in `real_gdp_2020`: each 2025 column is NULL. Filter `WHERE geometry IS NOT NULL` before you map or aggregate this file.
<!-- claim-check: bea-null-geometry-rows-hold-no-headline-year-value
SELECT geoid FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts_county.parquet') WHERE geometry IS NULL AND (population IS NOT NULL OR personal_income_total IS NOT NULL OR per_capita_personal_income IS NOT NULL OR gdp_total IS NOT NULL OR gdp_per_capita IS NOT NULL OR real_gdp_2025 IS NOT NULL OR real_gdp_cagr_5yr IS NOT NULL OR dividends_interest_rent_share IS NOT NULL OR transfer_receipts_share IS NOT NULL OR largest_industry_code IS NOT NULL OR largest_industry IS NOT NULL) LIMIT 10;
-->

9 rows with geometry have a NULL `real_gdp_cagr_5yr`.
9 of those rows have a Connecticut code (`09xxx`)
and no 2020 value.

**State copy.** 51 of 51
rows have geometry. `geoid` is the 2-digit state FIPS code, not BEA's
5-digit state code.

The county copy is the source of the PMTiles (layer `counties`). The
breaks of each sequential and diverging style are quantiles of the
county copy (`_measured_breaks` in `tools/build_bea.py`).

## Recipes

The builder runs each query on this release and prints the result.

Per-capita personal income, top 5 counties:

```sql
SELECT geoid, geo_name, value AS per_capita_income
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.parquet')
WHERE "table" = 'CAINC1' AND line_code = '3' AND geo_level = 'county'
  AND year = 2025
ORDER BY value DESC LIMIT 5;
```

| geoid | geo_name | per_capita_income |
|---|---|---:|
| 56039 | Teton, WY | 573,580 |
| 48301 | Loving, TX | 306,058 |
| 08097 | Pitkin, CO | 282,540 |
| 49043 | Summit, UT | 274,674 |
| 36061 | New York, NY | 240,361 |

GDP by industry for one county:

```sql
SELECT geo_name, line_code, description, unit, value
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.parquet')
WHERE "table" = 'CAGDP2' AND geoid = '06075' AND year = 2025
ORDER BY CAST(line_code AS INTEGER);
```

First row: San Francisco, CA, line 1,
All industry total, 302,246,853
(thousands of dollars).

The TIGER counties and cities of one combination code:

```sql
SELECT bea_geoid, bea_geo_name, tiger_geoid, tiger_name
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_tiger_crosswalk.parquet')
WHERE bea_geoid = '51919'
ORDER BY tiger_geoid;
```

| bea_geoid | bea_geo_name | tiger_geoid | tiger_name |
|---|---|---|---|
| 51919 | Fairfax, Fairfax City + Falls Church, VA* | 51059 | Fairfax County |
| 51919 | Fairfax, Fairfax City + Falls Church, VA* | 51600 | Fairfax city |
| 51919 | Fairfax, Fairfax City + Falls Church, VA* | 51610 | Falls Church city |

The county with the largest value of one CAINC30 line. CAINC30 mixes
totals, per-capita lines and a population line, so name the line:

```sql
SELECT geoid, geo_name, description, unit, value
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.parquet')
WHERE "table" = 'CAINC30' AND line_code = '50' AND geo_level = 'county'
  AND year = 2025
ORDER BY value DESC LIMIT 1;
```

Result: Los Angeles, CA (`06037`), Personal current transfer receipts,
174,476,761 (thousands of dollars).

Top 5 counties by GDP per capita, from the county copy:

```sql
SELECT geoid, geo_name, gdp_per_capita
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts_county.parquet')
ORDER BY gdp_per_capita DESC LIMIT 5;
```

| geoid | geo_name | gdp_per_capita |
|---|---|---:|
| 48301 | Loving, TX | 211,950,346 |
| 48311 | McMullen, TX | 3,831,509 |
| 48173 | Glasscock, TX | 3,601,238 |
| 48317 | Martin, TX | 2,968,369 |
| 48461 | Upton, TX | 2,401,315 |

## How this file was built

`tools/build_bea.py` downloads the bulk zips from
https://apps.bea.gov/regional/downloadzip.htm. It reads the
`<TABLE>__ALL_AREAS_*.csv` file of each zip and keeps rows with a
5-digit GeoFIPS. It melts the year columns to rows, reads `description`
from `<TABLE>__definition.xml`, and writes NULL plus a reason for `(D)`,
`(NA)` and `(NM)` (`tools/lib/nulls.py`). It sorts by `table`, `geoid`,
`line_code` and `year` and writes one Parquet file.

## Related collections

- [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json): the source of the county and
  state geometry.
- [`economy/qcew_county`](../qcew_county/AGENTS.md): BLS county
  employment and wages, with `geoid` and `year`. The README has an
  output-per-job query and the measured join loss.
