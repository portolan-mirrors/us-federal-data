# Agent guide: MIRTA installations

Points, one row per DoD installation site MIRTA's "DoD Sites - Point"
layer carries (737 rows, FY2024 release). GeoParquet
1.1, WKB point geometry in OGC:CRS84, a `bbox` covering column,
Hilbert-sorted, zstd. Public domain (US government work); see
[metadata.yaml](.portolan/metadata.yaml) for the separate CC BY 4.0 fact
about a different, decommissioned Esri-hosted copy of this dataset.

Data: `https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_installations/mirta_installations.parquet`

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
  752 of 737 point rows to at
  least one boundary (752 exceeds
  737 because some points sit inside more than one
  overlapping boundary); 725 of those spatial
  matches share the point's own `site_name`, consistent with the
  name-based join above.

A query joining the two collections should use `site_name` (exact,
case-insensitive match) or a point-in-polygon spatial join -- never
`OBJECTID`, `MIRTALOCATIONSIDPK` or `SDSID`.


## County and state join (TIGER spatial join)

`county_geoid` and `state_geoid` come from a point-in-polygon spatial
join against US Census TIGER county geometry
(`tools/lib/tiger_join.py`'s `spatial_join`), at this catalog's pinned
TIGER vintage (2026), measured directly
against this release: 737 of
737 points matched a TIGER county
(0 point(s) had no geometry to join,
0 fell outside every county
polygon,
and 0 matched more than one polygon --
this builder keeps the first match for those). `county_geoid` joins
directly to [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json) and to any other
GEOID-keyed collection in this catalog pinned to the same vintage
(`economy/qcew_county`, `economy/bea_regional_accounts`).
`mirta_ranges` carries no equivalent column; see that collection's own
AGENTS.md for why a polygon-to-county join needs a crosswalk, not a
single column.

## Quirks a query will hit

- **4 row(s)** carry `operational_status_code = 'excs'`,
  which is not in the FeatureServer layer's own published coded-value
  domain (`act`, `care`, `clsd`, `disp`, `envh`, `semi`, `tba`).
  `operational_status` is NULL for these rows rather than a guessed
  label.
- `ISJOINTBASE`/`ISFIRRMASITE`/`ISCUI` mix casing in the raw source
  ("No" and "no" for the same value); this builder lowercases all three
  before converting to a nullable boolean (`tbd` becomes NULL, not
  false). A query filtering on the *raw* FeatureServer export directly
  (bypassing this catalog) needs a case-insensitive comparison; this
  collection's own `is_joint_base`/`is_firrma_site`/`is_cui` columns do
  not.
- 2025 Army base renames may lag in the source: measured directly,
  1 row(s) in this release carry `site_name = 'Fort Cavazos'`
  and 0 carry `'Fort Hood'`. This collection reproduces whatever
  name the source carries as of each build, without editorializing.
- `component_code` is case-significant (`armyNationalGuard`, not
  `armynationalguard`); do not lowercase it before comparing to the
  values in the Quirks recipes below.
- No installation in this release carries `component_code` `ussf`
  (Space Force) or `uscg` (Coast Guard), though both codes exist in the
  FeatureServer's own domain -- a measured absence in this release, not
  a limitation of this catalog's schema.
- `county_geoid` is not yet a column here. A spatial join against
  [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json) counties is planned (the
  `economy/qcew_county` and `economy/bea_regional_accounts` collections
  in this same catalog already use `tools/lib/tiger_join.py` for a
  GEOID-keyed join; MIRTA's points need a point-in-polygon spatial join
  instead, which a sibling collection in this catalog's `energy/`
  sub-catalog is adding to that library -- wire it in once it lands
  rather than hand-rolling a second spatial-join implementation).

## Recipes (all run against this release's output)

Installations by component, top 5:

```sql
SELECT component, count(*) AS installations
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_installations/mirta_installations.parquet')
GROUP BY component ORDER BY installations DESC LIMIT 5;
```

Joint bases:

```sql
SELECT site_name, component, state
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_installations/mirta_installations.parquet')
WHERE is_joint_base
ORDER BY site_name;
```

Result: 11 joint-base installation(s).

Installations by state, top 5:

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

Spatial join to the matching boundary (point-in-polygon, local files):

```sql
INSTALL spatial; LOAD spatial;
SELECT i.site_name, r.area_km2
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_installations/mirta_installations.parquet') i
JOIN read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/defense/mirta_ranges/mirta_ranges.parquet') r
  ON ST_Within(i.geometry, r.geometry)
ORDER BY i.site_name
LIMIT 10;
```

## How this file was built

`tools/build_mirta.py` queries both MIRTA FeatureServer layers directly
(`https://services7.arcgis.com/n1YM8pTrFmm7L4hs/ArcGIS/rest/services/mirta/FeatureServer/0` for this collection), decodes `component_code`/
`operational_status_code` against the layer's own published coded-value
domains (never hand-transcribed), converts the three yes/no/tbd flag
columns to nullable booleans, then runs `gpio sort hilbert --add-bbox
--geoparquet-version 1.1 --compression zstd`. Tiling:

```
tylertoo tiles mirta_installations.parquet mirta_installations.pmtiles --layer-name installations --max-zoom auto:12 --name "MIRTA installations" --description "DoD installation point locations from MIRTA, by component, operational status and joint-base flag" --attribution "DoD DISDI MIRTA (public domain)" --no-density-drop --point-thinning 1 --include-property site_name --include-property component_code --include-property component --include-property operational_status_code --include-property operational_status --include-property is_joint_base --include-property is_firrma_site --include-property state
```

## Related collections

- [`defense/mirta_ranges`](../mirta_ranges/AGENTS.md): the matching
  boundary polygons, same release, no shared ID (see Keys above).
- [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json): the planned target for a
  future county spatial join.
- [DMDC Defense Workforce
  reports](https://dwp.dmdc.osd.mil/dwp/app/dod-data-reports/workforce-reports):
  personnel by state, a companion table this collection does not join to
  by any shared key.
