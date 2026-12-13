# Agent guide: School districts

One row for each district of the NCES EDGE composite school district
boundary file for school year 2024-2025, with the Common Core of
Data directory and membership columns joined on the agency id. The file
is GeoParquet 1.1 with WKB polygons and multipolygons in OGC:CRS84, a
`bbox` covering column and zstd compression.

Data: `https://data.source.coop/portolan-mirrors/us-federal-data/education/school_districts/school_districts.parquet`

## Keys

| Column | Use |
|---|---|
| `leaid` | NCES agency id, 7 characters. It is `GEOID` on the boundary file and `LEAID` on the characteristics service. The file has 13,368 distinct values in 13,368 rows. |
| `state_fips` | The first two characters of `leaid`. |
| `st_leaid` | The state's own agency id. It is not `leaid`. |
| `county_fips_ccd` | The county of the agency office, not of the polygon. |

`leaid` is unique in this file:
<!-- claim-check: edge-leaid-unique
SELECT leaid, count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/school_districts/school_districts.parquet') GROUP BY leaid HAVING n > 1 LIMIT 10;
-->

`education/public_schools` carries the same id in its own `leaid`
column, so a school joins to its district with
`schools.leaid = districts.leaid`. There is no shared key with
`education/private_schools`, which keys on `ppin`.

## Source and vintage

Two sources, both for school year 2024-2025:

| Source | What it gives |
|---|---|
| `EDGE_SCHOOLDISTRICT_TL25_SY2425.zip` | the polygons, the LEA code columns, the grade range and the area figures |
| NCES "School District Characteristics - Current" feature service, layer 0 | the Common Core of Data directory and membership columns for each agency id |

The boundary file declares `EPSG:4269` and
this collection declares OGC:CRS84, so the build reprojected it:
<!-- claim-check: edge-geoparquet-crs
SELECT 'https://data.source.coop/portolan-mirrors/us-federal-data/education/school_districts/school_districts.parquet' AS file WHERE NOT EXISTS (SELECT 1 FROM parquet_kv_metadata('https://data.source.coop/portolan-mirrors/us-federal-data/education/school_districts/school_districts.parquet') WHERE decode(key) = 'geo' AND json_extract_string(decode(value), '$.columns.geometry.crs.id.authority') || ':' || json_extract_string(decode(value), '$.columns.geometry.crs.id.code') = 'OGC:CRS84');
-->

`geo_year` on every row is the TIGER/Line vintage of the boundaries,
2025. The rest of this catalog joins on the
`tiger_vintage` pinned in `tools/sources.yaml`, which is one year later,
so a boundary here and a county polygon there can disagree along a line
that moved between the two vintages. The
[catalog AGENTS.md](../../AGENTS.md) explains the pinned vintage.

The temporal extent in collection.json is 2024-08-01 to 2025-07-31, school year
2024-2025. The build ran on 2026-12-13.

NCES publishes a boundary zip for a school year months before the
characteristics service carries that year's Common Core of Data columns.
On 2026-12-13, `EDGE_SCHOOLDISTRICT_TL26_SY2526.zip` was published for the next school
year while the service still reported `2024-2025`. This collection
takes the newest year both sources agree on, and `probe()` in
`tools/build_edge_sdb.py` checks both before it calls a rebuild due.

### The join between the two sources

| | Rows |
|---|---:|
| Boundary features | 13,368 |
| Characteristics rows | 13,223 |
| Agency ids in both | 13,223 |
| Boundary features with no characteristics row | 145 |
| Characteristics rows with no boundary feature | 0 |
<!-- claim-check: edge-attribute-join-coverage
SELECT count(*) FILTER (WHERE survey_year IS NULL) AS unmatched FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/school_districts/school_districts.parquet') HAVING unmatched != 145;
-->

A boundary feature with no match carries NULL in `survey_year` and in
every other Common Core of Data column. A characteristics row with no
boundary feature is not in this file; `edge:attribute_join` in
[collection.json](collection.json) lists examples of those agency ids.

## District type and MTFCC

The boundary file writes an `MTFCC` feature class code on every row, and
the codes in this file do not carry the meaning the Census TIGER
documentation gives them: `G5400` sits on the elementary districts here
rather than the unified ones. The builder therefore derives
`district_type` from which of `unsdlea`, `elsdlea`, `scsdlea` and
`sdadmlea` holds a value, and never from `mtfcc`:
<!-- claim-check: edge-district-type-from-lea-codes
SELECT leaid, district_type FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/school_districts/school_districts.parquet') WHERE district_type = 'Unified' AND unsdlea IS NULL LIMIT 10;
-->

The measured cross-tab, which `edge:mtfcc_by_district_type` in
[collection.json](collection.json) also holds:

| `mtfcc` | `district_type` | Rows |
|---|---|---:|
| `G5400` | `Elementary` | 1,971 |
| `G5410` | `Secondary` | 478 |
| `G5420` | `Unified` | 10,867 |
| `G5430` | `Administrative` | 52 |
<!-- claim-check: edge-mtfcc-cross-tab
SELECT mtfcc, district_type, count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/school_districts/school_districts.parquet') GROUP BY mtfcc, district_type HAVING (mtfcc, coalesce(district_type, 'NULL'), n) NOT IN (('G5400', 'Elementary', 1971), ('G5410', 'Secondary', 478), ('G5420', 'Unified', 10867), ('G5430', 'Administrative', 52));
-->

`district_type` is NULL on 0 rows, where no LEA code
column or more than one holds a value.

## Agency type, status and functional status

