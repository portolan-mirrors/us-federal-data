# Hazards

Part of the [US Federal Data catalog](../README.md).

<!-- generated:nav:start -->
[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/hazards/catalog.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)
<!-- generated:nav:end -->

Mirrors FEMA's [OpenFEMA Disaster Declarations Summaries](https://www.fema.gov/openfema-data-page/disaster-declarations-summaries-v2). `fema_disaster_declarations` holds federal disaster (`DR`), emergency (`EM`) and fire-management (`FM`) declarations, with a row for each designated area of a declaration. The `extent` in its `collection.json` gives the date range. Its assets include a county rollup with TIGER geometry and a crosswalk for Connecticut and Alaska county codes. The table holds county FIPS `000` on both statewide and tribal-area rows. The collection's [AGENTS.md](fema_disaster_declarations/AGENTS.md) measures that overload, the Connecticut legacy counties and the retired Alaska codes.

## Collections

`tools/lib/stac.py` in the
[source repository](https://github.com/portolan-mirrors/us-federal-data)
generates this table from each collection's data and `collection.json`.

<!-- generated:collections-table:start -->
| Collection | Geometry | Rows | Description | Browser |
|---|---|---:|---|---|
| [`fema_disaster_declarations`](fema_disaster_declarations/README.md) | none (multipolygon in a joined copy) | 70,699 | Federal disaster, emergency and fire-management declarations from FEMA's OpenFEMA Disaster Declarations Summaries, plus a derived county rollup keyed on GEOID that counts declarations with and without the Biological incident type. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/collection.json) |
<!-- generated:collections-table:end -->

See this sub-catalog's [AGENTS.md](AGENTS.md) for its agent guide, and
the [catalog AGENTS.md](../AGENTS.md) for catalog-wide conventions.
