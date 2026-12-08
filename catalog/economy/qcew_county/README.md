# QCEW county

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/collection.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)

[Quarterly Census of Employment and Wages](https://www.bls.gov/cew/)
(QCEW) annual averages from the Bureau of Labor Statistics, by county,
ownership and NAICS sector, **2015-2025**:
**1,281,324 rows**. BLS's [program
overview](https://www.bls.gov/cew/overview.htm) says QCEW "publishes a quarterly count of employment and wages reported by employers covering more than 95 percent of U.S. jobs". On the source of
the data it says: "The original source of data is the Quarterly Contribution Reports (QCRs) submitted to State Workforce Agencies (SWAs) by employers subject to state and federal unemployment insurance (UI) laws."
<!-- claim-check: qcew-row-count
WITH t AS (SELECT count(*) AS n FROM read_parquet(list_transform(generate_series(2015, 2025), lambda y: 'https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county' || '/year=' || y || '/qcew_county.parquet'), hive_partitioning = true)) SELECT n FROM t WHERE n != 1281324;
-->
Read [AGENTS.md](AGENTS.md) for the partition access pattern, the
suppression columns, the county codes that change in the series and the
CRS of the joined copies.

## What a row is

One row per county code (`geoid`), year, aggregation level, ownership
and industry. The table holds three BLS aggregation levels: county total
(`agglvl_code = '70'`), county by ownership (`'71'`) and county by NAICS
sector by ownership (`'74'`). Rows per year:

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

**29.6%** of rows (379,268) have
`value_suppressed` set. The overview says: "BLS withholds the publication of UI-covered employment and wage data for any industry level when necessary to protect the identity of employers." On those
rows `employment`, `total_wages`, `avg_weekly_wage` and `avg_annual_pay`
are NULL.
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

## Joined copies and map

Two GeoParquet copies hold the 2025 totals with TIGER/Line
2026 geometry: `qcew_county_county_joined.parquet`
(3,224 rows) and `qcew_county_state_joined.parquet`
(53 rows). Both declare NAD83
(EPSG:4269), not OGC:CRS84. Read the CRS section of AGENTS.md
before a spatial join to another collection. The county copy is the
source of the PMTiles and of the map styles in the table below.

## Output per job: this collection joined to BEA county GDP

QCEW counts covered jobs.
[`economy/bea_regional_accounts`](../bea_regional_accounts/README.md)
measures output. Both have `geoid` and `year`.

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

The join is on `geoid`, so a code with no partner drops out. In the
states that BEA's county rows cover, each QCEW 2025 county code with
no BEA 2025 GDP value is a `tiger_geoid` in BEA's
`bea_tiger_crosswalk.parquet`. Join through that file to keep those
counties. The [BEA agent guide](../bea_regional_accounts/AGENTS.md)
lists the areas that BEA does not cover.
<!-- claim-check: qcew-bea-join-loss-is-crosswalk-or-uncovered-state
SELECT geoid, area_title FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/year=2025/qcew_county.parquet') WHERE agglvl_code = '70' AND geoid NOT IN (SELECT geoid FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.parquet') WHERE "table" = 'CAGDP2' AND line_code = '1' AND geo_level = 'county' AND year = 2025 AND value IS NOT NULL) AND geoid NOT IN (SELECT tiger_geoid FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_tiger_crosswalk.parquet')) AND left(geoid, 2) IN (SELECT left(geoid, 2) FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.parquet') WHERE geo_level = 'county') LIMIT 10;
-->

## Suggested uses

