# Agent guide: NPS unit boundaries and visitor use statistics

Four files, joined on the 4-letter NPS unit code: polygon boundaries,
monthly visits (1979-2025), a
joined copy (polygons plus 2025 visits metrics, the
source of the PMTiles), and a county crosswalk.

Data:

- Boundaries: `https://data.source.coop/portolan-mirrors/us-federal-data/public-lands/nps_parks/nps_parks.parquet`
- Visits: `https://data.source.coop/portolan-mirrors/us-federal-data/public-lands/nps_parks/nps_parks_visits.parquet`
- Joined copy (polygons + latest visits): `https://data.source.coop/portolan-mirrors/us-federal-data/public-lands/nps_parks/nps_parks_latest.parquet`
- County crosswalk: `https://data.source.coop/portolan-mirrors/us-federal-data/public-lands/nps_parks/nps_parks_county_crosswalk.parquet`

## Keys

| Column | Use |
|---|---|
| `area_id` | Primary key of the boundary table (one polygon). The joined copy has the same rows but no `area_id` column: `unit_name` is unique there. |
| `unit_code` | Join key from boundary/joined-copy to the visits table and the county crosswalk. NOT unique in the boundary/joined-copy tables: 8 codes each cover 2 rows. NOT a foreign key to a single `county_geoid`: use the crosswalk (many-to-many). |
| `county_geoid` | Lives only in the crosswalk table, many rows per `unit_code` where a boundary spans more than one county. See "Why a crosswalk, not a column" below. |
<!-- claim-check: nps-area-id-unique
SELECT area_id FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/public-lands/nps_parks/nps_parks.parquet') GROUP BY 1 HAVING count(*) > 1 LIMIT 5;
-->
<!-- claim-check: nps-joined-unit-name-unique
SELECT unit_name FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/public-lands/nps_parks/nps_parks_latest.parquet') GROUP BY 1 HAVING count(*) > 1 LIMIT 5;
-->

### Unit codes with 2 polygon rows

| `unit_code` | `unit_type` of the 2 rows |
|---|---|
| `ANIA` | National Monuments + National Preserves |
| `DENA` | National Parks + National Preserves |
| `GAAR` | National Parks + National Preserves |
| `GLBA` | National Parks + National Preserves |
| `GRSA` | National Parks + National Preserves |
| `KATM` | National Parks + National Preserves |
| `LACL` | National Parks + National Preserves |
| `WRST` | National Parks + National Preserves |

