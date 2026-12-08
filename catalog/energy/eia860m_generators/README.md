# EIA-860M generators

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/energy/eia860m_generators/collection.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)

Every US electric generator at a power plant of 1 megawatt or greater
combined nameplate capacity, as EIA tracks it in the **October 2026**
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
inventory" (EIA-860M page). The annual [Form
EIA-860](https://www.eia.gov/electricity/data/eia860/) carries the fuller,
verified detail, and [Form
EIA-923](https://www.eia.gov/electricity/data/eia923/) carries generation
and fuel use; both join to this collection on `plant_id`. Read the
[AGENTS.md](AGENTS.md) guide for those join keys and for the quirks of
the status and code columns.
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
nameplate capacity less than 1 MW are excluded from this report." EIA's
own footnote also flags that this exclusion "may represent a significant
portion of capacity for some technologies such as solar photovoltaic
generation" — small rooftop and distributed solar below 1 MW is not in
this collection at all. Read the 1 MW floor as a facility total, not a
per-generator one: a plant that clears 1 MW combined reports every one of
its generators, so plenty of individual rows carry a
`nameplate_capacity_mw` under 1.

## Coverage

97 row(s) in this release have no latitude/longitude (kept in
the GeoParquet with NULL geometry, excluded from the PMTiles). The spatial
extent measured from the data is
[-171.7124, 17.9471, -65.2796, 71.2920] (lon/lat),
which reaches past the continental bbox into Alaska, Hawaii, Puerto Rico
and other US territories EIA-860M covers.
<!-- claim-check: eia860m-no-coords-count
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/energy/eia860m_generators/eia860m_generators.parquet') WHERE geometry IS NULL HAVING n != 97;
-->

## Quick Start

```sql
-- After first publish, this URL is live. Until then it is the layout
-- this collection will publish to.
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

- EIA's own [Today in Energy](https://www.eia.gov/todayinenergy/detail.php?id=67205) piece "New U.S. electric generating capacity expected to reach a record high in 2026" (February 20, 2026) reports planned capacity additions straight from this same Preliminary Monthly Electric Generator Inventory release series.
- Global Energy Monitor's own power-plants data cross-references this source: its `other_ids_unit_phase` column carries EIA generator IDs for a set of US units, mirrored at [global-energy-monitor-catalog](https://source.coop/portolan-mirrors/global-energy-monitor-catalog).

Beyond those attested uses: mapping where new solar, wind and battery
capacity is being built (`status = 'planned'`); tracking the coal and
other fossil retirement pipeline (`status = 'retired'`, by
`retirement_year`); estimating current operating capacity by state,
technology or balancing authority; joining to the annual EIA-860/EIA-923
on `plant_id` for fuller detail once those collections land in this
catalog.

## Limitations

This is **preliminary** monthly data, explicitly not the verified annual
record; EIA revises it without notice. Planned and canceled rows are
proposals EIA tracks, not guarantees of what gets built. `county` is a
name, not a FIPS code — do not string-match it to a Census county table.
This collection carries no county GEOID; join the points spatially to
[us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json) counties instead. Facilities under 1
MW nameplate capacity are entirely out of scope, which understates small
and distributed solar in particular.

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
| `plant_id` | int64 | EIA plant code. Stable key; joins to the annual Form EIA-860 and Form EIA-923 on plant_id. |
| `plant_name` | string | Plant name. |
| `plant_state` | string | Two-letter state or territory postal code (includes PR for Puerto Rico). |
| `county` | string | County name as EIA reports it, not a FIPS code. This collection carries no county GEOID; do not string-match this column to a FIPS table. Use a spatial join to US Census TIGER counties instead. |
| `balancing_authority_code` | string | EIA/NERC balancing authority code (for example MISO, PJM, ERCO). Not decoded in this table; see EIA's balancing authority reference at https://www.eia.gov/electricity/data/eia860m/. |
| `sector` | string | EIA sector classification (for example Electric Utility, IPP Non-CHP, Industrial CHP). |
| `generator_id` | string | Generator identifier, unique within a plant_id. Not always numeric (for example 'WT1'); kept as text. |
| `unit_code` | string | Multi-generator unit code shared by generators that operate as one unit (for example a combined-cycle train). NULL where the generator does not operate as part of a unit. |
| `nameplate_capacity_mw` | float64 | Nameplate capacity in megawatts (AC). |
| `net_summer_capacity_mw` | float64 | Net summer capacity in megawatts. |
| `net_winter_capacity_mw` | float64 | Net winter capacity in megawatts. |
| `nameplate_energy_capacity_mwh` | float64 | Nameplate energy capacity in megawatt-hours, reported for energy storage generators. NULL where not applicable (not a withheld value). |
| `dc_net_capacity_mw` | float64 | DC net capacity in megawatts, reported for photovoltaic solar generators. NULL where not applicable. |
| `technology` | string | EIA's technology category (for example 'Solar Photovoltaic', 'Natural Gas Fired Combined Cycle'). Already human-readable text in the source; no code to decode. |
| `energy_source_code` | string | EIA energy source code for the predominant fuel (for example NG, SUN, WND). Source: EIA's energy_source_codes_prime_mover.xlsx, linked from the EIA-860M page. |
| `energy_source_description` | string | Derived. energy_source_code decoded, joined from EIA's own code list. |
| `prime_mover_code` | string | EIA prime mover code (for example PV, WT, CT). Source: Form EIA-860 instructions, Table 2. |
| `prime_mover_description` | string | Derived. prime_mover_code decoded, joined from EIA's own code list. |
| `operating_month` | int32 | Month of initial commercial operation (operating and retired generators). |
| `operating_year` | int32 | Year of initial commercial operation (operating and retired generators). |
| `planned_operation_month` | int32 | Expected month of initial commercial operation (planned generators). A proposal date, not a commitment. |
| `planned_operation_year` | int32 | Expected year of initial commercial operation (planned generators). |
| `retirement_month` | int32 | Month the generator retired (retired generators only). |
| `retirement_year` | int32 | Year the generator retired (retired generators only). |
| `planned_retirement_month` | int32 | Expected month of a future retirement, where EIA has one on file (operating generators only). NULL for most operating generators. |
| `planned_retirement_year` | int32 | Expected year of a future retirement, where EIA has one on file (operating generators only). |
| `source_status` | string | EIA's own status text with its code, verbatim (for example '(SB) Standby/Backup: available for service but not normally used'). Present for operating and planned rows only; the code set differs between the two (Form EIA-860 instructions Table 4 for operating: OP/SB/OS/OA; EIA-860M's own planned-status codes for planned: P/U/L/V/T/TS/OT). NULL for retired and canceled rows, whose status is already the `status` column. |
| `planned_derate_year` | int32 | Expected year of a planned capacity derate. |
| `planned_derate_month` | int32 | Expected month of a planned capacity derate. |
| `planned_derate_of_summer_capacity_mw` | float64 | Expected decrease in net summer capacity from a planned derate, in megawatts. |
| `planned_uprate_year` | int32 | Expected year of a planned capacity uprate. |
| `planned_uprate_month` | int32 | Expected month of a planned capacity uprate. |
| `planned_uprate_of_summer_capacity_mw` | float64 | Expected increase in net summer capacity from a planned uprate, in megawatts. |
| `planned_repower_year` | int32 | Expected year of a planned repowering. |
| `planned_repower_month` | int32 | Expected month of a planned repowering. |
| `other_modification_year` | int32 | Year of another planned modification not covered by uprate/derate/repower. |
| `other_modification_month` | int32 | Month of another planned modification. |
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
- [Form EIA-860 instructions (Table 2 prime movers, Table 4 generator status codes)](https://www.eia.gov/survey/form/eia_860/instructions.pdf)
- [October 2026 EIA-860M workbook (original, mirrored vintage)](https://www.eia.gov/electricity/data/eia860m/xls/october_generator2026.xlsx)

License: [Public domain (US government work)](https://www.eia.gov/about/copyrights_reuse.php). EIA's copyrights-and-reuse page states "U.S. government publications are in the public domain and are not subject to copyright protection," and asks that reuse carry an acknowledgment naming EIA and the publication date. STAC has no SPDX identifier for a US-government-work dedication, so `license` is `other` with this link, the same choice ourairports/airports in global-airports-catalog makes for a different public-domain source.

Attribution: *U.S. Energy Information Administration, Preliminary Monthly Electric Generator Inventory (EIA-860M)*

Cite as: *U.S. Energy Information Administration, Preliminary Monthly Electric Generator Inventory (Form EIA-860M). https://www.eia.gov/electricity/data/eia860m/*

Changes from the source: the four status sheets (Operating, Planned, Retired, Canceled or Postponed) and their three Puerto Rico counterparts (Operating_PR, Planned_PR, Retired_PR) are combined into one table with a derived `status` column; snake_case column names; point geometry built from the source's own latitude/longitude columns, which are dropped; `energy_source_description` and `prime_mover_description` are derived by joining EIA's own code list; the Google Map and Bing Map hyperlink columns are dropped (they carried only the literal text "Map", with the real link target reproducible from the kept latitude/longitude); the two trailing blank/footnote rows every source sheet carries are removed, and their footnote text ("Capacity from facilities with a total generator nameplate capacity less than 1 MW are excluded from this report") is reproduced in this collection's README and AGENTS.md instead. Columns marked *Derived.* are computed by this catalog; every other value is as published, down to blank space characters in a numeric column, which become NULL (EIA leaves a cell blank, not zero, when a field does not apply to that generator, for example storage MWh on a non-battery unit).
The producer does not endorse this mirror.
