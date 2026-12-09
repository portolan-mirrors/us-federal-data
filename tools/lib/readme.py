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

# Markers for the generated nav line this module writes near the title of
# every catalog, sub-catalog and repository-level README — the
# catalog-navigation contract's "Open in data browser · Source repository ·
# Report a problem · Hosting repository" line. A README with no marker pair
# is left alone by regenerate_nav_lines (nothing to do there yet).
GENERATED_NAV_START = "<!-- generated:nav:start -->"
GENERATED_NAV_END = "<!-- generated:nav:end -->"


def nav_markdown(rel_json_path: str) -> str:
    """The catalog-navigation contract's README link line for the object
    whose own published JSON lives at `rel_json_path` (for example
    ``"catalog.json"``, ``"defense/catalog.json"`` or
    ``"defense/mirta_installations/collection.json"``). Order matches the
    contract: browser, source repository, report a problem, hosting page.
    """
    return (
        f"[Open in data browser]({browser_url(rel_json_path)}) · "
        f"[Source repository]({REPO}) · "
        f"[Report a problem]({REPO}/issues) · "
        f"[Hosting repository]({HOSTING_PAGE})"
    )


def _replace_between_markers(text: str, start: str, end: str, body: str) -> str | None:
    """`text` with the line(s) between `start`/`end` replaced by `body`.
    ``None`` if `text` carries no marker pair."""
    if start not in text or end not in text:
        return None
    before, rest = text.split(start, 1)
    _, after = rest.split(end, 1)
    return f"{before}{start}\n{body}\n{end}{after}"


def regenerate_nav_lines(catalog_root: Path = CATALOG) -> list:
    """Rewrite the generated nav line between
    ``<!-- generated:nav:start/end -->`` markers in ``catalog/README.md``
    and every sub-catalog ``README.md``, from each object's own published
    JSON path (``nav_markdown``).

    A collection's own nav line is written by ``write_readme`` itself
    (inline, not behind markers, since the whole README is regenerated
    from scratch there); this only covers the catalog and sub-catalog
    READMEs, which are hand-authored apart from this one generated line.
    Returns every README.md that carries the marker pair, whether or not
    its content changed, the same convention ``regenerate_catalog_docs``
    uses for its table markers.
    """
    touched = []

    root_readme = catalog_root / "README.md"
    if root_readme.is_file():
        text = root_readme.read_text()
        new_text = _replace_between_markers(
            text, GENERATED_NAV_START, GENERATED_NAV_END, nav_markdown("catalog.json")
        )
        if new_text is not None:
            touched.append(root_readme)
            if new_text != text:
                root_readme.write_text(new_text)

    for sub_catalog_json in sorted(catalog_root.glob("*/catalog.json")):
        sub_dir = sub_catalog_json.parent
        sub_readme = sub_dir / "README.md"
        if not sub_readme.is_file():
            continue
        text = sub_readme.read_text()
        new_text = _replace_between_markers(
            text, GENERATED_NAV_START, GENERATED_NAV_END,
            nav_markdown(f"{sub_dir.name}/catalog.json"),
        )
        if new_text is None:
            continue
        touched.append(sub_readme)
        if new_text != text:
            sub_readme.write_text(new_text)

    return touched


def claim_check(label: str, sql: str) -> str:
    """An HTML-comment claim-check block for a doc's body markdown.

    `label` names the claim in kebab-case; `sql` is a query that returns
    rows only when the claim beside it is false (an inverting query, per
    the git-backed-catalog skill's "Test the documented queries and
    claims"). Put the call right after the claim's sentence in a
    builder's body-markdown string, never in the rendered README/AGENTS
    by hand, so a later ``--docs-only`` rerun keeps the check. Extracted
    and run, in both local and live mode, by ``tests/test_claims.py``.
    """
    return f"<!-- claim-check: {_safe_label(label)}\n{sql.strip()}\n-->"


