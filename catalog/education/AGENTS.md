# AGENTS.md — Education

Guidance for AI agents working with this sub-catalog of [US Federal
Data](../AGENTS.md).

**Every claim here is quoted from a source, measured from the data, or
true of the builder code.** A collection's own `AGENTS.md` carries its
join keys, quirks and tested queries. This file covers the sub-catalog as
a whole.

## Collections

- [`ipeds_institutions`](ipeds_institutions/AGENTS.md): one point for each
  institution in the IPEDS directory file, with sector, Carnegie
  classification, 12-month enrollment, completions and a graduation rate.
  It includes institutions that do not participate in Title IV federal
  student aid. Filter on `title_iv_participant` to select participants.
  Read the collection's guide for its keys (`unitid`, `county_geoid`,
  `cbsa_geoid`), quirks and tested queries.

See the [root AGENTS.md](../AGENTS.md) for the catalog's conventions: join
keys, the TIGER vintage, reason columns for NULL values and partitioned
collections.
