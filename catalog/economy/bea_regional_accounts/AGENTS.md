# Agent guide: BEA regional economic accounts

Long-format table, one row per area/table/line/year (13,831,898
rows, vintage `2026-12`, release date in `bea:release_date` in
collection.json). Non-spatial Parquet (no geometry column), zstd,
dictionary-encoded `table`/`geo_level`. Public domain (US government
work); BEA asks to be cited.

Data: `https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.parquet`
Crosswalk: `https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_tiger_crosswalk.parquet`

## Keys

| Column | Use |
|---|---|
| `geoid` | BEA's own GeoFIPS, 5 characters. Joins one-to-one to [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json) county GEOIDs for `geo_level = 'county'` rows that are not one of the quirks below. State/region/nation rows carry no TIGER geometry. |
| `table` + `line_code` | Together identify one BEA measure (for example `CAINC1` + `3` = per-capita personal income). `line_code` alone repeats across tables with different meanings. |
| `geoid` + `table` + `line_code` + `year` | Unique row. |

## Why `geoid` is not always one TIGER county

BEA keeps its own combined-geography codes rather than a county's real
FIPS code in five situations, all kept verbatim in this table and
resolved (where resolvable) in the crosswalk asset above:

1. **Virginia independent-city combinations** (23 codes, `519xx`, every
   year): BEA's [County Personal Income: Concepts and
   Methods](https://www.bea.gov/system/files/methodologies/BEA-County-Personal-Income-Concepts-and-Methods.pdf),
   paragraph 1.49(2), states "The independent cities of Virginia with
   populations of less than 100,000 have been combined with an adjacent
   county and given codes starting at 901."
   The crosswalk has one row per component; a `519xx` code never appears
   split in BEA's own data. 51 crosswalk rows total.
2. **Hawaii: Kalawao folded into Maui** (`15901`, every year). TIGER
   carries Kalawao (`15005`) and Maui (`15009`) separately; the crosswalk
   maps `15901` to both.
3. **Connecticut: counties to planning regions.** BEA's own footnote:
   "Estimates for 2024 forward reflect Connecticut county-level
   statistics using the states nine planning regions." Measured in this
   release: the 8 legacy county codes (`09001`-`09015`) are NULL from
   2024 forward, and the 9 planning-region codes (`09110`-`09190`) are
   NULL before 2024 — perfectly complementary, never both populated for
   the same year. The planning-region codes equal TIGER/Line 2026's own
   Connecticut GEOIDs exactly (no crosswalk row needed); the legacy
   county codes match nothing in TIGER 2026 and need an older TIGER
   vintage, which this catalog does not carry.
4. **Wisconsin: Shawano+Menominee before 1989** (`55901`), same
   complementary-coverage pattern as Connecticut, just older (measured
   cutoff: 1988/1989) and smaller (one code, one county pair).
5. **Alaska: historical census areas and divisions** (25 codes), each
   superseded on its own date per BEA's footnote (1979 through 2019).

### Measured, no TIGER 2026 match at all

| Codes | Count | Populated years | Why |
|---|---:|---|---|
| Connecticut legacy counties (09001-09015) | 8 | through 2023 | Superseded by the 9 planning regions (09110-09190) for 2024 forward; see the crosswalk note on Connecticut above. |
| Alaska historical census areas/divisions | 25 | through each one's own superseding year (1979-2019, per BEA's footnote) | Superseded by current Alaska borough/census-area codes, which do match TIGER 2026. |
| Wisconsin Shawano+Menominee combination (55901) | 1 | through 1988 | Menominee (55078) and Shawano (55115) report separately, and match TIGER 2026, for 1989 forward. |

### Measured, TIGER-only (BEA's county tables do not cover them)

91 TIGER 2026 county-equivalent GEOIDs have no BEA row at any geo_level:
78 Puerto Rico municipios, 5 American Samoa, 4 Northern Mariana Islands, 3
US Virgin Islands and 1 Guam. BEA's regional accounts cover the 50 states
and DC only.

## Suppression rate by table (measured)