A query that assumes `unit_code` is unique in the boundary table
double-counts area or picks one row for these
8 units.
<!-- claim-check: nps-split-unit-count
SELECT count(*) AS n FROM (SELECT unit_code FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/public-lands/nps_parks/nps_parks.parquet') GROUP BY 1 HAVING count(*) > 1) HAVING n != 8;
-->

### Why a crosswalk, not a `county_geoid` column

158 of the 401 units in
the crosswalk overlap more than one county (median
1 county per unit, maximum
90 for `APPA`), so one
`county_geoid` value per unit would hide counties. `tools/build_nps.py`
computes the overlap of each unit's dissolved boundary with TIGER/Line
2026 counties (geodesic intersection area). It
drops an overlap under 0.01 km2 as a sliver between
two independently digitized polygon sets: 48
in this release. 28 unit codes in the boundary
table have no crosswalk row: the largest of them has an `area_km2` of
0.0088, under that floor. To get one county
per unit, take the row with the highest `overlap_share_of_unit`.

Acadia National Park (`ACAD`), as an example:

| County | GEOID | Share of ACAD's area |
|---|---|---:|
| Hancock County | 23009 | 90.0% |
| Knox County | 23013 | 10.0% |

## Quirks a query will hit

- **Boundary is not ownership.** The source service's own description:
  "The boundary polygons represent the current legislated boundary of a
  given NPS unit. NPS does not necessarily have full fee ownership or
  hold another interest (easement, right of way, etc...) in all parcels
  contained within this boundary." The same service's tract layer
  (129,719 features at build time, not mirrored by this
  collection) holds the land-ownership parcels; see
  `https://services1.arcgis.com/fBc8EJBxQRMcHlei/arcgis/rest/services/NPS_Land_Resources_Division_Boundary_and_Tract_Data_Service/FeatureServer/1`.
- **8 unit(s) have visits but no boundary
  polygon** in this service: `JOFK`, `KLSE`, `MAMC`, `NAVC`, `NCPC`, `NCPE`, `OKCI`, `PRPA`. They stay in the visits
  table and are absent from the boundary and joined-copy tables.
- **31 unit(s) have a boundary polygon but no
  visitation row** at all in 1979-2025
  (NULL, not 0, in every visits-derived joined-copy column;
  most frequent `unit_type` values: National Monuments (11 polygons), National Historic Sites (5 polygons)).
- **`status`** is `Official` for 421 polygons and
  `Legacy` for 16. The
  source service's own field metadata gives no definition of the
  distinction; do not assume "Legacy" means "retired" or "inaccurate"
  beyond what the field name itself suggests.
- **`state`** is raw NPS text, not a clean list.
  381 rows hold one two-letter code and
  43 hold a hyphen-joined list (for example
  'ID-MT-WY'). The other values are 'CA 3/', 'CO 1/', 'CT TO MA', 'FL 5/', 'FL 6/', 'GUAM', 'MD-VA 2/', 'ME TO GA 4/', 'NMI', 'NY TO ND', 'SAMOA', 'VA TO NY', 'WA 1/': text
  ranges, names in place of postal codes, and codes with a trailing
  'N/' mark that the service does not explain. Match on the exact value
  or with `LIKE`, and do not assume that a split on '-' gives two-letter
  codes.
- **`region`** holds NPS region codes with no decode in the service or
  in this catalog: AKR (23), IMR (87), MWR (65), NCR (37), NER (88), PWR (64), SER (73).
- **`metadata_url`** points at `landsnet.nps.gov` on each
  row. A DNS lookup on 2026-12-09 found no address for that host. Kept as published.
- **Visit-counting methods differ between units.** NPS's own [visitor
  statistics FAQ](https://www.nps.gov/subjects/socialscience/statistics-faq.htm)
  states: "The NPS employs a wide-variety of technologies for counting
  visits. Counts can be automated, such as with traffic counters, door
  counters, or trail counters, or they can be done manually by hand
  counting the number of visitors in an area. Where needed and
  appropriate, mathematical relationships are used to estimate the
  number of visits to remote areas based on a count of visits in a more
  accessible area of the park." A comparison of raw recreation-visit
  counts across units is rough.
- **The live IRMA Stats service filters by unit with `unitCodes`.** Its
  [help page](https://irmaservices.nps.gov/v3/rest/stats/help) documents
  `visitation?unitCodes={UNITCODES}&startMonth={STARTMONTH}&startYear={STARTYEAR}&endMonth={ENDMONTH}&endYear={ENDYEAR}`.
  Tested on 2026-12-09: `unitCodes=YELL&startYear=2025&endYear=2025` returned rows for 1 unit(s). With the singular `unitCode=YELL`, the call returned rows for 400 unit(s), and a call with no unit parameter returned rows for 400 unit(s). `unitCodes=YELL` with no year parameter returned HTTP 500.
  This collection's visits table holds all units, so a query here needs
  no call to the service.
- **This build applies no suppression rule.** A 0 in the visits table is
  the value the service reports. A NULL in `visits_latest_year` means
  that the unit has no row for 2025. A NULL in
  `peak_month` means that the unit has no row in the window or that its
  rows sum to zero. `peak_month` is a DOUBLE in the file: cast it to
  INTEGER for display.
- **Antimeridian.** No polygon's bounding box spans the antimeridian in this release. The source service
  uses a custom CRS (Esri wkid 104145), and the build requests OGC:CRS84.
- **`visits_per_km2`, `visits_change_10yr_pct` and `peak_month` are this
  catalog's derived metrics**, not NPS-published figures:
  `visits_change_10yr_pct` compares 2025 to
  2015 and is NULL if either year has no data for
  that unit or the baseline year is 0; `peak_month` is the month with
  the most recreation visitors summed over the trailing
  10 years, a tie keeping the lower month number.
<!-- claim-check: nps-state-values-other
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/public-lands/nps_parks/nps_parks.parquet') WHERE state IS NULL OR NOT regexp_full_match(state, '[A-Z]{2}(-[A-Z]{2})*') HAVING n != 13;
-->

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

**Small denominators drive this ranking.** 28 polygons have
`area_km2` under 0.01. The top row, Castle Clinton National Monument, has a boundary
of 0.00516 km2, which gives 708,500,931
visits/km2. Do not read the top rows as a density comparison across
units.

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

Join the crosswalk to `economy/bea_regional_accounts` for per-capita
income in the county that holds the largest share of each unit. The
joined copy is at the polygon grain (437 rows for
429 unit codes), so a plain `JOIN ... USING (unit_code)`
repeats the 8 split units: the recipe takes one name
per `unit_code` first. `geoid` is unique in
`bea_regional_accounts_county.parquet`, so that side needs no
aggregation. The inner join drops a crosswalk county that the BEA table
does not hold.
<!-- claim-check: nps-bea-county-geoid-unique
SELECT geoid FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts_county.parquet') GROUP BY 1 HAVING count(*) > 1 LIMIT 5;
-->

```sql
SELECT j.unit_name, cw.county_geoid, econ.per_capita_personal_income
FROM (
  SELECT unit_code, min(unit_name) AS unit_name
  FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/public-lands/nps_parks/nps_parks_latest.parquet') GROUP BY 1
) j
JOIN read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/public-lands/nps_parks/nps_parks_county_crosswalk.parquet') cw USING (unit_code)
JOIN read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/bea_regional_accounts_county.parquet') econ ON econ.geoid = cw.county_geoid
WHERE cw.overlap_share_of_unit = (
  SELECT max(overlap_share_of_unit) FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/public-lands/nps_parks/nps_parks_county_crosswalk.parquet') x
  WHERE x.unit_code = cw.unit_code
);
```

## How this file was built

`tools/build_nps.py` queries the boundary layer of the ArcGIS
FeatureServer in one request (`outSR=4326`), drops the ArcGIS
housekeeping fields, and computes `area_km2` with `pyproj`'s geodesic
area. It fetches the IRMA Stats visitation XML for
1979-2025 in one request, parses it
with `xml.etree.ElementTree`, and derives `visits_latest_year`,
`visits_change_10yr_pct` and `peak_month` for each unit. It writes both
polygon GeoParquet files with `geopandas.to_parquet(write_covering_bbox=True,
schema_version="1.1.0")`, then orders the rows along a Hilbert curve with
DuckDB `ST_Hilbert`. The `nps:tiling_command` field of
[collection.json](collection.json) holds the exact `tylertoo` command.
Its input is a staged copy of the joined file with one more column,
`area_km2_log10`, that the published file does not carry.

## Related collections

- [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json): the county crosswalk's join
  target.
- [economy/bea_regional_accounts](https://data.source.coop/portolan-mirrors/us-federal-data/economy/bea_regional_accounts/collection.json):
  the county table that the last recipe joins to.
