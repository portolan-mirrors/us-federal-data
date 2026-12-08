# USACE Principal Ports

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/transport/usace_ports/collection.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)

The 150 largest US ports by total tonnage (**NTAD
2024 edition**, tonnage as of **CY 2022**), ranked by USACE's
[Waterborne Commerce Statistics
Center](https://www.iwr.usace.army.mil/About/Technical-Centers/NDC-Navigation-and-Civil-Works-Decision-Support/)
and distributed through BTS's [National Transportation Atlas Database
(NTAD)](https://www.bts.gov/ntad). USACE's own definition of
"principal": "the determination for the published Principal Ports is based
upon the total tonnage for the port for the particular year, therefore the
top 150 list can vary from year to year." Each port carries total,
domestic, foreign, import and export tonnage in **short tons**, a
`port_type` (coastal, inland or great_lakes) and a derived `state`. Read
the [AGENTS.md](AGENTS.md) guide for the port-area-centroid quirk, the
short-tons unit, and why this collection ships only the 2024 vintage
rather than a by-port-by-year table.

## Port type

| Type | Ports |
|---|---:|
| coastal | 88 |
| great_lakes | 23 |
| inland | 39 |

## Top 5 by total tonnage

| Rank | Port | State | Total tons |
|---|---|---|---:|
| 1 | Houston Port Authority, TX | TX | 293,833,530 |
| 2 | South Louisiana, LA, Port of | LA | 226,188,142 |
| 3 | Corpus Christi, TX | TX | 174,327,410 |
| 4 | New York, NY & NJ | NY | 141,290,423 |
| 5 | Port of Long Beach, CA | CA | 92,958,926 |

## Coverage

The spatial extent measured from the data is
[-166.5499, 17.7527, -64.7324, 67.7268] (lon/lat),
reaching from Hawaii and Alaska to Puerto Rico and the US Virgin Islands.
0 port(s) have no derived `state` (see AGENTS.md).
47 port(s) report zero foreign tonnage (an
all-domestic/inland port, not a withheld value: USACE codes a withheld
cell differently, and this collection carries no suppression codes at
all).

## Quick Start

```sql
-- After first publish, this URL is live. Until then it is the layout
-- this collection will publish to.
INSTALL spatial; LOAD spatial;
SELECT port_name, state, port_type, total_tons
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/usace_ports/usace_ports.parquet')
ORDER BY total_tons DESC
LIMIT 10;
```

## Foreign vs domestic share by state

```sql
SELECT state, round(sum(foreign_tons) * 100.0 / sum(total_tons), 1) AS foreign_pct
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/usace_ports/usace_ports.parquet')
WHERE state IS NOT NULL
GROUP BY state
ORDER BY foreign_pct DESC
LIMIT 10;
```

## Suggested uses

- BTS's own [Tonnage of Top 50 U.S. Water Ports Ranked by Total Tons](https://www.bts.gov/content/tonnage-top-50-us-water-ports-ranked-total-tons) table is built from this same USACE Principal Ports series.
- NOAA's Office for Coastal Management cross-references this series in its ["BETA - Hazard Exposure: Principal Ports"](https://catalog.data.gov/dataset/beta-hazard-exposure-principal-ports) dataset, which reports each principal port's exposure to coastal hazards.

Beyond those attested uses: mapping the Gulf Coast's dominance of total US
waterborne tonnage; comparing foreign-gateway ports (high foreign share)
against domestic river and Great Lakes ports; screening which ports are
net exporters versus net importers by commodity-flow balance.

## Limitations

This is the **NTAD 2024 edition only** (tonnage as of **CY
2022**): USACE's own top-150 list changes composition and even
port identity (renamed or restructured port districts) from year to
year, and this build measured that no single source join key (`PORT`
code or `port_name`) tracks a given port consistently across the nine
vintages BTS has archived since 2013 — see AGENTS.md for the measured
overlap rates. `county_geoid` comes from a point-in-polygon spatial join
to [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json)
counties (`tools/lib/tiger_join.spatial_join`); 0 of 150 port(s) miss a `county_geoid` this vintage; a miss would mean the port's point fell outside every county polygon (see AGENTS.md for why that does not always happen even for a point over open water). Points
are port-area centroids, not dock or building footprints; several river
and harbor ports' points plot over open water, which this catalog
neither corrects nor flags per-row.

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`usace_ports.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/transport/usace_ports/usace_ports.parquet) | 15.8 KB |
| PMTiles | [`usace_ports.pmtiles`](https://data.source.coop/portolan-mirrors/us-federal-data/transport/usace_ports/usace_ports.pmtiles) | 76.5 KB |

Row count: 150 (`table:row_count` in
[collection.json](collection.json)).

## Schema

| Column | Type | Description |
|---|---|---|
| `port_code` | string | USACE-assigned port code identifier, as the source reports it. Not a stable cross-year key: the format itself differs by vintage (see AGENTS.md). |
| `port_name` | string | Port name, as deemed by legislation or by municipality (USACE's own definition). |
| `port_type` | string | Derived. 'coastal', 'inland' or 'great_lakes', decoded from the source's TYPE code (C/I/L). USACE's own data dictionary labels L as 'Lake'; this catalog uses 'great_lakes' since every L-coded port in this release sits on the Great Lakes/St. Lawrence Seaway system. |
| `state` | string | Derived. Two-letter USPS state/territory code, parsed from port_name (the source carries no separate state column). NULL where no code could be parsed. A port whose name embeds more than one state (for example 'New York, NY & NJ') keeps only the first; see AGENTS.md. |
| `rank` | int32 | Numerical rank (1-150) by total tonnage for this vintage, as the source reports it (USACE's own data dictionary definition). |
| `total_tons` | int64 | Total commodity tonnage (short tons). total_tons = domestic_tons + foreign_tons, measured exactly for every row in this vintage. |
| `foreign_tons` | int64 | Foreign commodity tonnage (short tons). foreign_tons = import_tons + export_tons, measured exactly for every row in this vintage. |
| `domestic_tons` | int64 | Domestic commodity tonnage (short tons). |
| `import_tons` | int64 | Import commodity tonnage (short tons). |
| `export_tons` | int64 | Export commodity tonnage (short tons). |
| `net_export_share` | float64 | Derived. (export_tons - import_tons) / foreign_tons: a zero-anchored net-export share of this port's foreign trade, positive where exports exceed imports. NULL where foreign_tons is 0 (no foreign trade to take a share of, not a withheld value). Drives the 'Import vs export balance' style. |
| `county_geoid` | string | Derived. Census county GEOID, from a point-in-polygon spatial join against US Census TIGER counties (tools/lib/tiger_join.py's spatial_join). NULL where this port's point falls outside every county polygon, which happens for a port point that plots over open water (see the geometry column and AGENTS.md); not a withheld value. |
| `state_geoid` | string | Derived. Two-digit Census state FIPS code, the first two characters of county_geoid. NULL under the same condition as county_geoid. |
| `geometry` | geometry | Point (WKB, OGC:CRS84), reprojected from the source's own Web Mercator (EPSG:3857). USACE defines ports by port limits or Corps projects and these points are port-area centroids, not building or dock footprints: some points (river and harbor ports especially) fall over open water. This catalog does not move or 'fix' them. |
| `bbox` | struct | Derived. GeoParquet 1.1 bounding-box covering column (xmin, ymin, xmax, ymax); for a point it repeats the coordinates. |

Generated from `table:columns` in [collection.json](collection.json); see
the [agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Total tonnage (default) | Circles sized by total tonnage; the largest Gulf Coast ports dominate. |
| Foreign vs domestic | Colored by foreign share of total tonnage, separating export/import gateways from domestic river and lake ports. |
| Import vs export balance | A zero-anchored diverging ramp on (exports minus imports) / foreign tonnage: blue where a port exports more than it imports, orange where it imports more. |
| Port type | Categorical by port_type: coastal, inland or great_lakes. |
| Great Lakes & inland highlight | Great Lakes and inland river ports highlighted in color, coastal ports dimmed to grey, isolating the non-coastal waterway network. |

## Source and license

Producer: [United States Army Corps of Engineers (USACE)](https://www.iwr.usace.army.mil/About/Technical-Centers/NDC-Navigation-and-Civil-Works-Decision-Support/).
Original source: [BTS National Transportation Atlas Database (NTAD): Principal Ports (USACE Waterborne Commerce Statistics Center)](https://doi.org/10.21949/1522248).
- [Principal Ports 2013-Present (ROSA P archive, nine annual vintages: 2013-2016, 2018, 2019, 2022-2024)](https://doi.org/10.21949/1520847)
- [NTAD Principal Ports live feature service (geo.dot.gov, layer 0, "principal_ports")](https://geo.dot.gov/server/rest/services/hosted/principal_ports_view/FeatureServer/0)

License: [Public domain (US government work)](https://doi.org/10.21949/1520847). The National Transportation Library's own README for this dataset states "These data are in the Public Domain." STAC has no SPDX identifier for a US-government-work dedication, so `license` is `other` with this link, the same choice `energy/eia860m_generators` makes for a different public-domain federal source.

Attribution: *U.S. Department of Defense (DOD), United States Army Corps of Engineers (USACE); U.S. Department of Transportation, Bureau of Transportation Statistics (BTS) National Transportation Atlas Database (NTAD) [distributor]*

Cite as: *U.S. Department of Defense (DOD), United States Army Corps of Engineers (USACE), U.S. Department of Transportation, Bureau of Transportation Statistics (BTS) [distributor]. Principal Ports 2013-Present [datasets]. https://doi.org/10.21949/1520847*

Changes from the source: snake_case column names; `port_type` is derived by decoding the source TYPE code (C/I/L) to coastal/inland/great_lakes per USACE's own data dictionary (the dictionary's own label for `L` is "Lake"; every L-coded port in this release is on a Great Lakes state and the Great Lakes/St. Lawrence Seaway system, so this catalog uses the more specific "great_lakes" label); `state` is derived by parsing the two-letter postal code USACE embeds in `port_name` (see AGENTS.md for the measured match rate and the three multi-state ports), since this release carries no separate state column. Geometry is reprojected from the source's own Web Mercator (EPSG:3857) to OGC:CRS84. Every other value is as published, including ports whose point geometry falls over open water rather than on a pier or building footprint (see AGENTS.md's centroid quirk).
The producer does not endorse this mirror.
