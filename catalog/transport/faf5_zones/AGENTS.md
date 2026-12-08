# Agent guide: FAF5 zones

| Asset | File |
|---|---|
| Zones (polygons) | `https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/faf5_zones.parquet` |
| Zones with flow totals (polygons) | `https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/faf5_zones_flows_joined.parquet` |
| County crosswalk (table) | `https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/faf5_zones_county_crosswalk.parquet` |
| Foreign zone codes (table) | `https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/faf5_foreign_zones.parquet` |

The polygon files are GeoParquet 1.1 in OGC:CRS84.

## Keys

| Column | Use |
|---|---|
| `faf_zone` | Zone code, 3 characters. Primary key of both polygon files. `faf5_flows.dms_orig` and `dms_dest` join to it. `faf5_network.faf_zone` names the same zones. See that guide for the join. |
| `county_geoid` (crosswalk) | TIGER/Line county GEOID. One row for each county, many counties for each zone. The README section "Zone-to-county crosswalk" gives the method: 3,135 rows from two published tables and 9 rows from a spatial fallback. |

## Derived columns on the flows-joined file

| Column | Meaning |
|---|---|
| `outbound_value_latest` | Sum of `value` for 2024 over all faf5_flows rows with `dms_orig` equal to this zone: domestic, import and export rows together. Million 2017-constant dollars. |
| `outbound_tons_latest` | Sum of `tons` for 2024 over the same rows. Thousand tons. |
| `outbound_value_2050` | Sum of `value` for 2050 over the same rows. Million 2017-constant dollars. |
| `dominant_commodity_code` | The `sctg2` code with the largest 2024 `value` sum in those rows. |
| `dominant_commodity_name` | The `sctg2_description` of that code. |
| `growth_pct_2050` | Percent change from outbound_value_latest to outbound_value_2050, one decimal. |

## Quirks a query will hit

- The flow columns are on `faf5_zones_flows_joined.parquet` only.
  `faf5_zones.parquet` does not have them.
- The outbound totals include import and export rows. For an import,
  `dms_orig` is the zone where the goods enter the United States (see
  the `faf5_flows` guide).
- `crosswalk_source = 'spatial-fallback'` marks the 9
  rows with no published table behind them.
- 91 TIGER/Line counties have no crosswalk row. The
  README section "Zone-to-county crosswalk" lists them by area.
- `land_area_sqm` and `water_area_sqm` are not zone areas. The README
  section "Limitations" gives the measured counts.
- The foreign zone codes are not in the polygon files.

## Recipes

Top zones by outbound freight value, 2024, million 2017-constant
dollars:

```sql
INSTALL spatial; LOAD spatial;
SELECT faf_zone, faf_zone_name, round(outbound_value_latest) AS value_m
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/faf5_zones_flows_joined.parquet')
ORDER BY outbound_value_latest DESC LIMIT 5;
```

Result:

| faf_zone | faf_zone_name | value_m |
|---|---|---:|
| 061 | Los Angeles-Long Beach, CA  CFS Area | 1,324,983 |
| 171 | Chicago-Naperville, IL-IN-WI  CFS Area (IL Part) | 814,595 |
| 486 | Houston-The Woodlands, TX  CFS Area | 678,440 |
| 489 | Remainder of Texas | 606,014 |
| 484 | Dallas-Fort Worth, TX-OK  CFS Area (TX Part) | 596,719 |

The counties of one zone:

```sql
SELECT county_geoid, county_name, crosswalk_source, coverage_pct
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/faf5_zones_county_crosswalk.parquet')
WHERE faf_zone = '489'
ORDER BY county_geoid LIMIT 5;
```

Outbound value of the zone of each county:

```sql
INSTALL spatial; LOAD spatial;
SELECT c.county_geoid, c.faf_zone, z.outbound_value_latest
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/faf5_zones_county_crosswalk.parquet') c
JOIN read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/faf5_zones_flows_joined.parquet') z
  ON c.faf_zone = z.faf_zone
ORDER BY c.county_geoid LIMIT 10;
```

## How the files are built

`tools/build_faf5.py` reads all 132 features from the NTAD Regions
feature service in one GeoJSON request. It takes the zone names from
the "FAF Zone (Domestic)" sheet of FAF5_metadata.xlsx. It makes the
crosswalk as the README section "Zone-to-county crosswalk" describes.
It joins the polygons to sums over the FAF5 regional database CSV for
the flows-joined file. `gpio sort hilbert --add-bbox
--geoparquet-version 1.1 --compression zstd` writes each polygon file.

## Related collections

- `transport/faf5_flows`: the flow table that uses these zone codes.
- `transport/faf5_network`: the highway network, with a `faf_zone`
  column.
- [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json): the
  `county` layer that gives `county_geoid` and `county_name`.
