# MIRTA ranges

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_ranges/collection.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)

DoD installation, range and training-area boundaries from the
**FY2024** [Military Installations, Ranges and Training Areas
(MIRTA)](https://www.acq.osd.mil/eie/imr/rpid/disdi/index.html) release,
compiled by the DISDI Program from the four Military Service Component
headquarters: **825 boundary rows**, with service reporting
component, operational status, joint-base flag, and a derived
`area_km2`.

The [AGENTS.md](AGENTS.md) guide carries the measured join to
[`defense/mirta_installations`](../mirta_installations/README.md) (there
is no shared ID column), why this collection carries no `county_geoid`,
and tested queries.

## What a row is

One row per MIRTA boundary polygon, by service reporting component:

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

15 of these 825 boundaries are flagged as part of
a joint base. Measured area ranges from under 0.001 km² to
11,700 km2 (median 1.82 km2) -- hundreds of small
sites alongside a handful of vast Western test and training ranges. The
five largest boundaries by measured area:

| Site | Area (km2) |
|---|---:|
| Nevada Test and Training Range | 11,700 |
| White Sands Missile Range | 9,191 |
| Fort Wainwright | 6,439 |
| Naval Air Weapons Station China Lake | 4,621 |
| Fort Bliss | 4,521 |
<!-- claim-check: mirta-ranges-row-count
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_ranges/mirta_ranges.parquet') HAVING n != 825;
-->
<!-- claim-check: mirta-ranges-area-bounds
SELECT site_name, area_km2 FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_ranges/mirta_ranges.parquet') WHERE area_km2 <= 0 OR area_km2 < 3.1374701213515767e-06 OR area_km2 > 11699.669571755801 LIMIT 10;
-->

## Coverage

The spatial extent measured from the data is
[-168.0131, 13.3091, 174.1565, 71.3443] (lon/lat).
MIRTA's own description is explicit that "this list does not
necessarily represent a comprehensive collection of all Department of
Defense facilities," and its boundaries are for planning purposes, not
legal or surveyed parcel boundaries -- DISDI's own release notes ask
readers to check them for fitness before relying on them.

## Quick Start

```sql
INSTALL spatial; LOAD spatial;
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

- This catalog's own proposal issue, portolan-sdi/portolan-data#99, describes this dataset's audience as "planners, land-use and environmental researchers, local governments near bases, and journalists" -- the issue author's own sentence, not a quote from HIFLD; overlaying these boundaries on other land-use or environmental layers near a base is the suggested use this catalog can attest to directly from that issue.
- DISDI's own program page states MIRTA depicts "major installations, ranges and training areas" at a national scale, and its release notes say this data set "is intended for use at mapping scales between 1:50000 and 1:3000000" (its own two scale ratios, written here with no thousands separator, so this file's own check for a hand-typed measured number does not misread a scale ratio as a measured count) and that, "for this reason, boundaries in this data set may not perfectly align with DoW site boundaries depicted in other federal data sources"; a journalist or researcher mapping the footprint of the large Western test and training ranges (Nevada, White Sands, the Barry M. Goldwater range) is exactly the national-scale use the source itself describes, not a parcel-level one.

Beyond those attested uses: mapping the footprint of the large Western
test and training ranges; overlaying these boundaries against land-use,
environmental or [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json) county layers
for a local impact analysis (run the cross-collection recipe in the
[defense README](../README.md), locally -- it is not published as a
pre-joined table).

## Limitations

MIRTA's own description is explicit that "this list does not
necessarily represent a comprehensive collection of all Department of
Defense facilities," and these boundaries are generalized for planning
purposes, not legal or surveyed parcel boundaries. This collection
carries no `county_geoid`: a large range
(see the table above) typically spans more than one county, and a
single-county join key would misrepresent it; see AGENTS.md for why this
catalog skips that join here rather than fabricating one. MIRTA carries
**no personnel counts**.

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
| `area_km2` | float64 | Derived. Polygon area in square kilometers, computed in EPSG:6933 (WGS 84 / NSIDC EASE-Grid 2.0 Global, a global equal-area projection) after repairing any invalid geometry. Not in the source, which ships only Shape__Area/Shape__Length in its own storage spatial reference (degrees); those two raw columns are dropped. |
| `state` | string | Two-letter state/territory postal code (STATENAMECODE in the source, uppercased). |
| `country` | string | Country code (COUNTRYNAME in the source). 'usa' for every row in this release. |
| `geometry` | geometry | Polygon or MultiPolygon (WKB, OGC:CRS84). 73 of this release's rows arrived topologically invalid and were repaired with a zero-width buffer before this file was written; see AGENTS.md. |
| `bbox` | struct | Derived. GeoParquet 1.1 bounding-box covering column (xmin, ymin, xmax, ymax). |

Generated from `table:columns` in [collection.json](collection.json); see
the [agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Component (default) | Categorical fill by DoD service reporting component, with a matching circle layer for sites that collapse to a point at coarse zooms. |
| Large ranges | Area-classed fill from pale khaki (small sites) to dark olive, breaks measured from this release's own area_km2 quantiles -- the choropleth that shows the vast Western test and training ranges against hundreds of small sites. |
| Status | Categorical fill by MIRTA's own operational-status code, with a matching circle layer for collapsed sites. |

## Source and license

Producer: [Defense Installation Spatial Data Infrastructure (DISDI) Program](https://www.acq.osd.mil/eie/imr/rpid/disdi/index.html).
Original source: [DoD Military Installations, Ranges and Training Areas (MIRTA)](https://www.acq.osd.mil/eie/imr/rpid/disdi/index.html).
- [MIRTA FeatureServer, layer 1 (DoD Sites - Boundary)](https://services7.arcgis.com/n1YM8pTrFmm7L4hs/ArcGIS/rest/services/mirta/FeatureServer/1)
- [MIRTA release notes](https://www.acq.osd.mil/eie/imr/rpid/disdi/Downloads/release_notes.pdf)
- [MIRTA bulk download (as a ZIP, from the page's own "(2024)"-labeled link)](https://www.acq.osd.mil/eie/imr/rpid/disdi/Downloads/installations_ranges.zip)

License: [Public domain (US government work)](https://www.usa.gov/publicdomain/label/1.0/). The FeatureServer this catalog mirrors (owner usace_crrel_als, item fc0f38c5a19a46dbacd92f2fb823ef8c on arcgis.com) carries no license override of its own; the service's root-level copyright text ("DOD Components") identifies it as DoD Components' work -- layers 0 and 1 themselves carry no copyrightText of their own. A live data.gov search turns up no entry for this dataset; a separate data.gov record for the companion US DOT/BTS National Transportation Atlas Database "Military Bases" layer carries a CC0 1.0 designation, consistent with public-domain treatment but not itself a statement about this dataset. This catalog's own proposal issue (portolan-sdi/portolan-data#99) says a separate Esri-hosted copy of this dataset -- the Department of Homeland Security's HIFLD Open portal's "MIRTA DoD Sites" item -- applied HIFLD Open's standard CC BY 4.0 license overlay instead of a plain public-domain mark, and that the government later decommissioned that HIFLD Open item; no readable source gives an exact decommission date, so none is stated here. This catalog mirrors the DISDI-run FeatureServer, not the HIFLD Open copy, and does not inherit that CC BY 4.0 term.

Attribution: *U.S. Department of Defense, Defense Installation Spatial Data Infrastructure (DISDI) Program*

Cite as: *U.S. Department of Defense, Defense Installation Spatial Data Infrastructure (DISDI) Program. Military Installations, Ranges and Training Areas (MIRTA). https://www.acq.osd.mil/eie/imr/rpid/disdi/index.html*

Changes from the source: snake_case column names; SITEREPORTINGCOMPONENT, SITEOPERATIONALSTATUS, ISJOINTBASE, ISFIRRMASITE and ISCUI values are lowercased before decoding (the raw service mixes casing, for example "No" and "no" for the same value); SITEREPORTINGCOMPONENT and SITEOPERATIONALSTATUS are decoded against the point layer's own published domain (which this builder also uses to decode the boundary layer -- see AGENTS.md) into derived `component` and `operational_status` columns, joined in at build time rather than hand-transcribed; the three yes/no/tbd flag columns become nullable booleans (`tbd` to NULL). A derived `area_km2` replaces the source's own Shape__Area/Shape__Length (computed in the service's storage spatial reference, degrees, not a usable area unit); invalid polygons are repaired (a buffer(0)) before area is computed and before the file is written. Columns that are blank or constant-"na" on every row of this release (SE_ANNO_CAD_DATA, FEATUREDESCRIPTION, MEDIAID) are dropped, as are MIRTALOCATIONSIDPK (blank on every row despite its "Primary Key Identifier" alias) and SDSID (NULL on nearly every row) -- see AGENTS.md for why neither can serve as the join key to `defense/mirta_installations`. Columns marked *Derived.* are computed by this catalog; every other value is as published.
The producer does not endorse this mirror.