- The Federal Reserve Bank of St. Louis publishes QCEW wage series in FRED. Its [announcement](https://fred.stlouisfed.org/news/2016/09/fred-adds-3382-regional-weekly-wages-series) says: "This dataset represents average weekly wages for each metropolitan statistical area including a breakdown by private establishments and federal, state, and local government establishments."
- The Federal Reserve Bank of New York uses QCEW in its [Early Benchmarked Employment Data](https://www.newyorkfed.org/research/regional_economy/early-benchmarked-employment). That page says: "Once per year in March, the CES employment data are benchmarked to the Quarterly Census of Employment and Wages (QCEW) data, a different employment series that captures nearly a full count of jobs but is released with a six-month lag."
- BLS's [QCEW overview](https://www.bls.gov/cew/overview.htm) says: "The QCEW data are used as the benchmark source for employment by the Current Employment Statistics (CES) program and the Occupational Employment and Wage Statistics (OEWS) program."

## Limitations

- QCEW has exclusions. The overview says: "QCEW excludes proprietors, the unincorporated self-employed, unpaid family members, certain farm and domestic workers from having to report employment data, and railroad workers covered by the railroad unemployment insurance system."
  It also says: "Excluded from QCEW state and local government employment are elected officials, members of a legislative body or members of the judiciary, members of the state National Guard or Air National Guard, and employees serving on a temporary basis in case of fire, storm, snow, earthquake, flood or similar declared emergency." and
  "Excluded from QCEW federal government employment are elected officials in the executive or legislative branch, members of the armed forces or the Commissioned Corps of the National Oceanic and Atmospheric Administration, individuals serving on a temporary basis in case of fire, storm, earthquake, or other similar emergency, and individuals employed under a Federal relief program to relieve them from unemployment."
- The table holds aggregation levels 70, 71 and 74 only. BLS lists its
  files on the [downloadable data files](https://www.bls.gov/cew/downloadable-data-files.htm) page.
- The table holds county rows only. The state copy is the one
  state-level file.
- Some county codes do not cover each year. AGENTS.md lists them.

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
| `geoid` | string | BLS's 5-character area code (area_fips) of a county or county equivalent. The county-joined copy matches each code of the latest year to a TIGER/Line county GEOID. |
| `area_title` | string | BLS's area name (for example 'Autauga County, Alabama'), from BLS's area_titles.csv. |
| `year` | int32 | Calendar year of this annual-average row. |
| `agglvl_code` | string | QCEW aggregation-level code. '70' = county total, all industries, all ownership; '71' = county total by ownership sector; '74' = county by NAICS sector by ownership sector. |
| `agglvl_title` | string | Derived. BLS's title of agglvl_code, from agglevel_titles.csv. |
| `own_code` | string | QCEW ownership code: '0' total covered, '1' federal government, '2' state government, '3' local government, '5' private. '0' occurs only on agglvl_code '70' rows. |
| `own_title` | string | Derived. BLS's title of own_code, from ownership_titles.csv. |
| `industry_code` | string | '10' = total, all industries; otherwise a NAICS sector code (for example '31-33'). |
| `industry_title` | string | Derived. BLS's title of industry_code, from industry_titles.csv. |
| `establishments` | int64 | Annual average of quarterly establishment counts. NULL on no row, also where value_suppressed is set. |
| `employment` | int64 | Annual average of monthly employment levels. NULL where value_suppressed is set. A 0 on another row is a value that BLS published as 0. |
| `total_wages` | int64 | Total annual wages, dollars. NULL where value_suppressed is set. |
| `avg_weekly_wage` | int64 | Average weekly wage, dollars. NULL where value_suppressed is set. |
| `avg_annual_pay` | int64 | Average annual pay, dollars. NULL where value_suppressed is set. |
| `value_suppressed` | string | Derived. Set where BLS's disclosure_code is 'N'. employment, total_wages, avg_weekly_wage and avg_annual_pay are then NULL. NULL on each other row. |
| `lq_establishments` | double | BLS's location quotient of establishments relative to the U.S., for the own_code and industry_code of the row. |
| `lq_employment` | double | BLS's location quotient of employment for the row. |
| `lq_total_wages` | double | BLS's location quotient of total wages for the row. |
| `lq_avg_annual_pay` | double | BLS's location quotient of average annual pay for the row. |
| `lq_suppressed` | string | Derived. Set where BLS's lq_disclosure_code is 'N'. The four lq_* columns are then NULL. |
| `emp_change` | int64 | BLS's over-the-year change in employment. |
| `emp_pct_change` | double | BLS's over-the-year percent change in employment. |
| `avg_annual_pay_change` | int64 | BLS's over-the-year change in average annual pay, dollars. |
| `avg_annual_pay_pct_change` | double | BLS's over-the-year percent change in average annual pay. |
| `oty_suppressed` | string | Derived. Set where BLS's oty_disclosure_code is 'N'. The four over-the-year columns are then NULL. |

Generated from `table:columns` in [collection.json](collection.json); see
the [agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Average annual pay (default) | Sequential pink-to-purple fill by average annual pay per worker, latest year, all industries, all ownership. |
| 5-year employment change | Diverging red-to-blue fill by the percent change in total covered employment over the trailing 5 years, anchored at 0: every red shade is a county that shrank, every blue shade is a county that held steady or grew, each shaded by quantile within its own sign. |
| Dominant industry | Categorical fill by each county's highest-location-quotient NAICS sector among sectors with at least 50 jobs (dominant_sector_code). |
| Public-sector employment share | Sequential purple fill by federal+state+local government employment as a share of total covered employment. |
| Suppressed cell coverage | Sequential red fill by the share of the county's sector-by-ownership rows that BLS withheld (sector_suppressed_pct). |

## Source and license

Producer: [U.S. Bureau of Labor Statistics](https://www.bls.gov/cew/).
Original source: [BLS Quarterly Census of Employment and Wages (QCEW)](https://www.bls.gov/cew/downloadable-data-files.htm).
- [QCEW industry code titles (used to decode industry_code)](https://data.bls.gov/cew/doc/titles/industry/industry_titles.csv)
- [QCEW ownership code titles (used to decode own_code)](https://data.bls.gov/cew/doc/titles/ownership/ownership_titles.csv)
- [QCEW aggregation-level code titles (used to decode agglvl_code)](https://data.bls.gov/cew/doc/titles/agglevel/agglevel_titles.csv)
- [QCEW area code titles (used to decode area_fips into area_title)](https://data.bls.gov/cew/doc/titles/area/area_titles.csv)
- [NAICS-based annual file layout (BLS's own column definitions)](https://www.bls.gov/cew/about-data/downloadable-file-layouts/annual/naics-based-annual-layout.htm)
- [QCEW program overview (coverage, exclusions, disclosure policy)](https://www.bls.gov/cew/overview.htm)
- [BLS Handbook of Methods, QCEW chapter](https://www.bls.gov/opub/hom/cew/home.htm)

License: [Public domain (US government work)](https://www.bls.gov/bls/linksite.htm). BLS's linking and copyright policy states: "The Bureau of Labor Statistics (BLS) is a Federal government agency and everything that we publish, both in hard copy and electronically, is in the public domain, except for previously copyrighted photographs and illustrations. You are free to use our public domain material without specific permission, although we do ask that you cite the Bureau of Labor Statistics as the source." The STAC `license` field is `other`, with this link.

Attribution: *U.S. Bureau of Labor Statistics, Quarterly Census of Employment and Wages (QCEW)*

Cite as: *U.S. Bureau of Labor Statistics, Quarterly Census of Employment and Wages (QCEW). https://www.bls.gov/cew/*

Changes from the source: BLS's annual single-file CSVs (one per year) are combined into one table and filtered to aggregation levels 70, 71 and 74 (county totals, county by ownership, and county by NAICS sector by ownership). Rows with an area code that ends in 999 ("Unknown Or Undefined" in BLS's area titles) are dropped. `area_fips` is renamed `geoid`; `own_code`/`industry_code`/`agglvl_code` are decoded into sibling `_title` columns from BLS's own published code lists, joined at build time rather than hand-transcribed. `disclosure_code`, `lq_disclosure_code` and `oty_disclosure_code` each drive a NULL-out of their dependent value columns (never a zero) plus a `*_suppressed` reason column, then are dropped themselves. Columns marked *Derived.* are computed by this catalog; every other value is as BLS published it. Data is partitioned by `year` as Hive-style `year=YYYY` directories inside this collection.
The producer does not endorse this mirror.
