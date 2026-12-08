# Agent guide: MIRTA installations

One row for each point in the MIRTA layer "DoD Sites - Point". The file is
GeoParquet 1.1 with WKB points in OGC:CRS84, a `bbox` covering column and
zstd compression.

Data: `https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_installations/mirta_installations.parquet`

## Keys between the two MIRTA collections

No column joins a point in `mirta_installations` to its boundary in
[`mirta_ranges`](../mirta_ranges/AGENTS.md). `source_object_id` is the
OBJECTID of the row in its own layer. A join on `source_object_id` gives
737 pairs, and 0 of them have the same
site name.
<!-- claim-check: mirta-join-object-id
SELECT count(*) AS pairs, count(*) FILTER (WHERE lower(p.site_name) = lower(b.site_name)) AS same_name FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_installations/mirta_installations.parquet') p JOIN read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_ranges/mirta_ranges.parquet') b ON p.source_object_id = b.source_object_id HAVING pairs != 737 OR same_name != 0;
-->

Join on `site_name` or with a point-in-polygon test. Measured on the two
published files:

- **Name.** 726 of 737 distinct point names
  have an equal boundary name, with case ignored. 11 point
  names have no boundary. Examples: Boles System Annex, Bonito Lake System Annex, CSO Hunters Point Annex, CSO NS Treasure Island, CSO NSY Mare Island.
  95 of 821 distinct boundary names have no
  point. 34 of those 95 are US Army Reserve sites.
  All components: US Army Reserve 34, Army National Guard 18, US Navy 17, US Air Force 12, Air National Guard 4, US Army 3, US Marine Corps Reserve 3, US Navy Reserve 3, US Marine Corps 1.
- **Point in polygon.** 724 of 737 points
  are within one boundary or more. The join gives 752
  pairs, because boundaries overlap. 725 pairs have
  the same site name.
<!-- claim-check: mirta-join-name-match
WITH p AS (SELECT DISTINCT lower(site_name) AS k FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_installations/mirta_installations.parquet')), b AS (SELECT DISTINCT lower(site_name) AS k FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_ranges/mirta_ranges.parquet')) SELECT (SELECT count(*) FROM p) AS pts, (SELECT count(*) FROM b) AS poly, (SELECT count(*) FROM p JOIN b USING (k)) AS matched WHERE pts != 737 OR poly != 821 OR matched != 726;
-->
<!-- claim-check: mirta-join-boundary-only-top-component
WITH p AS (SELECT DISTINCT lower(site_name) AS k FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_installations/mirta_installations.parquet')), b AS (SELECT lower(site_name) AS k, min(component) AS component FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_ranges/mirta_ranges.parquet') GROUP BY 1) SELECT count(*) AS total, count(*) FILTER (WHERE component = 'US Army Reserve') AS top FROM b ANTI JOIN p USING (k) HAVING total != 95 OR top != 34;
-->
<!-- claim-check: mirta-join-point-in-polygon
SELECT count(*) AS pairs, count(DISTINCT p.source_object_id) AS points, count(*) FILTER (WHERE lower(p.site_name) = lower(b.site_name)) AS same_name FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_installations/mirta_installations.parquet') p JOIN read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_ranges/mirta_ranges.parquet') b ON ST_Within(p.geometry, b.geometry) HAVING pairs != 752 OR points != 724 OR same_name != 725;
-->

Join on the name:

```sql
SELECT i.site_name, i.state, r.area_km2
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_installations/mirta_installations.parquet') i
JOIN read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_ranges/mirta_ranges.parquet') r
  ON lower(i.site_name) = lower(r.site_name)
ORDER BY r.area_km2 DESC
LIMIT 10;
```

Join with a point-in-polygon test:

```sql
INSTALL spatial; LOAD spatial;
SELECT i.site_name, r.site_name AS boundary_name, r.area_km2
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_installations/mirta_installations.parquet') i
JOIN read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_ranges/mirta_ranges.parquet') r
  ON ST_Within(i.geometry, r.geometry)
ORDER BY i.site_name
LIMIT 10;
```

## County and state columns

`county_geoid` and `state_geoid` come from a point-in-polygon join to the
[us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json) county polygons of TIGER
2026. The build measured 737 of
737 points with a county, 0 with
no geometry, 0 outside all county polygons
and 0 in more than one polygon.
`mirta:county_spatial_join` in [collection.json](collection.json) holds
this report. `state_geoid` is the first two characters of `county_geoid`.

## Quirks a query will hit

- `operational_status` is NULL on 4 rows. Their
  `operational_status_code` is `excs`. The builder decodes the
  code with the coded-value domain that FeatureServer layer 0
  publishes for SITEOPERATIONALSTATUS, and the domain has no label
  for that code. Layer 1 publishes no domain.
<!-- claim-check: mirta-installations-status-null
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_installations/mirta_installations.parquet') WHERE operational_status IS NULL HAVING n != 4;
-->
- `component_code` is case-sensitive. Do not change its case before a
  comparison. Values with an upper-case letter in this file:
  `airNationalGuard`, `armyNationalGuard`.
- The three flag columns are true, false or NULL. 0 rows
  have a NULL flag in this file.
- `site_name` holds the name that the source gives. Rows with the name
  'Fort Cavazos': 1. Rows with the name 'Fort Hood':
  0. The [dataset proposal](https://github.com/portolan-sdi/portolan-data/issues/99) says:
  "The 2025 Army renames (e.g. Fort Cavazos back to Fort Hood) may lag in the source."
- `feature_name` equals `site_name` on all 737 rows.

## Recipes

Installations by component:

```sql
SELECT component, count(*) AS installations
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_installations/mirta_installations.parquet')
GROUP BY component ORDER BY installations DESC LIMIT 5;
```

Joint bases (11 rows):

```sql
SELECT site_name, component, state
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_installations/mirta_installations.parquet')
WHERE is_joint_base
ORDER BY site_name;
```

Installations by state:

```sql
SELECT state, count(*) AS installations
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_installations/mirta_installations.parquet')
GROUP BY state ORDER BY installations DESC LIMIT 5;
```

Result:

| State | Installations |
|---|---:|
| CA | 79 |
| VA | 43 |
| FL | 39 |
| HI | 34 |
| AL | 30 |

## How this file was built

`tools/build_mirta.py` reads each row of FeatureServer layer 0
(`https://services7.arcgis.com/n1YM8pTrFmm7L4hs/ArcGIS/rest/services/mirta/FeatureServer/0`). It decodes `component_code` and
`operational_status_code` with the coded-value domains of that layer,
converts the three yes/no/tbd flags to booleans, adds the county columns,
and sorts the rows with `gpio sort hilbert`.

The builder drops these source columns. The number after each name is the count of rows, of 737, with a value other than NULL, blank text or "na": SE_ANNO_CAD_DATA 0, FEATUREDESCRIPTION 0, MEDIAID 0, MIRTALOCATIONSIDPK 0, SDSID 5.

The PMTiles layer is `installations`. It has 9
attributes: `component`, `component_code`, `county_geoid`, `is_firrma_site`, `is_joint_base`, `operational_status`, `operational_status_code`, `site_name`, `state`.
