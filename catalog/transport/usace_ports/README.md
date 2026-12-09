# USACE Principal Ports

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/transport/usace_ports/collection.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)

The 150 US ports in the NTAD 2024 edition of **Principal Ports**. The
US Army Corps of Engineers (USACE) compiles the dataset and the Bureau of
Transportation Statistics (BTS) distributes it in the
[National Transportation Atlas Database (NTAD)](https://doi.org/10.21949/1522248). The
edition metadata states: "The ports are defined by port limits or Corps projects. The determination for the published Principal Ports is based upon the total tonnage for the port for the particular year, therefore the top 150 list can vary from year to year." It also states
"Data as of CY 2022." Each port has total, domestic, foreign,
import and export tonnage in **short tons**, a `port_type` and a derived
`state`. Read [AGENTS.md](AGENTS.md) for the units, the keys and tested
queries.

## Port type

| `port_type` | Ports |
|---|---:|
| coastal | 88 |
| great_lakes | 23 |
| inland | 39 |

## Top 5 by total tonnage

| Rank | Port | `state` | Total tons |
|---|---|---|---:|
| 1 | Houston Port Authority, TX | TX | 293,833,530 |
| 2 | South Louisiana, LA, Port of | LA | 226,188,142 |
| 3 | Corpus Christi, TX | TX | 174,327,410 |
| 4 | New York, NY & NJ | NY | 141,290,423 |
| 5 | Port of Long Beach, CA | CA | 92,958,926 |

## Coverage

The extent of the points is
[-166.5499, 17.7527, -64.7324, 67.7268] (longitude,
latitude). The `state` column holds 38 distinct codes,
which include AK, HI, PR, VI. 0 port(s) have a
NULL `state`. 47 port(s) have `foreign_tons` = 0 and a
NULL `net_export_share`.
<!-- claim-check: usace-zero-foreign-count
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/usace_ports/usace_ports.parquet') WHERE foreign_tons = 0 HAVING n != 47;
-->

## Quick Start

```sql
INSTALL spatial; LOAD spatial;
SELECT port_name, state, port_type, total_tons
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/usace_ports/usace_ports.parquet')
ORDER BY total_tons DESC
LIMIT 10;
```

## Foreign share of tonnage by state

```sql
SELECT state, round(sum(foreign_tons) * 100.0 / sum(total_tons), 1) AS foreign_pct
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/usace_ports/usace_ports.parquet')
WHERE state IS NOT NULL
GROUP BY state
ORDER BY foreign_pct DESC
LIMIT 10;
```

## Suggested uses

- The BTS table [Tonnage of Top 50 U.S. Water Ports, Ranked by Total Tons](https://www.bts.gov/content/tonnage-top-50-us-water-ports-ranked-total-tons) gives the U.S. Army Corps of Engineers as its source: "Waterborne tonnage for principal U.S. ports and all 50 states and U.S. territories".
- BTS publishes [BETA - Hazard Exposure: Principal Ports](https://catalog.data.gov/dataset/beta-hazard-exposure-principal-ports). Its description states: "The dataset combines hazard data from FEMA, USGS, NOAA, and USDA with information for the top 150 Principal Ports as determined by the United States Army Corp of Engineers (USACE)."

Other uses: compare ports that have a high foreign share with ports that
have domestic tonnage only.

## Limitations

The live source now publishes a newer year than this collection. On 2026-12-09, the summary of the [NTAD catalog entry](https://geodata.bts.gov/datasets/usdot::principal-ports/about) held the text "for CY 2023". This collection holds 2022 tonnage. On the same date, 144 port codes were in the [BTS feature service](https://geo.dot.gov/server/rest/services/hosted/principal_ports_view/FeatureServer/0) and in this collection, and the total tonnage was different for 144 of them. For `Houston Port Authority, TX`, the service gave 309,531,236 short tons and this collection gives 293,833,530. This collection does not hold the newer data.
<!-- claim-check: usace-largest-port-total
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/usace_ports/usace_ports.parquet') WHERE port_code = '2031' AND total_tons = 293833530 HAVING n != 1;
-->

This collection holds one edition: NTAD 2024, with 2022
tonnage. The archive holds 8 more edition(s). Port codes and port names do not match across the editions. AGENTS.md shows the measured overlap. The source gives one point for each port. Do not use
the point as the location of a dock or a terminal.

94 port names are in the 2024 edition and in the 2023 edition with `EXPORTS` not equal to `IMPORTS` in each. For 86 of them, the larger of the two columns is not the same column in the two editions. This catalog publishes the two columns as the 2024 edition has them. Compare with a second source before you use `import_tons`, `export_tons` or `net_export_share` for the direction of trade.

`county_geoid` comes
from a point-in-polygon join to
[us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json) counties.
0 port(s) have a NULL `county_geoid`.
<!-- claim-check: usace-no-county-count
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/usace_ports/usace_ports.parquet') WHERE county_geoid IS NULL HAVING n != 0;
-->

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
| `port_code` | string | Source `PORT` column ("USACE assigned port code identifier"), stored as text. All values in this edition have digits only. The form of the code is not the same in all editions of the archive (see AGENTS.md). |
| `port_name` | string | Source `PORT_NAME` column. The data dictionary states "Port name as deemed by legistlation or by municipality." (spelling as in the source). |
| `port_type` | string | Derived. `coastal`, `inland` or `great_lakes`, from the source `TYPE` codes C ("Coastal"), I ("Inland") and L ("Lake"). This catalog writes `great_lakes` for L. |
| `state` | string | Derived. The first two-letter USPS code in `port_name`. This edition has no state column. NULL where the name has no code (0 row(s)). Not the state of `county_geoid` in 3 row(s) (see AGENTS.md). |
| `rank` | int64 | Source `RANK` column ("Numerical rank denoting the top 150 ports in total tonnage"). Values 1 to 150, each one time. |
| `total_tons` | int64 | Source `TOTAL` column ("Commodity tonnage total."), in short tons. Equal to domestic_tons + foreign_tons in all rows of this edition. |
| `foreign_tons` | int64 | Source `FOREIGN_` column ("Commodity tonnage foreign"), in short tons. Equal to import_tons + export_tons in all rows of this edition. |
| `domestic_tons` | int64 | Source `DOMESTIC` column ("Commodity tonnage domestic."), in short tons. |
| `import_tons` | int64 | Source `IMPORTS` column ("Commodity tonnage imports to port."), in short tons. |
| `export_tons` | int64 | Source `EXPORTS` column ("Commodity tonnage exports from port"), in short tons. |
| `net_export_share` | float64 | Derived. (export_tons - import_tons) / foreign_tons. Positive where `export_tons` is larger than `import_tons`. See the import and export quirk in AGENTS.md. NULL where foreign_tons is 0 (47 row(s)). |
| `county_geoid` | string | Derived. Census county GEOID from a point-in-polygon join to US Census TIGER/Line counties. NULL where the point is in no county polygon (0 row(s)). |
| `state_geoid` | string | Derived. The first two characters of `county_geoid`. |
| `geometry` | geometry | Point (WKB, OGC:CRS84). The source gives one point for each port. The builder reprojects the point if the source uses a different coordinate system. |
| `bbox` | struct | Derived. GeoParquet 1.1 bounding-box covering column (xmin, ymin, xmax, ymax). For a point, it repeats the coordinates. |

Generated from `table:columns` in [collection.json](collection.json); see
the [agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Total tonnage (default) | Circle size and color show total tonnage. |
| Foreign vs domestic | Color shows the foreign share of total tonnage. |
| Import vs export balance | Diverging ramp of `net_export_share` with the break at 0: blue where `export_tons` is larger than `import_tons`, orange where `import_tons` is larger. Ports with no foreign tonnage are grey. |
| Port type | One color for each `port_type`. |
| Great Lakes & inland highlight | `great_lakes` and `inland` ports are in color. `coastal` ports are grey. |

## Source and license

Producer: [United States Army Corps of Engineers (USACE)](https://www.iwr.usace.army.mil/About/Technical-Centers/NDC-Navigation-and-Civil-Works-Decision-Support/).
Original source: [BTS National Transportation Atlas Database (NTAD): Principal Ports](https://doi.org/10.21949/1522248).
- [Principal Ports 2013-Present (ROSA P archive of the NTAD editions)](https://doi.org/10.21949/1520847)
- [NTAD Principal Ports feature service (geo.dot.gov)](https://geo.dot.gov/server/rest/services/hosted/principal_ports_view/FeatureServer/0)

License: [Public domain (US government work)](https://doi.org/10.21949/1520847). The metadata file of the edition (`Principal_Ports.xml`, in the archive at the license link) states "This NTAD dataset is a work of the United States government as defined in 17 U.S.C. § 101 and as such are not protected by any U.S. copyrights. This work is available for unrestricted public use." The STAC `license` field is `other`.

Attribution: *U.S. Army Corps of Engineers (USACE), Navigation and Civil Works Decision Support, Waterborne Commerce Statistics Center; Bureau of Transportation Statistics (BTS), National Transportation Atlas Database (NTAD) [distributor]*

Cite as: *U.S. Army Corps of Engineers (USACE); Bureau of Transportation Statistics (BTS) [distributor]. Principal Ports 2013-Present. https://doi.org/10.21949/1520847*

Changes from the source: column names are in snake_case. `port_type` is the source `TYPE` code as a word (C is `coastal`, I is `inland`, L is `great_lakes`). `state` is the first two-letter postal code in `port_name`, because this edition has no state column. `PORT` is stored as text. The builder reprojects the geometry to OGC:CRS84. Columns marked *Derived.* are computed by this catalog. All other values are as published.
The producer does not endorse this mirror.
