# BEA regional economic accounts

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/collection.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)

County-, state- and region-level economic accounts from the Bureau of
Economic Analysis [Regional Economic
Accounts](https://apps.bea.gov/regional/downloadzip.htm): **13,831,898
rows**, vintage **2026-12**, reshaped from five bulk CSV tables into one
long table (`geoid`, `table`, `line_code`, `year`, `value`). BEA's own
[Regional Economic Accounts
program](https://www.bea.gov/data/economic-accounts/regional) measures
local economic output and income by county, metropolitan area and state;
the [GDP-by-county
methodology](https://apps.bea.gov/scb/issues/2020/03-march/pdf/0320-county-level-gdp.pdf)
and [personal-income
methodology](https://www.bea.gov/system/files/methodologies/BEA-County-Personal-Income-Concepts-and-Methods.pdf)
pages describe how BEA estimates these figures. Read
[AGENTS.md](AGENTS.md) for the TIGER join, the GeoFIPS crosswalk and
tested queries.

## Tables

| Table | What it covers | Rows |
|---|---|---:|
| `CAGDP2` | Gross domestic product (GDP) by county | 2,708,950 |
| `CAGDP9` | Real GDP by county | 2,708,950 |
| `CAINC1` | County personal income summary: personal income, population, per capita personal income | 548,739 |
| `CAINC30` | Economic profile | 4,206,999 |
| `CAINC4` | Personal income by major component | 3,658,260 |

## Year ranges (measured)

| Table | Years |
|---|---|
| `CAGDP2` | 2001-2025 |
| `CAGDP9` | 2001-2025 |
| `CAINC1` | 1969-2025 |
| `CAINC30` | 1969-2025 |
| `CAINC4` | 1969-2025 |

BEA revises prior years on every release (this release's own footer:
see AGENTS.md); this collection replaces its whole time series on each
build and keeps prior releases under `versions/` (see `versions.json`).

## Geography levels

| geo_level | Rows |
|---|---:|
| county | 13,572,578 |
| state | 220,422 |
| region | 34,576 |
| nation | 4,322 |

3,149 distinct county-level `geoid` values. Only
`geo_level = 'county'` rows join to TIGER/Line county geometry; `state`,
`region` and `nation` rows are BEA's own rollups and carry no TIGER
geometry. See AGENTS.md for BEA's combined-geography GeoFIPS codes (a
Virginia independent-city crosswalk, Hawaii's Kalawao+Maui fold,
Connecticut's switch to planning regions) and which ones TIGER 2026
matches.
<!-- claim-check: bea-county-geoid-count
SELECT count(DISTINCT geoid) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.parquet') WHERE geo_level = 'county' HAVING n != 3149;
-->

## Suppression

1,063,456 of 13,831,898
value cells (7.7%) are NULL because BEA withheld or did
not report them (`value_suppressed_reason` holds why); a literal 0 is
always a real measured zero. See AGENTS.md for the rate by table.
<!-- claim-check: bea-zero-never-suppressed
SELECT geoid, "table", line_code, year FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.parquet') WHERE value = 0 AND value_suppressed_reason IS NOT NULL LIMIT 10;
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

## Per-capita personal income, top counties

```sql
SELECT geoid, geo_name, value AS per_capita_income
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.parquet')
WHERE "table" = 'CAINC1' AND line_code = '3' AND geo_level = 'county'
  AND year = (SELECT max(year) FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.parquet'))
ORDER BY value DESC
LIMIT 10;
```

## Joined copies and map

Two "middle path" joined-copy GeoParquet files ship alongside the long
table, both for 2025, geometry from TIGER/Line
2026:

- `bea_regional_accounts_county.parquet`: 3,152 counties
  (per-capita personal income, GDP per capita, 5-year real GDP CAGR,
  largest industry by GDP share, two personal-income shares). Virginia and
  Hawaii combination-area values are repeated across their TIGER
  component counties/cities so the map has no gap there (see AGENTS.md).
- `bea_regional_accounts_state.parquet`: 51 states,
  the same indicators, BEA's own state-level rollup.

The county copy also drives this collection's PMTiles and its six named
map styles (GDP per capita, per-capita personal income, real GDP 5-year
CAGR, largest industry by GDP share, transfer-receipts share, and
dividends/interest/rent share) — open it in the data browser (link at the
top of this page) to switch between them.

## Suggested uses

- BEA's own news release ["Gross Domestic Product by County and Personal Income by County, 2024"](https://www.bea.gov/news/2026/gross-domestic-product-county-and-personal-income-county-2024) (February 5, 2026) reports from this same county GDP series that real GDP rose in most US counties in 2024 and fell in the rest, and that "the percent change in real GDP ranged from a 76.6 percent increase in Carter County, MT, to a 46.3 percent decline in Baca County, CO."
- BEA's [Regional Economic Accounts](https://www.bea.gov/data/economic-accounts/regional) program page states the accounts "tell us about the geographic distribution of U.S. economic activity and growth," the standard source regional planners, researchers and journalists cite for a county or metro's GDP or per-capita income.

Beyond those attested uses: mapping GDP per capita or real GDP growth by
county (CAGDP2/CAGDP9, or the county-joined copy above); comparing a
county's industry mix by GDP share; measuring reliance on federal
transfer payments (CAINC30/CAINC4's transfer-receipts share); or joining
to BLS county employment and wages for output-per-job measures, as the
next section shows.

## Output per job: this collection joined to QCEW employment

The pattern worth stealing reads both economy collections at once. This
table measures the output. [`economy/qcew_county`](../qcew_county/README.md)
counts the covered jobs. The two share `geoid` and `year`, so one join
gives GDP per covered job for every county.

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

West Texas oil counties lead the result. Check the join loss before you
trust a national total. A direct `geoid` join drops every Virginia
independent-city combination and Hawaii's Kalawao fold, because QCEW
reports those as single TIGER counties. The `bea_tiger_crosswalk.parquet`
asset resolves them. The Connecticut legacy county codes drop too, for
the reason the crosswalk section above gives. QCEW also covers Puerto
Rico and the US Virgin Islands, which this collection does not.

## Limitations

County GDP and income are allocated from state totals using a mix of
source data and statistical models (BEA's own [GDP-by-county
methodology](https://apps.bea.gov/scb/issues/2020/03-march/pdf/0320-county-level-gdp.pdf)
and [personal-income
methodology](https://www.bea.gov/system/files/methodologies/BEA-County-Personal-Income-Concepts-and-Methods.pdf)
describe the allocation), not a direct county-level census; small-county
industry detail is more heavily modeled and more often suppressed (see the
suppression rate by table in AGENTS.md). BEA's own combined-geography
codes (Virginia, Hawaii, Connecticut, and historical Alaska/Wisconsin
boundaries) mean `geoid` is not always a single TIGER county; read
AGENTS.md before joining. This collection covers the 50 states and DC
only: BEA's county-level tables do not report Puerto Rico or the other US
territories.

## Files

| Asset | File | Size |
|---|---|---|
| Parquet | [`bea_regional_accounts.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.parquet) | 55.0 MB |
| PMTiles | [`bea_regional_accounts.pmtiles`](https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.pmtiles) | 2.0 MB |
| Parquet | [`bea_tiger_crosswalk.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_tiger_crosswalk.parquet) | 4.3 KB |
| GeoParquet | [`bea_regional_accounts_county.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts_county.parquet) | 60.1 MB |
| GeoParquet | [`bea_regional_accounts_state.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts_state.parquet) | 6.4 MB |

Row count: 13,831,898 (`table:row_count` in
[collection.json](collection.json)).

## Schema

| Column | Type | Description |
|---|---|---|
| `geoid` | string | BEA's own area code (GeoFIPS), 5 characters, kept exactly as published, quotes and leading space stripped. Includes BEA-specific combined-geography codes (Virginia independent-city combinations, Hawaii's Kalawao+Maui, Connecticut planning regions, historical Alaska and Wisconsin codes); see AGENTS.md. |
| `geo_name` | string | BEA's own area name (GeoName), verbatim, including the trailing '*' BEA appends to a footnoted combination or historical-boundary area. |
| `geo_level` | string | Derived from geoid's own pattern: 'nation' (00000), 'region' (BEA's eight combined regions), 'state' (including DC), or 'county'. Only 'county' rows join to TIGER geometry. |
| `table` | string | Which BEA bulk table this row came from: CAGDP2, CAGDP9, CAINC1, CAINC4 or CAINC30 (see README for what each covers). |
| `line_code` | string | BEA's own LineCode within `table`, decoded in `description`. Not unique across tables; always filter on `table` and `line_code` together. |
| `description` | string | Derived. line_code decoded against this release's own <table>__definition.xml, shipped in BEA's bulk zip. |
| `naics_code` | string | 2017 NAICS industry code(s) for a CAGDP2/CAGDP9 industry line (for example '52', '11,21', '48-49'). NULL for an aggregate line and for every CAINC1/CAINC4/CAINC30 row, which BEA reports with '...' in this field. |
| `unit` | string | BEA's own unit label for this line (for example 'Thousands of dollars', 'Number of persons', 'Dollars', or CAGDP9's 'Thousands of chained 2017 dollars'). |
| `year` | int32 | Calendar year. |
| `value` | float64 | The measured value in `unit`. NULL where BEA suppressed or did not report it; see value_suppressed_reason. A literal 0 is a real measured zero (BEA marks every withheld cell with a (D)/(NA)/(NM) code, never a 0 placeholder; measured against this release). |
| `value_suppressed_reason` | string | Derived. Why value is NULL: BEA's own (D) or (NA) code (verbatim reason from this release's footnote file), via tools/lib/nulls.suppress_to_null. NULL when value is present. |

Generated from `table:columns` in [collection.json](collection.json); see
the [agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| GDP per capita (default) | GDP per capita, 2025, sequential blue, 6 buckets at measured quantile breaks. Energy and finance counties are dramatic outliers (see AGENTS.md). |
| Per-capita personal income | Per-capita personal income, 2025, sequential green, 6 buckets at measured quantile breaks. |
| Real GDP growth, 5-year CAGR | Compound annual growth rate of real GDP, 2020-2025, diverging teal (shrinking) to maroon (growing), anchored at 0: every teal shade is a county whose real GDP shrank, every maroon shade is a county that held steady or grew, each shaded by quantile within its own sign. |
| Largest industry by GDP share | Categorical: the CAGDP2 top-level NAICS sector with the largest share of county GDP in 2025, one color per sector. |
| Transfer-receipts share of income | Share of 2025 personal income from government transfer receipts (Social Security, Medicare, Medicaid and more), sequential amber, 6 buckets at measured quantile breaks. |
| Dividends, interest and rent share | Share of 2025 personal income from dividends, interest and rent, sequential purple, 6 buckets at measured quantile breaks. Highlights retirement and wealth destinations. |

## Source and license

Producer: [U.S. Bureau of Economic Analysis](https://www.bea.gov/data/economic-accounts/regional).
Original source: [BEA Regional Economic Accounts (CAGDP2, CAGDP9, CAINC1, CAINC4, CAINC30)](https://apps.bea.gov/regional/downloadzip.htm).
- [CAGDP2 bulk zip (GDP by county, current dollars; original, mirrored vintage)](https://apps.bea.gov/regional/zip/CAGDP2.zip)
- [CAGDP9 bulk zip (real GDP by county, chained 2017 dollars)](https://apps.bea.gov/regional/zip/CAGDP9.zip)
- [CAINC1 bulk zip (personal income summary)](https://apps.bea.gov/regional/zip/CAINC1.zip)
- [CAINC4 bulk zip (personal income by major component)](https://apps.bea.gov/regional/zip/CAINC4.zip)
- [CAINC30 bulk zip (economic profile, per-capita and transfer-receipts detail)](https://apps.bea.gov/regional/zip/CAINC30.zip)

License: [Public domain (US government work)](https://www.usa.gov/government-copyright). BEA's own [Guidelines for Citing BEA](https://www.bea.gov/help/guidelines-for-citing-bea) page states "Citations are appreciated and appropriate" and gives a citation template naming the table and source URL; it carries no separate copyright notice. As a work of the US federal government, BEA's statistics are not subject to copyright in the United States (17 U.S.C. 105), the same public-domain basis energy/eia860m_generators uses for EIA.

Attribution: *U.S. Bureau of Economic Analysis, Regional Economic Accounts*

Cite as: *U.S. Bureau of Economic Analysis, Regional Economic Accounts (CAGDP2, CAGDP9, CAINC1, CAINC4, CAINC30). https://apps.bea.gov/regional/downloadzip.htm*

Changes from the source: BEA's five wide CSVs (one column per year) are reshaped to one long table (geoid, geo_name, geo_level, table, line_code, description, naics_code, unit, year, value, value_suppressed_reason); snake_case column names; `description` is derived by decoding `line_code` against that release's own `<table>__definition.xml`; `geo_level` is derived from `geoid`'s own pattern (nation/region/ state/county); BEA's `(D)`/`(NA)`/`(NM)` suppression codes become NULL plus a `value_suppressed_reason`, never a 0. `geoid` is kept exactly as BEA publishes it, including its combined-geography quirks (Virginia independent-city combinations, Hawaii's Kalawao+Maui, Connecticut's planning regions, and historical Alaska/Wisconsin codes); see AGENTS.md for the full crosswalk. The footer "Last updated" note and BEA's own per-table definitions are preserved verbatim in collection.json's `bea:footer_notes` field. Columns marked *Derived.* are computed by this catalog; every other value is as published.
The producer does not endorse this mirror.
