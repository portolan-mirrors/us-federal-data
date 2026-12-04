# Agent guide: FEMA disaster declarations

Declarations table essentially as published (70,699 rows,
5,298 distinct disasters, 1953-05-02
through 2026-12-01), plus a derived county rollup.
Public domain (US government work); OpenFEMA asks for a specific citation
and disclaimer -- see metadata.yaml and the README footer.

Declarations: `https://data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/fema_disaster_declarations.parquet`
County rollup: `https://data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/fema_disaster_declarations_county_rollup.parquet`
Crosswalk: `https://data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/fema_tiger_crosswalk.parquet`

## Keys

| Column | Use |
|---|---|
| `disaster_number` | FEMA's own sequential disaster id. Not unique alone: a disaster has one row per designated area. |
| `county_geoid` (declarations table) | fips_state_code+fips_county_code, as published, for `area_scope='county'` rows only. NULL for 'statewide'/'tribal'. Not resolved against the Alaska/Connecticut crosswalk -- see below. |
| `county_geoid` (county rollup) | [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json) county GEOID, Alaska retired codes resolved where the crosswalk asset has a target, everything else (including Connecticut) kept as published and therefore unmatched if TIGER has no such code. |
| `disaster_number` + resolved county geoid | Unique in the county rollup's own dedup step (see "New England and duplicate rows" below). |

## The county-000 overload: statewide vs. tribal

OpenFEMA's own field description for `fipsCountyCode` reads, in full:
"FIPS three-digit numeric code used to identify counties and county
equivalents in the United States, the District of Columbia, US
territories, outlying areas of the US and freely associated states.
Please note that Indian Reservations are not counties and thus will
not have a FIPS county code, please utilize the placeCode field
instead. If the designation is made for the entire state, this value
will be 000 as multiple (all) counties cannot be entered." But that
undersells the overload: measured against this release, `000` covers
two structurally different things:

- **Statewide** (464 rows,
  464 distinct disasters): `designated_area`
  is the literal text `'Statewide'`, and `place_code` is `'0'`.
- **Tribal/village area** (1,159 rows): every
  other `000` row. `designated_area` names a specific tribal statistical
  area, Alaska Native village, or similar (for example an Oklahoma Tribal
  Statistical Area or an Alaska Native Village Statistical Area), with a
  nonzero `place_code` -- it is not a state-wide designation at all, it
  simply has no standard county FIPS.

**The `tribal_request` boolean is a different, narrower thing.** Measured,
this release: 189 rows carry
`tribal_request = true` catalog-wide, and only
181 of the
1,159 `area_scope = 'tribal'` rows do --
most tribal-area rows do not carry it, because it flags a declaration
request submitted directly to the President by a Tribal Nation,
independent of a state, not every row whose area happens to be a tribal
or village area. Do not use `tribal_request` to detect a tribal-area row;
use `area_scope = 'tribal'` (derived here from the `designated_area`
pattern above).

This collection's county rollup excludes every `area_scope = 'tribal'`
row (there is no single TIGER county it belongs to) and fans every
`area_scope = 'statewide'` row out to every TIGER county in that state
(45,837 fanned rows measured, this
build) before deduplicating by disaster number.

## New England and duplicate rows

FEMA repeats a disaster's county-level row under a different
`designated_area` when more than one named place shares the same FIPS
county code -- the issue's own example is New England towns, and the
largest single case measured in this release is Maine's unorganized
townships, all sharing Somerset County's FIPS code. Measured, this
release: 113 (disaster_number, state, county) group(s)
repeat under more than one `designated_area`, adding 823
extra rows beyond one-row-per-group. The county rollup's own dedup step
(`DISTINCT disaster_number, county_geoid`) collapses every one of these
back to a single count per county per disaster, which is what the issue
asks for.

## Connecticut and Alaska: resolved and unresolved geoids

Unlike BEA's own Connecticut/Wisconsin quirks (a clean before/after
split -- see `economy/bea_regional_accounts`'s AGENTS.md), FEMA's quirks
here are not time-boundaried:

