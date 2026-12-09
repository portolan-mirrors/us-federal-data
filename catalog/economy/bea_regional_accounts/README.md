# BEA regional economic accounts

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/collection.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)

County, state, region and national economic accounts from the Bureau of
Economic Analysis [Regional Economic
Accounts](https://apps.bea.gov/regional/downloadzip.htm):
**13,831,898 rows**, 1969-2025, vintage
**2026-12**. The builder reshapes 5 wide bulk
tables into one long table (`geoid`, `table`, `line_code`, `year`,
`value`). BEA documents its methods in its [GDP by county
paper](https://apps.bea.gov/scb/issues/2020/03-march/pdf/0320-county-level-gdp.pdf)
and in [County Personal Income: Concepts and
Methods](https://www.bea.gov/system/files/methodologies/BEA-County-Personal-Income-Concepts-and-Methods.pdf).
Read [AGENTS.md](AGENTS.md) for the TIGER join, the county codes that
are not one TIGER county, and tested queries.

## Tables

The last column is the footer line of each bulk file in this release.

| Table | BEA title | Years | Rows | BEA footer |
|---|---|---|---:|---|
| `CAGDP2` | Gross domestic product (GDP) by county | 2001-2025 | 2,708,950 | Last updated: December 2, 2026-- new statistics for 2025; revised statistics for 2013-2024. |
| `CAGDP9` | Real GDP by county | 2001-2025 | 2,708,950 | Last updated: December 2, 2026-- new statistics for 2025; revised statistics for 2013-2024. |
| `CAINC1` | County personal income summary: personal income, population, per capita personal income | 1969-2025 | 548,739 | Last updated: December 2, 2026-- new statistics for 2025; revised statistics for 2009-2024. |
| `CAINC30` | Economic profile | 1969-2025 | 4,206,999 | Last updated: December 2, 2026-- new statistics for 2025; revised statistics for 2009-2024. |
| `CAINC4` | Personal income by major component | 1969-2025 | 3,658,260 | Last updated: December 2, 2026-- new statistics for 2025; revised statistics for 2009-2024. |

A new build replaces the whole table. `versions.json` lists the recorded
releases.

## Geography levels

| geo_level | Rows |
|---|---:|
| county | 13,572,578 |
| state | 220,422 |
| region | 34,576 |
| nation | 4,322 |

The table has 3,149 distinct county-level `geoid`
values. 3,091 of them equal a TIGER/Line
2026 county GEOID with geometry in the county
copy. The other 58 are BEA combination codes and codes with no
2025 value. AGENTS.md lists them. `state`, `region` and
`nation` rows are BEA's totals. The table has 51
state-level areas. TIGER/Line has 5 more
state-level features: American Samoa (60), Guam (66), Commonwealth of the Northern Mariana Islands (69), Puerto Rico (72), United States Virgin Islands (78). No county code in this table
starts with one of those state codes.
<!-- claim-check: bea-county-geoid-count
SELECT count(DISTINCT geoid) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.parquet') WHERE geo_level = 'county' HAVING n != 3149;
-->
<!-- claim-check: bea-county-codes-having-geometry
SELECT count(DISTINCT geoid) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.parquet') WHERE geo_level = 'county' AND geoid IN (SELECT geoid FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts_county.parquet') WHERE geometry IS NOT NULL) HAVING n != 3091;
-->
<!-- claim-check: bea-no-territory-county-codes
SELECT DISTINCT geoid FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.parquet') WHERE geo_level = 'county' AND left(geoid, 2) IN ('60', '66', '69', '72', '78') LIMIT 10;
-->

## Suppression

1,063,456 of 13,831,898
value cells (7.7%) are NULL, and
`value_suppressed_reason` says why. The footnote file in each [bulk
zip](https://apps.bea.gov/regional/zip/CAGDP2.zip) defines the
source codes: "(D) Not shown to avoid disclosure of confidential information; estimates are included in higher-level totals. (NA) Not available. (NM) Not meaningful." The builder writes NULL only
where BEA prints one of those codes. 91,385 rows hold a
`value` of 0, which BEA published as 0. AGENTS.md gives the rate by
table.
<!-- claim-check: bea-zero-never-suppressed
SELECT geoid, "table", line_code, year FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.parquet') WHERE value = 0 AND value_suppressed_reason IS NOT NULL LIMIT 10;
-->
<!-- claim-check: bea-null-always-has-reason
SELECT geoid, "table", line_code, year FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.parquet') WHERE value IS NULL AND value_suppressed_reason IS NULL LIMIT 10;
-->

## Quick Start

```sql
INSTALL httpfs; LOAD httpfs;
SELECT geoid, geo_name, year, value
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.parquet')
WHERE "table" = 'CAINC1' AND line_code = '3' AND geo_level = 'county'
  AND year = 2025
ORDER BY value DESC
LIMIT 10;
```

## Joined copies and map

Two GeoParquet copies hold the 2025 headline columns with
TIGER/Line 2026 geometry. Both declare
NAD83 (EPSG:4269), not OGC:CRS84. Read the CRS
section of AGENTS.md before a spatial join to another collection.

- `bea_regional_accounts_county.parquet`: 3,152 rows,
  3,144 with geometry. The value of each BEA combination
  code repeats on each TIGER county and city that the code combines
  (53 rows). 8 rows have a NULL geometry and hold a value only in `real_gdp_2020`.
- `bea_regional_accounts_state.parquet`: 51 rows
  from BEA's state-level rows.

The county copy is the source of the PMTiles and of the map styles in
the table below.

## Suggested uses

- BEA reports county GDP growth from this series. Its news release [Gross Domestic Product by County and Personal Income by County, 2024](https://www.bea.gov/news/2026/gross-domestic-product-county-and-personal-income-county-2024) says: "The percent change in real GDP ranged from a 76.6 percent increase in Carter County, MT, to a 46.3 percent decline in Baca County, CO."
- BEA's [Regional Economic Accounts](https://www.bea.gov/data/economic-accounts/regional) page says: "The regional economic accounts tell us about the geographic distribution of U.S. economic activity and growth."

## Output per job: this collection joined to QCEW employment

This table measures output.
[`economy/qcew_county`](../qcew_county/README.md) counts covered jobs.
Both have `geoid` and `year`.

```sql
WITH gdp AS (
  SELECT geoid, geo_name, value * 1000 AS gdp_dollars
  FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.parquet')
  WHERE "table" = 'CAGDP2' AND line_code = '1' AND geo_level = 'county'
    AND year = 2025 AND value IS NOT NULL
),
jobs AS (
  SELECT geoid, employment
  FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/year=2025/qcew_county.parquet')
  WHERE agglvl_code = '70' AND employment > 0
)
SELECT geoid, geo_name, employment,
       round(gdp_dollars / employment) AS gdp_per_job
FROM gdp JOIN jobs USING (geoid)
ORDER BY gdp_per_job DESC
LIMIT 10;
```

The join is on `geoid`, so a code with no partner drops out. Each BEA
county code with a 2025 GDP value and no QCEW
2025 county row is one of the 24 combination
codes. Join through `bea_tiger_crosswalk.parquet` to keep them. A QCEW
row for one of the areas that this table does not cover (Geography
levels above) finds no partner.
<!-- claim-check: bea-qcew-join-loss-is-combination-codes
SELECT DISTINCT geoid FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.parquet') WHERE "table" = 'CAGDP2' AND line_code = '1' AND geo_level = 'county' AND year = 2025 AND value IS NOT NULL AND geoid NOT IN (SELECT geoid FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/qcew_county/year=2025/qcew_county.parquet') WHERE agglvl_code = '70') AND geoid NOT IN (SELECT bea_geoid FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_tiger_crosswalk.parquet')) LIMIT 10;
-->

## Limitations

- `geoid` is BEA's code. It is not always one TIGER county. Read
  AGENTS.md before a join.
- The joined copies and the map hold the 2025 headline
  columns only. The long table holds each year.
- 9 rows with geometry in the county copy have a NULL
  `real_gdp_cagr_5yr`. 9 of those rows have a
  Connecticut code and no 2020 value.

## Files

| Asset | File | Size |
|---|---|---|
| Parquet | [`bea_regional_accounts.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.parquet) | 55.0 MB |
| PMTiles | [`bea_regional_accounts.pmtiles`](https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.pmtiles) | 2.0 MB |
| Parquet | [`bea_tiger_crosswalk.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_tiger_crosswalk.parquet) | 4.3 KB |
| GeoParquet | [`bea_regional_accounts_county.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts_county.parquet) | 43.9 MB |
| GeoParquet | [`bea_regional_accounts_state.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts_state.parquet) | 6.4 MB |

Row count: 13,831,898 (`table:row_count` in
[collection.json](collection.json)).

## Schema

| Column | Type | Description |
|---|---|---|
| `geoid` | string | BEA's area code (GeoFIPS), 5 characters, as published with quotes and the leading space removed. Some county-level codes are BEA combination codes or codes that BEA no longer reports. AGENTS.md lists them. |
| `geo_name` | string | BEA's area name (GeoName), verbatim. Some names end in '*'. |
| `geo_level` | string | Derived from geoid: 'nation' (00000), 'region' (one of 8 BEA region codes), 'state' (a state FIPS code plus 000) or 'county' (each other code). |
| `table` | string | The BEA bulk table of the row: CAGDP2, CAGDP9, CAINC1, CAINC4 or CAINC30. |
| `line_code` | string | BEA's LineCode within `table`. `description` holds its meaning. Filter on `table` and `line_code` together. |
| `description` | string | Derived. The Description of line_code in the <table>__definition.xml file of BEA's bulk zip. |
| `naics_code` | string | BEA's IndustryClassification field (for example '52', '11,21', '48-49'). NULL where BEA prints '...'. |
| `unit` | string | BEA's Unit field for the line (for example 'Thousands of dollars'). |
| `year` | int32 | Calendar year. |
| `value` | float64 | The value in `unit`. NULL where BEA prints (D), (NA) or (NM). value_suppressed_reason says which. A 0 is a value that BEA published as 0. |
| `value_suppressed_reason` | string | Derived. Why value is NULL. The text is this catalog's label for BEA's (D), (NA) or (NM) code and ends with the source code. NULL when value is present. |

Generated from `table:columns` in [collection.json](collection.json); see
the [agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| GDP per capita (default) | GDP per capita, 2025, sequential blue, 6 buckets at measured quantile breaks. |
| Per-capita personal income | Per-capita personal income, 2025, sequential green, 6 buckets at measured quantile breaks. |
| Real GDP growth, 5-year CAGR | Compound annual growth rate of real GDP, 2020-2025, diverging teal (shrinking) to maroon (growing), anchored at 0: every teal shade is a county whose real GDP shrank, every maroon shade is a county that held steady or grew, each shaded by quantile within its own sign. |
| Largest industry by GDP share | Categorical: the CAGDP2 industry line with the largest county GDP in 2025 (largest_industry_code), one color per line. |
| Transfer-receipts share of income | Share of 2025 personal income from personal current transfer receipts (CAINC4 line 47), sequential amber, 6 buckets at measured quantile breaks. |
| Dividends, interest and rent share | Share of 2025 personal income from dividends, interest and rent (CAINC4 line 46), sequential purple, 6 buckets at measured quantile breaks. |

## Source and license

Producer: [U.S. Bureau of Economic Analysis](https://www.bea.gov/data/economic-accounts/regional).
Original source: [BEA Regional Economic Accounts (CAGDP2, CAGDP9, CAINC1, CAINC4, CAINC30)](https://apps.bea.gov/regional/downloadzip.htm).
- [CAGDP2 bulk zip (GDP by county, current dollars; original, mirrored vintage)](https://apps.bea.gov/regional/zip/CAGDP2.zip)
- [CAGDP9 bulk zip (real GDP by county, chained 2017 dollars)](https://apps.bea.gov/regional/zip/CAGDP9.zip)
- [CAINC1 bulk zip (personal income summary)](https://apps.bea.gov/regional/zip/CAINC1.zip)
- [CAINC4 bulk zip (personal income by major component)](https://apps.bea.gov/regional/zip/CAINC4.zip)
- [CAINC30 bulk zip (economic profile, per-capita and transfer-receipts detail)](https://apps.bea.gov/regional/zip/CAINC30.zip)

License: [Public domain (US government work)](https://www.usa.gov/government-copyright). BEA's [Guidelines for Citing BEA](https://www.bea.gov/help/guidelines-for-citing-bea) page says "Citations are appreciated and appropriate." and gives a citation template with the table name and the URL. [17 U.S.C. 105](https://www.copyright.gov/title17/92chap1.html) says: "Copyright protection under this title is not available for any work of the United States Government".

Attribution: *U.S. Bureau of Economic Analysis, Regional Economic Accounts*

Cite as: *U.S. Bureau of Economic Analysis, Regional Economic Accounts (CAGDP2, CAGDP9, CAINC1, CAINC4, CAINC30). https://apps.bea.gov/regional/downloadzip.htm*

Changes from the source: BEA's wide CSVs (one column per year) are reshaped to one long table (geoid, geo_name, geo_level, table, line_code, description, naics_code, unit, year, value, value_suppressed_reason); snake_case column names; `description` is derived by decoding `line_code` against that release's own `<table>__definition.xml`; `geo_level` is derived from `geoid`'s own pattern (nation/region/ state/county); BEA's `(D)`/`(NA)`/`(NM)` suppression codes become NULL plus a `value_suppressed_reason`, never a 0. `geoid` is kept exactly as BEA publishes it, including its combination codes for Virginia and Hawaii and the codes that BEA no longer reports; see AGENTS.md for the full list. The footer "Last updated" line of each bulk file is in the `bea:footer_notes` field of collection.json. Columns marked *Derived.* are computed by this catalog; every other value is as published.
The producer does not endorse this mirror.
