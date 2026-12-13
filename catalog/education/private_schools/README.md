# Private schools

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/education/private_schools/collection.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)

Private schools from the NCES
[Private School Universe Survey](https://nces.ed.gov/surveys/pss/), school year
2023-24: **22,510 rows**, one for each school in the public-use
file, as points. A row gives an affiliation, a nine-category typology,
a level of instruction, the lowest and highest grade, enrollment by
grade and by race, staff counts and the school's own sampling weight.
<!-- claim-check: pss-row-count
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/private_schools/private_schools.parquet') HAVING n != 22510;
-->

## One row for each school

Every row is one school, keyed on `ppin`. Rows and students in
kindergarten through grade 12 and ungraded, by `affiliation`:

| `affiliation` | Rows | Students |
|---|---:|---:|
| `Other religious  (P430=1 and P440 ne 1)` | 10,054 | 1,611,054 |
| `Nonsectarian  (P430=2)` | 7,386 | 835,773 |
| `Catholic  (P430=1 and P440=1)` | 5,070 | 1,376,872 |
<!-- claim-check: pss-affiliation-counts
SELECT affiliation, count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/private_schools/private_schools.parquet') GROUP BY affiliation HAVING (affiliation, n) NOT IN (('Other religious  (P430=1 and P440 ne 1)', 10054), ('Nonsectarian  (P430=2)', 7386), ('Catholic  (P430=1 and P440=1)', 5070));
-->

By `level`:

| `level` | Rows | Students |
|---|---:|---:|
| `Elementary` | 13,381 | 1,583,115 |
| `Combined elementary and secondary` | 7,049 | 1,693,740 |
| `Secondary` | 2,080 | 546,844 |

## Coverage

- The file has 22,510 distinct `ppin` values and reports
  3,823,699 students in kindergarten through grade 12 and
  ungraded.
- The measured extent in longitude and latitude order is
  `[-159.7130, 19.4908, -67.3887, 64.8741]`.
- `county_geoid` is NULL on 0 rows.
  [AGENTS.md](AGENTS.md#county-columns) compares it with
  `county_fips_pss`.
- `diocese` has a value on 5,070 rows, the Catholic schools.

## Quick start

The largest private schools by enrollment:

```sql
SELECT school_name, mailing_city, mailing_state, students_k12_ug
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/private_schools/private_schools.parquet')
ORDER BY students_k12_ug DESC NULLS LAST, school_name
LIMIT 5;
```

Result:

| School | Place | Students |
|---|---|---:|
| `UTA OF KIRYAS JOEL, KAHAN` | MONROE, NY | 9,214 |
| `THE KEYSTONE SCHOOL` | RESTON, VA | 8,873 |
| `ISEA INTERNATIONAL` | NEWPORT BEACH, CA | 7,818 |
| `CAREER ONLINE HIGH SCHOOL` | POMPANO BEACH, FL | 6,353 |
| `SHERI TORAH V'YOEL MOSHE` | MONROE, NY | 5,075 |

Private schools in the St. Louis, MO-IL metropolitan counties, by
affiliation:

```sql
SELECT affiliation, count(*) AS schools, sum(students_k12_ug) AS students
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/private_schools/private_schools.parquet')
WHERE county_geoid IN ('29510', '29189', '29183', '29099', '29071', '29219', '29113', '17163', '17119', '17133', '17027', '17005', '17013', '17083', '17117')
GROUP BY affiliation
ORDER BY schools DESC;
```

It returns 272 schools across the 15 counties of that
metropolitan area.
<!-- claim-check: pss-st-louis-region-count
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/private_schools/private_schools.parquet') WHERE county_geoid IN ('29510', '29189', '29183', '29099', '29071', '29219', '29113', '17163', '17119', '17133', '17027', '17005', '17013', '17083', '17117') HAVING n != 272;
-->

## Suggested uses

- The [PSS overview](https://nces.ed.gov/surveys/pss/) states the two purposes of the collection: "a) to generate biennial data on the total number of private schools, teachers, and students; and b) to build an accurate and complete list of private schools to serve as a sampling frame for NCES surveys of private schools." Use `final_weight` for the first purpose and the school rows for the second.
- The same page defines a private school as one that is "not supported primarily by public funds". It adds that such a school "provides classroom instruction for one or more of grades K–12 or comparable ungraded levels, and has one or more teachers." Read both clauses before you compare this collection with a state registry that counts home-school support organizations.

Other uses: a map of private schools by affiliation or typology, a count
of private and public schools in one county by joining
[`public_schools`](../public_schools/README.md) on `county_geoid`, and a
measure of private-school capacity next to district enrollment from
[`school_districts`](../school_districts/README.md).

## Limitations

- A national total needs `final_weight`. The survey samples the area
  frame, so one row there stands for more than one school. See
  [AGENTS.md](AGENTS.md#the-two-frames-and-the-weight).
- `students_k12_ug` leaves out prekindergarten and `students_total`
  counts it. They differ on 12,683 rows.
- The survey runs every two years, so the next collection is two school
  years after this one.

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`private_schools.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/education/private_schools/private_schools.parquet) | 2.3 MB |
| PMTiles | [`private_schools.pmtiles`](https://data.source.coop/portolan-mirrors/us-federal-data/education/private_schools/private_schools.pmtiles) | 9.6 MB |

Row count: 22,510 (`table:row_count` in
[collection.json](collection.json)).

## Schema

| Column | Type | Description |
|---|---|---|
| `ppin` | string | Permanent identification number of the school (PPIN), 8 characters. The file has 22,510 distinct values in 22,510 rows. |
| `school_name` | string | `School Name` (PINST). |
| `mailing_address` | string | `Mailing Address` (PADDRS). |
| `mailing_city` | string | `Mailing City` (PCITY). |
| `mailing_state` | string | `Mailing State Postal Code` (PSTABB). |
| `mailing_zip` | string | `Mailing Zip Code` (PZIP). |
| `phone` | string | `School phone number` (PPHONE). |
| `location_address` | string | Street address of the school building (PL_ADD). It has a value on 3,054 rows, where the source gives one that differs from the mailing address. |
| `location_city` | string | `Location City` (PL_CIT). |
| `location_state` | string | `Location State Postal Code` (PL_STABB). |
| `location_zip` | string | `Location Zip Code` (PL_ZIP). |
| `state_fips` | string | `ANSI State Code (physical location of school)` (PSTANSI). |
| `county_fips_pss` | string | Derived. The state ANSI code (PSTANSI) followed by the county ANSI code (PCNTY), 5 characters, in the order a county GEOID uses. |
| `county_code_pss_source` | string | The source's own combined code (PCNTY24), which writes the county code before the state code. It is not a county GEOID. See AGENTS.md. |
| `county_name_pss` | string | `County Name` (PCNTNM). |
| `congressional_district` | string | `118th Congressional District` (STCD24). |
| `state_leg_lower` | string | `State Legislative District - Lower` (SLDLST24). |
| `state_leg_upper` | string | `State Legislative District - Upper` (SLDUST24). |
| `region_code` | int32 | `Census Region` (REGION). |
| `region` | string | Derived. `region_code` decoded with the SAS format table of the source. Values: `Northeast` (1), `Midwest` (2), `South` (3), `West` (4). |
| `locale_code` | int32 | `Urban-centric Locale Code` (ULOCALE24). |
| `locale` | string | Derived. `locale_code` decoded with the SAS format table of the source. Values: `City, Large` (11), `City, Midsize` (12), `City, Small` (13), `Suburb, Large` (21), `Suburb, Midsize` (22), `Suburb, Small` (23), `Town, Fringe` (31), `Town, Distant` (32), `Town, Remote` (33), `Rural, Fringe` (41), `Rural, Distant` (42), `Rural, Remote` (43). |
| `community_type_code` | int32 | `Urban-centric Community Type` (UCOMMTYP). |
| `community_type` | string | Derived. `community_type_code` decoded with the SAS format table of the source. Values: `City   (ULOCALE22 = 11, 12, 13)` (1), `Suburb  (ULOCALE22= 21, 22, 23)` (2), `Town  (ULOCALE22= 31, 32, 33)` (3), `Rural  (ULOCALE22 = 41, 42, 43)` (4). |
| `grade_lowest_code` | int32 | `2023-24 Lowest Grade Level Recode` (LOGR2024). |
| `grade_lowest` | string | Derived. `grade_lowest_code` decoded with the SAS format table of the source. Values: `All Ungraded` (1), `Lowest grade in school is prekindergarten` (2), `Lowest grade in school is kindergarten` (3), `Lowest grade in school is transitional kindergarten` (4), `Lowest grade in school is transitional first grade` (5), `Lowest grade in school is 1st grade` (6), `Lowest grade in school is 2nd grade` (7), `Lowest grade in school is 3rd grade` (8), `Lowest grade in school is 4th grade` (9), `Lowest grade in school is 5th grade` (10), `Lowest grade in school is 6th grade` (11), `Lowest grade in school is 7th grade` (12), `Lowest grade in school is 8th grade` (13), `Lowest grade in school is 9th grade` (14), `Lowest grade in school is 10th grade` (15), `Lowest grade in school is 11th grade` (16), `Lowest grade in school is 12th grade` (17). |
| `grade_highest_code` | int32 | `2023-24 Highest Grade Level Recode` (HIGR2024). |
| `grade_highest` | string | Derived. `grade_highest_code` decoded with the SAS format table of the source. Values: `All Ungraded` (1), `Highest grade in school is prekindergarten` (2), `Highest grade in school is kindergarten` (3), `Highest grade in school is transitional kindergarten` (4), `Highest grade in school is transitional first grade` (5), `Highest grade in school is 1st grade` (6), `Highest grade in school is 2nd grade` (7), `Highest grade in school is 3rd grade` (8), `Highest grade in school is 4th grade` (9), `Highest grade in school is 5th grade` (10), `Highest grade in school is 6th grade` (11), `Highest grade in school is 7th grade` (12), `Highest grade in school is 8th grade` (13), `Highest grade in school is 9th grade` (14), `Highest grade in school is 10th grade` (15), `Highest grade in school is 11th grade` (16), `Highest grade in school is 12th grade` (17). |
| `level_code` | int32 | `Level of Instruction (Three Categories)` (LEVEL). |
| `level` | string | Derived. `level_code` decoded with the SAS format table of the source. Values: `Elementary` (1), `Secondary` (2), `Combined elementary and secondary` (3). |
| `level_4cat_code` | int32 | `Level of Instruction (Four Categories)` (GRADE2). |
| `level_4cat` | string | Derived. `level_4cat_code` decoded with the SAS format table of the source. Values: `K-Terminal` (0), `Elementary/Middle` (1), `Secondary/High` (2), `Combined/Other` (3). |
| `size_class_code` | int32 | `Size of School (K-12, UG)` (SIZE). |
| `size_class` | string | Derived. `size_class_code` decoded with the SAS format table of the source. Values: `Less than 50 students` (1), `50-149 students` (2), `150-299 students` (3), `300-499 students` (4), `500-749 students` (5), `750 students or more` (6). |
| `affiliation_code` | int32 | `Affiliation` (RELIG). |
| `affiliation` | string | Derived. `affiliation_code` decoded with the SAS format table of the source. Values: `Catholic  (P430=1 and P440=1)` (1), `Other religious  (P430=1 and P440 ne 1)` (2), `Nonsectarian  (P430=2)` (3). |
| `orientation_code` | int32 | `School Orientation` (ORIENT). |
| `orientation` | string | Derived. `orientation_code` decoded with the SAS format table of the source. Values: `Roman Catholic` (1), `African Methodist Episcopal` (2), `Amish` (3), `Assembly of God` (4), `Baptist` (5), `Brethren` (6), `Calvinist` (7), `Christian (no specific denomination)` (8), `Church of Christ` (9), `Church of God` (10), `Church of God in Christ` (11), `Church of the Nazarene` (12), `Disciples of Christ` (13), `Episcopal` (14), `Friends` (15), `Greek Orthodox` (16), `Islamic` (17), `Jewish` (18), `Latter Day Saints` (19), `Lutheran Church - Missouri Synod` (20), `Evangelical Lutheran Church in America` (21), `Wisconsin Evangelical Lutheran Synod` (22), `Other Lutheran` (23), `Mennonite` (24), `Methodist` (25), `Pentecostal` (26), `Presbyterian` (27), `Seventh-Day Adventist` (28), `Other` (29), `Nonsectarian` (30). |
| `typology_code` | int32 | `School Typology` (TYPOLOGY). |
| `typology` | string | Derived. `typology_code` decoded with the SAS format table of the source. Values: `Catholic, parochial` (1), `Catholic, diocesan` (2), `Catholic, private` (3), `Other religious, conservative Christian` (4), `Other relig., affiliated w/ established denomination` (5), `Other relig., not affiliated w/ any denomination` (6), `Nonsectarian, regular school` (7), `Nonsectarian, special program` (8), `Nonsectarian, special education` (9). |
| `interview_method_code` | int32 | `Method of Interview` (CSOURCE). |
| `interview_method` | string | Derived. `interview_method_code` decoded with the SAS format table of the source. Values: `Mail` (1), `Internet` (2), `Regional Office follow-up` (3), `CATI (computer-assisted telephone interview)` (4). |
| `frame_code` | string | `Universe frame to which  school belongs` (FRAME). |
| `frame` | string | Derived. `frame_code` decoded with the SAS format table of the source. |
| `diocese_code` | string | `Diocese or archdiocese for Catholic schools` (DIOCESE). |
| `diocese` | string | Derived. `diocese_code` decoded with the SAS format table of the source. |
| `county_geoid` | string | Derived. County GEOID from a point-in-polygon join to the US Census TIGER county polygons of TIGER 2026. NULL for a point outside all county polygons. NULL on 0 rows. |
| `state_geoid` | string | Derived. The first two characters of `county_geoid` (state FIPS). NULL where `county_geoid` is NULL. |
| `students_k12_ug` | int32 | Students in kindergarten through grade 12 and ungraded (NUMSTUDS). It does not count prekindergarten. |
| `students_total` | int32 | Total student enrollment (P305), which counts prekindergarten as well. |
| `students_male` | int32 | `Number of Male Students (K-12, UG)` (MALES). |
| `students_kindergarten` | int32 | `Total Number of Kindergarten Students` (S_KG). |
| `enrollment_ungraded` | int32 | `4A Ungraded Enrollment` (P140). |
| `enrollment_prekindergarten` | int32 | `4B Nursery/Prekindergarten Enrollment` (P150). |
| `enrollment_kindergarten` | int32 | `4C Kindergarten Enrollment` (P160). |
| `enrollment_transitional_kindergarten` | int32 | `4D Transitional Kindergarten Enrollment` (P170). |
| `enrollment_transitional_first` | int32 | `4E Transitional First Grade Enrollment` (P180). |
| `enrollment_g01` | int32 | `4F First Grade Enrollment` (P190). |
| `enrollment_g02` | int32 | `4G Second Grade Enrollment` (P200). |
| `enrollment_g03` | int32 | `4H Third Grade Enrollment` (P210). |
| `enrollment_g04` | int32 | `4I Fourth Grade Enrollment` (P220). |
| `enrollment_g05` | int32 | `4J Fifth Grade Enrollment` (P230). |
| `enrollment_g06` | int32 | `4K Sixth Grade Enrollment` (P240). |
| `enrollment_g07` | int32 | `4L Seventh Grade Enrollment` (P250). |
| `enrollment_g08` | int32 | `4M Eighth Grade Enrollment` (P260). |
| `enrollment_g09` | int32 | `4N Ninth Grade Enrollment` (P270). |
| `enrollment_g10` | int32 | `4O Tenth Grade Enrollment` (P280). |
| `enrollment_g11` | int32 | `4P Eleventh Grade Enrollment` (P290). |
| `enrollment_g12` | int32 | `4Q Twelfth Grade Enrollment` (P300). |
| `students_hispanic` | int32 | `6A Hispanic or Latino Students` (P320). |
| `students_white` | int32 | `6B White Students` (P330). |
| `students_black` | int32 | `6C Black Students` (P325). |
| `students_asian` | int32 | `6D Asian Students` (P316). |
| `students_pacific_islander` | int32 | `6E Native Hawaiian/Pacific Islander Students` (P318). |
| `students_american_indian_alaska_native` | int32 | `6F American Indian/Alaska Native Students` (P310). |
| `students_two_or_more_races` | int32 | `6G Students of Two or More Races` (P332). |
| `teachers_fte` | double | Teachers in full-time equivalents (NUMTEACH). |
| `teachers_headcount` | int32 | Teachers as a headcount (P410). It is not `teachers_fte`. |
| `student_teacher_ratio` | double | Student/teacher ratio (STTCH_RT) as published. It is not recomputed here. |
| `school_day_hours` | double | `Length of School Day in Hours` (TOTHRS). |
| `final_weight` | double | Final sampling weight of the school (PFNLWT). A national total needs this weight. See AGENTS.md. |
| `geometry` | geometry | Derived. Point (WKB, OGC:CRS84) from LONGITUDE24 and LATITUDE24. NULL on 0 of 22,510 rows. |
| `bbox` | struct | Derived. GeoParquet 1.1 bounding-box covering column (xmin, ymin, xmax, ymax). For a point it repeats the coordinates. |

Generated from `table:columns` in [collection.json](collection.json); see
the [agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Affiliation (default) | Circles colored by `affiliation_code` (Catholic, other religious, nonsectarian) and sized by `students_k12_ug`. |
| Enrollment | Circles in one color, sized by `students_k12_ug`. |
| Level of instruction | Circles colored by `level_code`, the three-category level recode of the source. |
| Typology | Circles colored by `typology_code`, the nine-category typology that splits each affiliation further. |
| Student teacher ratio | Circles colored by `student_teacher_ratio` on a sequential ramp with measured quantile breaks. A grey layer shows the schools where the ratio is NULL. |

## Source and license

Producer: [National Center for Education Statistics](https://nces.ed.gov/surveys/pss/).
Original source: [Private School Universe Survey (PSS)](https://nces.ed.gov/surveys/pss/).
- [PSS 2023-24 public-use data file, CSV](https://nces.ed.gov/surveys/pss/zip/pss2324_pu_csv.zip)
- [PSS 2023-24 public-use SAS programs](https://nces.ed.gov/surveys/pss/zip/pss2324_pu_sas.zip)
- [PSS 2023-24 public-use data file codebook](https://nces.ed.gov/surveys/pss/pdf/codebook2023_24.pdf)

License: [Public domain (US government work)](https://www.law.cornell.edu/uscode/text/17/105). [Section 105 of title 17 of the US Code](https://www.law.cornell.edu/uscode/text/17/105) says: "Copyright protection under this title is not available for any work of the United States Government". NCES is part of the US Department of Education. This is the public-use file, which NCES publishes for general use.

Attribution: *U.S. Department of Education, National Center for Education Statistics, Private School Universe Survey (PSS)*

Cite as: *U.S. Department of Education, National Center for Education Statistics, Private School Universe Survey (PSS), 2023-24. https://nces.ed.gov/surveys/pss/*

Changes from the source: the column names are in snake_case. Each coded column keeps its source code in a `_code` column and gains a text column decoded from the SAS format table that comes with the file. The point geometry comes from LONGITUDE24 and LATITUDE24, and those two columns are not kept. `county_fips_pss` is built from PSTANSI followed by PCNTY, the order a county GEOID uses; the source's own combined code PCNTY24 writes the county before the state and is kept as `county_code_pss_source`. The file keeps one of the source's four three-category level recodes, plus the four-category recode, and AGENTS.md states how far the others agree. The replicate weights REPW1 through REPW88, the per-item imputation flag columns with the prefix `F_`, the raw survey-item columns behind each recode and the NCES-computed race percentage columns are not kept, and the counts behind those percentages are. Apart from the columns marked *Derived.* in the schema, which this catalog computes, every value appears as NCES published it.
The producer does not endorse this mirror.
