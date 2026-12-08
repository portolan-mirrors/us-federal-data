# Agent guide: FAA airports

Points, one row per airport with FAA Calendar Year 2025 statistics
(1,677 rows). GeoParquet 1.1, WKB point geometry in OGC:CRS84
(longitude, latitude), a `bbox` covering column, Hilbert-sorted, zstd.
Public domain.

Data: `https://data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/faa_airports.parquet`

A second, non-spatial data asset carries the same statistics by year,
`https://data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/faa_airports_by_year.parquet`:

| Column | Type | Description |
|---|---|---|
| `locid` | string | FAA Location Identifier; join key back to the point data asset. |
| `year` | int32 | Calendar year. |
| `region_code` | string | FAA Regional Office code for that year's row. |
| `state` | string | Two-letter state or territory postal code for that year's row. |
| `city` | string | City for that year's row. |
| `airport_name` | string | Airport name for that year's row. |
| `service_level` | string | FAA airport category for that year (P/CS/R/GA). |
| `hub_class` | string | Hub classification for that year (L/M/S/N), NULL for non-primary. |
| `enplanements` | int64 | Revenue passenger boardings that year. NULL, never 0, when the airport has no row in that year's all-enplanements table. |
| `cargo_landed_weight_lbs` | int64 | All-cargo landed weight in pounds that year. NULL, never 0, when the airport has no row in that year's all-cargo table; a real measured zero is kept as 0. |

## Keys

| Column | Use |
|---|---|
| `locid` | FAA Location Identifier. Stable; the only join key both source workbooks and the BTS NTAD location service share. Joins the point asset to the by-year asset. |
| `icao_id` | ICAO code, from NTAD, where present. Not every FAA-id'd airport has one recorded in NTAD. |

## Entitlement-funding lag is two fiscal years, not one

FAA's own program page states: "Passenger boarding and all-cargo data
is collected for a full calendar year and is used in calculating
airport categories and entitlements for the next full fiscal year
(i.e., Calendar Year 2025 data determines Fiscal Year 2027 category
and funds)." Read `faa_airports:stats_year` as CY2025 data informing
category and AIP entitlement funding two fiscal years out, not the
fiscal year that follows CY2025 by one year.

## Hub classification (statutory, 49 U.S.C. §47102)

Quoted from FAA's own [Airport Categories](https://www.faa.gov/airports/planning_capacity/categories)
page:

- Commercial Service: "Publicly owned airports with at least 2,500
  annual enplanements and scheduled air carrier service (§47102(7))."
- Primary: "a commercial service airport with more than 10,000 annual
  enplanements (§47102(16))."
- Large Hub: "Receives 1 percent or more of the annual U.S. commercial
  enplanements" (Primary only).
- Medium Hub: "0.25 to 1.0 percent" (Primary only).
- Small Hub: "0.05 to 0.25 percent" (Primary only).
- Nonhub: "less than 0.05 percent but more than 10,000" (Primary only).
- Reliever airports: §47102(23). General Aviation airports: §47102(8).
  The Nonprimary entitlement category: §47114(d)(3).

`hub_class` in this collection is NULL for every airport that is not a
Primary airport -- Commercial Service (non-primary), Reliever and
General Aviation all carry NULL, not a fifth code.

## Quirks a query will hit

- Enplanements count **boardings only** (one direction), not total
  passengers (boardings + deplanements). Cargo is **landed weight in
  pounds** of all-cargo aircraft operations, not tonnage, and excludes
  belly cargo on passenger flights.
- An airport in the all-cargo table can have NULL `enplanements`: it has
  cargo statistics but no row in the current-year all-enplanements
  table. Measured in this release: **1** such airport(s).
  Concrete example confirmed by direct lookup against both CY2025
  workbooks: Tucumcari Municipal (`TCC`) has no row at all in the
  CY2025 all-enplanements table (`enplanements` is NULL), but does
  have a CY2025 all-cargo row, with landed weight that fell to a
  real, measured **0** lbs this year (down from a nonzero prior year)
  -- the catalog's "NULL never 0" rule and a genuine zero, on the same
  airport, in the same release. `TCC` is not the only airport with a
  measured zero this release: 2 airport(s)
  carry `cargo_landed_weight_lbs = 0` (`BRO`, `TCC`).
- The two source workbooks mark "not a Primary airport" differently in
  their own Hub column: the enplanements table uses the literal string
  `None`; the all-cargo table uses `-`. Both are normalized to a real
  NULL `hub_class` here. Measured disagreement between the two tables'
  Hub codes, where both reported one for the same airport/year across
  every year in the by-year table: **32** row(s).
- The live FAA page's xlsx link `title` attribute for the current
  release reads "...Preliminary Data" even though, by the page's own
  stated release cadence, this is FAA's **final** CY2025 figure (see
  module docstring in `tools/build_faa.py` for the full reasoning). Treat
  that `title` text as stale boilerplate, not a status flag.
