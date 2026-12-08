# MSHA mines

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/energy/msha_mines/collection.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)

Coal and metal/non-metal mines from the Mines data set on the
[open-data page](https://arlweb.msha.gov/OpenGovernmentData/OGIMSHA.asp)
of the US Mine Safety and Health Administration
([MSHA](https://www.msha.gov/)). That page states: "The Mine dataset lists
all Coal and Metal/Non-Metal mines under MSHA's jurisdiction since
1/1/1970." This release holds **92,144 mines** as points with
status, commodity, operator, type (Surface, Underground, Facility)
and coordinates where MSHA reports a usable one. Two related tables join
on `mine_id`: `employment_production` and `safety`. Read the
[AGENTS.md](AGENTS.md) guide for join keys, the coordinate checks this
catalog applies, and tested queries.
<!-- claim-check: msha-row-count
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/msha_mines/msha_mines.parquet') HAVING n != 92144;
-->

## What a row is

One row per mine. The status is MSHA's own `current_mine_status` column:

| Status | Mines |
|---|---:|
| Abandoned | 69,684 |
| Abandoned and Sealed | 8,833 |
| Active | 6,681 |
| Intermittent | 5,387 |
| Temporarily Idled | 978 |
| NonProducing | 363 |
| New Mine | 218 |

Active mines by `commodity_group`, which this catalog derives:

| Commodity | Active mines |
|---|---:|
| stone_sand_gravel | 5,288 |
| nonmetal | 634 |
| coal | 579 |
| metal | 171 |
| NULL | 9 |

## Related tables

`employment_production` has one row per mine found in
MinesProdQuarterly.txt or MinesProdYearly.txt. It holds figures for
2026 Q3, the latest quarter in the quarterly file,
and for 2025. It is not a time series, and a
`latest_quarter_*` value is NULL where the mine has no row for that
quarter.
<!-- claim-check: msha-latest-quarter-null-count
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/msha_mines/msha_mines_employment_production.parquet') WHERE latest_quarter_avg_employees IS NULL HAVING n != 23891;
-->

| Column | Type | Description |
|---|---|---|
| `mine_id` | string | MSHA's 7-character mine identifier. Unique in this table. Joins to the mine points and to the safety table. |
| `latest_quarter_avg_employees` | float64 | Average employee count summed across subunits for 2026 Q3, the latest quarter in the whole of MinesProdQuarterly.txt. It is not the mine's own latest report. NULL where the mine has no row for that quarter (23,891 of 36,165 rows). |
| `latest_quarter_hours_worked` | float64 | Hours worked summed across subunits for 2026 Q3. NULL on the same rows as latest_quarter_avg_employees. |
| `latest_quarter_coal_tons` | float64 | Coal tons summed across subunits for 2026 Q3. NULL on the same rows as latest_quarter_avg_employees. |
| `latest_year_coal_tons` | float64 | Coal tons summed across subunits for 2025, the calendar year before the latest year in MinesProdYearly.txt. NULL where the mine has no row with a coal value for that year. 12,618 rows hold a value, and 12,145 of those values are 0. |

`safety` has one row per mine found in MinesProdQuarterly.txt,
Accidents.txt or Violations.txt. 5,097 of
its 36,770 rows have no accident and no violation.

| Column | Type | Description |
|---|---|---|
| `mine_id` | string | MSHA's 7-character mine identifier. Unique in this table. Joins to the mine points and to the employment_production table. |
| `hours_worked_trailing` | float64 | Hours worked summed over the calendar years 2024 to 2026 in MinesProdQuarterly.txt, through 2026 Q3. The denominator of both rate columns. 0 on 22,057 of 36,770 rows and NULL on 605, where the mine is not in the quarterly file. |
| `accidents_total` | int64 | Count of rows in Accidents.txt for the mine (2000 to 2026). |
| `fatalities_total` | int64 | Count of Accidents.txt rows with DEGREE_INJURY_CD = '01'. |
| `injuries_total` | int64 | Sum of NO_INJURIES across the mine's Accidents.txt rows. |
| `accidents_trailing` | int64 | Count of Accidents.txt rows with CAL_YR from 2024 on. |
| `injuries_trailing` | int64 | Sum of NO_INJURIES across Accidents.txt rows with CAL_YR from 2024 on. |
| `violations_total` | int64 | Count of rows in Violations.txt for the mine (1994 to 2026). |
| `violations_sig_sub_total` | int64 | Count of Violations.txt rows with SIG_SUB = 'Y'. |
| `violations_trailing` | int64 | Count of Violations.txt rows with CAL_YR from 2024 on. |
| `violation_rate_per_200k_hours` | float64 | violations_trailing * 200,000 / hours_worked_trailing. NULL where hours_worked_trailing is 0 or NULL (22,662 of 36,770 rows). The 200,000-hour base is the one 30 CFR 50.1 sets for MSHA injury incidence rates (https://www.ecfr.gov/current/title-30/section-50.1). |
| `injury_rate_per_200k_hours` | float64 | injuries_trailing * 200,000 / hours_worked_trailing. NULL on the same rows as violation_rate_per_200k_hours. |

## Coverage

46,109 mine(s) in this release have no usable point geometry: no
coordinate on file, an impossible coordinate, or a coordinate that this
catalog's state cross-check rejects (see AGENTS.md). They stay in the
GeoParquet with NULL geometry and are absent from the PMTiles. The spatial
extent measured from the data is
[-166.5614, 17.7147, -64.7836, 71.2906] (lon/lat).
<!-- claim-check: msha-no-geom-count
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/msha_mines/msha_mines.parquet') WHERE geometry IS NULL HAVING n != 46109;
-->
<!-- claim-check: msha-no-impossible-coordinate
SELECT mine_id, ST_X(geometry) AS lon, ST_Y(geometry) AS lat FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/msha_mines/msha_mines.parquet') WHERE geometry IS NOT NULL AND (ST_X(geometry) < -180 OR ST_X(geometry) > 180 OR ST_Y(geometry) < -90 OR ST_Y(geometry) > 90) LIMIT 10;
-->

## Quick Start

```sql
INSTALL spatial; LOAD spatial;
SELECT mine_id, current_mine_name, current_mine_status, commodity_group, state
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/msha_mines/msha_mines.parquet')
LIMIT 10;
```

## Active mines by commodity and state

```sql
SELECT state, commodity_group, count(*) AS mines
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/msha_mines/msha_mines.parquet')
WHERE current_mine_status = 'Active'
GROUP BY state, commodity_group
ORDER BY mines DESC
LIMIT 10;
```

## Suggested uses

- The CDC/NIOSH Mining Program's own [Mining Data and Statistics](https://www.cdc.gov/niosh/mining/data-stats/index.html) page states: "The information presented here is generated using employment, accident, and injury data collected by the Mine Safety and Health Administration (MSHA) under CFR 30 Part 50, among other sources, and prepared by the NIOSH Mining Program following a standard statistical methodology".

Beyond those attested uses: mapping active mines by commodity near a
county; ranking mines by the safety table's violation or injury rate;
joining `county_geoid` to another county-GEOID-keyed collection in this
catalog, for example `economy/qcew_county`.

## Limitations

This catalog sets a coordinate to NULL where it fails a check (see
AGENTS.md for the counts), so a mine with NULL geometry is in the table
but not on the map. `fips_cnty_cd` and `fips_cnty_nm` are MSHA's own
county code and name: use `county_geoid`, which comes from a spatial
join, for a Census join. The `latest_quarter_*` columns hold one
quarter, 2026 Q3, and are NULL for a mine with no
row in it. This catalog does not verify the employment, production,
accident and violation figures that operators report to MSHA.

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`msha_mines.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/energy/msha_mines/msha_mines.parquet) | 6.7 MB |
| PMTiles | [`msha_mines.pmtiles`](https://data.source.coop/portolan-mirrors/us-federal-data/energy/msha_mines/msha_mines.pmtiles) | 16.6 MB |
| Parquet | [`msha_mines_employment_production.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/energy/msha_mines/msha_mines_employment_production.parquet) | 0.3 MB |
| Parquet | [`msha_mines_safety.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/energy/msha_mines/msha_mines_safety.parquet) | 0.7 MB |

Row count: 92,144 (`table:row_count` in
[collection.json](collection.json)).

## Schema

| Column | Type | Description |
|---|---|---|
| `mine_id` | string | Identification number assigned to the mine by MSHA. It is a unique primary key to join to the Inspections, Mine Address, Accidents, Annual Employ/Prod and Qrtly Employ/Prod tables. Zero-padded to 7 characters (measured 0 row(s) needed it this release). |
| `current_mine_name` | string | Name of the mine as designated on the Legal ID Form (LID) or Mine Information Form (MIF). |
| `coal_metal_ind` | string | Identifies if the mine is a Coal or Metal/Non-Metal mine. |
| `current_mine_type` | string | From the Legal ID (LID) form. The types are Facility, Surface or Underground. |
| `current_mine_status` | string | Current status of the mine. Values are Abandoned, Abandoned and Sealed, Active, Intermittent, New Mine, NonProducing and Temporarily Idled. |
| `current_status_dt` | date | Date the mine obtained the current status from the Mine Information Form (MIF). |
| `current_controller_id` | string | Identification number assigned by MSHA Assessments Center for a Legal Entity acting as a controller of an operator. May contain null values if this record has a mine status of New Mine. If it is a New Mine, this information will be entered into the system at a future date. |
| `current_controller_name` | string | Either the business name or a person's name for the Legal Entity. May contain null values if this record has a mine status of New Mine. If it is a New Mine, this information will be entered into the system at a future date. |
| `current_operator_id` | string | Identification number assigned by MSHA Assessments Center for a Legal Entity acting as an operator at a mine. May contain null values if this record has a status of New Mine. If it is a New Mine, this information will be entered into the system at a future date. |
| `current_operator_name` | string | The latest operator name as updated by a LID (legal entity id form) or MIF (mine information form). If the last action is a LID, it will be updated if Assessments updates the name when it is approved. A new MIF will subsequently overwrite the mines operator name. May contain null values if this record has a status of New Mine. If it is a New Mine, this information will be entered into the system at a future date. |
| `state` | string | State in which the mine is located. Standard state abbreviation code. |
| `bom_state_cd` | string | Bureau of Mines (BOM) assigned state codes. |
| `fips_cnty_cd` | string | Federal Information Processing Standard county code. This is MSHA's county code. For a Census join use county_geoid, which comes from a spatial join. The last three digits of county_geoid equal this code on 40,006 of the 46,035 rows that hold both. |
| `fips_cnty_nm` | string | Federal Information Processing Standards (FIPS) county code name. This is MSHA's county name text. For a Census join use county_geoid, which comes from a spatial join. |
| `cong_dist_cd` | int64 | The Congressional District of the state in which the mine is located. Congressional District numbers are only unique within states, so State Code and Congressional District Code should be reported together. May contain null values. |
| `company_type` | string | Unique description for each legal entity type. Values are Corporation, Limited Liability Corporation, Other, Partnership and Sole Proprietor. May contain null values. |
| `current_controller_begin_dt` | date | Start date of the operating period at the mine. May contain null values until the controller if a controller id has not yet been submitted. |
| `district` | string | The first three characters of the Coal districts and the first two characters of the Metal districts. |
| `office_cd` | string | MSHA code that identifies the office to which the mine is assigned. This is entered on the Mine Information Form (MIF). |
| `office_name` | string | The name of the office to which the mine is assigned. |
| `primary_sic_cd` | string | This is a code derived from the SIC codes to use as a primary key for the primary commodity extracted at a mine. If it is blank, a Mine Information Form (MIF) is required from the inspector to know the true SIC code. May contain null values. |
| `primary_sic` | string | Description of the Standard Industrial Classification Code (SIC) code for the primary commodity at a mine. May contain null values. |
| `primary_sic_cd_1` | string | Standard Industrial Classification Code that identifies the primary product of the mill or mine. May contain null values. |
| `primary_sic_cd_sfx` | string | Suffix to the Standard Industrial Classification Code (SIC) that defines the primary commodity of the mill or mine. May contain null values. |
| `secondary_sic_cd` | string | This is a code derived from the Standard Industrial Classification Code (SIC) codes to use as a primary key for the secondary commodity extracted at a mine. May contain null values. |
| `secondary_sic` | string | Description of the Standard Industrial Classification Code (SIC) code for the secondary commodity at a mine. May contain null values. |
| `secondary_sic_cd_1` | string | Standard Industrial Classification Code (SIC) that identifies the secondary product of the mill or mine. May contain null values. |
| `secondary_sic_cd_sfx` | string | Suffix to the Standard Industrial Classification Code (SIC) that defines the secondary commodity of the mill or mine. May contain null values. |
| `primary_canvass_cd` | string | Canvass code associated with the primary commodity code. This code is also known as an industry group code. Values are 1, 2, 5, 6, 7, 8. |
| `primary_canvass` | string | Unique code abbreviation for the primary industry group code for a mine. (1) Coal(Anthracite) SIC 123100; (2) Coal(Bituminous); (5) M/NM (Sand and Gravel); (6) M/NM (Stone); (7) NonMetal; (8) Metal. May contain null values. |
| `secondary_canvass_cd` | string | Canvass code associated with the secondary commodity code. This code is also known as an industry group code. Values are 1, 2, 5, 6, 7, 8. |
| `secondary_canvass` | string | Unique code abbreviation for the secondary industry group code for a mine. (1) Coal(Anthracite) SIC 123100; (2) Coal(Bituminous); (5) M/NM (Sand and Gravel); (6) M/NM (Stone); (7) NonMetal; (8) Metal. May contain null values. May contain null values. |
| `current_103i` | string | This is the description of the Mine 103I Classification Code: Hazard, Ignition or Explosion, Inspection Once Every 10-days, Inspect Once Every 15-days, Inspect Once Every 5-days, Never Had 103I Status, Removed From 103I Status. May contain null values. |
| `current_103i_dt` | date | The date the mine entered the current 103I status. May contain null values. |
| `portable_operation` | string | Indicates whether this is a portable mine or not ('Y' or 'N'). |
| `portable_fips_st_cd` | string | The Federal Information Processing Standards (FIPS) state code if it is a portable mine. May contain null values. |
| `days_per_week` | int64 | Number of days per week that the mine is operational. Entered on the Mine Information Form (MIF). |
| `hours_per_shift` | int64 | Number of hours per shift at the mine. Entered on the Mine Information Form (MIF). May contain null values. |
| `prod_shifts_per_day` | int64 | Number of production shifts per 24-hour day. Entered on the Mine Information Form (MIF). May contain null values. |
| `maint_shifts_per_day` | int64 | Number of maintenance-only shifts per 24-hour day. Entered on the Mine Information Form (MIF). May contain null values. |
| `no_employees` | int64 | Number of workers employed at the mine. Entered on the Mine Information Form (MIF). May contain null values. |
| `part48_training` | string | Indicates whether MSHA is restricted from enforcing Part 48 training requirements ('Y' or 'N'). |
| `avg_mine_height` | int64 | Average mining height in inches. Coal mines only. May contain null values for Coal and Metal/Non-Metal mines. |
| `mine_gas_category_cd` | string | This categorization is used by underground Metal/Non-Metal mines and the surface mills of Subcategory I-C mines (gilsonite) mines. The purpose is to protect persons against the hazards of methane and dusts containing volatile matter. May contain null values if this does not apply. This catalog carries MSHA's codes with no decode. Values in this release: IC (4), IIA (2), IIB (2), III (6), IV (3), VA (1), VB (4), VI (320). NULL on 91,802 rows. 30 CFR 57.22003 (https://www.ecfr.gov/current/title-30/section-57.22003) defines the categories and subcategories. |
| `methane_liberation` | int64 | Methane Liberation on Section (cubic feet each 24 hrs). May contain null values if this does not apply at the mine. |
| `no_producing_pits` | int64 | Number of pits that are actively producing materials at the mine location (Coal only). May contain null values for both Coal and Metal/Non-Metal mines. |
| `no_nonproducing_pits` | int64 | Number of pits that are not producing materials at the mine location (Coal only). May contain null values if this does not apply at the mine. |
| `no_tailing_ponds` | int64 | Number of tailing ponds (Metal/Non-Metal mines only). May contain null values if this does not apply at the mine. |
| `pillar_recovery_used` | string | Indicator denoting whether or not a mine uses pillar recovery mining techniques (MNM only) - ('Y' or 'N'). |
| `highwall_miner_used` | string | Indicator denoting whether or not a mine uses a highwall miner (surface coal only) ('Y' or 'N'). |
| `multiple_pits` | string | Indicates whether there are multiple pits at the mine location ('Y' or 'N)'. |
| `miners_rep_ind` | string | Indicates where there is a miners' representative at the location ('Y' or 'N'). |
| `safety_committee_ind` | string | Values are 'Y' or 'N'. |
| `miles_from_office` | int64 | Driving distance to the mine/mill from the office responsible for conducting inspection. Can contain zeroes. |
| `directions_to_mine` | string | Free-form description of directions on how to get to the mine. It is input on the Legal Id Form (LID) and Mine Information Form (MIF). May contain null values. |
| `nearest_town` | string | Nearest town or city. Entered on Mine Information Form (MIF). May contain null values. |
| `commodity_group` | string | Derived. coal / metal / nonmetal / stone_sand_gravel, from MSHA's own primary_canvass industry-group text. |
| `latest_quarter_avg_employees` | float64 | Derived. Average employee count summed across subunits for 2026 Q3, the latest quarter in the whole of MinesProdQuarterly.txt. It is not the mine's own latest report. NULL where the mine has no row for that quarter: 12,274 of 92,144 rows hold a value. Copied from the employment_production table. |
| `latest_year_coal_tons` | float64 | Derived. Coal tons summed across subunits for 2025, the calendar year before the latest year in MinesProdYearly.txt. NULL where the mine has no row with a coal value for that year: 12,618 of 92,144 rows hold a value, and many of the values are 0 (see AGENTS.md). Copied from the employment_production table. |
| `violation_rate_per_200k_hours` | float64 | Derived. Violations per 200,000 hours worked over the calendar years 2024 to 2026, copied from the safety table. NULL where the hours worked in those years are 0 or absent: 14,108 of 92,144 rows hold a value. The 200,000-hour base is the one 30 CFR 50.1 sets for MSHA injury incidence rates (https://www.ecfr.gov/current/title-30/section-50.1). |
| `county_geoid` | string | Derived. US Census county GEOID from a point-in-polygon spatial join against TIGER/Line county polygons (tools/lib/tiger_join.spatial_join; vintage 2026). 47,109/92,144 point(s) matched by the join itself; this catalog's state-plausibility check (see AGENTS.md) then nulls a further mismatch or out-of-polygon match, leaving 46,035/92,144 point(s) with a populated county_geoid in this file. NULL where `geometry` is NULL. |
| `state_geoid` | string | Derived. US Census state GEOID, the first two characters of county_geoid. NULL where `geometry` is NULL. |
| `geometry` | geometry | Derived. Point (WKB, OGC:CRS84) built from the source's own latitude/longitude. NULL for a mine with no coordinate on file (44,255 this release), an impossible coordinate (63), or a coordinate this catalog's state cross-check found implausible (1,791 land in a different state than MSHA reports or outside every US state polygon). Excluded from the PMTiles in every case. |
| `bbox` | struct | Derived. GeoParquet 1.1 bounding-box covering column (xmin, ymin, xmax, ymax); for a point it repeats the coordinates. |

Generated from `table:columns` in [collection.json](collection.json); see
the [agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Status (default) | Every mine with a point, categorical by MSHA's current mine status. |
| Commodity (active) | Active mines only, categorical by commodity group (coal, metal, nonmetal, stone/sand/gravel), derived from MSHA's own PRIMARY_CANVASS industry-group text. |
| Employment | Mines with a reported 2026 Q3 employee count, circle radius scaled to that count. |
| Coal production | Mines with a 2025 coal production value, circle radius scaled to the tons produced that year. |
| Safety (violation rate) | Mines with a computable rate: violations per 200,000 hours worked over the calendar years 2024 to 2026, sequential ramp from measured quantile breaks. |

## Source and license

Producer: [US Mine Safety and Health Administration](https://www.msha.gov/).
Original source: [MSHA Mine Data Retrieval System (Open Government Data)](https://arlweb.msha.gov/OpenGovernmentData/OGIMSHA.asp).
- [Mines data set column definitions](https://arlweb.msha.gov/OpenGovernmentData/DataSets/Mines_Definition_File.txt)
- [Mines data set (pipe-delimited text, zipped)](https://arlweb.msha.gov/OpenGovernmentData/DataSets/Mines.zip)
- [Employment/production data set, quarterly](https://arlweb.msha.gov/OpenGovernmentData/DataSets/MinesProdQuarterly.zip)
- [Employment/production data set, yearly](https://arlweb.msha.gov/OpenGovernmentData/DataSets/MinesProdYearly.zip)
- [Accident Injuries data set](https://arlweb.msha.gov/OpenGovernmentData/DataSets/Accidents.zip)
- [Violations data set](https://arlweb.msha.gov/OpenGovernmentData/DataSets/Violations.zip)

License: [Public domain (US government work)](https://www.law.cornell.edu/uscode/text/17/105). The OGIMSHA.asp open-data page states no copyright and no terms of use. MSHA is a US federal agency, and [17 U.S.C. 105](https://www.law.cornell.edu/uscode/text/17/105) states "Copyright protection under this title is not available for any work of the United States Government". The STAC `license` is `other` with this link.

Attribution: *US Mine Safety and Health Administration, Mine Data Retrieval System*

Cite as: *US Mine Safety and Health Administration, Mine Data Retrieval System. https://arlweb.msha.gov/OpenGovernmentData/OGIMSHA.asp*

Changes from the source: Mines.txt, MinesProdQuarterly.txt, MinesProdYearly.txt, Accidents.txt and Violations.txt are decoded from Windows-1252 and re-parsed (MSHA's own quote-only-if-non-empty, no-escaping pipe format is not valid CSV); snake_case column names; point geometry built from the source's own latitude/longitude, which are checked for an impossible value, a missing sign, and a mismatch against MSHA's own reported state (see AGENTS.md for the measured counts), with a bad coordinate's geometry set NULL rather than mapped; `county_geoid`/`state_geoid` are derived via a spatial join to US Census TIGER counties, never MSHA's own `fips_cnty_cd`/`fips_cnty_nm` text; `commodity_group` is derived from `primary_canvass`; employment, production, accident and violation figures are rolled up per mine into two related tables. Columns marked *Derived.* are computed by this catalog; every other value is as MSHA published it.
The producer does not endorse this mirror.
