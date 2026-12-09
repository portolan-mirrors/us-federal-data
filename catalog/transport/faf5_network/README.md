# FAF5 network

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_network/collection.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)

The highway network of the [Freight Analysis Framework, version
5](https://faf.ornl.gov/faf5/) (FAF5), with assigned truck tonnage joined to each
link. The [NTAD item record](https://www.arcgis.com/sharing/rest/content/items/b33d6a096bb94ca6b5cf5d96bf68a682?f=json) for
the network layer states: "The FAF (Version 5) Network contains 487,394
link features. All link features are topologically connected to permit
network pathbuilding and vehicle assignment using a variety of
assignment algorithms." The [NTAD item
record](https://www.arcgis.com/sharing/rest/content/items/9343414b46794fb8be9867db2d1ccb75?f=json) for the assignment
results states: "Each data table can be linked to the FAF5 network geography to display truck flows by link."

This file has 487,394 links. 316,070 of them
have a tonnage value for at least one of the model years 2017, 2022 and 2050. The
[agent guide](AGENTS.md) has the keys, the quirks and tested queries.
<!-- claim-check: faf5-network-row-count
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_network/faf5_network.parquet') HAVING n != 487394;
-->
<!-- claim-check: faf5-network-having-tonnage-count
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_network/faf5_network.parquet') WHERE tot_tons_2017 IS NOT NULL OR tot_tons_2022 IS NOT NULL OR tot_tons_2050 IS NOT NULL HAVING n != 316070;
-->

## Quick Start

The heaviest links in 2022:

```sql
INSTALL spatial; LOAD spatial;
SELECT road_name, state, class_description, round(tot_tons_2022) AS tons_k
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_network/faf5_network.parquet')
WHERE class_code != 50
ORDER BY tot_tons_2022 DESC NULLS LAST, link_id LIMIT 10;
```

Result, thousand tons:

| road_name | state | class_description | tons_k |
|---|---|---|---:|
| NY 304 | NY | Arterial or Major Collector | 96,273 |
| S CENTINELA AVE | CA | Arterial or Major Collector | 87,243 |
| S CENTINELA AVE | CA | Arterial or Major Collector | 85,603 |
| NULL | TX | Arterial or Major Collector | 82,258 |
| CLINTON DR | TX | Arterial or Major Collector | 81,012 |
| CLINTON DR | TX | Arterial or Major Collector | 81,012 |
| SUNLAND BLVD | CA | Arterial or Major Collector | 77,481 |
| I 610 | TX | Interstate Highway | 76,761 |
| I 610 | TX | Interstate Highway | 76,761 |
| I 610 | TX | Interstate Highway | 76,761 |

The query removes the 3,795 links with `class_code` 50, which the BTS data dictionary names "Centroid Connector".

## Join to the zones

In this release, `faf_zone` has fewer than 3 characters on 83,285 links (19 codes). The leading zero is not there: the file holds '11' for zone '011'. A join on `faf_zone` equal to `faf5_zones.faf_zone` matches 402,351 links. A join on `lpad(faf_zone, 3, '0')` matches 485,636 links. `faf_zone_name` is NULL on the links with a short code.
<!-- claim-check: faf5-network-short-zone-codes
INSTALL spatial; LOAD spatial; SELECT count(*) FILTER (WHERE length(faf_zone) < 3) AS short, count(*) FILTER (WHERE faf_zone IN (SELECT faf_zone FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/faf5_zones.parquet'))) AS direct, count(*) FILTER (WHERE lpad(faf_zone, 3, '0') IN (SELECT faf_zone FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/faf5_zones.parquet'))) AS padded FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_network/faf5_network.parquet') HAVING short != 83285 OR direct != 402351 OR padded != 485636;
-->

`faf_zone` is NULL on 1,758 links. Their `state` values are ON (1,075), QC (465), AB (119), NB (67), BC (23) and YT (9). `state_fips` is NULL on all of them. The BTS data dictionary defines `FAFZONE` for "US roads only".

```sql
INSTALL spatial; LOAD spatial;
SELECT z.faf_zone, z.faf_zone_name, count(*) AS links
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_network/faf5_network.parquet') n
JOIN read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/faf5_zones.parquet') z
  ON z.faf_zone = lpad(n.faf_zone, 3, '0')
GROUP BY 1, 2 ORDER BY links DESC, 1 LIMIT 5;
```

Result:

| faf_zone | faf_zone_name | links |
|---|---|---:|
| 061 | Los Angeles-Long Beach, CA  CFS Area | 20,098 |
| 489 | Remainder of Texas | 17,704 |
| 484 | Dallas-Fort Worth, TX-OK  CFS Area (TX Part) | 13,192 |
| 559 | Remainder of Wisconsin | 12,580 |
| 363 | New York-Newark, NY-NJ-CT-PA  CFS Area (NY Part) | 12,448 |

## Suggested uses

- Compare `tot_tons_2017` with `tot_tons_2050` on a link, or use
  `tonnage_growth_2017_2050`.

## Limitations

- The tonnage and trip values are results of a model assignment. They
  are not traffic counts.
- The file holds the `All` columns of the `FAF5 Total Truck Flows by
  Commodity` table of each year. It does not hold the commodity group
  columns or the other tables of the assignment results.
- The data dictionary in the [assignment results
  zip](https://www.arcgis.com/home/item.html?id=9343414b46794fb8be9867db2d1ccb75) names four years: "This data package includes files with results from FAF5 2017, 2022, 2030, and 2050 baseline assignments".
  The zip has folders for 2017, 2022 and 2050 only.
- The 2050 folder of the zip has two total truck flow tables:
  `FAF5 Total Truck Flows by Commodity 2050.csv` and `FAF5 Total Truck Flows by Commodity_2050Base.csv`. This collection uses the second. The data dictionary
  gives the year suffixes "(17, 22, 30, 50Base)".
- The collection bbox is [-167.0152, 18.9147, -66.9801,
  71.3198] (lon/lat).

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`faf5_network.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_network/faf5_network.parquet) | 150.2 MB |
| PMTiles | [`faf5_network.pmtiles`](https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_network/faf5_network.pmtiles) | 184.3 MB |

Row count: 487,394 (`table:row_count` in
[collection.json](collection.json)).

## Schema

| Column | Type | Description |
|---|---|---|
| `link_id` | int64 | NTAD `ID` as int64. BTS data dictionary: "Unique identifier for road segment to link to FAF5 assignment flow tables". Primary key: each row has a different value. |
| `source_id` | int32 | NTAD `ID` as the feature service returns it. Equal to link_id on all rows. |
| `length_miles` | double | NTAD `LENGTH`. BTS data dictionary: "Length of arc (miles)". Unit: miles. |
| `direction` | int32 | NTAD `DIR`. BTS data dictionary: "Freight direction for freight modeling". Codes: 0 = Two-way roadway, 1 = One-way roadway. The file also holds -1 on 391 rows, with no entry in the dictionary. |
| `road_name` | string | NTAD `Road_Name`. BTS data dictionary: "Common local road name or sign route number". |
| `sign_route` | string | NTAD `Sign_Rte`. BTS data dictionary: "Sign route number and classification". |
| `class_code` | double | NTAD `Class`. BTS data dictionary: "Two-digit code for type of road feature (useful for selecting subsets of road features based on function or operational characteristics)". Codes: 11 = Interstate Highway, 12 = Other Controlled Access Highway, 13 = Non-Controlled Access Interstate (Alaska only), 14 = Arterial or Major Collector, 15 = Local Road, 16 = Frontage/Service Road, 17 = Traffic Circle, 18 = Turn Lane/Crossover, 19 = Facility Access/Circulator Road, 21 = System Ramp, 22 = Ramp, 23 = Collector/Distributor Lane, 33 = Express Lane, 36 = Administrative/Service Road, 41 = Ferry Route, 50 = Centroid Connector. NULL on 4 rows. |
| `class_description` | string | NTAD `Class_Description`. BTS data dictionary: "Type of road feature description". Free text. It does not always equal the dictionary text of class_code: group on class_code. The agent guide has the counts. |
| `state` | string | NTAD `STATE`. BTS data dictionary: "2-character postal abbreviation of state or province where road segment is located". |
| `state_fips` | string | NTAD `STFIPS`. BTS data dictionary: "2-digit FIPS code of state where road segment is located (US roads only)". |
| `county_name` | string | NTAD `County_Name`. BTS data dictionary: "Name of county where road segment is located (US roads only)". |
| `county_fips` | string | NTAD `CTFIPS`. BTS data dictionary: "5-digit FIPS code of state and county where road segment is located (US roads only)". NULL on 5,554 rows. |
| `faf_zone` | string | Derived. NTAD `FAFZONE` as text. BTS data dictionary: "3-digit code of FAF zone where road segment is located (US roads only)". In this release 83,285 rows hold a code with fewer than 3 characters, for example '11' for zone '011'. Join with lpad(faf_zone, 3, '0'). NULL on 1,758 rows. |
| `faf_zone_name` | string | Derived. `faf_zone_name` of the zone, from FAF5_metadata.xlsx. NULL on 85,043 rows: the rows with a NULL faf_zone or a short code. |
| `functional_class` | double | NTAD `F_Class`. BTS data dictionary: "FHWA highway functional class designation". Codes: 1 = Interstate, 2 = Principal Arterial - Other Freeways and Expressways, 3 = Principal Arterial - Other, 4 = Minor Arterial, 5 = Major Collector, 6 = Minor Collector, 7 = Local. The file also holds 10 on 1 row, with no entry in the dictionary. NULL on 21,771 rows. |
| `facility_type` | double | NTAD `Facility_Type`. BTS data dictionary: "FHWA highway facility type designation". Codes: 1 = One-Way Roadway, 2 = Two-Way Roadway, 3 = N/A, 4 = Ramp, 5 = Non-Mainline, 6 = Non-Inventory Direction, 7 = Planned/Unbuilt. NULL on 94,280 rows. |
| `nhs_code` | double | NTAD `NHS`. BTS data dictionary: "National Highway System (NHS) designation". Codes: 0 = Not on NHS, 1 = Interstate, 3 = Non-Interstate STRAHNET, 4 = STRAHNET Connector, 7 = Other NHS, 8 = Approved Intermodal Connector, 9 = NHS Intermodal and STRAHNET Connector, 10 = Principal Arterial added under MAP21, 11 = Non-Inventory Travel Direction (not included in NHS mileage), 12 = NHS Ramp or Connector (not included in NHS mileage). NULL on 165,368 rows. |
| `strahnet_code` | double | NTAD `STRAHNET`. BTS data dictionary: "Strategic Highway Network (STRAHNET) designation". Codes: 1 = Mainline STRAHNET Route, 2 = STRAHNET Connector, 3 = Non-Interstate STRAHNET. The file also holds 11 on 44,987 rows and 12 on 7,579 rows, with no entry in the dictionary. NULL on 385,687 rows. |
| `truck_restriction` | string | NTAD `Truck`. BTS data dictionary: "Truck restrictions or permissions". Codes: Prohibited = No trucks allowed, Reserved = Truck-only or truck priority lane, Restrictions = Limits on truck size, weight, or specific cargo. NULL on 483,029 rows. |
| `ab_lanes` | double | NTAD `AB_Lanes`. BTS data dictionary: "Number of thru lanes in the direction of travel (or inventory direction on 2-way roads)". |
| `ba_lanes` | double | NTAD `BA_Lanes`. BTS data dictionary: "Number of thru lanes in the non-inventory direction on 2-way roads". |
| `speed_limit` | double | NTAD `Speed_Limit`. BTS data dictionary: "Posted speed limit". Unit: miles per hour. |
| `toll_type` | double | NTAD `Toll_Type`. BTS data dictionary: "Type of toll facility". Codes: 1 = Conventional Toll Facility, 2 = HOT/Managed Lane, 3 = Ferry Route. NULL on 479,382 rows. |
| `ab_tons_2017` | double | Assignment column "AB Tons_17 All". Assignment data dictionary, field "AB Tons_{year} {type}": "Annual Truck KTons Flow in the AB Topology Direction, All commodities". NULL on 171,324 rows, 0 on 7,987 rows. |
| `ba_tons_2017` | double | Assignment column "BA Tons_17 All". Assignment data dictionary, field "BA Tons_{year} {type}": "Annual Truck KTons Flow in the BA Topology Direction, All commodities". NULL on 171,324 rows, 0 on 215,277 rows. |
| `tot_tons_2017` | double | Assignment column "TOT Tons_17 All". Assignment data dictionary, field "TOT Tons_{year} {type}": "Annual Truck KTons Flow in the Both Directions, All commodities". NULL on 171,324 rows, 0 on 53 rows. |
| `ab_trips_2017` | double | Assignment column "AB Trips_17 All". Assignment data dictionary, field "AB Trips_{year} {type}": "Daily Truck Trips Flow in the AB Topology Direction, All commodities". NULL on 171,324 rows, 0 on 8,053 rows. |
| `ba_trips_2017` | double | Assignment column "BA Trips_17 All". Assignment data dictionary, field "BA Trips_{year} {type}": "Daily Truck Trips Flow in the BA Topology Direction, All commodities". NULL on 171,324 rows, 0 on 215,288 rows. |
| `tot_trips_2017` | double | Assignment column "TOT Trips_17 All". Assignment data dictionary, field "TOT Trips_{year} {type}": "Daily Truck Trips Flow in the Both Directions, All commodities". NULL on 171,324 rows, 0 on 105 rows. |
| `ab_tons_2022` | double | Assignment column "AB Tons_22 All". Assignment data dictionary, field "AB Tons_{year} {type}": "Annual Truck KTons Flow in the AB Topology Direction, All commodities". NULL on 171,499 rows, 0 on 7,979 rows. |
| `ba_tons_2022` | double | Assignment column "BA Tons_22 All". Assignment data dictionary, field "BA Tons_{year} {type}": "Annual Truck KTons Flow in the BA Topology Direction, All commodities". NULL on 171,499 rows, 0 on 215,169 rows. |
| `tot_tons_2022` | double | Assignment column "TOT Tons_22 All". Assignment data dictionary, field "TOT Tons_{year} {type}": "Annual Truck KTons Flow in the Both Directions, All commodities". NULL on 171,499 rows, 0 on 58 rows. |
| `ab_trips_2022` | double | Assignment column "AB Trips_22 All". Assignment data dictionary, field "AB Trips_{year} {type}": "Daily Truck Trips Flow in the AB Topology Direction, All commodities". NULL on 171,499 rows, 0 on 8,052 rows. |
| `ba_trips_2022` | double | Assignment column "BA Trips_22 All". Assignment data dictionary, field "BA Trips_{year} {type}": "Daily Truck Trips Flow in the BA Topology Direction, All commodities". NULL on 171,499 rows, 0 on 215,188 rows. |
| `tot_trips_2022` | double | Assignment column "TOT Trips_22 All". Assignment data dictionary, field "TOT Trips_{year} {type}": "Daily Truck Trips Flow in the Both Directions, All commodities". NULL on 171,499 rows, 0 on 122 rows. |
| `ab_tons_2050` | double | Assignment column "AB Tons_50Base All". Assignment data dictionary, field "AB Tons_{year} {type}": "Annual Truck KTons Flow in the AB Topology Direction, All commodities". NULL on 171,499 rows, 0 on 7,964 rows. |
| `ba_tons_2050` | double | Assignment column "BA Tons_50Base All". Assignment data dictionary, field "BA Tons_{year} {type}": "Annual Truck KTons Flow in the BA Topology Direction, All commodities". NULL on 171,499 rows, 0 on 215,167 rows. |
| `tot_tons_2050` | double | Assignment column "TOT Tons_50Base All". Assignment data dictionary, field "TOT Tons_{year} {type}": "Annual Truck KTons Flow in the Both Directions, All commodities". NULL on 171,499 rows, 0 on 43 rows. |
| `ab_trips_2050` | double | Assignment column "AB Trips_50Base All". Assignment data dictionary, field "AB Trips_{year} {type}": "Daily Truck Trips Flow in the AB Topology Direction, All commodities". NULL on 171,499 rows, 0 on 8,007 rows. |
| `ba_trips_2050` | double | Assignment column "BA Trips_50Base All". Assignment data dictionary, field "BA Trips_{year} {type}": "Daily Truck Trips Flow in the BA Topology Direction, All commodities". NULL on 171,499 rows, 0 on 215,172 rows. |
| `tot_trips_2050` | double | Assignment column "TOT Trips_50Base All". Assignment data dictionary, field "TOT Trips_{year} {type}": "Daily Truck Trips Flow in the Both Directions, All commodities". NULL on 171,499 rows, 0 on 79 rows. |
| `tonnage_growth_2017_2050` | double | Derived. tot_tons_2050 minus tot_tons_2017. NULL when one of the two is NULL. Negative on 3,625 rows, 0 on 36 rows and positive on 312,234 rows. |
| `geometry` | geometry | Link geometry from the NTAD feature service, OGC:CRS84. |
| `bbox` | struct | Derived. GeoParquet 1.1 bounding-box covering column. |

Generated from `table:columns` in [collection.json](collection.json); see
the [agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Truck tonnage (2022) (default) | Line color and width by `tot_tons_2022`. A thin pale line shows a link with a NULL value. |
| Truck tonnage growth 2017-2050 | Line color by `tonnage_growth_2017_2050`: plum for a negative value, teal for a positive value. Width by the size of the change. Links with a NULL value for 2017 or 2050 are not drawn. |

## Source and license

Producer: [Bureau of Transportation Statistics](https://www.bts.gov/), [Federal Highway Administration](https://ops.fhwa.dot.gov/freight/freight_analysis/faf/).
Original source: [FHWA/BTS Freight Analysis Framework, version 5 (FAF5) Network Links and Highway Network Assignments](https://www.arcgis.com/home/item.html?id=b33d6a096bb94ca6b5cf5d96bf68a682).
- [NTAD Freight Analysis Framework (FAF5) Highway Network Assignments (ArcGIS item page; zip of CSV tables)](https://www.arcgis.com/home/item.html?id=9343414b46794fb8be9867db2d1ccb75)
- [BTS data dictionary for the FAF5 Network Links layer (workbook)](https://doi.org/10.21949/1529027)
- [FAF5 program page (Oak Ridge National Laboratory)](https://faf.ornl.gov/faf5/)

License: [Public domain (US government work)](https://www.arcgis.com/home/item.html?id=b33d6a096bb94ca6b5cf5d96bf68a682). The [NTAD item record](https://www.arcgis.com/sharing/rest/content/items/b33d6a096bb94ca6b5cf5d96bf68a682?f=json) for the network link layer states: "This NTAD dataset is a work of the United States government as defined in 17 U.S.C. § 101 and as such are not protected by any U.S. copyrights. This work is available for unrestricted public use." The accessInformation field of the same record reads: "Acknowledgment of the Federal Highway Administration (FHWA), the US Census Bureau, the Office Of Management and Budget (OMB), and the Bureau of Transportation Statistics (BTS) [distributor]." The attribution line of this collection follows it. The [NTAD item record](https://www.arcgis.com/sharing/rest/content/items/9343414b46794fb8be9867db2d1ccb75?f=json) for the assignment results has the same license statement.

Attribution: *Federal Highway Administration (FHWA), US Census Bureau, Office of Management and Budget (OMB), and Bureau of Transportation Statistics (BTS) [distributor], Freight Analysis Framework, version 5 (FAF5)*

Cite as: *U.S. Department of Transportation, Bureau of Transportation Statistics and Federal Highway Administration, Freight Analysis Framework, version 5 (FAF5) Network Links and Highway Network Assignments. National Transportation Atlas Database. https://faf.ornl.gov/faf5/*

Changes from the source: the link geometry and attributes come from the NTAD Network Links feature service, with new column names. The Schema table gives the NTAD name of each column. `FAFZONE` becomes the text column `faf_zone`. The truck tons and trips come from the `All` columns of the `FAF5 Total Truck Flows by Commodity` table of each model year in the assignment results. The builder joins them to the links on `ID` with a left join, so a link with no value in a table keeps NULL. For the last model year the builder reads the table with the `50Base` suffix. Columns marked *Derived.* are computed by this catalog; every other value is as BTS published it.
The producer does not endorse this mirror.
