# Agent guide: FAF5 zones

Polygons, 132 domestic zones, 2017 Commodity Flow Survey
geography. GeoParquet 1.1, OGC:CRS84, Hilbert-sorted, zstd. Public
domain.

Data: `https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/faf5_zones.parquet`
Flows-joined (what the map styles use): `https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/faf5_zones_flows_joined.parquet`
Crosswalk: `https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/faf5_zones_county_crosswalk.parquet`
Foreign zones (no geometry): `https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/faf5_foreign_zones.parquet`

## Keys

| Column | Use |
|---|---|
| `faf_zone` | 3-digit FAF5 domestic zone code. Primary key here; the join target for `faf5_flows.dms_orig`/`dms_dest` and `faf5_network.faf_zone`. |
| `county_geoid` (crosswalk asset) | 5-digit TIGER/Line county GEOID; joins many-to-one to `faf_zone`, from publisher-authored tables for 3135 counties and a spatial fallback for Connecticut's 9 planning regions (see Quirks). |

## Official sources for the crosswalk

- ORNL's own CFS-area-code-to-FAF5-zone-id key, linked from the live
  FAF5 page: https://faf.ornl.gov/faf5/data/CFS%20area%20code%20-%20FAF5%20zone%20id.xlsx
- The Census Bureau's own county-to-CFS-metro-area list (sheet
  `CFSAreas`, columns `CFS17_AREA` composed with the key above):
  https://www2.census.gov/programs-surveys/cfs/technical-documentation/geographies/list2022.xlsx

BTS's "FAF5 Experimental County-Level Estimates" product
(https://www.bts.gov/faf/county) is a different product (county-level
flow *estimates*) and its download page 403s every automated client --
a site-wide bot block, not evidence no official crosswalk exists.

## Quirks a query will hit

- **Connecticut is the one genuinely shaky spot.** The official tables
  above enumerate the legacy 8 Connecticut counties (2017-CFS vintage);
  the TIGER vintage this catalog pins ships Connecticut's 9 planning
  regions instead (effective 2022 -- the same quirk documented
  catalog-wide, e.g. `economy/qcew_county`'s AGENTS.md). Those 9 rows
  have no official-table row and fall back to this builder's own
  spatial largest-overlap derivation (`crosswalk_source =
  'spatial-fallback'`).
- **No territory coverage.** 91 TIGER
  counties overlap zero FAF5 zone polygons (20 shown of
  91):
- 60010 Eastern District
- 60020 Manu'a District
- 60030 Rose Island
- 60040 Swains Island
- 60050 Western District
- 66010 Guam
- 69085 Northern Islands Municipality
- 69100 Rota Municipality
- 69110 Saipan Municipality
- 69120 Tinian Municipality
- 72001 Adjuntas Municipio
- 72003 Aguada Municipio
- 72005 Aguadilla Municipio
- 72007 Aguas Buenas Municipio
- 72009 Aibonito Municipio
- 72011 Añasco Municipio
- 72013 Arecibo Municipio
- 72015 Arroyo Municipio
- 72017 Barceloneta Municipio
- 72019 Barranquitas Municipio
- **18 counties'** zone has
  under 90% *spatial* coverage (measured against `coverage_pct`), 17 of
  them Florida coastal counties whose TIGER polygon includes water area
  the FAF5 zone polygon excludes -- low coverage there does not mean a
  wrong zone: every one of those 17 is an `official`-sourced row that
  also agrees with the spatial method. The 18th is the one Connecticut
  `spatial-fallback` row below 90%, which has no official source to
  cross-check against.
- `outbound_value_latest`/`outbound_tons_latest`/`growth_pct_2050`/
  `dominant_commodity_code` live only on the **flows-joined** asset, not
  the plain `faf5_zones.parquet`; they are this builder's own aggregate
  of `faf5_flows`, summed across every commodity and mode with
  `dms_orig` equal to this zone (which includes the entry leg of an
  import and the domestic leg of an export, not only purely domestic
  trade_type=1 flows) -- a derived convention, not a FAF5-published
  column.
- The 8 foreign zone codes (801-808) never appear in this collection's
  polygon data at all; they are a separate, geometry-free reference
  table.

## Recipes (all run against this release's output)

Top zones by outbound freight value:

```sql
INSTALL spatial; LOAD spatial;
SELECT faf_zone, faf_zone_name, outbound_value_latest
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/faf5_zones_flows_joined.parquet')
ORDER BY outbound_value_latest DESC LIMIT 5;
```

Result:

| Zone | Outbound value (2024, $M) |
|---|---:|
| Los Angeles-Long Beach, CA  CFS Area | 1,324,983 |
| Chicago-Naperville, IL-IN-WI  CFS Area (IL Part) | 814,595 |
| Houston-The Woodlands, TX  CFS Area | 678,440 |
| Remainder of Texas | 606,014 |
| Dallas-Fort Worth, TX-OK  CFS Area (TX Part) | 596,719 |

Every TIGER county in one FAF5 zone:

```sql
SELECT county_geoid, county_name, coverage_pct
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/faf5_zones_county_crosswalk.parquet')
WHERE faf_zone = '129'
ORDER BY coverage_pct DESC;
```

Zones a county-level dataset elsewhere in this catalog can join through:

```sql
INSTALL spatial; LOAD spatial;
SELECT c.county_geoid, c.faf_zone, z.outbound_value_latest
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/faf5_zones_county_crosswalk.parquet') c
JOIN read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/faf5_zones_flows_joined.parquet') z
  ON c.faf_zone = z.faf_zone
LIMIT 10;
```

## How this file was built

`tools/build_faf5.py` queries BTS's live NTAD "Regions" ArcGIS feature
service for all 132 domestic zone features (`f=geojson`,
`resultRecordCount=2000`, one request), decodes `faf_zone_name`/
`faf_zone_name_short` from ORNL's own FAF5_metadata.xlsx rather than the
service's own name fields, then runs `gpio sort hilbert --add-bbox
--geoparquet-version 1.1 --compression zstd`. The county crosswalk comes
from `geopandas.overlay(counties, zones, how="intersection")` in
EPSG:6933 (world equal-area), taking the largest-intersection zone per
county. The flows-joined copy merges this collection's zones onto
`faf5_flows`' own outbound aggregates (see that collection's AGENTS.md)
and is written and tiled the same way, with `--no-collapse` (full-US
polygon coverage, the same override economy/qcew_county uses).

## Related collections

- `transport/faf5_flows` (built, same catalog): the zone-to-zone flow
  table this collection's `faf_zone` keys.
- `transport/faf5_network` (built, same catalog): the highway network,
  whose `faf_zone` column also keys to this collection's `faf_zone`.
- [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json): the
  `county` geometry the crosswalk asset is derived against.
