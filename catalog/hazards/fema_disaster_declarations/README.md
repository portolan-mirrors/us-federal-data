# FEMA disaster declarations

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/collection.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)

FEMA's [OpenFEMA Disaster Declarations Summaries v2](https://www.fema.gov/openfema-data-page/disaster-declarations-summaries-v2):
**70,699 rows**, **5,298 distinct
disaster numbers**, declaration dates **1953-05-02**
to **2026-12-01**. FEMA's dataset page says:
"This dataset lists all official FEMA Disaster Declarations, beginning with the first disaster declaration in 1953 and features all three disaster declaration types: major disaster, emergency, and fire management assistance." The collection adds a derived county rollup with
geometry and a crosswalk for retired Alaska and Connecticut codes. Read
[AGENTS.md](AGENTS.md) before a count or a join. It covers the `000`
county code, the duplicate county rows, the codes with no TIGER county
and the CRS of the rollup.

## What a row is

One row per disaster number and designated area. FEMA describes
`declaration_type` as: "Two character code that defines if this is a major disaster, fire management, or emergency declaration."

| `declaration_type` | Rows |
|---|---:|
| `DR` | 46,836 |
| `EM` | 21,698 |
| `FM` | 2,165 |

## Top 10 incident types

Sorted by rows. One disaster number can have many rows, so the two
counts differ.

| `incident_type` | Rows | Distinct disaster numbers |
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

`fema:by_incident_type` in [collection.json](collection.json) has each
type.

## `fips_county_code = '000'`

`000` is on 464 rows with
`designated_area = 'Statewide'` and on
1,159 rows with another
`designated_area`. The derived `area_scope` column separates them:
`county`, `statewide` or `tribal`. `county_geoid` is NULL on `statewide`
and `tribal` rows.
<!-- claim-check: fema-county-000-split
SELECT fips_county_code, area_scope, designated_area, count(*) FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/fema_disaster_declarations.parquet') WHERE (fips_county_code = '000') != (area_scope IN ('statewide', 'tribal')) OR (area_scope = 'statewide') != (fips_county_code = '000' AND designated_area = 'Statewide') GROUP BY 1, 2, 3 LIMIT 10;
-->
<!-- claim-check: fema-county-geoid-null-for-noncounty
SELECT disaster_number, designated_area, area_scope, county_geoid FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/fema_disaster_declarations.parquet') WHERE (area_scope != 'county' AND county_geoid IS NOT NULL) OR (area_scope = 'county' AND county_geoid IS NULL) LIMIT 10;
-->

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

`fema_disaster_declarations_county_rollup.parquet` has 3,277
rows, one per county code. 3,235 rows have TIGER/Line
2026 county geometry. The file counts distinct
disaster numbers per county, with and without
`incident_type = 'Biological'`. A statewide declaration counts for each
TIGER county of the state. Rows with `area_scope = 'tribal'` are not
counted. The geometry column declares NAD83
(EPSG:4269), not OGC:CRS84. The rollup is the source of the
PMTiles and of the map styles in the table below.

```sql
SELECT county_geoid, NAMELSAD, declarations_since_2000_excl_biological
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/fema_disaster_declarations_county_rollup.parquet')
ORDER BY declarations_since_2000_excl_biological DESC, county_geoid
LIMIT 5;
```

Result: Los Angeles County (`06037`) 65, Washoe County (`32031`) 48, Chelan County (`53007`) 46, Riverside County (`06065`) 45, Oklahoma County (`40109`) 43.

**Connecticut shows a false zero on the map.** The rollup has 9 Connecticut rows with geometry (`09110` to `09190`). Each has `declarations_since_2000 = 0`, and the default style draws a value below 5 in its lowest class. That 0 is false. FEMA's Connecticut county rows use other codes (`09001` to `09015`): 8 rollup rows with no geometry and a `declarations_since_2000` of 20 to 27. The latest of FEMA's Connecticut county rows has the declaration date 2024-10-24. For a Connecticut count, read the rows with no geometry.
<!-- claim-check: fema-connecticut-rows-having-geometry-are-zero
SELECT county_geoid, declarations_since_2000 FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/fema_disaster_declarations_county_rollup.parquet') WHERE county_geoid LIKE '09%' AND (geometry IS NULL) = (declarations_since_2000 = 0) LIMIT 10;
-->

## Suggested uses

- FEMA's [Disaster Declarations Summaries v2 dataset page](https://www.fema.gov/openfema-data-page/disaster-declarations-summaries-v2) describes the data: "Disaster Declarations Summaries is a summarized dataset describing all federally declared disasters."

## Declarations joined to county income

[`economy/bea_regional_accounts`](../../economy/bea_regional_accounts/README.md)
has per capita personal income by county code. Read both agent guides
before a join on the code.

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

- The table records declarations and the programs declared. It has no
  column for damage, cost or deaths.
