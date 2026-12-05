# FAF5 network

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_network/collection.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)

The FAF5 highway network from FHWA/BTS's [Freight Analysis Framework,
version 5](https://faf.ornl.gov/faf5/) (FAF5), with FHWA's own
truck-tonnage assignment joined on. The National Transportation Atlas
Database (NTAD) item for the network itself states it "contains 487,394
link features," all "topologically connected to permit network
pathbuilding and vehicle assignment," covering "the 48 contiguous States
plus the District of Columbia, Alaska, and Hawaii." This collection
carries **487,394 links**; **316,070** of them carry an
assigned truck tonnage/trips value for at least one of the three model
years this builder joined on (2017, 2022, 2050). Read the
[AGENTS.md](AGENTS.md) guide for the `link_id` join key, the
NULL-vs-zero convention, and this collection's commodity-detail scope.
<!-- claim-check: faf5-network-row-count
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_network/faf5_network.parquet') HAVING n != 487394;
-->
<!-- claim-check: faf5-network-with-tonnage-count
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_network/faf5_network.parquet') WHERE tot_tons_2017 IS NOT NULL OR tot_tons_2022 IS NOT NULL OR tot_tons_2050 IS NOT NULL HAVING n != 316070;
-->

## Heaviest 2022 truck-tonnage links (measured)

| Road | State | 2022 total truck tons (thousand) |
|---|---|---:|
| CENTROID CONNECTOR | TX | 121,197 |
| CENTROID CONNECTOR | TX | 112,498 |
| CENTROID CONNECTOR | NY | 99,336 |
| CENTROID CONNECTOR | CA | 96,818 |
| NY 304 | NY | 96,273 |
| CENTROID CONNECTOR | CA | 95,511 |
| CENTROID CONNECTOR | CA | 92,869 |
| CENTROID CONNECTOR | CA | 87,838 |
| S CENTINELA AVE | CA | 87,243 |
| S CENTINELA AVE | CA | 85,603 |

A "CENTROID CONNECTOR" (NTAD class_code 50) is not a real road. It is
the model network's own link from a FAF5 zone's traffic centroid to the
real road network. Its assigned tonnage is the zone's whole loaded
traffic, not traffic on one street, which is why these connectors often
rank above every named road here.

## Quick Start

```sql
SELECT road_name, state, tot_tons_2022
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_network/faf5_network.parquet')
WHERE tot_tons_2022 IS NOT NULL
ORDER BY tot_tons_2022 DESC LIMIT 10;
```

## Suggested uses

- Minnesota's statewide freight plan states "the freight forecast for this freight plan is based on Federal Highway Administration's (FHWA) Freight Analysis Framework (FAF)" and uses FAF5 "to estimate the freight tonnage and value by mode in Minnesota by 2050" ([MinnesotaGO Statewide Freight Plan](https://www.dot.state.mn.us/minnesotago/freight/4-forecasts.html)), the same truck-assignment modeling this collection's network carries.
- FHWA's own assignment-results documentation states each of these tables "can be linked to the network geography to display truck flows by link" ("FAF 5 Assignment Flow Tables Data Dictionary"), which is exactly what this collection does.

Beyond those attested uses: identifying the highest-truck-tonnage
corridors for infrastructure or safety planning; comparing the 2017 and
2050 assignments to see where FHWA's own model expects truck tonnage to
grow fastest; joining `faf_zone` to `faf5_zones`/`faf5_flows` to connect
a specific link to the broader commodity flow passing through its zone.

## Limitations

**This is a modeled assignment, not a traffic count.** FHWA assigns
FAF5's zone-to-zone freight flows onto this network with a routing
model; it estimates what the network *should* carry given the flows, not
a measured vehicle count. Only three model years are carried
(2017, 2022, 2050 -- the download this builder used does not include
2030, even though FHWA's own assignment-results documentation describes
a four-year package); a link absent from a given year's assignment
output keeps NULL tonnage for that year, which almost always means "no
truck volume was assigned here," not "assigned zero." The 12-commodity
and single-unit/combination-unit/domestic/import/export breakdowns in
FHWA's own assignment download are not carried by this collection; join
`faf_zone` through to `faf5_flows` for commodity-level detail. The
measured spatial extent is
[-167.0152, 18.9147, -66.9801, 71.3198] (lon/lat).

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
| `link_id` | int64 | FAF5 Model network link ID. Primary key; the join target for the assignment-results tonnage/trips columns. |
| `source_id` | int32 | The same link ID as NTAD's own feature service publishes it (kept verbatim alongside link_id for traceability). |
| `length_miles` | double | Link length, miles, as NTAD publishes it. |
| `direction` | int32 | NTAD's own directionality code for this link. |
| `road_name` | string | Road name, as NTAD publishes it. |
| `sign_route` | string | Signed route number/name, where one exists. |
| `class_code` | double | NTAD road class code. |
| `class_description` | string | NTAD's own decoded class description (e.g. 'Interstate', 'Arterial or Major Collector'). |
| `state` | string | Two-letter state postal code. |
| `state_fips` | string | 2-digit state FIPS code. |
| `county_name` | string | County name as NTAD publishes it (not a FIPS code). |
| `county_fips` | string | 5-digit county FIPS code, as NTAD publishes it (county_fips, not independently verified against TIGER by this builder). |
| `faf_zone` | string | Derived. The FAFZONE attribute NTAD publishes on this link, re-typed as a zero-padded string matching faf5_zones.faf_zone; NULL where NTAD's own value is absent. |
| `faf_zone_name` | string | Derived. faf_zone decoded via faf5_zones' own code tables. |
| `functional_class` | double | NTAD F_Class (functional classification) code. |
| `facility_type` | double | NTAD Facility_Type code. |
| `nhs_code` | double | NTAD National Highway System code. Not decoded by this catalog; no verified NHS sub-code table was found during this build. |
| `strahnet_code` | double | NTAD STRAHNET (Strategic Highway Network) code. Not decoded by this catalog for the same reason. |
| `truck_restriction` | string | NTAD's own text ('Prohibited', 'Reserved', 'Restrictions') where this link carries a truck restriction; NULL where none applies. |
| `ab_lanes` | double | Lane count, AB (forward topology) direction. |
| `ba_lanes` | double | Lane count, BA (reverse topology) direction. |
| `speed_limit` | double | Posted speed limit, as NTAD publishes it. |
| `toll_type` | double | NTAD toll-type code, where one applies. |
| `ab_tons_2017` | double | Annual assigned truck tonnage (thousand tons), AB direction, model year 2017, from FHWA's Total Truck Flows assignment (all commodities, all trade types combined). NULL where this link carries no assigned truck volume in 2017 -- never a modeled zero. |
| `ba_tons_2017` | double | Annual assigned truck tonnage (thousand tons), BA direction, model year 2017, from FHWA's Total Truck Flows assignment (all commodities, all trade types combined). NULL where this link carries no assigned truck volume in 2017 -- never a modeled zero. |
| `tot_tons_2017` | double | Annual assigned truck tonnage (thousand tons), total, both direction, model year 2017, from FHWA's Total Truck Flows assignment (all commodities, all trade types combined). NULL where this link carries no assigned truck volume in 2017 -- never a modeled zero. |
| `ab_trips_2017` | double | Daily assigned truck trips, AB direction, model year 2017. Same NULL convention as the matching tons column. |
| `ba_trips_2017` | double | Daily assigned truck trips, BA direction, model year 2017. Same NULL convention as the matching tons column. |
| `tot_trips_2017` | double | Daily assigned truck trips, total, both direction, model year 2017. Same NULL convention as the matching tons column. |
| `ab_tons_2022` | double | Annual assigned truck tonnage (thousand tons), AB direction, model year 2022, from FHWA's Total Truck Flows assignment (all commodities, all trade types combined). NULL where this link carries no assigned truck volume in 2022 -- never a modeled zero. |
| `ba_tons_2022` | double | Annual assigned truck tonnage (thousand tons), BA direction, model year 2022, from FHWA's Total Truck Flows assignment (all commodities, all trade types combined). NULL where this link carries no assigned truck volume in 2022 -- never a modeled zero. |
| `tot_tons_2022` | double | Annual assigned truck tonnage (thousand tons), total, both direction, model year 2022, from FHWA's Total Truck Flows assignment (all commodities, all trade types combined). NULL where this link carries no assigned truck volume in 2022 -- never a modeled zero. |
| `ab_trips_2022` | double | Daily assigned truck trips, AB direction, model year 2022. Same NULL convention as the matching tons column. |
| `ba_trips_2022` | double | Daily assigned truck trips, BA direction, model year 2022. Same NULL convention as the matching tons column. |
| `tot_trips_2022` | double | Daily assigned truck trips, total, both direction, model year 2022. Same NULL convention as the matching tons column. |
| `ab_tons_2050` | double | Annual assigned truck tonnage (thousand tons), AB direction, model year 2050, from FHWA's Total Truck Flows assignment (all commodities, all trade types combined). NULL where this link carries no assigned truck volume in 2050 -- never a modeled zero. |
| `ba_tons_2050` | double | Annual assigned truck tonnage (thousand tons), BA direction, model year 2050, from FHWA's Total Truck Flows assignment (all commodities, all trade types combined). NULL where this link carries no assigned truck volume in 2050 -- never a modeled zero. |
| `tot_tons_2050` | double | Annual assigned truck tonnage (thousand tons), total, both direction, model year 2050, from FHWA's Total Truck Flows assignment (all commodities, all trade types combined). NULL where this link carries no assigned truck volume in 2050 -- never a modeled zero. |
| `ab_trips_2050` | double | Daily assigned truck trips, AB direction, model year 2050. Same NULL convention as the matching tons column. |
| `ba_trips_2050` | double | Daily assigned truck trips, BA direction, model year 2050. Same NULL convention as the matching tons column. |
| `tot_trips_2050` | double | Daily assigned truck trips, total, both direction, model year 2050. Same NULL convention as the matching tons column. |
| `tonnage_growth_2017_2050` | double | Derived. tot_tons_2050 minus tot_tons_2017; NULL unless both years have an assigned tonnage for this link. |
| `geometry` | geometry | Link geometry (LineString/MultiLineString), OGC:CRS84, as published by NTAD's live feature service. |
| `bbox` | struct | Derived. GeoParquet 1.1 bounding-box covering column. |

Generated from `table:columns` in [collection.json](collection.json); see
the [agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Truck tonnage (2022) (default) | Sequential plum/magenta line color and width by FHWA's assigned total truck tonnage, 2022; a thin grey line underneath catches every link with no assigned truck volume at all. |
| Truck tonnage growth 2017-2050 | Diverging line color (plum/magenta shrinking, teal growing, zero-anchored) by the change in assigned truck tonnage from 2017 to the 2050 forecast, width by the size of that change. |

## Source and license

Producer: [Bureau of Transportation Statistics](https://www.bts.gov/), [Federal Highway Administration](https://ops.fhwa.dot.gov/freight/freight_analysis/faf/).
Original source: [FHWA/BTS Freight Analysis Framework, version 5 (FAF5) Network Links and Highway Assignment Results](https://faf.ornl.gov/faf5/).
- [NTAD Freight Analysis Framework (FAF5) Network Links (ArcGIS Feature Service item page)](https://www.arcgis.com/home/item.html?id=b33d6a096bb94ca6b5cf5d96bf68a682)
- [FAF5 Highway Network Assignment Results (ArcGIS item; CSV collection)](https://www.arcgis.com/home/item.html?id=9343414b46794fb8be9867db2d1ccb75)
- [FAF5 landing page; the assignment dictionary ships inside the 750 MB assignment ZIP](https://faf.ornl.gov/faf5/)

License: [Public domain (US government work)](https://www.arcgis.com/home/item.html?id=b33d6a096bb94ca6b5cf5d96bf68a682). The National Transportation Atlas Database (NTAD) item for the network link layer states: "This NTAD dataset is a work of the United States government as defined in 17 U.S.C. § 101 and as such are not protected by any U.S. copyrights. This work is available for unrestricted public use." The same item's accessInformation field asks for "Acknowledgment of the Federal Highway Administration (FHWA), the US Census Bureau, the Office Of Management and Budget (OMB), and the Bureau of Transportation Statistics (BTS) [distributor]," which this collection's attribution line follows. The separate highway-assignment-results item this collection joins truck tonnage from carries the identical licenseInfo statement.

Attribution: *Federal Highway Administration (FHWA), US Census Bureau, Office of Management and Budget (OMB), and Bureau of Transportation Statistics (BTS) [distributor], Freight Analysis Framework, version 5 (FAF5)*

Cite as: *U.S. Department of Transportation, Bureau of Transportation Statistics and Federal Highway Administration, Freight Analysis Framework, version 5 (FAF5) Network Links and Highway Assignment Results. National Transportation Atlas Database. https://faf.ornl.gov/faf5/*

Changes from the source: network link geometry and attributes are queried from BTS's live NTAD ArcGIS feature service in pages of 1000 features (its own paging limit is 2000; this builder pages at half that for reliability) rather than downloaded as one file, because the service publishes no bulk shapefile/geodatabase export. Per-link truck tonnage and trips for model years 2017, 2022 and 2050 are extracted from the "FAF5 Total Truck Flows by Commodity" CSV in each year's assignment results (all trade types and truck classes combined; the 12 commodity-group and SU/CU/domestic/import/export breakdowns in that same download are not carried here, since this catalog's commodity detail lives in `faf5_flows`) and left-joined onto the network geometry on link `ID`; a link absent from the assignment output (fewer links carry assigned truck volume than exist in the full network) keeps NULL tonnage, never a zero. For model year 2050, the "...Commodity_2050Base" file is used rather than the sibling "...Commodity 2050" file in the same download, because it carries a later file-modification date (2022-04-05 vs. 2022-03-24); see AGENTS.md. This catalog could not determine which file FHWA considers canonical. Columns marked *Derived.* are computed by this catalog; every other value is as BTS/FHWA published it.
The producer does not endorse this mirror.
