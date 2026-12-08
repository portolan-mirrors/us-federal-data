# FAF5 zones

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/collection.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)

The 132 domestic zones of the FHWA/BTS [Freight Analysis
Framework, version 5](https://faf.ornl.gov/faf5/) (FAF5): metro
[Commodity Flow Survey](https://www.census.gov/programs-surveys/cfs.html)
areas and state remainders. The National Transportation Atlas Database
(NTAD) item for this layer states the geometry was "created from 2017
base year data" and that "the 2017 Commodity Flow Survey (CFS) contains
132 zones... directly carried over to geography definitions for FAF
(Version 5)" -- these boundaries have not changed since the 2017 CFS,
regardless of which FAF5.x release the flow tables in this catalog come
from. `faf5_flows`' `dms_orig`/`dms_dest` and `faf5_network`'s `faf_zone`
column both key to this collection's `faf_zone`.

## Zone-to-county crosswalk

BTS's "FAF5 Experimental County-Level Estimates" product
(https://www.bts.gov/faf/county) is a different product (county-level
flow *estimates*, not a zone membership table) and its own download
page 403s every automated client, not just this builder's -- a
site-wide bot block, not evidence that no official crosswalk exists.
An official crosswalk does: the `crosswalk` asset is composed from two
publisher-authored tables -- the Census Bureau's own county-to-CFS-area
list and ORNL's own CFS-area-to-FAF5-zone-id key (both linked from
AGENTS.md) -- for every county those tables cover, falling back to a
spatial largest-overlap derivation only for Connecticut's 9 planning
regions (post-2017 geography the 2017-CFS-based official tables cannot
resolve; see Limitations). Measured: **3135**
counties from the official tables and
**9** from the spatial
fallback, **3144/3235**
TIGER counties matched overall; the **91**
unmatched counties are entirely outside FAF5's domestic zone geometry
(Puerto Rico, the US Virgin Islands, American Samoa, Guam and the
Northern Mariana Islands -- see Limitations). Validation: every one of
the **3135** counties both methods cover
agree on the winning zone (0
disagreements). **18** counties'
official zone has under 90% *spatial* coverage -- the 10 lowest:

| County | Name | Zone | Coverage |
|---|---|---|---:|
| 12103 | Pinellas County | 124 | 69.7% |
| 12087 | Monroe County | 129 | 70.6% |
| 12037 | Franklin County | 129 | 71.3% |
| 12005 | Bay County | 129 | 72.5% |
| 12115 | Sarasota County | 129 | 74.3% |
| 12033 | Escambia County | 129 | 77.7% |
| 12071 | Lee County | 129 | 80.0% |
| 12123 | Taylor County | 129 | 81.6% |
| 12017 | Citrus County | 129 | 82.1% |
| 12029 | Dixie County | 129 | 82.3% |

Low coverage here does not mean a wrong zone: 17 of these 18 are
Florida coastal counties whose TIGER polygon includes water area the
FAF5 zone polygon excludes, diluting the coverage percentage without
changing which zone is correct -- confirmed, since all 17 are official
rows that also agree with the spatial method. The 18th is the one
Connecticut spatial-fallback row below 90%.
<!-- claim-check: faf5-zones-crosswalk-matched
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/faf5_zones_county_crosswalk.parquet') HAVING n != 3144;
-->
<!-- claim-check: faf5-zones-crosswalk-source-split
SELECT crosswalk_source, count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/faf5_zones_county_crosswalk.parquet') GROUP BY crosswalk_source HAVING (crosswalk_source = 'official' AND n != 3135) OR (crosswalk_source = 'spatial-fallback' AND n != 9);
-->

## Foreign zones

FAF5 also assigns import/export flows to 8 foreign region codes
(801-808: Canada, Mexico, Rest of Americas, Europe, Africa, SW & Central
Asia, Eastern Asia, SE Asia & Oceania). ORNL/FHWA publish no shape for
these -- they are country/continent aggregates, not zones with
boundaries -- so they ship as a small geometry-free `foreign-zones`
reference asset instead of being folded into this collection's polygons.

## Quick Start

```sql
INSTALL spatial; LOAD spatial;
SELECT faf_zone, faf_zone_name, outbound_value_latest, growth_pct_2050
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/faf5_zones_flows_joined.parquet')
ORDER BY outbound_value_latest DESC LIMIT 10;
```

## Suggested uses

- Minnesota's statewide freight plan states "the freight forecast for this freight plan is based on Federal Highway Administration's (FHWA) Freight Analysis Framework (FAF)" and that "FAF 5 data is used to estimate the freight tonnage and value by mode in Minnesota by 2050 and is the primary data utilized for the freight forecasts in this plan" ([MinnesotaGO Statewide Freight Plan](https://www.dot.state.mn.us/minnesotago/freight/4-forecasts.html)).
- FHWA and BTS describe FAF itself as integrating "data from a variety of sources to create a comprehensive picture of freight movement among states and major metropolitan areas by all modes of transportation," the zone geometry every FAF5 flow and network collection in this catalog is built around ([faf.ornl.gov/faf5](https://faf.ornl.gov/faf5/)).

Beyond those attested uses: joining `faf5_flows` origin/destination zone
codes to real geometry for mapping; joining the `crosswalk` asset's
`county_geoid` to county-level economic data elsewhere in this catalog
(`economy/qcew_county`, `economy/bea_regional_accounts`) for a
freight-vs-economy comparison at the zone level.

## Limitations

**This is modeled, estimated data, not an observed count** -- true of
every FAF5 collection in this catalog. **Connecticut** is this
crosswalk's one genuinely shaky area: Census's and ORNL's own published
tables enumerate the legacy 8 Connecticut counties (2017-CFS vintage),
but the TIGER vintage this catalog pins now ships Connecticut's 9
planning regions instead (effective 2022; the same county-to-region
switch documented catalog-wide, e.g. `economy/qcew_county`'s AGENTS.md),
which have no official-table row at all. Those 9 rows fall back to this
builder's own spatial largest-overlap derivation, which can disagree
with how FHWA itself would allocate a region spanning parts of more
than one legacy county. FAF5's domestic zone geometry covers only the 50 states and the District
of Columbia: Puerto Rico, the US Virgin Islands, American Samoa, Guam
and the Northern Mariana Islands have no FAF5 zone at all, measured
directly (every TIGER county in those territories overlaps zero FAF5
zone polygons). The measured spatial extent is
[-179.2311, 18.8655, 179.8597, 71.4398] (lon/lat);
Alaska's Aleutian chain crosses the antimeridian, which is why the
eastern edge of that bbox is 179.86, the largest positive
longitude in the data, rather than -180.

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`faf5_zones.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/faf5_zones.parquet) | 16.8 MB |
| PMTiles | [`faf5_zones.pmtiles`](https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/faf5_zones.pmtiles) | 0.1 MB |
| Parquet | [`faf5_foreign_zones.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/faf5_foreign_zones.parquet) | 1.9 KB |
| Parquet | [`faf5_zones_county_crosswalk.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/faf5_zones_county_crosswalk.parquet) | 49.5 KB |
| GeoParquet | [`faf5_zones_flows_joined.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/faf5_zones_flows_joined.parquet) | 16.8 MB |

Row count: 132 (`table:row_count` in
[collection.json](collection.json)).

## Schema

| Column | Type | Description |
|---|---|---|
| `faf_zone` | string | 3-digit FAF5 domestic zone code (011-560). Primary key. |
| `faf_zone_name` | string | Official FAF5 long name, decoded from ORNL's FAF5_metadata.xlsx. |
| `faf_zone_name_short` | string | Official FAF5 short name, same source. |
| `cfs_area_name` | string | The 2017 Commodity Flow Survey area name NTAD's own service carries (informational; faf_zone_name is the decoded official name). |
| `sample_county_geoid` | string | One representative TIGER county GEOID NTAD's own service carries per zone -- not a full membership list. See the crosswalk asset for every county in this zone. |
| `land_area_sqm` | int64 | Land area, square meters, as NTAD publishes it (its own ALAND field). |
| `water_area_sqm` | int64 | Water area, square meters (AWATER). |
| `intptlat` | double | Zone internal point latitude, as NTAD publishes it. Used by faf5_flows' top-flows line assets as the zone's representative point. |
| `intptlon` | double | Zone internal point longitude. |
| `geometry` | geometry | Zone polygon, OGC:CRS84, as published by NTAD's live feature service. |
| `bbox` | struct | Derived. GeoParquet 1.1 bounding-box covering column. |

Generated from `table:columns` in [collection.json](collection.json); see
the [agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Outbound freight value (default) | Sequential plum/magenta fill by total outbound freight value (2024, every mode and commodity, domestic plus import/export legs that begin their domestic portion in this zone). |
| Growth to 2050 | Sequential fill by percent growth in outbound freight value, 2024→2050 -- plum (least growth) to teal (most), on this release's own measured quantiles. Every zone grows by 2050 in this release (measured: no zone's value declines), so this is a sequential ramp, not a zero-anchored diverging one. |
| Dominant outbound commodity | Categorical fill by each zone's highest-value outbound SCTG2 commodity in 2024. |

## Source and license

Producer: [Bureau of Transportation Statistics](https://www.bts.gov/), [Oak Ridge National Laboratory](https://faf.ornl.gov/faf5/).
Original source: [FHWA/BTS Freight Analysis Framework, version 5 (FAF5) Regions](https://faf.ornl.gov/faf5/).
- [FAF5_metadata.xlsx (official domestic/foreign zone code lists)](https://faf.ornl.gov/faf5/data/FAF5_metadata.xlsx)
- [NTAD Freight Analysis Framework (FAF5) Regions (ArcGIS Feature Service item page)](https://www.arcgis.com/home/item.html?id=539fdab88ee74e38b28959494965ace2)
- [FAF5 User Guide](https://www.bts.gov/sites/bts.dot.gov/files/2021-02/FAF5-User-Guide.pdf)

License: [Public domain (US government work)](https://www.arcgis.com/home/item.html?id=539fdab88ee74e38b28959494965ace2). The National Transportation Atlas Database (NTAD) item for this layer states: "This NTAD dataset is a work of the United States government as defined in 17 U.S.C. § 101 and as such are not protected by any U.S. copyrights. This work is available for unrestricted public use." The same item's accessInformation field asks for "Acknowledgment of the Federal Highway Administration (FHWA), the US Census Bureau, the Office Of Management and Budget (OMB), and the Bureau of Transportation Statistics (BTS) [distributor]," which this collection's attribution line follows.

Attribution: *Federal Highway Administration (FHWA), US Census Bureau, Office of Management and Budget (OMB), and Bureau of Transportation Statistics (BTS) [distributor], Freight Analysis Framework, version 5 (FAF5)*

Cite as: *U.S. Department of Transportation, Bureau of Transportation Statistics and Federal Highway Administration, Freight Analysis Framework, version 5 (FAF5), National Transportation Atlas Database. https://faf.ornl.gov/faf5/*

Changes from the source: the 132 domestic zone polygons are queried as-is from BTS's live NTAD ArcGIS feature service (`FAF_Zone` renamed `faf_zone`; display names decoded from ORNL's own FAF5_metadata.xlsx "FAF Zone (Domestic)" sheet rather than the service's own name fields, and a stray `_x000D_` carriage-return artifact in that sheet's one Wisconsin row is stripped). The 8 foreign zones (countries/continents FAF5 assigns import/export flows to or from) ship as a second, geometry-free reference asset: ORNL/FHWA publish no shape for them in any FAF5 distribution this builder found. The `county_geoid` crosswalk asset joins two official tables: the Census Bureau's county-to-CFS-area list and ORNL's CFS-area-to-FAF5-zone key. Only Connecticut's planning regions, which those tables predate, take a spatial largest-overlap fallback against TIGER/Line counties at the pinned vintage. The zone-to-county crosswalk section above gives the method and the measured split between the two; the limitations section covers Puerto Rico, the US Virgin Islands and the other territories, which FAF5's domestic zone geometry does not cover at all. Columns marked *Derived.* are computed by this catalog; every other value is as BTS published it.
The producer does not endorse this mirror.
