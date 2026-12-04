# Agent guide: FAF5 network

Lines, 487,394 links, FAF5 highway network with FHWA's assigned
truck tonnage for 2017, 2022 and 2050 joined on. GeoParquet 1.1,
OGC:CRS84, Hilbert-sorted, zstd. Public domain.

Data: `https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_network/faf5_network.parquet`

## Keys

| Column | Use |
|---|---|
| `link_id` | FAF5 Model network link ID. Primary key; this builder's own join key between NTAD's network-link geometry and FHWA's assignment-results CSVs. |
| `faf_zone` | The zone this link's FAFZONE attribute names, joining to `faf5_zones.faf_zone`. 1758 link(s) carry no `faf_zone` value at all (measured). |

## Quirks a query will hit

- **A link with NULL tonnage almost certainly carries no truck volume**,
  not a withheld one: FAF5's highway assignment is a model output with no
  disclosure-avoidance codes, so this builder calls no
  `tools/lib/nulls.py` routine. 316,070 of 487,394 links
  carry a value for at least one of the three years joined on; the rest
  are local/collector roads and similar links FHWA's own assignment does
  not route truck volume onto.
- **Only three model years, not four.** FHWA's own "FAF 5 Assignment
  Flow Tables Data Dictionary" describes results "for 2017, 2022, 2030,
  and 2050"; the download this builder actually fetched carries only
  2017, 2022 and 2050 folders. Do not assume a 2030 column exists.
- **Two different "2050" files exist in the source download**
  ("...Commodity 2050.csv" and "...Commodity_2050Base.csv"); this
  builder used "...2050Base" because its file-modification date
  (2022-04-05) is 12 days later than the other's (2022-03-24). This
  catalog could not determine which file FHWA considers canonical.
- **No per-commodity detail here.** FHWA's own assignment download
  carries a 12-commodity-group breakdown and separate
  domestic/import/export and single-unit/combination-unit tables for
  every year; this collection keeps only the "Total Truck Flows...All"
  (every trade type, every truck class, combined) tons/trips columns.
  Join `faf_zone` through to `faf5_flows` for SCTG2-level commodity
  detail.
- `nhs_code`/`strahnet_code` are kept as NTAD's own raw codes, not
  decoded: no verified NHS/STRAHNET sub-code table was found while
  building this collection.
- **"CENTROID CONNECTOR" is not a real road.** `class_code` 50 marks the
  model network's own link from a FAF5 zone's traffic centroid to the
  real network; its tonnage is the zone's whole loaded traffic, not one
  street's. Several rank above every named road in the heaviest-tonnage
  query below for exactly this reason.

## Measured: heaviest tonnage growth, 2017 to 2050

| Road | State | Growth (thousand tons) |
|---|---|---:|
| CENTROID CONNECTOR | TX | 78,475 |
| None | TX | 78,475 |
| CLINTON DR | TX | 77,280 |
| CLINTON DR | TX | 77,280 |
| CENTROID CONNECTOR | TX | 73,088 |

## Recipes (all run against this release's output)

Heaviest 2022 truck-tonnage links:

```sql
SELECT road_name, state, tot_tons_2022
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_network/faf5_network.parquet')
WHERE tot_tons_2022 IS NOT NULL
ORDER BY tot_tons_2022 DESC LIMIT 10;
```

Links with no assigned truck volume in any year (functional-class check):

```sql
SELECT class_description, count(*)
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_network/faf5_network.parquet')
WHERE tot_tons_2017 IS NULL AND tot_tons_2022 IS NULL AND tot_tons_2050 IS NULL
GROUP BY 1 ORDER BY 2 DESC LIMIT 10;
```

Every link in one FAF5 zone, joined to that zone's name:

```sql
SELECT link_id, road_name, tot_tons_2022
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_network/faf5_network.parquet')
WHERE faf_zone = '129'
ORDER BY tot_tons_2022 DESC NULLS LAST LIMIT 10;
```

## How this file was built

`tools/build_faf5.py` pages BTS's live NTAD "Network Links" ArcGIS
feature service by `objectIds` (1000 ids per request; the service's own
paging limit is 2000) rather than by `resultOffset`, because an
`ORDER BY OBJECTID` offset page took roughly 30x longer per request
under load than the equivalent `objectIds` query (measured directly
while building this collection). FHWA's own truck-tonnage assignment
(three separate "Total Truck Flows by Commodity" CSVs, one per model
year) is read with DuckDB and left-joined onto the network geometry on
`link_id`/`ID`, then the whole table runs through `gpio sort hilbert
--add-bbox --geoparquet-version 1.1 --compression zstd`, same as every
other geometry asset in this catalog. The default style's thumbnail
uses this collection's own `styles/truck-tonnage.json`, rendered by
`tools/lib/thumbnails.py` after this build added `line-color` support to
that module (see its own doc comment for why: this is the catalog's
first line-geometry collection to need a lib-rendered thumbnail).

## Related collections

- `transport/faf5_zones` (built, same catalog): the zone geometry
  `faf_zone` joins to.
- `transport/faf5_flows` (built, same catalog): SCTG2 commodity-level
  detail for the same freight this network's truck tonnage represents a
  routed assignment of.
