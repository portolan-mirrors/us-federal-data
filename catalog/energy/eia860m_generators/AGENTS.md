# Agent guide: EIA-860M generators

Points, one row per generator across the workbook's seven sheets,
combined into four statuses (40,194 rows, October 2026 release, vintage
`2026-10`). GeoParquet 1.1, WKB point geometry in OGC:CRS84 (longitude,
latitude), a `bbox` covering column, Hilbert-sorted, zstd. Public domain.

Data: `https://data.source.coop/portolan-mirrors/us-federal-data/energy/eia860m_generators/eia860m_generators.parquet`

## Keys

| Column | Use |
|---|---|
| `plant_id` | EIA plant code. Stable; joins to the annual Form EIA-860 and Form EIA-923 on `plant_id`. This catalog mirrors neither form; get both from EIA. |
| `plant_id` + `generator_id` | Unique generator within this release. `generator_id` is text (for example `WT1`, `5.1`), not always numeric. |
| `status` | `operating` / `planned` / `retired` / `canceled`. Derived by this catalog from which source sheet a row came from; not a source column. |

## Quirks a query will hit

- This is **preliminary** data (EIA's own word): "reported capacities are
  EIA's preliminary estimates of capacity for that month... Estimates
  will be corrected without specific acknowledgment or explanation in
  subsequent month's inventory." Do not treat a month-over-month change
  as a confirmed event without checking the next release.
- Facilities under 1 MW total nameplate capacity are excluded by EIA
  before this file even exists (the workbook's own footnote). This
  understates distributed and rooftop solar specifically.
- `source_status` carries two different code sets depending on `status`:
  Form EIA-860 instructions Table 4 (OP/SB/OA/OS) for `status='operating'`,
  and EIA-860M's own planned-status codes (P/U/L/V/T/TS/OT) for
  `status='planned'`. It is NULL for `status` in (`retired`, `canceled`),
  whose status is already the `status` column itself. Measured:
  0 operating/planned row(s) have a NULL `source_status`.
- `county` is a name EIA reports, never a FIPS code. Do not join it to a
  Census county table by string match; a spatial join against
  [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json)
  counties is the correct join, and this collection does not ship one.
  It carries no county GEOID column.
- `nameplate_energy_capacity_mwh` and `dc_net_capacity_mw` are NULL for
  most rows because they do not apply (not a battery, not solar), not
  because a value was withheld. EIA-860M carries no disclosure-avoidance
  suppression codes of the kind `tools/lib/nulls.py` handles for other
  sources in this catalog (BLS QCEW, for example); this collection's
  build does not call `suppress_to_null`.
- 97 row(s) in this release have no coordinates. They stay in
  the GeoParquet with NULL geometry and are absent from the PMTiles,
  which can only render points that have one.
- Geometry is OGC:CRS84, so coordinates are degrees, not metres.
  `ST_Area` and `ST_Distance` return degrees, which no analysis wants.
  Use `ST_Distance_Sphere` for metres. Run `SET geometry_always_xy = true;`
  first, the way the recipe below does: DuckDB 2.0 refuses the function
  until the axis order is explicit. With the setting on, a point is
  (longitude, latitude), so the column needs no flip and the literal is
  `ST_Point(lon, lat)`.
- Puerto Rico rows live in the same `status` as their mainland
  counterpart (folded in from the workbook's `_PR` sheets at build time);
  filter on `plant_state = 'PR'` to isolate them, not a separate `status`
  value.

## Recipes (all run against this release's output)

Operating capacity by state, top 5:

```sql
SELECT plant_state, round(sum(nameplate_capacity_mw)) AS mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/eia860m_generators/eia860m_generators.parquet')
WHERE status = 'operating'
GROUP BY plant_state ORDER BY mw DESC LIMIT 5;
```

Result:

| State | Operating MW |
|---|---:|
| TX | 207,923 |
| CA | 110,397 |
| FL | 81,148 |
| IL | 53,620 |
| PA | 53,323 |

Battery storage fleet size:

```sql
SELECT count(*), round(sum(nameplate_capacity_mw)) AS mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/eia860m_generators/eia860m_generators.parquet')
WHERE technology = 'Batteries' AND status = 'operating';
```

Result: 1,168 operating battery generators, 56,772 MW.

Planned solar pipeline:

```sql
SELECT count(*), round(sum(nameplate_capacity_mw)) AS mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/eia860m_generators/eia860m_generators.parquet')
WHERE status = 'planned' AND technology = 'Solar Photovoltaic';
```

Result: 1,076 planned solar projects, 122,236 MW.

Coal units retiring soonest (operating fleet with a planned retirement on file):

```sql
SELECT plant_name, plant_state, nameplate_capacity_mw, planned_retirement_year
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/eia860m_generators/eia860m_generators.parquet')
WHERE status = 'operating' AND technology = 'Conventional Steam Coal'
  AND planned_retirement_year IS NOT NULL
ORDER BY planned_retirement_year ASC
LIMIT 10;
```

Generators within 50 km of a point (DuckDB spatial, filtering on `bbox`
first so only nearby row groups are read):

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT plant_name, technology, nameplate_capacity_mw,
       round(ST_Distance_Sphere(geometry, ST_Point(-104.99, 39.74)) / 1000, 1) AS km
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/eia860m_generators/eia860m_generators.parquet')
WHERE status = 'operating'
  AND bbox.xmin BETWEEN -106 AND -104 AND bbox.ymin BETWEEN 38.7 AND 40.7
  AND ST_Distance_Sphere(geometry, ST_Point(-104.99, 39.74)) < 50000
ORDER BY km;
```

## How this file was built

`tools/build_eia860m.py` downloads the live EIA-860M workbook (URL
discovered by reading the page's own month/year table, since the
filename changes every month), reads each of the seven sheets with
pandas (headers on row 3; the two trailing blank/NOTES rows per sheet
dropped by filtering on a non-null Plant ID), snake_cases every column,
adds the derived `status`, `energy_source_description` and
`prime_mover_description` columns, builds point geometry from the
source's own latitude/longitude (dropped after), then runs
`gpio sort hilbert --add-bbox --geoparquet-version 1.1 --compression
zstd`. Tiling:

```
tylertoo tiles eia860m_generators.parquet eia860m_generators.pmtiles --layer-name generators --max-zoom auto:12 --name "EIA-860M generators" --description "US electric generators (>=1 MW) from EIA-860M, all statuses" --attribution "EIA-860M (public domain)" --no-density-drop --point-thinning 1 --include-property status --include-property plant_id --include-property plant_name --include-property entity_name --include-property plant_state --include-property county --include-property generator_id --include-property technology --include-property energy_source_code --include-property prime_mover_code --include-property nameplate_capacity_mw --include-property operating_year --include-property planned_operation_year --include-property retirement_year --include-property source_status
```

## Related collections

- Planned, not yet built in this catalog: the annual Form EIA-860 (fuller
  plant and generator detail) and Form EIA-923 (generation and fuel use),
  both joining on `plant_id`.
- [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json):
  the planned target for a future county spatial join.
