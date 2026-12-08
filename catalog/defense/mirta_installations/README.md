# MIRTA installations

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_installations/collection.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)

Point locations of Department of Defense (DoD) sites from the
[Military Installations, Ranges and Training Areas (MIRTA)](https://www.acq.osd.mil/eie/imr/rpid/disdi/index.html)
feature service of the DISDI Program: **737 rows**, one for each
point in the layer "DoD Sites - Point". Each row has the service reporting
component, the operational status, a joint-base flag, a FIRRMA flag, and a
`county_geoid` from a spatial join to
[us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json) counties. `county_geoid` is not
NULL on all 737 rows.
<!-- claim-check: mirta-installations-row-count
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_installations/mirta_installations.parquet') HAVING n != 737;
-->
<!-- claim-check: mirta-installations-county-matched
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_installations/mirta_installations.parquet') WHERE county_geoid IS NOT NULL HAVING n != 737;
-->

The boundary polygons of the sites are in
[`defense/mirta_ranges`](../mirta_ranges/README.md). The two files share no
ID column. The [AGENTS.md](AGENTS.md) guide gives the measured join.

## What a row is

One row for each MIRTA site point. Rows by service reporting component:

| Component | Rows |
|---|---:|
| US Navy | 187 |
| Army National Guard | 172 |
| US Air Force | 129 |
| US Army | 128 |
| Air National Guard | 66 |
| US Marine Corps | 26 |
| US Air Force Reserve | 10 |
| US Army Reserve | 9 |
| Washington Headquarters Service | 4 |
| US Marine Corps Reserve | 3 |
| US Navy Reserve | 2 |
| Other | 1 |

The [Schema](#schema) section gives the row count of each flag. The
[release notes](https://www.acq.osd.mil/eie/imr/rpid/disdi/Downloads/release_notes.pdf) say this about joint bases:
"If a site is part of a Joint Base as established under the 2005 Base Realignment and Closure process, it is attributed with the name of the Joint Base."
<!-- claim-check: mirta-installations-flag-counts
SELECT count(*) FILTER (WHERE is_joint_base) AS joint, count(*) FILTER (WHERE is_firrma_site) AS firrma FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_installations/mirta_installations.parquet') HAVING joint != 11 OR firrma != 223;
-->

## Release and dates

- The [DISDI program page](https://www.acq.osd.mil/eie/imr/rpid/disdi/index.html) titles the dataset
  "Geospatial Information for U.S. Military Installations, Ranges, and
  Training Areas (2024)".
- The [release notes](https://www.acq.osd.mil/eie/imr/rpid/disdi/Downloads/release_notes.pdf) that the page links, read on
  2026-12-08, have the date "November 16, 2026". They describe
  boundaries "as reported in the Fiscal Year 2025 DoW Real Property Inventory".
- Layer 0 of the feature service gives 2025-09-03T13:44:47Z
  as its last data edit (`editingInfo.dataLastEditDate`). The builder read
  the layer on 2026-12-04.

These sources do not give one release year for the points, and this
catalog does not assign one. `mirta:source_modified` and `mirta:extracted`
in [collection.json](collection.json) hold the two dates. The temporal
extent of the collection starts at the last data edit.

## Coverage

The measured extent is
[-167.9879, 13.4287, 174.1071, 71.3262]
(longitude, latitude). `state` has 53 values. The
[service metadata](https://services7.arcgis.com/n1YM8pTrFmm7L4hs/ArcGIS/rest/services/mirta/FeatureServer?f=json) describes the content as
"Publicly releasable locations of DoD Sites in the 50 states, Puerto Rico, and Guam available through data.gov."

## Quick Start

```sql
SELECT site_name, component, operational_status, state
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_installations/mirta_installations.parquet')
LIMIT 10;
```

## Installations by component and state

```sql
SELECT state, component, count(*) AS installations
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_installations/mirta_installations.parquet')
GROUP BY state, component
ORDER BY installations DESC
LIMIT 10;
```

## Installations by county

```sql
SELECT county_geoid, count(*) AS installations
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_installations/mirta_installations.parquet')
WHERE county_geoid IS NOT NULL
GROUP BY county_geoid
ORDER BY installations DESC
LIMIT 10;
```

`county_geoid` joins to [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json) counties.
The [catalog AGENTS.md](../../AGENTS.md) lists the collections in this
catalog that have a county GEOID.

## Suggested uses

- The [dataset proposal](https://github.com/portolan-sdi/portolan-data/issues/99) names the users of MIRTA: "Planners, land-use and environmental researchers, local governments near bases, and journalists use it."
- The [same proposal](https://github.com/portolan-sdi/portolan-data/issues/99) names a companion source for personnel: "The Defense Manpower Data Center publishes personnel by state, which could be a companion table."

Other uses: a map of sites by service component or joint-base flag, and a
join of `county_geoid` to county data.

## Limitations

- The list is not complete. The
  [layer metadata](https://services7.arcgis.com/n1YM8pTrFmm7L4hs/ArcGIS/rest/services/mirta/FeatureServer/0?f=json)
  says: "This list does not necessarily represent a comprehensive collection of all Department of Defense facilities, and only those reported in the 2015 Base Structure Report (BSR) were considered for inclusion." The [release notes](https://www.acq.osd.mil/eie/imr/rpid/disdi/Downloads/release_notes.pdf)
  say: "Some sites were not included due to national security concerns, because geospatial data were not available, or it is a leased site." They also say: "Many National Guard and Reserve sites are not included due to their small size or other criteria."
- The locations are not survey data. The layer metadata says:
  "The point and boundary location datasets are intended for planning purposes only, and do not represent the legal or surveyed land parcel boundaries." It also says: "Points are placed either at or near the center of each site and do not reflect any particular landmark."
- The file has no personnel column.

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`mirta_installations.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_installations/mirta_installations.parquet) | 56.2 KB |
| PMTiles | [`mirta_installations.pmtiles`](https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_installations/mirta_installations.pmtiles) | 0.3 MB |

Row count: 737 (`table:row_count` in
[collection.json](collection.json)).

## Schema

| Column | Type | Description |
|---|---|---|
| `source_object_id` | int64 | OBJECTID of the row in its FeatureServer layer. Each layer has its own OBJECTID values, so this column does not join the point collection to the boundary collection. See AGENTS.md of `defense/mirta_installations` for the measured join. |
| `site_name` | string | Site name (SITENAME in the source). |
| `feature_name` | string | Feature name (FEATURENAME in the source). Equal to site_name on all 737 rows. |
| `component_code` | string | Service reporting component code (SITEREPORTINGCOMPONENT in the source), in the case that the source gives. The value is case-sensitive, for example 'armyNationalGuard'. |
| `component` | string | Derived. component_code decoded with the coded-value domain that FeatureServer layer 0 (DoD Sites - Point) publishes for SITEREPORTINGCOMPONENT. Layer 1 publishes no domain, so the builder uses the layer 0 domain for both layers. |
| `operational_status_code` | string | Operational status code (SITEOPERATIONALSTATUS in the source), in lower case. Codes with a label: 'act' (Active), 'care' (Caretaker), 'clsd' (Closed), 'semi' (Semi-Active). Codes with no label: 'excs'. |
| `operational_status` | string | Derived. operational_status_code decoded with the coded-value domain that FeatureServer layer 0 (DoD Sites - Point) publishes for SITEOPERATIONALSTATUS. Layer 1 publishes no domain. NULL on 4 rows, where the domain has no label for the code. |
| `is_joint_base` | boolean | Derived. ISJOINTBASE in the source, a yes/no/tbd code. 'yes' is true, 'no' is false and 'tbd' is NULL. True on 11 rows. |
| `is_firrma_site` | boolean | Derived. ISFIRRMASITE in the source, a yes/no/tbd code converted as is_joint_base. The release notes define the attribute: "The yes or no indicator of whether or not a DoW site is listed in the FIRRMA Act Parts 1 or 2." True on 223 rows. |
| `is_cui` | boolean | Derived. ISCUI in the source, a yes/no/tbd code converted as is_joint_base. The release notes define the attribute: "The yes or no indicator of whether or not the feature contains Controlled Unclassified Information (CUI)". True on 0 rows. |
| `state` | string | State or territory postal code (STATENAMECODE in the source, in upper case). |
| `country` | string | Country code (COUNTRYNAME in the source): 'usa' on 737 rows. |
| `county_geoid` | string | Derived. Census county GEOID (state FIPS and county FIPS), from a point-in-polygon join to the us-census-tiger county polygons of TIGER 2026. NULL for a point outside all county polygons. |
| `state_geoid` | string | Derived. The first two characters of county_geoid (state FIPS). NULL where county_geoid is NULL. |
| `geometry` | geometry | Point (WKB, OGC:CRS84), as the source gives it. |
| `bbox` | struct | Derived. GeoParquet 1.1 bounding-box covering column (xmin, ymin, xmax, ymax). For a point it repeats the coordinates. |

Generated from `table:columns` in [collection.json](collection.json); see
the [agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Component (default) | Circles colored by service reporting component (`component_code`). |
| Joint bases | Sites where `is_joint_base` is true, in dark olive and enlarged. All other sites in pale khaki. |
| Operational status | Circles colored by `operational_status_code`: `act`, `care`, `clsd`, `excs`, `semi`. |
| Density | A heatmap of point density up to zoom 9. Single points show from zoom 7. |

## Source and license

Producer: [Defense Installation Spatial Data Infrastructure (DISDI) Program](https://www.acq.osd.mil/eie/imr/rpid/disdi/index.html).
Original source: [DoD Military Installations, Ranges and Training Areas (MIRTA)](https://www.acq.osd.mil/eie/imr/rpid/disdi/index.html).
- [MIRTA FeatureServer, layer 0 (DoD Sites - Point)](https://services7.arcgis.com/n1YM8pTrFmm7L4hs/ArcGIS/rest/services/mirta/FeatureServer/0)
- [MIRTA release notes](https://www.acq.osd.mil/eie/imr/rpid/disdi/Downloads/release_notes.pdf)
- [MIRTA ZIP download on the DISDI program page](https://www.acq.osd.mil/eie/imr/rpid/disdi/Downloads/installations_ranges.zip)

License: [Public domain (US government work)](https://www.usa.gov/publicdomain/label/1.0/). Sources for the license, each read on 2026-12-08. [Section 105 of title 17 of the US Code](https://www.law.cornell.edu/uscode/text/17/105) says: "Copyright protection under this title is not available for any work of the United States Government". The [service metadata](https://services7.arcgis.com/n1YM8pTrFmm7L4hs/ArcGIS/rest/services/mirta/FeatureServer?f=json) gives "DOD Components" as the copyright text. The [ArcGIS Online item](https://www.arcgis.com/sharing/rest/content/items/fc0f38c5a19a46dbacd92f2fb823ef8c?f=json) of the service has an empty `licenseInfo` field. The [dataset proposal](https://github.com/portolan-sdi/portolan-data/issues/99) says: "US Government work. The Esri-hosted copy states CC BY 4.0." This catalog did not find a CC BY 4.0 statement on the item that it mirrors. A data.gov search for the dataset title found the record ["Military Bases"](https://catalog.data.gov/dataset/military-bases-0d6ee) of the National Transportation Atlas Database. That record is a different publication, and it names [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) as its license.

Attribution: *U.S. Department of Defense, Defense Installation Spatial Data Infrastructure (DISDI) Program*

Cite as: *U.S. Department of Defense, Defense Installation Spatial Data Infrastructure (DISDI) Program. Military Installations, Ranges and Training Areas (MIRTA). https://www.acq.osd.mil/eie/imr/rpid/disdi/index.html*

Changes from the source: the column names are in snake_case. The values of SITEOPERATIONALSTATUS, ISJOINTBASE, ISFIRRMASITE and ISCUI are in lower case, and the values of STATENAMECODE are in upper case. The builder decodes SITEREPORTINGCOMPONENT and SITEOPERATIONALSTATUS with the coded-value domains of FeatureServer layer 0 into the derived `component` and `operational_status` columns. The three yes/no/tbd flag columns are booleans, with `tbd` as NULL. The builder adds `county_geoid` and `state_geoid`. It drops the source columns SE_ANNO_CAD_DATA, FEATUREDESCRIPTION, MEDIAID, MIRTALOCATIONSIDPK and SDSID. [AGENTS.md](AGENTS.md#how-this-file-was-built) gives the number of rows with a value in each dropped column. Columns marked *Derived.* are computed by this catalog. Each other value is as published.
The producer does not endorse this mirror.
