# Agent guide: PLACES ZCTA

One row per ZIP Code Tabulation Area (ZCTA). The main table has no geometry column. The
[Health agent guide](../AGENTS.md) holds what the four PLACES tables
share: the [measure ids](../AGENTS.md#measure-ids), the
[column suffixes](../AGENTS.md#column-suffixes), the
[confidence-interval recipe](../AGENTS.md#confidence-intervals), the
[NULL rule](../AGENTS.md#null-values), the
[coordinate caution](../AGENTS.md#coordinates) and how the
tables are built.

Data: `https://data.source.coop/portolan-mirrors/us-federal-data/health/places_zcta/places_zcta.parquet`

## Keys

| Column | Use |
|---|---|
| `geoid` | Joins to US Census TIGER/Line `zcta` GEOID at the pinned vintage (2026). |

## Source handling

- The source field `zcta5` is `geoid`.
- The source dataset has no state, county or name field, so this table has none.
- The source dataset has no age-adjusted column, so this table has no `_adjprev` and no `_adj95ci` column.

## Coordinates and CRS (measured)

`places_zcta_points.parquet` (`points` asset) has `Point` geometry. The file declares CRS EPSG:4326 (WGS 84).
<!-- claim-check: places-asset-crs
SELECT 'crs' WHERE NOT EXISTS (
  SELECT 1 FROM parquet_kv_metadata('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_zcta/places_zcta_points.parquet')
  WHERE decode(key) = 'geo' AND json_extract_string(decode(value), '$.columns.geometry.crs.id.code') = '4326');
-->

The `points` asset has one row for each row of the main table. Its point is (`point_lon`, `point_lat`) of the same `geoid`. `total_population`, `diabetes_crudeprev`, `mhlth_crudeprev`, `access2_crudeprev` and `foodinsecu_crudeprev` hold the values of the main table, and `ci_width` is the upper bound minus the lower bound of `diabetes_crude95ci`.
<!-- claim-check: places-asset-equals-table
SELECT 'row count' FROM (SELECT (SELECT count(*) FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_zcta/places_zcta_points.parquet')) AS a, (SELECT count(*) FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_zcta/places_zcta.parquet')) AS t) WHERE a != t
UNION ALL
SELECT geoid FROM (
  SELECT geoid, total_population, diabetes_crudeprev, mhlth_crudeprev, access2_crudeprev, foodinsecu_crudeprev, CAST(CAST(regexp_extract(diabetes_crude95ci, ',\s*([\-0-9.]+)\s*\)', 1) AS DOUBLE) - CAST(regexp_extract(diabetes_crude95ci, '\(\s*([\-0-9.]+)', 1) AS DOUBLE) AS DECIMAL(9, 2)), point_lon, point_lat, point_lon, point_lat
  FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_zcta/places_zcta.parquet')
  EXCEPT
  SELECT geoid, total_population, diabetes_crudeprev, mhlth_crudeprev, access2_crudeprev, foodinsecu_crudeprev, CAST(ci_width AS DECIMAL(9, 2)), bbox.xmin, bbox.ymin, bbox.xmax, bbox.ymax
  FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_zcta/places_zcta_points.parquet'))
LIMIT 10;
-->

`point_lon` and `point_lat` in the main table are plain numbers in degrees, on every row. The file declares no CRS for them. CDC describes the source field as "Latitude, Longitude of ZCTA centroid (Format: Point(Longitude Latitude))" ([dataset record](https://data.cdc.gov/api/views/kee5-23sr.json)).
<!-- claim-check: places-point-degrees
SELECT geoid FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_zcta/places_zcta.parquet') WHERE point_lon IS NULL OR point_lat IS NULL OR point_lon NOT BETWEEN -180 AND 180 OR point_lat NOT BETWEEN -90 AND 90 LIMIT 10;
-->

## Measured gaps

All columns of one measure are NULL on the same rows. Counts are for the `_crudeprev` column.

| Measures | NULL rows |
|---|---:|
| The 7 Health-Related Social Needs measures: `emotionspt`, `foodinsecu`, `foodstamp`, `housinsecu`, `lacktrpt`, `loneliness`, `shututility` | 8,286 |
| 28 measures: each measure that no other row names | 2,537 |
| `mammouse` | 91 |
| `teethlost` | 83 |
| `colon_screen` | 25 |
| `dental`, `sleep` | 0 |
<!-- claim-check: places-gap-table
WITH long AS (
  FROM (SELECT COLUMNS('_crudeprev$') FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_zcta/places_zcta.parquet'))
  UNPIVOT INCLUDE NULLS (v FOR col IN (COLUMNS('_crudeprev$')))
), by_measure AS (
  SELECT replace(col, '_crudeprev', '') AS measure,
         count(*) - count(v) AS null_rows, '' AS states
  FROM long GROUP BY col
), measured AS (
  SELECT string_agg(measure, ' ' ORDER BY measure) AS measures,
         states, null_rows
  FROM by_measure GROUP BY states, null_rows
), documented(measures, states, null_rows) AS (VALUES
  ('emotionspt foodinsecu foodstamp housinsecu lacktrpt loneliness shututility', '', 8286),
  ('access2 arthritis binge bphigh bpmed cancer casthma chd checkup cholscreen cognition copd csmoking depression diabetes disability ghlth hearing highchol indeplive lpa mhlth mobility obesity phlth selfcare stroke vision', '', 2537),
  ('mammouse', '', 91),
  ('teethlost', '', 83),
  ('colon_screen', '', 25),
  ('dental sleep', '', 0)
)
(SELECT * FROM measured EXCEPT SELECT * FROM documented)
UNION ALL
(SELECT * FROM documented EXCEPT SELECT * FROM measured);
-->

This table has no state column. Each of the 2,537 NULL rows of the group of 28 measures has a ZCTA code whose first 3 digits are in 150 to 196 or 400 to 427. 3 of the 2,540 rows in those ranges have an estimate. Those ranges are an approximation of Pennsylvania and Kentucky that this catalog made. The catalog did not check the state of each ZCTA. The ranges say nothing about the other groups.
<!-- claim-check: places-zcta-null-in-range
SELECT 'null outside the ranges' FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_zcta/places_zcta.parquet') WHERE access2_crudeprev IS NULL AND NOT (CAST(substr(geoid, 1, 3) AS INTEGER) BETWEEN 150 AND 196 OR CAST(substr(geoid, 1, 3) AS INTEGER) BETWEEN 400 AND 427)
UNION ALL
SELECT 'counts' FROM (SELECT count(*) AS n, count(access2_crudeprev) AS est FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_zcta/places_zcta.parquet') WHERE CAST(substr(geoid, 1, 3) AS INTEGER) BETWEEN 150 AND 196 OR CAST(substr(geoid, 1, 3) AS INTEGER) BETWEEN 400 AND 427) WHERE n != 2540 OR est != 3;
-->

## Measured TIGER join

Each row matches a TIGER/Line 2026 `zcta` GEOID.

1,271 of the 33,791 TIGER features have no row in this table.

## PMTiles size (measured)

z0-z6, max tile 510,387 bytes,
z0 tile 13,614 bytes. Command:

```
tylertoo tiles places_zcta_tiling_input.parquet places_zcta.pmtiles --layer-name places_zcta --max-zoom auto:12 --name "PLACES ZCTA" --description "PLACES ZCTA headline measures (2025 release), joined to TIGER geometry." --attribution "CDC PLACES (public domain); TIGER/Line boundaries (public domain)" --spill-dir <tmp dir> --memory-limit 1500MB -f --no-collapse --include-property geoid --include-property total_population --include-property ci_width --include-property diabetes_crudeprev --include-property mhlth_crudeprev --include-property access2_crudeprev --include-property foodinsecu_crudeprev
```

## Recipes

Top 10 ZCTAs by crude diabetes prevalence:

```sql
SELECT geoid, total_population, diabetes_crudeprev
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_zcta/places_zcta.parquet')
ORDER BY diabetes_crudeprev DESC NULLS LAST
LIMIT 10;
```

NULL rows of one measure (here `diabetes`) by 3-digit ZCTA prefix:

```sql
SELECT substr(geoid, 1, 3) AS prefix, count(*) AS null_rows
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_zcta/places_zcta.parquet')
WHERE diabetes_crudeprev IS NULL
GROUP BY prefix
ORDER BY prefix;
```

Institutions of [`education/ipeds_institutions`](../../education/ipeds_institutions/AGENTS.md) with the crude diabetes prevalence of the ZCTA whose code is the first 5 characters of the institution's `zip`. Each `zip` value is 5 digits or ZIP+4 text, and 5,761 of the 6,072 institutions match a row here. The join compares codes. This catalog did not check that each institution is inside the ZCTA polygon. The Census Bureau's [TIGER/Line Shapefiles 2026 Technical Documentation](https://www2.census.gov/geo/pdfs/maps-data/data/tiger/tgrshp2026/TGRSHP2026_TechDoc.pdf) (section 4.23) states: "The Census Bureau identifies ZCTAs using a 5-character code that represents the most frequently occurring USPS ZIP Code within that ZCTA." It also states: "ZIP Codes that cover primarily nonresidential or post office box addresses may not have a corresponding ZCTA".
<!-- claim-check: places-zcta-ipeds-join
SELECT n, matched FROM (SELECT count(*) AS n, count(z.geoid) AS matched FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/ipeds_institutions/ipeds_institutions.parquet') i LEFT JOIN read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_zcta/places_zcta.parquet') z ON z.geoid = substr(i.zip, 1, 5)) WHERE n != 6072 OR matched != 5761
UNION ALL
SELECT count(*), 0 FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/ipeds_institutions/ipeds_institutions.parquet') WHERE NOT regexp_matches(zip, '^[0-9]{5}(-[0-9]{4})?$') HAVING count(*) > 0;
-->

```sql
SELECT i.institution_name, i.state, z.geoid AS zcta, z.diabetes_crudeprev
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/ipeds_institutions/ipeds_institutions.parquet') i
JOIN read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_zcta/places_zcta.parquet') z
  ON z.geoid = substr(i.zip, 1, 5)
ORDER BY z.diabetes_crudeprev DESC NULLS LAST, i.unitid
LIMIT 10;
```

## Related collections

- [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json): the `zcta` geometry of this collection's PMTiles.
- [`health/places_county`](../places_county/AGENTS.md), [`health/places_tract`](../places_tract/AGENTS.md), [`health/places_place`](../places_place/AGENTS.md): the same 2025 release at the other three geographies.