- `county_name` is NTAD's own name, never a FIPS code. Use `county_geoid`
  (from this collection's own point-in-polygon spatial join to
  [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json) counties, `tools/lib/tiger_join.spatial_join`)
  for any Census join instead. Measured county spatial join: of the
  1,677 airports with a geometry, `county_geoid`
  is NULL for 2 that fell outside
  every county polygon (4Z7, AWK),
  same as every other GEOID-keyed collection in this catalog.
- 0 airport(s) in this release have no NTAD location match
  (unmatched locid(s): none).
  Separately, 17,774 NTAD facilities have no FAA
  statistics row at all this year -- expected, since NTAD covers every
  public aerodrome in the National Airspace System, the overwhelming
  majority of which are small general-aviation fields with no
  enplanement or cargo reporting requirement.
- Geometry is OGC:CRS84 (degrees). Use `ST_Distance_Sphere` for metres,
  after `SET geometry_always_xy = true;` (DuckDB 2.0 refuses the function
  until the axis order is explicit). With the setting on, a point is
  (longitude, latitude).

## Recipes (all run against this release's output)

Busiest airports by enplanements, top 5:

```sql
SELECT airport_name, state, enplanements
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/faa_airports.parquet')
WHERE enplanements IS NOT NULL
ORDER BY enplanements DESC LIMIT 5;
```

Result:

| Airport | State | Enplanements |
|---|---|---:|
| Hartsfield/Jackson Atlanta International | GA | 51,459,786 |
| Dallas-Fort Worth International | TX | 41,297,009 |
| Chicago O'Hare International | IL | 40,680,735 |
| Denver International | CO | 39,976,695 |
| Los Angeles International | CA | 36,497,303 |

Busiest all-cargo airports by landed weight, top 3:

```sql
SELECT airport_name, state, cargo_landed_weight_lbs
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/faa_airports.parquet')
WHERE is_cargo_airport
ORDER BY cargo_landed_weight_lbs DESC LIMIT 3;
```

Result:

| Airport | State | Landed weight (lbs) |
|---|---|---:|
| Ted Stevens Anchorage International | AK | 26,279,915,354 |
| Louisville Muhammad Ali International | KY | 19,673,037,330 |
| Frederick W Smith International/Memphis | TN | 16,272,459,740 |

Hub class distribution:

```sql
SELECT hub_class, count(*) AS airports
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/faa_airports.parquet')
GROUP BY hub_class ORDER BY hub_class;
```

Enplanement history for one airport, every year available (2020-2025):

```sql
SELECT year, enplanements, cargo_landed_weight_lbs, hub_class
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/faa_airports_by_year.parquet')
WHERE locid = 'ATL'
ORDER BY year;
```

Airports within 50 km of a point (DuckDB spatial, filtering on `bbox` first):

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT airport_name, state, enplanements,
       round(ST_Distance_Sphere(geometry, ST_Point(-104.99, 39.74)) / 1000, 1) AS km
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faa_airports/faa_airports.parquet')
WHERE geometry IS NOT NULL
  AND bbox.xmin BETWEEN -106 AND -104 AND bbox.ymin BETWEEN 38.7 AND 40.7
  AND ST_Distance_Sphere(geometry, ST_Point(-104.99, 39.74)) < 50000
ORDER BY km;
```

## How this file was built

`tools/build_faa.py` downloads the live CY2025 all-enplanements and
all-cargo workbooks (URLs discovered by reading the FAA page's own
caption text), plus the four most recent prior years' workbooks from
their own historical landing pages, parsing every workbook by header
text rather than column position. It fetches every record of the BTS
NTAD Aviation Facilities feature service, joins on the FAA Location
Identifier, builds point geometry from NTAD's own decimal
latitude/longitude, runs the point-in-polygon county spatial join
(`tools/lib/tiger_join.spatial_join`), then
`gpio sort hilbert --add-bbox --geoparquet-version 1.1 --compression
zstd`. Tiling:

```
tylertoo tiles faa_airports.parquet faa_airports.pmtiles --layer-name airports --max-zoom auto:12 --name "FAA airports" --description "US commercial-service airport points, CY2025 FAA enplanement and all-cargo statistics" --attribution "FAA / BTS NTAD (public domain)" --no-density-drop --point-thinning 1 --include-property locid --include-property icao_id --include-property airport_name --include-property city --include-property state --include-property service_level --include-property hub_class --include-property enplanements --include-property enplanements_pct_change --include-property cargo_landed_weight_lbs --include-property cargo_pct_change --include-property is_cargo_airport
```

## Related collections

- [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json): the county/state spatial join target
  for `county_geoid`/`state_geoid`.
- [economy/qcew_county](../../economy/qcew_county/README.md): joins on
  `county_geoid` for local employment context.
- [global-airports-catalog](https://data.source.coop/portolan-mirrors/global-airports-catalog/catalog.json):
  a different, global airports catalog (OurAirports/OpenStreetMap-based,
  every airstrip and heliport worldwide, no US enplanement or cargo
  statistics). This collection's distinct value is FAA's own official
  passenger and cargo statistics, in the same FAA Location Identifier
  namespace, joined to official FAA/BTS-sourced US commercial-airport
  locations -- a narrower, US-only, stats-first collection rather than a
  global location gazetteer.
