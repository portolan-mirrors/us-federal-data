# NPS park units, boundaries and visits

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/public-lands/nps_parks/collection.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)

Every National Park Service unit's legislated boundary, from the
[NPS Land Resources Division's boundary and tract data
service](https://services1.arcgis.com/fBc8EJBxQRMcHlei/arcgis/rest/services/NPS_Land_Resources_Division_Boundary_and_Tract_Data_Service/FeatureServer)
(the authoritative current ArcGIS FeatureServer for NPS unit boundaries),
paired with monthly recreation-visit counts from the [NPS Visitor Use
Statistics
program](https://www.nps.gov/subjects/socialscience/visitor-use-statistics.htm)
([IRMA Stats](https://irma.nps.gov/Stats/)), joined on the 4-letter NPS
unit code.

**437 boundary polygons** (421
`Official` / 16 `Legacy`, NPS's own Status field — see
AGENTS.md) across **429 distinct unit codes**;
**193,696 monthly visitation rows**
spanning **1979-2025** across
406 units; a **437-row
joined copy** (polygons plus 2025 recreation visits,
10-year visit change and peak month); and a
**862-row county crosswalk** (401
units x 623 counties, by real polygon
overlap with TIGER — see AGENTS.md for why this is a crosswalk and not a
`county_geoid` column). The [AGENTS.md](AGENTS.md) guide carries the join
keys, every quirk below in full and tested recipes.
<!-- claim-check: nps-feature-count
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/public-lands/nps_parks/nps_parks.parquet') HAVING n != 437;
-->

## What a row is

The boundary and joined-copy tables are keyed at the **polygon** grain,
not the unit grain: `ANIA`, `DENA`, `GAAR`, `GLBA`, `GRSA`, `KATM`, `LACL`, `WRST` each have 2 rows sharing one unit_code
(a park/preserve pair, for example `DENA` = Denali National Park +
Denali National Preserve). `unit_code` is the join key to the visits
table and the county crosswalk, many-to-one from this grain.

## Coverage gaps (measured, both kept)

- **8 unit(s) have visitation data but no
  boundary polygon** in this service: `JOFK`, `KLSE`, `MAMC`, `NAVC`, `NCPC`, `NCPE`, `OKCI`, `PRPA`. Kept in the
  visits table; absent from the boundary and joined-copy tables (there is
  no geometry to put them in).
- **31 unit(s) have a boundary polygon but no
  visitation row** in 1979-2025
  (National Monuments (11 of 31, 35%) and National Historic Sites (5 of 31, 16%) together account for the majority, measured this release -- not
  only trails and rivers): `ALKA`, `AMME`, `BICR`, `BLRV`, `BLSC`, `CAJO`, `CAMO`, `CEBE`, `CIBS`, `COGA`
  .... Kept in the boundary
  table; NULL in every visits-derived column of the joined copy.
<!-- claim-check: nps-no-boundary-units-absent
SELECT unit_code FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/public-lands/nps_parks/nps_parks.parquet') WHERE unit_code IN ('JOFK', 'KLSE', 'MAMC', 'NAVC', 'NCPC', 'NCPE', 'OKCI', 'PRPA') LIMIT 10;
-->

None of this release's reprojected rings cross +/-180 degrees longitude (checked, not assumed).

## Quick Start

```sql
-- After first publish, this URL is live. Until then it is the layout
-- this collection will publish to.
INSTALL spatial; LOAD spatial;
SELECT unit_code, unit_name, unit_type, area_km2
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/public-lands/nps_parks/nps_parks.parquet')
ORDER BY area_km2 DESC
LIMIT 10;
```

## Suggested uses

- NPS's own [visitation numbers page](https://www.nps.gov/aboutus/visitation-numbers.htm) states "The National Park Service's Social Science Program coordinates the collection of visitor use statistics for more than 400 national parks throughout the year" -- the same IRMA Stats series mirrored here, and the source of record for the agency's own visitation reporting.
- NPS's [Visitor Spending Effects reports](https://www.nps.gov/subjects/socialscience/vse.htm) (produced with the National Park Service Social Science Program) use this same recreation-visits series as the demand input to their local economic impact estimates.

Beyond those attested uses: ranking units by 2025
recreation visits per km2 (the joined copy's `visits_per_km2`); finding
which units are growing or shrinking in visitation over
10 years; grouping units by peak visitation month to
separate summer destinations from winter/shoulder-season ones; joining
the county crosswalk to county-level statistics in this catalog's
`economy/` and `health/` sub-catalogs once those land.

## Limitations

Boundaries are NPS's **legislated** extent, not a record of land
ownership: inholdings (private or other-agency land inside a unit's
boundary) and NPS interests outside it both exist and are not visible
here — see the linked tract (ownership) layer in AGENTS.md. Visit-
counting methods differ by unit type -- NPS's own [visitor statistics
FAQ](https://www.nps.gov/subjects/socialscience/statistics-faq.htm)
describes traffic, door and trail counters, hand counting, and
mathematical estimation for remote areas -- so comparing raw
recreation-visit counts across very different unit types is rough.
`visits_per_km2`, `visits_change_10yr_pct` and `peak_month` are all this
catalog's own derived metrics, not NPS-published figures. `county_geoid`
is not a column here on purpose: most units span more than one county,
so there is no single honest value to put in a per-unit row (see
AGENTS.md's crosswalk).

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`nps_parks.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/public-lands/nps_parks/nps_parks.parquet) | 33.4 MB |
| PMTiles | [`nps_parks_latest.pmtiles`](https://data.source.coop/portolan-mirrors/us-federal-data/public-lands/nps_parks/nps_parks_latest.pmtiles) | 0.7 MB |
| Parquet | [`nps_parks_visits.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/public-lands/nps_parks/nps_parks_visits.parquet) | 0.8 MB |
| GeoParquet | [`nps_parks_latest.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/public-lands/nps_parks/nps_parks_latest.parquet) | 33.4 MB |
| Parquet | [`nps_parks_county_crosswalk.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/public-lands/nps_parks/nps_parks_county_crosswalk.parquet) | 23.9 KB |

Row count: 437 (`table:row_count` in
[collection.json](collection.json)).

## Schema

| Column | Type | Description |
|---|---|---|
| `objectid` | int64 | ArcGIS feature id for this row in the source service. Not a stable long-term key across a future NPS re-publish of the service; use area_id. |
| `area_id` | int64 | NPS Land Resources Division's own stable identifier for one polygon (sub-area) in this boundary layer. Primary key for a row in this table. `unit_code` is NOT unique: 8 unit codes each cover 2 rows, one per legally distinct sub-area sharing that administrative code (see AGENTS.md). |
| `unit_code` | string | NPS's 4-letter alpha unit code. Joins to the visits table and the county crosswalk, many-to-one from this table's own grain (see AGENTS.md: 8 codes have 2 rows here). |
| `unit_name` | string | This polygon's own name (for a split unit, the sub-area's name, for example 'Denali National Preserve' distinct from 'Denali National Park'). |
| `parkname` | string | NPS's PARKNAME field, measured identical to unit_name on 436/437 rows in this release (AFBG differ); kept because the source ships both. |
| `unit_type` | string | NPS's own designation category (for example 'National Parks', 'National Monuments', 'National Historic Sites'). 22 distinct values measured in this release. |
| `state` | string | State(s)/territory postal code(s), exactly as NPS publishes it: usually one code, sometimes hyphen-joined for a multi-state unit (for example 'ID-MT-WY'), and for at least one long linear unit a free-text direction instead of a clean list (the Appalachian National Scenic Trail's own row reads 'ME TO GA'). Do not split on '-' and assume every token is a 2-letter code without checking. |
| `region` | string | NPS regional office code (for example IMR, PWR, NCR, AKR). |
| `status` | string | NPS Land Resources Division's own Status field: 'Official' or 'Legacy', measured at 421/16 across 437 rows in this release. The service's own field metadata gives no definition of the distinction; see AGENTS.md. |
| `date_edit` | string | Derived. Date this polygon was last edited in the source service (DATE_EDIT, an epoch-millisecond field there), as an ISO date. |
| `metadata_url` | string | Per-polygon FGDC metadata XML, linked from the source service's own METADATA field. Measured: this URL's host (landsnet.nps.gov) did not resolve from outside NPS's network during this collection's own research (DNS failure); kept as-published, not verified reachable. |
| `irma_reference` | string | Link to the IRMA DataStore download page for this boundary release (the same reference nearly every feature in the source service points to). |
| `area_km2` | float64 | Derived. Geodesic area in square kilometers (pyproj, WGS84 ellipsoid), computed from this row's own geometry — not an NPS-supplied acreage figure, and not a planar/projected approximation (this collection's polygons span Guam to Puerto Rico, too wide a longitude range for one low-distortion projected CRS). |
| `area_acres` | float64 | Derived. area_km2 * 247.10538. |
| `geometry` | geometry | Derived. Polygon/multipolygon (WKB, OGC:CRS84), reprojected from the source service's own custom CRS (Esri wkid 104145) at fetch time. Checked for an antimeridian-crossing ring after reprojection (none found in this release; see AGENTS.md). |
| `bbox` | struct | Derived. GeoParquet 1.1 bounding-box covering column. |

Generated from `table:columns` in [collection.json](collection.json); see
the [agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Unit type (default) | Categorical by NPS's own unit-type designation (national park, monument, historic site and more; 22 measured in this release), green/teal/olive hues. |
| Recreation visits per km2 | 2025 recreation visits divided by boundary area, sequential green, 6 buckets at measured quantile breaks; grey where a unit has no visitation data for 2025. |
| 10-year visit change | Percent change in recreation visits, 2015-2025, diverging brown (shrinking) to green (growing), zero-anchored: every brown shade lost visits, every green shade held steady or grew; grey where either year has no data or the baseline year is 0. |
| Peak visitation month | Categorical: the calendar month with the most recreation visits over the trailing 10 years, one color per month, cycling through the same green family. Grey (34 units, measured) where a unit has NO visitation row at all in that window, not a reported zero: 31 never have a visitation row in this release, and 3 (for example BRCR, NACA, TUPE) have historical rows that stopped before the window. |
| Unit area (log scale) | Sequential green, 6 buckets at measured quantile breaks of log10(area_km2) — a linear scale would show almost every unit as the smallest bucket next to Wrangell-St Elias. The PMTiles carry a tiling-only `area_km2_log10` property (log10 of the GeoParquet's own area_km2, not a separately published column) for this one style's paint expression. |

## Source and license

Producer: [National Park Service](https://www.nps.gov/).
Original source: [NPS Land Resources Division boundaries and NPS Visitor Use Statistics](https://irma.nps.gov/Stats/).
- [NPS Land Resources Division Boundary and Tract Data Service, boundary layer (ArcGIS FeatureServer)](https://services1.arcgis.com/fBc8EJBxQRMcHlei/arcgis/rest/services/NPS_Land_Resources_Division_Boundary_and_Tract_Data_Service/FeatureServer/2)
- [NPS Land Resources Division Boundary and Tract Data Service, tract (ownership) layer](https://services1.arcgis.com/fBc8EJBxQRMcHlei/arcgis/rest/services/NPS_Land_Resources_Division_Boundary_and_Tract_Data_Service/FeatureServer/1)
- [NPS IRMA Stats REST service, operations list](https://irmaservices.nps.gov/v3/rest/stats/help)

License: [Public domain (US government work)](https://www.nps.gov/aboutus/disclaimer.htm). NPS's own disclaimer page states material the agency produces is "a work prepared by an officer or employee of the U.S. Government as part of that person's official duties" under 17 U.S.C. §§ 101, 105, and is "generally considered in the public domain." STAC has no SPDX identifier for a US-government-work dedication, so `license` is `other` with this link, the same choice this catalog's other federal sources make.

Attribution: *National Park Service, Land Resources Division (unit boundaries) and NPS Stats / IRMA (visitor use statistics)*

Cite as: *National Park Service. NPS Land Resources Division Boundary and Tract Data Service (boundaries); National Park Service Visitor Use Statistics, IRMA Stats (visitation). https://irma.nps.gov/Stats/*

Changes from the source: the ArcGIS service's custom CRS (wkid 104145) is reprojected to OGC:CRS84 on fetch (`outSR=4326`); ArcGIS housekeeping fields with no populated value in this service (CreationDate, Creator, EditDate, Editor, GlobalID) are dropped; `area_km2`/`area_acres` are derived (geodesic area computed from the geometry, not an NPS-supplied acreage figure); the IRMA Stats XML response is parsed into a long table with snake_case columns. `visits_latest_year`, `visits_per_km2`, `visits_change_10yr_pct` and `peak_month` in the joined copy are all derived — see AGENTS.md for exactly how each is computed. Columns marked *Derived.* are computed by this catalog; every other value is as published.
The producer does not endorse this mirror.
