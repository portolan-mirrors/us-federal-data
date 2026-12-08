# Agent guide: MIRTA site boundaries

One row for each polygon in the MIRTA layer "DoD Sites - Boundary". The id
`mirta_ranges` is a path name. The file holds the boundary of each site in
the layer, not only the ranges. The file is GeoParquet 1.1 with WKB
polygons and multipolygons in OGC:CRS84, a `bbox` covering column and zstd
compression.

Data: `https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_ranges/mirta_ranges.parquet`

## Keys

No column joins a boundary here to its point in `mirta_installations`.
Join on `site_name` or with a point-in-polygon test. The measured match
counts and the join queries are in
[Keys between the two MIRTA collections](../mirta_installations/AGENTS.md#keys-between-the-two-mirta-collections).

## No county_geoid on this collection

A boundary can intersect more than one county, and one `county_geoid`
column cannot hold more than one county. This collection has no
`county_geoid` and no county crosswalk file. Use the county recipe in
[Recipes](#recipes).

## Quirks a query will hit

- 73 polygons were invalid in the source. The builder repaired
  them with a zero-width buffer before it computed `area_km2`, so those
  polygons differ from the source polygons.
- `operational_status` is NULL on 4 rows, and
  `component_code` is case-sensitive. The
  [`mirta_installations` guide](../mirta_installations/AGENTS.md#quirks-a-query-will-hit)
  explains both quirks.
<!-- claim-check: mirta-ranges-status-null
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_ranges/mirta_ranges.parquet') WHERE operational_status IS NULL HAVING n != 4;
-->
- 4 site names have more than one row:
  Joint Base McGuire-Dix-Lakehurst, MCRD San Diego, NG Camp Fogarty Tng Site, NG MTA Limestone Hills. For 3 of them
  (MCRD San Diego, NG Camp Fogarty Tng Site, NG MTA Limestone Hills) the rows are equal in each column but
  `source_object_id`. For 1 (Joint Base McGuire-Dix-Lakehurst) the rows
  differ. The builder keeps each row of the source.
<!-- claim-check: mirta-ranges-multi-row-names
SELECT count(*) AS n FROM (SELECT lower(site_name) FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_ranges/mirta_ranges.parquet') GROUP BY 1 HAVING count(*) > 1) HAVING n != 4;
-->
- `area_km2` is computed in EPSG:6933, an equal-area projection. The
  source columns Shape__Area and Shape__Length are dropped. The layer
  gives their units as esriDecimalDegrees.

## Recipes

The five largest boundaries (the README shows the result):

```sql
SELECT site_name, component, round(area_km2) AS area_km2
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_ranges/mirta_ranges.parquet')
ORDER BY area_km2 DESC LIMIT 5;
```

Boundary area by component:

```sql
SELECT component, round(sum(area_km2)) AS total_km2
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_ranges/mirta_ranges.parquet')
GROUP BY component ORDER BY total_km2 DESC;
```

Joint-base boundaries (15 rows):

```sql
SELECT site_name, round(area_km2) AS area_km2
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_ranges/mirta_ranges.parquet')
WHERE is_joint_base
ORDER BY area_km2 DESC;
```

Counties that each boundary intersects. The query reads the
2026 TIGER county file that
[us-census-tiger](https://parquetry.geomermaids.com/census/catalog/tiger-2026-substategeo/county/collection.json) publishes. The county file
declares NAD83 (EPSG:4269) and this collection declares OGC:CRS84. DuckDB
does not compare geometries with different declared CRS values.
`ST_SetCRS` changes the declared CRS of the county geometry and moves no
coordinate, so the join treats the two datums as equal:

```sql
INSTALL spatial; LOAD spatial;
SELECT r.site_name, c.GEOID AS county_geoid, c.NAMELSAD AS county
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_ranges/mirta_ranges.parquet') r
JOIN read_parquet('https://parquetry.geomermaids.com/census/tiger/2026/substategeo/county.parquet') c
  ON ST_Intersects(r.geometry, ST_SetCRS(c.geometry, 'OGC:CRS84'))
ORDER BY r.site_name, county_geoid;
```

## How this file was built

`tools/build_mirta.py` reads each row of FeatureServer layer 1
(`https://services7.arcgis.com/n1YM8pTrFmm7L4hs/ArcGIS/rest/services/mirta/FeatureServer/1`). It makes the changes that the
[`mirta_installations` guide](../mirta_installations/AGENTS.md#how-this-file-was-built)
lists, with the coded-value domains of layer 0 and without the county
columns. It also repairs invalid polygons and computes `area_km2`.

The builder drops these source columns. The number after each name is the count of rows, of 825, with a value other than NULL, blank text or "na": SE_ANNO_CAD_DATA 0, FEATUREDESCRIPTION 0, MEDIAID 0, MIRTALOCATIONSIDPK 0, SDSID 623, Shape__Area 825, Shape__Length 825.

The PMTiles layer is `ranges`. It has 8 attributes:
`area_km2`, `component`, `component_code`, `is_joint_base`, `operational_status`, `operational_status_code`, `site_name`, `state`.
