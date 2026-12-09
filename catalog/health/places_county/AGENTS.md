# Agent guide: PLACES county

One row per county or county equivalent. The main table has no geometry column. The
[Health agent guide](../AGENTS.md) holds what the four PLACES tables
share: the [measure ids](../AGENTS.md#measure-ids), the
[column suffixes](../AGENTS.md#column-suffixes), the
[confidence-interval recipe](../AGENTS.md#confidence-intervals), the
[NULL rule](../AGENTS.md#null-values), the
[coordinate caution](../AGENTS.md#coordinates) and how the
tables are built.

Data: `https://data.source.coop/portolan-mirrors/us-federal-data/health/places_county/places_county.parquet`

## Keys

| Column | Use |
|---|---|
| `geoid` | Joins to US Census TIGER/Line `county` GEOID at the pinned vintage (2026). |

## Source handling

- The source field `countyfips` is `geoid`.
- Connecticut rows use planning-region codes (`09110` to `09190`), as the source does.
<!-- claim-check: places-connecticut-planning-regions
SELECT geoid FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_county/places_county.parquet') WHERE state_abbr = 'CT' AND geoid NOT BETWEEN '09110' AND '09190';
-->

## Coordinates and CRS (measured)

`places_county_joined.parquet` (`joined` asset) has `MultiPolygon` geometry. The file declares CRS EPSG:4269 (NAD83).
<!-- claim-check: places-asset-crs
SELECT 'crs' WHERE NOT EXISTS (
  SELECT 1 FROM parquet_kv_metadata('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_county/places_county_joined.parquet')
  WHERE decode(key) = 'geo' AND json_extract_string(decode(value), '$.columns.geometry.crs.id.code') = '4269');
-->

The `joined` asset has one row for each row of the main table. `county_name`, `state_abbr`, `total_population`, `diabetes_adjprev`, `mhlth_adjprev`, `access2_adjprev` and `foodinsecu_adjprev` hold the values of the main table, and `ci_width` is the upper bound minus the lower bound of `diabetes_adj95ci`. `NAMELSAD` is copied from the TIGER/Line 2026 `county` file.
<!-- claim-check: places-asset-equals-table
SELECT 'row count' FROM (SELECT (SELECT count(*) FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_county/places_county_joined.parquet')) AS a, (SELECT count(*) FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_county/places_county.parquet')) AS t) WHERE a != t
UNION ALL
SELECT geoid FROM (
  SELECT geoid, county_name, state_abbr, total_population, diabetes_adjprev, mhlth_adjprev, access2_adjprev, foodinsecu_adjprev, CAST(CAST(regexp_extract(diabetes_adj95ci, ',\s*([\-0-9.]+)\s*\)', 1) AS DOUBLE) - CAST(regexp_extract(diabetes_adj95ci, '\(\s*([\-0-9.]+)', 1) AS DOUBLE) AS DECIMAL(9, 2))
  FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_county/places_county.parquet')
  EXCEPT
  SELECT geoid, county_name, state_abbr, total_population, diabetes_adjprev, mhlth_adjprev, access2_adjprev, foodinsecu_adjprev, CAST(ci_width AS DECIMAL(9, 2))
  FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_county/places_county_joined.parquet'))
LIMIT 10;
-->

`point_lon` and `point_lat` in the main table are plain numbers in degrees, on every row. The file declares no CRS for them. CDC describes the source field as "Latitude, Longitude of county centroid (Format: Point(Longitude Latitude))" ([dataset record](https://data.cdc.gov/api/views/i46a-9kgh.json)).
<!-- claim-check: places-point-degrees
SELECT geoid FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_county/places_county.parquet') WHERE point_lon IS NULL OR point_lat IS NULL OR point_lon NOT BETWEEN -180 AND 180 OR point_lat NOT BETWEEN -90 AND 90 LIMIT 10;
-->

EPSG:4269 is not EPSG:4326: transform one side before a spatial overlay with WGS 84 data.

## Measured gaps

All columns of one measure are NULL on the same rows. Counts are for the `_crudeprev` column.

| Measures | Whole states with no estimate | NULL rows |
|---|---|---:|
| The 7 Health-Related Social Needs measures: `emotionspt`, `foodinsecu`, `foodstamp`, `housinsecu`, `lacktrpt`, `loneliness`, `shututility` | CO, FL, KY, OR, PA, SD, TN, TX, VT, WA, WY | 844 |
| 28 measures: each measure that no other row names | KY, PA | 187 |
| `colon_screen`, `dental`, `mammouse`, `sleep`, `teethlost` | none | 0 |
<!-- claim-check: places-gap-table
WITH long AS (
  FROM (SELECT state_abbr, COLUMNS('_crudeprev$') FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_county/places_county.parquet'))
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
  ('emotionspt foodinsecu foodstamp housinsecu lacktrpt loneliness shututility', 'CO FL KY OR PA SD TN TX VT WA WY', 844),
  ('access2 arthritis binge bphigh bpmed cancer casthma chd checkup cholscreen cognition copd csmoking depression diabetes disability ghlth hearing highchol indeplive lpa mhlth mobility obesity phlth selfcare stroke vision', 'KY PA', 187),
  ('colon_screen dental mammouse sleep teethlost', '', 0)
)
(SELECT * FROM measured EXCEPT SELECT * FROM documented)
UNION ALL
(SELECT * FROM documented EXCEPT SELECT * FROM measured);
-->

Each measure with a whole-state gap has data year 2023 in its CDC definition. Each other measure has data year 2022 (see the [decode table](../AGENTS.md#measure-ids)).

## Measured TIGER join

Each row matches a TIGER/Line 2026 `county` GEOID.

92 of the 3,235 TIGER features have no row in this table. Of these, 1 is under a state FIPS prefix that has rows in this table (`48301` Loving County). The other 91 are under prefixes with no row here: 60, 66, 69, 72, 78.
<!-- claim-check: places-tiger-join-examples
SELECT geoid FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_county/places_county.parquet') WHERE geoid IN ('48301');
-->

## PMTiles size (measured)

z0-z4, max tile 200,799 bytes,
z0 tile 37,979 bytes. Command:

```
tylertoo tiles places_county_joined.parquet places_county.pmtiles --layer-name places_county --max-zoom auto:12 --name "PLACES county" --description "PLACES county headline measures (2025 release), joined to TIGER geometry." --attribution "CDC PLACES (public domain); TIGER/Line boundaries (public domain)" --spill-dir <tmp dir> --memory-limit 1500MB -f --no-collapse --include-property geoid --include-property total_population --include-property ci_width --include-property diabetes_adjprev --include-property mhlth_adjprev --include-property access2_adjprev --include-property foodinsecu_adjprev --include-property county_name --include-property state_abbr
```

## Recipes

Top 10 counties and county equivalents by age-adjusted diabetes prevalence:

```sql
SELECT geoid, county_name, state_abbr, diabetes_adjprev
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_county/places_county.parquet')
ORDER BY diabetes_adjprev DESC NULLS LAST
LIMIT 10;
```

States with no estimate for one measure (here `foodinsecu`), with their row counts:

```sql
SELECT state_abbr, count(*) AS rows_in_state
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_county/places_county.parquet')
GROUP BY state_abbr
HAVING count(foodinsecu_crudeprev) = 0
ORDER BY state_abbr;
```

Unweighted mean of the county estimates of frequent mental distress, 10 highest states:

```sql
SELECT state_abbr, round(avg(mhlth_crudeprev), 1) AS mean_mhlth_crudeprev, count(*) AS counties
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_county/places_county.parquet')
WHERE mhlth_crudeprev IS NOT NULL
GROUP BY state_abbr
ORDER BY mean_mhlth_crudeprev DESC
LIMIT 10;
```

Age-adjusted diabetes prevalence beside the 2025 average weekly wage of the same county, from [`economy/qcew_county`](../../economy/qcew_county/AGENTS.md), joined on `geoid`. 3,142 of the 3,143 rows here match a 2025 county total row (`agglvl_code = '70'`) there, and no row matches two. `15005` (Kalawao) matches none.
<!-- claim-check: places-county-qcew-join
SELECT 'matched' FROM (SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_county/places_county.parquet') p JOIN read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/year=2025/qcew_county.parquet') q ON q.geoid = p.geoid AND q.agglvl_code = '70') WHERE n != 3142
UNION ALL
SELECT 'two total rows' FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/year=2025/qcew_county.parquet') WHERE agglvl_code = '70' GROUP BY geoid HAVING count(*) > 1
UNION ALL
SELECT p.geoid FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_county/places_county.parquet') p ANTI JOIN read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/year=2025/qcew_county.parquet') q ON q.geoid = p.geoid AND q.agglvl_code = '70' WHERE p.geoid NOT IN ('15005');
-->

```sql
SELECT p.geoid, p.county_name, p.state_abbr, p.diabetes_adjprev, q.avg_weekly_wage
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_county/places_county.parquet') p
JOIN read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/year=2025/qcew_county.parquet') q
  ON q.geoid = p.geoid AND q.agglvl_code = '70'
ORDER BY q.avg_weekly_wage DESC NULLS LAST, p.geoid
LIMIT 10;
```

## Related collections

- [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json): the `county` geometry of this collection's PMTiles.
- [`health/places_tract`](../places_tract/AGENTS.md), [`health/places_place`](../places_place/AGENTS.md), [`health/places_zcta`](../places_zcta/AGENTS.md): the same 2025 release at the other three geographies.
