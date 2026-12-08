# FAF5 zones

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/collection.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)

The 132 domestic zones of the [Freight Analysis Framework, version
5](https://faf.ornl.gov/faf5/) (FAF5), with a county crosswalk, a table of the foreign
zone codes and a copy that adds outbound flow totals. The [NTAD item
record](https://www.arcgis.com/sharing/rest/content/items/539fdab88ee74e38b28959494965ace2?f=json) for the layer states: "The 2017 Commodity Flow
Survey (CFS) contains 132 zones for U.S. domestic regions, which are
directly carried over to the geography definitions for the FAF
(Version 5) Regions." `faf_zone` is the join key for `faf5_flows`. The
`faf5_network` guide gives the join for that collection. The [agent
guide](AGENTS.md) has the keys, the quirks and tested queries.

## Zone-to-county crosswalk

The `crosswalk` asset gives one zone for each of 3,144
TIGER/Line counties. `crosswalk_source` tells how the builder found the
zone.

- `official`, 3,135 rows. The builder joins two published
  tables. The Census Bureau [county list](https://www2.census.gov/programs-surveys/cfs/technical-documentation/geographies/list2022.xlsx)
  (sheet `CFSAreas`, column `CFS17_AREA`) gives the 2017 CFS area code
  of each county. The ORNL [CFS area to FAF5 zone
  key](https://faf.ornl.gov/faf5/data/CFS%20area%20code%20-%20FAF5%20zone%20id.xlsx) gives the zone of each area code. For 2 Alaska rows the county list gives no 2017 area code. The builder gives zone 020 and the `official` label.
- `spatial-fallback`, 9 rows. The county list has no
  row for the county. The builder takes the zone polygon that covers
  the largest part of the county area. All 9 have state FIPS code 09. No published
  table supports these rows.

`coverage_pct` is the percent of the county area inside that polygon.
During the build, the builder also found the largest-overlap polygon
for each `official` row. It was the same zone for 3,135
rows and a different zone for 0. 18
rows have a `coverage_pct` below 90: 17 rows with `official` and state FIPS code 12 and 1 row with `spatial-fallback` and state FIPS code 09. The lowest is
69.7% (Pinellas County, 12103). For an `official` row
the value is a check only, because the zone comes from the tables.

91 of the 3,235 TIGER/Line counties
have no row: 5 in American Samoa, 1 in Guam, 4 in the Northern Mariana Islands, 78 in Puerto Rico and 3 in the US Virgin Islands. They have no row in the county list and
overlap no zone polygon.
<!-- claim-check: faf5-zones-crosswalk-matched
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/faf5_zones_county_crosswalk.parquet') HAVING n != 3144;
-->
<!-- claim-check: faf5-zones-crosswalk-source-split
SELECT crosswalk_source, count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/faf5_zones_county_crosswalk.parquet') GROUP BY crosswalk_source HAVING (crosswalk_source = 'official' AND n != 3135) OR (crosswalk_source = 'spatial-fallback' AND n != 9);
-->
<!-- claim-check: faf5-zones-crosswalk-low-coverage
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/faf5_zones_county_crosswalk.parquet') WHERE coverage_pct < 90 HAVING n != 18;
-->

## Foreign zones

`faf5_flows` uses 8 foreign zone codes in
`fr_orig` and `fr_dest`: 801 Canada, 802 Mexico, 803 Rest of Americas, 804 Europe, 805 Africa, 806 SW & Central Asia, 807 Eastern Asia, 808 SE Asia & Oceania. The NTAD Regions layer has no polygon for these codes, so the `foreign-zones` asset is a table with no geometry.

## Quick Start

```sql
INSTALL spatial; LOAD spatial;
SELECT faf_zone, faf_zone_name, outbound_value_latest, growth_pct_2050
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/faf5_zones_flows_joined.parquet')
ORDER BY outbound_value_latest DESC LIMIT 10;
```

## Suggested uses

- Draw `faf5_flows` origins and destinations on a map: join `dms_orig`
  or `dms_dest` to `faf_zone`.
- Sum county data to zones with the `crosswalk` asset. In this catalog,
  `economy/qcew_county` has a `geoid` column that its schema joins to
  the TIGER/Line county GEOID.

## Limitations

- The flow columns on the flows-joined asset are FAF5 estimates. See
  `faf5_flows`.
- `land_area_sqm` and `water_area_sqm` are not zone areas. Their sum is
  less than half of the polygon area for 123 of 132
  zones. Compute an area from `geometry`.
- (`intptlon`, `intptlat`) is inside the zone polygon for
  132 of 132 zones.
- The collection bbox is [-179.2311, 18.8655, 179.8597,
  71.4398] (lon/lat). Zone 020 has vertices on both sides of the antimeridian, so the box covers almost all longitudes.
<!-- claim-check: faf5-zones-area-and-point-columns
INSTALL spatial; LOAD spatial; SELECT count(*) FILTER (WHERE land_area_sqm + water_area_sqm < 0.5 * ST_Area(ST_Transform(geometry, 'EPSG:4326', 'EPSG:6933', always_xy := true))) AS small, count(*) FILTER (WHERE ST_Contains(geometry, ST_Point(intptlon, intptlat))) AS inside FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/faf5_zones.parquet') HAVING small != 123 OR inside != 132;
-->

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
| `faf_zone` | string | FAF5 domestic zone code, 3 characters (011 to 560). Primary key. |
| `faf_zone_name` | string | Long description of the zone from the "FAF Zone (Domestic)" sheet of FAF5_metadata.xlsx. |
| `faf_zone_name_short` | string | Short description from the same sheet. |
| `cfs_area_name` | string | NTAD `CFS17_NAME`. It equals faf_zone_name for 117 of 132 zones. |
| `sample_county_geoid` | string | NTAD `GEOID`. It is one value for each zone, not the list of counties in the zone. The crosswalk asset has a county with this GEOID in this zone for 129 of 132 zones and no row with this GEOID for 3. |
| `land_area_sqm` | int64 | NTAD `ALAND`, square meters. It is not the land area of the zone: land_area_sqm + water_area_sqm is less than half of the polygon area for 123 of 132 zones. |
| `water_area_sqm` | int64 | NTAD `AWATER`, square meters. The caution on land_area_sqm applies. |
| `intptlat` | double | NTAD `INTPTLAT`, decimal degrees. The point (intptlon, intptlat) is inside the zone polygon for 132 of 132 zones. The faf5_flows line assets use it as a line end. |
| `intptlon` | double | NTAD `INTPTLON`, decimal degrees. |
| `geometry` | geometry | Zone polygon, OGC:CRS84, from the NTAD feature service. |
| `bbox` | struct | Derived. GeoParquet 1.1 bounding-box covering column. |

Generated from `table:columns` in [collection.json](collection.json); see
the [agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Outbound freight value (default) | Fill from pale pink to dark magenta by `outbound_value_latest` (2024), in five classes with breaks at the 20th, 40th, 60th and 80th percentiles. |
| Growth to 2050 | Fill from plum to teal by `growth_pct_2050`, the percent change in outbound value from 2024 to 2050, in five classes with breaks at the 20th, 40th, 60th and 80th percentiles. The values run from +0.5 to +145.1. No zone has a negative value. |
| Dominant outbound commodity | One color for each `dominant_commodity_code`, the SCTG2 commodity with the largest outbound value in 2024. |

## Source and license

Producer: [Bureau of Transportation Statistics](https://www.bts.gov/), [Oak Ridge National Laboratory](https://faf.ornl.gov/faf5/).
Original source: [FHWA/BTS Freight Analysis Framework, version 5 (FAF5) Regions](https://www.arcgis.com/home/item.html?id=539fdab88ee74e38b28959494965ace2).
- [FAF5_metadata.xlsx (domestic and foreign zone code lists)](https://faf.ornl.gov/faf5/data/FAF5_metadata.xlsx)
- [FAF5 program page (Oak Ridge National Laboratory)](https://faf.ornl.gov/faf5/)
- [FAF5 User Guide (PDF)](https://www.bts.gov/sites/bts.dot.gov/files/2021-02/FAF5-User-Guide.pdf)

License: [Public domain (US government work)](https://www.arcgis.com/home/item.html?id=539fdab88ee74e38b28959494965ace2). The [NTAD item record](https://www.arcgis.com/sharing/rest/content/items/539fdab88ee74e38b28959494965ace2?f=json) for this layer states: "This NTAD dataset is a work of the United States government as defined in 17 U.S.C. § 101 and as such are not protected by any U.S. copyrights. This work is available for unrestricted public use." The accessInformation field of the same record reads: "Acknowledgment of the Federal Highway Administration (FHWA), the US Census Bureau, the Office Of Management and Budget (OMB), and the Bureau of Transportation Statistics (BTS) [distributor]." The attribution line of this collection follows it.

Attribution: *Federal Highway Administration (FHWA), US Census Bureau, Office of Management and Budget (OMB), and Bureau of Transportation Statistics (BTS) [distributor], Freight Analysis Framework, version 5 (FAF5)*

Cite as: *U.S. Department of Transportation, Bureau of Transportation Statistics and Federal Highway Administration, Freight Analysis Framework, version 5 (FAF5), National Transportation Atlas Database. https://faf.ornl.gov/faf5/*

Changes from the source: the zone polygons come from the NTAD Regions feature service. `FAF_Zone` becomes `faf_zone` and the other NTAD columns get snake_case names. The zone names come from the "FAF Zone (Domestic)" sheet of FAF5_metadata.xlsx, and the builder removes the text `_x000D_` from a name. The foreign zone codes ship as a table with no geometry. The county crosswalk and the flows-joined copy are derived assets. Columns marked *Derived.* are computed by this catalog; every other value is as BTS published it.
The producer does not endorse this mirror.
