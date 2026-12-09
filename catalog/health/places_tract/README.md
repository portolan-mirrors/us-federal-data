# PLACES census tract

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/health/places_tract/collection.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)

CDC [PLACES: Local Data for Better Health](https://www.cdc.gov/places/index.html), 2025 release,
census tract level: **83,522 rows**, one per census tract, with
40 model-based health measures. Each measure has a crude prevalence only. The
[Health README](../README.md) says what PLACES is, and the
[decode table](../AGENTS.md#measure-ids) defines each measure id.
<!-- claim-check: places-row-count
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_tract/places_tract.parquet') HAVING n != 83522;
-->

## Quick Start

```sql
INSTALL httpfs; LOAD httpfs;
SELECT geoid, county_name, state_abbr, total_population, diabetes_crudeprev
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_tract/places_tract.parquet')
ORDER BY diabetes_crudeprev DESC NULLS LAST, geoid
LIMIT 10;
```

Result:

| geoid | county_name | state_abbr | total_population | diabetes_crudeprev |
|---|---|---|---|---|
| 06075980501 | San Francisco | CA | 125 | 50.8 |
| 36081042600 | Queens | NY | 364 | 50.3 |
| 39035112100 | Cuyahoga | OH | 1,649 | 39.0 |
| 13121003700 | Fulton | GA | 191 | 38.8 |
| 48141001800 | El Paso | TX | 1,156 | 38.1 |
| 06037980014 | Los Angeles | CA | 150 | 37.1 |
| 39035152701 | Cuyahoga | OH | 2,401 | 37.1 |
| 01097001501 | Mobile | AL | 1,142 | 35.3 |
| 06037980017 | Los Angeles | CA | 1,192 | 35.3 |
| 48141002000 | El Paso | TX | 2,312 | 35.3 |
<!-- claim-check: places-quick-start-result
SELECT geoid, diabetes_crudeprev FROM (
SELECT geoid, county_name, state_abbr, total_population, diabetes_crudeprev
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_tract/places_tract.parquet')
ORDER BY diabetes_crudeprev DESC NULLS LAST, geoid
LIMIT 10)
WHERE (geoid, diabetes_crudeprev) NOT IN (VALUES ('06075980501', 50.8), ('36081042600', 50.3), ('39035112100', 39.0), ('13121003700', 38.8), ('48141001800', 38.1), ('06037980014', 37.1), ('39035152701', 37.1), ('01097001501', 35.3), ('06037980017', 35.3), ('48141002000', 35.3));
-->

## Points copy, PMTiles and styles

The `points` asset, `places_tract_points.parquet`, is a GeoParquet file with one point per row and these columns: `geoid`, `county_name`, `state_abbr`, `total_population`, `diabetes_crudeprev`, `mhlth_crudeprev`, `access2_crudeprev`, `foodinsecu_crudeprev`, `ci_width`. `table:columns` of the `points` asset in [collection.json](collection.json) describes each column. The PMTiles polygons come from a TIGER/Line 2026 `tract` join that the build makes for the tiles and does not publish as a file. The five map styles draw those polygons.

## Suggested uses

- Make census tract maps. CDC's [census tract dataset record](https://data.cdc.gov/api/views/yjkw-uj5s.json) states: "These data can be joined with the Census tract 2023 boundary file in a GIS system to produce maps for 40 measures at the census tract level."
- Compare a tract with its county: [AGENTS.md](AGENTS.md) has a tested join to `health/places_county` on `county_geoid`.

## Limitations

The [Health README](../README.md#limits-shared-by-all-four-collections) has the limits that the four PLACES tables share.

**Coverage.** 2,007 of the 85,529 TIGER/Line 2026 `tract` features have no row, 893 of them under a state FIPS prefix that has rows in this table. [AGENTS.md](AGENTS.md#measured-tiger-join) has the detail.

**Measures with no estimate.** 23,154 of the 83,522 rows have no estimate for one or more measures.
<!-- claim-check: places-rows-having-a-null
SELECT n FROM (SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_tract/places_tract.parquet') WHERE COLUMNS('_crudeprev$') IS NOT NULL) WHERE n != 60368;
-->

By state: KY and PA have no estimate for 35 of the 40 measures; CO, FL, OR, SD, TN, TX, VT, WA and WY have no estimate for 7 of the 40 measures. Each other state has an estimate for each measure.
<!-- claim-check: places-measures-having-no-estimate-by-state
SELECT state_abbr, k FROM (
  SELECT state_abbr, len(list_filter([*COLUMNS('_crudeprev$')], lambda est: est = 0)) AS k
  FROM (SELECT state_abbr, count(COLUMNS('_crudeprev$'))
        FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_tract/places_tract.parquet') GROUP BY state_abbr))
WHERE k != CASE WHEN state_abbr IN ('KY', 'PA') THEN 35 WHEN state_abbr IN ('CO', 'FL', 'OR', 'SD', 'TN', 'TX', 'VT', 'WA', 'WY') THEN 7 ELSE 0 END;
-->

[AGENTS.md](AGENTS.md#measured-gaps) has the table by measure. Read the [NULL rule](../AGENTS.md#null-values) before you fill or count a missing value.

**Prevalence variant.** This table has no `_adjprev` and no `_adj95ci` column, and its maps use crude prevalence. [Prevalence variants](../README.md#limits-shared-by-all-four-collections) gives the variant of each collection.

## Files

| Asset | File | Size |
|---|---|---|
| Parquet | [`places_tract.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/health/places_tract/places_tract.parquet) | 14.3 MB |
| PMTiles | [`places_tract.pmtiles`](https://data.source.coop/portolan-mirrors/us-federal-data/health/places_tract/places_tract.pmtiles) | 58.7 MB |
| GeoParquet | [`places_tract_points.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/health/places_tract/places_tract_points.parquet) | 4.9 MB |

Row count: 83,522 (`table:row_count` in
[collection.json](collection.json)).

## Schema

| Column | Type | Description |
|---|---|---|
| `geoid` | string | 11-digit census tract FIPS code. Joins to US Census TIGER/Line geometry at this collection's own geography. |
| `county_geoid` | string | 5-digit county (or Connecticut planning region) FIPS code this tract sits in. Many-to-one: several tracts share one county_geoid. |
| `state_abbr` | string | State abbreviation, as CDC reports it. |
| `state_name` | string | State name, as CDC reports it. |
| `county_name` | string | County name, as CDC reports it. Informational; geoid is the join key. |
| `total_population` | int64 | Total population, as CDC publishes it with this release. CDC's column description: "Total population of Census 2020". |
| `total_population_18plus` | int64 | Population aged 18 and over, as CDC publishes it with this release. CDC's column description: "Total population 18 and plus of Census 2020". Not the denominator of every measure: see the [measure ids](../AGENTS.md#measure-ids). |
| `<measure>_crudeprev` | float64 | See [column suffixes](../AGENTS.md#column-suffixes). 40 columns. |
| `<measure>_crude95ci` | string | See [column suffixes](../AGENTS.md#column-suffixes). 40 columns. |
| `point_lon` | float64 | Derived. Longitude in degrees, parsed from the source geolocation field. CDC's column description: "Latitude, Longitude of tract centroid (Format: Point(Longitude Latitude))". A plain number, not a geometry column. |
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
Original source: [CDC PLACES, Census Tract Data (GIS Friendly Format), 2025 release](https://data.cdc.gov/d/yjkw-uj5s).
- [PLACES Census Tract Data (GIS Friendly Format), 2025 release, Socrata SODA export](https://data.cdc.gov/resource/yjkw-uj5s.csv?$limit=200000)

License: [Public domain (US government work)](https://www.usa.gov/government-copyright). The basis is in the [Health README](../README.md#license).

Attribution: *Centers for Disease Control and Prevention, PLACES: Local Data for Better Health, in partnership with the Robert Wood Johnson Foundation and the CDC Foundation*

Cite as: *Centers for Disease Control and Prevention (CDC). PLACES: Local Data for Better Health, Census Tract Data, 2025 release. https://www.cdc.gov/places/index.html*

Changes from the source: the id fields are renamed (tractfips to geoid, countyfips to county_geoid, stateabbr to state_abbr, statedesc to state_name, countyname to county_name, totalpopulation to total_population, totalpop18plus to total_population_18plus); the column mobility_crudeprev_ is named mobility_crudeprev (see AGENTS.md, Source handling); the geolocation point is split into point_lon and point_lat; a blank cell stays NULL, never 0. Columns marked *Derived.* are computed by this catalog; every other value is as published.
The producer does not endorse this mirror.
