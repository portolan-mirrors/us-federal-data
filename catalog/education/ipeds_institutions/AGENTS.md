# Agent guide: IPEDS institutions

Points, one row per institution in the IPEDS directory (6,072
institutions, `HD2024` vintage). GeoParquet 1.1, WKB point geometry
in OGC:CRS84 (longitude, latitude), a `bbox` covering column,
Hilbert-sorted, zstd. Public domain.

Data: `https://data.source.coop/portolan-mirrors/us-federal-data/education/ipeds_institutions/ipeds_institutions.parquet`

## Keys

| Column | Use |
|---|---|
| `unitid` | IPEDS unique institution identifier. Stable; joins to every other IPEDS survey component (Finance, Human Resources, Admissions and more, none of which are in this collection yet), and to the [College Scorecard](https://collegescorecard.ed.gov/). |
| `opeid` | US Department of Education Title IV OPE ID. A different identifier than `unitid`; use it only to join to Federal Student Aid data that keys on OPE ID specifically. |
| `county_geoid` | 5-digit county GEOID from this catalog's own spatial join. Joins to any other county-level collection in this catalog on the same pinned TIGER vintage (`tools/sources.yaml`'s `tiger_vintage`). Prefer this over `county_fips_ipeds`; see the quirk below. |
| `state_geoid` | 2-digit state FIPS, derived from `county_geoid`. |

## Vintage mismatch: directory vs. survey components

