# AGENTS.md — Education

Guidance for AI agents working with this sub-catalog of [US Federal
Data](../AGENTS.md).

**Every claim here is quoted from a source, measured from the data, or
true of the builder code.** A collection's own `AGENTS.md` carries its
join keys, quirks and tested queries. This file covers the sub-catalog as
a whole.

## Collections

- [`public_schools`](public_schools/AGENTS.md). One point for each
  public elementary and secondary school in the current Common Core of
  Data collection. Columns give a grade span, a school level, a locale
  class, enrollment by grade and by race, staff counts and lunch
  eligibility. Keys: `ncessch`, `leaid`, `county_geoid`.
- [`private_schools`](private_schools/AGENTS.md). One point for each
  school in the Private School Universe Survey public-use file. Columns
  give an affiliation, a nine-category typology, a level of instruction,
  enrollment and a sampling weight. Keys: `ppin`, `county_geoid`.
- [`school_districts`](school_districts/AGENTS.md). One polygon for each
  public school district in the EDGE composite boundary file, with the
  Common Core of Data directory and membership columns joined on the
  agency id. Keys: `leaid`, `state_fips`, `county_fips_ccd`.
- [`ipeds_institutions`](ipeds_institutions/AGENTS.md): one point for each
  institution in the IPEDS directory file, with sector, Carnegie
  classification, 12-month enrollment, completions and a graduation rate.
  It includes institutions that do not participate in Title IV federal
  student aid. Filter on `title_iv_participant` to select participants.
  Read the collection's guide for its keys (`unitid`, `county_geoid`,
  `cbsa_geoid`), quirks and tested queries.

## Joins inside this sub-catalog

`leaid` joins `public_schools` to `school_districts`. It is the first
seven characters of a school's own `ncessch`, and each collection's
guide gives the measured distinct count.

`private_schools` shares no id with the other three, because the Private
School Universe Survey keys on `ppin` and the Common Core of Data keys on
`ncessch` and `leaid`. Join it through `county_geoid` or through
geometry.

`county_geoid` is in `public_schools`, `private_schools` and
`ipeds_institutions`, each from a point-in-polygon join to the same
pinned TIGER/Line vintage. `school_districts` has no `county_geoid`,
because a district polygon can cross a county line. Its
`county_fips_ccd` gives the county of the agency office alone. To list
the counties under one polygon, run a spatial join.

## Vintages differ between these collections

Each collection states its own school year, and the years differ.
`public_schools` and `school_districts` cover one school year. The
Private School Universe Survey runs every two years. IPEDS joins files
of several collection years. Read each collection's `collection.json`
for its temporal extent before you compare a count across two of them.

See the [root AGENTS.md](../AGENTS.md) for the catalog's conventions: join
keys, the TIGER vintage, reason columns for NULL values and partitioned
collections.
