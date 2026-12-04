# EIA-860M generators

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/energy/eia860m_generators/collection.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues)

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

Mapping where new solar, wind and battery capacity is being built
(`status = 'planned'`); tracking the coal and other fossil retirement
pipeline (`status = 'retired'`, by `retirement_year`); estimating current
operating capacity by state, technology or balancing authority; joining
to the annual EIA-860/EIA-923 on `plant_id` for fuller detail once those
collections land in this catalog.

## Limitations

This is **preliminary** monthly data, explicitly not the verified annual
record; EIA revises it without notice. Planned and canceled rows are
proposals EIA tracks, not guarantees of what gets built. `county` is a
name, not a FIPS code — do not string-match it to a Census county table;
a spatial join to [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json)
counties is planned for a later phase of this catalog. Facilities under 1
MW nameplate capacity are entirely out of scope, which understates small
and distributed solar in particular.

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`eia860m_generators.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/energy/eia860m_generators/eia860m_generators.parquet) | 1.6 MB |
| PMTiles | [`eia860m_generators.pmtiles`](https://data.source.coop/portolan-mirrors/us-federal-data/energy/eia860m_generators/eia860m_generators.pmtiles) | 8.8 MB |

Row count: 40,194 (`table:row_count` in
[collection.json](collection.json)). Column meanings:
`table:columns` in the same file, and the [agent guide](AGENTS.md) for join
keys, quirks and tested queries.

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
- [October 2026 EIA-860M workbook (original, mirrored vintage)](https://www.eia.gov/electricity/data/eia860m/xls/october_generator2026.xlsx)
- [EIA-860M energy source and prime mover code list](https://www.eia.gov/electricity/data/eia860m/archive/xls/energy_source_codes_prime_mover.xlsx)
- [Form EIA-860 instructions (Table 2 prime movers, Table 4 generator status codes)](https://www.eia.gov/survey/form/eia_860/instructions.pdf)

License: [Public domain (US government work)](https://www.eia.gov/about/copyrights_reuse.php). EIA's copyrights-and-reuse page states "U.S. government publications are in the public domain and are not subject to copyright protection," and asks that reuse carry an acknowledgment naming EIA and the publication date. STAC has no SPDX identifier for a US-government-work dedication, so `license` is `other` with this link, the same choice ourairports/airports in global-airports-catalog makes for a different public-domain source.

Attribution: *U.S. Energy Information Administration, Preliminary Monthly Electric Generator Inventory (EIA-860M)*

Cite as: *U.S. Energy Information Administration, Preliminary Monthly Electric Generator Inventory (Form EIA-860M). https://www.eia.gov/electricity/data/eia860m/*

Changes from the source: the four status sheets (Operating, Planned, Retired, Canceled or Postponed) and their three Puerto Rico counterparts (Operating_PR, Planned_PR, Retired_PR) are combined into one table with a derived `status` column; snake_case column names; point geometry built from the source's own latitude/longitude columns, which are dropped; `energy_source_description` and `prime_mover_description` are derived by joining EIA's own code list; the Google Map and Bing Map hyperlink columns are dropped (they carried only the literal text "Map", with the real link target reproducible from the kept latitude/longitude); the two trailing blank/footnote rows every source sheet carries are removed, and their footnote text ("Capacity from facilities with a total generator nameplate capacity less than 1 MW are excluded from this report") is reproduced in this collection's README and AGENTS.md instead. Columns marked *Derived.* are computed by this catalog; every other value is as published, down to blank space characters in a numeric column, which become NULL (EIA leaves a cell blank, not zero, when a field does not apply to that generator, for example storage MWh on a non-battery unit).
The producer does not endorse this mirror.
