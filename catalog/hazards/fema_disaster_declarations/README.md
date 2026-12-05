# FEMA disaster declarations

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/collection.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)

Every federal disaster, emergency and fire-management declaration since
1953, from FEMA's [OpenFEMA Disaster Declarations Summaries v2](https://www.fema.gov/openfema-data-page/disaster-declarations-summaries-v2):
**70,699 rows**, **5,298 distinct
disasters**, **1953-05-02** through
**2026-12-01**. FEMA's [OpenFEMA API
documentation](https://www.fema.gov/about/openfema/api) and [how a
disaster gets declared](https://www.fema.gov/disaster/how-declared) (the
Stafford Act process) describe the program this data records. Read
[AGENTS.md](AGENTS.md) for the county-000 overload, the New England
duplicate-row dedup, and the Connecticut/Alaska geoid quirks.

**A declaration is an administrative act, not a measure of damage.** It
records that a program was authorized for an area, not how much damage
that area took; see Limitations below.

## Declaration types

| Type | Count |
|---|---:|
| `DR` | 46,836 |
| `EM` | 21,698 |
| `FM` | 2,165 |

## Top 10 incident types (measured)

Ranked by area-rows (one row per disaster/designated-area, FEMA's own
granularity); the distinct-disaster count differs because one disaster
can name many areas. Fire leads by distinct disasters
(1,790) despite ranking
lower here, because a fire declaration typically names few areas per
disaster while a storm or hurricane names many.

| Incident type | Area-rows | Distinct disasters |
|---|---:|---:|
| Severe Storm | 19,507 | 1,150 |
| Hurricane | 13,773 | 459 |
| Flood | 11,563 | 934 |
| Biological | 7,857 | 167 |
| Fire | 3,970 | 1,790 |
| Snowstorm | 3,707 | 171 |
| Severe Ice Storm | 2,956 | 75 |
| Tornado | 1,627 | 183 |
| Winter Storm | 1,378 | 36 |
| Drought | 1,292 | 46 |

Full distribution in `fema:by_incident_type` in
[collection.json](collection.json).

## The county-000 overload

FEMA's own field description for `fipsCountyCode` says it will be "000"
for a statewide designation and separately warns that "Indian
Reservations are not counties and thus will not have a FIPS county
code" (use `placeCode` instead) -- but that undersells the overload:
464
rows are a true statewide declaration (`designated_area = 'Statewide'`),
and 1,159 more share the same `000` code for a
tribal or village area that simply has no standard county FIPS. This
collection tells them apart with a derived `area_scope` column
('county', 'statewide' or 'tribal') rather than trusting `000` alone, and
the county rollup fans a statewide row out to every county in that state
while excluding tribal rows entirely (counted, not guessed at).
<!-- claim-check: fema-county-000-split
SELECT fips_county_code, area_scope, designated_area, count(*) FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/fema_disaster_declarations.parquet') WHERE (fips_county_code = '000' AND area_scope NOT IN ('statewide', 'tribal')) OR (fips_county_code != '000' AND area_scope IN ('statewide', 'tribal')) GROUP BY 1, 2, 3 LIMIT 10;
-->
<!-- claim-check: fema-county-geoid-null-for-noncounty
SELECT disaster_number, designated_area, area_scope, county_geoid FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/fema_disaster_declarations.parquet') WHERE (area_scope != 'county' AND county_geoid IS NOT NULL) OR (area_scope = 'county' AND county_geoid IS NULL) LIMIT 10;
-->
See
AGENTS.md for the full reasoning.

## Quick Start

```sql
INSTALL httpfs; LOAD httpfs;
SELECT disaster_number, declaration_title, incident_type, declaration_date,
       state, designated_area
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/fema_disaster_declarations.parquet')
WHERE incident_type = 'Hurricane'
ORDER BY declaration_date DESC
LIMIT 10;
```

## County rollup and map

The derived county rollup (`fema_disaster_declarations_county_rollup.parquet`,
3,277 counties, TIGER/Line
2026 geometry joined) counts declarations since
2000, in the last 12 months, years since the last declaration, and the
most frequent hazard type -- each measured **with and without** the 2020
biological (COVID-19) declarations, because COVID-19 was declared in
nearly every county at once and would otherwise swamp every other hazard
signal. It also backs this collection's PMTiles and six named map styles
(declarations since 2000, excluding and including COVID-19 as a
deliberate before/after pair; most frequent hazard; years since last
declaration; recent 12-month activity; and hurricane declarations) --
open it in the data browser (link at the top of this page) to switch
between them.

