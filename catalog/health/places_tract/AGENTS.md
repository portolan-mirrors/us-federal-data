# Agent guide: PLACES census tract

One row per census tract. The main table has no geometry column. The
[Health agent guide](../AGENTS.md) holds what the four PLACES tables
share: the [measure ids](../AGENTS.md#measure-ids), the
[column suffixes](../AGENTS.md#column-suffixes), the
[confidence-interval recipe](../AGENTS.md#confidence-intervals), the
[NULL rule](../AGENTS.md#null-values), the
[coordinate caution](../AGENTS.md#coordinates) and how the
tables are built.

Data: `https://data.source.coop/portolan-mirrors/us-federal-data/health/places_tract/places_tract.parquet`

## Keys

| Column | Use |
|---|---|
| `geoid` | Joins to US Census TIGER/Line `tract` GEOID at the pinned vintage (2026). |
| `county_geoid` | Many-to-one: joins a tract to its row in `health/places_county`. |

## Source handling

- The source field `tractfips` is `geoid`.
- `county_geoid` is the source field `countyfips`. It equals the first 5 characters of `geoid` on every row.
- The source names one column `mobility_crudeprev_`, with an underscore at the end. This table names it `mobility_crudeprev`.
- The source dataset has no age-adjusted column, so this table has no `_adjprev` and no `_adj95ci` column.
<!-- claim-check: places-tract-county-prefix
SELECT geoid FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_tract/places_tract.parquet') WHERE substr(geoid, 1, 5) != county_geoid LIMIT 10;
-->

## Coordinates and CRS (measured)

`places_tract_points.parquet` (`points` asset) has `Point` geometry. The file declares CRS EPSG:4326 (WGS 84).
<!-- claim-check: places-asset-crs
SELECT 'crs' WHERE NOT EXISTS (
  SELECT 1 FROM parquet_kv_metadata('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_tract/places_tract_points.parquet')
  WHERE decode(key) = 'geo' AND json_extract_string(decode(value), '$.columns.geometry.crs.id.code') = '4326');
-->

The `points` asset has one row for each row of the main table. Its point is (`point_lon`, `point_lat`) of the same `geoid`. `county_name`, `state_abbr`, `total_population`, `diabetes_crudeprev`, `mhlth_crudeprev`, `access2_crudeprev` and `foodinsecu_crudeprev` hold the values of the main table, and `ci_width` is the upper bound minus the lower bound of `diabetes_crude95ci`.
<!-- claim-check: places-asset-equals-table
SELECT 'row count' FROM (SELECT (SELECT count(*) FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_tract/places_tract_points.parquet')) AS a, (SELECT count(*) FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_tract/places_tract.parquet')) AS t) WHERE a != t
UNION ALL
SELECT geoid FROM (
  SELECT geoid, county_name, state_abbr, total_population, diabetes_crudeprev, mhlth_crudeprev, access2_crudeprev, foodinsecu_crudeprev, CAST(CAST(regexp_extract(diabetes_crude95ci, ',\s*([\-0-9.]+)\s*\)', 1) AS DOUBLE) - CAST(regexp_extract(diabetes_crude95ci, '\(\s*([\-0-9.]+)', 1) AS DOUBLE) AS DECIMAL(9, 2)), point_lon, point_lat, point_lon, point_lat
  FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_tract/places_tract.parquet')
  EXCEPT
  SELECT geoid, county_name, state_abbr, total_population, diabetes_crudeprev, mhlth_crudeprev, access2_crudeprev, foodinsecu_crudeprev, CAST(ci_width AS DECIMAL(9, 2)), bbox.xmin, bbox.ymin, bbox.xmax, bbox.ymax
  FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_tract/places_tract_points.parquet'))
LIMIT 10;
-->

`point_lon` and `point_lat` in the main table are plain numbers in degrees, on every row. The file declares no CRS for them. CDC describes the source field as "Latitude, Longitude of tract centroid (Format: Point(Longitude Latitude))" ([dataset record](https://data.cdc.gov/api/views/yjkw-uj5s.json)).
<!-- claim-check: places-point-degrees
SELECT geoid FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_tract/places_tract.parquet') WHERE point_lon IS NULL OR point_lat IS NULL OR point_lon NOT BETWEEN -180 AND 180 OR point_lat NOT BETWEEN -90 AND 90 LIMIT 10;
-->

## Measured gaps

All columns of one measure are NULL on the same rows. Counts are for the `_crudeprev` column.

| Measures | Whole states with no estimate | NULL rows |
|---|---|---:|
| The 7 Health-Related Social Needs measures: `emotionspt`, `foodinsecu`, `foodstamp`, `housinsecu`, `lacktrpt`, `loneliness`, `shututility` | CO, FL, KY, OR, PA, SD, TN, TX, VT, WA, WY | 23,103 |
| 28 measures: each measure that no other row names | KY, PA | 4,707 |
| `mammouse` | none | 42 |
| `teethlost` | none | 34 |
| `colon_screen` | none | 3 |
| `dental`, `sleep` | none | 0 |
<!-- claim-check: places-gap-table
WITH long AS (
  FROM (SELECT state_abbr, COLUMNS('_crudeprev$') FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_tract/places_tract.parquet'))
  UNPIVOT INCLUDE NULLS (v FOR col IN (COLUMNS('_crudeprev$')))
), by_state AS (
  SELECT col, state_abbr, count(*) AS n, count(v) AS est
  FROM long GROUP BY col, state_abbr
), by_measure AS (
  SELECT replace(col, '_crudeprev', '') AS measure,
         CAST(sum(n - est) AS BIGINT) AS null_rows,
         coalesce(string_agg(state_abbr, ' ' ORDER BY state_abbr)
                  FILTER (WHERE est = 0), '') AS states
  FROM by_state GROUP BY col
), measured AS (
  SELECT string_agg(measure, ' ' ORDER BY measure) AS measures,
         states, null_rows
  FROM by_measure GROUP BY states, null_rows
), documented(measures, states, null_rows) AS (VALUES
  ('emotionspt foodinsecu foodstamp housinsecu lacktrpt loneliness shututility', 'CO FL KY OR PA SD TN TX VT WA WY', 23103),
  ('access2 arthritis binge bphigh bpmed cancer casthma chd checkup cholscreen cognition copd csmoking depression diabetes disability ghlth hearing highchol indeplive lpa mhlth mobility obesity phlth selfcare stroke vision', 'KY PA', 4707),
  ('mammouse', '', 42),
  ('teethlost', '', 34),
  ('colon_screen', '', 3),
  ('dental sleep', '', 0)
)
(SELECT * FROM measured EXCEPT SELECT * FROM documented)
UNION ALL
(SELECT * FROM documented EXCEPT SELECT * FROM measured);
-->

Each measure with a whole-state gap has data year 2023 in its CDC definition. Each other measure has data year 2022 (see the [decode table](../AGENTS.md#measure-ids)).

## Measured TIGER join

Each row matches a TIGER/Line 2026 `tract` GEOID.

2,007 of the 85,529 TIGER features have no row in this table. Of these, 893 are under a state FIPS prefix that has rows in this table (for example `01003990000` Census Tract 9900, `01015981901` Census Tract 9819.01, `01015981902` Census Tract 9819.02). The other 1,114 are under prefixes with no row here: 60, 66, 69, 72, 78.
<!-- claim-check: places-tiger-join-examples
SELECT geoid FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_tract/places_tract.parquet') WHERE geoid IN ('01003990000', '01015981901', '01015981902');
-->

## PMTiles size (measured)

z0-z9, max tile 511,289 bytes,
z0 tile 26,146 bytes. Command:

```
tylertoo tiles places_tract_tiling_input.parquet places_tract.pmtiles --layer-name places_tract --max-zoom auto:12 --name "PLACES census tract" --description "PLACES census tract headline measures (2025 release), joined to TIGER geometry." --attribution "CDC PLACES (public domain); TIGER/Line boundaries (public domain)" --spill-dir <tmp dir> --memory-limit 1500MB -f --no-collapse --include-property geoid --include-property total_population --include-property ci_width --include-property diabetes_crudeprev --include-property mhlth_crudeprev --include-property access2_crudeprev --include-property foodinsecu_crudeprev --include-property county_name --include-property state_abbr
```

## Recipes

Top 10 census tracts by crude diabetes prevalence:

```sql
SELECT geoid, county_name, state_abbr, diabetes_crudeprev
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_tract/places_tract.parquet')
ORDER BY diabetes_crudeprev DESC NULLS LAST
LIMIT 10;
```

States with no estimate for one measure (here `foodinsecu`), with their row counts:

```sql
SELECT state_abbr, count(*) AS rows_in_state
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_tract/places_tract.parquet')
GROUP BY state_abbr
HAVING count(foodinsecu_crudeprev) = 0
ORDER BY state_abbr;
```

The 10 tracts whose diabetes prevalence is furthest above the value of their county, joined to `health/places_county` on `county_geoid`:

```sql
SELECT t.geoid AS tract_geoid, t.diabetes_crudeprev AS tract_diabetes,
       c.diabetes_crudeprev AS county_diabetes,
       t.diabetes_crudeprev - c.diabetes_crudeprev AS gap_over_county
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_tract/places_tract.parquet') t
JOIN read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_county/places_county.parquet') c ON t.county_geoid = c.geoid
WHERE t.diabetes_crudeprev IS NOT NULL AND c.diabetes_crudeprev IS NOT NULL
ORDER BY gap_over_county DESC
LIMIT 10;
```

## Related collections

- [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json): the `tract` geometry of this collection's PMTiles.
- [`health/places_county`](../places_county/AGENTS.md), [`health/places_place`](../places_place/AGENTS.md), [`health/places_zcta`](../places_zcta/AGENTS.md): the same 2025 release at the other three geographies.
