# Education

Part of the [US Federal Data catalog](../README.md).

<!-- generated:nav:start -->
[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/education/catalog.json) · [Source repository](https://github.com/portolan-mirrors/us-federal-data) · [Report a problem](https://github.com/portolan-mirrors/us-federal-data/issues) · [Hosting repository](https://source.coop/portolan-mirrors/us-federal-data)
<!-- generated:nav:end -->

Mirrors the National Center for Education Statistics' [Integrated Postsecondary Education Data System (IPEDS)](https://nces.ed.gov/ipeds/use-the-data), the federal government's core collection of data on colleges, universities, and technical and vocational institutions that participate in federal student aid programs. The one collection here, `ipeds_institutions`, carries each institution's location, sector, Carnegie classification and size, joined from IPEDS's own directory, 12-month enrollment, completions and graduation-rate files.

## Collections

Geometry and row count are measured from each built collection's own
published data and `collection.json`, never hand-typed, via
`lib.stac.catalog_table_row`:

<!-- generated:collections-table:start -->
| Collection | Geometry | Rows | Description | Browser |
|---|---|---:|---|---|
| [`ipeds_institutions`](ipeds_institutions/README.md) | point | 6,072 | Every institution in the IPEDS universe (not only Title IV participants), located and sized from IPEDS's own directory, enrollment, completions and graduation-rate files. | [Open](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/us-federal-data/education/ipeds_institutions/collection.json) |
<!-- generated:collections-table:end -->

See [`ipeds_institutions`](ipeds_institutions/README.md) for this
collection's full schema, map styles and related tables.