```sql
SELECT county_geoid, declarations_since_2000_excl_biological
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/fema_disaster_declarations_county_rollup.parquet')
ORDER BY declarations_since_2000_excl_biological DESC
LIMIT 10;
```

## Suggested uses

- OpenFEMA's own [Disaster Declarations Summaries v2 dataset page](https://www.fema.gov/openfema-data-page/disaster-declarations-summaries-v2) states "This dataset lists all official FEMA Disaster Declarations," the same record emergency managers, insurers, researchers and journalists query to see how often a given county has been hit, and by what kind of hazard.
- The dataset's own issue proposal (portolan-sdi/portolan-data#94) singles out comparing counties "with and without biological incidents," because COVID-19 (2020) was declared in nearly every county at once and would otherwise swamp every other hazard signal in a naive count.

Beyond those attested uses: mapping which counties are declared most
often and by what hazard; tracking years since a county's last
declaration as a crude recency signal; or joining the county rollup to
economy/bea_regional_accounts or health/places_county for a
hazard-frequency-against-income or hazard-frequency-against-health
comparison, as the next section shows.

## Declaration frequency joined to county income

[`economy/bea_regional_accounts`](../../economy/bea_regional_accounts/README.md)
(or, if that sub-catalog is not built yet when you read this,
[`economy/qcew_county`](../../economy/qcew_county/README.md)) shares
`county_geoid`/`geoid`. **Run this yourself** against the published
URLs; it is not pre-computed here.

<!-- not-runnable -->
```sql
WITH hazards AS (
  SELECT county_geoid, declarations_since_2000_excl_biological
  FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/fema_disaster_declarations_county_rollup.parquet')
),
income AS (
  SELECT geoid, value AS per_capita_income
  FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts.parquet')
  WHERE "table" = 'CAINC1' AND line_code = '3' AND geo_level = 'county'
    AND year = 2025
)
SELECT h.county_geoid, h.declarations_since_2000_excl_biological, i.per_capita_income
FROM hazards h JOIN income i ON i.geoid = h.county_geoid
ORDER BY h.declarations_since_2000_excl_biological DESC
LIMIT 10;
```

## Limitations

A declaration is an administrative act -- a program was authorized for
an area -- not a measure of physical damage, deaths or dollars lost; two
counties with the same declaration count can have taken very different
damage. FEMA's own designated-area list changes shape over time
(renamed boroughs, retired census areas, a state's own county
reorganization), and this collection's county_geoid resolves only the
cases AGENTS.md documents with a citation; everything else is left
unmatched rather than guessed at. The freely-associated Pacific nations
(FM, MH, PW) receive declarations too but have no TIGER county geometry
at all, so they never appear on the map, only in the raw declarations
table.

**Connecticut is a hole in the default map.** 42
county_geoid(s) measured this build never match a TIGER county and so
never render on the county rollup map, only in the raw declarations
table: all 8 Connecticut legacy counties (`09001`-`09015`, no
resolution exists -- see AGENTS.md), the unresolved Alaska retired-area
combinations, the old Shannon County, SD code (now Oglala Lakota
County) and the old Bedford City, VA code (now part of Bedford County),
and the Pacific compact-nation codes (FM, MH, PW). If your map looks
empty over Connecticut, this is why; join on `county_geoid` against the
raw declarations table, not the map, for a complete Connecticut count.

## Files

