# PLACES county

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/health/places_county/collection.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)

CDC [PLACES: Local Data for Better Health](https://www.cdc.gov/places/index.html), 2025 release,
county level: **3,143 rows**, one per county or county equivalent, with
40 model-based health measures. Each measure has a crude and an age-adjusted prevalence. The
[Health README](../README.md) says what PLACES is, and the
[decode table](../AGENTS.md#measure-ids) defines each measure id.
<!-- claim-check: places-row-count
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_county/places_county.parquet') HAVING n != 3143;
-->

## Quick Start

```sql
INSTALL httpfs; LOAD httpfs;
SELECT geoid, county_name, state_abbr, total_population, diabetes_crudeprev
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_county/places_county.parquet')
ORDER BY diabetes_crudeprev DESC NULLS LAST, geoid
LIMIT 10;
```

Result:

| geoid | county_name | state_abbr | total_population | diabetes_crudeprev |
|---|---|---|---|---|
| 01063 | Greene | AL | 7,341 | 27.1 |
| 28125 | Sharkey | MS | 3,336 | 25.2 |
| 22107 | Tensas | LA | 3,764 | 25.1 |
| 13243 | Randolph | GA | 6,078 | 24.9 |
| 28053 | Humphreys | MS | 7,216 | 24.7 |
| 01011 | Bullock | AL | 9,897 | 24.6 |
| 01105 | Perry | AL | 7,738 | 24.6 |
| 01085 | Lowndes | AL | 9,717 | 24.1 |
| 01131 | Wilcox | AL | 9,944 | 23.8 |
| 13239 | Quitman | GA | 2,280 | 23.6 |
<!-- claim-check: places-quick-start-result
SELECT geoid, diabetes_crudeprev FROM (
SELECT geoid, county_name, state_abbr, total_population, diabetes_crudeprev
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_county/places_county.parquet')
ORDER BY diabetes_crudeprev DESC NULLS LAST, geoid
LIMIT 10)
WHERE (geoid, diabetes_crudeprev) NOT IN (VALUES ('01063', 27.1), ('28125', 25.2), ('22107', 25.1), ('13243', 24.9), ('28053', 24.7), ('01011', 24.6), ('01105', 24.6), ('01085', 24.1), ('01131', 23.8), ('13239', 23.6));
-->

## Joined copy, PMTiles and styles

The `joined` asset, `places_county_joined.parquet`, is a GeoParquet file with TIGER/Line 2026 county polygons and these columns: `geoid`, `county_name`, `state_abbr`, `total_population`, `diabetes_adjprev`, `mhlth_adjprev`, `access2_adjprev`, `foodinsecu_adjprev`, `ci_width`, `NAMELSAD`. `table:columns` of the `joined` asset in [collection.json](collection.json) describes each column. The PMTiles and the five map styles are built from it. Open the collection in the data browser (link at the top of this page) to switch styles.

## Suggested uses

- Make county maps. CDC's [county dataset record](https://data.cdc.gov/api/views/i46a-9kgh.json) states: "These data can be joined with the census 2023 county boundary file in a GIS system to produce maps for 40 measures at the county level."
- Compare counties: see CDC's [county comparison tool](https://www.cdc.gov/places/tools/county-comparison-tool.html) and [interactive map tool](https://www.cdc.gov/places/tools/interactive-map-tool.html).

## Limitations

The [Health README](../README.md#limits-shared-by-all-four-collections) has the limits that the four PLACES tables share.

**Coverage.** 92 of the 3,235 TIGER/Line 2026 `county` features have no row, 1 of them under a state FIPS prefix that has rows in this table. [AGENTS.md](AGENTS.md#measured-tiger-join) has the detail.

**Measures with no estimate.** 844 of the 3,143 rows have no estimate for one or more measures.
<!-- claim-check: places-rows-having-a-null
SELECT n FROM (SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_county/places_county.parquet') WHERE COLUMNS('_crudeprev$') IS NOT NULL) WHERE n != 2299;
-->

By state: KY and PA have no estimate for 35 of the 40 measures; CO, FL, OR, SD, TN, TX, VT, WA and WY have no estimate for 7 of the 40 measures. Each other state has an estimate for each measure.
<!-- claim-check: places-measures-having-no-estimate-by-state
SELECT state_abbr, k FROM (
  SELECT state_abbr, len(list_filter([*COLUMNS('_crudeprev$')], lambda est: est = 0)) AS k
  FROM (SELECT state_abbr, count(COLUMNS('_crudeprev$'))
        FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_county/places_county.parquet') GROUP BY state_abbr))
WHERE k != CASE WHEN state_abbr IN ('KY', 'PA') THEN 35 WHEN state_abbr IN ('CO', 'FL', 'OR', 'SD', 'TN', 'TX', 'VT', 'WA', 'WY') THEN 7 ELSE 0 END;
-->

[AGENTS.md](AGENTS.md#measured-gaps) has the table by measure. Read the [NULL rule](../AGENTS.md#null-values) before you fill or count a missing value.

**Prevalence variant.** The map styles and the GeoParquet copy of this collection use age-adjusted prevalence (`_adjprev`). [Prevalence variants](../README.md#limits-shared-by-all-four-collections) gives the variant of each collection.

## Files

| Asset | File | Size |
|---|---|---|
| Parquet | [`places_county.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/health/places_county/places_county.parquet) | 1.1 MB |
| PMTiles | [`places_county.pmtiles`](https://data.source.coop/portolan-mirrors/us-federal-data/health/places_county/places_county.pmtiles) | 1.1 MB |
| GeoParquet | [`places_county_joined.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/health/places_county/places_county_joined.parquet) | 43.7 MB |

Row count: 3,143 (`table:row_count` in
[collection.json](collection.json)).

## Schema

| Column | Type | Description |
|---|---|---|
| `geoid` | string | 5-digit county (or Connecticut planning region) FIPS code. Joins to US Census TIGER/Line geometry at this collection's own geography. |
| `state_abbr` | string | State abbreviation, as CDC reports it. |
| `state_name` | string | State name, as CDC reports it. |
| `county_name` | string | County name, as CDC reports it. Informational; geoid is the join key. |
| `total_population` | int64 | Total population, as CDC publishes it with this release. CDC's column description: "Total population of census 2023 estimates". |
| `total_population_18plus` | int64 | Population aged 18 and over, as CDC publishes it with this release. CDC's column description: "Total population 18 and plus of census 2023 estimates". Not the denominator of every measure: see the [measure ids](../AGENTS.md#measure-ids). |
| `<measure>_crudeprev` | float64 | See [column suffixes](../AGENTS.md#column-suffixes). 40 columns. |
| `<measure>_crude95ci` | string | See [column suffixes](../AGENTS.md#column-suffixes). 40 columns. |
| `<measure>_adjprev` | float64 | See [column suffixes](../AGENTS.md#column-suffixes). 40 columns. |
| `<measure>_adj95ci` | string | See [column suffixes](../AGENTS.md#column-suffixes). 40 columns. |
| `point_lon` | float64 | Derived. Longitude in degrees, parsed from the source geolocation field. CDC's column description: "Latitude, Longitude of county centroid (Format: Point(Longitude Latitude))". A plain number, not a geometry column. |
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
Original source: [CDC PLACES, County Data (GIS Friendly Format), 2025 release](https://data.cdc.gov/d/i46a-9kgh).
- [PLACES County Data (GIS Friendly Format), 2025 release, Socrata SODA export](https://data.cdc.gov/resource/i46a-9kgh.csv?$limit=200000)

License: [Public domain (US government work)](https://www.usa.gov/government-copyright). The basis is in the [Health README](../README.md#license).

Attribution: *Centers for Disease Control and Prevention, PLACES: Local Data for Better Health, in partnership with the Robert Wood Johnson Foundation and the CDC Foundation*

Cite as: *Centers for Disease Control and Prevention (CDC). PLACES: Local Data for Better Health, County Data, 2025 release. https://www.cdc.gov/places/index.html*

Changes from the source: the id fields are renamed (countyfips to geoid, stateabbr to state_abbr, statedesc to state_name, countyname to county_name, totalpopulation to total_population, totalpop18plus to total_population_18plus); the geolocation point is split into point_lon and point_lat; a blank cell stays NULL, never 0. Columns marked *Derived.* are computed by this catalog; every other value is as published.
The producer does not endorse this mirror.
