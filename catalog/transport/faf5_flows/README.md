# FAF5 flows

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_flows/collection.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)

The regional database of the [Freight Analysis Framework, version
5](https://faf.ornl.gov/faf5/) (FAF5), release FAF5.7.1. The [program
page](https://faf.ornl.gov/faf5/) states that FAF5 "provides estimates for tonnage
(unit: thousand tons), value (unit: million dollars), and ton-miles
(unit: million ton-miles) by origin-destination pair of FAF regions,
commodity type, and mode". The table has 34,728,018 rows and
no geometry, in 13 Hive `year` partitions:
2017 to 2024, then 2030 to 2050 in 5-year steps. Each partition has 2,671,386 rows. The [agent guide](AGENTS.md)
has the keys, the quirks and tested queries.
<!-- claim-check: faf5-flows-row-count
WITH t AS (SELECT count(*) AS n FROM read_parquet(list_transform([2017, 2018, 2019, 2020, 2021, 2022, 2023, 2024, 2030, 2035, 2040, 2045, 2050], lambda y: 'https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_flows' || '/year=' || y || '/faf5_flows.parquet'), hive_partitioning = true)) SELECT n FROM t WHERE n != 34728018;
-->

## What a row is

One row gives the tons, value and ton-miles for one year and one
combination of the zone, [SCTG2](https://www.census.gov/programs-surveys/cfs/technical-documentation/commodity-codes.2012.html) commodity, mode, trade
type and distance band columns.

## Line assets

Two GeoParquet files hold lines for the domestic flows (`trade_type`
1) of 2024. Each line joins the (`intptlon`, `intptlat`)
points of two zones in `faf5_zones`. A line is not a route.

- `faf5_top_flows.parquet`. The 500 pairs of different zones with the largest domestic value in 2024, out of 17,224. A pair with the same origin and destination zone has no line: 125 of the 500 largest domestic pairs are such pairs.
- `faf5_pipeline_crude.parquet`. All 1,030 pairs of different zones with a domestic crude petroleum (`sctg2` 16) pipeline (`dms_mode` 6) value above 0 in 2024. The 30 pairs with the same origin and destination zone have no line.
<!-- claim-check: faf5-flows-line-asset-rows
SELECT * FROM (SELECT (SELECT count(*) FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_flows/faf5_top_flows.parquet')) AS top_rows, (SELECT count(*) FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_flows/faf5_top_flows.parquet') WHERE dms_orig = dms_dest) AS top_same_zone, (SELECT count(*) FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_flows/faf5_pipeline_crude.parquet')) AS pipe_rows, (SELECT count(*) FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_flows/faf5_pipeline_crude.parquet') WHERE dms_orig = dms_dest) AS pipe_same_zone) WHERE top_rows != 500 OR top_same_zone != 0 OR pipe_rows != 1030 OR pipe_same_zone != 0;
-->
<!-- claim-check: faf5-flows-domestic-pairs
WITH pairs AS (SELECT dms_orig, dms_dest, sum(value) AS v FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_flows/year=2024/faf5_flows.parquet') WHERE trade_type = 1 GROUP BY 1, 2 HAVING sum(value) > 0), ranked AS (SELECT *, row_number() OVER (ORDER BY v DESC) AS rn FROM pairs) SELECT count(*) AS pairs, count(*) FILTER (WHERE dms_orig = dms_dest) AS same_zone, count(*) FILTER (WHERE dms_orig = dms_dest AND rn <= 500) AS same_zone_top FROM ranked HAVING pairs != 17356 OR same_zone != 132 OR same_zone_top != 125;
-->
<!-- claim-check: faf5-flows-crude-pipeline-pairs
WITH pairs AS (SELECT dms_orig, dms_dest, sum(value) AS v FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_flows/year=2024/faf5_flows.parquet') WHERE trade_type = 1 AND sctg2 = '16' AND dms_mode = 6 GROUP BY 1, 2 HAVING sum(value) > 0), ranked AS (SELECT *, row_number() OVER (ORDER BY v DESC) AS rn FROM pairs) SELECT count(*) AS pairs, count(*) FILTER (WHERE dms_orig = dms_dest) AS same_zone, count(*) FILTER (WHERE dms_orig = dms_dest AND rn <= 500) AS same_zone_top FROM ranked HAVING pairs != 1060 OR same_zone != 30;
-->

## Quick Start

```sql
SELECT dms_orig, dms_dest, sctg2_description, dms_mode_description, value
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_flows/year=2024/faf5_flows.parquet')
ORDER BY value DESC LIMIT 10;
```

## All years in one query

HTTPS cannot expand a `year=*` path, so the query lists the files.

```sql
SELECT year, count(*) AS rows
FROM read_parquet(
  list_transform(
    [2017, 2018, 2019, 2020, 2021, 2022, 2023, 2024, 2030, 2035, 2040, 2045, 2050],
    lambda y: 'https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_flows' || '/year=' || y || '/faf5_flows.parquet'
  ),
  hive_partitioning = true
)
GROUP BY year ORDER BY year;
```

## Suggested uses

- The MinnesotaGO Statewide Freight Plan states: "FAF 5 data is used to estimate the freight tonnage and value by mode in Minnesota by 2050 and is the primary data utilized for the freight forecasts in this plan." ([Freight Forecasts](https://www.dot.state.mn.us/minnesotago/freight/4-forecasts.html))
- Map a flow: join `dms_orig` or `dms_dest` to `faf_zone` in
  `faf5_zones`.
- Compare a commodity or a mode between 2024 and
  2050.

## Limitations

- The values are estimates. The [program page](https://faf.ornl.gov/faf5/) states:
  "The FAF integrates data from a variety of sources. Starting with
  data from the Commodity Flow Survey (CFS) and international trade
  data from the Census Bureau, FAF incorporates data from agriculture,
  extraction, utility, construction, service, and other sectors."
- The [version history](https://faf.ornl.gov/faf5/VersionDescription.aspx) describes this release under "Version 5.7.1 (Aug 15, 2025)": "Revised version of the 2024 preliminary annual estimates and final annual estimates for 2018 through 2023."
- A row has an origin zone and a destination zone. It has no route.
- On an import row, `dms_orig` is the zone where the goods enter the
  United States. On an export row, `dms_dest` is the zone where they
  leave. The Schema table quotes the definitions.
- `current_value` is NULL on all rows of 2017, 2030, 2035, 2040, 2045 and 2050.

## Files

| Asset | File | Size |
|---|---|---|
| Parquet | [`faf5_flows.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_flows/year=2024/faf5_flows.parquet) | 48.3 MB |
| PMTiles | [`faf5_top_flows.pmtiles`](https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_flows/faf5_top_flows.pmtiles) | 0.1 MB |
| GeoParquet | [`faf5_top_flows.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_flows/faf5_top_flows.parquet) | 25.3 KB |
| GeoParquet | [`faf5_pipeline_crude.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_flows/faf5_pipeline_crude.parquet) | 32.1 KB |
| PMTiles | [`faf5_pipeline_crude.pmtiles`](https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_flows/faf5_pipeline_crude.pmtiles) | 0.3 MB |

Row count: 34,728,018 (`table:row_count` in
[collection.json](collection.json)).

## Schema

| Column | Type | Description |
|---|---|---|
| `dms_orig` | string | FAF5 data dictionary: "FAF region or state where a freight movement begins the domestic portion of shipment. For imports, this is the US entry region where an import enters United States." Joins to `faf_zone` in faf5_zones. |
| `dms_dest` | string | FAF5 data dictionary: "FAF region or state where a freight movement ends the domestic portion of shipment. For exports, this is the US exit region where an export leaves United States." Joins to `faf_zone` in faf5_zones. |
| `fr_orig` | string | FAF5 data dictionary: "Foreign region of shipment origin". In the 2024 partition it is not NULL on all rows with trade_type 2 and NULL on all other rows. The codes are in the foreign-zones asset of faf5_zones. |
| `fr_dest` | string | FAF5 data dictionary: "Foreign region of shipment destination". In the 2024 partition it is not NULL on all rows with trade_type 3 and NULL on all other rows. |
| `sctg2` | string | FAF5 data dictionary: "2-digit level of the Standard Classification of Transported Goods (SCTG)". 42 codes in the 2024 partition. |
| `sctg2_description` | string | Derived. Text for sctg2 from the "Commodity (SCTG2)" sheet of FAF5_metadata.xlsx. |
| `dms_mode` | int32 | FAF5 data dictionary: "Mode used between domestic origins and destinations". Codes from the "Mode" sheet of FAF5_metadata.xlsx: 1 Truck, 2 Rail, 3 Water, 4 Air (include truck-air), 5 Multiple modes & mail, 6 Pipeline, 7 Other and unknown, 8 No domestic mode. |
| `dms_mode_description` | string | Derived. Text for dms_mode from the "Mode" sheet of FAF5_metadata.xlsx. |
| `fr_inmode` | int32 | FAF5 data dictionary: "Mode used between a foreign region and the US entry region for the imported goods". Same codes as dms_mode. In the 2024 partition it is not NULL on all rows with trade_type 2 and NULL on all other rows. |
| `fr_inmode_description` | string | Derived. Text for fr_inmode from the same sheet. |
| `fr_outmode` | int32 | FAF5 data dictionary: "Mode used between the US exit region and foreign region for the exported goods". Same codes as dms_mode. In the 2024 partition it is not NULL on all rows with trade_type 3 and NULL on all other rows. |
| `fr_outmode_description` | string | Derived. Text for fr_outmode from the same sheet. |
| `trade_type` | int32 | FAF5 data dictionary: "Type of trade (domestic, import, and export)". Codes: 1 Domestic flows, 2 Import flows, 3 Export flows. |
| `trade_type_description` | string | Derived. Text for trade_type from the "Trade Type" sheet of FAF5_metadata.xlsx. |
| `dist_band` | int32 | FAF5 data dictionary: "Distance range for the average weighted distance of shipments." Codes from the "Distance Band" sheet of FAF5_metadata.xlsx: 1 "Below 100", 2 "100 - 249", 3 "250 - 499", 4 "500 - 749", 5 "750 - 999", 6 "1,000 - 1,499", 7 "1,500 - 2,000", 8 "Over 2,000". |
| `dist_band_description` | string | Derived. Text for dist_band from the same sheet. |
| `year` | int32 | Partition key, equal to the `year=` directory name. Each file stores it as int32. DuckDB returns BIGINT when `hive_partitioning` is on. |
| `tons` | double | FAF5 data dictionary: "Total weight of commodities shipped (unit: Thousand Tons)". |
| `value` | double | FAF5 data dictionary: "Total value (in 2017 constant dollar) of commodities shipped (unit: Million Dollars)". |
| `current_value` | double | FAF5 data dictionary: "Total value (in current dollar of each year) of commodities shipped (unit: Million Dollars)". Not NULL on all rows of 2018 to 2024. NULL on all rows of 2017, 2030, 2035, 2040, 2045 and 2050. |
| `tmiles` | double | FAF5 data dictionary: "Total ton-miles of commodities shipped (unit: Million Ton-miles)". "The distance miles were estimated for the US domestic portion only." |

Generated from `table:columns` in [collection.json](collection.json); see
the [agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Top flows by mode (default) | Lines between zone points for the 500 pairs of different zones with the largest domestic value in 2024. Color is the dominant mode. Width is the value. |
| Crude petroleum by pipeline | Lines for the 1,030 pairs of different zones with a domestic crude petroleum pipeline value above 0 in 2024. Width is the value. |

## Source and license

Producer: [Bureau of Transportation Statistics](https://www.bts.gov/), [Oak Ridge National Laboratory](https://faf.ornl.gov/faf5/).
Original source: [FHWA/BTS Freight Analysis Framework, version 5 (FAF5) Regional Database](https://faf.ornl.gov/faf5/).
- [FAF5.7.1 regional database (CSV)](https://faf.ornl.gov/faf5/Data/Download_Files/FAF5.7.1.zip)
- [FAF5_metadata.xlsx (data dictionary and code lists)](https://faf.ornl.gov/faf5/data/FAF5_metadata.xlsx)
- [FAF5 version history](https://faf.ornl.gov/faf5/VersionDescription.aspx)
- [FAF5 User Guide (PDF)](https://www.bts.gov/sites/bts.dot.gov/files/2021-02/FAF5-User-Guide.pdf)
- [Census Bureau Commodity Flow Survey commodity codes](https://www.census.gov/programs-surveys/cfs/technical-documentation/commodity-codes.2012.html)

License: [Public domain (US government work)](https://www.usa.gov/government-copyright). The FAF5 program page has no license statement for the regional database. This catalog treats the database as a work of the US government (17 U.S.C. 105). The [NTAD item record](https://www.arcgis.com/sharing/rest/content/items/539fdab88ee74e38b28959494965ace2?f=json) for the FAF5 Regions layer of the same program states: "This NTAD dataset is a work of the United States government as defined in 17 U.S.C. § 101 and as such are not protected by any U.S. copyrights. This work is available for unrestricted public use."

Attribution: *U.S. Department of Transportation, Bureau of Transportation Statistics and Federal Highway Administration, Freight Analysis Framework, version 5*

Cite as: *U.S. Department of Transportation, Bureau of Transportation Statistics and Federal Highway Administration, Freight Analysis Framework, version 5 (FAF5), regional database. https://faf.ornl.gov/faf5/*

Changes from the source: the source is one wide CSV with a `tons_YYYY`, `value_YYYY`, `current_value_YYYY` and `tmiles_YYYY` column for each year. This catalog writes one row for each CSV row and year, in one Hive `year=YYYY` partition for each year. The source has a `current_value` column for some years only, and the other years hold NULL. The `_description` columns hold the text of each code from the FAF5_metadata.xlsx code tables. The code columns keep the source values. Columns marked *Derived.* are computed by this catalog; every other value is as BTS and FHWA published it.
The producer does not endorse this mirror.
