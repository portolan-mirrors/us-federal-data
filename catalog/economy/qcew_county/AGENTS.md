# Agent guide: QCEW county

Geometry-free table, 1,281,324 rows, annual averages,
**2015-2025**, Hive-partitioned as `year=YYYY/` directories
inside this collection. GeoParquet-free Parquet (no geometry column),
zstd. Public domain. A county-level and a state-level GeoParquet, joined
to TIGER geometry for the latest year only, ship as extra assets (see
below); the main table never carries geometry.

One year is one file:
`https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/year=2025/qcew_county.parquet`

Every year in one query (HTTPS cannot glob, so build the list):

```sql
SELECT year, count(*) FROM read_parquet(list_transform(generate_series(2015, 2025), lambda y: 'https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county' || '/year=' || y || '/qcew_county.parquet'), hive_partitioning = true) GROUP BY year ORDER BY year;
```

On object storage (`s3://`, `gs://`, `az://`), `partition:glob` expands
directly, no list needed. Anonymous access to this catalog's own bucket
needs the Source Cooperative gateway's endpoint, not AWS's default one:

<!-- not-runnable -->
```sql
SET s3_endpoint = 'data.source.coop';
SET s3_url_style = 'path';
SELECT year, count(*)
FROM read_parquet('s3://portolan-mirrors/us-federal-data/economy/qcew_county/year=*/qcew_county.parquet')
GROUP BY year ORDER BY year;
```

## Keys

| Column | Use |
|---|---|
| `geoid` | 5-digit county FIPS, or (from 2024 onward) a Connecticut Planning Region code. Joins to TIGER/Line `county` GEOID at the pinned vintage (2026). |
| `year` | The Hive partition key, and one directory per year. Read one year by naming its file. Read every year with the `generate_series` list above. A `year=*` glob works on a local copy and on object storage, never over plain HTTPS. |
| `agglvl_code` | '70' = one row per county (totals); '71' = one row per county x ownership; '74' = one row per county x ownership x NAICS Sector. A query that does not filter on this double-counts: summing employment across all three levels for one county massively overstates it. |
| `own_code` + `industry_code` | Together identify the ownership/industry slice on a '71' or '74' row. '70' rows always have `own_code='0'`, `industry_code='10'`. |

## Quirks a query will hit

- **Connecticut's county set changed mid-series.** BLS reported
  Connecticut by its eight legacy counties (`09001`-`09015`) through the
  2023 annual file, and by its nine
  Planning Regions (`09110`-`09190`) from the 2024 annual file onward
  (measured across all 11 partitions in this release: the two
  code sets never overlap in one year). The pinned TIGER 2026 vintage carries
  only the Planning Regions. A `geoid` join to TIGER for Connecticut rows
  from 2015-2023 will not match; 2024-2025 match directly.
  Use a BLS/Census crosswalk for pre-2024 Connecticut county analysis if
  you need it.
- **BLS's own "999" placeholder is dropped.** Every state carries one
  `area_fips` ending in `999` ("Unknown Or Undefined" per BLS's own
  area_titles.csv) for establishments BLS could not allocate to a named
  county. It has no GEOID and is excluded from this collection entirely
  (measured: 51 such rows per year, one per state/territory reporting
  one, dropped before any row reached this table).
- **Suppression is flag-driven, not value-driven.** `disclosure_code`,
  `lq_disclosure_code` and `oty_disclosure_code` each independently
  decide whether their own group of value columns is NULL on a row;
  `tools/lib/nulls.py`'s `suppress_to_null` assumes the sentinel lives in
  the column being nulled itself, which does not fit QCEW's
  separate-flag design, so this builder nulls value columns directly
  from their flag column instead and records the reason in
  `value_suppressed`/`lq_suppressed`/`oty_suppressed`. Measured
  29.6% of rows have `value_suppressed` set. A **real**
  zero still occurs in `employment`/`total_wages`/etc. on a
  non-suppressed row (measured: thousands of such rows across
  2015-2025) — `tools/lib/nulls.py`'s
  `assert_no_zero_filled` was not run for that reason; it would raise on
  this dataset's genuine data.
- **establishments is never withheld**, even on a row where every other
  value column is NULL for disclosure. Do not expect it to be NULL
  alongside `employment`.
- **Location quotients on a '74' row are per-ownership**, not combined
  across ownership types. `lq_employment` on a private-sector
  manufacturing row answers "how concentrated is this county's *private*
  manufacturing employment", not "how concentrated is manufacturing here
  overall". The joined copy's `dominant_sector_lq` column (below) is
  computed by this catalog across all ownership types combined, for
  exactly this reason.
