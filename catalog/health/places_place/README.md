# PLACES place

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/health/places_place/collection.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)

CDC [PLACES: Local Data for Better Health](https://www.cdc.gov/places/index.html), 2025 release,
place level: **29,923 rows**, one per incorporated or census-designated place, with
40 model-based health measures. Each measure has a crude and an age-adjusted prevalence. The
[Health README](../README.md) says what PLACES is, and the
[decode table](../AGENTS.md#measure-ids) defines each measure id.
<!-- claim-check: places-row-count
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_place/places_place.parquet') HAVING n != 29923;
-->

## Quick Start

```sql
INSTALL httpfs; LOAD httpfs;
SELECT geoid, place_name, state_abbr, total_population, diabetes_crudeprev
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_place/places_place.parquet')
ORDER BY diabetes_crudeprev DESC NULLS LAST, geoid
LIMIT 10;
```

Result:

| geoid | place_name | state_abbr | total_population | diabetes_crudeprev |
|---|---|---|---|---|
| 0130808 | Gordonville | AL | 245 | 35.1 |
| 0108680 | Boykin | AL | 208 | 33.7 |
| 0157912 | Panola | AL | 71 | 32.3 |
| 0177616 | Union | AL | 180 | 32.2 |
| 2820380 | Duncan | MS | 276 | 32.1 |
| 1340812 | Ideal | GA | 407 | 31.7 |
| 3533122 | Homer C Jones | NM | 113 | 31.7 |
| 4843474 | Loma Vista | TX | 117 | 31.6 |
| 3943722 | Lincoln Heights | OH | 3,144 | 31.1 |
| 0501457 | Anthonyville | AR | 135 | 30.9 |
<!-- claim-check: places-quick-start-result
SELECT geoid, diabetes_crudeprev FROM (
SELECT geoid, place_name, state_abbr, total_population, diabetes_crudeprev
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_place/places_place.parquet')
ORDER BY diabetes_crudeprev DESC NULLS LAST, geoid
LIMIT 10)
WHERE (geoid, diabetes_crudeprev) NOT IN (VALUES ('0130808', 35.1), ('0108680', 33.7), ('0157912', 32.3), ('0177616', 32.2), ('2820380', 32.1), ('1340812', 31.7), ('3533122', 31.7), ('4843474', 31.6), ('3943722', 31.1), ('0501457', 30.9));
-->

## Points copy, PMTiles and styles

The `points` asset, `places_place_points.parquet`, is a GeoParquet file with one point per row and these columns: `geoid`, `place_name`, `state_abbr`, `total_population`, `diabetes_adjprev`, `mhlth_adjprev`, `access2_adjprev`, `foodinsecu_adjprev`, `ci_width`. `table:columns` of the `points` asset in [collection.json](collection.json) describes each column. The PMTiles polygons come from a TIGER/Line 2026 `place` join that the build makes for the tiles and does not publish as a file. The five map styles draw those polygons.

## Suggested uses

- Make place maps. CDC's [place dataset record](https://data.cdc.gov/api/views/vgc8-iyc4.json) states: "These data can be joined with the 2020 Census place boundary file in a GIS system to produce maps for 40 measures at the place level."

## Limitations

The [Health README](../README.md#limits-shared-by-all-four-collections) has the limits that the four PLACES tables share.

**Coverage.** 2,766 of the 32,642 TIGER/Line 2026 `place` features have no row, 2,195 of them under a state FIPS prefix that has rows in this table. 47 rows match no TIGER feature and have no polygon on the map. [AGENTS.md](AGENTS.md#measured-tiger-join) has the detail.

**Measures with no estimate.** 7,816 of the 29,923 rows have no estimate for one or more measures.
<!-- claim-check: places-rows-having-a-null
SELECT n FROM (SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_place/places_place.parquet') WHERE COLUMNS('_crudeprev$') IS NOT NULL) WHERE n != 22107;
-->

By state: KY and PA have no estimate for 35 of the 40 measures; CO, FL, OR, SD, TN, TX, VT, WA and WY have no estimate for 7 of the 40 measures. Each other state has an estimate for each measure.
<!-- claim-check: places-measures-having-no-estimate-by-state
SELECT state_abbr, k FROM (
  SELECT state_abbr, len(list_filter([*COLUMNS('_crudeprev$')], lambda est: est = 0)) AS k
  FROM (SELECT state_abbr, count(COLUMNS('_crudeprev$'))
        FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_place/places_place.parquet') GROUP BY state_abbr))
WHERE k != CASE WHEN state_abbr IN ('KY', 'PA') THEN 35 WHEN state_abbr IN ('CO', 'FL', 'OR', 'SD', 'TN', 'TX', 'VT', 'WA', 'WY') THEN 7 ELSE 0 END;
-->

[AGENTS.md](AGENTS.md#measured-gaps) has the table by measure. Read the [NULL rule](../AGENTS.md#null-values) before you fill or count a missing value.

**Prevalence variant.** The map styles and the GeoParquet copy of this collection use age-adjusted prevalence (`_adjprev`). [Prevalence variants](../README.md#limits-shared-by-all-four-collections) gives the variant of each collection.

## Files

| Asset | File | Size |
|---|---|---|
| Parquet | [`places_place.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/health/places_place/places_place.parquet) | 9.7 MB |
| PMTiles | [`places_place.pmtiles`](https://data.source.coop/portolan-mirrors/us-federal-data/health/places_place/places_place.pmtiles) | 9.5 MB |
| GeoParquet | [`places_place_points.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/health/places_place/places_place_points.parquet) | 2.0 MB |

Row count: 29,923 (`table:row_count` in
[collection.json](collection.json)).

## Schema

| Column | Type | Description |
|---|---|---|
| `geoid` | string | 7-digit place FIPS code (2-digit state + 5-digit place). Joins to US Census TIGER/Line geometry at this collection's own geography. |
| `state_abbr` | string | State abbreviation, as CDC reports it. |
| `state_name` | string | State name, as CDC reports it. |
| `place_name` | string | Place name. Derived: renamed from the source field locationname. The source field placename is dropped (see AGENTS.md, Source handling). |
| `total_population` | int64 | Total population, as CDC publishes it with this release. CDC's column description: "Total Population". |
| `total_population_18plus` | int64 | Population aged 18 and over, as CDC publishes it with this release. CDC's column description: "Total population 18 and plus". Not the denominator of every measure: see the [measure ids](../AGENTS.md#measure-ids). |
| `<measure>_crudeprev` | float64 | See [column suffixes](../AGENTS.md#column-suffixes). 40 columns. |
| `<measure>_crude95ci` | string | See [column suffixes](../AGENTS.md#column-suffixes). 40 columns. |
| `<measure>_adjprev` | float64 | See [column suffixes](../AGENTS.md#column-suffixes). 40 columns. |
| `<measure>_adj95ci` | string | See [column suffixes](../AGENTS.md#column-suffixes). 40 columns. |
| `point_lon` | float64 | Derived. Longitude in degrees, parsed from the source geolocation field. CDC's column description: "Latitude, Longitude of place centroid (Format: Point(Longitude Latitude))". A plain number, not a geometry column. |
| `point_lat` | float64 | Derived. Latitude in degrees, parsed from the same field as point_lon. |

A row with a name in angle brackets stands for one column per id. `table:columns` lists each column.

Generated from `table:columns` in [collection.json](collection.json); see
the [agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Chronic disease: diabetes (default) | Teal fill by `diabetes_adjprev`, the age-adjusted prevalence of diagnosed diabetes, in quantile classes. Grey: no estimate. |
| Mental health: frequent mental distress | Cyan fill by `mhlth_adjprev`, the age-adjusted prevalence of frequent mental distress, in quantile classes. Grey: no estimate. |
| Access to care: uninsured (18-64) | Teal-green fill by `access2_adjprev`, the age-adjusted prevalence of current lack of health insurance among adults aged 18-64, in quantile classes. Grey: no estimate. |
| Social needs: food insecurity | Turquoise fill by `foodinsecu_adjprev`, the age-adjusted prevalence of food insecurity in the past 12 months, in quantile classes. Grey: no estimate. |
| Uncertainty: diabetes confidence-interval width | Teal fill by `ci_width`, the upper bound minus the lower bound of `diabetes_adj95ci`, in quantile classes. Darker is a wider interval, not a higher prevalence. Grey: no estimate. |

## Source and license

Producer: [U.S. Centers for Disease Control and Prevention](https://www.cdc.gov/places/index.html).
Original source: [CDC PLACES, Place Data (GIS Friendly Format), 2025 release](https://data.cdc.gov/d/vgc8-iyc4).
- [PLACES Place Data (GIS Friendly Format), 2025 release, Socrata SODA export](https://data.cdc.gov/resource/vgc8-iyc4.csv?$limit=200000)

License: [Public domain (US government work)](https://www.usa.gov/government-copyright). The basis is in the [Health README](../README.md#license).

Attribution: *Centers for Disease Control and Prevention, PLACES: Local Data for Better Health, in partnership with the Robert Wood Johnson Foundation and the CDC Foundation*

Cite as: *Centers for Disease Control and Prevention (CDC). PLACES: Local Data for Better Health, Place Data, 2025 release. https://www.cdc.gov/places/index.html*

Changes from the source: the id fields are renamed (placefips to geoid, stateabbr to state_abbr, statedesc to state_name, locationname to place_name, totalpopulation to total_population, totalpop18plus to total_population_18plus); the field placename is dropped and the isolation_* columns are named loneliness_* (see AGENTS.md, Source handling); the geolocation point is split into point_lon and point_lat; a blank cell stays NULL, never 0. Columns marked *Derived.* are computed by this catalog; every other value is as published.
The producer does not endorse this mirror.
