# Agent guide: IPEDS institutions

One row for each institution in the IPEDS directory file `HD2024`.
The file is GeoParquet 1.1 with WKB points in OGC:CRS84, a `bbox` covering
column and zstd compression.

Data: `https://data.source.coop/portolan-mirrors/us-federal-data/education/ipeds_institutions/ipeds_institutions.parquet`

## Keys

| Column | Use |
|---|---|
| `unitid` | UNITID of IPEDS. The builder joins the IPEDS files on it. The file has 6,072 distinct values in 6,072 rows. |
| `opeid` | OPEID. The `HD2024` dictionary describes it as "Identification number used by the U.S. Department of Education's Office of Postsecondary Education (OPE)". It is not `unitid`. |
| `county_geoid` | County GEOID from a spatial join. See [County columns](#county-columns). |
| `state_geoid` | The first two characters of `county_geoid`. |
| `cbsa_geoid` | CBSA code from `HD2024`. See [Codes for missing values](#codes-for-missing-values). |

## Source files and years

The columns come from five files of different collection years. The title
is from the Introduction sheet of the dictionary of each file.

| Columns | File | Dictionary title |
|---|---|---|
| directory, location, sector, Carnegie, CBSA, county | `HD2024` | File Documentation for the IPEDS Directory, 2024-25 (Release 1) |
| `enrollment_12mo_total`, `enrollment_12mo_undergrad`, `enrollment_12mo_grad` | `EFFY2023` | File Documentation for the 12-month Unduplicated Head Count Data File, 2022-23 (Final/revised release) |
| `enrollment_12mo_total_5yr_prior` | `EFFY2018` | File Documentation for the 12-month Unduplicated Head Count Data File, 2017-18 (Final/revised release) |
| `grad_*` | `GR2022` | File documentation for graduation rate data, 150% of normal time to complete - cohort year 2016 (4-year) and cohort year 2019 (2-year) institutions: 2022 (Final/revised release) |
| `completions_*` | `C2023_A` | File Documentation for the Completions Data File, 2022-23 (Final/revised release) |

Each zip but the `HD2024` zip has a plain CSV and an `_rv` CSV. The
builder reads the `_rv` file. The dictionaries of `EFFY2023`,
`GR2022` and `C2023_A` each say: "Final release data include revisions to the provisional release data that have been made by institutions during the subsequent data collection year." On 2026-12-08, the dictionary title of each next file (`EFFY2024`, `C2024_A`, `GR2023`) had the status "(Provisional release)".

The temporal extent in collection.json is 2022-07-01 to 2023-06-30. It is the
period of the enrollment and completions files. The `EFFY2023`
dictionary says: "This file contains the unduplicated headcount of students enrolled over the 12-month period (July 1, 2022 - June 30, 2023)". The `C2023_A` dictionary says:
"Data covers all awards granted between July 1, 2022 and June 30, 2023." The `GR2022` dictionary gives
"graduation rate status as of August 31, 2022".

A row of `HD2024` with no row in one of the other files has NULL in
the columns of that file. [README.md](README.md#coverage) gives the number
of rows with a value.

## Codes for missing values

The decoded text columns hold the dictionary label of each code. The
dictionary uses codes below zero with labels such as `{Not available}`.
The labels are text, not NULL. Rows with such a code in this file:

| Column | Code | Label | Rows |
|---|---:|---|---:|
| `control` | -3 | `{Not available}` | 22 |
| `iclevel` | -3 | `{Not available}` | 22 |
| `locale` | -3 | `{Not available}` | 3 |
| `inst_size` | -2 | `Not applicable` | 145 |
| `inst_size` | -1 | `Not reported` | 39 |
| `carnegie_basic_2021` | -2 | `Not applicable, not in Carnegie universe (not accredited or nondegree-granting)` | 2,285 |
| `cbsa_type` | -2 | `Not applicable` | 276 |
<!-- claim-check: ipeds-missing-value-labels
SELECT * FROM (SELECT count(*) FILTER (WHERE control_code = -3) AS control_3, count(*) FILTER (WHERE iclevel_code = -3) AS iclevel_3, count(*) FILTER (WHERE locale_code = -3) AS locale_3, count(*) FILTER (WHERE inst_size_code = -2) AS inst_size_2, count(*) FILTER (WHERE inst_size_code = -1) AS inst_size_1, count(*) FILTER (WHERE carnegie_basic_2021_code = -2) AS carnegie_basic_2021_2, count(*) FILTER (WHERE cbsa_type_code = -2) AS cbsa_type_2 FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/ipeds_institutions/ipeds_institutions.parquet')) WHERE control_3 != 22 OR iclevel_3 != 22 OR locale_3 != 3 OR inst_size_2 != 145 OR inst_size_1 != 39 OR carnegie_basic_2021_2 != 2285 OR cbsa_type_2 != 276;
-->

Use the `_code` column to exclude these rows, for example
`WHERE control_code > 0`. `sector` has two more labels with a code that
is not below zero:

| Column | Code | Label | Rows |
|---|---:|---|---:|
| `sector` | 0 | `Administrative Unit` | 71 |
| `sector` | 99 | `Sector unknown (not active)` | 22 |

`cbsa_geoid` is NULL on 276 rows. The dictionary says:
"If an institution is not associated with a CBSA the value of this variable is not applicable (-2)." Rows where `cbsa_geoid` is NULL and `cbsa_type_code` is not
below zero, or the reverse: 0.
<!-- claim-check: ipeds-cbsa-null
SELECT count(*) FILTER (WHERE cbsa_geoid IS NULL) AS n_null, count(*) FILTER (WHERE (cbsa_geoid IS NULL) != (cbsa_type_code < 0)) AS differ FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/ipeds_institutions/ipeds_institutions.parquet') HAVING n_null != 276 OR differ != 0;
-->

## County columns

### `county_fips_ipeds` and `county_geoid` agree

`county_fips_ipeds` is COUNTYCD of `HD2024`. The dictionary says:
"County codes are based on TIGER 2023." `county_geoid` is from a point-in-polygon join of the
institution point to the
[us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json) county polygons of TIGER
2026. The two columns are equal on all 6,069 rows that have both.

| | Rows |
|---|---:|
| Both columns have a value, and the values are equal | 6,069 |
| Both columns have a value, and the values differ | 0 |
| Only `county_fips_ipeds` has a value | 0 |
| Only `county_geoid` has a value | 0 |
| Both columns are NULL | 3 |
<!-- claim-check: ipeds-county-agreement
SELECT count(*) FILTER (WHERE county_fips_ipeds = county_geoid) AS agree, count(*) FILTER (WHERE county_fips_ipeds != county_geoid) AS disagree, count(*) FILTER (WHERE county_fips_ipeds IS NOT NULL AND county_geoid IS NULL) AS ipeds_only, count(*) FILTER (WHERE county_fips_ipeds IS NULL AND county_geoid IS NOT NULL) AS spatial_only FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/ipeds_institutions/ipeds_institutions.parquet') HAVING agree != 6069 OR disagree != 0 OR ipeds_only != 0 OR spatial_only != 0;
-->

The rows where `county_geoid` is NULL: College of Micronesia-FSM (Pohnpei, FM), College of the Marshall Islands (Majuro, MH), Palau Community College (Koror, PW). The build
measured 3 points outside all county polygons.
`state_geoid` is also NULL on these rows.

Use `county_geoid` for a join to another collection. The
[catalog AGENTS.md](../../AGENTS.md) lists the collections in this catalog
that have a county GEOID.

## Quirks a query will hit

- `EFFY2018` has no EFFYALEV column. For
  `enrollment_12mo_total_5yr_prior` the builder reads the row with
  `EFFYLEV = 1` ('All students total') and `LSTUDY = 999` ('Generated
  total'). 5,593 rows have a value.
- The completions columns come from the rows with `CIPCODE = 99` and
  `MAJORNUM = 1`. The build compared the `CIPCODE = 99` row with the sum
  of the other `CIPCODE` rows for each `unitid` and `AWLEVEL`:
  19,310 groups of
  5,960 institutions, with
  0 groups that differ.
  `ipeds:cipcode99_check` in [collection.json](collection.json) holds this
  result.
- `grad_rate_150pct` is NULL on 2,418 rows.
  2,366 rows have no cohort (`grad_cohort_adjusted` is NULL).
  52 rows have a cohort and no rate. Rows with a cohort of 0:
  0. A NULL rate is not a rate of 0.
<!-- claim-check: ipeds-grad-cohort-counts
SELECT count(*) FILTER (WHERE grad_cohort_adjusted IS NULL) AS no_cohort, count(*) FILTER (WHERE grad_cohort_adjusted IS NOT NULL AND grad_rate_150pct IS NULL) AS no_rate, count(*) FILTER (WHERE grad_cohort_adjusted = 0) AS zero FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/ipeds_institutions/ipeds_institutions.parquet') HAVING no_cohort != 2366 OR no_rate != 52 OR zero != 0;
-->
- The value columns that the builder reads (EFYTOTLT, GRTOTLT and
  CTOTALT) each have an imputation flag column (XEYTOTLT, XGRTOTLT and
  XCTOTALT). The dictionaries label the flag `H` as
  "Value not derived - data not usable". The builder writes NULL for a value with the
  flag `H`. The file does not have the flag columns.
- The geometry is in degrees. Use `ST_Distance_Sphere` for a distance in
  meters, as in the recipe below.

## Recipes

The highest graduation rates for cohorts of 100 or more:

```sql
SELECT institution_name, state, grad_rate_150pct
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/ipeds_institutions/ipeds_institutions.parquet')
WHERE grad_rate_150pct IS NOT NULL AND grad_cohort_adjusted >= 100
ORDER BY grad_rate_150pct DESC, institution_name
LIMIT 5;
```

Result:

| Institution | State | Graduation rate (%) |
|---|---|---:|
| Tennessee College of Applied Technology-Murfreesboro | TN | 100.0 |
| United States Air Force Academy | CO | 99.9 |
| Indian Capital Technology Center-Muskogee | OK | 98.1 |
| Ohel Margulia Seminary | NY | 98.0 |
| Derech Hachaim Seminary | NY | 97.9 |

Institutions by `control` and research tier, without the rows that have a
code for a missing value:

```sql
SELECT control, carnegie_research_tier, count(*) AS n
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/ipeds_institutions/ipeds_institutions.parquet')
WHERE control_code > 0
GROUP BY control, carnegie_research_tier
ORDER BY n DESC;
```

The largest five-year enrollment changes:

```sql
SELECT institution_name, state, enrollment_12mo_total,
       enrollment_12mo_total_5yr_prior, enrollment_12mo_change_5yr_pct
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/ipeds_institutions/ipeds_institutions.parquet')
WHERE enrollment_12mo_change_5yr_pct IS NOT NULL
ORDER BY enrollment_12mo_change_5yr_pct DESC
LIMIT 10;
```

Institutions within 50 km of a point. The `bbox` filter comes first, so
DuckDB reads only the row groups near the point:

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT institution_name, state,
       round(ST_Distance_Sphere(geometry, ST_Point(-71.0589, 42.3601)) / 1000, 1) AS km
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/ipeds_institutions/ipeds_institutions.parquet')
WHERE bbox.xmin BETWEEN -73 AND -69 AND bbox.ymin BETWEEN 41 AND 44
  AND ST_Distance_Sphere(geometry, ST_Point(-71.0589, 42.3601)) < 50000
ORDER BY km;
```

Institutions for each county:

```sql
SELECT county_geoid, count(*) AS institutions,
       sum(enrollment_12mo_total) AS enrollment
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/ipeds_institutions/ipeds_institutions.parquet')
WHERE county_geoid IS NOT NULL
GROUP BY county_geoid
ORDER BY institutions DESC
LIMIT 10;
```

## How this file was built

`tools/build_ipeds.py` reads the five files of the
[Source files](#source-files-and-years) table. It decodes the coded
`HD2024` columns with the Frequencies sheet of the dictionary, makes
one row for each institution from the rows of the EFFY, GR and C files,
computes the derived columns, makes the point from LONGITUD and LATITUDE,
and sorts the rows with `gpio sort hilbert`.

The PMTiles layer is `institutions`. It has 16
attributes: `carnegie_research_tier`, `city`, `completions_total`, `control`, `county_geoid`, `enrollment_12mo_change_5yr_pct`, `enrollment_12mo_total`, `grad_rate_150pct`, `iclevel`, `institution_name`, `is_active_cycle`, `locale`, `sector`, `state`, `state_geoid`, `unitid`.
