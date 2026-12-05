# PLACES census tract

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/health/places_tract/collection.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)

CDC's [PLACES: Local Data for Better Health](https://www.cdc.gov/places/),
2025 release, census tract level: **83,522 rows**, 40 model-based
measures of chronic disease, prevention, health-risk behavior, health
status, disability and health-related social needs. PLACES is "a
collaboration between CDC, the Robert Wood Johnson Foundation, and the
CDC Foundation" ([County Health Rankings & Roadmaps](https://www.countyhealthrankings.org/explore-health-rankings/use-data/go-beyond-the-snapshot)'s
own description), estimated with a small area estimation methodology
against the [Behavioral Risk Factor Surveillance System](https://www.cdc.gov/brfss/),
Census and American Community Survey data -- **modeled estimates, not a
direct local survey**. Carries crude prevalence only for every measure; CDC does not compute an age-adjusted figure at this geography. Read the [AGENTS.md](AGENTS.md) guide
for the geoid join, the measure-id decode table, the Kentucky/
Pennsylvania gap and tested queries.
<!-- claim-check: places-row-count
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_tract/places_tract.parquet') HAVING n != 83522;
-->

## Measures

40 measures across 6 categories, decoded at build time from CDC's own
Socrata column metadata:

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

## Kentucky and Pennsylvania

Measured: 1,299 Kentucky and 3,408 Pennsylvania row(s) in this release. 35 of the 40 measures are NULL on every one of those rows (for example `access2_crudeprev`, confirmed NULL on 100% of them). The five measures built from 2022 BRFSS are retained: `colon_screen`, `dental`, `mammouse`, `sleep`, `teethlost`.
<!-- claim-check: places-ky-pa-null-not-zero
SELECT geoid, state_abbr FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_tract/places_tract.parquet') WHERE state_abbr IN ('KY', 'PA') AND access2_crudeprev IS NOT NULL LIMIT 10;
--> See CDC's own
[current release notes](https://www.cdc.gov/places/current-release-notes/index.html).

## Quick Start

```sql
INSTALL httpfs; LOAD httpfs;
SELECT geoid, total_population, diabetes_crudeprev
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/health/places_tract/places_tract.parquet')
ORDER BY diabetes_crudeprev DESC NULLS LAST
LIMIT 10;
```

## PMTiles and styles

Tiled at build time from an ephemeral TIGER join. See collection.json for the `points` asset (real point geometry).

## Suggested uses

- CDC's own [About PLACES](https://www.cdc.gov/places/about/index.html) page states PLACES provides data "for all U.S. counties, incorporated and census designated places, census tracts, and ZIP Code Tabulation Areas (ZCTAs)." The same page states "A small area estimation methodology is used to obtain data on 40 chronic disease and other health-related measures for the entire United States" -- tract being the geography most local health departments and researchers use for intra-city equity analysis.
- The [interactive map tool](https://www.cdc.gov/places/tools/interactive-map-tool.html) renders this same tract release for neighborhood-level exploration.

## Limitations

PLACES estimates are **model-based small-area estimates**, not a direct
survey of every area: CDC's own [About PLACES](https://www.cdc.gov/places/about/index.html) page states "A small
area estimation methodology is used to obtain data on 40 chronic
disease and other health-related measures for the entire United
States," built from BRFSS (a phone survey), Census and ACS data through
multilevel regression and poststratification, not a census of the area
itself. Kentucky and Pennsylvania carry
35
of 40 measures as NULL in this release (see above);
never `COALESCE` a measure column to 0 before checking it for NULL, or
a state's absence reads as a zero prevalence.
Carries no age-adjusted prevalence at this geography.

**This collection's styles map crude
prevalence**, not the other variant: places_county and places_place map age-adjusted prevalence instead
(see `table:columns` below for both, where this geography carries
both). Do not compare a map from this collection against a map from one
of the other three geographies and read the difference as a real
health gap -- age-adjustment removes a population's age-structure
effect that crude prevalence does not, so the two variants are not on
the same scale.

**Do not compare across PLACES releases as a trend.** Year-to-year
changes in a measure's modeled estimate can reflect a BRFSS
methodology change, a small-area model refinement, or added/dropped
survey questions, not a real change in the underlying population's
health; CDC publishes PLACES as a cross-sectional snapshot, not a
calibrated time series.

**A `_crude95ci`/`_adj95ci` column is a model-based interval, not a
survey margin of error.** CDC's own [PLACES
methodology](https://www.cdc.gov/places/methodology/index.html) states
"Monte Carlo simulation is used to generate 1,000 simulated datasets
for the point estimate, the final estimates are reported as the mean
and 95% confidence interval (the 2.5th, 97.5th percentiles) over 1,000
draws" -- a spread across simulated draws of the small-area model, not
a classical sampling confidence interval. This collection's own
uncertainty style maps that width directly; wider is a noisier
estimate, not a higher or lower prevalence.

## Files

| Asset | File | Size |
|---|---|---|
| Parquet | [`places_tract.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/health/places_tract/places_tract.parquet) | 14.3 MB |
| PMTiles | [`places_tract.pmtiles`](https://data.source.coop/portolan-mirrors/us-federal-data/health/places_tract/places_tract.pmtiles) | 58.7 MB |
| GeoParquet | [`places_tract_points.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/health/places_tract/places_tract_points.parquet) | 4.8 MB |

Row count: 83,522 (`table:row_count` in
[collection.json](collection.json)).

## Schema

| Column | Type | Description |
|---|---|---|
| `geoid` | string | 11-digit census tract FIPS code. Joins to US Census TIGER/Line geometry at this collection's own geography. |
| `county_geoid` | string | 5-digit county (or Connecticut planning region) FIPS code this tract sits in. Many-to-one: several tracts share one county_geoid. |
| `state_abbr` | string | Two-letter US Postal Service state abbreviation, as CDC reports it. |
| `state_name` | string | Full state name, as CDC reports it. |
| `county_name` | string | County name, as CDC reports it. Informational; geoid is the join key. |
| `total_population` | float64 | Total population, all ages, from Census/ACS. |
| `total_population_18plus` | float64 | Population aged 18 and over, the denominator population every PLACES measure models against. |
| `access2_crudeprev` | float64 | Model-based estimate for crude prevalence of current lack of health insurance among adults aged 18-64 years, 2023 |
| `access2_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of access2, kept verbatim as '(low, high)' text. Category: Prevention. |
| `arthritis_crudeprev` | float64 | Model-based estimate for crude prevalence of arthritis among adults, 2023 |
| `arthritis_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of arthritis, kept verbatim as '(low, high)' text. Category: Health Outcomes. |
| `binge_crudeprev` | float64 | Model-based estimate for crude prevalence of binge drinking among adults, 2023 |
| `binge_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of binge, kept verbatim as '(low, high)' text. Category: Health Risk Behaviors. |
| `bphigh_crudeprev` | float64 | Model-based estimate for crude prevalence of high blood pressure among adults, 2023 |
| `bphigh_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of bphigh, kept verbatim as '(low, high)' text. Category: Health Outcomes. |
| `bpmed_crudeprev` | float64 | Model-based estimate for crude prevalence of taking medicine to control high blood pressure among adults with high blood pressure, 2023 |
| `bpmed_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of bpmed, kept verbatim as '(low, high)' text. Category: Prevention. |
| `cancer_crudeprev` | float64 | Model-based estimate for crude prevalence of cancer (non-skin) or melanoma among adults, 2023 |
| `cancer_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of cancer, kept verbatim as '(low, high)' text. Category: Health Outcomes. |
| `casthma_crudeprev` | float64 | Model-based estimate for crude prevalence of current asthma among adults, 2023 |
| `casthma_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of casthma, kept verbatim as '(low, high)' text. Category: Health Outcomes. |
| `chd_crudeprev` | float64 | Model-based estimate for crude prevalence of coronary heart disease among adults, 2023 |
| `chd_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of chd, kept verbatim as '(low, high)' text. Category: Health Outcomes. |
| `checkup_crudeprev` | float64 | Model-based estimate for crude prevalence of routine checkup within the past year among adults, 2023 |
| `checkup_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of checkup, kept verbatim as '(low, high)' text. Category: Prevention. |
| `cholscreen_crudeprev` | float64 | Model-based estimate for crude prevalence of cholesterol screening within the past 5 years among adults, 2023 |
| `cholscreen_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of cholscreen, kept verbatim as '(low, high)' text. Category: Prevention. |
| `colon_screen_crudeprev` | float64 | Model-based estimate for crude prevalence of colorectal cancer screening among adults aged 45–75 years, 2022 |
| `colon_screen_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of colon_screen, kept verbatim as '(low, high)' text. Category: Prevention. |
| `copd_crudeprev` | float64 | Model-based estimate for crude prevalence of chronic obstructive pulmonary disease among adults, 2023 |
| `copd_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of copd, kept verbatim as '(low, high)' text. Category: Health Outcomes. |
| `csmoking_crudeprev` | float64 | Model-based estimate for crude prevalence of current cigarette smoking among adults, 2023 |
| `csmoking_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of csmoking, kept verbatim as '(low, high)' text. Category: Health Risk Behaviors. |
| `dental_crudeprev` | float64 | Model-based estimate for crude prevalence of visited dentist or dental clinic in the past year among adults, 2022 |
| `dental_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of dental, kept verbatim as '(low, high)' text. Category: Prevention. |
| `depression_crudeprev` | float64 | Model-based estimate for crude prevalence of depression among adults, 2023 |
| `depression_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of depression, kept verbatim as '(low, high)' text. Category: Health Outcomes. |
| `diabetes_crudeprev` | float64 | Model-based estimate for crude prevalence of diagnosed diabetes among adults, 2023 |
| `diabetes_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of diabetes, kept verbatim as '(low, high)' text. Category: Health Outcomes. |
| `ghlth_crudeprev` | float64 | Model-based estimate for crude prevalence of fair or poor health among adults, 2023 |
| `ghlth_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of ghlth, kept verbatim as '(low, high)' text. Category: Health Status. |
| `highchol_crudeprev` | float64 | Model-based estimate for crude prevalence of high cholesterol among adults who have ever been screened, 2023 |
| `highchol_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of highchol, kept verbatim as '(low, high)' text. Category: Health Outcomes. |
| `lpa_crudeprev` | float64 | Model-based estimate for crude prevalence of no leisure-time physical activity among adults, 2023 |
| `lpa_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of lpa, kept verbatim as '(low, high)' text. Category: Health Risk Behaviors. |
| `mammouse_crudeprev` | float64 | Model-based estimate for crude prevalence of mammography use among women aged 50–74 years, 2022 |
| `mammouse_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of mammouse, kept verbatim as '(low, high)' text. Category: Prevention. |
| `mhlth_crudeprev` | float64 | Model-based estimate for crude prevalence of frequent mental distress among adults, 2023 |
| `mhlth_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of mhlth, kept verbatim as '(low, high)' text. Category: Health Status. |
| `obesity_crudeprev` | float64 | Model-based estimate for crude prevalence of obesity among adults, 2023 |
| `obesity_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of obesity, kept verbatim as '(low, high)' text. Category: Health Outcomes. |
| `phlth_crudeprev` | float64 | Model-based estimate for crude prevalence of frequent physical distress among adults, 2023 |
| `phlth_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of phlth, kept verbatim as '(low, high)' text. Category: Health Status. |
| `sleep_crudeprev` | float64 | Model-based estimate for crude prevalence of short sleep duration among adults, 2022 |
| `sleep_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of sleep, kept verbatim as '(low, high)' text. Category: Health Risk Behaviors. |
| `stroke_crudeprev` | float64 | Model-based estimate for crude prevalence of stroke among adults, 2023 |
| `stroke_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of stroke, kept verbatim as '(low, high)' text. Category: Health Outcomes. |
| `teethlost_crudeprev` | float64 | Model-based estimate for crude prevalence of all teeth lost among adults aged >=65 years, 2022 |
| `teethlost_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of teethlost, kept verbatim as '(low, high)' text. Category: Health Outcomes. |
| `hearing_crudeprev` | float64 | Model-based estimate for crude prevalence of hearing disability among adults, 2023 |
| `hearing_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of hearing, kept verbatim as '(low, high)' text. Category: Disability. |
| `vision_crudeprev` | float64 | Model-based estimate for crude prevalence of vision disability among adults, 2023 |
| `vision_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of vision, kept verbatim as '(low, high)' text. Category: Disability. |
| `cognition_crudeprev` | float64 | Model-based estimate for crude prevalence of cognitive disability among adults, 2023 |
| `cognition_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of cognition, kept verbatim as '(low, high)' text. Category: Disability. |
| `mobility_crudeprev` | float64 | Model-based estimate for crude prevalence of mobility disability among adults, 2023 |
| `mobility_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of mobility, kept verbatim as '(low, high)' text. Category: Disability. |
| `selfcare_crudeprev` | float64 | Model-based estimate for crude prevalence of self-care disability among adults, 2023 |
| `selfcare_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of selfcare, kept verbatim as '(low, high)' text. Category: Disability. |
| `indeplive_crudeprev` | float64 | Model-based estimate for crude prevalence of independent living disability among adults, 2023 |
| `indeplive_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of indeplive, kept verbatim as '(low, high)' text. Category: Disability. |
| `disability_crudeprev` | float64 | Model-based estimate for crude prevalence of any disability among adults, 2023 |
| `disability_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of disability, kept verbatim as '(low, high)' text. Category: Disability. |
| `loneliness_crudeprev` | float64 | Model-based estimate for crude prevalence of feeling socially isolated among adults, 2023 |
| `loneliness_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of loneliness, kept verbatim as '(low, high)' text. Category: Health-Related Social Needs. |
| `foodstamp_crudeprev` | float64 | Model-based estimate for crude prevalence of received food stamps in the past 12 months among adults, 2023 |
| `foodstamp_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of foodstamp, kept verbatim as '(low, high)' text. Category: Health-Related Social Needs. |
| `foodinsecu_crudeprev` | float64 | Model-based estimate for crude prevalence of food insecurity in the past 12 months among adults, 2023 |
| `foodinsecu_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of foodinsecu, kept verbatim as '(low, high)' text. Category: Health-Related Social Needs. |
| `housinsecu_crudeprev` | float64 | Model-based estimate for crude prevalence of housing insecurity in the past 12 months among adults, 2023 |
| `housinsecu_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of housinsecu, kept verbatim as '(low, high)' text. Category: Health-Related Social Needs. |
| `shututility_crudeprev` | float64 | Model-based estimate for crude prevalence of utility services threat in the past 12 months among adults, 2023 |
| `shututility_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of shututility, kept verbatim as '(low, high)' text. Category: Health-Related Social Needs. |
| `lacktrpt_crudeprev` | float64 | Model-based estimate for crude prevalence of lack of reliable transportation in the past 12 months among adults, 2023 |
| `lacktrpt_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of lacktrpt, kept verbatim as '(low, high)' text. Category: Health-Related Social Needs. |
| `emotionspt_crudeprev` | float64 | Model-based estimate for crude prevalence of lack of social and emotional support among adults, 2023 |
| `emotionspt_crude95ci` | string | CDC's own 95% confidence interval for the crude prevalence of emotionspt, kept verbatim as '(low, high)' text. Category: Health-Related Social Needs. |
| `point_lon` | float64 | Derived. Longitude of the source's own representative point for this area, parsed from its geolocation field. Not a GeoParquet geometry column; join to TIGER via geoid for the real boundary. |
| `point_lat` | float64 | Derived. Latitude of the source's own representative point, parsed the same way. |

Generated from `table:columns` in [collection.json](collection.json); see
the [agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Chronic disease: diabetes (default) | Sequential teal fill by diagnosed-diabetes prevalence, measured quantile breaks. A grey layer underneath marks areas with no estimate (Kentucky and Pennsylvania in this release) so missing data is never read as low prevalence. |
| Mental health: frequent mental distress | Sequential cyan fill by frequent-mental-distress prevalence (14+ mentally unhealthy days in the past 30), measured quantile breaks. |
| Access to care: uninsured (18-64) | Sequential teal-green fill by the share of adults 18-64 lacking health insurance, measured quantile breaks. |
| Social needs: food insecurity | Sequential turquoise fill by food-insecurity prevalence (one of PLACES' newer health-related social-needs measures, derived from the American Community Survey rather than BRFSS), measured quantile breaks. |
| Uncertainty: diabetes confidence-interval width | The honesty style: sequential teal fill by the width of the diabetes prevalence estimate's own 95% confidence interval -- darker means a noisier, less certain estimate, not a higher prevalence. |

## Source and license

Producer: [U.S. Centers for Disease Control and Prevention](https://www.cdc.gov/places/index.html).
Original source: [CDC PLACES, Census Tract Data (GIS Friendly Format), 2025 release](https://www.cdc.gov/places/index.html).
- [PLACES Census Tract Data (GIS Friendly Format), 2025 release, Socrata SODA export](https://data.cdc.gov/resource/yjkw-uj5s.csv?$limit=200000)

License: [Public domain (US government work)](https://www.usa.gov/government-copyright). CDC's [PLACES FAQ](https://www.cdc.gov/places/faqs/index.html) and dataset pages carry no separate copyright notice; CDC statistical products are a work of the US federal government and are not subject to copyright in the United States (17 U.S.C. 105).

Attribution: *Centers for Disease Control and Prevention, PLACES: Local Data for Better Health, in partnership with the Robert Wood Johnson Foundation and the CDC Foundation*

Cite as: *Centers for Disease Control and Prevention (CDC). PLACES: Local Data for Better Health, Census Tract Data, 2025 release. https://www.cdc.gov/places/index.html*

Changes from the source: CDC's wide GIS-Friendly CSV columns are snake_cased (StateAbbr -> state_abbr, ACCESS2_CrudePrev -> access2_crudeprev); Geolocation is dropped; a blank cell (Kentucky and Pennsylvania's missing 2023-BRFSS-based measures, or any other withheld estimate) stays NULL, never 0. Tract data carries crude prevalence only (no age-adjusted columns); see AGENTS.md. Measure full names and categories are decoded at build time from this release's own Socrata metadata, never hand-typed. Columns marked *Derived.* are computed by this catalog; every other value is as published.
The producer does not endorse this mirror.
