# Agent guide: MSHA mines

Points, one row per mine in MSHA's Mines data set, plus two related tables
joined on `mine_id`. GeoParquet 1.1, WKB point geometry in OGC:CRS84
(longitude, latitude) where usable, a `bbox` covering column, zstd.

Data: `https://data.source.coop/portolan-mirrors/us-federal-data/energy/msha_mines/msha_mines.parquet`
Employment/production: `https://data.source.coop/portolan-mirrors/us-federal-data/energy/msha_mines/msha_mines_employment_production.parquet`
Safety: `https://data.source.coop/portolan-mirrors/us-federal-data/energy/msha_mines/msha_mines_safety.parquet`

## Keys

| Column | Use |
|---|---|
| `mine_id` | MSHA's 7-character mine identifier, text with leading zeros. Unique in each of the three files, and each `mine_id` in the two related tables is in the points file. EIA's coal production files, linked from https://www.eia.gov/coal/data.php under "Detailed data from the EIA-7A and the U.S. Mine Safety and Health Administration", carry the identifier in a numeric `MSHA ID` column: left-pad it to 7 characters before a join. This catalog does not mirror those files. |
| `county_geoid` | US Census county GEOID, derived by this catalog via `tools/lib/tiger_join.spatial_join` (point-in-polygon against TIGER/Line county polygons), **not** MSHA's own `fips_cnty_cd`/`fips_cnty_nm`. Joins to a county-GEOID-keyed collection in this catalog, for example `economy/qcew_county`. |
| `state_geoid` | US Census state GEOID, the first two characters of `county_geoid`. |
<!-- claim-check: msha-mine-id-unique
SELECT mine_id FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/msha_mines/msha_mines.parquet') GROUP BY 1 HAVING count(*) > 1 LIMIT 5;
-->
<!-- claim-check: msha-related-tables-join-to-points
SELECT mine_id FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/msha_mines/msha_mines_employment_production.parquet') WHERE mine_id NOT IN (SELECT mine_id FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/msha_mines/msha_mines.parquet')) UNION ALL SELECT mine_id FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/msha_mines/msha_mines_safety.parquet') WHERE mine_id NOT IN (SELECT mine_id FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/msha_mines/msha_mines.parquet')) LIMIT 5;
-->

## Quirks a query will hit

- MSHA's coordinates need checks. In this release's Mines.txt,
  44,255 of 92,144 mines have no coordinate
  and 63 carry an impossible value
  (`|longitude| > 180` or `|latitude| > 90`). A further
  1,074 have an in-range coordinate in a different
  US state than MSHA's `state` column reports, and
  717 are outside each US state polygon.
  This catalog finds the last two classes with a spatial join of each
  in-range point to TIGER counties (`tiger_join.spatial_join`, vintage
  2026). Rows in all four classes stay in the
  table with `geometry`, `county_geoid` and `state_geoid` set NULL, and
  are absent from the PMTiles: 46,109 mines in total.
  The published file does not carry MSHA's latitude and longitude columns.
- `fips_cnty_cd`/`fips_cnty_nm` are MSHA's own county code and name. The
  last three digits of `county_geoid` equal `fips_cnty_cd` on
  40,006 of the 46,035 rows
  that hold both, so use `county_geoid` for a Census join.
- The `latest_quarter_*` columns hold figures for one quarter,
  **2026 Q3**, the latest quarter in the whole of
  MinesProdQuarterly.txt. They are not each mine's own latest report. A
  mine with no row for that quarter has NULL:
  23,891 of the 36,165
  `employment_production` rows, and all but
  12,274 of the 92,144 points.
- `latest_year_coal_tons` holds **2025**, the
  calendar year before the latest year in MinesProdYearly.txt. A value is
  not proof of a coal mine: 12,145 of the
  12,618 values in `employment_production` are 0.
  Filter on `latest_year_coal_tons > 0` or `coal_metal_ind = 'C'`.
