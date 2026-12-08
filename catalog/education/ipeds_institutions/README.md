# IPEDS institutions

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/education/ipeds_institutions/collection.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)

Postsecondary institutions from the directory file `HD2024` of
[IPEDS](https://nces.ed.gov/ipeds/use-the-data): **6,072 rows**, one
for each institution in the file, as points. The dictionary of the file
says: "This file contains directory information for every institution in the 2024-25 IPEDS universe." Each row has location, sector, Carnegie
classification, 12-month enrollment, completions and a graduation rate.
The builder joins five IPEDS files on `UNITID`, and the files have
different collection years. [AGENTS.md](AGENTS.md#source-files-and-years)
lists the file of each column.
<!-- claim-check: ipeds-row-count
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/ipeds_institutions/ipeds_institutions.parquet') HAVING n != 6072;
-->

## What a row is

One row for each institution in `HD2024`. Rows by `control`:

| `control` | Rows |
|---|---:|
| `Private for-profit` | 2,257 |
| `Public` | 1,980 |
| `Private not-for-profit` | 1,813 |
| `{Not available}` | 22 |
<!-- claim-check: ipeds-control-counts
SELECT control, count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/ipeds_institutions/ipeds_institutions.parquet') GROUP BY control HAVING (control, n) NOT IN (('Private for-profit', 2257), ('Public', 1980), ('Private not-for-profit', 1813), ('{Not available}', 22));
-->

`{Not available}` is a dictionary label, and the braces are part of the
value. [AGENTS.md](AGENTS.md#codes-for-missing-values) lists each such
label.

Rows by `carnegie_research_tier`, for the rows where it is not NULL:

| Tier | Rows |
|---|---:|
| R1 | 146 |
| R2 | 133 |

## Coverage

- 5,915 rows have an `enrollment_12mo_total`,
  3,706 a `grad_cohort_adjusted`, 3,654 a
  `grad_rate_150pct` and 5,916 a `completions_total`.
- The measured extent is
  [-170.7428, -14.3226, 171.3781, 71.3247] (longitude,
  latitude).
- `county_geoid` is NULL for College of Micronesia-FSM (Pohnpei, FM), College of the Marshall Islands (Majuro, MH), Palau Community College (Koror, PW).
  [AGENTS.md](AGENTS.md#county-columns) compares `county_geoid` with
  `county_fips_ipeds`.
- The [Schema](#schema) section gives the row counts of the flag columns
  and of the NULL values.
<!-- claim-check: ipeds-grad-rate-null-not-zero
SELECT unitid, grad_cohort_completers_150pct, grad_rate_150pct FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/ipeds_institutions/ipeds_institutions.parquet') WHERE grad_cohort_completers_150pct IS NULL AND grad_rate_150pct IS NOT NULL LIMIT 10;
-->
<!-- claim-check: ipeds-null-county
SELECT count(*) AS n FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/ipeds_institutions/ipeds_institutions.parquet') WHERE county_geoid IS NULL HAVING n != 3;
-->

## Quick Start

The largest institutions by 12-month enrollment:

```sql
SELECT institution_name, state, enrollment_12mo_total
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/ipeds_institutions/ipeds_institutions.parquet')
ORDER BY enrollment_12mo_total DESC NULLS LAST, institution_name
LIMIT 5;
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

- The [NCES page on 12-month enrollment](https://nces.ed.gov/ipeds/survey-components/5) says: "Because this enrollment measure encompasses an entire year, it provides a more complete picture of the number of students at non-traditional institutions that enroll students year round or for short-term programs."
- The [College Scorecard data page](https://collegescorecard.ed.gov/data/) lists "Crosswalk files for 2000-01 through 2022-23 that link the Department's OPEID with an IPEDS UNITID for each institution." This collection has both identifiers, as `opeid` and `unitid`.

Other uses: a map of institutions by `control` or
`carnegie_research_tier`, a comparison of `grad_rate_150pct` between
sectors, and a count of institutions for each county with `county_geoid`.

## Limitations

- The columns do not have one year. The directory, the enrollment, the
  completions and the graduation-rate columns come from files of different
  collection years. See [AGENTS.md](AGENTS.md#source-files-and-years).
- `enrollment_12mo_total` is a 12-month count. The
  [NCES page on 12-month enrollment](https://nces.ed.gov/ipeds/survey-components/5), read on
  2026-12-08, says: "The 12-month Enrollment count is the unduplicated headcount of students enrolled over a 12-month period." Do not compare it with a
  count for one term.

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
| `unitid` | int64 | Unique identification number of the institution (UNITID). The builder joins the five IPEDS files on it. |
| `institution_name` | string | Institution name (INSTNM in HD2024). |
| `alias` | string | Institution name alias (IALIAS). NULL where the source is blank. |
| `address` | string | Street address or post office box (ADDR). |
| `city` | string | City (CITY). |
| `state` | string | State abbreviation (STABBR). The column has 59 values, which include territory codes. |
| `zip` | string | ZIP code (ZIP). |
| `website` | string | Website address (WEBADDR). NULL where the source is blank. |
| `opeid` | string | Office of Postsecondary Education (OPE) ID number (OPEID). NULL where the source is blank. |
| `opeflag_code` | int64 | OPE Title IV eligibility indicator code (OPEFLAG). |
| `opeflag` | string | Derived. opeflag_code decoded with the HD2024 dictionary. Values: 'Participates in Title IV federal financial aid programs' (1), 'Branch campus of a main campus that participates in Title IV' (2), 'Deferment only - limited participation' (3), 'Not currently participating in Title IV, has an OPE ID number' (5), 'Not currently participating in Title IV, does not have OPE ID number' (6). |
| `title_iv_participant` | bool | Derived. True where opeflag_code is 1, 2 or 3. False for each other code. True on 5,876 rows and false on 196 rows. |
| `sector_code` | int64 | Sector of institution code (SECTOR). |
| `sector` | string | Derived. sector_code decoded with the HD2024 dictionary, for example 'Public, 4-year or above'. |
| `control_code` | int64 | Control of institution code (CONTROL). |
| `control` | string | Derived. control_code decoded with the HD2024 dictionary. Values: '{Not available}' (-3), 'Public' (1), 'Private not-for-profit' (2), 'Private for-profit' (3). |
| `iclevel_code` | int64 | Level of institution code (ICLEVEL). |
| `iclevel` | string | Derived. iclevel_code decoded with the HD2024 dictionary. Values: '{Not available}' (-3), 'Four or more years' (1), 'At least 2 but less than 4 years' (2), 'Less than 2 years (below associate)' (3). |
| `locale_code` | int64 | Degree of urbanization code (LOCALE, urban-centric locale). |
| `locale` | string | Derived. locale_code decoded with the HD2024 dictionary, for example 'City: Large'. |
| `inst_size_code` | int64 | Institution size category code (INSTSIZE). |
| `inst_size` | string | Derived. inst_size_code decoded with the HD2024 dictionary. The dictionary describes INSTSIZE as "Institution size category based on total students enrolled for credit, Fall 2019". The enrollment columns of this table come from a different file. |
| `carnegie_basic_2021_code` | int64 | Carnegie Classification 2021: Basic code (C21BASIC). |
| `carnegie_basic_2021` | string | Derived. carnegie_basic_2021_code decoded with the HD2024 dictionary. |
| `carnegie_research_tier` | string | Derived. 'R1' where carnegie_basic_2021_code is 15 ('Doctoral Universities: Highest Research Activity'). 'R2' where it is 16 ('Doctoral Universities: Higher Research Activity'). NULL for each other code. The names R1 and R2 are not in the source. |
| `hbcu` | bool | Derived. True where HBCU (Historically Black College or University) has the label 'Yes'. True on 102 rows. |
| `tribal_college` | bool | Derived. True where TRIBAL (Tribal college) has the label 'Yes'. True on 35 rows. |
| `is_active_cycle` | bool | Derived. True where CYACTIVE (Institution is active in current year) is 1. False for each other code. The dictionary label of code 3 is 'No, closed, combined, or out-of-scope'. False on 78 rows. |
| `cbsa_geoid` | string | Core Based Statistical Area code (CBSA), zero-padded to 5 digits. NULL where the source code is not above zero. The dictionary says: "If an institution is not associated with a CBSA the value of this variable is not applicable (-2)." NULL on 276 rows. |
| `cbsa_type_code` | int64 | CBSA type code (CBSATYPE). |
| `cbsa_type` | string | Derived. cbsa_type_code decoded with the HD2024 dictionary. Values: 'Not applicable' (-2), 'Metropolitan Statistical Area' (1), 'Micropolitan Statistical Area' (2). |
| `county_fips_ipeds` | string | Derived. FIPS county code (COUNTYCD), zero-padded to 5 digits. NULL where the source code is not above zero. The dictionary says: "County codes are based on TIGER 2023." |
| `county_name_ipeds` | string | County name (COUNTYNM). NULL where the source is blank. |
| `county_geoid` | string | Derived. County GEOID from a point-in-polygon join to the US Census TIGER county polygons of TIGER 2026. NULL for a point outside all county polygons. NULL on 3 rows. |
| `state_geoid` | string | Derived. The first two characters of county_geoid (state FIPS). NULL where county_geoid is NULL. |
| `enrollment_12mo_total` | int32 | 12-month unduplicated headcount (EFYTOTLT in EFFY2023) of the row with EFFYALEV = 1 ('All students total'). |
| `enrollment_12mo_undergrad` | int32 | The same headcount for EFFYALEV = 2 ('Undergraduate total'). |
| `enrollment_12mo_grad` | int32 | The same headcount for EFFYALEV = 12 ('Graduate'). |
| `enrollment_12mo_total_5yr_prior` | int32 | 12-month unduplicated headcount (EFYTOTLT in EFFY2018) of the row with EFFYLEV = 1 ('All students total') and LSTUDY = 999 ('Generated total'). That file has no EFFYALEV column. |
| `enrollment_12mo_change_5yr_pct` | float64 | Derived. 100 * (enrollment_12mo_total - enrollment_12mo_total_5yr_prior) / enrollment_12mo_total_5yr_prior, rounded to 1 decimal. NULL where one of the two values is NULL or the prior total is 0. |
| `grad_cohort_level` | string | Derived. '4-year' where the institution has a GRTYPE 2 value in GR2022. '2-year-or-less' where it has a GRTYPE 29 value and no GRTYPE 2 value. NULL where it has neither. |
| `grad_cohort_entry_year` | int32 | Derived. The cohort year from the title of the GR2022 dictionary: 2016 where grad_cohort_level is '4-year' and 2019 where it is '2-year-or-less'. |
| `grad_cohort_adjusted` | int32 | GRTOTLT in GR2022 of the row with GRTYPE 2 ('4-year institutions, Adjusted cohort (revised cohort minus exclusions)') or, for a '2-year-or-less' row, GRTYPE 29. |
| `grad_cohort_completers_150pct` | int32 | GRTOTLT in GR2022 of the row with GRTYPE 3 ('4-year institutions, Completers within 150% of normal time') or, for a '2-year-or-less' row, GRTYPE 30. |
| `grad_rate_150pct` | float64 | Derived. 100 * grad_cohort_completers_150pct / grad_cohort_adjusted, rounded to 1 decimal. NULL where one of the two values is NULL or the cohort is 0. |
| `completions_associate` | int32 | Awards (CTOTALT, 'Grand total') in C2023_A for AWLEVEL 3 (Associate's degree), from the rows with CIPCODE = 99 and MAJORNUM = 1 ('First major'). |
| `completions_bachelor` | int32 | The same for AWLEVEL 5 (Bachelor's degree). |
| `completions_master` | int32 | The same for AWLEVEL 7 (Master's degree). |
| `completions_doctor` | int32 | Derived. The sum of the same awards for the doctor's degree AWLEVEL codes 17, 18, 19. |
| `completions_certificate` | int32 | Derived. The sum of the same awards for the certificate AWLEVEL codes 1, 2, 4, 6, 8, 20, 21. |
| `completions_total` | int32 | Derived. The sum of the five completions columns of this table. |
| `geometry` | geometry | Derived. Point (WKB, OGC:CRS84) from LONGITUD and LATITUDE of HD2024. NULL on 0 of 6,072 rows. |
| `bbox` | struct | Derived. GeoParquet 1.1 bounding-box covering column (xmin, ymin, xmax, ymax). For a point it repeats the coordinates. |

Generated from `table:columns` in [collection.json](collection.json); see
the [agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Sector (default) | Circles colored by `control` and sized by `enrollment_12mo_total`. |
| Research universities (R1/R2) | Institutions where `carnegie_research_tier` is R1 or R2, sized by `enrollment_12mo_total`. |
| 12-month enrollment | Circles in one color, sized by `enrollment_12mo_total`. |
| Graduation rate (150% of normal time) | Circles colored by `grad_rate_150pct` on a sequential ramp. A grey layer shows the institutions where the rate is NULL. |
| 5-year enrollment change | Circles colored by `enrollment_12mo_change_5yr_pct` on a diverging ramp with its center at zero. A grey layer shows the institutions where the value is NULL. |

## Source and license

Producer: [National Center for Education Statistics](https://nces.ed.gov/ipeds/use-the-data).
Original source: [Integrated Postsecondary Education Data System (IPEDS)](https://nces.ed.gov/ipeds/use-the-data).
- [HD2024 directory file](https://nces.ed.gov/ipeds/datacenter/data/HD2024.zip)
- [HD2024 data dictionary](https://nces.ed.gov/ipeds/datacenter/data/HD2024_Dict.zip)
- [EFFY2023 12-month enrollment file](https://nces.ed.gov/ipeds/datacenter/data/EFFY2023.zip)
- [EFFY2023 data dictionary](https://nces.ed.gov/ipeds/datacenter/data/EFFY2023_Dict.zip)
- [EFFY2018 12-month enrollment file](https://nces.ed.gov/ipeds/datacenter/data/EFFY2018.zip)
- [GR2022 graduation rates file](https://nces.ed.gov/ipeds/datacenter/data/GR2022.zip)
- [GR2022 data dictionary](https://nces.ed.gov/ipeds/datacenter/data/GR2022_Dict.zip)
- [C2023_A completions file](https://nces.ed.gov/ipeds/datacenter/data/C2023_A.zip)
- [C2023_A data dictionary](https://nces.ed.gov/ipeds/datacenter/data/C2023_A_Dict.zip)

License: [Public domain (US government work)](https://www.law.cornell.edu/uscode/text/17/105). [Section 105 of title 17 of the US Code](https://www.law.cornell.edu/uscode/text/17/105) says: "Copyright protection under this title is not available for any work of the United States Government". NCES is part of the US Department of Education.

Attribution: *U.S. Department of Education, National Center for Education Statistics, Integrated Postsecondary Education Data System (IPEDS)*

Cite as: *U.S. Department of Education, National Center for Education Statistics, Integrated Postsecondary Education Data System (IPEDS). https://nces.ed.gov/ipeds/use-the-data*

Changes from the source: the builder joins the HD2024, EFFY2023, EFFY2018, GR2022 and C2023_A files on UNITID into one row for each institution of HD2024. The column names are in snake_case. For OPEFLAG, SECTOR, CONTROL, ICLEVEL, LOCALE, INSTSIZE, C21BASIC and CBSATYPE the table has the source code in a `_code` column and the dictionary label in a text column. HBCU, TRIBAL and CYACTIVE are booleans (`hbcu`, `tribal_college`, `is_active_cycle`). The builder makes one row for each institution from the rows of the EFFY, GR and C files. It makes the point geometry from LONGITUD and LATITUDE and drops those two columns. It writes NULL for a value with the imputation flag `H`, and it does not keep the flag columns. Columns marked *Derived.* in the schema are computed by this catalog. Each other value is as published by NCES.
The producer does not endorse this mirror.