| Table | Suppressed |
|---|---|
| `CAGDP2` | 17.7% (480,438 of 2,708,950) |
| `CAGDP9` | 17.7% (480,438 of 2,708,950) |
| `CAINC1` | 1.2% (6,690 of 548,739) |
| `CAINC30` | 1.2% (51,290 of 4,206,999) |
| `CAINC4` | 1.2% (44,600 of 3,658,260) |

A literal `0` in `value` is always a real measured zero: BEA marks every
withheld cell with `(D)`, `(NA)` or `(NM)` (confirmed against this
release's own footnote file), never a 0 placeholder. Do not `COALESCE`
`value` to 0 before checking `value_suppressed_reason`, or a suppressed
cell silently becomes a real zero in a sum or mean.

## Recipes (all run against this release's output)

Per-capita personal income, top 5 counties, latest year:

```sql
SELECT geoid, geo_name, value AS per_capita_income
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.parquet')
WHERE "table" = 'CAINC1' AND line_code = '3' AND geo_level = 'county'
  AND year = (SELECT max(year) FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.parquet') WHERE "table"='CAINC1')
ORDER BY value DESC LIMIT 5;
```

Result:

| geoid | geo_name | Per-capita income |
|---|---|---:|
| 56039 | Teton, WY | 573,580 |
| 48301 | Loving, TX | 306,058 |
| 08097 | Pitkin, CO | 282,540 |
| 49043 | Summit, UT | 274,674 |
| 36061 | New York, NY | 240,361 |

GDP by industry for one county (join `line_code` to `description` for
human-readable industry names):

```sql
SELECT line_code, description, year, value
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.parquet')
WHERE "table" = 'CAGDP2' AND geoid = '06075' AND year = 2024
ORDER BY line_code;
```

Result (first row): San Francisco, CA all-industry-total GDP in 2024 was
$275,434,512 thousand.

Resolve a Virginia combination-area code to its component TIGER counties:

```sql
SELECT bea_geoid, bea_geo_name, tiger_geoid, tiger_name
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_tiger_crosswalk.parquet')
WHERE bea_geoid = '51919';
```

County with the highest measured transfer-receipts total in CAINC30,
latest year (sanity-check only; CAINC30's line codes are totals, not
shares — divide by CAINC1 personal income for a share):

```sql
SELECT geoid, geo_name, value
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.parquet')
WHERE "table" = 'CAINC30' AND geo_level = 'county'
  AND year = (SELECT max(year) FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.parquet') WHERE "table"='CAINC30')
ORDER BY value DESC LIMIT 1;
```

Result: Los Angeles, CA (06037),
$853,186,325 thousand in total transfer receipts.

Top 5 counties by GDP per capita, 2025 (from the county-joined
copy, not the long table):

```sql
SELECT geoid, geo_name, gdp_per_capita
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts_county.parquet')
ORDER BY gdp_per_capita DESC LIMIT 5;
```

Result:

| geoid | geo_name | GDP per capita ($) |
|---|---|---:|
| 48301 | Loving, TX | 211,950,346 |
| 48311 | McMullen, TX | 3,831,509 |
| 48173 | Glasscock, TX | 3,601,238 |
| 48317 | Martin, TX | 2,968,369 |
| 48461 | Upton, TX | 2,401,315 |

## Joined copies, PMTiles and styles

`bea_regional_accounts_county.parquet` and `bea_regional_accounts_state.parquet`
are the "middle path" joined copies (`tools/lib/tiger_join.write_joined_copy`):
the 2025 headline slice (see `_headline_table` in
`tools/build_bea.py` for the exact pivot) joined to TIGER/Line
2026 polygon geometry. Measured TIGER join report,
this build:

- County: 3,144/3,152
  rows matched a TIGER county GEOID; 8
  unmatched df geoid(s); 91
  TIGER county/city feature(s) this slice never references (mostly US
  territories BEA does not cover, and counties already folded into their
  state total if that state reports no counties at all this year, neither
  of which this collection claims to cover). The unmatched df geoid(s) are
  the legacy Connecticut county codes (09001, 09003, 09005, 09007, 09009, 09011, 09013, 09015).
  `bea_regional_accounts_county.parquet` therefore carries
  8 row(s) with a real
  2025 value and a NULL `geometry`: TIGER 2026
  carries only Connecticut's 9 planning regions (see the Connecticut
  crosswalk note above). Filter `WHERE geometry IS NOT NULL` before
  mapping this asset, or those rows render as a gap.
