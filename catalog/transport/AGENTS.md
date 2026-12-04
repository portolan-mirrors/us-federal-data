# AGENTS.md — Transport

Guidance for AI agents working with this sub-catalog of [US Federal
Data](../AGENTS.md).

**Every claim here is either quoted from a source or measured from the
data.** Each collection's own `AGENTS.md` carries its join keys, quirks
and tested queries; this file stays about the sub-catalog as a whole.

## What this sub-catalog holds

Airport (`faa_airports`) and port (`usace_ports`) inventories from the
FAA and USACE, and the BTS/ORNL Freight Analysis Framework, version 5
(FAF5), as three collections: `faf5_zones` (the 132 domestic zones FAF5
flows are keyed to), `faf5_flows` (zone-to-zone commodity/mode flows,
year-partitioned) and `faf5_network` (the highway network with FHWA's
assigned truck tonnage).

## The FAF5 zone id

`faf5_zones.faf_zone`, `faf5_flows.dms_orig`/`dms_dest`, and
`faf5_network.FAFZONE` (renamed `faf_zone` in that collection's own
output) are the same 3-digit domestic zone code. See
`faf5_zones/AGENTS.md` for the derived county crosswalk this code joins
through to county-level data elsewhere in this catalog, and
`faf5_flows/AGENTS.md` for the `dms_orig`/`fr_orig` import/export quirk.

## Status

See the [root AGENTS.md](../AGENTS.md) for the catalog's conventions:
GEOID joins, the pinned TIGER vintage, the NULL suppression rule, and
the phased order collections arrive in.
