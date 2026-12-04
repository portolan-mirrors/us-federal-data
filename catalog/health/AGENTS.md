# AGENTS.md — Health

Guidance for AI agents working with this sub-catalog of [US Federal
Data](../AGENTS.md).

**Every claim here is either quoted from a source or measured from the
data.** A collection's own `AGENTS.md` carries its join keys, quirks and
tested queries; this file stays about the sub-catalog as a whole.

## What this sub-catalog holds

Small-area chronic disease and health-outcome estimates from the CDC
PLACES project, 2025 release, at four geographies.

## Status

- [`places_county`](places_county/AGENTS.md): built. 3,143 rows. 40
  measures, crude and age-adjusted. Ships a persisted GeoParquet joined
  to TIGER county geometry, PMTiles and five map styles.
- [`places_tract`](places_tract/AGENTS.md): built. 83,522 rows. 40
  measures, crude prevalence only. Carries `county_geoid` for joining to
  `places_county`.
- [`places_place`](places_place/AGENTS.md): built. 29,923 rows. 40
  measures, crude and age-adjusted. The source's `isolation_*` columns
  are renamed to `loneliness_*` to match the other three collections.
- [`places_zcta`](places_zcta/AGENTS.md): built. 32,520 rows. 40
  measures, crude prevalence only. No state or county column; the
  Kentucky/Pennsylvania gap is measured by ZIP-code range, an
  approximation flagged in its own `AGENTS.md`.

Every collection's main table stays geometry-free. `places_county` ships
a persisted `joined` GeoParquet asset on TIGER polygon geometry.
`places_tract`, `places_place` and `places_zcta` ship a lighter
`points` GeoParquet asset instead (headline measures with the source's
own representative point as real point geometry, the GeoParquet
reference `rashid`'s PTL-AST-009 rule requires for a PMTiles asset), and
get their PMTiles and map styles from a TIGER polygon join done at
build time, not published as a separate polygon asset.

See the [root AGENTS.md](../AGENTS.md) for the catalog's conventions:
GEOID joins, the pinned TIGER vintage, the NULL suppression rule, and the
phased order collections arrive in.
