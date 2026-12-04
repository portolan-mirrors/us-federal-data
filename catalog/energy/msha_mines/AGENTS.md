# Agent guide: MSHA mines

Points, one row per mine MSHA regulates (92,144 rows), plus two
related tables joined on `mine_id`. GeoParquet 1.1, WKB point geometry in
OGC:CRS84 (longitude, latitude) where usable, a `bbox` covering column,
Hilbert-sorted, zstd. Public domain.

Data: `https://data.source.coop/portolan-mirrors/us-federal-data/energy/msha_mines/msha_mines.parquet`
Employment/production: `https://data.source.coop/portolan-mirrors/us-federal-data/energy/msha_mines/msha_mines_employment_production.parquet`
Safety: `https://data.source.coop/portolan-mirrors/us-federal-data/energy/msha_mines/msha_mines_safety.parquet`

## Keys

| Column | Use |
|---|---|
| `mine_id` | MSHA's own 7-character mine identifier, zero-padded. Joins the three files in this collection to each other, and to EIA's coal-production-by-mine file (`coalpublic<year>.xlsx` at https://www.eia.gov/coal/data.php, EIA's own label: "Detailed data from the EIA-7A and the U.S. Mine Safety and Health Administration"). |
| `county_geoid` | US Census county GEOID, derived by this catalog via `tools/lib/tiger_join.spatial_join` (point-in-polygon against TIGER/Line county polygons), **not** MSHA's own `fips_cnty_cd`/`fips_cnty_nm`. Joins to any county-GEOID-keyed collection in this catalog, for example `economy/qcew_county`. |
| `state_geoid` | US Census state GEOID, the first two characters of `county_geoid`. |

## Quirks a query will hit

- MSHA's own coordinates are not clean. Measured against this release's
  Mines.txt (44,255 of 92,144 mines have no
  coordinate at all): 63 row(s) carry an impossible
  value (`|longitude| > 180` or `|latitude| > 90`) — all of them the
  identical sentinel pair `(-180.999, 90.9997)`/`(-180.998888,
  90.999722)` in West Virginia. A further 1,074 row(s) have an
  in-range coordinate that lands in a *different* US state than MSHA's
  own `state` column reports for that mine, and 717 more land
  outside every US state polygon entirely (several hundred share the
  identical pair `(-95, 9.833333)`, which is open ocean off Central
  America, referenced from 16 different states' mines — another shared
  sentinel). This catalog finds both classes by spatial-joining every
  in-range point to TIGER counties
  (`tiger_join.spatial_join`, vintage 2026) and
  comparing the resulting state to MSHA's own `state` column; every row in
  all three classes keeps its row in the table with `geometry`,
  `county_geoid` and `state_geoid` set NULL, and is absent from the
  PMTiles. 46,109 mines total have no usable geometry this release.
- The portolan-data#96 issue's "packed DMS coordinates" quirk was checked
  against this release's Mines.txt and is **not present**: every non-blank
  longitude/latitude parses directly as a decimal float, matching
  Mines_Definition_File.txt's own documented "XXX.XXXXXX (3.6)" format. A
  missing longitude minus sign was also checked and found in 0 rows this
  release (every non-blank longitude outside Guam/the Northern Mariana
  Islands already carries one); this builder still defends against both
  for a future release.
- `fips_cnty_cd`/`fips_cnty_nm` are MSHA's own county code/name text, not
  a Census FIPS join target — use `county_geoid` instead.
- MinesProdYearly.txt's live column header does **not** match its own
  `MineSProdYearly_Definition_File.txt` (it ships `CALENDAR_YR`,
  `ANNUAL_HRS`, `ANNUAL_COAL_PROD`, `AVG_ANNUAL_EMPL` where the
  definition file documents `CAL_YR`, `ANNUAL_HOURS`,
  `ANNUAL_COAL_PRODUCTION`, `AVG_EMPLOYEE_CNT`). Not relevant once you are
  reading this catalog's own published columns, but relevant if you go
  back to MSHA's own files directly.
- `employment_production.latest_quarter_*` reflects MSHA's most recently
  reported quarter, **2026 Q3** — read as "most recent reported",
  not "most recent complete": MSHA accepts late reports, so an even more
  recent quarter may still be filling in on MSHA's own site.
  `latest_year_coal_tons` uses the last calendar year measured to have a
  full set of quarterly reports behind it, **2025**.
- `safety.violation_rate_per_200k_hours` and `injury_rate_per_200k_hours`
  use OSHA's own incidence-rate convention (count x 200,000 / hours
  worked, where 200,000 is 100 full-time employees at 2,000 hours/year),
  over the trailing 3 calendar years (2024-
  2026, the last partial). Both are NULL, never 0, where
  trailing hours worked are 0 or unreported — a mine with NULL hours is
  not provably "safe", it is unmeasurable.
