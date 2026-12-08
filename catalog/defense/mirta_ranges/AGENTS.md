# Agent guide: MIRTA ranges

Polygons, one row per DoD installation/range/training-area boundary
MIRTA's "DoD Sites - Boundary" layer carries (825 rows,
FY2024 release). GeoParquet 1.1, WKB (Multi)Polygon geometry in
OGC:CRS84, a `bbox` covering column, Hilbert-sorted, zstd. Public domain
(US government work); see [metadata.yaml](https://github.com/portolan-mirrors/us-federal-data/blob/main/catalog/defense/mirta_ranges/.portolan/metadata.yaml) for
the separate CC BY 4.0 fact about a different, decommissioned
Esri-hosted copy of this dataset.

Data: `https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_ranges/mirta_ranges.parquet`

## Keys between the two MIRTA collections

MIRTA ships no column that reliably joins a point in
`mirta_installations` to its boundary in `mirta_ranges`. Two columns look
like identifiers and are not: `MIRTALOCATIONSIDPK` ("Primary Key
Identifier") is blank on every one of the 737 point rows and
every one of the 825 boundary rows in this release; `SDSID`
(a GUID) is NULL on nearly every row of both. `OBJECTID` is present and
unique within each layer, but it is an Esri service-internal row id with
no guarantee of stability across a future release, and the two layers do
not share it.

The best available join is `site_name`, measured directly against this
release:

- **Name match**: 726 of 737 unique
  point site names (98.5%)
  have an exact (case-insensitive) match among
  821 unique boundary site names.
  11 point name(s) have no boundary counterpart
  (examples: boles system annex, bonito lake system annex, cso hunters point annex, cso ns treasure island, cso nsy mare island), and
  95 boundary name(s) have no point counterpart
  (examples: 1lt john a fera usarc, 1sg robert l kuhn usarc, bristol county usarc, butte usarc, cecil field nadep) -- mostly Army
  Reserve centers and similar sites MIRTA maps as a boundary with no
  matching point.
- **Spatial join**: a point-in-polygon join independently matches
  724 of 737 distinct point rows
  to at least one boundary, as 752
  point-boundary pairs (752 exceeds
  724 because some points sit inside more than
  one overlapping boundary); 725 of those
  point-boundary pairs share the point's own `site_name`, consistent with
  the name-based join above.

A query joining the two collections should use `site_name` (exact,
case-insensitive match) or a point-in-polygon spatial join -- never
`OBJECTID`, `MIRTALOCATIONSIDPK` or `SDSID`.


## No county_geoid on this collection

Unlike a point, a MIRTA boundary often spans more than one county: the
five largest boundaries in this release alone cover thousands of square
kilometers each --

| Site | Area (km2) |
|---|---:|
| Nevada Test and Training Range | 11,700 |
| White Sands Missile Range | 9,191 |
| Fort Wainwright | 6,439 |
| Naval Air Weapons Station China Lake | 4,621 |
| Fort Bliss | 4,521 |

-- and a county-keyed table expects one `county_geoid` per row. Picking
the county that happens to contain a polygon's centroid would silently
misrepresent a multi-county range as a single-county site, and this
catalog's own convention (`catalog/AGENTS.md`) is a measured join, never
an invented one. This collection skips `county_geoid` rather than
fabricate it. The correct join is many-to-many (one range to every county
it overlaps), which needs a crosswalk table, not a single column; no
collection in this catalog has built that pattern yet. Do it yourself,
locally, with a spatial overlay against
[us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json) counties -- the recipe below.

## Quirks a query will hit

- **73 polygon(s)** in this release arrived topologically
  invalid (self-intersections) and were repaired with a zero-width
  buffer before this file was written. The repair can change a
  polygon's exact vertices at the self-intersection; it does not change
  which site a polygon represents.
- **4 row(s)** carry `operational_status_code = 'excs'`,
  absent from the point layer's published domain, which this builder
  also uses to decode the boundary layer (the boundary layer's own
  FeatureServer field publishes no coded-value domain at all);
  `operational_status` is NULL for these rows (see the installations
  collection's AGENTS.md for the same quirk on the point layer).
- **4 site name(s)** have more than one boundary row in this
  release. Some are legitimate multi-part sites (Joint Base
  McGuire-Dix-Lakehurst's two rows have different measured areas, one
  per component installation); at least three (MCRD San Diego, NG Camp
  Fogarty Tng Site, NG MTA Limestone Hills) are byte-identical duplicate
  rows in the source. This catalog mirrors the source as published,
  including the duplicates, rather than silently deduplicating it.
- `area_km2` is computed in EPSG:6933 (a global equal-area projection),
  not the source's own `Shape__Area` (dropped): that column is in the
  service's storage spatial reference, degrees, which is not an area
  unit at all.
- `component_code` is case-significant (`armyNationalGuard`, not
  `armynationalguard`).

## Recipes (all run against this release's output)

The five largest boundaries:

```sql
SELECT site_name, component, round(area_km2) AS area_km2
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_ranges/mirta_ranges.parquet')
ORDER BY area_km2 DESC LIMIT 5;
```

Result:

| Site | Area (km2) |
|---|---:|
| Nevada Test and Training Range | 11,700 |
| White Sands Missile Range | 9,191 |
| Fort Wainwright | 6,439 |
| Naval Air Weapons Station China Lake | 4,621 |
| Fort Bliss | 4,521 |

Boundary area by component:

```sql
SELECT component, round(sum(area_km2)) AS total_km2
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_ranges/mirta_ranges.parquet')
GROUP BY component ORDER BY total_km2 DESC;
```

Joint-base boundaries:

```sql
SELECT site_name, round(area_km2) AS area_km2
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_ranges/mirta_ranges.parquet')
WHERE is_joint_base
ORDER BY area_km2 DESC;
```

Result: 15 joint-base boundary row(s).

Cross-collection recipe: ranges overlapping counties, joined to the 2026
TIGER county file that
[us-census-tiger](https://parquetry.geomermaids.com/census/catalog/tiger-2026-substategeo/county/collection.json)
publishes. This catalog publishes no pre-joined table; see "No
county_geoid" above. The county file declares NAD83 (EPSG:4269) and this
collection declares OGC:CRS84, and DuckDB refuses to compare the two.
`ST_SetCRS` relabels the county geometry without moving a coordinate, so
the join treats the two datums as equal:

```sql
INSTALL spatial; LOAD spatial;
SELECT r.site_name, c.GEOID AS county_geoid, c.NAMELSAD AS county
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_ranges/mirta_ranges.parquet') r
JOIN read_parquet('https://parquetry.geomermaids.com/census/tiger/2026/substategeo/county.parquet') c
  ON ST_Intersects(r.geometry, ST_SetCRS(c.geometry, 'OGC:CRS84'))
ORDER BY r.site_name, county_geoid;
```

## How this file was built

`tools/build_mirta.py` queries both MIRTA FeatureServer layers directly
(`https://services7.arcgis.com/n1YM8pTrFmm7L4hs/ArcGIS/rest/services/mirta/FeatureServer/1` for this collection), decodes `component_code`/
`operational_status_code` against the layer's own published coded-value
domains, repairs invalid geometry with a zero-width buffer, computes
`area_km2` in EPSG:6933, then runs `gpio sort hilbert --add-bbox
--geoparquet-version 1.1 --compression zstd`. Tiling:

```
tylertoo tiles mirta_ranges.parquet mirta_ranges.pmtiles --layer-name ranges --max-zoom auto:12 --name "MIRTA ranges" --description "DoD installation, range and training-area boundaries from MIRTA, by component, operational status and area" --attribution "DoD DISDI MIRTA (public domain)" --collapse --polygon-visibility 0 --include-property site_name --include-property component_code --include-property component --include-property operational_status_code --include-property operational_status --include-property is_joint_base --include-property area_km2 --include-property state
```

## Related collections

- [`defense/mirta_installations`](../mirta_installations/AGENTS.md): the
  matching point locations, same release, no shared ID (see Keys above).
- [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json): the overlay target for the
  local cross-collection recipe above.
