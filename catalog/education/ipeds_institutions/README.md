# IPEDS institutions

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/education/ipeds_institutions/collection.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)

Every institution in the **2024-25**
[IPEDS](https://nces.ed.gov/ipeds/use-the-data) universe (HD2024's own
wording, not only Title IV participants — see `title_iv_participant`):
**6,072 institutions** as points, with
location, sector, Carnegie classification, 12-month enrollment,
completions and a graduation rate, joined from five IPEDS survey-component
files on `UNITID`. NCES's own
[12-month Enrollment component page](https://nces.ed.gov/ipeds/survey-components/5)
describes that figure as "the unduplicated headcount of students enrolled
over a 12-month period" — a different, larger count than the single-term
fall enrollment most dashboards show. This collection's enrollment,
completions and graduation-rate figures come from the newest release each
file's own dictionary marks **"Final/revised release"**, not the newer
"Provisional release" year, so they lag the directory's own vintage by
one to two collection years; see [AGENTS.md](AGENTS.md) for exactly which
file-year each column comes from and why.
<!-- claim-check: ipeds-row-count
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/ipeds_institutions/ipeds_institutions.parquet') HAVING n != 6072;
-->

## What a row is

One row per institution in `HD2024`, by sector (`control`):

| Sector | Institutions |
|---|---:|
| Private for-profit | 2,257 |
| Public | 1,980 |
| Private not-for-profit | 1,813 |
| {Not available} | 22 |

Of these, Carnegie classifies the following as research universities:

| Tier | Institutions |
|---|---:|
| R1 | 146 |
| R2 | 133 |

## Coverage

5,915 institutions carry a 12-month enrollment figure,
3,706 a graduation-rate cohort (an institution with no
first-time, full-time degree-seeking cohort that year reports none) and
5,916 a completions total. Of the
3,706 institutions with a cohort,
3,654 also have a computed `grad_rate_150pct`; the remaining
52 report a cohort but no completers
figure, which leaves the rate NULL (see AGENTS.md).
<!-- claim-check: ipeds-grad-rate-null-not-zero
SELECT unitid, grad_cohort_completers_150pct, grad_rate_150pct FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/ipeds_institutions/ipeds_institutions.parquet') WHERE grad_cohort_completers_150pct IS NULL AND grad_rate_150pct IS NOT NULL LIMIT 10;
-->
78 institutions are marked closed, combined or
out-of-scope partway through this directory's own collection cycle — see
AGENTS.md's quirk note on this before filtering on `is_active_cycle`.
0 row(s) have no coordinates. The measured spatial extent
is [-170.7428, -14.3226, 171.3781, 71.3247] (lon/lat),
reaching into Alaska, Hawaii, Puerto Rico and other US territories IPEDS
covers. `county_geoid` (this catalog's own spatial join against Census
TIGER county polygons) agrees with IPEDS's own `county_fips_ipeds` for
6,069 of 6,069
institutions where both are present (0
disagree); see AGENTS.md for the detail.

## Quick Start

```sql
INSTALL spatial; LOAD spatial;
SELECT institution_name, state, sector, enrollment_12mo_total, grad_rate_150pct
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/ipeds_institutions/ipeds_institutions.parquet')
ORDER BY enrollment_12mo_total DESC NULLS LAST
LIMIT 10;
```

## Largest institutions by 12-month enrollment

```sql
SELECT institution_name, state, enrollment_12mo_total
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/ipeds_institutions/ipeds_institutions.parquet')
ORDER BY enrollment_12mo_total DESC NULLS LAST
LIMIT 10;
```

Result:

| Institution | State | 12-month enrollment |
|---|---|---:|
| Southern New Hampshire University | NH | 251,081 |
| Western Governors University | UT | 236,992 |
| Ivy Tech Community College | IN | 164,377 |
| Grand Canyon University | AZ | 159,769 |
| University of Phoenix-Arizona | AZ | 144,109 |

## Suggested uses

- NCES's own [College Navigator](https://nces.ed.gov/collegenavigator/) and [College Scorecard](https://collegescorecard.ed.gov/) (US Department of Education) both present IPEDS directory, enrollment and completions figures institution-by-institution, the same source files this collection mirrors at scale.
- The [Carnegie Classification of Institutions of Higher Education](https://carnegieclassifications.acenet.edu/), maintained by the American Council on Education, is the authority behind the `carnegie_basic_2021` column this collection carries verbatim from IPEDS's own directory file.

Beyond those attested uses: mapping research-university density by
region (`carnegie_research_tier`); finding where enrollment grew or
shrank over five years (`enrollment_12mo_change_5yr_pct`); comparing
graduation rates across sectors; counting institutions per county on
`county_geoid`, joined to other county-level collections in this catalog.

## Limitations

The directory (`HD2024`) and the enrollment/completions/
graduation-rate columns are not the same vintage; see AGENTS.md before
treating any of this as a single snapshot year. 12-month enrollment
counts a student once regardless of delivery mode, which inflates the
figure for institutions with a large online-only program relative to
their physical campus. A closed institution disappears from a later HD
release entirely rather than staying with a closed flag, so this
collection's own `is_active_cycle = false` rows are institutions that
closed *during* `HD2024`'s own cycle, not every closed institution
IPEDS has ever recorded. `county_fips_ipeds` and `county_name_ipeds` are
as NCES reports them; `county_geoid` is this catalog's own independent
spatial join against Census TIGER county polygons. This release measured no disagreements: all 6,069 institutions with both columns present agree; see AGENTS.md for the full county-code comparison.

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`ipeds_institutions.parquet`](https://data.source.coop/portolan-mirrors/us-federal-data/education/ipeds_institutions/ipeds_institutions.parquet) | 0.7 MB |
| PMTiles | [`ipeds_institutions.pmtiles`](https://data.source.coop/portolan-mirrors/us-federal-data/education/ipeds_institutions/ipeds_institutions.pmtiles) | 3.6 MB |

Row count: 6,072 (`table:row_count` in
[collection.json](collection.json)).

## Schema

| Column | Type | Description |
|---|---|---|
| `unitid` | int64 | IPEDS unique institution identifier. Stable key; joins to every other IPEDS survey component and to the College Scorecard. |
| `institution_name` | string | Institution's legal name. |
| `alias` | string | Alternate name(s), as reported. NULL where none. |
| `address` | string | Street address. |
| `city` | string | City. |
| `state` | string | Two-letter state or territory postal code. |
| `zip` | string | ZIP code. |
| `website` | string | Institution's home page, as reported. NULL where none. |
| `opeid` | string | US Department of Education Title IV OPE ID. Joins to Federal Student Aid data; distinct from unitid. |
| `opeflag_code` | int64 | OPEFLAG numeric code, kept alongside the decoded opeflag for readers who want the source value. |
| `opeflag` | string | Derived. OPEFLAG decoded from HD2024's own data dictionary: whether and how this institution currently relates to Title IV federal student aid (full participant, a branch campus of one, deferment-only, or not currently participating, with or without an OPE ID on file). |
| `title_iv_participant` | bool | Derived. True where opeflag_code is 1, 2 or 3 (participates in Title IV, is a branch campus of a participant, or has deferment-only limited participation); False where it is 5 or 6 (not currently participating). This collection's universe is every institution in the 2024-25 IPEDS universe (HD2024's own wording), not only Title IV participants -- filter on this column for participants only. |
| `sector_code` | int64 | SECTOR numeric code, kept alongside the decoded sector for readers who want the source value. |
| `sector` | string | Derived. SECTOR decoded from HD2024's own data dictionary: control crossed with level (e.g. 'Public, 4-year or above'). |
| `control_code` | int64 | CONTROL numeric code. |
| `control` | string | Derived. CONTROL decoded: Public, Private not-for-profit or Private for-profit. |
| `iclevel_code` | int64 | ICLEVEL numeric code. |
| `iclevel` | string | Derived. ICLEVEL decoded: institution's own level (four-or-more years / at least 2 but less than 4 / less than 2 years). |
| `locale_code` | int64 | LOCALE numeric code (NCES urban-centric locale). |
| `locale` | string | Derived. LOCALE decoded (e.g. 'City: Large', 'Rural: Remote'). |
| `inst_size_code` | int64 | INSTSIZE numeric code. |
| `inst_size` | string | Derived. INSTSIZE decoded, a banded total-enrollment category HD reports independently of the EFFY enrollment columns in this table. |
| `carnegie_basic_2021_code` | int64 | C21BASIC numeric code (2021 edition of the Carnegie Basic Classification). |
| `carnegie_basic_2021` | string | Derived. C21BASIC decoded, verbatim from HD's own dictionary. See https://carnegieclassifications.acenet.edu/ for the classification's full methodology. |
| `carnegie_research_tier` | string | Derived. 'R1' where carnegie_basic_2021_code = 15 ('Doctoral Universities: Highest Research Activity'), 'R2' where it is 16 ('...Higher Research Activity') — the common shorthand for those two codes, not an NCES column. NULL for every other institution. |
| `hbcu` | bool | Historically Black College or University, as HD reports it. |
| `tribal_college` | bool | Tribal college or university, as HD reports it. |
| `is_active_cycle` | bool | Derived from CYACTIVE. False for an institution HD2024 itself marks closed, combined or out-of-scope mid-cycle (78 institutions in this release). A closed institution is dropped entirely from a later HD release, not kept with this flag set — see AGENTS.md. |
| `cbsa_geoid` | string | Core-Based Statistical Area code (5-digit), as HD reports it. NULL where the institution is outside any CBSA. |
| `cbsa_type_code` | int64 | CBSATYPE numeric code. |
| `cbsa_type` | string | Derived. CBSATYPE decoded: Metropolitan or Micropolitan. |
| `county_fips_ipeds` | string | Derived. HD's own COUNTYCD, zero-padded to a 5-digit county FIPS, as the institution itself reported it. Compare to county_geoid, which this catalog measures independently via a spatial join; see that column's own description and AGENTS.md for what a disagreement usually means. |
| `county_name_ipeds` | string | County name, as HD reports it (text, not a code). Do not string-match it to a Census county table; use county_geoid instead. |
| `county_geoid` | string | Derived. 5-digit county GEOID from a point-in-polygon spatial join against US Census TIGER/Line county polygons (tools/lib/tiger_join.py's spatial_join), not from IPEDS's own COUNTYCD. The join key this catalog's other collections use for a county rollup. Measured against county_fips_ipeds: 6,069 agree, 0 disagree, 0 have only the IPEDS code, 0 have only the spatial-join code. See AGENTS.md for what a disagreement usually means. |
| `state_geoid` | string | Derived. 2-digit state FIPS, the first two characters of county_geoid. |
| `enrollment_12mo_total` | int32 | 12-month unduplicated headcount, all students, 2023 final/revised release (EFFYALEV = 1). Counts a student once per institution across the full year regardless of term, which counts online-only students the same as on-campus ones — see AGENTS.md's quirk note. |
| `enrollment_12mo_undergrad` | int32 | 12-month unduplicated undergraduate headcount (EFFYALEV = 2), same release. |
| `enrollment_12mo_grad` | int32 | 12-month unduplicated graduate headcount (EFFYALEV = 12), same release. |
| `enrollment_12mo_total_5yr_prior` | int32 | 12-month unduplicated headcount, all students, 2018 final/revised release, for the 5-year comparison below. That release predates EFFYALEV; see AGENTS.md. |
| `enrollment_12mo_change_5yr_pct` | float64 | Derived. 100 * (enrollment_12mo_total - enrollment_12mo_total_5yr_prior) / enrollment_12mo_total_5yr_prior, rounded to 1 decimal. NULL where either side is NULL or the prior total is 0. |
| `grad_cohort_level` | string | Derived. Which GRTYPE branch this institution's cohort was computed from: '4-year' or '2-year-or-less'. NULL where the institution reported neither (no first-time, full-time degree/certificate-seeking cohort that year). |
| `grad_cohort_entry_year` | int32 | Derived. The cohort's entering year: 2016 for a 4-year institution, 2019 for a 2-year-or-less one, per GR2022's own dictionary Introduction sheet. |
| `grad_cohort_adjusted` | int32 | Adjusted cohort size (revised cohort minus allowed exclusions): GRTYPE 2 for a 4-year institution, GRTYPE 29 for a 2-year-or-less one. |
| `grad_cohort_completers_150pct` | int32 | Number of the adjusted cohort who completed any degree or certificate within 150% of normal time: GRTYPE 3 or GRTYPE 30. |
| `grad_rate_150pct` | float64 | Derived. 100 * grad_cohort_completers_150pct / grad_cohort_adjusted, rounded to 1 decimal. This is the commonly cited '150% of normal time' graduation rate (6-year rate for a bachelor's cohort, 3-year rate for an associate's/certificate cohort). NULL whenever grad_cohort_completers_150pct is NULL -- no cohort at all, or a cohort with no completers figure -- never a computed 0%; see AGENTS.md for the counts. |
| `completions_associate` | int32 | Associate's degrees conferred 2022-23 (AWLEVEL 3), all fields of study (CIPCODE = 99), first major only (MAJORNUM = 1). |
| `completions_bachelor` | int32 | Bachelor's degrees conferred, same scope (AWLEVEL 5). |
| `completions_master` | int32 | Master's degrees conferred, same scope (AWLEVEL 7). |
| `completions_doctor` | int32 | Derived. Sum of AWLEVEL 17 (research/scholarship), 18 (professional practice) and 19 (other) doctor's degrees conferred, same scope. |
| `completions_certificate` | int32 | Derived. Sum of every certificate AWLEVEL (below and above the baccalaureate: 1, 2, 4, 6, 8, 20, 21), same scope. |
| `completions_total` | int32 | Derived. Sum of every award level above (associate's, bachelor's, master's, doctor's, certificate). Not NCES's own AWLEVEL 15 total row, which does not appear at CIPCODE = 99 for every institution in this release; summed by this builder instead so every institution gets a total. |
| `geometry` | geometry | Derived. Point (WKB, OGC:CRS84) built from HD's own LONGITUD/LATITUDE columns, which are dropped. Every institution in HD2024 carries coordinates (0 without, measured) so this column is essentially never NULL in this release. |
| `bbox` | struct | Derived. GeoParquet 1.1 bounding-box covering column (xmin, ymin, xmax, ymax); for a point it repeats the coordinates. |

Generated from `table:columns` in [collection.json](collection.json); see
the [agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Sector (default) | Categorical circles by control (public, private not-for-profit, private for-profit), sized by 12-month enrollment. |
| Research universities (R1/R2) | Only institutions Carnegie classifies as R1 or R2 ('Doctoral Universities: Highest/Higher Research Activity'), sized by 12-month enrollment. |
| 12-month enrollment | Every institution, uniform color, sized by 12-month unduplicated enrollment. |
| Graduation rate (150% of normal time) | Sequential ramp over the 150%-of-normal-time graduation rate (6-year rate for bachelor's cohorts, 3-year rate for associate's/certificate cohorts); a grey layer underneath catches an institution with no cohort reported. |
| 5-year enrollment change | Zero-anchored diverging ramp of the percent change in 12-month enrollment from 2018 to 2023; a grey layer underneath catches an institution missing either year's figure. |

## Source and license

Producer: [National Center for Education Statistics](https://nces.ed.gov/ipeds/use-the-data).
Original source: [Integrated Postsecondary Education Data System (IPEDS)](https://nces.ed.gov/ipeds/use-the-data).
- [HD2024 Institutional Characteristics directory (original, mirrored vintage)](https://nces.ed.gov/ipeds/datacenter/data/HD2024.zip)
- [HD2024 data dictionary (IPEDS's own; decodes sector, control, locale, Carnegie and other coded columns)](https://nces.ed.gov/ipeds/datacenter/data/HD2024_Dict.zip)
- [EFFY2023 12-month enrollment, final/revised release (2022-23)](https://nces.ed.gov/ipeds/datacenter/data/EFFY2023.zip)
- [EFFY2023 data dictionary (decodes EFFYALEV/EFFYLEV student-level categories)](https://nces.ed.gov/ipeds/datacenter/data/EFFY2023_Dict.zip)
- [EFFY2018 12-month enrollment, final/revised release (2017-18; five-year comparison)](https://nces.ed.gov/ipeds/datacenter/data/EFFY2018.zip)
- [GR2022 graduation rates, final/revised release (2016/2019 entering cohorts)](https://nces.ed.gov/ipeds/datacenter/data/GR2022.zip)
- [GR2022 data dictionary (decodes GRTYPE cohort/completion codes)](https://nces.ed.gov/ipeds/datacenter/data/GR2022_Dict.zip)
- [C2023_A completions by award level, final/revised release (2022-23)](https://nces.ed.gov/ipeds/datacenter/data/C2023_A.zip)
- [C2023_A data dictionary (decodes AWLEVEL award-level codes)](https://nces.ed.gov/ipeds/datacenter/data/C2023_A_Dict.zip)

License: [Public domain (US government work)](https://www.law.cornell.edu/uscode/text/17/105). 17 U.S.C. 105 states "Copyright protection under this title is not available for any work of the United States Government." NCES's IPEDS data-file pages carry no separate reuse statement beyond this general rule; STAC has no SPDX identifier for a US-government-work dedication, so `license` is `other` with this link, the same choice this catalog makes for every other federal statistical source (see energy/eia860m_generators's metadata.yaml for the precedent).

Attribution: *U.S. Department of Education, National Center for Education Statistics, Integrated Postsecondary Education Data System (IPEDS)*

Cite as: *U.S. Department of Education, National Center for Education Statistics, Integrated Postsecondary Education Data System (IPEDS). https://nces.ed.gov/ipeds/use-the-data*

Changes from the source: the HD2024 directory, EFFY2023 12-month enrollment, EFFY2018 12-month enrollment (five-year comparison), GR2022 graduation rates and C2023_A completions files are joined on `UNITID` into one wide table, one row per institution; coded columns (`SECTOR`, `CONTROL`, `LOCALE`, `HBCU`, `TRIBAL`, `INSTSIZE`, `CYACTIVE`, `C21BASIC`) are decoded from IPEDS's own dictionary Frequencies sheets into sibling `*_label`-style text columns, the original numeric code kept alongside; EFFY's and GR's long (many-rows-per-institution) layout is pivoted to one row per institution; point geometry is built from the source's own `LATITUDE`/`LONGITUD` columns, which are dropped; snake_case column names throughout. Columns marked *Derived.* in the schema are computed by this catalog; every other value is as published by NCES, including its own imputation flags, which this builder reads but does not ship as separate columns (see AGENTS.md).
The producer does not endorse this mirror.
