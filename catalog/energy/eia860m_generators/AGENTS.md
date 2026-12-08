# Agent guide: EIA-860M generators

Points, one row per generator, vintage `2026-10`. The workbook's
7 sheets become 4
`status` values. GeoParquet 1.1, WKB point geometry in OGC:CRS84
(longitude, latitude), a `bbox` covering column, Hilbert-sorted, zstd.

Data: `https://data.source.coop/portolan-mirrors/us-federal-data/energy/eia860m_generators/eia860m_generators.parquet`

## Keys

| Column | Use |
|---|---|
| `plant_id` | EIA plant code (`Plant ID` in the workbook). The [Form EIA-860 instructions](https://www.eia.gov/survey/form/eia_860/instructions.pdf) state: "The EIA Plant Code is generated and provided by EIA upon the initial submission of the Form EIA-860." This catalog mirrors neither Form EIA-860 nor Form EIA-923 and has not tested a join to them. |
| `plant_id` + `generator_id` | Unique in this release (40,194 distinct pairs). `generator_id` is text (for example `WT1`, `5.1`), not always numeric, and is NULL on 3 row(s). |
| `status` | `operating` / `planned` / `retired` / `canceled`. Derived by this catalog from which source sheet a row came from; not a source column. |
<!-- claim-check: eia860m-plant-generator-key-unique
SELECT plant_id, generator_id FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/eia860m_generators/eia860m_generators.parquet') GROUP BY 1, 2 HAVING count(*) > 1 LIMIT 5;
-->

## Quirks a query will hit

- This is **preliminary** data. The EIA-860M page states: "reported
  capacities are EIA's preliminary estimates of capacity for that month.
  Estimates will be corrected without specific acknowledgment or
  explanation in subsequent month's inventory." Do not treat a
  month-over-month change as a confirmed event without checking the next
  release.
- Each sheet's note states: "Capacity from facilities with a total
  generator nameplate capacity less than 1 MW are excluded from this
  report." The floor is a facility total: 5,631 rows
  have a `nameplate_capacity_mw` under 1.
- `source_status` carries two different code sets depending on `status`,
  both from the [Form EIA-860 instructions](https://www.eia.gov/survey/form/eia_860/instructions.pdf):
  Table 4, "Generator Status Codes and Descriptions" (OP/SB/OA/OS), for
  `status='operating'`, and Table 6, "Proposed Generator Status Codes
  and Descriptions" (P/U/L/V/T/TS/OT), for `status='planned'`.
  No operating or planned row has a NULL `source_status`, and no retired or canceled row has a value.
- `county` is a name EIA reports, never a FIPS code, and this collection
  carries no county GEOID column. Join the points spatially to
  [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json) counties.
- `nameplate_energy_capacity_mwh` is populated on 1,218
  rows (1,212 with `technology = 'Batteries'`)
  and `dc_net_capacity_mw` on 8,201 rows
  (8,190 with `technology = 'Solar Photovoltaic'`).
  A NULL in either column is a blank source cell.
- 97 row(s) in this release have no coordinates. They stay in
  the GeoParquet with NULL geometry and are absent from the PMTiles.
- Geometry is OGC:CRS84, so coordinates are degrees, not metres.
  `ST_Area` and `ST_Distance` return degrees.
  Use `ST_Distance_Sphere` for metres. Run `SET geometry_always_xy = true;`
  first, the way the recipe below does: DuckDB 2.0 refuses the function
  until the axis order is explicit. With the setting on, a point is
  (longitude, latitude), so the column needs no flip and the literal is
  `ST_Point(lon, lat)`.
- Puerto Rico rows carry the same `status` values as the other rows.
  Filter on `plant_state = 'PR'` to isolate them. `plant_state` holds
  52 distinct values: 50 state codes and `DC`, `PR`.
<!-- claim-check: eia860m-source-status-by-status
SELECT status FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/eia860m_generators/eia860m_generators.parquet') WHERE (status IN ('operating', 'planned')) != (source_status IS NOT NULL) LIMIT 5;
-->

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

Result: 1,076 planned solar generators, 122,236 MW.

Coal units retiring soonest (operating fleet with a planned retirement on file):

```sql
SELECT plant_name, plant_state, nameplate_capacity_mw, planned_retirement_year
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/eia860m_generators/eia860m_generators.parquet')
WHERE status = 'operating' AND technology = 'Conventional Steam Coal'
  AND planned_retirement_year IS NOT NULL
ORDER BY planned_retirement_year ASC
LIMIT 10;
```

Generators within 50 km of a point (DuckDB spatial, with a `bbox`
filter first):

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

`tools/build_eia860m.py` downloads the EIA-860M workbook, reads each of
the 7 sheets with pandas (headers on row 3; the two
trailing blank/NOTES rows per sheet dropped by filtering on a non-null
Plant ID), snake_cases every column,
adds the derived `status`, `energy_source_description` and
`prime_mover_description` columns, builds point geometry from the
source's own latitude/longitude (dropped after), then runs
`gpio sort hilbert --add-bbox --geoparquet-version 1.1 --compression
zstd`. Tiling:

```
tylertoo tiles eia860m_generators.parquet eia860m_generators.pmtiles --layer-name generators --max-zoom auto:12 --name "EIA-860M generators" --description "US electric generators (>=1 MW) from EIA-860M, all statuses" --attribution "EIA-860M (public domain)" --no-density-drop --point-thinning 1 --include-property status --include-property plant_id --include-property plant_name --include-property entity_name --include-property plant_state --include-property county --include-property generator_id --include-property technology --include-property energy_source_code --include-property prime_mover_code --include-property nameplate_capacity_mw --include-property operating_year --include-property planned_operation_year --include-property retirement_year --include-property source_status
```

## Related collections

- [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json): county polygons for the
  spatial join.
