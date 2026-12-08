# MIRTA site boundaries

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_ranges/collection.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)

Boundary polygons of Department of Defense (DoD) sites from the
[Military Installations, Ranges and Training Areas (MIRTA)](https://www.acq.osd.mil/eie/imr/rpid/disdi/index.html)
feature service of the DISDI Program: **825 rows**, one for each
polygon in the layer "DoD Sites - Boundary". The id `mirta_ranges` is a
path name. The file holds the boundary of each site in the layer, not only
the ranges. The [layer metadata](https://services7.arcgis.com/n1YM8pTrFmm7L4hs/ArcGIS/rest/services/mirta/FeatureServer/1?f=json) describes
the content as "This geospatial dataset contains the authoritative boundaries of Department of Defense sites, commonly referred to as installations, ranges, training areas, bases, forts, camps, armories, centers, etc." The file has no column for the
type of a site, so a query cannot select only the ranges.
<!-- claim-check: mirta-ranges-row-count
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_ranges/mirta_ranges.parquet') HAVING n != 825;
-->

Each row has the service reporting component, the operational status, a
joint-base flag and a derived `area_km2`. The point locations are in
[`defense/mirta_installations`](../mirta_installations/README.md). The two
files share no ID column. The
[AGENTS.md of that collection](../mirta_installations/AGENTS.md) gives the
measured join.

## What a row is

One row for each MIRTA boundary polygon. Rows by service reporting
component:

| Component | Rows |
|---|---:|
| US Navy | 199 |
| Army National Guard | 192 |
| US Air Force | 137 |
| US Army | 130 |
| Air National Guard | 70 |
| US Army Reserve | 43 |
| US Marine Corps | 28 |
| US Air Force Reserve | 10 |
| US Marine Corps Reserve | 6 |
| US Navy Reserve | 5 |
| Washington Headquarters Service | 4 |
| Other | 1 |

The measured area is
from less than 0.001 km2 to 11,700 km2, with a median of
1.82 km2. The five largest boundaries by measured area:

| Site | Area (km2) |
|---|---:|
| Nevada Test and Training Range | 11,700 |
| White Sands Missile Range | 9,191 |
| Fort Wainwright | 6,439 |
| Naval Air Weapons Station China Lake | 4,621 |
| Fort Bliss | 4,521 |
<!-- claim-check: mirta-ranges-area-bounds
SELECT site_name, area_km2 FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_ranges/mirta_ranges.parquet') WHERE area_km2 <= 0 OR area_km2 < 3.1374701213515767e-06 OR area_km2 > 11699.669571755801 LIMIT 10;
-->
<!-- claim-check: mirta-ranges-joint-base-count
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_ranges/mirta_ranges.parquet') WHERE is_joint_base HAVING n != 15;
-->

## Release and dates

Layer 1 of the feature service gives 2026-11-03T18:24:28Z as
its last data edit (`editingInfo.dataLastEditDate`). The builder read the
layer on 2026-12-04. Each layer has its own last data edit. The
[`mirta_installations` README](../mirta_installations/README.md#release-and-dates)
gives the date of the point layer, and quotes the DISDI program page and
the release notes. The temporal extent of this collection starts at the
last data edit of layer 1.

## Coverage

The measured extent is
[-168.0131, 13.3091, 174.1565, 71.3443]
(longitude, latitude). `state` has 54 values.

## Quick Start

```sql
SELECT site_name, component, round(area_km2) AS area_km2
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_ranges/mirta_ranges.parquet')
ORDER BY area_km2 DESC
LIMIT 10;
```

## Boundary area by component

```sql
SELECT component, count(*) AS sites, round(sum(area_km2)) AS total_km2
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_ranges/mirta_ranges.parquet')
GROUP BY component
ORDER BY total_km2 DESC;
```

## Suggested uses

- The [dataset proposal](https://github.com/portolan-sdi/portolan-data/issues/99) names the users of MIRTA: "Planners, land-use and environmental researchers, local governments near bases, and journalists use it."

Other uses: a map of site footprints by component or by area, and an
overlay of the boundaries on county, land-use or environmental layers.
The [county recipe in AGENTS.md](AGENTS.md#recipes) computes the counties
that each boundary intersects.

## Limitations

- The source gives a range of map scales for the data. The
  [release notes](https://www.acq.osd.mil/eie/imr/rpid/disdi/Downloads/release_notes.pdf) say: "While every attempt has been made to provide the best available data quality, this data set is intended for use at mapping scales between 1:50,000 and 1:3,000,000. For this reason, boundaries in this data set may not perfectly align with DoW site boundaries depicted in other federal data sources."
- The list is not complete and the boundaries are not survey data. The
  [`mirta_installations` README](../mirta_installations/README.md#limitations)
  quotes the source statements. They apply to both layers.
- 73 polygons were invalid in the
  source. The builder repaired them with a zero-width buffer, so those
  polygons differ from the source polygons.
- The file has no `county_geoid` and no personnel column. See
  [AGENTS.md](AGENTS.md#no-county_geoid-on-this-collection) for the county
  overlap.

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`mirta_ranges.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_ranges/mirta_ranges.parquet) | 9.6 MB |
| PMTiles | [`mirta_ranges.pmtiles`](https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_ranges/mirta_ranges.pmtiles) | 0.5 MB |

Row count: 825 (`table:row_count` in
[collection.json](collection.json)).

## Schema

| Column | Type | Description |
|---|---|---|
| `source_object_id` | int64 | OBJECTID of the row in its FeatureServer layer. Each layer has its own OBJECTID values, so this column does not join the point collection to the boundary collection. See AGENTS.md of `defense/mirta_installations` for the measured join. |
| `site_name` | string | Site name (SITENAME in the source). |
| `feature_name` | string | Feature name (FEATURENAME in the source). Equal to site_name on all 825 rows. |
| `component_code` | string | Service reporting component code (SITEREPORTINGCOMPONENT in the source), in the case that the source gives. The value is case-sensitive, for example 'armyNationalGuard'. |
| `component` | string | Derived. component_code decoded with the coded-value domain that FeatureServer layer 0 (DoD Sites - Point) publishes for SITEREPORTINGCOMPONENT. Layer 1 publishes no domain, so the builder uses the layer 0 domain for both layers. |
| `operational_status_code` | string | Operational status code (SITEOPERATIONALSTATUS in the source), in lower case. Codes with a label: 'act' (Active), 'care' (Caretaker), 'clsd' (Closed), 'semi' (Semi-Active). Codes with no label: 'excs'. |
| `operational_status` | string | Derived. operational_status_code decoded with the coded-value domain that FeatureServer layer 0 (DoD Sites - Point) publishes for SITEOPERATIONALSTATUS. Layer 1 publishes no domain. NULL on 4 rows, where the domain has no label for the code. |
| `is_joint_base` | boolean | Derived. ISJOINTBASE in the source, a yes/no/tbd code. 'yes' is true, 'no' is false and 'tbd' is NULL. True on 15 rows. |
| `is_firrma_site` | boolean | Derived. ISFIRRMASITE in the source, a yes/no/tbd code converted as is_joint_base. The release notes define the attribute: "The yes or no indicator of whether or not a DoW site is listed in the FIRRMA Act Parts 1 or 2." True on 224 rows. |
| `is_cui` | boolean | Derived. ISCUI in the source, a yes/no/tbd code converted as is_joint_base. The release notes define the attribute: "The yes or no indicator of whether or not the feature contains Controlled Unclassified Information (CUI)". True on 0 rows. |
| `area_km2` | float64 | Derived. Polygon area in square kilometers, computed in EPSG:6933 (WGS 84 / NSIDC EASE-Grid 2.0 Global, an equal-area projection) after the repair of invalid polygons. The source columns Shape__Area and Shape__Length are dropped. The layer gives their units as esriDecimalDegrees. |
| `state` | string | State or territory postal code (STATENAMECODE in the source, in upper case). |
| `country` | string | Country code (COUNTRYNAME in the source): 'usa' on 825 rows. |
| `geometry` | geometry | Polygon or MultiPolygon (WKB, OGC:CRS84). The builder repairs a polygon that is invalid in the source with a zero-width buffer. `mirta:repaired_geometries` in collection.json holds the number of repaired polygons. |
| `bbox` | struct | Derived. GeoParquet 1.1 bounding-box covering column (xmin, ymin, xmax, ymax). |

Generated from `table:columns` in [collection.json](collection.json); see
the [agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Component (default) | Fill colored by service reporting component (`component_code`), with a circle layer for polygons that collapse to a point. |
| Large ranges | Fill by `area_km2` class, from pale khaki for the smallest sites to dark olive for the largest. The class breaks are the 0.5, 0.8, 0.93, 0.98 quantiles of `area_km2`. |
| Status | Fill colored by `operational_status_code`: `act`, `care`, `clsd`, `excs`, `semi`. A circle layer shows polygons that collapse to a point. |

## Source and license

Producer: [Defense Installation Spatial Data Infrastructure (DISDI) Program](https://www.acq.osd.mil/eie/imr/rpid/disdi/index.html).
Original source: [DoD Military Installations, Ranges and Training Areas (MIRTA)](https://www.acq.osd.mil/eie/imr/rpid/disdi/index.html).
- [MIRTA FeatureServer, layer 1 (DoD Sites - Boundary)](https://services7.arcgis.com/n1YM8pTrFmm7L4hs/ArcGIS/rest/services/mirta/FeatureServer/1)
- [MIRTA release notes](https://www.acq.osd.mil/eie/imr/rpid/disdi/Downloads/release_notes.pdf)
- [MIRTA ZIP download on the DISDI program page](https://www.acq.osd.mil/eie/imr/rpid/disdi/Downloads/installations_ranges.zip)

License: [Public domain (US government work)](https://www.usa.gov/publicdomain/label/1.0/). The license sources are the same for both MIRTA collections. The [`mirta_installations` README](../mirta_installations/README.md#source-and-license) quotes them.

Attribution: *U.S. Department of Defense, Defense Installation Spatial Data Infrastructure (DISDI) Program*

Cite as: *U.S. Department of Defense, Defense Installation Spatial Data Infrastructure (DISDI) Program. Military Installations, Ranges and Training Areas (MIRTA). https://www.acq.osd.mil/eie/imr/rpid/disdi/index.html*

Changes from the source: the builder makes the same changes to the shared columns as in [`mirta_installations`](../mirta_installations/README.md#source-and-license), and it decodes this layer with the coded-value domains of layer 0, because layer 1 publishes none. It adds no county column. It repairs invalid polygons with a zero-width buffer, adds the derived `area_km2`, and drops the source columns Shape__Area and Shape__Length. [AGENTS.md](AGENTS.md#how-this-file-was-built) gives the number of rows with a value in each dropped column. Columns marked *Derived.* are computed by this catalog. Each other value is as published.
The producer does not endorse this mirror.
