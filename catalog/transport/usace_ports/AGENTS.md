# Agent guide: USACE Principal Ports

GeoParquet 1.1 with WKB points in OGC:CRS84 (longitude, latitude) and a
`bbox` covering column. One row for each port of the NTAD 2024
edition. Tonnage is in short tons.

Data: `https://data.source.coop/portolan-mirrors/us-federal-data/transport/usace_ports/usace_ports.parquet`

## Keys

| Column | Use |
|---|---|
| `port_code` | USACE port code, as text. Unique in this edition. |
| `port_name` | Port name. Unique in this edition. |
| `rank` | Rank by total tonnage, 1 to 150. Unique in this edition. |
| `county_geoid` | Census county GEOID. Joins to [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json) counties. |
<!-- claim-check: usace-key-distinct-counts
SELECT count(DISTINCT port_code) AS codes, count(DISTINCT port_name) AS names, count(DISTINCT rank) AS ranks FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/usace_ports/usace_ports.parquet') HAVING codes != 150 OR names != 150 OR ranks != 150;
-->

## Source definitions

The edition has a metadata file (`Principal_Ports.xml`) and a data
dictionary (`Principal_Ports.xlsx`). They are in the edition package of
the [ROSA P archive](https://doi.org/10.21949/1520847).

- Abstract: "The ports are defined by port limits or Corps projects. The determination for the published Principal Ports is based upon the total tonnage for the port for the particular year, therefore the top 150 list can vary from year to year."
- Tonnage year: the abstract states "Data as of CY 2022." The Entity and Attribute Overview in the same file states "Data as of CY 2021." This catalog uses the year in the abstract.
  The `usace:data_year` field and the temporal extent of collection.json
  hold 2022. The `usace:ntad_edition` field holds 2024, the
  `NTAD<year>` label of the edition file.
- Unit: the data dictionary gives "short tons" as the unit of `TOTAL`,
  `FOREIGN_`, `DOMESTIC`, `IMPORTS` and `EXPORTS`.
- `TYPE`: "Port type as identified by its geography." with the values
  C = "Coastal", I = "Inland" and L = "Lake".
- Missing values: the data dictionary gives a numeric range for each
  tonnage column and lists no code for a missing value.

## Quirks

- The source gives one point for each port. Do not use the point as the
  location of a dock or a terminal.
- `state` is derived. This edition has no state column. The builder takes
  the first two-letter USPS code in `port_name`. 0
  port(s) have a NULL `state`. 3 port name(s) hold more than one code, and `state` has the first: `Duluth-Superior, MN and WI` -> `MN`; `Mid-America Port, IA, IL and MO` -> `IA`; `New York, NY & NJ` -> `NY`.
- `port_type` is `great_lakes` where the source `TYPE` is L. The `great_lakes` ports of this edition are in these states: IL, IN, MI, MN, OH, WI.
- 94 port names are in the 2024 edition and in the 2023 edition with `EXPORTS` not equal to `IMPORTS` in each. For 86 of them, the larger of the two columns is not the same column in the two editions. This catalog publishes the two columns as the 2024 edition has them. Compare with a second source before you use `import_tons`, `export_tons` or `net_export_share` for the direction of trade.
- 47 port(s) have `foreign_tons` = 0 (38 inland, 8 coastal, 1 great_lakes).
  Their `net_export_share` is NULL.
- `total_tons` = `domestic_tons` + `foreign_tons` and `foreign_tons` =
  `import_tons` + `export_tons` in 150 of 150
  rows.
- `county_geoid` comes from a point-in-polygon join to TIGER/Line
  counties. 0 of 150 port(s) have a NULL
  `county_geoid`.
- Geometry is OGC:CRS84 in degrees. For a distance in metres, run
  `SET geometry_always_xy = true;` and then use `ST_Distance_Sphere`.
<!-- claim-check: usace-tonnage-identities
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/usace_ports/usace_ports.parquet') WHERE total_tons != domestic_tons + foreign_tons OR foreign_tons != import_tons + export_tons HAVING n != 0;
-->

## Editions in the archive

The [ROSA P archive](https://doi.org/10.21949/1520847) holds 9 editions. The
builder reads each one and measures the values below. The edition number
is the `NTAD<year>` label in the file name.

| Edition | File in the archive | Rows | `PORT` value of the first port in name order | `PORT_NAME` values also in the 2024 edition |
|---|---|---:|---|---:|
| 2013 | `NTAD2013_SHP_Final_Major_Ports_2013.zip` | 150 | `C505` | 50 |
| 2014 | `NTAD2014_SHP_Final_Major_Ports_2014.zip` | 150 | `C0505` | 50 |
| 2015 | `NTAD2015_SHP_Final_Major_Ports_2015.zip` | 150 | `C0505` | 49 |
| 2017 | `NTAD2017_SHP_Final_Major_Ports_2016_10_13.zip` | 150 | `C0505` | 51 |
| 2018 | `NTAD2018_SHP_Final_Major_Ports_2018_10_24.zip` | 150 | `C505` | 50 |
| 2019 | `NTAD2019_GDB_Final_Major_Ports_2019_12_17.gdb.zip` | 150 | `C505` | 50 |
| 2022 | `NTAD2022_GDB_Final_Principal_Ports_2022_08_09.gdb.zip` | 150 | `505.0` | 127 |
| 2023 | `NTAD2023_GDB_Final_Principal_Ports_2023_01_18.zip` | 150 | `505.0` | 127 |
| 2024 (this collection) | `NTAD2024_GDB_Final_Principal_Ports_2024_10_29.zip` | 150 | `505` | 150 |

The form of the `PORT` code and the port names change between editions,
so this collection does not join them into one table by year.

## Recipes

Ports with the most total tonnage:

```sql
SELECT port_name, state, total_tons
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/usace_ports/usace_ports.parquet')
ORDER BY total_tons DESC LIMIT 5;
```

Result:

| Port | `state` | Total tons |
|---|---|---:|
| Houston Port Authority, TX | TX | 293,833,530 |
| South Louisiana, LA, Port of | LA | 226,188,142 |
| Corpus Christi, TX | TX | 174,327,410 |
| New York, NY & NJ | NY | 141,290,423 |
| Port of Long Beach, CA | CA | 92,958,926 |

Ports with the largest `export_tons` minus `import_tons`:

```sql
SELECT port_name, state, export_tons - import_tons AS net_export_tons
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/usace_ports/usace_ports.parquet')
WHERE foreign_tons > 0
ORDER BY net_export_tons DESC
LIMIT 10;
```

Great Lakes and inland ports:

```sql
SELECT port_name, state, port_type, total_tons
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/usace_ports/usace_ports.parquet')
WHERE port_type IN ('great_lakes', 'inland')
ORDER BY total_tons DESC
LIMIT 10;
```

Ports within 50 km of a point, with a `bbox` filter first:

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT port_name, state, total_tons,
       round(ST_Distance_Sphere(geometry, ST_Point(-95.37, 29.76)) / 1000, 1) AS km
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/usace_ports/usace_ports.parquet')
WHERE bbox.xmin BETWEEN -97 AND -93 AND bbox.ymin BETWEEN 27.7 AND 31.7
  AND ST_Distance_Sphere(geometry, ST_Point(-95.37, 29.76)) < 50000
ORDER BY km;
```

## How this collection is built

[`tools/build_usace.py`](https://github.com/portolan-mirrors/us-federal-data/blob/main/tools/build_usace.py) downloads the ROSA P archive,
finds the newest `NTAD<year>` edition in it, and reads the vector layer
of that edition. It changes the column names to snake_case, derives
`port_type`, `state` and `net_export_share`, and adds `county_geoid` with
a point-in-polygon join. It sorts the rows with `gpio sort hilbert` and
makes the PMTiles with `tylertoo`. The authored metadata is in
[`.portolan/metadata.yaml`](https://github.com/portolan-mirrors/us-federal-data/blob/main/catalog/transport/usace_ports/.portolan/metadata.yaml).

## Related

- [World Port Index (NGA Pub. 150)](https://github.com/portolan-sdi/portolan-data/issues/62):
  a dataset request in portolan-data.
- [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json): the counties for
  `county_geoid`.
