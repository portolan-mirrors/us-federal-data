# PLACES ZCTA

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/health/places_zcta/collection.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)

CDC [PLACES: Local Data for Better Health](https://www.cdc.gov/places/index.html), 2025 release,
ZCTA level: **32,520 rows**, one per ZIP Code Tabulation Area (ZCTA), with
40 model-based health measures. Each measure has a crude prevalence only. The
[Health README](../README.md) says what PLACES is, and the
[decode table](../AGENTS.md#measure-ids) defines each measure id.
<!-- claim-check: places-row-count
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_zcta/places_zcta.parquet') HAVING n != 32520;
-->

## Quick Start

```sql
INSTALL httpfs; LOAD httpfs;
SELECT geoid, total_population, diabetes_crudeprev
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_zcta/places_zcta.parquet')
ORDER BY diabetes_crudeprev DESC NULLS LAST, geoid
LIMIT 10;
```

Result:

| geoid | total_population | diabetes_crudeprev |
|---|---|---|
| 39193 | 510 | 40.7 |
| 90073 | 936 | 36.9 |
| 90822 | 54 | 35.5 |
| 45428 | 303 | 35.3 |
| 36723 | 220 | 34.3 |
| 29046 | 71 | 32.2 |
| 75886 | 2,959 | 31.7 |
| 53295 | 114 | 31.5 |
| 38740 | 393 | 31.3 |
| 44510 | 2,034 | 31.0 |
<!-- claim-check: places-quick-start-result
SELECT geoid, diabetes_crudeprev FROM (
SELECT geoid, total_population, diabetes_crudeprev
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_zcta/places_zcta.parquet')
ORDER BY diabetes_crudeprev DESC NULLS LAST, geoid
LIMIT 10)
WHERE (geoid, diabetes_crudeprev) NOT IN (VALUES ('39193', 40.7), ('90073', 36.9), ('90822', 35.5), ('45428', 35.3), ('36723', 34.3), ('29046', 32.2), ('75886', 31.7), ('53295', 31.5), ('38740', 31.3), ('44510', 31.0));
-->

## Points copy, PMTiles and styles

The `points` asset, `places_zcta_points.parquet`, is a GeoParquet file with one point per row and these columns: `geoid`, `total_population`, `diabetes_crudeprev`, `mhlth_crudeprev`, `access2_crudeprev`, `foodinsecu_crudeprev`, `ci_width`. `table:columns` of the `points` asset in [collection.json](collection.json) describes each column. The PMTiles polygons come from a TIGER/Line 2026 `zcta` join that the build makes for the tiles and does not publish as a file. The five map styles draw those polygons.

## Suggested uses

- Make ZCTA maps. CDC's [ZCTA dataset record](https://data.cdc.gov/api/views/kee5-23sr.json) states: "These data can be joined with the Census 2020 ZCTA boundary file in a GIS system to produce maps for 40 measures at the ZCTA level."

## Limitations

The [Health README](../README.md#limits-shared-by-all-four-collections) has the limits that the four PLACES tables share.

**Coverage.** This table has no state column. 1,271 of the 33,791 TIGER/Line 2026 `zcta` features have no row. [AGENTS.md](AGENTS.md#measured-tiger-join) has the detail.

**Measures with no estimate.** 8,383 of the 32,520 rows have no estimate for one or more measures.
<!-- claim-check: places-rows-having-a-null
SELECT n FROM (SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_zcta/places_zcta.parquet') WHERE COLUMNS('_crudeprev$') IS NOT NULL) WHERE n != 24137;
-->

[AGENTS.md](AGENTS.md#measured-gaps) has the table by measure and an approximation of the states by ZCTA code range. Read the [NULL rule](../AGENTS.md#null-values) before you fill or count a missing value.

**Prevalence variant.** This table has no `_adjprev` and no `_adj95ci` column, and its maps use crude prevalence. [Prevalence variants](../README.md#limits-shared-by-all-four-collections) gives the variant of each collection.

## Files

| Asset | File | Size |
|---|---|---|
| Parquet | [`places_zcta.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/health/places_zcta/places_zcta.parquet) | 5.5 MB |
| PMTiles | [`places_zcta.pmtiles`](https://data.source.coop/portolan-mirrors/us-federal-data/health/places_zcta/places_zcta.pmtiles) | 13.2 MB |
| GeoParquet | [`places_zcta_points.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/health/places_zcta/places_zcta_points.parquet) | 2.0 MB |

Row count: 32,520 (`table:row_count` in
[collection.json](collection.json)).

## Schema

| Column | Type | Description |
|---|---|---|
| `geoid` | string | 5-digit ZIP Code Tabulation Area code. Joins to US Census TIGER/Line geometry at this collection's own geography. |
| `total_population` | int64 | Total population, as CDC publishes it with this release. CDC's column description: "Total population of Census 2020". |
| `total_population_18plus` | int64 | Population aged 18 and over, as CDC publishes it with this release. CDC's column description: "Total population 18 and plus of Census 2020". Not the denominator of every measure: see the [measure ids](../AGENTS.md#measure-ids). |
| `<measure>_crudeprev` | float64 | See [column suffixes](../AGENTS.md#column-suffixes). 40 columns. |
| `<measure>_crude95ci` | string | See [column suffixes](../AGENTS.md#column-suffixes). 40 columns. |
| `point_lon` | float64 | Derived. Longitude in degrees, parsed from the source geolocation field. CDC's column description: "Latitude, Longitude of ZCTA centroid (Format: Point(Longitude Latitude))". A plain number, not a geometry column. |
| `point_lat` | float64 | Derived. Latitude in degrees, parsed from the same field as point_lon. |

A row with a name in angle brackets stands for one column per id. `table:columns` lists each column.

Generated from `table:columns` in [collection.json](collection.json); see
the [agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Chronic disease: diabetes (default) | Teal fill by `diabetes_crudeprev`, the crude prevalence of diagnosed diabetes, in quantile classes. Grey: no estimate. |
| Mental health: frequent mental distress | Cyan fill by `mhlth_crudeprev`, the crude prevalence of frequent mental distress, in quantile classes. Grey: no estimate. |
| Access to care: uninsured (18-64) | Teal-green fill by `access2_crudeprev`, the crude prevalence of current lack of health insurance among adults aged 18-64, in quantile classes. Grey: no estimate. |
| Social needs: food insecurity | Turquoise fill by `foodinsecu_crudeprev`, the crude prevalence of food insecurity in the past 12 months, in quantile classes. Grey: no estimate. |
| Uncertainty: diabetes confidence-interval width | Teal fill by `ci_width`, the upper bound minus the lower bound of `diabetes_crude95ci`, in quantile classes. Darker is a wider interval, not a higher prevalence. Grey: no estimate. |

## Source and license

Producer: [U.S. Centers for Disease Control and Prevention](https://www.cdc.gov/places/index.html).
Original source: [CDC PLACES, ZCTA Data (GIS Friendly Format), 2025 release](https://data.cdc.gov/d/kee5-23sr).
- [PLACES ZCTA Data (GIS Friendly Format), 2025 release, Socrata SODA export](https://data.cdc.gov/resource/kee5-23sr.csv?$limit=200000)

License: [Public domain (US government work)](https://www.usa.gov/government-copyright). The basis is in the [Health README](../README.md#license).

Attribution: *Centers for Disease Control and Prevention, PLACES: Local Data for Better Health, in partnership with the Robert Wood Johnson Foundation and the CDC Foundation*

Cite as: *Centers for Disease Control and Prevention (CDC). PLACES: Local Data for Better Health, ZCTA Data, 2025 release. https://www.cdc.gov/places/index.html*

Changes from the source: the id fields are renamed (zcta5 to geoid, totalpopulation to total_population, totalpop18plus to total_population_18plus); the geolocation point is split into point_lon and point_lat; a blank cell stays NULL, never 0. Columns marked *Derived.* are computed by this catalog; every other value is as published.
The producer does not endorse this mirror.