| `agency_type_code` | `agency_type` | Rows |
|---|---|---:|
| 1 | `1-Regular local school district that is NOT a component of a supervisory union` | 12,980 |
| 2 | `2-Local school district that is a component of a supervisory union` | 137 |
| 3 | `3-Supervisory union administrative center (or county superintendent's office serving the same purpose)` | 53 |
| 7 | `7-Independent Charter District` | 33 |
| 8 | `8-Other education agencies` | 16 |
| 6 | `6-Federal agency providing elementary and/or secondary level instruction` | 3 |
| 9 | `9-Specialized public school district` | 1 |

| `status` | Rows |
|---|---:|
| `1-Open` | 13,206 |
| `6-Inactive` | 12 |
| `5-Changed Boundary/Agency` | 3 |
| `3-New` | 2 |

| `funcstat` | Rows |
|---|---:|
| `E` | 13,258 |
| `F` | 110 |

## Quirks a query will hit

- The [EDGE page](https://nces.ed.gov/programs/edge/Geographic/DistrictBoundaries), read on 2026-12-13, prints these notes
  beside this school year: "Files represent the 2024-2025 school year and apply to the 2021-2025 ACS Period."
  "Pseudo-school districts represent service areas that address situations where a school district may have financial responsibility for a different grade span in a different part of the district." "New York City, Hawaii, and Puerto Rico are reported as single school districts." So one row can
  cover a whole state, and a pseudo-district row describes a service
  area rather than a governing body.
- The grade columns come from both sources. `grade_lowest_sdb` and
  `grade_highest_sdb` are LOGRADE and HIGRADE of the boundary file;
  `grade_lowest_ccd` and `grade_highest_ccd` are GSLO and GSHI of the
  directory. The two pairs agree on 10,083 of the
  13,114 rows where the directory pair has a value.
- `district_name` is the boundary file's NAME and `agency_name` is the
  directory's LEA_NAME. They are not always the same string.
- `internal_point_latitude` and `internal_point_longitude` are the
  boundary file's own point inside the polygon.
  `office_latitude` and `office_longitude` are the agency office. They
  are different points.
- `county_fips_ccd` is the county of the agency office. A district
  polygon can cross a county line, so this column does not list every
  county the district covers.
- An administrative district polygon can overlap another district's
  polygon, because the two describe different things. Filter on
  `district_type` before you treat the layer as a partition of the
  country.
- The geometry is in degrees. Use `ST_Area` on a projected copy, or the
  published `land_area_m2`, rather than the degree area.

## Recipes

Districts and students for each state:

```sql
SELECT state_fips, count(*) AS districts,
       sum(enrollment_total) AS students,
       sum(schools_operational) AS schools
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/school_districts/school_districts.parquet')
GROUP BY state_fips
ORDER BY students DESC NULLS LAST
LIMIT 10;
```

The St. Louis region, by district type. The 15 GEOIDs are the counties of
the St. Louis, MO-IL Metropolitan Statistical Area, matched on the county
of the agency office:

```sql
SELECT district_type, count(*) AS districts,
       sum(enrollment_total) AS students
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/school_districts/school_districts.parquet')
WHERE county_fips_ccd IN ('29510', '29189', '29183', '29099', '29071', '29219', '29113', '17163', '17119', '17133', '17027', '17005', '17013', '17083', '17117')
GROUP BY district_type
ORDER BY districts DESC;
```

Result:

| `district_type` | Districts | Students |
|---|---:|---:|
| `Unified` | 85 | 340,805 |
| `Elementary` | 33 | 21,497 |
| `Secondary` | 5 | 9,115 |

The district that covers one point:

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT leaid, district_name, district_type, enrollment_total
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/school_districts/school_districts.parquet')
WHERE bbox.xmin <= -90.1994 AND bbox.xmax >= -90.1994
  AND bbox.ymin <= 38.6270 AND bbox.ymax >= 38.6270
  AND ST_Contains(geometry, ST_Point(-90.1994, 38.6270));
```

Every school of one district, by joining `education/public_schools` on
`leaid`. `2929280` is the St. Louis City School District:

```sql
SELECT d.district_name, s.school_name, s.school_level, s.enrollment_total
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/school_districts/school_districts.parquet') d
JOIN read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/public_schools/public_schools.parquet') s
  ON s.leaid = d.leaid
WHERE d.leaid = '2929280'
ORDER BY s.enrollment_total DESC NULLS LAST, s.school_name
LIMIT 10;
```

The densest districts by students for each square kilometre, among those
with at least five thousand students:

```sql
SELECT district_name, state, enrollment_total, land_area_km2,
       students_per_km2
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/school_districts/school_districts.parquet')
WHERE enrollment_total >= 5000 AND students_per_km2 IS NOT NULL
ORDER BY students_per_km2 DESC
LIMIT 10;
```

## How this file was built

`tools/build_edge_sdb.py` downloads the EDGE composite boundary zip,
reads its shapefile and reprojects it to OGC:CRS84, reads every
attribute row of the characteristics service with `returnGeometry=false`
and the service's own page size, left-joins the attributes onto the
boundary features on the agency id, derives `district_type` and
`students_per_km2`, writes GeoParquet 1.1 with a `bbox` covering column
through `geopandas.to_parquet`, and reorders the rows along a Hilbert
curve with `lib.tiles.hilbert_resort`.

The PMTiles layer is `school_districts`. It has 20
attributes: `agency_name`, `agency_type`, `city`, `county_fips_ccd`, `district_name`, `district_type`, `enrollment_total`, `grade_highest_ccd`, `grade_lowest_ccd`, `land_area_km2`, `leaid`, `locale`, `locale_code`, `schools_operational`, `state`, `state_fips`, `status`, `student_teacher_ratio`, `students_per_km2`, `teachers_fte`.
