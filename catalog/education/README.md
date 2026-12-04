# Education

Part of the [US Federal Data catalog](../README.md).

Mirrors the National Center for Education Statistics' [Integrated Postsecondary Education Data System (IPEDS)](https://nces.ed.gov/ipeds/use-the-data), the federal government's core collection of data on colleges, universities, and technical and vocational institutions that participate in federal student aid programs. The one collection here, `ipeds_institutions`, carries each institution's location, sector, Carnegie classification and size, joined from IPEDS's own directory, 12-month enrollment, completions and graduation-rate files.

## Collections

Geometry and row count are measured from each built collection's own
published data and `collection.json`, never hand-typed, via
`lib.stac.catalog_table_row`:

| Collection | Geometry | Rows | Description |
|---|---|---:|---|
<!-- generated:collections-table:start -->
| [`ipeds_institutions`](ipeds_institutions/README.md) | point | 6,072 | Every US college, university and trade school that takes federal student aid, located and sized from IPEDS's own directory, enrollment, completions and graduation-rate files. |
<!-- generated:collections-table:end -->

See [`ipeds_institutions`](ipeds_institutions/README.md) for this
collection's full schema, map styles and related tables.