- `safety.violation_rate_per_200k_hours` and `injury_rate_per_200k_hours`
  are count x 200,000 / hours worked over the calendar years 2024 to
  2026 (hours through 2026 Q3).
  [30 CFR 50.1](https://www.ecfr.gov/current/title-30/section-50.1) sets the base for injury rates:
  "MSHA will develop rates of injury occurrence (incident rates or IR), on the basis of 200,000 hours of employee exposure (equivalent to 100 employees working 2,000 hours per year)." The violation rate applies the same base to
  violations and is this catalog's own measure. Both rates are NULL
  where the hours are 0 or absent
  (22,662 of 36,770 rows).
- `safety` is not a list of mines with an accident or a violation:
  5,097 of its rows have 0 in both
  `accidents_total` and `violations_total`.
- Accidents.txt covers 2000-2026 and Violations.txt covers
  1994-2026 (`CAL_YR`). `accidents_total` and `violations_total`
  count from those years, not from the start of each mine. MSHA's page
  describes the Violations data set as "violations issued as a result of
  MSHA inspections conducted beginning on 1/1/2000", but the earliest
  `CAL_YR` in this release's file is 1994.
- `mine_gas_category_cd` holds MSHA's codes with no decode: `IC` (4), `IIA` (2), `IIB` (2), `III` (6), `IV` (3), `VA` (1), `VB` (4), `VI` (320), NULL on
  91,802 rows.
  [30 CFR 57.22003](https://www.ecfr.gov/current/title-30/section-57.22003) defines the categories and
  subcategories.
- Geometry is OGC:CRS84, so coordinates are degrees. Use
  `ST_Distance_Sphere` for metres, after `SET geometry_always_xy = true;`
  as in the recipe below.
<!-- claim-check: msha-rate-null-where-no-hours
SELECT mine_id FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/msha_mines/msha_mines_safety.parquet') WHERE (coalesce(hours_worked_trailing, 0) > 0) != (violation_rate_per_200k_hours IS NOT NULL) LIMIT 5;
-->
<!-- claim-check: msha-fips-code-agreement
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/msha_mines/msha_mines.parquet') WHERE right(county_geoid, 3) = lpad(fips_cnty_cd, 3, '0') HAVING n != 40006;
-->

## Recipes (all run against this release's output)

Active mines by commodity group:

```sql
SELECT commodity_group, count(*) AS mines
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/msha_mines/msha_mines.parquet')
WHERE current_mine_status = 'Active'
GROUP BY 1 ORDER BY 2 DESC;
```

Result:

| Commodity | Active mines |
|---|---:|
| stone_sand_gravel | 5,288 |
| nonmetal | 634 |
| coal | 579 |
| metal | 171 |
| NULL | 9 |

Top 5 coal producers, 2025:

```sql
SELECT current_mine_name, state, latest_year_coal_tons
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/msha_mines/msha_mines.parquet')
WHERE latest_year_coal_tons IS NOT NULL
ORDER BY latest_year_coal_tons DESC LIMIT 5;
```

Result:

| Mine | State | 2025 tons |
|---|---|---:|
| North Antelope Rochelle Mine | WY | 64,952,723 |
| Black Thunder | WY | 49,401,276 |
| Antelope Coal Mine | WY | 19,072,279 |
| Belle Ayr Mine | WY | 14,463,312 |
| Cordero Rojo Mine | WY | 12,013,805 |

Join mine points to the safety table, highest violation rates first:

```sql
INSTALL spatial; LOAD spatial;
SELECT m.mine_id, m.current_mine_name, m.state, s.violation_rate_per_200k_hours
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/msha_mines/msha_mines.parquet') m
JOIN read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/msha_mines/msha_mines_safety.parquet') s USING (mine_id)
WHERE s.violation_rate_per_200k_hours IS NOT NULL
ORDER BY s.violation_rate_per_200k_hours DESC
LIMIT 10;
```

Mines within 50 km of a point (DuckDB spatial, filtering on `bbox` first):

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT current_mine_name, commodity_group,
       round(ST_Distance_Sphere(geometry, ST_Point(-104.99, 39.74)) / 1000, 1) AS km
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/msha_mines/msha_mines.parquet')
WHERE bbox.xmin BETWEEN -106 AND -104 AND bbox.ymin BETWEEN 38.7 AND 40.7
  AND ST_Distance_Sphere(geometry, ST_Point(-104.99, 39.74)) < 50000
ORDER BY km;
```

## How this file was built

`tools/build_msha.py` downloads Mines.zip, MinesProdQuarterly.zip,
MinesProdYearly.zip, Accidents.zip and Violations.zip from MSHA's Open
Government Data page and decodes each as Windows-1252 pipe-delimited
text. It builds point geometry from the mines table's latitude and
longitude after the checks above, changes the sign of a positive
longitude outside Guam and the Northern Mariana Islands
(0 row(s) in this release), joins the
points to TIGER counties for `county_geoid` and `state_geoid`
(`tools/lib/tiger_join.spatial_join`), then runs
`gpio sort hilbert --add-bbox --geoparquet-version 1.1 --compression
zstd`. Tiling:

```
tylertoo tiles msha_mines.parquet msha_mines.pmtiles --layer-name mines --max-zoom auto:12 --name "MSHA mines" --description "US mines regulated by MSHA: active, intermittent and abandoned" --attribution "MSHA Mine Data Retrieval System (public domain)" --no-density-drop --point-thinning 1 --include-property mine_id --include-property current_mine_name --include-property coal_metal_ind --include-property current_mine_type --include-property current_mine_status --include-property commodity_group --include-property state --include-property county_geoid --include-property state_geoid --include-property no_employees --include-property current_operator_name --include-property latest_quarter_avg_employees --include-property latest_year_coal_tons --include-property violation_rate_per_200k_hours
```

## Related collections

- [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json):
  the source of `county_geoid`/`state_geoid`.
- [portolan-data issue 47](https://github.com/portolan-sdi/portolan-data/issues/47),
  "Dataset: Global-scale mining polygons (Maus v2)": mine-area polygons.
  This collection holds US point locations, not polygons.
