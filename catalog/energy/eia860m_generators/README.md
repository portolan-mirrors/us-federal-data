# EIA-860M generators

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/energy/eia860m_generators/collection.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)

Generating units at US electric power plants with 1 megawatt or greater
of combined nameplate capacity, as EIA tracks them in the **October 2026**
[Preliminary Monthly Electric Generator
Inventory](https://www.eia.gov/electricity/data/eia860m/) (Form EIA-860M,
a monthly supplement to the annual [Form
EIA-860](https://www.eia.gov/electricity/data/eia860/) Annual Electric
Generator Report): **40,194 generator rows** as points, with plant
location, technology, energy source, nameplate capacity and status.
EIA estimates the current and near-term generator inventory by
integrating Form EIA-860M with ongoing research into new units; reported
capacities are EIA's own preliminary estimates and "will be corrected
without specific acknowledgment or explanation in subsequent month's
inventory" (EIA-860M page). Read the [AGENTS.md](AGENTS.md) guide for
the keys and for the quirks of the status and code columns.
<!-- claim-check: eia860m-row-count
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/eia860m_generators/eia860m_generators.parquet') HAVING n != 40194;
-->

## What a row is

One row per generator reported in one of the workbook's status sheets,
combined with a derived `status` column:

| Status | Rows |
|---|---:|
| canceled | 1,750 |
| operating | 28,780 |
| planned | 2,328 |
| retired | 7,336 |

`status = 'operating'` and `'planned'` fold in the Operating_PR and
Planned_PR sheets for Puerto Rico; `'retired'` folds in Retired_PR. There
is no Canceled_PR sheet in this workbook. Every sheet in the source
workbook states: "Capacity from facilities with a total generator
nameplate capacity less than 1 MW are excluded from this report." The
same note adds that this exclusion "may represent a significant
portion of capacity for some technologies such as solar photovoltaic
generation". The 1 MW floor is a facility total, not a per-generator
one: 5,631 rows carry a `nameplate_capacity_mw`
under 1.
<!-- claim-check: eia860m-rows-under-1mw
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/eia860m_generators/eia860m_generators.parquet') WHERE nameplate_capacity_mw < 1 HAVING n != 5631;
-->

## Coverage

97 row(s) in this release have no latitude/longitude (kept in
the GeoParquet with NULL geometry, excluded from the PMTiles). The spatial
extent measured from the data is
[-171.7124, 17.9471, -65.2796, 71.2920] (lon/lat).
`plant_state` holds 52 distinct values: 50 state codes and `DC`, `PR`.
<!-- claim-check: eia860m-no-coords-count
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/eia860m_generators/eia860m_generators.parquet') WHERE geometry IS NULL HAVING n != 97;
-->
<!-- claim-check: eia860m-plant-state-values
SELECT count(DISTINCT plant_state) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/eia860m_generators/eia860m_generators.parquet') HAVING n != 52;
-->

## Quick Start

```sql
INSTALL spatial; LOAD spatial;
SELECT status, technology, nameplate_capacity_mw, plant_state
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/eia860m_generators/eia860m_generators.parquet')
LIMIT 10;
```

## Capacity by technology by state

```sql
SELECT plant_state, technology, round(sum(nameplate_capacity_mw)) AS mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/eia860m_generators/eia860m_generators.parquet')
WHERE status = 'operating'
GROUP BY plant_state, technology
ORDER BY mw DESC
LIMIT 10;
```

## Suggested uses

- EIA's own [Today in Energy](https://www.eia.gov/todayinenergy/detail.php?id=67205) piece "New U.S. electric generating capacity expected to reach a record high in 2026" (February 20, 2026) lists the December 2025 Preliminary Monthly Electric Generator Inventory as its data source.
- The power-plants table in [global-energy-monitor-catalog](https://source.coop/portolan-mirrors/global-energy-monitor-catalog) holds EIA identifiers: on the row for Kahe unit K4 its `other_ids_location` reads `EIA: 765` and its `other_ids_unit_phase` reads `EIA: K4`, the `plant_id` and `generator_id` of that generator in this collection.

Beyond those attested uses: mapping where new solar, wind and battery
capacity is proposed (`status = 'planned'`); tracking retirements
(`status = 'retired'`, by `retirement_year`); summing operating capacity
by state, technology or balancing authority.

## Limitations

This is **preliminary** monthly data, and EIA corrects it in later
months without notice. Planned rows are proposals that EIA tracks.
`county` is a name, not a FIPS code, and this collection carries no
county GEOID: join the points spatially to
[us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json) counties instead. This catalog
does not mirror the annual Form EIA-860 or Form EIA-923.

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`eia860m_generators.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/energy/eia860m_generators/eia860m_generators.parquet) | 1.6 MB |
| PMTiles | [`eia860m_generators.pmtiles`](https://data.source.coop/portolan-mirrors/us-federal-data/energy/eia860m_generators/eia860m_generators.pmtiles) | 8.8 MB |

Row count: 40,194 (`table:row_count` in
[collection.json](collection.json)).

## Schema

| Column | Type | Description |
|---|---|---|
| `status` | string | Derived. Which EIA-860M status sheet this row came from: operating, planned, retired or canceled. Puerto Rico sheets are folded into the same status as their mainland counterpart. |
| `entity_id` | int64 | EIA entity (company) identifier. |
| `entity_name` | string | Reporting entity (company) name. |
| `plant_id` | int64 | EIA plant code (`Plant ID` in the workbook). Form EIA-860 assigns the code: see AGENTS.md. |
| `plant_name` | string | Plant name. |
| `plant_state` | string | Two-letter postal code. This release holds 52 distinct values: 50 state codes and `DC`, `PR`. |
| `county` | string | County name as EIA reports it, not a FIPS code. This collection carries no county GEOID; do not string-match this column to a FIPS table. Use a spatial join to US Census TIGER counties instead. |
| `balancing_authority_code` | string | Balancing authority code as EIA publishes it (for example MISO, PJM, ERCO). This table carries no decode. EIA's EIA-930 reference tables (https://www.eia.gov/electricity/930-content/EIA930_Reference_Tables.xlsx) list codes and names in the sheet 'BAs', but that sheet does not hold each code in this column (for example HECO). |
| `sector` | string | EIA sector classification (for example Electric Utility, IPP Non-CHP, Industrial CHP). |
| `generator_id` | string | Generator identifier. The pair (plant_id, generator_id) is unique in this release. Not always numeric (for example 'WT1'); kept as text. NULL on 3 row(s). |
| `unit_code` | string | Unit code as EIA publishes it. NULL where the source cell is blank. |
| `nameplate_capacity_mw` | float64 | Nameplate capacity in megawatts (AC). |
| `net_summer_capacity_mw` | float64 | Net summer capacity in megawatts. |
| `net_winter_capacity_mw` | float64 | Net winter capacity in megawatts. |
| `nameplate_energy_capacity_mwh` | float64 | Nameplate energy capacity in megawatt-hours. NULL where the source cell is blank. 1,212 of the 1,218 populated rows have technology 'Batteries'. |
| `dc_net_capacity_mw` | float64 | DC net capacity in megawatts. NULL where the source cell is blank. 8,190 of the 8,201 populated rows have technology 'Solar Photovoltaic'. |
| `technology` | string | EIA's technology category (for example 'Solar Photovoltaic', 'Natural Gas Fired Combined Cycle'). Already human-readable text in the source; no code to decode. |
| `energy_source_code` | string | EIA energy source code for the predominant fuel (for example NG, SUN, WND). Source: EIA's energy_source_codes_prime_mover.xlsx, linked from the EIA-860M page. |
| `energy_source_description` | string | Derived. energy_source_code decoded, joined from EIA's own code list. NULL where the code is not in that list (3 row(s) in this release). |
| `prime_mover_code` | string | EIA prime mover code (for example PV, WT, CT). Source: Form EIA-860 instructions, Table 2. |
| `prime_mover_description` | string | Derived. prime_mover_code decoded, joined from EIA's own code list. NULL where the code is not in that list (0 row(s) in this release). |
| `operating_month` | int64 | Month of initial commercial operation (operating and retired generators). |
| `operating_year` | int64 | Year of initial commercial operation (operating and retired generators). |
| `planned_operation_month` | int64 | Expected month of initial commercial operation (planned generators). A proposal date, not a commitment. |
| `planned_operation_year` | int64 | Expected year of initial commercial operation (planned generators). |
| `retirement_month` | int64 | Month the generator retired (retired generators only). |
| `retirement_year` | int64 | Year the generator retired (retired generators only). |
| `planned_retirement_month` | int64 | Expected month of a future retirement, where EIA has one on file (operating generators only). Populated on 513 rows. |
| `planned_retirement_year` | int64 | Expected year of a future retirement, where EIA has one on file (operating generators only). |
| `source_status` | string | EIA's own status text with its code, verbatim (for example '(SB) Standby/Backup: available for service but not normally used'). Present for operating and planned rows only; the code set differs between the two (Form EIA-860 instructions Table 4, 'Generator Status Codes and Descriptions', for operating: OP/SB/OS/OA; Table 6, 'Proposed Generator Status Codes and Descriptions', for planned: P/U/L/V/T/TS/OT). NULL for retired and canceled rows. |
| `planned_derate_year` | int64 | Expected year of a planned capacity derate. |
| `planned_derate_month` | int64 | Expected month of a planned capacity derate. |
| `planned_derate_of_summer_capacity_mw` | float64 | Expected decrease in net summer capacity from a planned derate, in megawatts. |
| `planned_uprate_year` | int64 | Expected year of a planned capacity uprate. |
| `planned_uprate_month` | int64 | Expected month of a planned capacity uprate. |
| `planned_uprate_of_summer_capacity_mw` | float64 | Expected increase in net summer capacity from a planned uprate, in megawatts. |
| `planned_repower_year` | int64 | Expected year of a planned repowering. |
| `planned_repower_month` | int64 | Expected month of a planned repowering. |
| `other_modification_year` | int64 | Year of another planned modification not covered by uprate/derate/repower. |
| `other_modification_month` | int64 | Month of another planned modification. |
| `geometry` | geometry | Derived. Point (WKB, OGC:CRS84) built from the source's latitude and longitude columns, which are dropped. NULL for a row with no coordinates (97 in this release), which the PMTiles therefore omit. |
| `bbox` | struct | Derived. GeoParquet 1.1 bounding-box covering column (xmin, ymin, xmax, ymax); for a point it repeats the coordinates. |

Generated from `table:columns` in [collection.json](collection.json); see
the [agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Technology (default) | Categorical circles by EIA technology (solar, wind, battery, gas, coal, nuclear, hydro and more), radius by nameplate MW. Every status is shown; see other styles to isolate one. |
| Planned pipeline | Planned generators only, colored by technology and sized by nameplate MW, showing where new capacity is proposed. Planned units are proposals EIA tracks, not commitments. |
| Retirements by year | Retired generators colored by retirement year (2002-2026 in this release), red-to-dark for later retirements; a grey layer underneath catches any retired generator with no recorded retirement year. |
| Generator age | Operating generators colored by commercial operation year (1891-2026), dark purple for the oldest fleet through yellow for the newest; a grey layer underneath catches any unit with no recorded operating year. |
| Battery storage | Only the Batteries technology, sized by nameplate MW, showing the buildout of grid-scale storage. |

## Source and license

Producer: [U.S. Energy Information Administration](https://www.eia.gov/electricity/data/eia860m/).
Original source: [EIA-860M Preliminary Monthly Electric Generator Inventory](https://www.eia.gov/electricity/data/eia860m/).
- [EIA-860M energy source and prime mover code list](https://www.eia.gov/electricity/data/eia860m/archive/xls/energy_source_codes_prime_mover.xlsx)
- [Form EIA-860 instructions (Table 2 prime movers, Tables 4 and 6 generator status codes)](https://www.eia.gov/survey/form/eia_860/instructions.pdf)
- [October 2026 EIA-860M workbook (the file this release is built from)](https://www.eia.gov/electricity/data/eia860m/xls/october_generator2026.xlsx)

License: [Public domain (US government work)](https://www.eia.gov/about/copyrights_reuse.php). EIA's [copyrights-and-reuse page](https://www.eia.gov/about/copyrights_reuse.php) states "U.S. government publications are in the public domain and are not subject to copyright protection," and asks that reuse carry an acknowledgment naming EIA and the publication date. The STAC `license` is `other` with this link.

Attribution: *U.S. Energy Information Administration, Preliminary Monthly Electric Generator Inventory (EIA-860M)*

Cite as: *U.S. Energy Information Administration, Preliminary Monthly Electric Generator Inventory (Form EIA-860M). https://www.eia.gov/electricity/data/eia860m/*

Changes from the source: the four status sheets (Operating, Planned, Retired, Canceled or Postponed) and their three Puerto Rico counterparts (Operating_PR, Planned_PR, Retired_PR) are combined into one table with a derived `status` column; snake_case column names; point geometry built from the source's own latitude/longitude columns, which are dropped; `energy_source_description` and `prime_mover_description` are derived by joining EIA's own code list; the Google Map and Bing Map hyperlink columns are dropped (they carried only the literal text "Map", with the real link target reproducible from the kept latitude/longitude); the two trailing blank/footnote rows every source sheet carries are removed, and their footnote text ("Capacity from facilities with a total generator nameplate capacity less than 1 MW are excluded from this report") is reproduced in this collection's README and AGENTS.md instead. Columns marked *Derived.* are computed by this catalog; every other value is as published, except that a blank cell in a numeric column becomes NULL.
The producer does not endorse this mirror.
