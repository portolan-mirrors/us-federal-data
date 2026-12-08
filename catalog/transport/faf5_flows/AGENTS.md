# Agent guide: FAF5 flows

A Parquet table with no geometry, one file for each year:

`https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_flows/year=YYYY/faf5_flows.parquet`

The years are 2017 to 2024, then 2030 to 2050 in 5-year steps. Each partition has 2,671,386 rows.

## Read all years

HTTPS cannot expand a `year=*` path, so the query lists the files:

```sql
SELECT year, count(*) AS rows FROM read_parquet(list_transform([2017, 2018, 2019, 2020, 2021, 2022, 2023, 2024, 2030, 2035, 2040, 2045, 2050], lambda y: 'https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_flows' || '/year=' || y || '/faf5_flows.parquet'), hive_partitioning = true) GROUP BY year ORDER BY year;
```

Result: 13 rows, one for each year. `rows` is 2,671,386 for each year.

On object storage the `partition:glob` pattern expands. This bucket
needs the Source Cooperative endpoint:

```sql
SET s3_endpoint = 'data.source.coop';
SET s3_url_style = 'path';
SELECT year, count(*) AS rows
FROM read_parquet('s3://portolan-mirrors/us-federal-data/transport/faf5_flows/year=*/faf5_flows.parquet')
GROUP BY year ORDER BY year;
```

## Keys

| Column | Use |
|---|---|
| `dms_orig`, `dms_dest` | Domestic zone codes. Join to `faf_zone` in `faf5_zones`. All codes in the 2024 partition are in `faf5_zones`. |
| `fr_orig`, `fr_dest` | Foreign zone codes. The `foreign-zones` asset of `faf5_zones` names them. It has no geometry. |
| `sctg2`, `dms_mode`, `trade_type`, `dist_band` | Codes. Each has a `_description` column with the text. |
| `year` | Partition key. Each file stores it as int32. DuckDB returns BIGINT when `hive_partitioning` is on. |

## Quirks a query will hit

- The 2024 partition has 522,752 rows with `trade_type` 1, 1,100,664 rows with `trade_type` 2 and 1,047,970 rows with `trade_type` 3. A sum that does not filter
  `trade_type` mixes domestic, import and export rows.
- On an import row, `dms_orig` is the zone where the goods enter the
  United States. On an export row, `dms_dest` is the zone where they
  leave. The README Schema table quotes the definitions.
- Zero is a common value. In the 2024 partition, `value` is 0 on
  979,636 of 2,671,386 rows and `tons` is 0 on
  980,582 rows. No row has a NULL `tons`, `value` or `tmiles`.
- `current_value` is NULL on all rows of 2017, 2030, 2035, 2040, 2045 and 2050. It is not NULL on all rows of 2018 to 2024.
- The [version history](https://faf.ornl.gov/faf5/VersionDescription.aspx) states for this release: "Reassigns foreign flows of gravel (SCTG 12) from pipeline to Other/Unknown or Truck mode; previously, small amounts of foreign gravel flows appeared as pipeline shipments based on how they were originally coded in administrative records."
- The line assets hold pairs of different zones only. The README
  section "Line assets" gives the counts.

## Recipes

Commodity totals for 2024, million 2017-constant dollars and
thousand tons:

```sql
SELECT sctg2, sctg2_description, round(sum(value)) AS value_m, round(sum(tons)) AS tons_k
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_flows/year=2024/faf5_flows.parquet')
GROUP BY 1, 2 ORDER BY value_m DESC LIMIT 5;
```

Result:

| sctg2 | sctg2_description | value_m | tons_k |
|---|---|---:|---:|
| 35 | Electronics | 1,936,013 | 107,703 |
| 36 | Motorized vehicles | 1,608,308 | 226,286 |
| 21 | Pharmaceuticals | 1,585,408 | 39,056 |
| 43 | Mixed freight | 1,517,637 | 433,832 |
| 34 | Machinery | 1,148,261 | 132,117 |

Value by mode for 2024, domestic rows only:

```sql
SELECT dms_mode, dms_mode_description, round(sum(value)) AS value_m
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_flows/year=2024/faf5_flows.parquet')
WHERE trade_type = 1
GROUP BY 1, 2 ORDER BY value_m DESC;
```

Result:

| dms_mode | dms_mode_description | value_m |
|---|---|---:|
| 1 | Truck | 11,097,519 |
| 5 | Multiple modes & mail | 2,381,555 |
| 6 | Pipeline | 940,381 |
| 2 | Rail | 226,136 |
| 3 | Water | 178,413 |
| 4 | Air (include truck-air) | 155,078 |
| 7 | Other and unknown | 1,479 |

Crude petroleum value in 2024 and 2050:

```sql
SELECT year, round(sum(value)) AS value_m
FROM read_parquet([
  'https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_flows/year=2024/faf5_flows.parquet',
  'https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_flows/year=2050/faf5_flows.parquet'
], hive_partitioning = true)
WHERE sctg2 = '16'
GROUP BY 1 ORDER BY 1;
```

Result:

| year | value_m |
|---|---:|
| 2024 | 410,050 |
| 2050 | 379,033 |

The largest rows of the top-flows line asset:

```sql
INSTALL spatial; LOAD spatial;
SELECT orig_zone_name, dest_zone_name, dominant_mode_description, round(value) AS value_m
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_flows/faf5_top_flows.parquet')
ORDER BY value DESC LIMIT 5;
```

Result:

| orig_zone_name | dest_zone_name | dominant_mode_description | value_m |
|---|---|---|---:|
| New York-Newark, NY-NJ-CT-PA  CFS Area (NJ Part) | New York-Newark, NY-NJ-CT-PA  CFS Area (NY Part) | Truck | 52,438 |
| Remainder of Texas | Houston-The Woodlands, TX  CFS Area | Truck | 40,979 |
| Dallas-Fort Worth, TX-OK  CFS Area (TX Part) | Remainder of Texas | Truck | 39,828 |
| Los Angeles-Long Beach, CA  CFS Area | San Diego-Carlsbad, CA  CFS Area | Truck | 37,738 |
| Sacramento-Roseville, CA  CFS Area | San Jose-San Francisco-Oakland, CA  CFS Area | Truck | 33,967 |

## How the files are built

`tools/build_faf5.py` reads the FAF5.7.1 regional database CSV
with DuckDB. It reads each zone code column as text, so a code keeps
its leading zero. It writes one row for each CSV row and year and adds
the `_description` columns from FAF5_metadata.xlsx. Each
`year=YYYY/faf5_flows.parquet` file has the row order `dms_orig,
dms_dest, sctg2, dms_mode`. For a line asset the builder sums the
domestic rows by zone pair, removes the pairs with the same origin and
destination zone, and makes a LineString between the two zone points.
`gpio sort hilbert --add-bbox --geoparquet-version 1.1 --compression
zstd` writes each line file.

## Related collections

- `transport/faf5_zones`: the zone polygons and the zone points.
- `transport/faf5_network`: the highway network with assigned truck
  tonnage.