- State: 51/51
  rows matched (BEA's 5-digit state GeoFIPS is truncated to the bare
  2-digit STATEFP before this join; see the county-joined copy's own
  `table:columns` note on `geoid`).

**Join trap, fixed 2026-12-04**: `_headline_sql` used to `GROUP BY
geoid, geo_name`, not `geoid` alone. BEA's own CAINC1/CAINC4/CAINC30
tables carry a trailing `*` on some single-county `geo_name` values
(e.g. "Aleutians East Borough, AK*") that its CAGDP2/CAGDP9 tables omit
for that identical geoid -- a BEA source-table footnote inconsistency,
not a real naming difference. Grouping by the raw `geo_name` split 18
real county geoids into two half-NULL rows apiece: one row carried
`population`/`personal_income_total`/`per_capita_personal_income` from
the asterisked tables with `gdp_total` and every other GDP column NULL,
the other carried `gdp_total`/`real_gdp_2025`/`real_gdp_2020` from the
plain tables with `population` NULL -- so `gdp_per_capita`
(`gdp_total * 1000 / population`) was silently NULL for all 18 geoids,
never flagged as suppressed. The fix groups by `geoid` alone and
normalizes `geo_name` with `trim(geo_name, '*')` before picking a
value, so every source table's columns for one geoid land in the one
row. This was a build-time bug, not BEA-published data; it never
affected `bea_regional_accounts.parquet` (the long table), only the
county-joined copy.

The county copy also backs this collection's PMTiles (layer `counties`)
and its six named map styles: GDP per capita (sequential blue, default),
per-capita personal income (sequential green), real GDP 5-year CAGR
(diverging teal/maroon), largest industry by GDP share (categorical, 15
sectors), transfer-receipts share (sequential amber) and dividends/
interest/rent share (sequential purple). Every sequential/diverging
style's breaks are measured quantiles of the county-joined copy's own
column (`_measured_breaks` in `tools/build_bea.py`), recomputed every
build; none is hand-typed. The palette uses a different hue family from
`energy/eia860m_generators`' warm energy-technology colors. The clash
check against `economy/qcew_county` is now complete: that collection's
default is a pink-to-purple pay ramp, this one's default is a blue GDP
ramp, so the two read apart in a card grid. The one near-collision is
this collection's purple dividends/interest/rent ramp against QCEW's
purple public-share ramp. Neither is a default, so no catalog page shows
them side by side.

## How this file was built

`tools/build_bea.py` downloads the five keyless bulk zips from
https://apps.bea.gov/regional/downloadzip.htm, reads each one's own
combined `<TABLE>__ALL_AREAS_*.csv` (dropping the trailing footer/note
rows by requiring a 5-digit GeoFIPS), melts the wide year columns to long
rows, decodes `line_code` against that same zip's own
`<TABLE>__definition.xml`, and converts BEA's `(D)`/`(NA)`/`(NM)` codes to
NULL plus a reason via `tools/lib/nulls.suppress_to_null` before any
numeric coercion. Written as a single Parquet file (not hive-partitioned
by table): the full long-format reshape is small (13,831,898
rows), so one file lets a reader filter on `table`/`geoid`/`year` via
Parquet row-group statistics (sorted `table`, `geoid`, `line_code`, `year`
before writing) without needing to know a partition layout up front.

## Related collections

- [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json): the TIGER county/state geometry
  this collection's `geoid` joins to.
- `economy/qcew_county` (built, same catalog): BLS county employment and
  wages. It joins on `geoid` and `year`. See the output-per-job recipe in
  this collection's README. QCEW reports Virginia independent cities and
  Hawaii's Kalawao as separate TIGER counties, so resolve this
  collection's combination codes through `bea_tiger_crosswalk.parquet`
  before you join. QCEW covers Puerto Rico and the US Virgin Islands.
  This collection does not.
