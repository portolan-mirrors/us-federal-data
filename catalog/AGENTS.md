# AGENTS.md — US Federal Data

Guidance for AI agents and automated clients working with this catalog.

**One rule survives every edit to this file.** Every claim here is quoted
from a source, measured from the data, or true of the code in the
[source repository](https://github.com/portolan-mirrors/us-federal-data).
If you cannot point at where a fact came from, it does not belong in this
file. An agent acting on an invented join key or an invented column name
produces a confident wrong answer, and nothing downstream catches it.

## What this catalog holds

US federal statistical and geospatial data, mirrored as Parquet, GeoParquet
and PMTiles in themed sub-catalogs. The public root is
`https://data.source.coop/portolan-mirrors/us-federal-data/catalog.json`.

Read the `rel:child` entries in a catalog's `links` to learn which
sub-catalogs and collections exist. Do not assume one from a name in
prose. A collection's `table:columns` lists its columns, and
`table:row_count` gives its row count.

Paths such as `tools/` and `tests/` in this file are in the source
repository. They are not published with the catalog.

## Where facts live

- Authored facts live in a collection's `.portolan/metadata.yaml`, in the
  source repository. These are the producer, license, citation, tagline
  and suggested uses. `tests/test_no_data_numbers.py` rejects a
  comma-grouped number or a percentage in that file.
- Measured facts live in a collection's `collection.json`, written by its
  builder. Examples are `table:row_count`, `extent` and namespaced fields
  such as `eia860m:extracted`.
- Method, join keys and quirks live in a collection's own `AGENTS.md`.

## Join keys

These lists come from `table:columns` in each `collection.json`. Read a
collection's own `AGENTS.md` for which side of a join is unique and for
its measured unmatched rows.

- `geoid` is in `economy/qcew_county`, `economy/bea_regional_accounts` and
  the `health/places_*` collections. It identifies the row's own area. In
  BEA it is the BEA GeoFIPS code, which also covers states, regions and
  the nation. The BEA `AGENTS.md` lists the codes that match no TIGER
  county.
- `county_geoid` is in `defense/mirta_installations`,
  `education/ipeds_institutions`, `education/private_schools`,
  `education/public_schools`, `energy/msha_mines`,
  `hazards/fema_disaster_declarations`, `health/places_tract`,
  `transport/faa_airports` and `transport/usace_ports`.
- `leaid` is in `education/public_schools` and
  `education/school_districts`. It is the NCES agency id of a school
  district, and it joins a school to the district polygon that covers
  it. `education/school_districts` has no `county_geoid`, because a
  district polygon can cross a county line. Its `county_fips_ccd` gives
  the county of the agency office alone.
- `county_geoid` is also in a crosswalk asset of `public-lands/nps_parks`
  and of `transport/faf5_zones`, not in their main tables.
- `cbsa_geoid` is in `education/ipeds_institutions` only. It is the
  Core-Based Statistical Area code that the IPEDS directory reports, and
  it is NULL for some institutions.
- `defense/mirta_ranges`, `education/school_districts`,
  `energy/eia860m_generators`, `transport/faf5_flows` and
  `transport/faf5_network` have no column with `geoid` in its name.
  `education/school_districts` keys on `leaid` instead, which is the
  `GEOID` of the EDGE boundary file under another name.

The builders read TIGER/Line geometry through `tools/lib/tiger_join.py`.
That module reads one vintage, `tiger_vintage` in `tools/sources.yaml`,
and finds the matching `tiger-<vintage>-*` sub-catalog of
[us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json).
Collections that record a join report in `collection.json` give the
vintage there, for example `tiger_vintage` inside `msha:tiger_join`.
[us-census-catalog](https://data.source.coop/portolan-mirrors/us-census-catalog/catalog.json)
lists the us-census-tiger layer and vintage for each of its geographies in
its own `AGENTS.md`. Compare that vintage with `tiger_vintage` before you
join across catalogs.

## Suppression: NULL and reason columns

A column that says why a value is NULL appears in three collections.
The name differs between them:

- `economy/bea_regional_accounts` has `value_suppressed_reason` for its
  `value` column. `tools/build_bea.py` calls `suppress_to_null` in
  `tools/lib/nulls.py` to write both.
- `economy/qcew_county` has `value_suppressed`, `lq_suppressed` and
  `oty_suppressed`. Each covers its own group of value columns.
  `tools/build_qcew.py` writes them from the BLS disclosure flags.
- `education/public_schools` has `enrollment_missing_reason` for
  `enrollment_total` and `frl_missing_reason` for `frl_eligible`. Each
  one records the sentence the source gives in place of a count. Its
  own `AGENTS.md` lists the three codes. The same codes turn the other
  count columns of that collection NULL, and those columns have no
  reason column of their own.

In the two economy collections, a literal `0` also occurs in the value columns of rows that have
no reason set. This query measures that for BEA, and returns a NULL
`value` only with a reason:

```sql
SELECT value_suppressed_reason IS NOT NULL AS has_reason,
       count(*) FILTER (WHERE value IS NULL) AS null_values,
       count(*) FILTER (WHERE value = 0) AS zero_values
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.parquet')
GROUP BY has_reason;
```

No other collection has a column with `suppress` in its name. Read a
collection's own `AGENTS.md` for what a NULL means there before you
filter or average.
`assert_no_zero_filled` in `tools/lib/nulls.py` is not called by any
builder. The BEA and QCEW builders state why in their docstrings.

## Partitioned collections: HTTPS does not glob

`economy/qcew_county` and `transport/faf5_flows` are published as Hive
`year=YYYY/` partitions. Each carries `partition:keys` in its
`collection.json` and lists one asset for each partition with the
`year-partition` role.

DuckDB rejects a `year=*` wildcard in an HTTPS URL. On DuckDB 1.5.6 and
2.0.1 the error is "Globs (`*`) for generic HTTP file is are not
supported." Build the list of partition URLs instead, and read `year`
back with `hive_partitioning = true`:

```sql
SELECT year, count(*) AS rows
FROM read_parquet(
  list_transform(
    generate_series(2015, 2025),
    lambda y: 'https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/year=' || y || '/qcew_county.parquet'
  ),
  hive_partitioning = true
)
GROUP BY year ORDER BY year;
```

The year bounds in this example are `qcew:first_year` and
`qcew:latest_year` from the collection's `collection.json` when this file
was written. Read them again before you reuse the query. The years of
`transport/faf5_flows` are not contiguous, so its `AGENTS.md` passes a
literal list of years in place of `generate_series`.

The wildcard works on object storage. Use the `partition:glob` value from
`collection.json` with the Source Cooperative endpoint:

```sql
SET s3_endpoint = 'data.source.coop';
SET s3_url_style = 'path';
SELECT year, count(*) AS rows
FROM read_parquet('s3://portolan-mirrors/us-federal-data/economy/qcew_county/year=*/qcew_county.parquet')
GROUP BY year ORDER BY year;
```

## Quirks that produce silently wrong answers

Each collection's own `AGENTS.md` carries its quirks. These span
collections:

- `economy/qcew_county` and `economy/bea_regional_accounts` both change
  Connecticut's area codes from legacy counties to planning regions inside
  their series. Each `AGENTS.md` gives the measured switch year and which
  codes join to TIGER.
- `transport/faf5_network` stores the FAF zone code without its leading
  zero. See the [transport AGENTS.md](transport/AGENTS.md).

## Structure

The `root`, `parent` and `child` links and the hrefs of published assets
are relative paths. Only the root `catalog.json` carries a `self` link.