- **No 6-digit NAICS.** `industry_code` stops at NAICS Sector (2-digit,
  for example `31-33` Manufacturing); finer detail is out of this
  collection's scope (see README Limitations).

## Measured TIGER join (latest year, county joined copy)

- 3,224/3,224 rows matched a TIGER/Line 2026 `county` GEOID.
- 0 row(s) in this collection matched no TIGER feature.
- 11 of the 3,235 TIGER features carry no row from this collection.
- TIGER features with no row: 60050 Western District, 60010 Eastern District, 60030 Rose Island, 60020 Manu'a District, 60040 Swains Island, 15005 Kalawao County, 69085 Northern Islands Municipality, 69120 Tinian Municipality, 69100 Rota Municipality, 66010 Guam, 69110 Saipan Municipality.

## Measured TIGER join (latest year, state rollup)

- 53/53 rows matched a TIGER/Line 2026 `state` GEOID.
- 0 row(s) in this collection matched no TIGER feature.
- 3 of the 56 TIGER features carry no row from this collection.
- TIGER features with no row: 60 American Samoa, 66 Guam, 69 Commonwealth of the Northern Mariana Islands.

## Recipes (all run against this release's output)

Every partition, one query:

```sql
SELECT year, count(*) FROM read_parquet(list_transform(generate_series(2015, 2025), lambda y: 'https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county' || '/year=' || y || '/qcew_county.parquet'), hive_partitioning = true) GROUP BY year ORDER BY year;
```

County totals for one year:

```sql
SELECT geoid, area_title, employment, avg_annual_pay
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/year=2025/qcew_county.parquet')
WHERE agglvl_code = '70';
```

Public-sector share of employment by county, from the '71' (by
ownership) rows:

```sql
SELECT geoid,
       sum(employment) FILTER (own_code IN ('1','2','3')) AS public_emp,
       sum(employment) FILTER (own_code = '0') AS total_emp
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/year=2025/qcew_county.parquet')
WHERE agglvl_code IN ('70','71')
GROUP BY geoid;
```

The `agglvl_code IN ('70','71')` filter is what makes this work.
`own_code='0'` appears only on a '70' row, so the query must read both
levels to get a total. Measured on this release: all
3,224 county codes return a `total_emp` equal to
their own '70' row.

Manufacturing employment by county, latest year, NULL-safe:

```sql
SELECT geoid, area_title, employment, value_suppressed
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/year=2025/qcew_county.parquet')
WHERE agglvl_code = '74'
  AND industry_code = '31-33' AND own_code = '5';
```

The county joined copy (no partition glob needed; one file, latest year
only):

```sql
INSTALL spatial; LOAD spatial;
SELECT geoid, area_title, avg_annual_pay, dominant_sector_title, public_share_pct
FROM read_parquet(
  'https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/qcew_county_county_joined.parquet'
)
ORDER BY avg_annual_pay DESC LIMIT 10;
```

## How this file was built

`tools/build_qcew.py` downloads BLS's 11 annual single-file zips
(2015-2025), filters each to aggregation levels 70/71/74 and drops
`%999` area codes, decodes `own_code`/`industry_code`/`agglvl_code` from
BLS's own published title CSVs, nulls a value column wherever its own
flag column reads `'N'`, and writes one `year=YYYY/qcew_county.parquet`
per year via DuckDB `COPY ... ORDER BY geoid, agglvl_code, own_code,
industry_code`. The county and state joined copies go through
`tools/lib/tiger_join.py`'s `join_geoid`, then write directly via
geopandas `to_parquet(write_covering_bbox=True)` (not gpio: see
`tiger_join._write_geoparquet`'s docstring for why), then get their rows
reordered along a Hilbert curve with DuckDB `ST_Hilbert`. Tiling passes
`--no-collapse` to `tylertoo`, overriding this
catalog's sparse-polygon default: counties fully tile the country at
every zoom and should never collapse to points the way a scattered mine
or airfield layer should.

## Related collections

- [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json): the
  `county` and `state` geometry this collection's joined copies use.
- `economy/bea_regional_accounts` (built, same catalog): county, state
  and region personal income and GDP. It joins on `geoid` and `year`.
  See the output-per-job recipe in this collection's README. BEA folds
  Virginia independent cities and Hawaii's Kalawao into combination
  codes, so resolve those through that collection's
  `bea_tiger_crosswalk.parquet` before you join. BEA's county tables do
  not cover Puerto Rico or the US Virgin Islands, which this collection
  does.
