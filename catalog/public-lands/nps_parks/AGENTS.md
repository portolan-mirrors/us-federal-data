# Agent guide: NPS unit boundaries and visitor use statistics

Four files, joined on the 4-letter NPS unit code: polygon boundaries
(437 rows), monthly visits (193,696
rows, 1979-2025), a joined copy
(polygons plus 2025 visits metrics, 437
rows — this is this collection's PMTiles source), and a county crosswalk
(862 rows). Public domain.

Data:

- Boundaries: `https://data.source.coop/portolan-mirrors/us-federal-data/public-lands/nps_parks/nps_parks.parquet`
- Visits: `https://data.source.coop/portolan-mirrors/us-federal-data/public-lands/nps_parks/nps_parks_visits.parquet`
- Joined copy (polygons + latest visits): `https://data.source.coop/portolan-mirrors/us-federal-data/public-lands/nps_parks/nps_parks_latest.parquet`
- County crosswalk: `https://data.source.coop/portolan-mirrors/us-federal-data/public-lands/nps_parks/nps_parks_county_crosswalk.parquet`

## Keys

| Column | Use |
|---|---|
| `area_id` | Primary key for one row of the boundary or joined-copy table (one polygon). |
| `unit_code` | Join key from boundary/joined-copy to the visits table and the county crosswalk. NOT unique in the boundary/joined-copy tables: 8 codes each cover 2 rows. NOT a foreign key to a single `county_geoid`: use the crosswalk (many-to-many). |
| `county_geoid` | Lives only in the crosswalk table, many rows per `unit_code` where a boundary spans more than one county. See "Why a crosswalk, not a column" below. |

### Unit codes with 2 polygon rows

- `ANIA`
- `DENA`
- `GAAR`
- `GLBA`
- `GRSA`
- `KATM`
- `LACL`
- `WRST`

Each pair is two legally distinct sub-areas sharing one administrative
unit code (a park and its adjoining preserve, in every one of these 8
cases). A query that assumes `unit_code` is unique in the boundary table
will double-count area or silently pick one row for these 8 units.

### Why a crosswalk, not a `county_geoid` column

This catalog's own convention (`catalog/AGENTS.md`) gives `county_geoid`
to a table reported at a finer geography or as an event, joining
many-to-one to a county. NPS units do not fit that: most span more than
one county (the boundary follows terrain, not county lines), so a single
`county_geoid` value per unit would silently pick one county and hide
the rest. `tools/build_nps.py` instead computes a real spatial overlap
between each unit's dissolved boundary and TIGER/Line
2026 counties (geodesic intersection area, via
`tools/lib/tiger_join.cached_geometry_path`), the same "ship a crosswalk
asset" pattern `economy/bea_regional_accounts` uses for its own
un-matchable area codes — but computed from geometry here, since NPS
gives no GEOID-like code to match on at all. Overlaps under
0.01 km2 are dropped as boundary-snapping slivers
between two independently digitized polygon sets; 48
such sliver(s) were measured and dropped building this release. The
county with the highest `overlap_share_of_unit` for a `unit_code` is its
"primary" county.

Acadia National Park (`ACAD`), as an example — split across two Maine
counties:

| County | GEOID | Share of ACAD's area |
|---|---|---:|
| Hancock County | 23009 | 90.0% |
| Knox County | 23013 | 10.0% |

## Quirks a query will hit

- **Boundary is not ownership.** The source service's own description:
  "The boundary polygons represent the current legislated boundary of a
  given NPS unit. NPS does not necessarily have full fee ownership or
  hold another interest (easement, right of way, etc...) in all parcels
  contained within this boundary." NPS's own tract (land-ownership) layer
  — 129,719 parcels, not mirrored by this collection —
  is the authoritative answer to who owns what inside (or outside) a
  unit's boundary; see
  `https://services1.arcgis.com/fBc8EJBxQRMcHlei/arcgis/rest/services/NPS_Land_Resources_Division_Boundary_and_Tract_Data_Service/FeatureServer/1`.
- **8 unit(s) have visits but no boundary
  polygon** in this service: `JOFK`, `KLSE`, `MAMC`, `NAVC`, `NCPC`, `NCPE`, `OKCI`, `PRPA`. They stay in the visits
  table and are simply absent from the boundary and joined-copy tables.
- **31 unit(s) have a boundary polygon but no
  visitation row** at all in 1979-2025
  (NULL, not 0, in every visits-derived joined-copy column) —
  National Monuments (11 of 31, 35%) and National Historic Sites (5 of 31, 16%) together account for the majority, not only trails and rivers.
- **`status`** is `Official` for 421 polygons and
  `Legacy` for 16 (437 total). The
  source service's own field metadata gives no definition of the
  distinction; do not assume "Legacy" means "retired" or "inaccurate"
  beyond what the field name itself suggests.
- **`state`** is raw NPS text, not a clean list: usually one postal
  code, sometimes hyphen-joined for a multi-state unit ('ID-MT-WY'), and
  for the Appalachian National Scenic Trail a free-text direction
  ('ME TO GA') instead of a code list at all. Splitting on '-' and
  assuming every token is a 2-letter postal code will corrupt that row.
- **`metadata_url`** (per-polygon FGDC XML) points at
  `landsnet.nps.gov`, which did not resolve in this collection's own
  research (DNS failure from outside NPS's network); kept as published,
  not verified reachable.
- **Visit-counting methods differ by unit type.** NPS's own [visitor
  statistics FAQ](https://www.nps.gov/subjects/socialscience/statistics-faq.htm)
  states: "The NPS employs a wide-variety of technologies for counting
  visits. Counts can be automated, such as with traffic counters, door
  counters, or trail counters, or they can be done manually by hand
  counting the number of visitors in an area," and that "mathematical
  relationships are used to estimate the number of visits to remote
  areas based on a count of visits in a more accessible area." A
  cross-type comparison of raw recreation-visit counts (a drive-through
  parkway against a reservation-only cave tour, say) is correspondingly
  rough.
- **The IRMA Stats visitation endpoint ignores its own
  `unitCode`/`parkCode` parameters** (measured: three identical calls,
  one bare, one with each parameter set to `YELL`, returned
  byte-identical XML for every unit). This builder always pulls a full
  year range and filters client-side; do not rely on that parameter if
  you call the live endpoint yourself. A bare call with no `startYear`/
  `endYear` returns HTTP 500.
- **No suppression coding in this source.** A unit with zero recreation
  visitors in a month is a real reported 0, not a withheld value; this
  collection's build does not call `tools/lib/nulls.suppress_to_null`. A
  NULL in `visits_latest_year` or `peak_month` means "no row(s) at all
  for this unit in that window," never "a reported value was withheld."
- **No antimeridian-crossing rings were found** in this release (checked
  by bounding box after reprojecting the source's own custom CRS, Esri
  wkid 104145, to OGC:CRS84 — the reason NPS uses that custom CRS at all
  is to avoid this exact problem for a dataset spanning Guam to Puerto
  Rico). A future release that adds a Pacific unit whose ring truly
  crosses +/-180 degrees would need this collection's own antimeridian
  handling revisited; `build()` logs this check every run.
- **`visits_per_km2`, `visits_change_10yr_pct` and `peak_month` are this
  catalog's derived metrics**, not NPS-published figures:
  `visits_change_10yr_pct` compares 2025 to
  2015 and is NULL if either year has no data for
  that unit or the baseline year is 0; `peak_month` is the month with
  the most recreation visitors summed over the trailing
  10 years, a tie keeping the lower month number.

## Recipes (all run against this release's output)

Largest units by boundary area:

```sql
INSTALL spatial; LOAD spatial;
SELECT unit_name, unit_type, round(area_km2) AS km2
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/public-lands/nps_parks/nps_parks.parquet')
ORDER BY area_km2 DESC LIMIT 5;
```

Result:

| Unit | Type | km2 |
|---|---|---:|
| Wrangell-St. Elias National Park | National Parks | 33,678 |
| Gates of the Arctic National Park | National Parks | 30,459 |
| Noatak National Preserve | National Preserves | 26,628 |
| Wrangell-St. Elias National Preserve | National Preserves | 19,659 |
| Denali National Park | National Parks | 18,975 |

Most visited per km2, 2025 (joined copy):

```sql
SELECT unit_name, unit_type, round(visits_per_km2) AS vpk
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/public-lands/nps_parks/nps_parks_latest.parquet')
WHERE visits_per_km2 IS NOT NULL
ORDER BY visits_per_km2 DESC LIMIT 5;
```

Result:

| Unit | Type | Visits/km2 |
|---|---|---:|
| Castle Clinton National Monument | National Monuments | 708,500,931 |
| Korean War Veterans Memorial | National Memorials | 630,637,309 |
| Vietnam Veterans Memorial | National Memorials | 548,288,450 |
| Ford's Theatre National Historic Site | National Historic Sites | 323,647,169 |
| Lincoln Memorial | National Memorials | 262,510,582 |

**This ranking is dominated by tiny denominators, not true density.**
28 units (measured, this release) have `area_km2` under
0.01 (Castle Clinton National Monument, this top row, sits on a
0.00516 km2 boundary -- 708,500,931
visits/km2 is that small a denominator, not genuinely heavy per-area
traffic). Dividing by a near-zero area inflates a small urban monument
far above any large park with real heavy visitation; read this column
as "visits per km2 of a very small footprint" for the top rows, not a
density comparison across unit types.

Biggest 10-year visit growth:

```sql
SELECT unit_name, round(visits_change_10yr_pct, 1) AS pct
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/public-lands/nps_parks/nps_parks_latest.parquet')
WHERE visits_change_10yr_pct IS NOT NULL
ORDER BY visits_change_10yr_pct DESC LIMIT 5;
```

Result:

| Unit | 10-yr change |
|---|---:|
| Saugus Iron Works National Historic Site | +452.1% |
| Waco Mammoth National Monument | +346.1% |
| Theodore Roosevelt Birthplace National Historic Site | +301.9% |
| Clara Barton National Historic Site | +300.6% |
| Eugene O'Neill National Historic Site | +277.5% |

Most common peak visitation month:

```sql
SELECT peak_month_name, count(*) AS units
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/public-lands/nps_parks/nps_parks_latest.parquet')
WHERE peak_month_name IS NOT NULL
GROUP BY 1 ORDER BY 2 DESC LIMIT 5;
```

Result:

| Month | Units |
|---|---:|
| July | 186 |
| March | 43 |
| August | 38 |
| May | 37 |
| June | 31 |

A unit's full annual visit history (Yellowstone):

```sql
SELECT year, sum(recreation_visitors) AS visits
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/public-lands/nps_parks/nps_parks_visits.parquet')
WHERE unit_code = 'YELL'
GROUP BY year ORDER BY year;
```

Counties a unit's boundary spans (Acadia):

```sql
SELECT county_name, county_geoid, overlap_share_of_unit
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/public-lands/nps_parks/nps_parks_county_crosswalk.parquet')
WHERE unit_code = 'ACAD'
ORDER BY overlap_share_of_unit DESC;
```

Join the crosswalk onward to `economy/bea_regional_accounts` (published
in this catalog) for per-capita income by the county a unit mostly sits
in. **Two fan-out traps, both worked around below, neither an
oversight:** (1) `joined` is at the *polygon* grain
(437 rows for 429 unit codes --
8 split units carry 2 rows each), so a naive
`JOIN ... USING (unit_code)` against the crosswalk (862
rows) returns more rows than the crosswalk has, not one row per
crosswalk entry -- dedupe `joined` to one row per unit_code first. (2)
`bea_regional_accounts_county.parquet` is itself not unique on `geoid`
(a BEA quirk documented in that collection's own AGENTS.md, out of
scope here) -- `GROUP BY` or otherwise aggregate it before joining, or
expect a few units to fan out again on the BEA side too:

```sql
SELECT j.unit_name, cw.county_geoid, econ.per_capita_personal_income
FROM (SELECT DISTINCT unit_code, unit_name FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/public-lands/nps_parks/nps_parks_latest.parquet')) j
JOIN read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/public-lands/nps_parks/nps_parks_county_crosswalk.parquet') cw USING (unit_code)
JOIN (
  SELECT geoid, max(per_capita_personal_income) AS per_capita_personal_income
  FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts_county.parquet')
  GROUP BY 1
) econ ON econ.geoid = cw.county_geoid
WHERE cw.overlap_share_of_unit = (
  SELECT max(overlap_share_of_unit) FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/public-lands/nps_parks/nps_parks_county_crosswalk.parquet') x
  WHERE x.unit_code = cw.unit_code
);
```

## How this file was built

`tools/build_nps.py` queries the boundary layer's ArcGIS FeatureServer
directly (`outSR=4326`, one request: 437 features is
well under the service's own 2,000-row page limit), drops always-empty
or redundant ArcGIS housekeeping fields, and computes `area_km2` with
`pyproj`'s geodesic area (not a projected CRS: this dataset spans too
much longitude for one low-distortion projection). It fetches the IRMA
Stats visitation XML for 1979-2025
in one request (the endpoint has no real pagination or per-unit filter),
parses it with `xml.etree.ElementTree`, and derives `visits_latest_year`,
`visits_change_10yr_pct` and `peak_month` per unit. The county crosswalk
uses each TIGER county's spatial index to shortlist candidate counties
per unit before computing an exact geodesic intersection area, rather
than a full unit x county overlay. Both polygon GeoParquet files are
written with `geopandas.to_parquet(write_covering_bbox=True,
schema_version="1.1.0")` directly (no `gpio sort hilbert`: at a few
hundred rows there is no spatial-filter pushdown benefit, the same
reasoning `tools/lib/tiger_join.py`'s own joined-copy writer documents).
Tiling the joined copy (the exact command this build ran, including the
tiling-only `area_km2_log10` property and its staged input file -- not
the published `nps_parks_latest.parquet`, which does not carry that
column):

```
tylertoo tiles nps_parks_latest_withlog.parquet nps_parks_latest.pmtiles --layer-name parks --max-zoom auto:12 --name "NPS park units, latest visits" --description "NPS unit boundaries joined with latest-year recreation visits, visit change and peak month." --attribution "NPS Land Resources Division / NPS Stats (public domain)" --spill-dir <tmp dir> --memory-limit 1500MB -f --collapse --polygon-visibility 0 --include-property unit_code --include-property unit_name --include-property unit_type --include-property state --include-property status --include-property area_km2 --include-property area_acres --include-property visits_latest_year --include-property visits_per_km2 --include-property visits_change_10yr_pct --include-property peak_month --include-property peak_month_name --include-property area_km2_log10
```

## Related collections

- [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json): the county crosswalk's join
  target.
- NPS Land Resources Division's own tract (land-ownership) layer
  (`https://services1.arcgis.com/fBc8EJBxQRMcHlei/arcgis/rest/services/NPS_Land_Resources_Division_Boundary_and_Tract_Data_Service/FeatureServer/1`,
  129,719 parcels measured) — linked, not mirrored.
- The [USGS Protected Areas Database
  (PAD-US)](https://www.usgs.gov/programs/gap-analysis-project/science/pad-us-data-overview):
  all federal, state and local protected land, a natural companion to
  this NPS-only collection; not mirrored in this catalog.
