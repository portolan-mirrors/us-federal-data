# Agent guide: public schools

One row for each public school in the NCES Common Core of Data
collection for school year 2024-2025. The file is GeoParquet 1.1 with
WKB points in OGC:CRS84, a `bbox` covering column and zstd compression.

Data: `https://data.source.coop/portolan-mirrors/us-federal-data/education/public_schools/public_schools.parquet`

## Keys

| Column | Use |
|---|---|
| `ncessch` | NCES school id, 12 characters. The file has 101,110 distinct values in 101,110 rows. |
| `leaid` | NCES agency id, 7 characters, and the first 7 characters of `ncessch`. The file has 18,495 distinct values. Join a school district on it. |
| `st_leaid` | The state's own agency id. It is not `leaid`. |
| `county_geoid` | County GEOID from a spatial join. See [County columns](#county-columns). |
| `state_geoid` | The first two characters of `county_geoid`. |

`leaid` is the prefix of `ncessch` on every row:
<!-- claim-check: ccd-leaid-prefix
SELECT ncessch, leaid FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/public_schools/public_schools.parquet') WHERE substr(ncessch, 1, 7) != leaid LIMIT 10;
-->

## Source and vintage

The layer is "Public School Characteristics - Current" on the NCES ArcGIS
Hub ([item page](https://nces.maps.arcgis.com/home/item.html?id=5cd68dad64f641f6b847367493e92657)), item id `5cd68dad64f641f6b847367493e92657`. The build read it on
2026-12-13. The item's own `modified` stamp was
2026-07-09, and `ccd:item_modified` in
[collection.json](collection.json) holds the raw value that `probe()`
compares. The service reported
101,110 features, and the CSV had the
same row count.

`survey_year` is `2024-2025` on every row. The temporal extent in
collection.json is 2024-08-01 to 2025-07-31, the school year that string names.
For the point locations the item says: "CCD school and agency point locations are derived from reported information about the physical location of schools and agency administrative offices." The
[EDGE school locations page](https://nces.ed.gov/programs/edge/Geographic/SchoolLocations) describes the point program,
and the [page of CCD data files](https://nces.ed.gov/ccd/files.asp) serves the flat files
of the same collection.

The download comes from the ArcGIS Hub download API with the layer id in
the query string. The service publishes one layer, and its id is
`1`. A request with `layers=0` answers 404. The
builder reads the id from the service root rather than an assumption.

## Codes for a value that is not a count

The item description gives three codes for a value that is not a count:

| Code | Meaning |
|---|---|
| -1 | Indicates that the data are missing. |
| -2 | Indicates that the data are not applicable. |
| -9 | Indicates that the data do not meet NCES data quality standards. |

This mirror writes NULL in place of each one, in every count column. A
NULL is not a zero. Reason columns say why one headline value is NULL.

`enrollment_missing_reason` reads the same source column as
`enrollment_total`, so it explains that column and no other:

| `enrollment_missing_reason` | Rows |
|---|---:|
| `Indicates that the data are not applicable.` | 1,662 |
| `Indicates that the data are missing.` | 149 |
| `Indicates that the data do not meet NCES data quality standards.` | 54 |
<!-- claim-check: ccd-missing-reason-counts
SELECT enrollment_missing_reason, count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/public_schools/public_schools.parquet') WHERE enrollment_missing_reason IS NOT NULL GROUP BY 1 HAVING (enrollment_missing_reason, n) NOT IN (('Indicates that the data are not applicable.', 1662), ('Indicates that the data are missing.', 149), ('Indicates that the data do not meet NCES data quality standards.', 54));
-->

The remaining enrollment columns use their own codes. Their NULL counts
come close to the one above without matching it. Do not read
`enrollment_missing_reason` as the reason for a NULL in one of these:

| Column | NULL rows |
|---|---:|
| `enrollment_total` | 1,865 |
| `students_total` | 1,865 |
| `enrollment_male` | 1,878 |
| `enrollment_female` | 1,878 |
| `enrollment_american_indian_alaska_native` | 1,945 |
| `enrollment_asian` | 1,887 |
| `enrollment_black` | 1,882 |
| `enrollment_hispanic` | 1,878 |
| `enrollment_pacific_islander` | 1,975 |
| `enrollment_two_or_more_races` | 1,880 |
| `enrollment_white` | 1,878 |

`frl_missing_reason` gives the reason for `frl_eligible`:

| `frl_missing_reason` | Rows |
|---|---:|
| `Indicates that the data are missing.` | 8,532 |
| `Indicates that the data are not applicable.` | 7,212 |
| `Indicates that the data do not meet NCES data quality standards.` | 4,953 |

The per-grade columns (`enrollment_pk`, `enrollment_kg`, `enrollment_g01`, `enrollment_g02`, `enrollment_g03`, `enrollment_g04`, `enrollment_g05`, `enrollment_g06`, `enrollment_g07`, `enrollment_g08`, `enrollment_g09`, `enrollment_g10`, `enrollment_g11`, `enrollment_g12`, `enrollment_g13`, `enrollment_ungraded`, `enrollment_adult_education`) and the staff columns
hold NULL for the same codes and have no reason column. For a per-grade
column the code `-2` means the school does not offer that grade. A NULL
there is common, and it marks an absent grade rather than a data gap.

A text column uses the letter `M` for a missing value and `N` for one
that is not applicable. This mirror writes NULL for both in
`st_leaid`, `virtual_status`, `grade_lowest_code` and
`grade_highest_code`. `school_level` keeps the labels `Not Reported`
and `Not Applicable`, because the source writes them as words there.

## Status and locale

| `status_code` | `status` | Rows |
|---|---|---:|
| 1 | `Open` | 99,259 |
| 3 | `New` | 872 |
| 6 | `Inactive` | 501 |
| 7 | `Future` | 372 |
| 5 | `Changed Boundary/Agency` | 48 |
| 4 | `Added` | 34 |
| 8 | `Reopened` | 24 |

| `locale_code` | `locale` | Rows |
|---|---|---:|
| 11 | `City: Large` | 15,439 |
| 12 | `City: Mid-size` | 6,300 |
| 13 | `City: Small` | 6,721 |
| 21 | `Suburb: Large` | 26,338 |
| 22 | `Suburb: Mid-size` | 2,914 |
| 23 | `Suburb: Small` | 1,748 |
| 31 | `Town: Fringe` | 3,121 |
| 32 | `Town: Distant` | 5,379 |
| 33 | `Town: Remote` | 3,291 |
| 41 | `Rural: Fringe` | 9,763 |
| 42 | `Rural: Distant` | 11,835 |
| 43 | `Rural: Remote` | 8,261 |

## County columns

`county_fips_ccd` is CNTY of the source layer. `county_geoid` is from a
point-in-polygon join of the school point to the
[us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json) county polygons of TIGER
2026. They differ on
0 of the 101,110 rows that have both.

| | Rows |
|---|---:|
| Both columns have a value, and the values are equal | 101,110 |
| Both columns have a value, and the values differ | 0 |
| Only `county_fips_ccd` has a value | 0 |
| Only `county_geoid` has a value | 0 |
<!-- claim-check: ccd-county-agreement
SELECT count(*) FILTER (WHERE county_fips_ccd = county_geoid) AS agree, count(*) FILTER (WHERE county_fips_ccd != county_geoid) AS disagree, count(*) FILTER (WHERE county_fips_ccd IS NOT NULL AND county_geoid IS NULL) AS ccd_only, count(*) FILTER (WHERE county_fips_ccd IS NULL AND county_geoid IS NOT NULL) AS spatial_only FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/public_schools/public_schools.parquet') HAVING agree != 101110 OR disagree != 0 OR ccd_only != 0 OR spatial_only != 0;
-->

The build measured 0 points outside all
county polygons and 0 points that matched more
than one polygon, where it kept the first match. `state_geoid` is NULL
wherever `county_geoid` is.

Use `county_geoid` for a join to another collection. The
[catalog AGENTS.md](../../AGENTS.md) lists the collections in this
catalog that have a county GEOID.

## Quirks a query will hit

- `student_teacher_ratio` is the published ratio. Its measured range is
  0.0 to 56,200, and
  216 rows hold a value above 100. A virtual or
  adult-education school can reach a ratio in the thousands.
- `students_total` includes adult education and `enrollment_total` does
  not. The source labels them 'Total Students (Includes AE)' and 'Total
  Student (Excludes AE)'.
- The source CSV also has `X` and `Y`, the same point in Web
  Mercator metres. The builder reads LONCOD and LATCOD, the degree pair,
  and drops both projected columns.
- The layer gives a male and a female count for each race and
  ethnicity group as well as the total. This mirror keeps the totals.
- The geometry is in degrees. Use `ST_Distance_Sphere` for a distance in
  metres.

## Recipes

Schools and students for each county in one state:

```sql
SELECT county_geoid, count(*) AS schools, sum(enrollment_total) AS students
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/public_schools/public_schools.parquet')
WHERE state_geoid = '29'
GROUP BY county_geoid
ORDER BY students DESC NULLS LAST
LIMIT 10;
```

The St. Louis region, by school level. The 15 GEOIDs are the counties of
the St. Louis, MO-IL Metropolitan Statistical Area:

```sql
SELECT school_level, count(*) AS schools, sum(enrollment_total) AS students
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/public_schools/public_schools.parquet')
WHERE county_geoid IN ('29510', '29189', '29183', '29099', '29071', '29219', '29113', '17163', '17119', '17133', '17027', '17005', '17013', '17083', '17117')
GROUP BY school_level
ORDER BY schools DESC;
```

Result:

| `school_level` | Schools | Students |
|---|---:|---:|
| `Elementary` | 470 | 171,365 |
| `High` | 178 | 118,710 |
| `Middle` | 162 | 83,709 |
| `Prekindergarten` | 41 | 7,738 |
| `Other` | 16 | 5,329 |
| `Not Reported` | 6 | - |
| `Secondary` | 2 | 287 |

Schools within 10 km of a point. The `bbox` filter comes first, so DuckDB
reads only the row groups near the point:

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT school_name, city, enrollment_total,
       round(ST_Distance_Sphere(geometry, ST_Point(-90.1994, 38.6270)) / 1000, 2) AS km
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/public_schools/public_schools.parquet')
WHERE bbox.xmin BETWEEN -90.4 AND -90.0 AND bbox.ymin BETWEEN 38.4 AND 38.8
  AND ST_Distance_Sphere(geometry, ST_Point(-90.1994, 38.6270)) < 10000
ORDER BY km
LIMIT 10;
```

High-poverty high schools, by the lunch-eligibility share:

```sql
SELECT school_name, city, state, enrollment_total, frl_share_pct
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/public_schools/public_schools.parquet')
WHERE school_level = 'High' AND enrollment_total >= 500
  AND frl_share_pct IS NOT NULL
ORDER BY frl_share_pct DESC, school_name
LIMIT 10;
```

## Build steps

`tools/build_ccd_schools.py` reads the layer id from the feature service
root. It then downloads the layer as CSV through the ArcGIS Hub download
API. Each code for a value that is not a count becomes NULL, and the
reason columns record why. ULOCALE splits into a code and a label. The
point comes from LONCOD and LATCOD. A point-in-polygon join against the
TIGER county polygons adds `county_geoid`. `gpio sort hilbert` then
orders the rows.

The PMTiles layer is `schools`. It has 18 attributes:
`agency_name`, `city`, `county_geoid`, `enrollment_total`, `frl_share_pct`, `grade_span`, `is_charter`, `leaid`, `locale`, `ncessch`, `school_level`, `school_name`, `school_type`, `state`, `state_geoid`, `status`, `student_teacher_ratio`, `teachers_fte`.