| Asset | File | Size |
|---|---|---|
| Parquet | [`fema_disaster_declarations.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/fema_disaster_declarations.parquet) | 3.9 MB |
| PMTiles | [`fema_disaster_declarations.pmtiles`](https://data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/fema_disaster_declarations.pmtiles) | 1.1 MB |
| Parquet | [`fema_tiger_crosswalk.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/fema_tiger_crosswalk.parquet) | 6.1 KB |
| GeoParquet | [`fema_disaster_declarations_county_rollup.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/fema_disaster_declarations_county_rollup.parquet) | 61.0 MB |

Row count: 70,699 (`table:row_count` in
[collection.json](collection.json)).

## Schema

| Column | Type | Description |
|---|---|---|
| `id` | string | FEMA's own UUID for this record. |
| `disaster_number` | int16 | Sequentially assigned number for the declared event (FEMA's disasterNumber). |
| `fema_declaration_string` | string | FEMA's own unique identifier: declarationType-disasterNumber-state, for example DR-4393-NC. |
| `declaration_type` | string | Two-character code: DR (major disaster), EM (emergency) or FM (fire management). |
| `state` | string | FEMA's state/territory/compact-nation postal abbreviation (50 states, DC, 5 US territories, and the freely-associated Pacific nations FM, MH and PW, none of which has TIGER county geometry). |
| `fips_state_code` | string | FEMA's 2-digit FIPS state code, as published. |
| `fips_county_code` | string | FEMA's 3-digit FIPS county code, as published. '000' is overloaded: see area_scope and AGENTS.md. |
| `place_code` | string | FEMA's internal location code: '0' for a true statewide declaration, '99' + the 3-digit county FIPS for most county rows, but a real, distinct place code (not a formula) for every area_scope='tribal' row and for 2,786 rows measured in this release overall -- FEMA's own field guidance says to identify a reservation by placeCode, not fipsCountyCode (see AGENTS.md). |
| `designated_area` | string | FEMA's own name for the designated area: a county, a tribal/village area, or the literal text 'Statewide'. |
| `county_geoid` | string | Derived. fips_state_code + fips_county_code, kept as published, for area_scope='county' rows only; NULL for 'statewide' and 'tribal' rows, which do not name a single county. Not resolved against the Alaska/Connecticut crosswalk here -- that resolution happens only in the county rollup asset; see AGENTS.md. |
| `area_scope` | string | Derived. 'county' (a normal county-level row), 'statewide' (fips_county_code='000', designated_area='Statewide') or 'tribal' (fips_county_code='000', every other designated_area -- a tribal or village area with no standard county FIPS). See AGENTS.md for the measured split. |
| `declaration_date` | date32 | Date the disaster was declared. |
| `fy_declared` | int16 | Fiscal year in which the disaster was declared. |
| `incident_type` | string | FEMA's primary incident type (for example Hurricane, Flood, Biological). One value per disaster_number (measured, this release). |
| `declaration_title` | string | FEMA's own title for the disaster. |
| `tribal_request` | bool | Whether this declaration was requested directly by a Tribal Nation, independent of a state. Narrower than, and not the same test as, area_scope='tribal' -- see AGENTS.md. |
| `ih_program_declared` | bool | Whether the Individuals and Households program was declared. |
| `ia_program_declared` | bool | Whether Individual Assistance was declared. |
| `pa_program_declared` | bool | Whether Public Assistance was declared. |
| `hm_program_declared` | bool | Whether Hazard Mitigation was declared. |
| `incident_begin_date` | date32 | Date the incident itself began. |
| `incident_end_date` | date32 | Date the incident itself ended; NULL for an ongoing or never-closed incident. |
| `disaster_closeout_date` | date32 | Date all financial transactions for every program closed; NULL until closeout. |
| `declaration_request_number` | string | FEMA's number for the declaration request. |
| `declaration_request_date` | date32 | Date the declaration request was made. |
| `last_ia_filing_date` | date32 | Last date Individual Assistance requests could be filed; populated for 1998 forward only. |
| `incident_id` | string | FEMA's identifier for the underlying incident, which may or may not become a declared disaster. |
| `region` | int16 | FEMA region (1-10) where the disaster occurred. |
| `designated_incident_types` | string | Comma-separated incident-type codes FEMA designated for this area (for example 'H' hurricane, 'F' flood). |
| `last_refresh` | timestamp | Timestamp FEMA last updated this record in the API data store (OpenFEMA refreshes roughly every 20 minutes). |
| `hash` | string | FEMA's own MD5 hash of this record's fields and values. |

Generated from `table:columns` in [collection.json](collection.json); see
the [agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Declarations since 2000 (excluding COVID-19) (default) | Count of distinct disaster declarations per county since 2000, excluding the 2020 biological (COVID-19) declarations that hit nearly every county at once. Sequential orange-red, 6 buckets at measured quantile breaks. |
| Declarations since 2000 (including COVID-19) | The same count, including COVID-19. Compare against the excl-COVID-19 default style: 3,231 of 3,277 counties (98.6%) jump by exactly 2 declarations (mean +1.97), because the 2020 biological declaration landed as both a DR and an EM number almost everywhere -- the distortion this pair is built to make visible, not an interesting hazard pattern. |
| Most frequent hazard (excluding COVID-19) | Categorical: the incident type with the most distinct declarations per county, excluding biological declarations. One color per hazard type that actually occurs: 12 of 15 defined hazard colors are measured as some county's top type in this release (biological can never appear here by construction); unused colors are left out of the style rather than shipped as dead legend entries. |
| Years since last declaration (excluding COVID-19) | Years since each county's most recent non-biological declaration, sequential orange-red reversed: counties hit most recently are the hottest color. 6 buckets at measured quantile breaks. |
| Declared in the last 12 months (excluding COVID-19) | Count of distinct non-biological declarations in the 12 months before this release's own latest record, sequential orange-red, 4 buckets (most counties have 0-2 recent declarations, so several quantiles collapse to the same break and are dropped rather than shipped as duplicate, MapLibre-invalid stops). |
| Hurricane declarations | Count of distinct Hurricane-type declarations per county, sequential orange-red, 5 buckets at measured quantile breaks (a collapsed quantile is dropped, not shipped as a duplicate stop). Picked over a floods-only style for its sharper coastal-band spatial story; see AGENTS.md for the measured comparison. |

## Source and license

Producer: [Federal Emergency Management Agency](https://www.fema.gov/about/openfema).
Original source: [FEMA OpenFEMA Disaster Declarations Summaries (v2)](https://www.fema.gov/openfema-data-page/disaster-declarations-summaries-v2).
- [OpenFEMA full-file Parquet download (original, mirrored vintage)](https://www.fema.gov/api/open/v2/DisasterDeclarationsSummaries.parquet)

License: [Public domain (US government work); OpenFEMA citation required](https://www.fema.gov/about/openfema/terms-conditions). FEMA's OpenFEMA [Terms and Conditions](https://www.fema.gov/about/openfema/terms-conditions), Citing Data section, states: "Users should cite the specific API endpoint (including the version) either by name or preferably by URL," "Users should cite the date and preferably the time when the FEMA data are accessed, retrieved, or downloaded," and "Users must clearly state that 'This product uses the Federal Emergency Management Agency's OpenFEMA API, but is not endorsed by FEMA. The Federal Government or FEMA cannot vouch for the data or analyses derived from these data after the data have been retrieved from the Agency's website(s).'" The same page disclaims all warranties: "FEMA's APIs are provided 'as is' and on an 'as-available' basis." As a work of the US federal government, the underlying data is not subject to copyright in the United States (17 U.S.C. 105); the citation requirement above is OpenFEMA's own terms of use, not a copyright license.

Attribution: *Federal Emergency Management Agency (FEMA), OpenFEMA Disaster Declarations Summaries v2*

Cite as: *This product uses the Federal Emergency Management Agency's OpenFEMA API, but is not endorsed by FEMA. The Federal Government or FEMA cannot vouch for the data or analyses derived from these data after the data have been retrieved from the Agency's website(s). https://www.fema.gov/openfema-data-page/disaster-declarations-summaries-v2*

Changes from the source: snake_case column names; a derived `county_geoid` (the raw 5-digit FIPS state+county code, kept as published, NULL for a statewide or tribal-area row) and a derived `area_scope` ('county', 'statewide' or 'tribal') added to the declarations table so a reader does not have to re-derive FEMA's own county-000 overload (see AGENTS.md). The derived county rollup asset is new: it deduplicates FEMA's own repeated rows (New England towns and similar cases listed separately under one county FIPS code), resolves the handful of retired Alaska codes this release's own data still carries where resolvable, fans a statewide declaration out to every county in that state, and excludes tribal-area rows (counted, not guessed at). Connecticut's 8 legacy county codes carry no resolution at all: the US Bureau of Labor Statistics' own technical note on the Connecticut switch (OMB approved moving from counties to planning regions in 2022, effective in published data starting with 2024) states "there is no direct mapping between the old and new counties," so those rows are kept, counted and left unmatched rather than forced onto a planning region crosswalk that does not exist. Columns marked *Derived.* are computed by this catalog; every other value is as FEMA published it.
The producer does not endorse this mirror.
