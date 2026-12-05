# Agent guide: USACE Principal Ports

Points, one row per port, the top 150 US ports by total tonnage
(150 rows, NTAD 2024 edition, tonnage as of CY
2022). GeoParquet 1.1, WKB point geometry in OGC:CRS84 (longitude,
latitude), a `bbox` covering column, Hilbert-sorted, zstd. Public domain.
Tonnage in **short tons**.

Data: `https://data.source.coop/portolan-mirrors/us-federal-data/transport/usace_ports/usace_ports.parquet`

## Keys

| Column | Use |
|---|---|
| `port_code` | USACE's own port code, this vintage only. **Not** a stable cross-year key — see Quirks below. |
| `port_name` | Human-readable port name. The closest thing to a cross-year key this source offers, and it is still imperfect (see Quirks). |
| `rank` | 1-150 by total tonnage, this vintage only; re-measured (and can reorder) every vintage. |
| `county_geoid` | Census county GEOID, join to [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json) counties. NULL for 0 of 150 port(s) this vintage — see Quirks. |

## Quirks a query will hit

- **Tonnage is short tons** (2,000 lb), per USACE's own data dictionary
  (`Principal_Ports.xlsx`, ATTRUNIT column). Do not assume metric tonnes.
- **Points are port-area centroids, not dock or building footprints**
  (USACE's own definition: "ports are defined by port limits or Corps
  projects"). Several river and harbor ports' points plot over open
  water rather than on land. This catalog does not move or flag them —
  treat any point-in-polygon join against a land/county layer as
  expecting some misses for exactly this reason.
- **`port_code`'s own format changes by vintage**, measured directly
  against the ROSA P archive's other eight vintages: letter-prefixed text
  in 2013-2018 (`C2420` = Coastal port 2420), an unprefixed float-like
  string in 2022-2023 (`"4420.0"`), a bare integer in 2024. This
  collection keeps the 2024 vintage's own format (plain digits, as text)
  and does not attempt to normalize across vintages.
- **No cross-year `PORT_NAME` join is reliable either**: measured overlap
  between the 2024 roster and each earlier vintage's `PORT_NAME` set
  ranges from 50/150 (2013) to 127/150 (2023). This reflects two separate,
  real effects — which 150 ports clear the tonnage cutoff changes every
  vintage, and some ports are renamed or have their port district
  restructured between vintages. This is why this collection ships the
  2024 vintage only rather than a by-port-by-year table; see the
  `source-rosap-archive` link in metadata.yaml for the other eight
  vintages if you want to attempt your own reconciliation.
- **`state` is derived, not sourced**: this vintage carries no state
  column. It is parsed from the two-letter USPS code `port_name` embeds
  (matched against the real 56 USPS state/territory codes, not any
  two-letter substring). 0 port(s) have a NULL `state`
  after that parse. Three ports name more than one state and keep only
  the first: `Duluth-Superior, MN and WI` -> `MN`; `Mid-America Port, IA,
  IL and MO` -> `IA`; `New York, NY & NJ` -> `NY`.
- **`port_type` counts this vintage**: 88 coastal,
  39 inland, 23 great_lakes. USACE's own
  data dictionary calls the great_lakes value `Lake`; every one of those
  23 ports sits on a Great Lakes state and the Great
  Lakes/St. Lawrence Seaway system (measured against this vintage), hence
  the more specific label here.
- **No NULL-suppression codes**: unlike BLS QCEW or CDC PLACES elsewhere
  in this catalog, USACE's own data dictionary defines no withheld-value
  code for this table ("Missing data codes: None", per the ROSA P
  archive's README). 47 port(s) report a literal `0`
  foreign_tons; per the arithmetic identity below, that is a real measured
  zero (an all-domestic or inland port), not a withheld value, so this
  builder does not call `tools/lib/nulls.suppress_to_null`.
- **Arithmetic identities hold exactly** for every row this vintage:
  `total_tons = domestic_tons + foreign_tons` and
  `foreign_tons = import_tons + export_tons` (USACE's own derived
  totals, not independently re-summed by this catalog).
- **`net_export_share`'s diverging breaks are measured, zero-anchored,
  per-side quantiles** (`tools/lib/styles.diverging_edges`, not a plain
  quantile split of the whole series, which would paint some positive
  values with a "net importer" color): this vintage's breaks are
  [-0.639, -0.349, 0, 0.653, 0.952].
- **`county_geoid` comes from a point-in-polygon spatial join**
  (`tools/lib/tiger_join.spatial_join`, the shared helper, not a second
  implementation of its own) against US Census TIGER counties at this
  catalog's pinned vintage. Measured this vintage: 0 of 150 port(s) miss a `county_geoid`; a miss would mean the port's point fell outside every county polygon. A port point that plots over open water (see the centroid quirk above) would be the expected cause, but many TIGER county polygons extend out into the bay or harbor they border, so a port point over open water does not always miss. Treat 0 as this vintage's measured count, not a promise about the next one. `state_geoid` is the first two
  characters of `county_geoid` and is NULL under the same condition.
- **The NTAD edition (archive/publication vintage) and the tonnage data
  year are not the same number, and this source conflates them under one
  "vintage" label**: this collection downloads the NTAD 2024 edition
  (published 2024-10-29), but that edition's own metadata states the
  tonnage is "as of CY 2022" -- this catalog's `usace:data_year`
  and temporal extent (`usace:ntad_edition` carries the 2024 archive
  number separately). The source metadata contradicts itself on that currency: `Principal_Ports.xml`'s main abstract states "Data as of CY 2022.", one sentence after the "principal ports can vary from year to year" definition quoted above, while the same file's Entity and Attribute Overview citation states "Data as of CY 2021." instead. The file's own `EX_TemporalExtent` element (`2022-12-31`) agrees with the abstract, not the Entity and Attribute Overview, which is why this builder uses the abstract's claim and records the Entity and Attribute Overview's conflicting one here rather than using it for a stamp.
- **The live NTAD feature service was unreachable, then reachable again,
  at build time**: see `source-live-service` in `.portolan/metadata.yaml`
  for the exact HTTP 500 responses measured earlier on 2026-12-04 and the
  HTTP 200 a later re-probe the same day returned, and note that its own
  definition reports polygon geometry (port limits), not the point
  centroids this collection and the ROSA P archive both carry.

## Recipes (all run against this vintage's output)

Top 5 ports by total tonnage:

```sql
SELECT port_name, state, total_tons
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/usace_ports/usace_ports.parquet')
ORDER BY total_tons DESC LIMIT 5;
```

Result:

| Port | State | Total tons |
|---|---|---:|
| Houston Port Authority, TX | TX | 293,833,530 |
| South Louisiana, LA, Port of | LA | 226,188,142 |
| Corpus Christi, TX | TX | 174,327,410 |
| New York, NY & NJ | NY | 141,290,423 |
| Port of Long Beach, CA | CA | 92,958,926 |

Net exporters vs net importers (by tonnage balance, foreign trade only):

```sql
SELECT port_name, state, export_tons - import_tons AS net_export_tons
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/usace_ports/usace_ports.parquet')
WHERE foreign_tons > 0
ORDER BY net_export_tons DESC
LIMIT 10;
```

Great Lakes and inland ports only:

```sql
SELECT port_name, state, port_type, total_tons
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/usace_ports/usace_ports.parquet')
WHERE port_type IN ('great_lakes', 'inland')
ORDER BY total_tons DESC
LIMIT 10;
```

Arithmetic identity check (should return zero rows):

<!-- empty-ok -->
```sql
SELECT port_name
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/usace_ports/usace_ports.parquet')
WHERE total_tons != domestic_tons + foreign_tons
   OR foreign_tons != import_tons + export_tons;
```

Ports within 50 km of a point (DuckDB spatial, filtering on `bbox` first
so only nearby row groups are read):

```sql
INSTALL spatial; LOAD spatial;
SELECT port_name, state, total_tons,
       round(ST_Distance_Sphere(ST_FlipCoordinates(geometry), ST_Point(29.76, -95.37)) / 1000, 1) AS km
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/usace_ports/usace_ports.parquet')
WHERE bbox.xmin BETWEEN -97 AND -93 AND bbox.ymin BETWEEN 27.7 AND 31.7
  AND ST_Distance_Sphere(ST_FlipCoordinates(geometry), ST_Point(29.76, -95.37)) < 50000
ORDER BY km;
```

Ports with no `county_geoid` this vintage (0 row(s); see
Quirks for why a miss happens):

<!-- empty-ok -->
```sql
SELECT port_name, state, port_type
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/usace_ports/usace_ports.parquet')
WHERE county_geoid IS NULL
ORDER BY port_name;
```

## How this file was built

`tools/build_usace.py` downloads the National Transportation Library's
ROSA P "Principal Ports 2013-Present" archive, finds the newest
`NTAD<year>_*` vintage folder inside it (scanned, not hardcoded),
extracts whatever nested zip(s) that vintage wraps its shapefile or file
geodatabase in, and reads the vector layer with geopandas. Columns are
renamed to snake_case; `port_type` and `state` are derived (see Quirks);
geometry is reprojected from the source's own Web Mercator to OGC:CRS84.
Then:

```
gpio sort hilbert --add-bbox --geoparquet-version 1.1 --compression zstd --row-group-size 16384 --overwrite usace_ports.parquet usace_ports.parquet
tylertoo tiles usace_ports.parquet usace_ports.pmtiles --layer-name ports --max-zoom auto:12 --name "USACE Principal Ports" --attribution "USACE / BTS NTAD (public domain)" --no-density-drop --point-thinning 1 --include-property port_code --include-property port_name --include-property port_type --include-property state --include-property rank --include-property total_tons --include-property foreign_tons --include-property domestic_tons --include-property import_tons --include-property export_tons --include-property net_export_share
```

## Related collections

- [World Port Index (NGA Pub. 150)](https://github.com/portolan-sdi/portolan-data/issues/62):
  proposed, not yet built anywhere in Portolan. ~3,800 ports worldwide
  with harbor-facility attributes (depth, services, anchorage) and no US
  tonnage, complementing this collection's 150 US ports with tonnage and
  no facility attributes.
- [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json):
  this collection's `county_geoid` joins directly to its county boundaries
  at this catalog's pinned vintage.
