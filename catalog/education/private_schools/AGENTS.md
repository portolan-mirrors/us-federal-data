# Agent guide: private schools

One row for each school in the public-use file of the NCES Private School
Universe Survey for school year 2023-24. The file is GeoParquet 1.1
with WKB points in OGC:CRS84, a `bbox` covering column and zstd
compression.

Data: `https://data.source.coop/portolan-mirrors/us-federal-data/education/private_schools/private_schools.parquet`

## Keys

| Column | Use |
|---|---|
| `ppin` | Permanent identification number, 8 characters. The file has 22,510 distinct values in 22,510 rows. |
| `county_geoid` | County GEOID from a spatial join. See [County columns](#county-columns). |
| `state_geoid` | The first two characters of `county_geoid`. |
| `county_fips_pss` | The county code the survey itself reports (PCNTY24). |

There is no shared key with `education/public_schools`: PSS keys on
`ppin` and the Common Core of Data keys on `ncessch`. Join the two
through `county_geoid` or through geometry.

## Source and vintage

Source files for this collection:

| File | What it gives |
|---|---|
| `pss2324_pu_csv.zip` | the public-use data file, one row for each school |
| `pss2324_pu_sas.zip` | the SAS formats program and the SAS data-set program |

The builder reads the code-to-label table of every coded column out of
the SAS formats program (198 formats) and the
column descriptions out of the SAS data-set program
(359 labels), so no code list in this collection
is typed by hand. The build ran on 2026-12-13.

The temporal extent in collection.json is 2023-08-01 to 2024-07-31, school year
2023-24. The survey runs every two years.

## Frames and the weight

PSS covers a list frame and an area frame. The area frame is a sample. A
row there stands for more than one school, and `final_weight` rises
above one:

| `frame_code` | `frame` | Rows | Sum of `final_weight` |
|---|---|---:|---:|
| `LIST` | School is part of list frame | 22,324 | 28,911.0 |
| `AREA` | School is part of area frame | 186 | 1,642.4 |
<!-- claim-check: pss-frame-weight-totals
SELECT frame_code, count(*) AS n, round(sum(final_weight), 1) AS w FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/private_schools/private_schools.parquet') GROUP BY frame_code HAVING (frame_code, n, w) NOT IN (('LIST', 22324, 28911.0), ('AREA', 186, 1642.4));
-->

A count of rows gives the responding schools. For a national estimate,
sum `final_weight` in place of a row count, and weight any per-school
measure by it.

## Typology, affiliation and orientation

`affiliation` has three values and `typology` splits them into nine:

| `typology_code` | `typology` | Rows |
|---|---|---:|
| 1 | `Catholic, parochial` | 1,484 |
| 2 | `Catholic, diocesan` | 2,695 |
| 3 | `Catholic, private` | 891 |
| 4 | `Other religious, conservative Christian` | 2,646 |
| 5 | `Other relig., affiliated w/ established denomination` | 2,713 |
| 6 | `Other relig., not affiliated w/ any denomination` | 4,695 |
| 7 | `Nonsectarian, regular school` | 3,065 |
| 8 | `Nonsectarian, special program` | 2,896 |
| 9 | `Nonsectarian, special education` | 1,425 |

Most common values of `orientation`:

| `orientation` | Rows |
|---|---:|
| `Nonsectarian` | 7,386 |
| `Roman Catholic` | 5,070 |
| `Christian (no specific denomination)` | 3,282 |
| `Baptist` | 1,157 |
| `Amish` | 934 |
| `Jewish` | 819 |
| `Lutheran Church - Missouri Synod` | 760 |
| `Seventh-Day Adventist` | 568 |

`diocese` has a value only where `affiliation_code` is 1 (Catholic), on
5,070 rows:
<!-- claim-check: pss-diocese-only-catholic
SELECT ppin, affiliation FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/private_schools/private_schools.parquet') WHERE diocese IS NOT NULL AND affiliation_code != 1 LIMIT 10;
-->

## Level recodes in the source

The source includes four three-category level recodes. This mirror keeps
`LEVEL` as `level_code` and `GRADE2` as `level_4cat_code`, which adds the
class `K-Terminal`. The recodes this mirror leaves out agree with
`level_code` on these counts:

| Source column | Rows that agree | Rows that differ |
|---|---:|---:|
| `LEVEL2` | 21,666 | 844 |
| `LEVEL3` | 21,767 | 743 |
| `LEVEL4` | 21,811 | 699 |

Read the [codebook](https://nces.ed.gov/surveys/pss/pdf/codebook2023_24.pdf) for how each recode treats a
transitional grade. `pss:alternative_level_agreement` in
[collection.json](collection.json) stores these counts.

## Quirks a query will hit

- `students_k12_ug` (NUMSTUDS) counts kindergarten through grade 12 and
  ungraded. `students_total` (P305) counts prekindergarten as well. The
  counts differ on 12,683 of 22,510 rows.
  `students_total` minus `enrollment_prekindergarten` equals
  `students_k12_ug` on every row:
<!-- claim-check: pss-prekindergarten-identity
SELECT ppin, students_total, enrollment_prekindergarten, students_k12_ug FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/private_schools/private_schools.parquet') WHERE students_total - enrollment_prekindergarten != students_k12_ug LIMIT 10;
-->
- Some labels in the source format table include the survey-item formula
  that defines the class. `affiliation` reads
  `Other religious  (P430=1 and P440 ne 1)`, and each `community_type` label
  names the locale codes it groups. This mirror writes the label as the
  source does. Match on the `_code` column when you want a stable value.
- The `community_type` labels name `ULOCALE22` while the locale column
  of this collection is ULOCALE24. The source wrote the older name into
  the label and did not update it.
- `teachers_fte` is a full-time-equivalent count and
  `teachers_headcount` is a headcount. They are not the same number.
- `student_teacher_ratio` is published, not recomputed. Its measured
  range is 0.0 to 1,656.0.
- The public-use file has an imputation flag column for each survey
  item, named with the prefix `F_`. This mirror keeps the values and not
  the flags. Read the public-use file itself when you need them.
- `location_address` has a value on 3,054 rows only. The
  mailing address columns are populated on all 22,510 rows.
- The geometry is in degrees. Use `ST_Distance_Sphere` for a distance in
  metres.

## County columns

### The source's own combined county code is reversed

The public-use file gives PCNTY24, which the SAS program labels "ANSI
County Code + State Code". It writes the county code first and the state
code second, so `07301` is Jefferson County, Alabama, and the string is
not a county GEOID. This mirror keeps it as `county_code_pss_source` and
derives `county_fips_pss` from PSTANSI followed by PCNTY, the order a
GEOID uses. Both are the same five characters in the other order on
every row:
<!-- claim-check: pss-county-code-order
SELECT ppin, county_fips_pss, county_code_pss_source FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/private_schools/private_schools.parquet') WHERE county_code_pss_source != substr(county_fips_pss, 3, 3) || substr(county_fips_pss, 1, 2) LIMIT 10;
-->

`county_geoid` is from a point-in-polygon join of the school point to the
[us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json) county polygons of TIGER
2026. It differs from `county_fips_pss` on
0 of the 22,510 rows that have both.

| | Rows |
|---|---:|
| Both columns have a value, and the values are equal | 22,510 |
| Both columns have a value, and the values differ | 0 |
| Only `county_fips_pss` has a value | 0 |
| Only `county_geoid` has a value | 0 |
<!-- claim-check: pss-county-agreement
SELECT count(*) FILTER (WHERE county_fips_pss = county_geoid) AS agree, count(*) FILTER (WHERE county_fips_pss != county_geoid) AS disagree, count(*) FILTER (WHERE county_fips_pss IS NOT NULL AND county_geoid IS NULL) AS pss_only, count(*) FILTER (WHERE county_fips_pss IS NULL AND county_geoid IS NOT NULL) AS spatial_only FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/private_schools/private_schools.parquet') HAVING agree != 22510 OR disagree != 0 OR pss_only != 0 OR spatial_only != 0;
-->

The build measured 0 points outside all
county polygons and 0 points that matched more
than one polygon, where it kept the first match. `state_geoid` is NULL
wherever `county_geoid` is.

## Recipes

Private schools and students for each state, weighted:

```sql
SELECT mailing_state,
       count(*) AS rows_in_file,
       round(sum(final_weight), 1) AS weighted_schools,
       sum(students_k12_ug) AS students
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/private_schools/private_schools.parquet')
GROUP BY mailing_state
ORDER BY students DESC NULLS LAST
LIMIT 10;
```

The St. Louis region, by affiliation. The 15 GEOIDs are the counties of
the St. Louis, MO-IL Metropolitan Statistical Area:

```sql
SELECT affiliation, count(*) AS schools, sum(students_k12_ug) AS students
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/private_schools/private_schools.parquet')
WHERE county_geoid IN ('29510', '29189', '29183', '29099', '29071', '29219', '29113', '17163', '17119', '17133', '17027', '17005', '17013', '17083', '17117')
GROUP BY affiliation
ORDER BY schools DESC;
```

Result:

| `affiliation` | Schools | Students |
|---|---:|---:|
| `Catholic  (P430=1 and P440=1)` | 128 | 31,256 |
| `Other religious  (P430=1 and P440 ne 1)` | 85 | 14,582 |
| `Nonsectarian  (P430=2)` | 59 | 8,350 |

Private schools within 10 km of a point. The `bbox` filter comes first,
so DuckDB reads only the row groups near the point:

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT school_name, mailing_city, students_k12_ug,
       round(ST_Distance_Sphere(geometry, ST_Point(-90.1994, 38.6270)) / 1000, 2) AS km
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/private_schools/private_schools.parquet')
WHERE bbox.xmin BETWEEN -90.4 AND -90.0 AND bbox.ymin BETWEEN 38.4 AND 38.8
  AND ST_Distance_Sphere(geometry, ST_Point(-90.1994, 38.6270)) < 10000
ORDER BY km
LIMIT 10;
```

The largest Catholic secondary schools:

```sql
SELECT school_name, mailing_city, mailing_state, students_k12_ug, diocese
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/private_schools/private_schools.parquet')
WHERE affiliation_code = 1 AND level_code = 2
ORDER BY students_k12_ug DESC, school_name
LIMIT 10;
```

## Build steps

`tools/build_pss.py` downloads both public-use zips. It parses the SAS
formats program into a code-to-label table, and the SAS data-set program
into variable labels and format assignments. A check then confirms that
each decoded column still uses the format this builder names. The coded
columns decode against that table. The point comes from LONGITUDE24 and
LATITUDE24. A point-in-polygon join against the TIGER county polygons
adds `county_geoid`. `gpio sort hilbert` then orders the rows.

The PMTiles layer is `private_schools`. It has 18
attributes: `affiliation`, `affiliation_code`, `county_geoid`, `level`, `level_code`, `locale`, `mailing_city`, `mailing_state`, `orientation`, `ppin`, `school_name`, `size_class`, `state_geoid`, `student_teacher_ratio`, `students_k12_ug`, `teachers_fte`, `typology`, `typology_code`.
