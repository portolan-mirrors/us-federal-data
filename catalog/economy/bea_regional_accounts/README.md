# BEA regional economic accounts

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/collection.json) · [View on Source Cooperative](https://source.coop/portolan-mirrors/us-federal-data) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues)

County-, state- and region-level economic accounts from the Bureau of
Economic Analysis [Regional Economic
Accounts](https://apps.bea.gov/regional/downloadzip.htm): **13,831,898
rows**, vintage **2026-12**, reshaped from five bulk CSV tables into one
long table (`geoid`, `table`, `line_code`, `year`, `value`). BEA's own
[Regional Economic Accounts
program](https://www.bea.gov/data/economic-accounts/regional) measures
local economic output and income by county, metropolitan area and state;
the [GDP-by-county
methodology](https://www.bea.gov/sites/default/files/methodologies/county_gdp_methodology.pdf)
and [personal-income
methodology](https://www.bea.gov/resources/methodologies/personal-income-county-metro-other-local-areas)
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

## Suppression

1,063,456 of 13,831,898
value cells (7.7%) are NULL because BEA withheld or did
not report them (`value_suppressed_reason` holds why); a literal 0 is
always a real measured zero. See AGENTS.md for the rate by table.

## Quick Start

```sql
INSTALL httpfs; LOAD httpfs;
SELECT geoid, geo_name, year, value
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.parquet')
WHERE "table" = 'CAINC1' AND line_code = '3' AND geo_level = 'county'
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

## Suggested uses

- BEA's own news release ["Gross Domestic Product by County and Personal Income by County, 2024"](https://www.bea.gov/news/2026/gross-domestic-product-county-and-personal-income-county-2024) (February 5, 2026) reports from this same county GDP series that real GDP rose in most US counties and fell in most of the rest in 2024, and that "the percent change in real GDP ranged from a 76.6 percent increase in Carter County, MT, to a 46.3 percent decline in Baca County, CO."
- BEA's [Regional Economic Accounts](https://www.bea.gov/data/economic-accounts/regional) program page states the accounts "tell us about the geographic distribution of U.S. economic activity and growth," the standard source regional planners, researchers and journalists cite for a county or metro's GDP or per-capita income.

Beyond those attested uses: mapping GDP per capita or real GDP growth by
county (CAGDP2/CAGDP9); comparing a county's industry mix by GDP share;
measuring reliance on federal transfer payments (CAINC30's transfer-
receipts share); joining to [QCEW county
employment](../qcew_county/README.md) on `geoid` and `year` once that
collection is built, for output-per-job measures.

## Limitations

County GDP and income are allocated from state totals using a mix of
source data and statistical models (BEA's own [GDP-by-county
methodology](https://www.bea.gov/sites/default/files/methodologies/county_gdp_methodology.pdf)
and [personal-income
methodology](https://www.bea.gov/resources/methodologies/personal-income-county-metro-other-local-areas)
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
| Parquet | [`bea_tiger_crosswalk.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_tiger_crosswalk.parquet) | 0.0 MB |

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
