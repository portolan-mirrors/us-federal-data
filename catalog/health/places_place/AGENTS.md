# Agent guide: PLACES place

One row per incorporated or census-designated place. The main table has no geometry column. The
[Health agent guide](../AGENTS.md) holds what the four PLACES tables
share: the [measure ids](../AGENTS.md#measure-ids), the
[column suffixes](../AGENTS.md#column-suffixes), the
[confidence-interval recipe](../AGENTS.md#confidence-intervals), the
[NULL rule](../AGENTS.md#null-values), the
[coordinate caution](../AGENTS.md#coordinates) and how the
tables are built.

Data: `https://data.source.coop/portolan-mirrors/us-federal-data/health/places_place/places_place.parquet`

## Keys

| Column | Use |
|---|---|
| `geoid` | Joins to US Census TIGER/Line `place` GEOID at the pinned vintage (2026). |

## Source handling

- The source field `placefips` is `geoid`.
- The source has two name fields. This table keeps `locationname` as `place_name` and drops `placename`, which repeats `placefips` on every source row. The build stops if that changes.
- The source names the social-isolation measure `isolation_*` in this dataset. This table names those columns `loneliness_*`, the name the other three tables use.

## Coordinates and CRS (measured)

`places_place_points.parquet` (`points` asset) has `Point` geometry. The file declares CRS EPSG:4326 (WGS 84).
<!-- claim-check: places-asset-crs
SELECT 'crs' WHERE NOT EXISTS (
  SELECT 1 FROM parquet_kv_metadata('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_place/places_place_points.parquet')
  WHERE decode(key) = 'geo' AND json_extract_string(decode(value), '$.columns.geometry.crs.id.code') = '4326');
-->

The `points` asset has one row for each row of the main table. Its point is (`point_lon`, `point_lat`) of the same `geoid`. `place_name`, `state_abbr`, `total_population`, `diabetes_adjprev`, `mhlth_adjprev`, `access2_adjprev` and `foodinsecu_adjprev` hold the values of the main table, and `ci_width` is the upper bound minus the lower bound of `diabetes_adj95ci`.
<!-- claim-check: places-asset-equals-table
SELECT 'row count' FROM (SELECT (SELECT count(*) FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_place/places_place_points.parquet')) AS a, (SELECT count(*) FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_place/places_place.parquet')) AS t) WHERE a != t
UNION ALL
SELECT geoid FROM (
  SELECT geoid, place_name, state_abbr, total_population, diabetes_adjprev, mhlth_adjprev, access2_adjprev, foodinsecu_adjprev, CAST(CAST(regexp_extract(diabetes_adj95ci, ',\s*([\-0-9.]+)\s*\)', 1) AS DOUBLE) - CAST(regexp_extract(diabetes_adj95ci, '\(\s*([\-0-9.]+)', 1) AS DOUBLE) AS DECIMAL(9, 2)), point_lon, point_lat, point_lon, point_lat
  FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_place/places_place.parquet')
  EXCEPT
  SELECT geoid, place_name, state_abbr, total_population, diabetes_adjprev, mhlth_adjprev, access2_adjprev, foodinsecu_adjprev, CAST(ci_width AS DECIMAL(9, 2)), bbox.xmin, bbox.ymin, bbox.xmax, bbox.ymax
  FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_place/places_place_points.parquet'))
LIMIT 10;
-->

`point_lon` and `point_lat` in the main table are plain numbers in degrees, on every row. The file declares no CRS for them. CDC describes the source field as "Latitude, Longitude of place centroid (Format: Point(Longitude Latitude))" ([dataset record](https://data.cdc.gov/api/views/vgc8-iyc4.json)).
<!-- claim-check: places-point-degrees
SELECT geoid FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_place/places_place.parquet') WHERE point_lon IS NULL OR point_lat IS NULL OR point_lon NOT BETWEEN -180 AND 180 OR point_lat NOT BETWEEN -90 AND 90 LIMIT 10;
-->

## Measured gaps

All columns of one measure are NULL on the same rows. Counts are for the `_crudeprev` column.

| Measures | Whole states with no estimate | NULL rows |
|---|---|---:|
| The 7 Health-Related Social Needs measures: `emotionspt`, `foodinsecu`, `foodstamp`, `housinsecu`, `lacktrpt`, `loneliness`, `shututility` | CO, FL, KY, OR, PA, SD, TN, TX, VT, WA, WY | 7,807 |
| 28 measures: each measure that no other row names | KY, PA | 2,394 |
| `teethlost` | none | 13 |
| `mammouse` | none | 5 |
| `colon_screen` | none | 2 |
| `dental`, `sleep` | none | 0 |
<!-- claim-check: places-gap-table
WITH long AS (
  FROM (SELECT state_abbr, COLUMNS('_crudeprev$') FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_place/places_place.parquet'))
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
  ('emotionspt foodinsecu foodstamp housinsecu lacktrpt loneliness shututility', 'CO FL KY OR PA SD TN TX VT WA WY', 7807),
  ('access2 arthritis binge bphigh bpmed cancer casthma chd checkup cholscreen cognition copd csmoking depression diabetes disability ghlth hearing highchol indeplive lpa mhlth mobility obesity phlth selfcare stroke vision', 'KY PA', 2394),
  ('teethlost', '', 13),
  ('mammouse', '', 5),
  ('colon_screen', '', 2),
  ('dental sleep', '', 0)
)
(SELECT * FROM measured EXCEPT SELECT * FROM documented)
UNION ALL
(SELECT * FROM documented EXCEPT SELECT * FROM measured);
-->

Each measure with a whole-state gap has data year 2023 in its CDC definition. Each other measure has data year 2022 (see the [decode table](../AGENTS.md#measure-ids)).

## Measured TIGER join

47 rows match no TIGER/Line 2026 `place` GEOID (for example `0127640`, `0505740`, `0812910`, `0908910`, `1226375`). These rows are in the main table. The PMTiles polygons come from the TIGER join, so these rows have no polygon on the map.

2,766 of the 32,642 TIGER features have no row in this table. Of these, 2,195 are under a state FIPS prefix that has rows in this table (for example `0105692` Benton town, `0110456` Bucks CDP, `0112040` Cardiff town). The other 571 are under prefixes with no row here: 60, 66, 69, 72, 78.
<!-- claim-check: places-tiger-join-examples
SELECT 'example rows' FROM (SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_place/places_place.parquet') WHERE geoid IN ('0127640', '0505740', '0812910', '0908910', '1226375')) WHERE n != 5
UNION ALL
SELECT geoid FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_place/places_place.parquet') WHERE geoid IN ('0105692', '0110456', '0112040');
-->

## PMTiles size (measured)

z0-z7, max tile 221,913 bytes,
z0 tile 768 bytes. Command:

```
tylertoo tiles places_place_tiling_input.parquet places_place.pmtiles --layer-name places_place --max-zoom auto:12 --name "PLACES place" --description "PLACES place headline measures (2025 release), joined to TIGER geometry." --attribution "CDC PLACES (public domain); TIGER/Line boundaries (public domain)" --spill-dir <tmp dir> --memory-limit 1500MB -f --no-collapse --include-property geoid --include-property total_population --include-property ci_width --include-property diabetes_adjprev --include-property mhlth_adjprev --include-property access2_adjprev --include-property foodinsecu_adjprev --include-property state_abbr --include-property place_name
```

## Recipes

Top 10 places by age-adjusted diabetes prevalence:

```sql
SELECT geoid, place_name, state_abbr, diabetes_adjprev
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_place/places_place.parquet')
ORDER BY diabetes_adjprev DESC NULLS LAST
LIMIT 10;
```

States with no estimate for one measure (here `foodinsecu`), with their row counts:

```sql
SELECT state_abbr, count(*) AS rows_in_state
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_place/places_place.parquet')
GROUP BY state_abbr
HAVING count(foodinsecu_crudeprev) = 0
ORDER BY state_abbr;
```

Places in a longitude and latitude box, read from the `points` asset with its `bbox` column. A join on `geoid` adds a column that only the main table has (here `obesity_crudeprev`):

```sql
SELECT p.geoid, p.place_name, p.state_abbr, p.diabetes_adjprev, t.obesity_crudeprev
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_place/places_place_points.parquet') p
JOIN read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_place/places_place.parquet') t ON t.geoid = p.geoid
WHERE p.bbox.xmin BETWEEN -88.5 AND -87.5 AND p.bbox.ymin BETWEEN 41.5 AND 42.5
ORDER BY p.diabetes_adjprev DESC NULLS LAST
LIMIT 10;
```

## Related collections

- [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json): the `place` geometry of this collection's PMTiles.
- [`health/places_county`](../places_county/AGENTS.md), [`health/places_tract`](../places_tract/AGENTS.md), [`health/places_zcta`](../places_zcta/AGENTS.md): the same 2025 release at the other three geographies.