This collection's five source files are not the same collection year,
on purpose. Every IPEDS enrollment/completions/graduation-rate file is
first released **provisional**, then reissued a year later as
**"Final/revised release"** once institutions have had a chance to
correct it — each file's own dictionary Introduction sheet explains
this (GR2022's wording differs slightly from EFFY2023's and
C2023_A's), but all three carry this sentence verbatim:

> "Final release data include revisions to the provisional release
> data that have been made by institutions during the subsequent data
> collection year."

At build time, `HD2024` (institution directory) was the newest
available; `EFFY2024` and `C2024_A` (completions) were each
still "Provisional release," while `EFFY2023`, `GR2022` and
`C2023_A` were each the newest file marked "Final/revised release."
This collection used the **final** files, per this catalog's policy of
preferring final data where available:

| Column prefix | File used | Collection year | Release status |
|---|---|---|---|
| directory, location, sector, Carnegie | `HD2024` | 2024-25 | Release 1 (HD has no provisional/final split) |
| `enrollment_12mo_*` | `EFFY2023` | 2022-23 | Final/revised |
| `enrollment_12mo_total_5yr_prior` | `EFFY2018` | 2017-18 | Final/revised |
| `grad_*` | `GR2022` | 2016/2019 entering cohorts, reported 2022 | Final/revised |
| `completions_*` | `C2023_A` | 2022-23 | Final/revised |

An institution that opened or closed between these vintages can carry a
real row with partially NULL survey-component columns; that is this
mismatch surfacing, not a bug in the join.

collection.json's own `temporal` extent is `2022-07-01` to
`2023-06-30`: the `EFFY2023` collection year, the oldest
and narrowest of the five files above. STAC's own temporal extent
describes the data's time coverage, not the directory's own
`HD2024` vintage this collection's name and tagline lead with; a
reader filtering on `temporal` gets the enrollment/completions/
graduation-rate window, not "2024-25."

## Quirks a query will hit

- **12-month enrollment counts online-only students the same as
  on-campus ones.** NCES's own page describes it as "a more complete
  picture of the number of students at non-traditional institutions" —
  which also means an institution with a large fully-online program
  reports a much larger `enrollment_12mo_total` than its fall-term
  headcount would suggest. Do not treat this column as comparable to a
  fall-enrollment figure from another source.
- **A closed institution drops out of a later HD release entirely.**
  `is_active_cycle = false` (78 rows in this release)
  marks only an institution `HD2024` itself still carries but flags
  closed, combined or out-of-scope partway through *this* cycle — not
  every institution that has ever closed. A multi-campus system
  sometimes reports as one UNITID; this collection does not attempt to
  split one.
- **`EFFYALEV` is missing from the five-year-earlier enrollment file.**
  `EFFY2018` predates that breakdown; this builder reads its
  `EFFYLEV = 1, LSTUDY = 999` row (the "all students total") instead,
  which is the one row both file schemas carry.
- **`CIPCODE = 99` is NCES's own all-fields-of-study total**, not a
  category this catalog invented: checked exhaustively against every
  `unitid`/`AWLEVEL` group in `C2023_A` (`MAJORNUM = 1`), not a
  handful of spot-checked institutions —
  19,310 groups across
  5,960 institutions this release,
  0 mismatch(es): summing every other
  `CIPCODE` row equals the `CIPCODE = 99` row for that same
  `unitid`/`AWLEVEL`.
- **`grad_rate_150pct` is NULL exactly when `grad_cohort_completers_150pct`
  is missing, which happens two ways.** 2,366
  institutions report no cohort at all
  (`grad_cohort_adjusted` is NULL — 3,706 of
  6,072 do report one); of those that do,
  52 report a cohort but no completers
  figure (`grad_cohort_completers_150pct` is NULL). A
  `grad_cohort_adjusted` of literal 0 does not occur in this release
  (measured). Either way the rate is NULL, never a computed 0%, which
  would misread "no reported completers" as "nobody graduated."
- **`county_fips_ipeds` (IPEDS's own COUNTYCD) and `county_geoid` (this
  catalog's point-in-polygon spatial join against Census TIGER county
  polygons, via `tools/lib/tiger_join.py`'s `spatial_join`) do not
  always agree.** Measured on this release:

  | | Institutions |
  |---|---:|
  | Both present and agree | 6,069 |
  | Both present, disagree | 0 |
  | Only `county_fips_ipeds` present | 0 |
  | Only `county_geoid` present | 0 |

  A disagreement is usually a point that sits right on a county line,
  or an institution's reported location drifting from its county of
  record (a system headquarters address, a satellite campus). Prefer
  `county_geoid` for a join to another collection in this catalog: it is
  measured the same way, against the same pinned TIGER vintage, for
  every GEOID-keyed collection here. This release measured no disagreements: every institution where both columns are present agrees.
- Geometry is OGC:CRS84 (degrees); use `ST_Distance_Sphere` for metres,
  the same pattern as every other point collection in this catalog (see
  `energy/eia860m_generators`'s AGENTS.md for the exact idiom).
- IPEDS's own imputation flag columns (`X`-prefixed, for example
  `XEYTOTLT`) are read by this builder — a flag of `H` ("value not
  derived, data not usable") turns the figure NULL rather than shipping
  a misleading number — but the flag columns themselves are not shipped.
  IPEDS carries no BLS-style disclosure-avoidance suppression codes, so
  `tools/lib/nulls.py`'s `suppress_to_null` is not used by this builder.

## Recipes (all run against this release's output)

Graduation rate leaders among larger cohorts:

```sql
SELECT institution_name, state, grad_rate_150pct
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/ipeds_institutions/ipeds_institutions.parquet')
WHERE grad_rate_150pct IS NOT NULL AND grad_cohort_adjusted >= 100
ORDER BY grad_rate_150pct DESC
LIMIT 5;
```

Result:

| Institution | State | Graduation rate (%) |
|---|---|---:|
| Tennessee College of Applied Technology-Murfreesboro | TN | 100.0 |
| United States Air Force Academy | CO | 99.9 |
| Indian Capital Technology Center-Muskogee | OK | 98.1 |
| Ohel Margulia Seminary | NY | 98.0 |
| Derech Hachaim Seminary | NY | 97.9 |

Institutions by sector and research tier:

```sql
SELECT control, carnegie_research_tier, count(*) AS n
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/ipeds_institutions/ipeds_institutions.parquet')
GROUP BY control, carnegie_research_tier
ORDER BY n DESC;
```

Five-year enrollment change, biggest gainers:

```sql
SELECT institution_name, state, enrollment_12mo_total,
       enrollment_12mo_total_5yr_prior, enrollment_12mo_change_5yr_pct
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/ipeds_institutions/ipeds_institutions.parquet')
WHERE enrollment_12mo_change_5yr_pct IS NOT NULL
ORDER BY enrollment_12mo_change_5yr_pct DESC
LIMIT 10;
```

Institutions within 50 km of a point (DuckDB spatial, filtering on
`bbox` first so only nearby row groups are read):

```sql
INSTALL spatial; LOAD spatial;
SELECT institution_name, state,
       round(ST_Distance_Sphere(ST_FlipCoordinates(geometry), ST_Point(42.3601, -71.0589)) / 1000, 1) AS km
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/ipeds_institutions/ipeds_institutions.parquet')
WHERE bbox.xmin BETWEEN -73 AND -69 AND bbox.ymin BETWEEN 41 AND 44
  AND ST_Distance_Sphere(ST_FlipCoordinates(geometry), ST_Point(42.3601, -71.0589)) < 50000
ORDER BY km;
```

Institutions per county, on the spatial-join `county_geoid` (not
`county_fips_ipeds`):

```sql
SELECT county_geoid, count(*) AS institutions,
       sum(enrollment_12mo_total) AS enrollment
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/ipeds_institutions/ipeds_institutions.parquet')
WHERE county_geoid IS NOT NULL
GROUP BY county_geoid
ORDER BY institutions DESC
LIMIT 10;
```

## How this file was built

`tools/build_ipeds.py` downloads `HD2024`, `EFFY2023`,
`EFFY2018`, `GR2022` and `C2023_A` (each zip's
`_rv`/`_RV` revised CSV in preference to the plain one — see the
vintage-mismatch section above), decodes every coded HD column from that
file's own dictionary Frequencies sheet (`decode_dictionary`, matching
both the mixed-case and all-lowercase header forms the dictionaries use),
pivots EFFY's and GR's long per-institution-per-category rows to one row
per institution, derives the graduation rate and 5-year enrollment
change, builds point geometry from HD's own `LONGITUD`/`LATITUDE`, then
runs `gpio sort hilbert --add-bbox --geoparquet-version 1.1 --compression
zstd`. Tiling:

```
tylertoo tiles ipeds_institutions.parquet ipeds_institutions.pmtiles --layer-name institutions --max-zoom auto:12 --name "IPEDS institutions" --description "US postsecondary institutions from IPEDS, with sector, enrollment, completions and graduation rate" --attribution "NCES IPEDS (public domain)" --no-density-drop --point-thinning 1 --include-property unitid --include-property institution_name --include-property city --include-property state --include-property sector --include-property control --include-property iclevel --include-property carnegie_research_tier --include-property locale --include-property enrollment_12mo_total --include-property grad_rate_150pct --include-property enrollment_12mo_change_5yr_pct --include-property completions_total --include-property is_active_cycle --include-property county_geoid --include-property state_geoid
```

## Related collections

- [College Scorecard](https://collegescorecard.ed.gov/) and [NSF HERD
  survey](https://ncses.nsf.gov/surveys/higher-education-research-development):
  linked only, not mirrored in this catalog.
- [us-census-tiger](https://parquetry.geomermaids.com/census/catalog/catalog.json): the TIGER
  county polygons `county_geoid` is joined against (see the quirks
  section above for the measured agreement with IPEDS's own county
  code).
