# Agent guide: FAF5 flows

Geometry-free table, 34,728,018 rows, Hive-partitioned as `year=YYYY/`
(base year 2017, annual estimates through 2024,
decadal forecasts to 2050). Parquet (no geometry
column), zstd. Two derived zone-centroid line GeoParquet/PMTiles assets
ship alongside the main table (see README). Public domain (US government
work by inference; see this collection's own `.portolan/metadata.yaml`).

One year is one file:
`https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_flows/year=2024/faf5_flows.parquet`

Every year in one query (HTTPS cannot glob, so build the list):

```sql
SELECT year, count(*) FROM read_parquet(list_transform([2017, 2018, 2019, 2020, 2021, 2022, 2023, 2024, 2030, 2035, 2040, 2045, 2050], lambda y: 'https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_flows' || '/year=' || y || '/faf5_flows.parquet'), hive_partitioning = true) GROUP BY year ORDER BY year;
```

On object storage (`s3://`, `gs://`, `az://`), `partition:glob` expands
directly, no list needed. Anonymous access to this catalog's own bucket
needs the Source Cooperative gateway's endpoint, not AWS's default one:

<!-- not-runnable -->
```sql
SET s3_endpoint = 'data.source.coop';
SET s3_url_style = 'path';
SELECT year, count(*)
FROM read_parquet('s3://portolan-mirrors/us-federal-data/transport/faf5_flows/year=*/faf5_flows.parquet')
GROUP BY year ORDER BY year;
```

## Keys

| Column | Use |
|---|---|
| `dms_orig` / `dms_dest` | Domestic FAF5 zone codes. Join to `faf5_zones.faf_zone`. For an import, `dms_orig` is the US entry region (not the true foreign origin -- see `fr_orig`); for an export, `dms_dest` is the US exit region. |
| `fr_orig` / `fr_dest` | Foreign zone codes (801-808), populated only on an import/export row respectively. No join target in this catalog: `faf5_zones`' `foreign-zones` asset carries their names but no geometry. |
| `sctg2` + `dms_mode` + `trade_type` + `dist_band` | Together identify the row's commodity/mode/trade/distance slice; all four are coded, decoded into sibling `_description` columns. |
| `year` | The Hive partition key. |

## Quirks a query will hit

- **`dms_orig`/`dms_dest` are not always a true origin/destination.**
  Per ORNL's own data dictionary: for an import, `dms_orig` is "the US
  entry region where an import enters United States," not the shipment's
  real starting point (that's `fr_orig`, a foreign zone). Grouping by
  `dms_orig` to get "outbound freight by zone" (as `faf5_zones`' joined
  copy does) therefore counts an import's entry leg as if it originated
  there -- a defensible convention this catalog documents, not a FAF5
  definition.
- **No route, only start/end zones**, except in `faf5_network`'s
  highway assignment, which is the only FAF5 product in this catalog
  that carries an actual path.
- **`current_value` has real, non-withheld gaps.** It exists only for
  [2018, 2019, 2020, 2021, 2022, 2023, 2024]; every one of the 2017 base-year
  and [2030, 2035, 2040, 2045, 2050] forecast-year rows (measured: all
  2,671,386 base-year rows) carries NULL `current_value` because
  FAF5 itself publishes no nominal-dollar figure for those years, not
  because a value was suppressed.
- **Zero vs. NULL**: this builder calls no suppression/NULL-ing routine
  (`tools/lib/nulls.py`) because FAF5 is a model output with no
  disclosure-avoidance codes of the kind BLS QCEW or CDC PLACES use; a
  real zero flow and a cell with no modeled flow are not distinguished
  by FAF5 itself, and this builder passes that through unchanged.
- The two derived line assets (`faf5_top_flows`, `faf5_pipeline_crude`)
  are restricted to `trade_type = 1` (purely domestic) because their
  line endpoints are zone *points*, and the 8 foreign zones carry no
  point geometry in this catalog.
- **SCTG2 12 (gravel) changed mode mid-series.** ORNL's own FAF5.7.1
  release note states this release "reassigns foreign flows of gravel
  (SCTG 12) from pipeline to Other/Unknown or Truck mode; previously,
  small amounts of foreign gravel flows appeared as pipeline shipments
  based on how they were originally coded in administrative records"
  ([faf.ornl.gov/faf5/VersionDescription.aspx](https://faf.ornl.gov/faf5/VersionDescription.aspx)).
  A `dms_mode` trend for gravel that straddles this release reflects a
  recoding, not a real shift in how foreign gravel moves.

## Measured

- 2024's highest-value mode (domestic flows only) is
  mode 1 (Truck), $11,097,519M.
- 500 lines in the top-flows asset; 1030 lines
  in the crude-petroleum-pipeline asset.

## Recipes (all run against this release's output)

Commodity totals for one year:

```sql
SELECT sctg2_description, sum(value) AS value_m, sum(tons) AS tons_k
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_flows/year=2024/faf5_flows.parquet')
GROUP BY 1 ORDER BY value_m DESC LIMIT 10;
```

Mode share of value, domestic flows only:

```sql
SELECT dms_mode_description, round(sum(value)) AS value_m
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_flows/year=2024/faf5_flows.parquet')
WHERE trade_type = 1
GROUP BY 1 ORDER BY value_m DESC;
```

Growth of one commodity from 2024 to 2050
(two partitions, unioned):

```sql
SELECT year, sum(value) AS value_m
FROM read_parquet([
  'https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_flows/year=2024/faf5_flows.parquet',
  'https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_flows/year=2050/faf5_flows.parquet'
])
WHERE sctg2 = '16'
GROUP BY 1 ORDER BY 1;
```

The top-flows line asset:

```sql
INSTALL spatial; LOAD spatial;
SELECT orig_zone_name, dest_zone_name, dominant_mode_description, value
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_flows/faf5_top_flows.parquet')
ORDER BY value DESC LIMIT 5;
```

## How this file was built

`tools/build_faf5.py` loads the FAF5.7.1 regional-database CSV into
DuckDB with explicit `VARCHAR` types on every zone-code column (a
zero-padded code like `"011"` or `"020"` would otherwise be read as a
bare integer, losing its leading zero), decodes every code column from
ORNL's own FAF5_metadata.xlsx, and writes one `year=YYYY/faf5_flows.parquet`
per year via DuckDB `COPY ... ORDER BY dms_orig, dms_dest, sctg2,
dms_mode`. The two line assets build a LineString between each pair's
`faf5_zones.intptlat`/`intptlon` internal points, then run `gpio sort
hilbert --add-bbox --geoparquet-version 1.1 --compression zstd` the same
as every other geometry asset in this catalog.

## Related collections

- `transport/faf5_zones` (built, same catalog): the zone geometry
  `dms_orig`/`dms_dest` join to, and the source of the two line assets'
  endpoint coordinates.
- `transport/faf5_network` (built, same catalog): FHWA's truck-tonnage
  assignment of (a subset of) this same freight to actual highway links.
