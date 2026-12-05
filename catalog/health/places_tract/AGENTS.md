# Agent guide: PLACES census tract

Geometry-free table, 83,522 rows, 2025 release. GeoParquet-free
Parquet (no geometry column), zstd. Public domain. `point_lon`/
`point_lat` are the source's own representative point, kept as plain
numbers, not a geometry column -- join to TIGER via `geoid` for a real
boundary.

A separate `places_tract_points.parquet` asset (`points` key) carries this collection's five headline measures with a real point geometry column, the source's own representative point. It is the GeoParquet reference for this collection's PMTiles. Use it to map points directly; use the main table above for the full 40-measure analysis.

Data: `https://data.source.coop/portolan-mirrors/us-federal-data/health/places_tract/places_tract.parquet`

## Keys

| Column | Use |
|---|---|
| `geoid` | Joins to US Census TIGER/Line `tract` GEOID at the pinned vintage (2026). |
| `county_geoid` | Many-to-one: joins this tract's own 5-digit county (or Connecticut planning region) code to `health/places_county`. |

## Measure-id decode table

| Category | measure_id | Definition (CDC's own text) |
|---|---|---|
| [Health Outcomes](https://www.cdc.gov/places/measure-definitions/health-outcomes.html) | `arthritis` | Model-based estimate for crude prevalence of arthritis among adults, 2023 |
| [Health Outcomes](https://www.cdc.gov/places/measure-definitions/health-outcomes.html) | `bphigh` | Model-based estimate for crude prevalence of high blood pressure among adults, 2023 |
| [Health Outcomes](https://www.cdc.gov/places/measure-definitions/health-outcomes.html) | `cancer` | Model-based estimate for crude prevalence of cancer (non-skin) or melanoma among adults, 2023 |
| [Health Outcomes](https://www.cdc.gov/places/measure-definitions/health-outcomes.html) | `casthma` | Model-based estimate for crude prevalence of current asthma among adults, 2023 |
| [Health Outcomes](https://www.cdc.gov/places/measure-definitions/health-outcomes.html) | `chd` | Model-based estimate for crude prevalence of coronary heart disease among adults, 2023 |
| [Health Outcomes](https://www.cdc.gov/places/measure-definitions/health-outcomes.html) | `copd` | Model-based estimate for crude prevalence of chronic obstructive pulmonary disease among adults, 2023 |
| [Health Outcomes](https://www.cdc.gov/places/measure-definitions/health-outcomes.html) | `depression` | Model-based estimate for crude prevalence of depression among adults, 2023 |
| [Health Outcomes](https://www.cdc.gov/places/measure-definitions/health-outcomes.html) | `diabetes` | Model-based estimate for crude prevalence of diagnosed diabetes among adults, 2023 |
| [Health Outcomes](https://www.cdc.gov/places/measure-definitions/health-outcomes.html) | `highchol` | Model-based estimate for crude prevalence of high cholesterol among adults who have ever been screened, 2023 |
| [Health Outcomes](https://www.cdc.gov/places/measure-definitions/health-outcomes.html) | `obesity` | Model-based estimate for crude prevalence of obesity among adults, 2023 |
| [Health Outcomes](https://www.cdc.gov/places/measure-definitions/health-outcomes.html) | `stroke` | Model-based estimate for crude prevalence of stroke among adults, 2023 |
| [Health Outcomes](https://www.cdc.gov/places/measure-definitions/health-outcomes.html) | `teethlost` | Model-based estimate for crude prevalence of all teeth lost among adults aged >=65 years, 2022 |
| [Prevention](https://www.cdc.gov/places/measure-definitions/prevention.html) | `access2` | Model-based estimate for crude prevalence of current lack of health insurance among adults aged 18-64 years, 2023 |
| [Prevention](https://www.cdc.gov/places/measure-definitions/prevention.html) | `bpmed` | Model-based estimate for crude prevalence of taking medicine to control high blood pressure among adults with high blood pressure, 2023 |
| [Prevention](https://www.cdc.gov/places/measure-definitions/prevention.html) | `checkup` | Model-based estimate for crude prevalence of routine checkup within the past year among adults, 2023 |
| [Prevention](https://www.cdc.gov/places/measure-definitions/prevention.html) | `cholscreen` | Model-based estimate for crude prevalence of cholesterol screening within the past 5 years among adults, 2023 |
| [Prevention](https://www.cdc.gov/places/measure-definitions/prevention.html) | `colon_screen` | Model-based estimate for crude prevalence of colorectal cancer screening among adults aged 45–75 years, 2022 |
| [Prevention](https://www.cdc.gov/places/measure-definitions/prevention.html) | `dental` | Model-based estimate for crude prevalence of visited dentist or dental clinic in the past year among adults, 2022 |
| [Prevention](https://www.cdc.gov/places/measure-definitions/prevention.html) | `mammouse` | Model-based estimate for crude prevalence of mammography use among women aged 50–74 years, 2022 |
| [Health Risk Behaviors](https://www.cdc.gov/places/measure-definitions/health-risk-behaviors.html) | `binge` | Model-based estimate for crude prevalence of binge drinking among adults, 2023 |
| [Health Risk Behaviors](https://www.cdc.gov/places/measure-definitions/health-risk-behaviors.html) | `csmoking` | Model-based estimate for crude prevalence of current cigarette smoking among adults, 2023 |
| [Health Risk Behaviors](https://www.cdc.gov/places/measure-definitions/health-risk-behaviors.html) | `lpa` | Model-based estimate for crude prevalence of no leisure-time physical activity among adults, 2023 |
| [Health Risk Behaviors](https://www.cdc.gov/places/measure-definitions/health-risk-behaviors.html) | `sleep` | Model-based estimate for crude prevalence of short sleep duration among adults, 2022 |
| [Disability](https://www.cdc.gov/places/measure-definitions/disability.html) | `hearing` | Model-based estimate for crude prevalence of hearing disability among adults, 2023 |
| [Disability](https://www.cdc.gov/places/measure-definitions/disability.html) | `vision` | Model-based estimate for crude prevalence of vision disability among adults, 2023 |
| [Disability](https://www.cdc.gov/places/measure-definitions/disability.html) | `cognition` | Model-based estimate for crude prevalence of cognitive disability among adults, 2023 |
| [Disability](https://www.cdc.gov/places/measure-definitions/disability.html) | `mobility` | Model-based estimate for crude prevalence of mobility disability among adults, 2023 |
| [Disability](https://www.cdc.gov/places/measure-definitions/disability.html) | `selfcare` | Model-based estimate for crude prevalence of self-care disability among adults, 2023 |
| [Disability](https://www.cdc.gov/places/measure-definitions/disability.html) | `indeplive` | Model-based estimate for crude prevalence of independent living disability among adults, 2023 |
| [Disability](https://www.cdc.gov/places/measure-definitions/disability.html) | `disability` | Model-based estimate for crude prevalence of any disability among adults, 2023 |
| [Health Status](https://www.cdc.gov/places/measure-definitions/health-status.html) | `ghlth` | Model-based estimate for crude prevalence of fair or poor health among adults, 2023 |
| [Health Status](https://www.cdc.gov/places/measure-definitions/health-status.html) | `mhlth` | Model-based estimate for crude prevalence of frequent mental distress among adults, 2023 |
| [Health Status](https://www.cdc.gov/places/measure-definitions/health-status.html) | `phlth` | Model-based estimate for crude prevalence of frequent physical distress among adults, 2023 |
| [Health-Related Social Needs](https://www.cdc.gov/places/measure-definitions/health-related-social-needs.html) | `loneliness` | Model-based estimate for crude prevalence of feeling socially isolated among adults, 2023 |
| [Health-Related Social Needs](https://www.cdc.gov/places/measure-definitions/health-related-social-needs.html) | `foodstamp` | Model-based estimate for crude prevalence of received food stamps in the past 12 months among adults, 2023 |
| [Health-Related Social Needs](https://www.cdc.gov/places/measure-definitions/health-related-social-needs.html) | `foodinsecu` | Model-based estimate for crude prevalence of food insecurity in the past 12 months among adults, 2023 |
| [Health-Related Social Needs](https://www.cdc.gov/places/measure-definitions/health-related-social-needs.html) | `housinsecu` | Model-based estimate for crude prevalence of housing insecurity in the past 12 months among adults, 2023 |
| [Health-Related Social Needs](https://www.cdc.gov/places/measure-definitions/health-related-social-needs.html) | `shututility` | Model-based estimate for crude prevalence of utility services threat in the past 12 months among adults, 2023 |
| [Health-Related Social Needs](https://www.cdc.gov/places/measure-definitions/health-related-social-needs.html) | `lacktrpt` | Model-based estimate for crude prevalence of lack of reliable transportation in the past 12 months among adults, 2023 |
| [Health-Related Social Needs](https://www.cdc.gov/places/measure-definitions/health-related-social-needs.html) | `emotionspt` | Model-based estimate for crude prevalence of lack of social and emotional support among adults, 2023 |

Every `<measure>_crudeprev`/`<measure>_adjprev` column is a percentage
(0-100); every `<measure>_crude95ci`/`<measure>_adj95ci` column is CDC's
own 95% confidence interval, kept verbatim as `(low, high)` text --
parse it with a regex (see the uncertainty recipe below) rather than a
cast.

## Kentucky and Pennsylvania (measured)

Measured: 1,299 Kentucky and 3,408 Pennsylvania row(s) in this release. 35 of the 40 measures are NULL on every one of those rows (for example `access2_crudeprev`, confirmed NULL on 100% of them). The five measures built from 2022 BRFSS are retained: `colon_screen`, `dental`, `mammouse`, `sleep`, `teethlost`.
<!-- claim-check: places-ky-pa-null-not-zero
SELECT geoid, state_abbr FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_tract/places_tract.parquet') WHERE state_abbr IN ('KY', 'PA') AND access2_crudeprev IS NOT NULL LIMIT 10;
-->

## Measured TIGER join

- 83,522/83,522 rows matched a
  TIGER/Line 2026 `tract` GEOID.
- 0 row(s) in this collection matched no TIGER feature.
- 2,007 of the 85,529 TIGER features carry no row from this collection.

## PMTiles size (measured)

z0-z9, max tile
511,289 bytes, z0 tile
26,146 bytes. Command:

```
tylertoo tiles places_tract_tiling_input.parquet places_tract.pmtiles --layer-name places_tract --max-zoom auto:12 --name "PLACES census tract" --description "PLACES census tract headline measures (2025 release), joined to TIGER geometry." --attribution "CDC PLACES (public domain); TIGER/Line boundaries (public domain)" --spill-dir <tmp dir> --memory-limit 1500MB -f --no-collapse --include-property geoid --include-property total_population --include-property ci_width --include-property diabetes_crudeprev --include-property mhlth_crudeprev --include-property access2_crudeprev --include-property foodinsecu_crudeprev --include-property county_name --include-property state_abbr
```

## Recipes (all run against this release's output)

Top 10 census tracts by diabetes prevalence:

```sql
SELECT geoid, diabetes_crudeprev
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_tract/places_tract.parquet')
ORDER BY diabetes_crudeprev DESC NULLS LAST
LIMIT 10;
```

Diabetes confidence-interval width (uncertainty), parsed from the CI
string:

```sql
SELECT geoid, diabetes_crudeprev,
       CAST(regexp_extract(diabetes_crude95ci, '\(\s*([\-0-9.]+)', 1) AS DOUBLE) AS ci_low,
       CAST(regexp_extract(diabetes_crude95ci, ',\s*([\-0-9.]+)\s*\)', 1) AS DOUBLE) AS ci_high
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_tract/places_tract.parquet')
WHERE diabetes_crude95ci IS NOT NULL
ORDER BY ci_high - ci_low DESC
LIMIT 10;
```

Rows with every measure NULL (Kentucky/Pennsylvania in this release):

```sql
SELECT geoid, diabetes_crudeprev, access2_crudeprev, csmoking_crudeprev
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_tract/places_tract.parquet')
WHERE diabetes_crudeprev IS NULL
LIMIT 5;
```

Worst 10 states by average frequent mental distress (mental health):

```sql
SELECT state_abbr, round(avg(mhlth_crudeprev), 1) AS avg_mhlth_crudeprev, count(*) AS n
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_tract/places_tract.parquet')
WHERE mhlth_crudeprev IS NOT NULL
GROUP BY state_abbr
ORDER BY avg_mhlth_crudeprev DESC
LIMIT 10;
```

Cross-collection: 10 tracts whose diabetes prevalence sits furthest
above their own county's rate, joined on `county_geoid`:

```sql
SELECT t.geoid AS tract_geoid, t.diabetes_crudeprev AS tract_diabetes,
       c.diabetes_crudeprev AS county_diabetes,
       t.diabetes_crudeprev - c.diabetes_crudeprev AS gap_over_county
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_tract/places_tract.parquet') t
JOIN read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_county/places_county.parquet') c ON t.county_geoid = c.geoid
WHERE t.diabetes_crudeprev IS NOT NULL AND c.diabetes_crudeprev IS NOT NULL
ORDER BY gap_over_county DESC
LIMIT 10;
```

## How this file was built

`tools/build_places.py` downloads CDC's GIS-friendly wide CSV for this
geography from its Socrata dataset (`$limit` set above the measured row
count, one request, no pagination needed), casts every
`<measure>_crudeprev`/`<measure>_adjprev` column to a number and keeps
every `<measure>_crude95ci`/`<measure>_adj95ci` column as text, parses
the source's own `geolocation` WKT point into plain `point_lon`/
`point_lat` numbers, and writes one sorted Parquet file. Measure full
names and categories are decoded at build time from Socrata's own column
metadata (`measure_descriptions`) and CDC's measure-definitions category
pages. No suppression handling is called (`tools/lib/nulls.py`): PLACES
leaves a missing estimate blank in the source CSV rather than coding it,
so a blank already becomes NULL on cast.

## Related collections

- [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json): the `tract` geometry this collection's PMTiles are tiled from.
- `health/places_county`, `health/places_place`, `health/places_zcta` (this catalog): the same 2025 release at the other three geographies.
