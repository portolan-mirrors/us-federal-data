# FAF5 flows

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_flows/collection.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)

FHWA/BTS's [Freight Analysis Framework, version 5](https://faf.ornl.gov/faf5/)
(FAF5) regional database: zone-to-zone freight tons, value and ton-miles
by [SCTG2](https://www.census.gov/programs-surveys/cfs/technical-documentation/commodity-codes.2012.html)
commodity, mode, trade type and distance band. **FAF5 is a model, not an
observed count** -- read every number here as an estimate. Base year
**2017**, annual estimates through **2024**,
decadal forecasts to **2050**: **34,728,018 rows**
total, Hive-partitioned by `year`. Read the [AGENTS.md](AGENTS.md) guide
for the partition-list idiom (plain HTTPS cannot glob a `year=*` path)
and this collection's zone-code and units quirks.
<!-- claim-check: faf5-flows-row-count
WITH t AS (SELECT count(*) AS n FROM read_parquet(list_transform([2017, 2018, 2019, 2020, 2021, 2022, 2023, 2024, 2030, 2035, 2040, 2045, 2050], lambda y: 'https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_flows' || '/year=' || y || '/faf5_flows.parquet'), hive_partitioning = true)) SELECT n FROM t WHERE n != 34728018;
-->

## What a row is

One row per origin/destination/commodity/mode/trade-type/distance-band
combination, per year:

| Year | Rows |
|---|---:|
| 2017 | 2,671,386 |
| 2018 | 2,671,386 |
| 2019 | 2,671,386 |
| 2020 | 2,671,386 |
| 2021 | 2,671,386 |
| 2022 | 2,671,386 |
| 2023 | 2,671,386 |
| 2024 | 2,671,386 |
| 2030 | 2,671,386 |
| 2035 | 2,671,386 |
| 2040 | 2,671,386 |
| 2045 | 2,671,386 |
| 2050 | 2,671,386 |

## Top flows and crude petroleum by pipeline

Two derived lines-between-zone-centroids assets ship on this collection
rather than as their own: `faf5_top_flows.parquet`/`.pmtiles` (the top
500 domestic zone pairs by value, 2024, colored by
dominant mode: **500 lines**) and
`faf5_pipeline_crude.parquet`/`.pmtiles` (every domestic crude-petroleum
pipeline flow, not top-N limited: **1030 lines**). They live here
rather than as a fourth collection because they are a display
transformation of this exact table (zone-centroid lines, not a new
source), and rather than as an asset of `faf5_zones` because the lines
and their dominant-mode/value columns come entirely from this
collection's own rows, not from the zones themselves. Both are restricted
to domestic flows (`trade_type=1`): an import or export line would need
to touch a foreign zone's point, and FAF5 publishes no geometry for the
8 foreign zones (see `faf5_zones`' Limitations).

## Quick Start

```sql
-- HTTPS cannot glob a year=* path; this reads one partition.
SELECT dms_orig, dms_dest, sctg2_description, dms_mode_description, value
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_flows/year=2024/faf5_flows.parquet')
ORDER BY value DESC LIMIT 10;
```

## Every year in one query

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

- Minnesota's statewide freight plan states "the freight forecast for this freight plan is based on Federal Highway Administration's (FHWA) Freight Analysis Framework (FAF)" and that "FAF 5 data is used to estimate the freight tonnage and value by mode in Minnesota by 2050 and is the primary data utilized for the freight forecasts in this plan" ([MinnesotaGO Statewide Freight Plan](https://www.dot.state.mn.us/minnesotago/freight/4-forecasts.html)).
- FHWA and BTS describe FAF as integrating "data from a variety of sources to create a comprehensive picture of freight movement among states and major metropolitan areas by all modes of transportation," which is this exact regional database ([faf.ornl.gov/faf5](https://faf.ornl.gov/faf5/)).

Beyond those attested uses: tracking a commodity's or mode's growth from
2024 to the 2050 forecast; joining `dms_orig`/`dms_dest`
to `faf5_zones` for mapping; joining the `faf5_zones` crosswalk's
`county_geoid` through to `economy/qcew_county` or
`economy/bea_regional_accounts` to compare freight flow against the
local economy at the zone level (run the join locally; no live
cross-catalog join is published).

## Limitations

**Modeled, not observed**: FAF5 estimates flows from a mix of surveys
(the Commodity Flow Survey foremost), administrative records and
economic models; it is not a census of actual shipments. The data gives
start and end zones, not routes -- `faf5_network`'s truck assignment is
the one FAF5 product in this catalog that does carry a route. `tons` is
thousand tons (ORNL's own label; not stated as short tons) and
`value`/`current_value` are million dollars, as
published; `current_value` (nominal dollars) does not exist for
2017 or any forecast year in this release, which is a gap in
what FAF5 itself publishes, not a withheld value.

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
| `dms_orig` | string | FAF region (or, for an import, the US entry region) where the domestic portion of the shipment begins. Joins to faf5_zones.faf_zone. |
| `dms_dest` | string | FAF region (or, for an export, the US exit region) where the domestic portion of the shipment ends. Joins to faf5_zones.faf_zone. |
| `fr_orig` | string | Foreign region of shipment origin (codes 801-808), populated only for imports (trade_type=2). NULL for domestic and export rows. |
| `fr_dest` | string | Foreign region of shipment destination, populated only for exports (trade_type=3). NULL otherwise. |
| `sctg2` | string | 2-digit Standard Classification of Transported Goods code. |
| `sctg2_description` | string | Derived. sctg2 decoded from ORNL's own FAF5_metadata.xlsx. |
| `dms_mode` | int32 | Mode used between the domestic origin and destination (1 Truck, 2 Rail, 3 Water, 4 Air, 5 Multiple modes & mail, 6 Pipeline, 7 Other and unknown, 8 No domestic mode). |
| `dms_mode_description` | string | Derived. dms_mode decoded. |
| `fr_inmode` | int32 | Mode used between the foreign origin and the US entry region, for an import. NULL otherwise. |
| `fr_inmode_description` | string | Derived. fr_inmode decoded. |
| `fr_outmode` | int32 | Mode used between the US exit region and the foreign destination, for an export. NULL otherwise. |
| `fr_outmode_description` | string | Derived. fr_outmode decoded. |
| `trade_type` | int32 | 1 domestic, 2 import, 3 export. |
| `trade_type_description` | string | Derived. trade_type decoded. |
| `dist_band` | int32 | Distance band of the domestic portion of the shipment (1-8; see dist_band_description for the mile ranges). |
| `dist_band_description` | string | Derived. dist_band decoded. |
| `year` | int64 | The Hive partition key: 2017-2024 (annual estimates) or 2030/2035/2040/2045/2050 (decadal forecasts). |
| `tons` | double | Total weight shipped, thousand tons, ORNL's own unit and label (its FAF5_metadata.xlsx data dictionary says "Thousand Tons", not "short tons"; this builder does not assume the US short ton ORNL never states). |
| `value` | double | Total value, million 2017-constant dollars. |
| `current_value` | double | Total value, million nominal (current-year) dollars. NULL for 2017 and every forecast year: FAF5 does not publish a nominal-dollar figure for the base year or any forecast year -- not a withheld value. |
| `tmiles` | double | Total ton-miles, million ton-miles. US domestic portion only; for a foreign trade the distance is measured to/from the border, coastal zone, or (for air) the last/first US airport. |

Generated from `table:columns` in [collection.json](collection.json); see
the [agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Top flows by mode (default) | The top 500 domestic zone-to-zone flows by value (2024), drawn as lines between zone internal points, colored by each pair's dominant mode and widened by value. |
| Crude petroleum by pipeline | Every domestic crude-petroleum (SCTG2 16) pipeline flow (2024), not limited to a top-N cutoff. |

## Source and license

Producer: [Bureau of Transportation Statistics](https://www.bts.gov/), [Oak Ridge National Laboratory](https://faf.ornl.gov/faf5/).
Original source: [FHWA/BTS Freight Analysis Framework, version 5 (FAF5) Regional Database](https://faf.ornl.gov/faf5/).
- [FAF5.7.1 regional database (CSV)](https://faf.ornl.gov/faf5/Data/Download_Files/FAF5.7.1.zip)
- [FAF5_metadata.xlsx (data dictionary and official code lists)](https://faf.ornl.gov/faf5/data/FAF5_metadata.xlsx)
- [FAF5 User Guide](https://www.bts.gov/sites/bts.dot.gov/files/2021-02/FAF5-User-Guide.pdf)
- [Census Bureau Standard Classification of Transported Goods (SCTG) commodity codes](https://www.census.gov/programs-surveys/cfs/technical-documentation/commodity-codes.2012.html)

License: [Public domain (US government work)](https://www.usa.gov/government-copyright). faf.ornl.gov carries no separate copyright notice on the regional database download itself; this builder treats it as a US-government work (17 U.S.C. 105), the same basis this catalog uses for every other federal statistical source, and the basis BTS states explicitly for the sibling `faf5_zones` and `faf5_network` NTAD layers built from the same FAF5 program ("This NTAD dataset is a work of the United States government ... available for unrestricted public use").

Attribution: *U.S. Department of Transportation, Bureau of Transportation Statistics and Federal Highway Administration, Freight Analysis Framework, version 5*

Cite as: *U.S. Department of Transportation, Bureau of Transportation Statistics and Federal Highway Administration, Freight Analysis Framework, version 5 (FAF5), regional database. https://faf.ornl.gov/faf5/*

Changes from the source: the one wide FAF5.7.1 CSV (one row per origin/destination/commodity/mode/trade-type/distance-band combination, with a `tons_YYYY`/`value_YYYY`/`current_value_YYYY`/ `tmiles_YYYY` column per year) is reshaped into a long table, one row per combination per year, and partitioned by year as Hive `year=YYYY` directories (base year 2017, annual estimates 2018-2024, decadal forecasts 2030/2035/2040/2045/2050). `current_value` (nominal dollars) only exists for 2018-2024 in the source and is NULL for 2017 and every forecast year, which is a source gap, not a withheld value. `sctg2`/`dms_mode`/`fr_inmode`/`fr_outmode`/`trade_type`/`dist_band` are decoded into sibling `_description` columns from ORNL's own FAF5_metadata.xlsx code tables, joined at build time rather than hand-transcribed; the code columns themselves are kept verbatim. Columns marked *Derived.* are computed by this catalog; every other value is as BTS/FHWA published it.
The producer does not endorse this mirror.
