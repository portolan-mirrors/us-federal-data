# Public schools

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/education/public_schools/collection.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)

Public elementary and secondary schools from the NCES
[Common Core of Data](https://nces.ed.gov/ccd/files.asp) collection for school year
2024-2025:
**101,110 rows**, one for each school in the current CCD collection, as
points. The source item says: "CCD school and agency point locations are derived from reported information about the physical location of schools and agency administrative offices." Every row has
directory columns, a grade span, a school level, a locale class,
enrollment by grade and by race, staff counts and lunch eligibility.
<!-- claim-check: ccd-row-count
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/public_schools/public_schools.parquet') HAVING n != 101110;
-->

## One row for each school

Every row is one school, keyed on `ncessch`. Rows and student membership
by `school_level`:

| `school_level` | Rows | Students |
|---|---:|---:|
| `Elementary` | 52,812 | 22,808,238 |
| `High` | 23,831 | 15,326,587 |
| `Middle` | 16,253 | 8,931,546 |
| `Other` | 4,536 | 1,943,754 |
| `Prekindergarten` | 1,631 | 217,248 |
| `Not Reported` | 1,268 | - |
| `Secondary` | 392 | 113,421 |
| `Not Applicable` | 281 | 3 |
| `Ungraded` | 98 | 1,842 |
| `Adult Education` | 8 | 0 |
<!-- claim-check: ccd-school-level-counts
SELECT school_level, count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/public_schools/public_schools.parquet') GROUP BY school_level HAVING (school_level, n) NOT IN (('Elementary', 52812), ('High', 23831), ('Middle', 16253), ('Other', 4536), ('Prekindergarten', 1631), ('Not Reported', 1268), ('Secondary', 392), ('Not Applicable', 281), ('Ungraded', 98), ('Adult Education', 8));
-->

`is_charter` is true on 8,234 rows.
<!-- claim-check: ccd-charter-count
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/public_schools/public_schools.parquet') WHERE is_charter HAVING n != 8234;
-->

## Coverage

- 99,245 rows have an `enrollment_total`, 80,413 a
  `frl_eligible` and 80,354 a `frl_share_pct`.
- The measured extent in longitude and latitude order is
  `[-174.1986, -14.3489, 145.7844, 71.3003]`. It covers the states, the District of Columbia and the
  territories the CCD collects.
- `county_geoid` is NULL on 0 rows.
  [AGENTS.md](AGENTS.md#county-columns) compares it with
  `county_fips_ccd`.

## Quick start

The largest schools by student membership:

```sql
SELECT school_name, city, state, enrollment_total
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/public_schools/public_schools.parquet')
ORDER BY enrollment_total DESC NULLS LAST, school_name
LIMIT 5;
```

Result:

| School | Place | Students |
|---|---|---:|
| `Commonwealth Charter Academy CS` | Harrisburg, PA | 29,320 |
| `TEXAS VIRTUAL ACADEMY AT HALLSVILLE` | HALLSVILLE, TX | 19,731 |
| `Ohio Virtual Academy` | Maumee, OH | 15,339 |
| `EPIC CHARTER VIRTUAL HS` | Oklahoma City, OK | 14,517 |
| `EPIC CHARTER VIRTUAL ES` | Oklahoma City, OK | 14,019 |

Schools in the St. Louis, MO-IL metropolitan counties, by level:

```sql
SELECT school_level, count(*) AS schools, sum(enrollment_total) AS students
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/public_schools/public_schools.parquet')
WHERE county_geoid IN ('29510', '29189', '29183', '29099', '29071', '29219', '29113', '17163', '17119', '17133', '17027', '17005', '17013', '17083', '17117')
GROUP BY school_level
ORDER BY schools DESC;
```

It returns 875 schools across the 15 counties of that
metropolitan area.
<!-- claim-check: ccd-st-louis-region-count
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/public_schools/public_schools.parquet') WHERE county_geoid IN ('29510', '29189', '29183', '29099', '29071', '29219', '29113', '17163', '17119', '17133', '17027', '17005', '17013', '17083', '17117') HAVING n != 875;
-->

## Suggested uses

- The [EDGE school locations page](https://nces.ed.gov/programs/edge/Geographic/SchoolLocations) says: "Geocodes for public schools and school district administrative offices are based on data reported in the NCES Common Core of Data (CCD), an annual collection of administrative data about enrollment, staffing, and program participation for schools, local education agencies (LEAs), and state education agencies (SEAs)." Use the points to measure how far a neighbourhood sits from its nearest school at one level.
- The [page of CCD data files](https://nces.ed.gov/ccd/files.asp) publishes the same collection as flat files for every school year. A reader who needs an earlier year can take this schema and read the matching CCD file.

Other uses:

- A map of schools by `school_level` or by `locale`.
- A count of charter schools for each state.
- A join to [`ipeds_institutions`](../ipeds_institutions/README.md) on
  `county_geoid`, which puts school and college coverage in one county
  side by side.

## Limitations

- The enrollment columns are counts the state education agency reported.
  The source marks a value it cannot publish with a code, and this
  mirror writes NULL for each one. A NULL is not a zero. See
  [AGENTS.md](AGENTS.md#codes-for-a-value-that-is-not-a-count).
- `student_teacher_ratio` is published, not recomputed. Its measured
  range reaches 56,200, and
  216 rows hold a value above 100. Check it before
  you average it.
- A row with `status` of 'Inactive', 'Future' or 'New' is in the file.
  Filter on `status_code` for the schools that were open.

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`public_schools.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/education/public_schools/public_schools.parquet) | 9.8 MB |
| PMTiles | [`public_schools.pmtiles`](https://data.source.coop/portolan-mirrors/us-federal-data/education/public_schools/public_schools.pmtiles) | 39.9 MB |

Row count: 101,110 (`table:row_count` in
[collection.json](collection.json)).

## Schema

| Column | Type | Description |
|---|---|---|
| `ncessch` | string | NCES school id (NCESSCH), 12 characters. The file has 101,110 distinct values in 101,110 rows. |
| `leaid` | string | NCES agency id (LEAID), 7 characters. It is the first 7 characters of `ncessch` and the join key to a school district. The file has 18,495 distinct values. |
| `st_leaid` | string | State agency id (ST_LEAID). NULL where the source is blank. |
| `school_name` | string | School name (SCH_NAME). |
| `agency_name` | string | Education agency name (LEA_NAME). |
| `survey_year` | string | School year of the collection (SURVYEAR), `2024-2025` on every row. |
| `street` | string | Street address (LSTREET1). NULL where the source is blank. |
| `street_2` | string | Second address line (LSTREET2). It has a value on 652 rows. |
| `city` | string | City (LCITY). |
| `state` | string | State or territory abbreviation (LSTATE). The column has 56 values. |
| `zip` | string | ZIP code (LZIP). |
| `phone` | string | Phone number (PHONE). |
| `school_level` | string | School level (SCHOOL_LEVEL), such as `Elementary`. The source writes `Not Reported` and `Not Applicable` as labels rather than as NULL. |
| `school_type` | string | School type (SCHOOL_TYPE_TEXT), such as `Regular School`. |
| `status_code` | int32 | School status code (STATUS). |
| `status` | string | School status label (SY_STATUS_TEXT), such as `Open`. It is the label of `status_code`. |
| `virtual_status` | string | Virtual school status (VIRTUAL). NULL where the source writes a letter code for a missing value. |
| `is_charter` | bool | Derived. True where CHARTER_TEXT is 'Yes', false where it is 'No', NULL for the letter codes. True on 8,234 rows. |
| `grade_lowest_code` | string | Lowest grade offered (GSLO), as the source code. NULL for the letter codes for a missing value. |
| `grade_highest_code` | string | Highest grade offered (GSHI), as the source code. |
| `grade_lowest` | string | Derived. `grade_lowest_code` as text, such as `Prekindergarten`. |
| `grade_highest` | string | Derived. `grade_highest_code` as text. |
| `grade_span` | string | Derived. `grade_lowest_code` and `grade_highest_code` joined with a hyphen, such as `PK-05`. The file has 112 distinct spans. NULL where either code is NULL. |
| `locale_code` | int32 | Derived. The leading digits of ULOCALE, which give the urban-centric locale code. |
| `locale` | string | Derived. The text after the hyphen in ULOCALE, such as `Suburb: Large`. |
| `county_name_ccd` | string | County name (NMCNTY). |
| `county_fips_ccd` | string | County FIPS code (CNTY), 5 characters. |
| `county_geoid` | string | Derived. County GEOID from a point-in-polygon join to the US Census TIGER county polygons of TIGER 2026. NULL for a point outside all county polygons. NULL on 0 rows. |
| `state_geoid` | string | Derived. The first two characters of `county_geoid` (state FIPS). NULL where `county_geoid` is NULL. |
| `enrollment_total` | int32 | Student membership (MEMBER), which the source labels 'Total Student (Excludes AE)'. NULL for a code of `enrollment_missing_reason`. It has a value on 99,245 rows. |
| `students_total` | int32 | Total students (TOTAL), which the source labels 'Total Students (Includes AE)'. |
| `enrollment_male` | int32 | Total male enrollment (TOTMENROL). |
| `enrollment_female` | int32 | Total female enrollment (TOTFENROL). |
| `enrollment_missing_reason` | string | Derived. The reason the source gives for a value that is not a count, read from the same source column as `enrollment_total`. NULL where `enrollment_total` gives a count. The remaining enrollment columns use their own codes, and AGENTS.md gives the measured NULL count of each. |
| `enrollment_pk` | int32 | Students reported in this grade (PK in the source). NULL for a code for a missing value, which includes the code for a grade the school does not offer. |
| `enrollment_kg` | int32 | Students reported in this grade (KG in the source). NULL for a code for a missing value, which includes the code for a grade the school does not offer. |
| `enrollment_g01` | int32 | Students reported in this grade (G01 in the source). NULL for a code for a missing value, which includes the code for a grade the school does not offer. |
| `enrollment_g02` | int32 | Students reported in this grade (G02 in the source). NULL for a code for a missing value, which includes the code for a grade the school does not offer. |
| `enrollment_g03` | int32 | Students reported in this grade (G03 in the source). NULL for a code for a missing value, which includes the code for a grade the school does not offer. |
| `enrollment_g04` | int32 | Students reported in this grade (G04 in the source). NULL for a code for a missing value, which includes the code for a grade the school does not offer. |
| `enrollment_g05` | int32 | Students reported in this grade (G05 in the source). NULL for a code for a missing value, which includes the code for a grade the school does not offer. |
| `enrollment_g06` | int32 | Students reported in this grade (G06 in the source). NULL for a code for a missing value, which includes the code for a grade the school does not offer. |
| `enrollment_g07` | int32 | Students reported in this grade (G07 in the source). NULL for a code for a missing value, which includes the code for a grade the school does not offer. |
| `enrollment_g08` | int32 | Students reported in this grade (G08 in the source). NULL for a code for a missing value, which includes the code for a grade the school does not offer. |
| `enrollment_g09` | int32 | Students reported in this grade (G09 in the source). NULL for a code for a missing value, which includes the code for a grade the school does not offer. |
| `enrollment_g10` | int32 | Students reported in this grade (G10 in the source). NULL for a code for a missing value, which includes the code for a grade the school does not offer. |
| `enrollment_g11` | int32 | Students reported in this grade (G11 in the source). NULL for a code for a missing value, which includes the code for a grade the school does not offer. |
| `enrollment_g12` | int32 | Students reported in this grade (G12 in the source). NULL for a code for a missing value, which includes the code for a grade the school does not offer. |
| `enrollment_g13` | int32 | Students reported in this grade (G13 in the source). NULL for a code for a missing value, which includes the code for a grade the school does not offer. |
| `enrollment_ungraded` | int32 | Students reported in this grade (UNGRADED in the source). NULL for a code for a missing value, which includes the code for a grade the school does not offer. |
| `enrollment_adult_education` | int32 | Students reported in this grade (ADULT_EDUCATION in the source). NULL for a code for a missing value, which includes the code for a grade the school does not offer. |
| `enrollment_american_indian_alaska_native` | int32 | Students in this race or ethnicity group, all students. NULL for a code for a missing value. |
| `enrollment_asian` | int32 | Students in this race or ethnicity group, all students. NULL for a code for a missing value. |
| `enrollment_black` | int32 | Students in this race or ethnicity group, all students. NULL for a code for a missing value. |
| `enrollment_hispanic` | int32 | Students in this race or ethnicity group, all students. NULL for a code for a missing value. |
| `enrollment_pacific_islander` | int32 | Students in this race or ethnicity group, all students. NULL for a code for a missing value. |
| `enrollment_two_or_more_races` | int32 | Students in this race or ethnicity group, all students. NULL for a code for a missing value. |
| `enrollment_white` | int32 | Students in this race or ethnicity group, all students. NULL for a code for a missing value. |
| `teachers_fte` | double | Teachers in full-time equivalents (FTE). NULL for a code for a missing value. |
| `student_teacher_ratio` | double | Student/teacher ratio (STUTERATIO) as published. It is not recomputed here. See AGENTS.md for its measured range. |
| `frl_eligible` | int32 | Students eligible for free or reduced-price lunch (TOTFRL). NULL for a code of `frl_missing_reason`. |
| `free_lunch_eligible` | int32 | Students eligible for free lunch (FRELCH). |
| `reduced_price_lunch_eligible` | int32 | Students eligible for reduced-price lunch (REDLCH). |
| `direct_certification` | int32 | Students in the direct certification total (DIRECTCERT). |
| `frl_missing_reason` | string | Derived. The reason the source gives for a value that is not a count, for `frl_eligible`. NULL where `frl_eligible` gives a count. |
| `frl_share_pct` | double | Derived. 100 * `frl_eligible` / `enrollment_total`, rounded to 1 decimal. NULL where either column is NULL or `enrollment_total` is 0. It has a value on 80,354 rows. |
| `geometry` | geometry | Derived. Point (WKB, OGC:CRS84) from LONCOD and LATCOD. NULL on 0 of 101,110 rows. |
| `bbox` | struct | Derived. GeoParquet 1.1 bounding-box covering column (xmin, ymin, xmax, ymax). For a point it repeats the coordinates. |

Generated from `table:columns` in [collection.json](collection.json); see
the [agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| School level (default) | Circles colored by `school_level` and sized by `enrollment_total`. |
| Enrollment | Circles in one color, sized by `enrollment_total`. |
| Charter schools | Only the schools where `is_charter` is true, sized by `enrollment_total`. |
| Free or reduced-price lunch share | Circles colored by `frl_share_pct` on a sequential ramp with measured quantile breaks. A grey layer shows the schools where the share is NULL. |
| Locale | Circles colored by `locale`, the urban-centric locale class, from city to remote rural. |

## Source and license

Producer: [National Center for Education Statistics](https://nces.ed.gov/ccd/).
Original source: [Common Core of Data (CCD) Public School Characteristics](https://nces.ed.gov/programs/edge/Geographic/SchoolLocations).
- [Public School Characteristics, current collection, as CSV](https://hub.arcgis.com/api/download/v1/items/5cd68dad64f641f6b847367493e92657/csv?redirect=true&layers=1)
- [Public School Characteristics - Current (ArcGIS item page)](https://nces.maps.arcgis.com/home/item.html?id=5cd68dad64f641f6b847367493e92657)
- [School_Characteristics_Current feature service](https://services1.arcgis.com/Ua5sjt3LWTPigjyD/arcgis/rest/services/School_Characteristics_Current/FeatureServer)

License: [Public domain (US government work)](https://www.law.cornell.edu/uscode/text/17/105). [Section 105 of title 17 of the US Code](https://www.law.cornell.edu/uscode/text/17/105) says: "Copyright protection under this title is not available for any work of the United States Government". NCES is part of the US Department of Education, and the source item states the same thing about this layer in its own words.

Attribution: *U.S. Department of Education, National Center for Education Statistics, Common Core of Data (CCD)*

Cite as: *U.S. Department of Education, National Center for Education Statistics, Common Core of Data (CCD), Public School Characteristics. https://nces.ed.gov/programs/edge/Geographic/SchoolLocations*

Changes from the source: the column names are in snake_case. Each code for a value that is not a count becomes NULL, and two derived columns, `enrollment_missing_reason` and `frl_missing_reason`, record the reason the source gives. The letter codes `M` and `N` in a text column become NULL. ULOCALE becomes `locale_code` and `locale`. GSLO and GSHI keep their codes and gain a text label and a `grade_span` column. CHARTER_TEXT becomes the boolean `is_charter`. The point geometry comes from LONCOD and LATCOD, and the projected `X` and `Y` columns are not kept. The layer gives a male and a female count for each race and ethnicity group as well as the total, and this mirror keeps the totals. Apart from the columns marked *Derived.* in the schema, which this catalog computes, every value appears as NCES published it.
The producer does not endorse this mirror.
