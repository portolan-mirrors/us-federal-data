# AGENTS.md — Education

Guidance for AI agents working with this sub-catalog of [US Federal
Data](../AGENTS.md).

**Every claim here is either quoted from a source or measured from the
data.**

## What this sub-catalog holds

A mirror of NCES IPEDS postsecondary institution locations and enrollment.

- [`ipeds_institutions`](ipeds_institutions/AGENTS.md): built. Every US
  postsecondary institution that takes federal student aid, as points,
  with sector, Carnegie classification, 12-month enrollment,
  completions and graduation rate, joined from five IPEDS survey-
  component files on `UNITID`. Read that collection's own `AGENTS.md`
  for its join keys (`unitid`, `county_geoid`), quirks and tested
  queries — this file does not repeat them.

## Status

One collection is published. See the [root AGENTS.md](../AGENTS.md) for
the catalog's conventions: GEOID joins, the pinned TIGER vintage, the NULL
suppression rule, and the phased order collections arrive in.
