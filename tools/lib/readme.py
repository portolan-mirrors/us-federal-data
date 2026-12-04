"""Render a collection's README.md from its collection.json and metadata.yaml.

Ports aircommon.py's ``write_readme``: the builder supplies the body
paragraph, and this module wraps it with a generated navigation line, a
files table, a styles table and a source/license footer, all read from the
files that are themselves generated or authored, never typed twice.
"""
from __future__ import annotations

import re
from pathlib import Path

from .fedcommon import CATALOG, HOSTING_PAGE, PUBLIC_BASE, REPO
from .metadata import load_metadata
from .stac import browser_url, coll_path


def nav_markdown(cpath: str) -> str:
    rel = f"{cpath}/collection.json"
    return (
        f"[Open in data browser]({browser_url(rel)}) · "
        f"[View on Source Cooperative]({HOSTING_PAGE}) · "
        f"[Source repository]({REPO}) · "
        f"[Report a problem]({REPO}/issues)"
    )


def schema_table(columns: list) -> str:
    """A markdown column table (name, type, description) from `table:columns`.

    Reads a collection's own ``table:columns`` list straight out of
    ``collection.json``; never a hand-typed copy, so the generated schema
    table in a README cannot drift from the schema the collection was
    actually built with.
    """
    rows = "\n".join(
        f"| `{c['name']}` | {c['type']} | {c.get('description', '')} |"
        for c in columns
    )
    return f"| Column | Type | Description |\n|---|---|---|\n{rows}\n"


def partition_list_expr(base_url: str, year_start: int, year_end: int, filename: str) -> str:
    """The ``read_parquet(list_transform(generate_series(...), ...), hive_partitioning = true)``
    expression that reads every Hive ``year=YYYY`` partition of a
    partitioned collection in one DuckDB query, over plain HTTPS.

    Plain HTTPS offers no directory listing, so DuckDB cannot expand a
    ``year=*`` glob in a URL — the literal ``*`` is a 404, not a
    wildcard. Every partitioned collection in this catalog builds the
    list of partition URLs explicitly instead, with ``generate_series``
    plus ``list_transform``, and reads ``year`` back out of each path
    with ``hive_partitioning = true``. A later partitioned collection's
    docs call this helper (or ``partition_glob_query`` below) rather than
    hand-typing this idiom again, so the one working form is the only
    form that ever ships (see ``catalog/AGENTS.md``'s HTTPS-cannot-glob
    rule).

    Returns one ``FROM``-clause expression, usable standalone or inlined
    into a larger query; see ``partition_glob_query`` for a complete,
    ready-to-paste ``SELECT``.
    """
    return (
        f"read_parquet(list_transform(generate_series({year_start}, "
        f"{year_end}), y -> '{base_url}' || '/year=' || y || "
        f"'/{filename}'), hive_partitioning = true)"
    )


def partition_glob_query(
    base_url: str, year_start: int, year_end: int, filename: str,
    *, select: str = "year, count(*) AS rows", group_by: str = "year ORDER BY year",
) -> str:
    """A complete, pretty-printed SQL ``SELECT`` over every Hive ``year=``
    partition, for a README "read every year at once" recipe.

    Built from ``partition_list_expr``, so the one-liner a collection's
    AGENTS.md inlines into a larger query and the multi-line form its
    README shows as a standalone recipe are never two different idioms
    for the same thing.
    """
    return (
        f"SELECT {select}\n"
        "FROM read_parquet(\n"
        "  list_transform(\n"
        f"    generate_series({year_start}, {year_end}),\n"
        f"    y -> '{base_url}' || '/year=' || y || '/{filename}'\n"
        "  ),\n"
        "  hive_partitioning = true\n"
        ")\n"
        f"GROUP BY {group_by};"
    )


def _size(num_bytes: int) -> str:
    """A human size: KB under 0.1 MB (otherwise ``0.0 MB`` for a small
    crosswalk-sized file), MB above it."""
    if num_bytes < 100_000:
        return f"{num_bytes / 1e3:.1f} KB"
    return f"{num_bytes / 1e6:.1f} MB"


def write_readme(sub_catalog: str, collection_id: str, body_markdown: str) -> None:
    """Write ``catalog/<sub_catalog>/<id>/README.md``.

    Reads the already-written ``collection.json`` for the files and styles
    tables, and ``.portolan/metadata.yaml`` for the source/license footer.
    Never edit the output by hand; edit the builder's `body_markdown` or the
    metadata instead.
    """
    import json

    cpath = coll_path(sub_catalog, collection_id)
    coll_dir = CATALOG / cpath
    coll = json.loads((coll_dir / "collection.json").read_text())
    meta = load_metadata(sub_catalog, collection_id)
    assets = coll["assets"]

    files = []
    for key, asset in assets.items():
        if "data" in asset.get("roles", []) or key == "pmtiles":
            if not asset["type"].endswith("parquet"):
                kind = "PMTiles"
            elif "table:primary_geometry" in asset:
                kind = "GeoParquet"
            else:
                kind = "Parquet"
            # The href can hold a subdirectory, as a hive partition does.
            # Keep the whole relative path in the URL, so the link resolves
            # after publish, and show only the basename as the label.
            rel = asset["href"].removeprefix("./")
            name = Path(rel).name
            files.append(
                f"| {kind} | [`{name}`]({PUBLIC_BASE}/{cpath}/{rel}) | "
                f"{_size(asset['file:size'])} |"
            )

    styles = [v for k, v in assets.items() if k.startswith("style-")]
    style_rows = "\n".join(
        f"| {s['title']}{' (default)' if 'default' in s['roles'] else ''} | "
        f"{s['description']} |"
        for s in styles
    )
    style_block = (
        f"\n## Map styles\n\n| Style | What it shows |\n|---|---|\n{style_rows}\n"
        if styles else ""
    )

    sources_rows = "\n".join(
        f"- [{s['title']}]({s['href']})" for s in meta.get("source_assets", [])
    )

    producers = ", ".join(
        f"[{p['name']}]({p['url']})" for p in meta["providers"]
        if "producer" in p.get("roles", [])
    )

    text = f"""# {coll['title']}

{nav_markdown(cpath)}

{body_markdown.strip()}

## Files

| Asset | File | Size |
|---|---|---|
{chr(10).join(files)}

Row count: {coll['table:row_count']:,} (`table:row_count` in
[collection.json](collection.json)).

## Schema

{schema_table(coll['table:columns'])}
Generated from `table:columns` in [collection.json](collection.json); see
the [agent guide](AGENTS.md) for join keys, quirks and tested queries.
{style_block}
## Source and license

Producer: {producers}.
Original source: [{meta['source_name']}]({meta['source_page']}).
{(sources_rows + chr(10)) if sources_rows else ''}
License: [{meta['license_title']}]({meta['license_url']}). {meta.get('license_note', '')}

Attribution: *{meta['attribution']}*

Cite as: *{meta.get('citation') or meta['source_name'] + '.'}*

{meta.get('changes_note', 'Changes from the source: format conversion to GeoParquet 1.1 and PMTiles, snake_case column names, and geometry built from the source coordinates where the source ships none. Columns marked *Derived.* are computed by this catalog; every other value is as published.')}
The producer does not endorse this mirror.
"""
    (coll_dir / "README.md").write_text(re.sub(r"\n{3,}", "\n\n", text))