- Accidents.txt covers 2000-2026;
  Violations.txt covers 1994-2026. Neither
  reaches as far back as every mine's own history, so `accidents_total`/
  `violations_total` in the safety table are "since the respective file's
  own start year", not "since the mine opened".
- MSHA's own OGIMSHA.asp page describes the Violations data set as
  "violations issued as a result of MSHA inspections conducted beginning
  on 1/1/2000" -- this builder follows that wording in
  `.portolan/metadata.yaml`. The live file measures differently: the
  earliest `CAL_YR` in this release's Violations.txt is
  1994, not 2000. This builder uses the file's own measured
  range for `violations_total`/`vio_year_range` above (what the data
  actually contains); the source page's claim is recorded here, not used
  for a stamp.
- Every file here is Windows-1252 encoded (not UTF-8) with a quote-only-
  if-non-empty, no-escaping pipe format; several free-text columns carry
  a literal unescaped `"`. This catalog's own published GeoParquet/Parquet
  files are plain UTF-8 — this only matters if you go back to MSHA's raw
  files directly (see `tools/build_msha.py`'s module docstring).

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
| None | 9 |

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

Join mine points to the safety table for a violation-rate map:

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
SELECT current_mine_name, commodity_group,
       round(ST_Distance_Sphere(ST_FlipCoordinates(geometry), ST_Point(39.74, -104.99)) / 1000, 1) AS km
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/msha_mines/msha_mines.parquet')
WHERE bbox.xmin BETWEEN -106 AND -104 AND bbox.ymin BETWEEN 38.7 AND 40.7
  AND ST_Distance_Sphere(ST_FlipCoordinates(geometry), ST_Point(39.74, -104.99)) < 50000
ORDER BY km;
```

## How this file was built

`tools/build_msha.py` downloads Mines.zip, MinesProdQuarterly.zip,
MinesProdYearly.zip, Accidents.zip and Violations.zip from MSHA's Open
Government Data page, decodes each (cp1252, quote-only-if-non-empty, no
escaping — see the module docstring), builds point geometry from the
mines table's own latitude/longitude after the sign-fix and plausibility
checks above, spatial-joins to TIGER counties for `county_geoid`/
`state_geoid` (`tools/lib/tiger_join.spatial_join`), then runs
`gpio sort hilbert --add-bbox --geoparquet-version 1.1 --compression
zstd`. Tiling:

```
tylertoo tiles msha_mines.parquet msha_mines.pmtiles --layer-name mines --max-zoom auto:12 --name "MSHA mines" --description "US mines regulated by MSHA: active, intermittent and abandoned" --attribution "MSHA Mine Data Retrieval System (public domain)" --no-density-drop --point-thinning 1 --include-property mine_id --include-property current_mine_name --include-property coal_metal_ind --include-property current_mine_type --include-property current_mine_status --include-property commodity_group --include-property state --include-property county_geoid --include-property state_geoid --include-property no_employees --include-property current_operator_name --include-property latest_quarter_avg_employees --include-property latest_year_coal_tons --include-property violation_rate_per_200k_hours
```

## Related collections

- Planned, not yet built in this catalog: EIA's coal-production-by-mine
  file (joins on `mine_id`).
- [Global-scale mining polygons (Maus v2)](https://github.com/portolan-sdi/portolan-data/issues/47):
  a proposed registry entry for worldwide mine-area polygons; this
  collection is US point locations by regulatory status, not polygons.
- [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json):
  the source of `county_geoid`/`state_geoid`.
