# Agent guide: FAF5 network

`https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_network/faf5_network.parquet`

GeoParquet 1.1 in OGC:CRS84, one row for each link. The coordinates are
longitude and latitude in degrees. For a length or a distance in metres,
run `SET geometry_always_xy = true;` and then use a spheroid function
such as `ST_Length_Spheroid`, or project the geometry first. DuckDB 2.0
stops with an error if the setting is absent.
<!-- claim-check: faf5-network-crs84-degrees
SELECT 'crs key' WHERE NOT EXISTS (
  SELECT 1 FROM parquet_kv_metadata('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_network/faf5_network.parquet')
  WHERE decode(key) = 'geo' AND json_extract(decode(value), '$.columns.geometry.crs') IS NULL)
UNION ALL
SELECT 'bbox outside degrees' FROM (SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_network/faf5_network.parquet') WHERE bbox.xmin < -180 OR bbox.xmax > 180 OR bbox.ymin < -90 OR bbox.ymax > 90) WHERE n != 0;
-->

## Keys

| Column | Use |
|---|---|
| `link_id` | NTAD `ID`. Primary key. The assignment tables join to it. |
| `faf_zone` | Zone code. In this release 83,285 links hold a code with no leading zero, so join on `lpad(faf_zone, 3, '0')`. The README section "Join to the zones" gives the counts. NULL on 1,758 links. |

## Codes

The README Schema table gives the code tables of `direction`, `class_code`, `functional_class`, `facility_type`, `nhs_code`, `strahnet_code`, `truck_restriction`, `toll_type`. They come
from the [BTS data dictionary](https://doi.org/10.21949/1529027) for the layer.
The table also lists the values in the file that the dictionary does
not define.

## Tonnage and trips

For each model year (2017, 2022 and 2050) the file has `ab_`, `ba_` and `tot_`
columns for tons and for trips. The data dictionary in the [assignment
results zip](https://www.arcgis.com/home/item.html?id=9343414b46794fb8be9867db2d1ccb75) states:
"Note that all tons are in annual thousands of units and all trips are daily total truck trips." It defines `ab` and `ba` as the "AB
Topology Direction" and the "BA Topology Direction".

| Model year | `tot_tons` not NULL | `tot_tons` = 0 | `ab_tons` = 0 | `ba_tons` = 0 |
|---|---:|---:|---:|---:|
| 2017 | 316,070 | 53 | 7,987 | 215,277 |
| 2022 | 315,895 | 58 | 7,979 | 215,169 |
| 2050 | 315,895 | 43 | 7,964 | 215,167 |

## Quirks a query will hit

- NULL and 0 are different. A NULL means that the assignment table of
  that year gives no value for the link. The table above counts the
  links with a value of 0.
- 3,795 links have `class_code` 50, which the BTS data
  dictionary names "Centroid Connector". 7 of the 10
  links with the largest `tot_tons_2022` have this class. Filter with
  `class_code != 50` to leave them out.
- `road_name` can be NULL.
- The file has no column for 2030 and no commodity detail. The README
  section "Limitations" gives the scope.
- `class_description` is free text. On 782 links it is not the text that the BTS data dictionary gives for `class_code`, in 23 pairs of code and text. The largest are 'Turn Lane' for code 18 (302 links), 'Non-Freeway Interstate (Alaska)' for code 13 (200 links) and 'Ferry' for code 41 (191 links). Code 16 has 11 texts, for example 'Frontage/Servise Road'. The file has 31 texts for 16 codes. Group and filter on `class_code`, and read the name from the README Schema table.
<!-- claim-check: faf5-network-class-description-text
SELECT 'totals' FROM (
  SELECT count(*) FILTER (WHERE coalesce(t.class_description, '') != coalesce(d.name, '')) AS differs,
         count(DISTINCT (t.class_code, t.class_description)) FILTER (WHERE coalesce(t.class_description, '') != coalesce(d.name, '')) AS pairs,
         count(DISTINCT t.class_description) AS texts,
         count(DISTINCT t.class_code) AS codes,
         count(DISTINCT t.class_description) FILTER (WHERE t.class_code = 16) AS most
  FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_network/faf5_network.parquet') t
  LEFT JOIN (VALUES (11, 'Interstate Highway'), (12, 'Other Controlled Access Highway'), (13, 'Non-Controlled Access Interstate (Alaska only)'), (14, 'Arterial or Major Collector'), (15, 'Local Road'), (16, 'Frontage/Service Road'), (17, 'Traffic Circle'), (18, 'Turn Lane/Crossover'), (19, 'Facility Access/Circulator Road'), (21, 'System Ramp'), (22, 'Ramp'), (23, 'Collector/Distributor Lane'), (33, 'Express Lane'), (36, 'Administrative/Service Road'), (41, 'Ferry Route'), (50, 'Centroid Connector')) AS d(code, name) ON d.code = t.class_code
  WHERE t.class_code IS NOT NULL)
WHERE differs != 782 OR pairs != 23 OR texts != 31 OR codes != 16 OR most != 11
UNION ALL
SELECT 'example' FROM (
  SELECT doc.n AS documented, count(t.class_code) AS measured
  FROM (VALUES (18, 'Turn Lane', 302), (13, 'Non-Freeway Interstate (Alaska)', 200), (41, 'Ferry', 191), (16, 'Frontage/Servise Road', -1)) AS doc(code, name, n)
  LEFT JOIN read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_network/faf5_network.parquet') t
    ON t.class_code = doc.code AND t.class_description = doc.name
  GROUP BY doc.code, doc.name, doc.n)
WHERE measured = 0 OR (documented != -1 AND documented != measured);
-->

## Recipes

Heaviest links in 2022, thousand tons:

```sql
INSTALL spatial; LOAD spatial;
SELECT link_id, road_name, state, round(tot_tons_2022) AS tons_k
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_network/faf5_network.parquet')
WHERE class_code != 50
ORDER BY tot_tons_2022 DESC NULLS LAST, link_id LIMIT 5;
```

Result:

| link_id | road_name | state | tons_k |
|---|---|---|---:|
| 1845289 | NY 304 | NY | 96,273 |
| 222526 | S CENTINELA AVE | CA | 87,243 |
| 222528 | S CENTINELA AVE | CA | 85,603 |
| 633911 | NULL | TX | 82,258 |
| 633880 | CLINTON DR | TX | 81,012 |

Links with no tonnage value in any year, by class code. `mode` gives the
most frequent `class_description` of each code:

```sql
INSTALL spatial; LOAD spatial;
SELECT class_code, mode(class_description) AS usual_description, count(*) AS links
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_network/faf5_network.parquet')
WHERE tot_tons_2017 IS NULL AND tot_tons_2022 IS NULL AND tot_tons_2050 IS NULL
GROUP BY class_code ORDER BY links DESC, class_code LIMIT 5;
```

Result:

| class_code | usual_description | links |
|---|---|---:|
| 22 | Ramp | 76,230 |
| 14 | Arterial or Major Collector | 72,898 |
| 16 | Frontage/Service Road | 6,402 |
| 12 | Other Controlled Access Highway | 5,611 |
| 21 | System Ramp | 4,333 |

Largest growth from 2017 to 2050, thousand tons:

```sql
INSTALL spatial; LOAD spatial;
SELECT link_id, road_name, state, round(tonnage_growth_2017_2050) AS growth_k
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_network/faf5_network.parquet')
WHERE class_code != 50
ORDER BY tonnage_growth_2017_2050 DESC NULLS LAST, link_id LIMIT 5;
```

Result:

| link_id | road_name | state | growth_k |
|---|---|---|---:|
| 633911 | NULL | TX | 78,475 |
| 633880 | CLINTON DR | TX | 77,280 |
| 633907 | CLINTON DR | TX | 77,280 |
| 633874 | I 610 | TX | 69,079 |
| 634168 | I 610 | TX | 69,079 |

Heaviest links of one zone, with the zone name from `faf5_zones`:

```sql
INSTALL spatial; LOAD spatial;
SELECT n.link_id, n.road_name, z.faf_zone_name, round(n.tot_tons_2022) AS tons_k
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_network/faf5_network.parquet') n
JOIN read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/faf5_zones.parquet') z
  ON z.faf_zone = lpad(n.faf_zone, 3, '0')
WHERE z.faf_zone = '011' AND n.class_code != 50
ORDER BY n.tot_tons_2022 DESC NULLS LAST, n.link_id LIMIT 5;
```

Result:

| link_id | road_name | faf_zone_name | tons_k |
|---|---|---|---:|
| 708887 | I 20 | Birmingham-Hoover-Talladega, AL  CFS Area | 31,372 |
| 708889 | I 20 | Birmingham-Hoover-Talladega, AL  CFS Area | 31,372 |
| 708896 | I 20 | Birmingham-Hoover-Talladega, AL  CFS Area | 31,372 |
| 58635 | I 20 | Birmingham-Hoover-Talladega, AL  CFS Area | 30,867 |
| 58637 | I 20 | Birmingham-Hoover-Talladega, AL  CFS Area | 30,867 |

## How the file is built

`tools/build_faf5.py` reads the object IDs of the NTAD Network Links
feature service and requests the features by object ID. For each model
year it reads the `All` tons and trips columns of the `FAF5 Total Truck
Flows by Commodity` CSV file and joins them to the links on `ID`, with
a left join. `gpio sort hilbert --add-bbox --geoparquet-version 1.1
--compression zstd` writes the file.

## Related collections

- `transport/faf5_zones`: the zones that `faf_zone` names.
- `transport/faf5_flows`: the flows between zones, by commodity and
  mode.
