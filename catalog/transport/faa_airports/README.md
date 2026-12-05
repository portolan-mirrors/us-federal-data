# FAA airports

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/collection.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)

US airports with FAA Calendar Year 2025 passenger boarding
(enplanement) and all-cargo landed-weight statistics, from the
[Passenger Boarding and All-Cargo Data program](https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats/passenger), joined to
[BTS National Transportation Atlas Database (NTAD) Aviation Facilities]
(https://geodata.bts.gov/datasets/usdot::aviation-facilities) locations
on the FAA Location Identifier: **1,677 airports**, **155**
with all-cargo statistics. FAA's own page states this data "supports the
FAA's airport categories for use in apportionment formula calculations
under the [Airport Improvement Program (AIP)](https://www.faa.gov/airports/aip)
and Infrastructure Investment and Jobs Act programs." Read the
[AGENTS.md](AGENTS.md) guide for the `locid` join key, the statutory hub
classification definitions, and tested queries.

## What a row is

One row per airport with FAA statistics this year, by hub class:

| Hub class | Airports |
|---|---:|
| L | 30 |
| M | 35 |
| N | 258 |
| S | 79 |
| non-primary | 1,275 |

`hub_class` applies only to Primary commercial-service airports (more
than 10,000 annual enplanements); every other airport -- Commercial
Service (non-primary), Reliever and General Aviation -- carries NULL
here, never a made-up category. **1** airport(s) have
all-cargo statistics but no current-year enplanement row: their
`enplanements` is NULL, not 0, per issue #97's own documented quirk.
<!-- claim-check: faa-no-enplanement-count
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/faa_airports.parquet') WHERE enplanements IS NULL HAVING n != 1;
-->

## Coverage

**0** airport(s) in this release have no matching BTS NTAD
location (kept in the GeoParquet with NULL geometry, excluded from the
PMTiles). The spatial extent measured from the data is
[-176.6425, -14.3317, 166.6367, 71.2849] (lon/lat),
reaching past the continental bbox into Alaska, Hawaii, Puerto Rico and
other US territories.
<!-- claim-check: faa-no-coords-count
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/faa_airports.parquet') WHERE geometry IS NULL HAVING n != 0;
-->

## Quick Start

```sql
INSTALL spatial; LOAD spatial;
SELECT locid, airport_name, state, hub_class, enplanements, cargo_landed_weight_lbs
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/faa_airports.parquet')
ORDER BY enplanements DESC NULLS LAST
LIMIT 10;
```

## By-airport-by-year history

```sql
SELECT year, count(*) AS airports, sum(enplanements) AS total_enplanements
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/faa_airports_by_year.parquet')
GROUP BY year
ORDER BY year;
```

`faa_airports_by_year.parquet` schema:

| Column | Type | Description |
|---|---|---|
| `locid` | string | FAA Location Identifier; join key back to the point data asset. |
| `year` | int32 | Calendar year. |
| `region_code` | string | FAA Regional Office code for that year's row. |
| `state` | string | Two-letter state or territory postal code for that year's row. |
| `city` | string | City for that year's row. |
| `airport_name` | string | Airport name for that year's row. |
| `service_level` | string | FAA airport category for that year (P/CS/R/GA). |
| `hub_class` | string | Hub classification for that year (L/M/S/N), NULL for non-primary. |
| `enplanements` | int64 | Revenue passenger boardings that year. NULL, never 0, when the airport has no row in that year's all-enplanements table. |
| `cargo_landed_weight_lbs` | int64 | All-cargo landed weight in pounds that year. NULL, never 0, when the airport has no row in that year's all-cargo table; a real measured zero is kept as 0. |

## Suggested uses

- FAA's own program page states this database "supports the FAA's airport categories for use in apportionment formula calculations under the [Airport Improvement Program (AIP)](https://www.faa.gov/airports/aip) and Infrastructure Investment and Jobs Act programs" -- the same hub classification and enplanement figures mirrored here determine each airport's federal entitlement funding, published annually as the [AIP Primary Entitlements apportionment tables](https://www.faa.gov/airports/aip/grantapportion_data/). FAA's own page states the lag as two fiscal years, not one (CY2025 data -> FY2027 category and funds, per its own words quoted in AGENTS.md).
- "Busiest airports" rankings in aviation trade and general press (for example industry coverage of Hartsfield-Jackson Atlanta's long run as the US's top airport by enplanements) are built from this same FAA series, not a private survey.

Beyond those attested uses: ranking airports by enplanements or cargo
landed weight; tracking an airport's growth or decline against the prior
year or against any earlier year in the `faa_airports_by_year` table;
separating passenger-dominant from freight-dominant airports; joining to
[qcew_county](../../economy/qcew_county/README.md) on `county_geoid` for
local employment context around an airport.

## Limitations

Enplanements count **boarding passengers only**, not the sum of boarding
and deplaning passengers reported elsewhere. Cargo figures are all-cargo
**aircraft landed weight in pounds**, not cargo tonnage, and do not
include belly cargo carried on passenger flights. Hub class applies only
to Primary airports; every other service level carries no hub
classification at all (NULL, not "none" as a category). `county_name` is
NTAD's own name, not a FIPS code -- use `county_geoid` from this
collection's own TIGER spatial join instead. See
[AGENTS.md](AGENTS.md) for the full set of quirks.

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`faa_airports.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/faa_airports.parquet) | 0.2 MB |
| PMTiles | [`faa_airports.pmtiles`](https://data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/faa_airports.pmtiles) | 0.5 MB |
| Parquet | [`faa_airports_by_year.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/faa_airports_by_year.parquet) | 0.1 MB |

Row count: 1,677 (`table:row_count` in
[collection.json](collection.json)).

## Schema

| Column | Type | Description |
|---|---|---|
| `locid` | string | FAA Location Identifier. Stable key; the join column used by both source workbooks and by the BTS NTAD Aviation Facilities location service (`ARPT_ID` there). |
| `icao_id` | string | ICAO airport code, from NTAD. NULL where NTAD carries none. |
| `airport_name` | string | Airport name, from the FAA statistics workbook (mixed case). NTAD's own ARPT_NAME is all-caps and is not kept separately. |
| `city` | string | City, from the FAA statistics workbook. |
| `state` | string | Two-letter state or territory postal code. |
| `county_name` | string | County name as NTAD reports it, not a FIPS code. Use `county_geoid` for a join to Census geography. |
| `region_code` | string | FAA Regional Office code (for example SO, WP, EA). |
| `service_level` | string | FAA airport category: P (Primary), CS (Commercial Service, non-primary), R (Reliever) or GA (General Aviation). See AGENTS.md for the statutory definitions. |
| `hub_class` | string | Hub classification for Primary airports only: L (Large), M (Medium), S (Small), N (Nonhub). Derived: the source tables mark a non-primary airport's hub cell with two different sentinels (`None` or `-`); both become a real NULL here, never a fifth category. |
| `enplanements` | int64 | Revenue passenger boardings for the stats year named in this collection's `faa_airports:stats_year` field. NULL for a cargo-only airport with no current-year enplanement row (1 in this release) -- never 0. |
| `enplanements_prior_year` | int64 | Enplanements for the year before `faa_airports:stats_year`, from that year's own by-year row. |
| `enplanements_pct_change` | float64 | Derived: (enplanements - enplanements_prior_year) / enplanements_prior_year, computed by this catalog rather than trusted from the source's own `% Change` column, which mixes numeric values with the literal string 'N/A'. NULL when either year's value is NULL or the prior year is 0. This is a fraction (0.05 for 5% growth), not a multiplied-by-100 percent value, despite the `_pct_change` name -- unlike education/ipeds_institutions's similarly named `enrollment_12mo_change_5yr_pct`, which is x100. |
| `cargo_landed_weight_lbs` | int64 | All-cargo aircraft landed weight in pounds for the stats year. NULL for an airport with no all-cargo statistics row at all (most airports); a real measured zero (an airport that reported cargo operations in a prior year but none this year) is kept as 0, not NULL. |
| `cargo_landed_weight_prior_lbs` | int64 | Landed weight for the prior year. |
| `cargo_pct_change` | float64 | Derived, same method as enplanements_pct_change, for landed weight. Also a fraction, not a multiplied-by-100 percent value. |
| `is_cargo_airport` | bool | Derived: true when this airport has a current-year row in the all-cargo table. |
| `site_type_code` | string | NTAD facility type (A=Airport, H=Heliport, S=Seaplane base, G=Gliderport). |
| `ownership_type_code` | string | NTAD ownership code (for example PU=Public, PR=Private). |
| `facility_use_code` | string | NTAD facility-use code (PU=Public use, PR=Private use). |
| `elevation_ft` | float64 | Field elevation in feet, from NTAD. |
| `far_139_type_code` | string | 14 CFR Part 139 airport certification class, where applicable (commercial-service airports with scheduled or unscheduled large-aircraft service). |
| `far_139_carrier_ser_code` | string | Part 139 certificate service code, from NTAD. |
| `activation_date` | string | Airport activation date (YYYY/MM), from NTAD. |
| `arpt_status` | string | NTAD operational status code (O=Open, etc.). |
| `nasr_eff_date` | string | The NASR 28-day cycle date this airport's NTAD record was last effective as of, from NTAD's own EFF_DATE. |
| `county_geoid` | string | Derived. Census county GEOID from a point-in-polygon spatial join to US Census TIGER/Line counties (`tools/lib/tiger_join.spatial_join`), not from NTAD's own county name. NULL where the point has no NTAD location or falls outside every TIGER county (open water, a territory TIGER does not cover at the pinned vintage). |
| `state_geoid` | string | Derived. The first two characters of county_geoid. |
| `geometry` | geometry | Derived. Point (WKB, OGC:CRS84) from NTAD's own LAT_DECIMAL/LONG_DECIMAL. NULL for an airport with no NTAD match (0 in this release), excluded from the PMTiles. |
| `bbox` | struct | Derived. GeoParquet 1.1 bounding-box covering column (xmin, ymin, xmax, ymax); for a point it repeats the coordinates. |

Generated from `table:columns` in [collection.json](collection.json); see
the [agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Passengers (default) | Circles sized by CY enplanements, colored by hub class (large/medium/small/nonhub); non-primary airports in grey. |
| Cargo | Only airports with all-cargo statistics, circles sized by landed weight in pounds. The largest circles are Anchorage, Louisville/Muhammad Ali International and Memphis, measured in this release's own top 3. |
| Growth vs prior year | Zero-anchored diverging ramp of the enplanement percent change versus the prior calendar year; red for decline, blue for growth, break exactly at 0 percent change. |
| Passenger vs cargo mix | Cargo airports only, colored by landed weight per enplanement -- a rough freight-intensity measure that separates passenger-dominant airports from freight-dominant ones. |
| Small and nonhub airports | Highlights small-hub and nonhub primary airports plus non-primary commercial service airports; large and medium hubs fade to a muted grey. |

## Source and license

Producer: [Federal Aviation Administration](https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats/passenger), [Bureau of Transportation Statistics](https://geodata.bts.gov/datasets/usdot::aviation-facilities).
Original source: [FAA Passenger Boarding (Enplanement) and All-Cargo Data for U.S. Airports](https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats/passenger).
- [FAA Airport Categories (statutory hub classification definitions, 49 U.S.C. §47102)](https://www.faa.gov/airports/planning_capacity/categories)
- [Collection and Use of Passenger and All-Cargo Data](https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats/passenger/collection)
- [FAA 28-Day NASR Subscription](https://www.faa.gov/air_traffic/flight_info/aeronav/aero_data/NASR_Subscription/)
- [BTS NTAD Aviation Facilities (location source)](https://geodata.bts.gov/datasets/usdot::aviation-facilities)

License: [Public domain (US government work)](https://www.law.cornell.edu/uscode/text/17/105). 17 U.S.C. 105 states "Copyright protection under this title is not available for any work of the United States Government." FAA's own site carries no separate reuse statement for this data beyond this general rule (its `/about/foia` page, this field's prior link, returns HTTP 404; `/foia` is the live FOIA page and states nothing about copyright either). STAC has no SPDX identifier for a US-government-work dedication, so `license` is `other` with this link, the same choice this catalog's other public-domain federal sources make (for example energy/eia860m_generators, education/ipeds_institutions).

Attribution: *Federal Aviation Administration, Passenger Boarding and All-Cargo Data; BTS National Transportation Atlas Database, Aviation Facilities*

Cite as: *Federal Aviation Administration, Passenger Boarding (Enplanement) and All-Cargo Data for U.S. Airports. https://www.faa.gov/airports/planning_capacity/passenger_allcargo_stats/passenger Locations: Bureau of Transportation Statistics, National Transportation Atlas Database, Aviation Facilities. https://geodata.bts.gov/datasets/usdot::aviation-facilities*

Changes from the source: the two workbooks' service-level/hub sentinel spellings for "not applicable" (`None` in the enplanements table, `-` in the all-cargo table) are both normalized to a real NULL `hub_class`; snake_case column names; point geometry is read from BTS NTAD's own decimal latitude/longitude (the FAA workbooks themselves ship no coordinates); `county_geoid`/`state_geoid` are derived by a point-in-polygon spatial join to US Census TIGER/Line counties, not from NTAD's own county name; `enplanements_pct_change` and `cargo_pct_change` are computed by this catalog rather than trusted from the source's own `% Change` column, which mixes numeric values with the literal string `N/A`. Columns marked *Derived.* are computed by this catalog; every other value is as published.
The producer does not endorse this mirror.
