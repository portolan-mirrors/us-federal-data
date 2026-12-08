# QCEW county

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/collection.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)

[Quarterly Census of Employment and Wages](https://www.bls.gov/cew/)
(QCEW) annual averages, county level, from the [Bureau of Labor
Statistics](https://www.bls.gov/). QCEW "publishes a quarterly count of
employment and wages reported by employers covering more than 95 percent
of U.S. jobs" (BLS's own [program
overview](https://www.bls.gov/cew/overview.htm)), built from
unemployment-insurance administrative records rather than a survey
sample. This collection carries annual averages for
**2015-2025**, by county (or, from 2024 onward, Connecticut
Planning Region), by NAICS Sector (2-digit industry detail; see
[AGENTS.md](AGENTS.md) for the exact scope) and by ownership
(federal/state/local government or private): **1,281,324 rows**.
<!-- claim-check: qcew-row-count
WITH t AS (SELECT count(*) AS n FROM read_parquet(list_transform(generate_series(2015, 2025), lambda y: 'https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county' || '/year=' || y || '/qcew_county.parquet'), hive_partitioning = true)) SELECT n FROM t WHERE n != 1281324;
-->
Read the [AGENTS.md](AGENTS.md) guide for the partition access pattern, the
suppression columns, and the Connecticut county/Planning-Region
crosswalk quirk.

## What a row is

One row per county (`geoid`) x year x aggregation level x ownership x
industry combination, at one of three BLS aggregation levels: county
total (`agglvl_code='70'`), county by ownership (`'71'`), or county by
NAICS Sector by ownership (`'74'`). Rows per year:

| Year | Rows |
|---|---:|
| 2015 | 116,450 |
| 2016 | 116,263 |
| 2017 | 116,111 |
| 2018 | 116,049 |
| 2019 | 116,163 |
| 2020 | 116,298 |
| 2021 | 116,490 |
| 2022 | 116,816 |
| 2023 | 116,864 |
| 2024 | 116,903 |
| 2025 | 116,917 |

Measured **29.6%** of rows have at least one withheld value
column (`value_suppressed` is not NULL): BLS "withholds the publication
of UI-covered employment and wage data for any industry level when
necessary to protect the identity of employers"
([overview](https://www.bls.gov/cew/overview.htm)). This catalog carries
a withheld cell as NULL plus a reason column, never as BLS's own
zero-filled placeholder.
<!-- claim-check: qcew-suppressed-never-zero
SELECT geoid, year, agglvl_code, own_code, industry_code FROM read_parquet(list_transform(generate_series(2015, 2025), lambda y: 'https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county' || '/year=' || y || '/qcew_county.parquet'), hive_partitioning = true) WHERE value_suppressed IS NOT NULL AND (employment IS NOT NULL OR total_wages IS NOT NULL OR avg_weekly_wage IS NOT NULL OR avg_annual_pay IS NOT NULL) LIMIT 10;
-->

## Quick Start

One year is one file. Read the latest one directly.

```sql
INSTALL httpfs; LOAD httpfs;
SELECT geoid, area_title, industry_title, own_title, employment, avg_annual_pay
FROM read_parquet(
  'https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/year=2025/qcew_county.parquet'
)
WHERE agglvl_code = '70'
LIMIT 10;
```

## Reading every year at once

DuckDB cannot expand a `*` over plain HTTPS, because HTTPS offers no
directory listing. A `year=*/` path returns 404. Build the list of
partition URLs instead. `hive_partitioning` still reads `year` back out
of each path.

```sql
SELECT year, count(*) AS rows
FROM read_parquet(
  list_transform(
    generate_series(2015, 2025),
    lambda y: 'https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county' || '/year=' || y || '/qcew_county.parquet'
  ),
  hive_partitioning = true
)
GROUP BY year ORDER BY year;
```

## Output per job: this collection joined to BEA county GDP

Past the Quick Start, the pattern worth stealing reads both economy
collections at once. QCEW counts the jobs. `economy/bea_regional_accounts`
measures the output. The two tables share `geoid` and `year`, so one join
gives GDP per covered job for every county, with no download and no
geometry on either side.

```sql
WITH jobs AS (
  SELECT geoid, area_title, employment
  FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/year=2025/qcew_county.parquet')
  WHERE agglvl_code = '70' AND employment > 0
),
gdp AS (
  SELECT geoid, value * 1000 AS gdp_dollars
  FROM read_parquet(
    'https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.parquet'
  )
  WHERE "table" = 'CAGDP2' AND line_code = '1' AND geo_level = 'county'
    AND year = 2025 AND value IS NOT NULL
)
SELECT geoid, area_title, employment,
       round(gdp_dollars / employment) AS gdp_per_job
FROM jobs JOIN gdp USING (geoid)
ORDER BY gdp_per_job DESC
LIMIT 10;
```

West Texas oil counties lead the result. Read the join loss before you
trust a national total. BEA keeps combined-geography codes where QCEW
keeps single counties, so a direct `geoid` join drops every Virginia
independent-city combination and Hawaii's Kalawao fold. BEA's own
crosswalk asset resolves those and recovers most of them. QCEW also
covers Puerto Rico and the US Virgin Islands, which BEA's county tables
do not. See [AGENTS.md](AGENTS.md) and the
[BEA agent guide](../bea_regional_accounts/AGENTS.md) for the measured
counts on both sides.

## Suggested uses

- The Federal Reserve Bank of St. Louis built [thousands of regional average-weekly-wage series in FRED](https://fred.stlouisfed.org/news/2016/09/fred-adds-3382-regional-weekly-wages-series) directly from this same QCEW series, split by metro area and by private versus federal/state/local government ownership.
- The Federal Reserve Bank of New York's [early-benchmarked employment program](https://www.newyorkfed.org/research/regional_economy/early-benchmarked-employment) uses QCEW's quarterly releases to update its regional jobs estimates for New York State, New Jersey, Puerto Rico and the US Virgin Islands ahead of BLS's own annual benchmark revision, which only lands once a year.
- BLS's own Current Employment Statistics (CES) monthly jobs estimate is benchmarked annually to QCEW, because QCEW is a near-complete count built from unemployment-insurance tax records rather than a survey sample.

Beyond those attested uses: mapping county wage levels or their change
over time; computing a region's industry mix from the NAICS-Sector rows;
comparing public versus private employment share by county; joining to
[us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json) county
geometry for a choropleth, or starting from the pre-joined county
GeoParquet asset below instead.

## Limitations

QCEW covers "more than 95 percent of U.S. jobs", and the missing share
matters. BLS's own [overview](https://www.bls.gov/cew/overview.htm) says
QCEW "excludes proprietors, the unincorporated self-employed, unpaid
family members, certain farm and domestic workers from having to report
employment data, and railroad workers covered by the railroad
unemployment insurance system". The same page excludes some elected
officials, members of the judiciary, National Guard members and
emergency temporary staff at the state and local level, and at the
federal level "members of the armed forces or the Commissioned Corps of
the National Oceanic and Atmospheric Administration". A self-employed
contractor is therefore absent from every count here. QCEW also counts a
job where the employer reports it, not where the worker lives. 6-digit NAICS
detail is not carried by this collection (scope decision: NAICS Sector,
2-digit, plus totals); the [CSV data
slices](https://www.bls.gov/cew/additional-resources/open-data/csv-data-slices.htm)
carry finer detail directly from BLS if needed. Metro area (`C`-prefixed)
and state-total-only rows are out of scope for this county collection
(the state rollup asset below is the one exception, for convenience).

## Files

| Asset | File | Size |
|---|---|---|
| Parquet | [`qcew_county.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/year=2025/qcew_county.parquet) | 2.7 MB |
| PMTiles | [`qcew_county.pmtiles`](https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/qcew_county.pmtiles) | 1.7 MB |
| GeoParquet | [`qcew_county_county_joined.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/qcew_county_county_joined.parquet) | 44.7 MB |
| GeoParquet | [`qcew_county_state_joined.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/qcew_county_state_joined.parquet) | 6.6 MB |

Row count: 1,281,324 (`table:row_count` in
[collection.json](collection.json)).

## Schema

| Column | Type | Description |
|---|---|---|
| `geoid` | string | 5-digit county (or Connecticut Planning Region) FIPS code. Joins to US Census TIGER/Line `county` GEOID. BLS calls this column `area_fips`. |
| `area_title` | string | BLS's own area name (for example 'Autauga County, Alabama'), decoded from BLS's area_titles.csv. Informational; `geoid` is the join key. |
| `year` | int32 | Calendar year of this annual-average row. |
| `agglvl_code` | string | QCEW aggregation-level code. '70' = county total, all industries, all ownership; '71' = county total by ownership sector; '74' = county by NAICS Sector (2-digit) by ownership sector. Decoded from BLS's agglevel_titles.csv. |
| `agglvl_title` | string | Derived. agglvl_code decoded. |
| `own_code` | string | QCEW ownership code: '0' total covered, '1' federal government, '2' state government, '3' local government, '5' private. Only present (not '0') on agglvl_code 71 and 74 rows. |
| `own_title` | string | Derived. own_code decoded. |
| `industry_code` | string | NAICS Sector code ('10' = total, all industries; otherwise a 2-digit NAICS sector, for example '31-33' Manufacturing). 6-digit NAICS detail is not carried by this collection's scope decision. |
| `industry_title` | string | Derived. industry_code decoded. |
| `establishments` | int64 | Annual average of quarterly establishment counts. Not withheld by BLS disclosure rules even when the other value columns in the same row are (measured: this column holds a real value on every disclosure_code='N' row in the source). |
| `employment` | int64 | Annual average of monthly employment levels. NULL where BLS withheld it (see value_suppressed); never a zero standing in for a withheld value. A real zero can still occur here when BLS itself reports zero (not withheld). |
| `total_wages` | int64 | Sum of the four quarterly total wage levels, dollars. Same NULL/zero rule as employment. |
| `avg_weekly_wage` | int64 | Average weekly wage, dollars. Same NULL/zero rule as employment. |
| `avg_annual_pay` | int64 | Average annual pay per worker, dollars (BLS's own derived figure from employment and wage levels). Same NULL/zero rule as employment. |
| `value_suppressed` | string | Derived. Reason employment/total_wages/avg_weekly_wage/avg_annual_pay are NULL on this row, or NULL if they are not withheld. One shared reason column rather than four identical siblings, because BLS drives all four from the single disclosure_code flag together. |
| `lq_establishments` | double | Location quotient of establishments versus the US as a whole, as BLS computes and publishes it for this exact own_code x industry_code row (not recomputed by this catalog). 1.00 = same share as the nation. |
| `lq_employment` | double | Location quotient of employment, BLS's own figure for this row. |
| `lq_total_wages` | double | Location quotient of total wages, BLS's own figure for this row. |
| `lq_avg_annual_pay` | double | Location quotient of average annual pay, BLS's own figure for this row. |
| `lq_suppressed` | string | Derived. Reason the four lq_* columns are NULL on this row, or NULL if not withheld. |
| `emp_change` | int64 | Over-the-year change in employment versus the same row one year earlier, BLS's own figure. |
| `emp_pct_change` | double | Over-the-year percent change in employment, BLS's own figure. |
| `avg_annual_pay_change` | int64 | Over-the-year change in average annual pay, dollars, BLS's own figure. |
| `avg_annual_pay_pct_change` | double | Over-the-year percent change in average annual pay, BLS's own figure. |
| `oty_suppressed` | string | Derived. Reason the four oty_* (over-the-year) columns are NULL on this row, or NULL if not withheld. |

Generated from `table:columns` in [collection.json](collection.json); see
the [agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Average annual pay (default) | Sequential pink-to-purple fill by average annual pay per worker, latest year, all industries, all ownership. |
| 5-year employment change | Diverging red-to-blue fill by the percent change in total covered employment over the trailing 5 years, anchored at 0: every red shade is a county that shrank, every blue shade is a county that held steady or grew, each shaded by quantile within its own sign. |
| Dominant industry | Categorical fill by each county's highest-location-quotient NAICS sector (employment at least 50 jobs), giving an 'economic character' map of the country. |
| Public-sector employment share | Sequential purple fill by federal+state+local government employment as a share of total covered employment. |
| Suppressed cell coverage | Sequential red fill by the share of this county's county-by-sector-by-ownership cells BLS withheld, so a reader does not mistake a data gap for a real zero. |

## Source and license

Producer: [U.S. Bureau of Labor Statistics](https://www.bls.gov/cew/).
Original source: [BLS Quarterly Census of Employment and Wages (QCEW)](https://www.bls.gov/cew/).
- [QCEW industry code titles (used to decode industry_code)](https://data.bls.gov/cew/doc/titles/industry/industry_titles.csv)
- [QCEW ownership code titles (used to decode own_code)](https://data.bls.gov/cew/doc/titles/ownership/ownership_titles.csv)
- [QCEW aggregation-level code titles (used to decode agglvl_code)](https://data.bls.gov/cew/doc/titles/agglevel/agglevel_titles.csv)
- [QCEW area code titles (used to decode area_fips into area_title)](https://data.bls.gov/cew/doc/titles/area/area_titles.csv)
- [NAICS-based annual file layout (BLS's own column definitions)](https://www.bls.gov/cew/about-data/downloadable-file-layouts/annual/naics-based-annual-layout.htm)
- [QCEW program overview (coverage, exclusions, disclosure policy)](https://www.bls.gov/cew/overview.htm)
- [BLS Handbook of Methods, QCEW chapter](https://www.bls.gov/opub/hom/cew/home.htm)

License: [Public domain (US government work)](https://www.bls.gov/bls/linksite.htm). BLS's linking and copyright policy states: "The Bureau of Labor Statistics (BLS) is a Federal government agency and everything that we publish, both in hard copy and electronically, is in the public domain, except for previously copyrighted photographs and illustrations. You are free to use our public domain material without specific permission, although we do ask that you cite the Bureau of Labor Statistics as the source." STAC has no SPDX identifier for a US-government-work dedication, so `license` is `other` with this link, the same choice this catalog makes for EIA-860M.

Attribution: *U.S. Bureau of Labor Statistics, Quarterly Census of Employment and Wages (QCEW)*

Cite as: *U.S. Bureau of Labor Statistics, Quarterly Census of Employment and Wages (QCEW). https://www.bls.gov/cew/*

Changes from the source: BLS's 11 separate annual single-file CSVs (2015-2025) are combined into one table, filtered to county-level rows only (aggregation levels 70, 71 and 74: county totals, county by ownership, and county by NAICS sector by ownership; 6-digit NAICS detail is not carried, per this catalog's sector-depth scope decision), and BLS's per-state "999 - Unknown Or Undefined" placeholder rows are dropped (they are not a real county and have no GEOID to join). `area_fips` is renamed `geoid`; `own_code`/`industry_code`/`agglvl_code` are decoded into sibling `_title` columns from BLS's own published code lists, joined at build time rather than hand-transcribed. `disclosure_code`, `lq_disclosure_code` and `oty_disclosure_code` each drive a NULL-out of their dependent value columns (never a zero) plus a `*_suppressed` reason column, then are dropped themselves. Columns marked *Derived.* are computed by this catalog; every other value is as BLS published it. Data is partitioned by `year` as Hive-style `year=YYYY` directories inside this collection.
The producer does not endorse this mirror.