- FEMA's dataset page says: "The dataset includes declared recovery programs and geographic areas (county not available before 1964; Fire Management records are considered partial due to historical nature of the dataset)."
- 42 rollup rows have a code with no TIGER/Line
  2026 county and a NULL geometry. AGENTS.md lists
  them by state.
- The rollup has no row with geometry for the `state` values
  `FM`, `MH`, `PW`.

## Files

| Asset | File | Size |
|---|---|---|
| Parquet | [`fema_disaster_declarations.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/fema_disaster_declarations.parquet) | 3.9 MB |
| PMTiles | [`fema_disaster_declarations.pmtiles`](https://data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/fema_disaster_declarations.pmtiles) | 1.1 MB |
| Parquet | [`fema_tiger_crosswalk.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/fema_tiger_crosswalk.parquet) | 6.1 KB |
| GeoParquet | [`fema_disaster_declarations_county_rollup.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/fema_disaster_declarations_county_rollup.parquet) | 44.5 MB |

Row count: 70,699 (`table:row_count` in
[collection.json](collection.json)).

## Schema

| Column | Type | Description |
|---|---|---|
| `id` | string | FEMA: "Unique ID assigned to the record" |
| `disaster_number` | int16 | FEMA: "Sequentially assigned number used to designate an event or incident declared as a disaster." Not unique in this table: one row per designated area. |
| `fema_declaration_string` | string | FEMA: "Agency standard method for uniquely identifying Stafford Act declarations - Concatenation of declaration type, disaster number and state code. Ex: DR-4393-NC" |
| `declaration_type` | string | FEMA: "Two character code that defines if this is a major disaster, fire management, or emergency declaration." |
| `state` | string | FEMA: "The name or phrase describing the U.S. state, district, or territory" 59 distinct values. The county rollup has no row with geometry for FM, MH, PW. |
| `fips_state_code` | string | FEMA: "FIPS two-digit numeric code used to identify the United States, the District of Columbia, US territories, outlying areas of the US and freely associated states" |
| `fips_county_code` | string | FEMA: "FIPS three-digit numeric code used to identify counties and county equivalents in the United States, the District of Columbia, US territories, outlying areas of the US and freely associated states. Please note that Indian Reservations are not counties and thus will not have a FIPS county code, please utilize the placeCode field instead. If the designation is made for the entire state, this value will be 000 as multiple (all) counties cannot be entered." '000' is on statewide rows and on tribal-area rows. See area_scope. |
| `place_code` | string | FEMA: "A unique code system FEMA uses internally to recognize locations that takes the numbers '99' + the 3-digit county FIPS code. There are some declared locations that dont have recognized FIPS county codes in which case we assigned a unique identifier" '0' on each statewide row. '99' + fips_county_code on 67,449 of 69,076 county rows. |
| `designated_area` | string | FEMA: "The name or phrase describing the geographic area that was included in the declaration" |
| `county_geoid` | string | Derived. fips_state_code + fips_county_code where area_scope = 'county', else NULL. FEMA's code as published: the crosswalk asset is not applied here. |
| `area_scope` | string | Derived. 'county' (fips_county_code is not '000'), 'statewide' (fips_county_code '000' and designated_area 'Statewide') or 'tribal' (fips_county_code '000' and another designated_area). |
| `declaration_date` | date32 | FEMA: "Date the disaster was declared" |
| `fy_declared` | int16 | FEMA: "Fiscal year in which the disaster was declared" |
| `incident_type` | string | FEMA: "The primary or official type of incident such as fire or flood. Secondary incident types may have been designated. See the designatedIncidentTypes field." One value per disaster_number. |
| `declaration_title` | string | FEMA: "Title for the disaster" |
| `tribal_request` | bool | FEMA: "Denotes that a declaration request was submitted directly to the President, independently of a state, by a Tribal Nation." Not the test for a tribal area. See area_scope. |
| `ih_program_declared` | bool | FEMA: "Denotes whether the Individuals and Households program was declared for this disaster." |
| `ia_program_declared` | bool | FEMA: "Denotes whether the Individual Assistance program was declared for this disaster." |
| `pa_program_declared` | bool | FEMA: "Denotes whether the Public Assistance program was declared for this disaster." |
| `hm_program_declared` | bool | FEMA: "Denotes whether the Hazard Mitigation program was declared for this disaster." |
| `incident_begin_date` | date32 | FEMA: "Date the incident itself began" |
| `incident_end_date` | date32 | FEMA: "Date the incident itself ended" |
| `disaster_closeout_date` | date32 | FEMA: "Date all financial transactions for all programs are completed" |
| `declaration_request_number` | string | FEMA: "Number assigned to the declaration request" |
| `declaration_request_date` | date32 | FEMA: "The date when the declaration request was made" |
| `last_ia_filing_date` | date32 | FEMA: "Last date when IA requests can be filed. Data available after 1998 only. The date only applies if IA has been approved for the disaster." |
| `incident_id` | string | FEMA: "Unique identifier for an incident. Incidents are events that may or may not become declared disasters." |
| `region` | int16 | FEMA: "Number (1-10) used to represent the FEMA region where the disaster occurred." |
| `designated_incident_types` | string | FEMA: "A comma-separated list of incident types designated for the disaster. The primary incident type is described in the incidentType field." FEMA's code list gives these meanings for the codes in this table, most frequent first: W: Severe Storm; F: Flood; T: Tornado; M: Mud/Landslide; 2: Straight-Line Winds; H: Hurricane; 4: Tropical Storm; 5: Winter Storm; S: Snowstorm; Z: Other; R: Fire; C: Coastal Storm; 8: Tropical Depression; O: Severe Ice Storm; D: Drought; G: Freezing; Q: Crop Losses; I: Terrorist; K: Dam/Levee Break; J: Typhoon; P: Fishing Losses; Y: Human Cause; 1: Explosion; A: Tsunami; E: Earthquake; V: Volcanic Eruption; L: Chemical. NULL on 47,812 rows. |
| `last_refresh` | timestamp | FEMA: "Date the record was last updated in the API data store" |
| `hash` | string | FEMA: "MD5 Hash of the fields and values of the record" |

Generated from `table:columns` in [collection.json](collection.json); see
the [agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Declarations since 2000 (excluding COVID-19) (default) | Count of distinct disaster numbers per county since 2000, without incident_type 'Biological' (declarations_since_2000_excl_biological). Sequential orange-red at quantile breaks. |
| Declarations since 2000 (including COVID-19) | The same count with incident_type 'Biological' (declarations_since_2000). 3,231 of 3,277 rollup rows are higher by 2 than in the default style. |
| Most frequent hazard (excluding COVID-19) | Categorical: the incident type with the most distinct disaster numbers per county, without 'Biological' (most_frequent_incident_type_excl_biological). One color for each of the 12 incident types that occur in the column. |
| Years since last declaration (excluding COVID-19) | Years from the latest declaration of the county to fema:as_of, without 'Biological' (years_since_last_declaration_excl_biological). Reversed orange-red at quantile breaks: the lowest value has the darkest color. |
| Declared in the last 12 months (excluding COVID-19) | Count of distinct disaster numbers in the 365 days before fema:as_of, without 'Biological' (declarations_last_12mo_excl_biological). Sequential orange-red at quantile breaks. |
| Hurricane declarations | Count of distinct disaster numbers with incident_type 'Hurricane' per county (hurricanes_count). Sequential orange-red at quantile breaks. |

## Source and license

Producer: [Federal Emergency Management Agency](https://www.fema.gov/about/openfema).
Original source: [FEMA OpenFEMA Disaster Declarations Summaries (v2)](https://www.fema.gov/openfema-data-page/disaster-declarations-summaries-v2).
- [OpenFEMA full-file Parquet download (original, mirrored vintage)](https://www.fema.gov/api/open/v2/DisasterDeclarationsSummaries.parquet)

License: [Public domain (US government work); OpenFEMA citation required](https://www.fema.gov/about/openfema/terms-conditions). FEMA's OpenFEMA [Terms and Conditions](https://www.fema.gov/about/openfema/terms-conditions) say: "Users should cite the specific API endpoint (including the version) either by name or preferably by URL." They also say: "Users should cite the date and preferably the time when the FEMA data are accessed, retrieved, or downloaded using the API or from the OpenFEMA site." The citation below uses the statement that the same page gives: "This product uses the Federal Emergency Management Agency's OpenFEMA API, but is not endorsed by FEMA. The Federal Government or FEMA cannot vouch for the data or analyses derived from these data after the data have been retrieved from the Agency's website(s)." The page has a warranty disclaimer: "FEMA hereby disclaims all warranties of any kind, express or implied, including without limitation the warranties of merchantability, fitness for a particular purpose, and non-infringement." [17 U.S.C. 105](https://www.copyright.gov/title17/92chap1.html) says: "Copyright protection under this title is not available for any work of the United States Government"

Attribution: *Federal Emergency Management Agency (FEMA), OpenFEMA Disaster Declarations Summaries v2*

Cite as: *This product uses the Federal Emergency Management Agency's OpenFEMA API, but is not endorsed by FEMA. The Federal Government or FEMA cannot vouch for the data or analyses derived from these data after the data have been retrieved from the Agency's website(s). https://www.fema.gov/openfema-data-page/disaster-declarations-summaries-v2*

Changes from the source: snake_case column names, and two derived columns in the declarations table, `county_geoid` and `area_scope`. The county rollup and the crosswalk are new files that this catalog derives. Columns marked *Derived.* are computed by this catalog. Each other value is as FEMA published it.
The producer does not endorse this mirror.