def _safe_label(label: str) -> str:
    """`label` without a bare SQL keyword.

    The catalog grader reads a check from the first SELECT or WITH word in
    the comment. A label such as ``rows-with-geometry`` starts the query
    at the label. This function replaces those two words.
    """
    label = re.sub(r"\bwith\b", "having", label, flags=re.IGNORECASE)
    return re.sub(r"\bselect\b", "pick", label, flags=re.IGNORECASE)


def crs_claim_check(label: str, urls: list, crs_code: str) -> str:
    """A claim-check that each GeoParquet file in `urls` declares `crs_code`.

    The query reads the ``geo`` key of the Parquet footer. It needs no
    extension, and its result does not depend on the DuckDB version.
    `crs_code` has the form ``EPSG:4269``.
    """
    parts = []
    for url in urls:
        parts.append(
            f"SELECT '{url}' AS file WHERE NOT EXISTS (SELECT 1 FROM "
            f"parquet_kv_metadata('{url}') WHERE decode(key) = 'geo' AND "
            "json_extract_string(decode(value), "
            "'$.columns.geometry.crs.id.authority') || ':' || "
            "json_extract_string(decode(value), "
            f"'$.columns.geometry.crs.id.code') = '{crs_code}')"
        )
    return claim_check(label, " UNION ALL ".join(parts) + ";")


def schema_table(columns: list, families: list | None = None) -> str:
    """A markdown column table (name, type, description) from `table:columns`.

    Reads a collection's own ``table:columns`` list straight out of
    ``collection.json``; never a hand-typed copy, so the generated schema
    table in a README cannot drift from the schema the collection was
    actually built with.

    `families` is the optional ``schema_families`` list of a collection's
    metadata.yaml. Each entry is ``{"suffix", "stem", "description"}``. All
    columns whose name ends with `suffix` become one row, named
    ``<stem><suffix>``, at the place of the first of them. The row gives
    the authored description and the measured count of the columns. Use
    it for a wide table that repeats one column pattern for many ids, so
    the README does not print the same row many times. A table with no
    `families` renders one row for each column, as before.
    """
    families = families or []
    members: dict[str, list] = {f["suffix"]: [] for f in families}
    for c in columns:
        for suffix in members:
            if c["name"].endswith(suffix):
                members[suffix].append(c)
                break
    rows = []
    done: set[str] = set()
    for c in columns:
        family = next(
            (f for f in families if c["name"].endswith(f["suffix"])), None
        )
        if family is None:
            rows.append(f"| `{c['name']}` | {c['type']} | {c.get('description', '')} |")
            continue
        suffix = family["suffix"]
        if suffix in done:
            continue
        done.add(suffix)
        group = members[suffix]
        types = {m["type"] for m in group}
        if len(types) != 1:
            raise ValueError(
                f"schema family {suffix!r} mixes column types: {sorted(types)}"
            )
        rows.append(
            f"| `<{family['stem']}>{suffix}` | {types.pop()} | "
            f"{family['description'].strip()} {len(group)} columns. |"
        )
    table = "| Column | Type | Description |\n|---|---|---|\n" + "\n".join(rows) + "\n"
    if done:
        table += (
            "\nA row with a name in angle brackets stands for one column per "
            "id. `table:columns` lists each column.\n"
        )
    return table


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
        f"{year_end}), lambda y: '{base_url}' || '/year=' || y || "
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
        f"    lambda y: '{base_url}' || '/year=' || y || '/{filename}'\n"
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
        f"- [{s['title']}]({s['href']})"
        for s in [*meta.get("source_assets", []), *meta.get("source_links", [])]
    )

    producers = ", ".join(
        f"[{p['name']}]({p['url']})" for p in meta["providers"]
        if "producer" in p.get("roles", [])
    )

    text = f"""# {coll['title']}

{nav_markdown(f"{cpath}/collection.json")}

{body_markdown.strip()}

## Files

| Asset | File | Size |
|---|---|---|
{chr(10).join(files)}

Row count: {coll['table:row_count']:,} (`table:row_count` in
[collection.json](collection.json)).

## Schema

{schema_table(coll['table:columns'], meta.get('schema_families'))}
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
