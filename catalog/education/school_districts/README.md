# School districts

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/education/school_districts/collection.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)

Boundaries of the US public school districts, from the NCES
[EDGE composite boundary file](https://nces.ed.gov/programs/edge/Geographic/DistrictBoundaries) for school
year 2024-2025: **13,368 rows**, one for each district, as
polygons. The Common Core of Data directory and membership columns sit
on the same row, joined on the seven-character agency id. One query then
reports where a district lies and how many students it enrolls.
<!-- claim-check: edge-row-count
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/school_districts/school_districts.parquet') HAVING n != 13368;
-->

## One row for each district

Every row is one district of the boundary file, keyed on `leaid`. Rows
and student membership by `district_type`:

| `district_type` | Rows | Students |
|---|---:|---:|
| `Unified` | 10,867 | 42,115,634 |
| `Elementary` | 1,971 | 2,198,619 |
| `Secondary` | 478 | 1,060,364 |
| `Administrative` | 52 | -104 |
<!-- claim-check: edge-district-type-counts
SELECT district_type, count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/school_districts/school_districts.parquet') WHERE district_type IS NOT NULL GROUP BY district_type HAVING (district_type, n) NOT IN (('Unified', 10867), ('Elementary', 1971), ('Secondary', 478), ('Administrative', 52));
-->

`district_type` comes from the LEA code column with a value, never from
`mtfcc`. [AGENTS.md](AGENTS.md#district-type-and-mtfcc) gives the
measured cross-tab and the reason.

## Coverage

- 13,223 of the 13,368 boundary features
  matched a characteristics row. 145
  did not, and those rows have NULL in every Common Core of Data column.
  0 characteristics rows had no
  boundary feature and are not in this file.
- 13,223 rows have an `enrollment_total`. They report
  45,374,513 students in 89,709
  operational schools.
- The measured extent in longitude and latitude order is
  `[-179.1686, -14.5487, 179.7487, 71.3896]`.
- The file covers 56 state-level FIPS codes.

## Quick start

The largest districts by student membership:

```sql
SELECT district_name, state, enrollment_total, schools_operational
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/school_districts/school_districts.parquet')
ORDER BY enrollment_total DESC NULLS LAST, district_name
LIMIT 5;
```

Result:

| District | State | Students | Schools |
|---|---|---:|---:|
| `Los Angeles Unified School District` | CA | 408,026 | 784 |
| `Dade County School District` | FL | 333,233 | 530 |
| `Chicago Public School District 299` | IL | 324,130 | 643 |
| `Clark County School District` | NV | 301,697 | 379 |
| `Broward County School District` | FL | 243,553 | 325 |

The largest districts whose agency office sits in a St. Louis, MO-IL
metropolitan county:

```sql
SELECT district_name, county_name_ccd, enrollment_total
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/school_districts/school_districts.parquet')
WHERE county_fips_ccd IN ('29510', '29189', '29183', '29099', '29071', '29219', '29113', '17163', '17119', '17133', '17027', '17005', '17013', '17083', '17117')
  AND enrollment_total IS NOT NULL
ORDER BY enrollment_total DESC, district_name
LIMIT 5;
```

Result:

| District | County | Students |
|---|---|---:|
| `Rockwood R-VI School District` | St. Louis County | 19,597 |
| `Wentzville R-IV School District` | St. Charles County | 17,973 |
| `St. Louis City School District` | St. Louis city | 17,933 |
| `Francis Howell R-III School District` | St. Charles County | 17,047 |
| `Parkway C-2 School District` | St. Louis County | 16,759 |

That filter returns 123 districts across the 15 counties
of that metropolitan area.
<!-- claim-check: edge-st-louis-region-count
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/school_districts/school_districts.parquet') WHERE county_fips_ccd IN ('29510', '29189', '29183', '29099', '29071', '29219', '29113', '17163', '17119', '17133', '17027', '17005', '17013', '17083', '17117') HAVING n != 123;
-->

## Suggested uses

- The [EDGE page for district boundaries](https://nces.ed.gov/programs/edge/Geographic/DistrictBoundaries) says: "The Census Bureau collects school district boundaries for NCES to support spatial analytic needs and to develop a broad collection of district-level demographic estimates." Use the polygons to find the district that serves an address, then read the enrollment columns on the same row.
- The [page of CCD data files](https://nces.ed.gov/ccd/files.asp) publishes the district directory and membership files for every school year. A reader who needs an earlier year can take this schema and read the matching CCD file.

Other uses:

- A point-in-polygon lookup of the district that covers an address.
- A map of `students_per_km2`, which separates a dense urban district
  from a large rural one.
- A join to [`public_schools`](../public_schools/README.md) on `leaid`,
  which lists every school of one district.

## Limitations

- A district polygon can cross a county line. `county_fips_ccd` gives
  the county of the agency office alone. Use a spatial join to list the
  counties under one polygon.
- The boundary file and the attributes both describe school year
  2024-2025. The boundary geography is TIGER/Line
  2025, one vintage behind the
  `tiger_vintage` the rest of this catalog joins on. See
  [AGENTS.md](AGENTS.md#source-and-vintage).
- `student_teacher_ratio` is published, not recomputed.

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`school_districts.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/education/school_districts/school_districts.parquet) | 149.4 MB |
| PMTiles | [`school_districts.pmtiles`](https://data.source.coop/portolan-mirrors/us-federal-data/education/school_districts/school_districts.pmtiles) | 12.0 MB |

Row count: 13,368 (`table:row_count` in
[collection.json](collection.json)).

## Schema

| Column | Type | Description |
|---|---|---|
| `leaid` | string | NCES agency id, 7 characters (GEOID on the boundary file, LEAID on the characteristics service). It is the join key to `education/public_schools`. The file has 13,368 distinct values in 13,368 rows. |
| `district_name` | string | District name (NAME on the boundary file). |
| `state_fips` | string | State FIPS code (STATEFP), 2 characters. It is the first two characters of `leaid`. |
| `unsdlea` | string | Unified school district LEA code (UNSDLEA). NULL for a district of another type. |
| `elsdlea` | string | Elementary school district LEA code (ELSDLEA). |
| `scsdlea` | string | Secondary school district LEA code (SCSDLEA). |
| `sdadmlea` | string | Administrative school district LEA code (SDADMLEA). |
| `district_type` | string | Derived. The type named by whichever of the four LEA code columns holds a value. Not read from MTFCC, whose codes in this file do not follow the Census TIGER meaning. See AGENTS.md. |
| `grade_lowest_sdb` | string | Lowest grade of the district on the boundary file (LOGRADE). |
| `grade_highest_sdb` | string | Highest grade of the district on the boundary file (HIGRADE). |
| `grade_lowest_ccd` | string | Lowest grade the CCD directory reports (GSLO). NULL where the source writes a letter code for a missing value. |
| `grade_highest_ccd` | string | Highest grade the CCD directory reports (GSHI). |
| `mtfcc` | string | MTFCC feature class code as the boundary file writes it. AGENTS.md gives the measured cross-tab against `district_type`. |
| `sdtyp` | string | School district type flag (SDTYP). It has a value on 238 rows. |
| `funcstat` | string | Functional status (FUNCSTAT). |
| `land_area_m2` | double | Land area in square metres (ALAND). |
| `water_area_m2` | double | Water area in square metres (AWATER). |
| `land_area_km2` | double | Derived. `land_area_m2` divided by one million, rounded to 3 decimals. |
| `internal_point_latitude` | double | Latitude of the boundary file's own internal point (INTPTLAT). It is inside the polygon and is not the office location. |
| `internal_point_longitude` | double | Longitude of the internal point (INTPTLON). |
| `geo_year` | string | Geography year of the boundary file (GEO_YEAR), the TIGER/Line vintage the boundaries come from. |
| `boundary_school_year` | string | School year of the boundary file (SCHOOLYEAR). |
| `survey_year` | string | School year of the CCD attributes (SURVYEAR). NULL on the 145 rows with no characteristics match. |
| `state_name` | string | State name from the characteristics service (STATENAME). |
| `st_leaid` | string | State agency id (ST_LEAID). It is not `leaid`. |
| `agency_name` | string | Agency name the CCD directory reports (LEA_NAME). It can differ from `district_name`. |
| `street` | string | Agency street address (LSTREET1). |
| `street_2` | string | Second address line (LSTREET2). |
| `city` | string | Agency city (LCITY). |
| `state` | string | Agency state abbreviation (LSTATE). |
| `zip` | string | Agency ZIP code (LZIP). |
| `phone` | string | Agency phone number (PHONE). |
| `agency_type_code` | int32 | Agency type code (LEA_TYPE). |
| `agency_type` | string | Agency type label (LEA_TYPE_TEXT), such as `Regular local school district that is NOT a component of a supervisory union`. |
| `status` | string | Agency status label (SY_STATUS_TEXT), such as `Open`. |
| `locale_code` | int32 | Derived. The digits at the start of LOCALE_TEXT, the urban-centric locale code. |
| `locale` | string | Derived. The text after the hyphen in LOCALE_TEXT, such as `Rural: Distant`. |
| `county_name_ccd` | string | County name the CCD directory reports (CONAME). |
| `county_fips_ccd` | string | County FIPS code the CCD directory reports (COID), 5 characters. It gives the county of the agency office. A polygon can reach into other counties too. |
| `schools_operational` | int32 | Operational schools in the district (SCH). |
| `enrollment_total` | int32 | Student membership (MEMBER), which the source labels 'Total Students (Excludes AE)'. It has a value on 13,223 rows. |
| `teachers_fte` | double | Teachers in full-time equivalents (TOTTCH). |
| `student_teacher_ratio` | double | Pupil/teacher ratio (STUTERATIO) as published. It is not recomputed here. |
| `office_latitude` | double | Latitude of the agency office (Lat). |
| `office_longitude` | double | Longitude of the agency office (Long). |
| `students_per_km2` | double | Derived. `enrollment_total` divided by `land_area_km2`, rounded to 2 decimals. NULL where either is NULL or the land area is 0. |
| `geometry` | geometry | District boundary polygon or multipolygon (WKB, OGC:CRS84), reprojected from the boundary file's own NAD83. |
| `bbox` | struct | Derived. GeoParquet 1.1 bounding-box covering column (xmin, ymin, xmax, ymax). |

Generated from `table:columns` in [collection.json](collection.json); see
the [agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| District type (default) | Districts colored by `district_type`: unified, elementary, secondary or administrative. |
| Enrollment | Districts colored by `enrollment_total` on a sequential ramp with measured quantile breaks. |
| Students per square kilometre | Districts colored by `students_per_km2`, which separates a dense urban district from a large rural one. |
| Student teacher ratio | Districts colored by `student_teacher_ratio` on a sequential ramp with measured quantile breaks. |
| Locale | Districts colored by `locale`, the urban-centric locale class of the agency, from city to remote rural. |

## Source and license

Producer: [National Center for Education Statistics](https://nces.ed.gov/programs/edge/).
Original source: [EDGE boundaries for school districts, with CCD district characteristics](https://nces.ed.gov/programs/edge/Geographic/DistrictBoundaries).
- [EDGE composite boundary file for school districts, 2024-25](https://nces.ed.gov/programs/edge/data/EDGE_SCHOOLDISTRICT_TL25_SY2425.zip)
- [School District Characteristics - Current (ArcGIS item page)](https://nces.maps.arcgis.com/home/item.html?id=87e37a1b882a4c6999c2892d1ce6c465)
- [School_District_Characteristics_Current feature service](https://services1.arcgis.com/Ua5sjt3LWTPigjyD/arcgis/rest/services/School_District_Characteristics_Current/FeatureServer)

License: [Public domain (US government work)](https://www.law.cornell.edu/uscode/text/17/105). [Section 105 of title 17 of the US Code](https://www.law.cornell.edu/uscode/text/17/105) says: "Copyright protection under this title is not available for any work of the United States Government". NCES is part of the US Department of Education.

Attribution: *U.S. Department of Education, National Center for Education Statistics, EDGE school district boundaries and Common Core of Data (CCD)*

Cite as: *U.S. Department of Education, National Center for Education Statistics, Education Demographic and Geographic Estimates (EDGE), Composite School District Boundaries, and Common Core of Data (CCD), 2024-25. https://nces.ed.gov/programs/edge/Geographic/DistrictBoundaries*

Changes from the source: the two sources are joined on the agency id, which the boundary file calls GEOID and the characteristics service calls LEAID. The column names are in snake_case. The geometry is reprojected from the boundary file's own NAD83 to OGC:CRS84. `district_type` is derived from the LEA code column with a value, because the MTFCC codes in this file do not follow the meaning the Census TIGER documentation gives them. `land_area_km2` and `students_per_km2` are computed from the published area and membership. A letter code for a missing value in a text column becomes NULL. The columns the boundary file adds for drawing software, and the service's own shape area and shape length, are not kept. Apart from the columns marked *Derived.* in the schema, which this catalog computes, every value appears as NCES published it.
The producer does not endorse this mirror.
