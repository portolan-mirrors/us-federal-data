# Hazards

Part of the [US Federal Data catalog](../README.md).

Mirrors FEMA's [OpenFEMA disaster declarations data](https://www.fema.gov/about/openfema/data-sets), the authoritative record of every federal disaster, emergency and fire-management declaration since 1953, with the counties and tribal areas each declaration covers. The built collection, [`fema_disaster_declarations`](fema_disaster_declarations/README.md), ships the declarations table plus a derived county-level rollup asset with TIGER geometry pre-joined. The all-counties placeholder FIPS `000` (which overloads both true statewide declarations and tribal/village areas), Connecticut's unresolvable legacy counties, and a handful of retired Alaska codes are documented, with measured counts, in the collection's own [AGENTS.md](fema_disaster_declarations/AGENTS.md).

## Collections

<!-- generated:collections-table:start -->
| Collection | Geometry | Rows | Description |
|---|---|---:|---|
| [`fema_disaster_declarations`](fema_disaster_declarations/README.md) | none (multipolygon in a joined copy) | 70,699 | Every federally declared disaster since 1953, plus a derived county rollup keyed on GEOID, with and without the 2020 biological (COVID-19) declarations that hit every county at once. |
<!-- generated:collections-table:end -->

See the [catalog AGENTS.md](../AGENTS.md) for the conventions collections
here follow, and this collection's own
[AGENTS.md](fema_disaster_declarations/AGENTS.md) for its join keys and
quirks. Future OpenFEMA additions this sub-catalog could take on -- Public
Assistance funded projects, Individual Assistance, NFIP claims -- join on
`disaster_number` and county; see
[portolan-sdi/portolan-data#94](https://github.com/portolan-sdi/portolan-data/issues/94).