- **Connecticut's 8 legacy counties** (244 rows,
  41 distinct disasters, measured through
  this release's own latest Connecticut row) are not superseded by
  planning-region codes in this data at any point -- FEMA keeps using
  `09001`-`09015` indefinitely. There is no resolution: the US Bureau of
  Labor Statistics' own technical note on the same Connecticut switch
  (OMB approved moving from 8 legacy counties to 9 planning regions in
  2022; it took effect in published data starting with 2024), [New 2024
  Connecticut counties](https://www.bls.gov/cew/classifications/areas/new-2024-connecticut-counties.htm),
  states plainly "there is no direct mapping between the old and new
  counties." These 8 codes ship in the crosswalk asset with a
  NULL target, kept and counted, never forced onto an invented mapping.
- **4 retired Alaska census-area codes** (12 (code,
  designated_area) combinations measured in this release) are not
  historical-only either: FEMA keeps using them for a Regional
  Educational Attendance Area or city school district keyed to the old
  boundary, as late as this release's own most recent Alaska row.
  7 of 12 combinations resolve to a single current
  TIGER county-equivalent with confidence (named in the crosswalk asset);
  5 do not (an REAA whose service area spans more than one
  current county-equivalent) and are left unmatched. See this module's
  own docstring in `tools/build_fema.py` for the citation behind each
  resolved row.

### Measured TIGER join report, county rollup (this build)

3,235/3,277 rollup rows matched a TIGER
county GEOID; 42 unmatched (examples:
02201, 02261, 02280, 09001, 09003, 09005, 09007, 09009); 0
TIGER county feature(s) this rollup never references. `WHERE geometry IS
NOT NULL` before mapping the county-rollup asset, or the unmatched rows
render as a gap. The freely-associated Pacific nations (FM, MH, PW:
85 raw rows measured) are not US states
or territories and have no TIGER geometry at all. A county-scope row
for one of them is still built into the rollup like any other county
row -- it is one of the unmatched geoids counted above (see the
examples), not dropped. Only a *statewide* declaration for one of them
would be excluded from the fan-out step specifically (there is no TIGER
county list for that state to fan out against); the two are different
places in the pipeline, and neither is an oversight.

## Recipes (all run against this release's output)

Most-declared counties since 2000, excluding COVID-19:

```sql
SELECT county_geoid, declarations_since_2000_excl_biological
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/fema_disaster_declarations_county_rollup.parquet')
ORDER BY declarations_since_2000_excl_biological DESC
LIMIT 10;
```

The COVID-19 distortion, made visible (every county's count jumps by
about one declaration when biological declarations are included):

```sql
SELECT
  avg(declarations_since_2000) AS avg_incl_covid,
  avg(declarations_since_2000_excl_biological) AS avg_excl_covid
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/fema_disaster_declarations_county_rollup.parquet');
```

Resolve a retired Alaska code to its current TIGER county-equivalent:

```sql
SELECT fips_state_code, fips_county_code, designated_area, tiger_geoid, tiger_name, note
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/fema_tiger_crosswalk.parquet')
WHERE quirk = 'ak_retired_code' AND tiger_geoid IS NOT NULL;
```

Every tribal-area row for one state (excluded from the county rollup,
kept in the raw table):

```sql
SELECT disaster_number, designated_area, declaration_date, incident_type
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/hazards/fema_disaster_declarations/fema_disaster_declarations.parquet')
WHERE area_scope = 'tribal' AND fips_state_code = '40'
ORDER BY declaration_date DESC
LIMIT 10;
```

## Joined copy, PMTiles and styles

`fema_disaster_declarations_county_rollup.parquet` is the "middle path" joined copy
(`tools/lib/tiger_join.write_joined_copy`): the rollup joined to TIGER/
Line 2026 polygon geometry, measured as of
`fema:as_of` = `2026-12-03` (this release's own latest `lastRefresh`
date, not wall-clock build time, so "years since" and "last 12 months"
are reproducible from the data itself). It backs this collection's
PMTiles (layer `counties`) and its six named map styles, every
sequential/diverging one a measured-quantile orange-red "hazard" ramp
(this collection's own hue family, distinct from every sibling GEOID-
table collection's ramp): declarations since 2000 excluding COVID-19
(default), the same including COVID-19 (a deliberate before/after pair
making the distortion visible, not an interesting hazard pattern on its
own), most frequent hazard excluding COVID-19 (categorical, conventional
per-hazard colors since one hue family cannot carry 8+ categories),
years since last declaration excluding COVID-19 (reversed ramp: most
recently hit = hottest color), the last 12 months excluding COVID-19,
and hurricane declarations (picked over a floods-only style: both cover
a similar number of counties measured in this release, but hurricanes
trace a sharper, more legible coastal-band pattern).

## How this file was built

`tools/build_fema.py` downloads the OpenFEMA full-file Parquet (never
the paged API), derives `county_geoid`/`area_scope` on the raw table,
builds the county rollup by resolving Alaska retired codes where
possible, fanning statewide rows out to every county in that state,
excluding tribal rows, deduplicating by (disaster_number, resolved
county geoid), and aggregating with and without biological declarations,
then joins the rollup to TIGER/Line 2026 county
geometry via `tools/lib/tiger_join.write_joined_copy`.

## Related collections

- [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json): the TIGER county geometry
  `county_geoid` joins to.
- `economy/bea_regional_accounts` / `economy/qcew_county` (built, same
  catalog): share `geoid`/`county_geoid` for a hazard-frequency-against-
  income comparison; see the README's own recipe.
- FEMA's National Flood Hazard Layer is mirrored elsewhere in the
  Portolan registry as `fema-nfhl-geoparquet` (search the registry for
  the current link); this collection covers declared disasters, not
  mapped flood zones.
- Other OpenFEMA datasets (Public Assistance funded projects, Individual
  Assistance, NFIP claims) join on `disaster_number` and county, and are
  natural future additions to this sub-catalog -- see the issue
  (portolan-sdi/portolan-data#94) for links.
