# MIRTA installations

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_installations/collection.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)

DoD installation point locations from the **FY2024** [Military
Installations, Ranges and Training Areas
(MIRTA)](https://www.acq.osd.mil/eie/imr/rpid/disdi/index.html) release,
compiled by the DISDI Program from the four Military Service Component
headquarters: **737 point rows**, with service reporting
component, operational status, joint-base/FIRRMA flags, and a
`county_geoid` from a spatial join to
[us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json) counties
(737 of 737 points matched).
<!-- claim-check: mirta-installations-county-matched
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_installations/mirta_installations.parquet') WHERE county_geoid IS NOT NULL HAVING n != 737;
-->
<!-- claim-check: mirta-installations-row-count
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_installations/mirta_installations.parquet') HAVING n != 737;
-->

The [AGENTS.md](AGENTS.md) guide carries the measured join to
[`defense/mirta_ranges`](../mirta_ranges/README.md) (there is no shared ID
column), the TIGER county join's measured coverage, the undocumented
status code this release carries, and tested queries.

## What a row is

One row per MIRTA site point, by service reporting component:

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

11 of these 737 points are flagged as part of a
joint base.

## Coverage

The spatial extent measured from the data is
[-167.9879, 13.4287, 174.1071, 71.3262] (lon/lat).
The FeatureServer item's own listing describes this coverage as
"Publicly releasable locations of DoD Sites in the 50 states, Puerto
Rico, and Guam." MIRTA's own description is explicit that "this list
does not necessarily represent a comprehensive collection of all
Department of Defense facilities," and its locations are for planning
purposes, not legal or surveyed parcel boundaries.

## Quick Start

```sql
INSTALL spatial; LOAD spatial;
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

`county_geoid` joins directly to [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json)
counties and to any other GEOID-keyed collection in this catalog pinned to
the same TIGER vintage (`economy/qcew_county`, `economy/bea_regional_accounts`).

## Suggested uses

- DMDC's Defense Workforce reports (https://dwp.dmdc.osd.mil/dwp/app/dod-data-reports/workforce-reports) publish active-duty and reserve personnel counts by state; a planner combining a state's personnel total with this collection's installation points for that state gets a per-site starting point for local economic-impact and housing-demand analysis, since MIRTA itself carries no personnel counts.
- This catalog's own proposal issue, portolan-sdi/portolan-data#99, describes this dataset's audience as "planners, land-use and environmental researchers, local governments near bases, and journalists" -- the issue author's own sentence, not a quote from HIFLD; land-use and community planning near a base is the suggested use this catalog can attest to directly from that issue.

Beyond those attested uses: mapping installations by service component or
joint-base status; joining `county_geoid` to QCEW or BEA county data in
this same catalog for a local economic-impact study; combined with
[DMDC's own personnel-by-state
reports](https://dwp.dmdc.osd.mil/dwp/app/dod-data-reports/workforce-reports)
(a separate, non-joinable table -- see Limitations) for a state-level
personnel estimate.

## Limitations

The source's own description is explicit: "this list does not
necessarily represent a comprehensive collection of all Department of
Defense facilities." Point locations are for planning purposes; they
are not legal or surveyed parcel boundaries. MIRTA carries **no personnel
counts** at the installation level; do not infer one from this
collection. DMDC's own Defense Workforce reports publish personnel by
state as a separate, non-joinable table (no shared key). This release's
site names may lag a 2025 service rename: see AGENTS.md's measured
example. `county_geoid` is NULL for a point outside every TIGER county
polygon (for example a point in open water); see AGENTS.md for the
measured match count.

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
| `source_object_id` | int64 | The FeatureServer's own OBJECTID for this row. Not a stable cross-release identifier -- it is an Esri service-internal row id -- and not usable to join this collection to `defense/mirta_ranges`/`mirta_installations`; see AGENTS.md for the measured join this catalog uses instead. |
| `site_name` | string | The MIRTA site name (SITENAME in the source). |
| `feature_name` | string | The MIRTA feature name (FEATURENAME in the source). Measured: identical to site_name for the large majority of rows in this release; kept as its own column because the source ships both. |
| `component_code` | string | DoD service reporting-component code (SITEREPORTINGCOMPONENT in the source), exactly as the FeatureServer's own coded-value domain spells it (case-significant, for example 'armyNationalGuard'). |
| `component` | string | Derived. component_code decoded against the FeatureServer layer's own published domain, joined in at build time. |
| `operational_status_code` | string | MIRTA's own operational-status code (SITEOPERATIONALSTATUS in the source), lowercased. This release carries one code, 'excs', that is absent from the layer's own published domain; kept as the raw code regardless. |
| `operational_status` | string | Derived. operational_status_code decoded against the FeatureServer layer's own published domain. NULL for a code the domain does not define (see operational_status_code). |
| `is_joint_base` | boolean | Derived. Whether MIRTA flags this site as part of a joint base (ISJOINTBASE in the source, a yes/no/tbd code converted to a nullable boolean; 'tbd' becomes NULL, not false). |
| `is_firrma_site` | boolean | Derived. Whether this site was released in a map supplementing a Foreign Investment Risk Review Modernization Act (FIRRMA) Real Estate Regulation (31 CFR Part 802) review (ISFIRRMASITE in the source, converted to a nullable boolean). |
| `is_cui` | boolean | Derived. Whether this row's own detail is marked Controlled Unclassified Information (ISCUI in the source, converted to a nullable boolean). Measured: false for every row in this public release -- a true value would not be publicly releasable in the first place. |
| `state` | string | Two-letter state/territory postal code (STATENAMECODE in the source, uppercased). |
| `country` | string | Country code (COUNTRYNAME in the source). 'usa' for every row in this release. |
| `county_geoid` | string | Derived. Census county GEOID (state FIPS + county FIPS), from a point-in-polygon spatial join against us-census-tiger county geometry at this catalog's pinned TIGER vintage (`tools/lib/tiger_join.py`'s `spatial_join`). NULL for a point that falls outside every TIGER county polygon; see AGENTS.md for the measured match count. |
| `state_geoid` | string | Derived. The first two characters of county_geoid (state FIPS). NULL wherever county_geoid is NULL. |
| `geometry` | geometry | Point (WKB, OGC:CRS84), as the source ships it. |
| `bbox` | struct | Derived. GeoParquet 1.1 bounding-box covering column (xmin, ymin, xmax, ymax); for a point it repeats the coordinates. |

Generated from `table:columns` in [collection.json](collection.json); see
the [agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Component (default) | Categorical circles by DoD service reporting component (Army, Navy, Air Force, Marine Corps, Army/Air National Guard, the Reserve components, and Washington Headquarters Service). |
| Joint bases | Installations MIRTA flags as part of a joint base (established under the 2005 Base Realignment and Closure process, effective 2010-10-01) highlighted in dark olive and enlarged; every other installation in pale khaki. |
| Operational status | Categorical circles by MIRTA's own operational-status code (active, semi-active, caretaker, closed, and the small set of other codes this release carries). |
| Density | A heatmap of installation density, olive where installations cluster most densely, fading out at wider spacing; individual points appear once zoomed in past the heatmap's own max zoom. |

## Source and license

Producer: [Defense Installation Spatial Data Infrastructure (DISDI) Program](https://www.acq.osd.mil/eie/imr/rpid/disdi/index.html).
Original source: [DoD Military Installations, Ranges and Training Areas (MIRTA)](https://www.acq.osd.mil/eie/imr/rpid/disdi/index.html).
- [MIRTA FeatureServer, layer 0 (DoD Sites - Point)](https://services7.arcgis.com/n1YM8pTrFmm7L4hs/ArcGIS/rest/services/mirta/FeatureServer/0)
- [MIRTA release notes](https://www.acq.osd.mil/eie/imr/rpid/disdi/Downloads/release_notes.pdf)
- [MIRTA bulk download (as a ZIP, from the page's own "(2024)"-labeled link)](https://www.acq.osd.mil/eie/imr/rpid/disdi/Downloads/installations_ranges.zip)

License: [Public domain (US government work)](https://www.usa.gov/publicdomain/label/1.0/). The FeatureServer this catalog mirrors (owner usace_crrel_als, item fc0f38c5a19a46dbacd92f2fb823ef8c on arcgis.com) carries no license override of its own; the service's root-level copyright text ("DOD Components") identifies it as DoD Components' work -- layers 0 and 1 themselves carry no copyrightText of their own. A live data.gov search turns up no entry for this dataset; a separate data.gov record for the companion US DOT/BTS National Transportation Atlas Database "Military Bases" layer carries a CC0 1.0 designation, consistent with public-domain treatment but not itself a statement about this dataset. This catalog's own proposal issue (portolan-sdi/portolan-data#99) says a separate Esri-hosted copy of this dataset -- the Department of Homeland Security's HIFLD Open portal's "MIRTA DoD Sites" item -- applied HIFLD Open's standard CC BY 4.0 license overlay instead of a plain public-domain mark, and that the government later decommissioned that HIFLD Open item; no readable source gives an exact decommission date, so none is stated here. This catalog mirrors the DISDI-run FeatureServer, not the HIFLD Open copy, and does not inherit that CC BY 4.0 term.

Attribution: *U.S. Department of Defense, Defense Installation Spatial Data Infrastructure (DISDI) Program*

Cite as: *U.S. Department of Defense, Defense Installation Spatial Data Infrastructure (DISDI) Program. Military Installations, Ranges and Training Areas (MIRTA). https://www.acq.osd.mil/eie/imr/rpid/disdi/index.html*

Changes from the source: snake_case column names; SITEREPORTINGCOMPONENT, SITEOPERATIONALSTATUS, ISJOINTBASE, ISFIRRMASITE and ISCUI values are lowercased before decoding (the raw service mixes casing, for example "No" and "no" for the same value); SITEREPORTINGCOMPONENT and SITEOPERATIONALSTATUS are decoded against the layer's own published domain into derived `component` and `operational_status` columns, joined in at build time rather than hand-transcribed; the three yes/no/tbd flag columns become nullable booleans (`tbd` to NULL). Columns that are blank or constant-"na" on every row of this release (SE_ANNO_CAD_DATA, FEATUREDESCRIPTION, MEDIAID) are dropped, as are MIRTALOCATIONSIDPK (blank on every row despite its "Primary Key Identifier" alias) and SDSID (NULL on all but a handful of rows) -- see AGENTS.md for why neither can serve as the join key to `defense/mirta_ranges`. Columns marked *Derived.* are computed by this catalog; every other value is as published.
The producer does not endorse this mirror.
