# AGENTS.md — Transport

Guidance for AI agents working with this sub-catalog of [US Federal
Data](../AGENTS.md).

**Every claim here is quoted from a source, measured from the data, or
true of the builder code.** A collection's own `AGENTS.md` carries its
join keys, quirks and tested queries. This file covers the sub-catalog as
a whole.

## Collections

- [`faa_airports`](faa_airports/AGENTS.md): airports with FAA
  calendar-year enplanements and all-cargo landed weight, as points.
- [`usace_ports`](usace_ports/AGENTS.md): ports ranked by total tonnage,
  as points.
- [`faf5_zones`](faf5_zones/AGENTS.md): the domestic zones that FAF5 flows
  are keyed to, as polygons, with a county crosswalk asset.
- [`faf5_flows`](faf5_flows/AGENTS.md): zone-to-zone flows by commodity
  and mode, Hive-partitioned by year.
- [`faf5_network`](faf5_network/AGENTS.md): the FAF5 highway network with
  assigned truck tonnage, as lines.

`faa_airports` and `usace_ports` carry `county_geoid` and `state_geoid`
from a spatial join.

## The FAF5 zone id

`faf5_zones.faf_zone` and `faf5_flows.dms_orig`/`dms_dest` hold the same
3-character domestic zone code, as text. `faf5_network.faf_zone` holds the
same code without its leading zero, so `'011'` appears there as `'11'`.
Pad it before you join:

```sql
SELECT z.faf_zone, z.faf_zone_name, count(*) AS links
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_network/faf5_network.parquet') n
JOIN read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/transport/faf5_zones/faf5_zones.parquet') z
  ON lpad(n.faf_zone, 3, '0') = z.faf_zone
GROUP BY z.faf_zone, z.faf_zone_name
ORDER BY links DESC
LIMIT 5;
```

Some network links have a NULL `faf_zone`. See
[`faf5_zones/AGENTS.md`](faf5_zones/AGENTS.md) for the county crosswalk
that takes this code to county data, and
[`faf5_flows/AGENTS.md`](faf5_flows/AGENTS.md) for the foreign-zone
columns `fr_orig` and `fr_dest`.

See the [root AGENTS.md](../AGENTS.md) for the catalog's conventions: join
keys, the TIGER vintage, reason columns for NULL values and partitioned
collections.
