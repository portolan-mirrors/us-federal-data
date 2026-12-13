# Education

Part of the [US Federal Data catalog](../README.md).

<!-- generated:nav:start -->
[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/education/catalog.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)
<!-- generated:nav:end -->

Mirrors four National Center for Education Statistics products, from prekindergarten through postsecondary. `public_schools` gives one point for each public elementary and secondary school in the current [Common Core of Data](https://nces.ed.gov/ccd/files.asp) collection, with a grade span, a school level, a locale class and enrollment. `private_schools` gives one point for each school in the [Private School Universe Survey](https://nces.ed.gov/surveys/pss/) public-use file, with an affiliation, a typology and a sampling weight. `school_districts` gives the [EDGE composite boundary](https://nces.ed.gov/programs/edge/Geographic/DistrictBoundaries) of each public school district, with the Common Core of Data directory and membership columns on the same row. `ipeds_institutions` gives one point for each institution in the [IPEDS](https://nces.ed.gov/ipeds/use-the-data) directory file. It includes institutions that do not participate in Title IV federal student aid, which `title_iv_participant` marks as false. Every row there has location, sector, Carnegie classification, 12-month enrollment, completions and a graduation rate, joined on `UNITID` from the IPEDS files that the collection README names.

A public school joins its district on `leaid`. Every point collection here gains `county_geoid` from a spatial join to TIGER/Line county polygons. A county-level comparison then needs no extra crosswalk.

## Collections

`tools/lib/stac.py` in the
[source repository](https://github.com/portolan-mirrors/us-federal-data)
generates this table from each collection's data and `collection.json`.

<!-- generated:collections-table:start -->
| Collection | Geometry | Rows | Description | Browser |
|---|---|---:|---|---|
| [`ipeds_institutions`](ipeds_institutions/README.md) | point | 6,072 | Postsecondary institutions in the IPEDS directory file, as points with sector, 12-month enrollment, completions and a graduation rate. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/education/ipeds_institutions/collection.json) |
| [`private_schools`](private_schools/README.md) | point | 22,510 | Private schools in the NCES Private School Universe Survey public-use file, as points with affiliation, typology, level, grade range and enrollment. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/education/private_schools/collection.json) |
| [`public_schools`](public_schools/README.md) | point | 101,110 | Public elementary and secondary schools in the current NCES Common Core of Data collection, as points with grade span, level, locale and enrollment. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/education/public_schools/collection.json) |
| [`school_districts`](school_districts/README.md) | multipolygon, polygon | 13,368 | Public school district boundaries from NCES EDGE, with the Common Core of Data directory, enrollment and staff columns joined on the agency id. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/education/school_districts/collection.json) |
<!-- generated:collections-table:end -->

See this sub-catalog's [AGENTS.md](AGENTS.md) for its agent guide, and
the [catalog AGENTS.md](../AGENTS.md) for catalog-wide conventions.
