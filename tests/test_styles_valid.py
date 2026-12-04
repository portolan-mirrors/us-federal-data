#!/usr/bin/env python3
"""Every `catalog/**/styles/*.json` MapLibre style is internally sane.

Checked on every style JSON, with no data needed (so these run even under
CI_LIGHT):

(a) every `step` expression's stops strictly ascend.
(b) every `interpolate` expression's input stops strictly ascend.
(c) the file parses as JSON, declares `"version": 8`, and carries a
    non-empty `"sources"` object.

Checked only when the collection's own parquet is locally present (needs
the real bytes `.gitignore` keeps out of git, so CI_LIGHT=1 skips these
two, the same split `tests/test_doc_sql.py` uses):

(d) every `match` branch value occurs in the column it matches (measured
    with DuckDB against a local parquet in the collection's own
    directory).
(e) every `step`/`interpolate` expression keyed on a column (`["get",
    "<field>"]`, not `["zoom"]` or `["heatmap-density"]`) has a numeric
    stop range that overlaps that column's measured `[min, max]`.

A `step`/`interpolate` keyed on `["zoom"]` or `["heatmap-density"]` is not
about any column at all, so (d)/(e) do not apply to it; a `match` or
`step`/`interpolate` whose referenced column is not found in any parquet
directly inside the collection's own directory (not `versions/`) is noted,
not failed: this gate cannot prove a column it never located is wrong.

(f) a style pairing a fill layer with a circle layer on the SAME source
    and source-layer (the tippecanoe `--collapse` guard for a sparse small
    polygon: the circle stands in for the fill once it collapses to a
    point) must restrict that circle layer to collapsed features with
    `["==", ["geometry-type"], "Point"]`, alone or ANDed into the circle's
    own filter via `["all", ...]`. Without it, MapLibre draws the circle
    at every vertex of the (uncollapsed) polygon, not just at a collapsed
    feature's single point -- a fringe of dots tracing every border.

(d) itself is a note, not a failure, when a branch value is simply absent
from the current snapshot: `defense/mirta_installations`' own `status.json`
matches on the full published MIRTA operational-status domain (`act`,
`care`, `clsd`, `disp`, `envh`, `semi`, `tba` -- see that collection's
AGENTS.md), and this release's data happens to use only five of the seven.
That is a deliberately future-proof style, not a bug; failing it would
reward narrowing the match to today's data instead. (a), (b), (c) and (e)
stay hard failures: those are claims about the expression's own shape or
about a numeric range, never about which values one particular data pull
happened to include.

Run: python3 tests/test_styles_valid.py
"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from lib.fedcommon import CATALOG  # noqa: E402
from lib.styles import COLLAPSED_POINT_FILTER  # noqa: E402

CI_LIGHT = os.environ.get("CI_LIGHT") == "1"

errors: list[str] = []
notes: list[str] = []
checked = 0


def find_expressions(node, kind: str, found: list) -> None:
    """Every list anywhere in `node` whose first element is `kind`
    ("step", "interpolate" or "match"), walking into both list items and
    dict values."""
    if isinstance(node, list):
        if node and node[0] == kind:
            found.append(node)
        for item in node:
            find_expressions(item, kind, found)
    elif isinstance(node, dict):
        for value in node.values():
            find_expressions(value, kind, found)


def step_stops(expr: list) -> list:
    """["step", input, base, s1, v1, s2, v2, ...] -> [s1, s2, ...]."""
    return expr[3::2]


def interpolate_stops(expr: list) -> list:
    """["interpolate", interp, input, s1, v1, s2, v2, ...] -> [s1, s2, ...]."""
    return expr[3::2]


def match_branch_values(expr: list) -> list:
    """["match", input, v1, o1, v2, o2, ..., fallback] -> [v1, v2, ...]."""
    return expr[2:-1:2]


def get_field(input_expr) -> str | None:
    """The column name of a `["get", "<field>"]` input, or ``None`` for
    any other input (`["zoom"]`, `["heatmap-density"]`, a nested
    expression...)."""
    if (isinstance(input_expr, list) and len(input_expr) == 2
            and input_expr[0] == "get" and isinstance(input_expr[1], str)):
        return input_expr[1]
    return None


def strictly_ascending(values: list) -> bool:
    return all(a < b for a, b in zip(values, values[1:]))


def filter_has_geometry_type_point(filter_) -> bool:
    """True if `filter_` IS `COLLAPSED_POINT_FILTER`, or an ``"all"``
    filter ANDing it in alongside some other condition."""
    if filter_ == COLLAPSED_POINT_FILTER:
        return True
    if isinstance(filter_, list) and filter_[:1] == ["all"]:
        return any(filter_has_geometry_type_point(f) for f in filter_[1:])
    return False


def local_parquet_files(coll_dir: Path) -> list:
    """Every `*.parquet` directly inside `coll_dir` (never `versions/`)."""
    return sorted(
        p for p in coll_dir.glob("*.parquet")
        if "versions" not in p.relative_to(coll_dir).parts
    )


def column_stats(con, parquet_files: list, field: str):
    """`(path, is_numeric, distinct_values, min, max)` for the first
    `parquet_files` entry that carries column `field`, or ``None`` if none
    does."""
    for path in parquet_files:
        cols = con.execute(
            f"DESCRIBE SELECT * FROM read_parquet('{path.as_posix()}') LIMIT 0"
        ).fetchall()
        col_types = {name: ctype for name, ctype, *_ in cols}
        if field not in col_types:
            continue
        is_numeric = not any(
            t in col_types[field].upper() for t in ("VARCHAR", "BOOL", "DATE")
        )
        if is_numeric:
            lo, hi = con.execute(
                f'SELECT min("{field}"), max("{field}") '
                f"FROM read_parquet('{path.as_posix()}')"
            ).fetchone()
            return path, True, None, lo, hi
        values = {
            str(r[0]) for r in con.execute(
                f'SELECT DISTINCT "{field}" FROM read_parquet(\'{path.as_posix()}\') '
                f'WHERE "{field}" IS NOT NULL'
            ).fetchall()
        }
        return path, False, values, None, None
    return None


con = None
if not CI_LIGHT:
    import duckdb
    con = duckdb.connect()

for style_path in sorted(CATALOG.glob("*/*/styles/*.json")):
    rel = style_path.relative_to(CATALOG)
    coll_dir = style_path.parent.parent
    checked += 1

    try:
        doc = json.loads(style_path.read_text())
    except json.JSONDecodeError as exc:
        errors.append(f"{rel}: invalid JSON ({exc})")
        continue

    if doc.get("version") != 8:
        errors.append(f"{rel}: \"version\" is {doc.get('version')!r}, not 8")
    if not doc.get("sources"):
        errors.append(f"{rel}: carries no non-empty \"sources\"")

    for kind, stop_fn in (("step", step_stops), ("interpolate", interpolate_stops)):
        found: list = []
        find_expressions(doc.get("layers", []), kind, found)
        for expr in found:
            stops = stop_fn(expr)
            if not strictly_ascending(stops):
                errors.append(f"{rel}: a {kind!r} expression's stops do not "
                               f"strictly ascend: {stops!r}")

    fill_source_layers = {
        (layer.get("source"), layer.get("source-layer"))
        for layer in doc.get("layers", [])
        if layer.get("type") == "fill"
    }
    for layer in doc.get("layers", []):
        if layer.get("type") != "circle":
            continue
        key = (layer.get("source"), layer.get("source-layer"))
        if key not in fill_source_layers:
            continue
        if not filter_has_geometry_type_point(layer.get("filter")):
            errors.append(
                f"{rel}: circle layer {layer.get('id')!r} pairs with a "
                f"fill layer on source-layer {key[1]!r} but carries no "
                "[\"==\", [\"geometry-type\"], \"Point\"] filter"
            )

    if CI_LIGHT:
        continue

    parquet_files = local_parquet_files(coll_dir)

    matches: list = []
    find_expressions(doc.get("layers", []), "match", matches)
    for expr in matches:
        field = get_field(expr[1]) if len(expr) > 1 else None
        if field is None:
            continue
        stats = column_stats(con, parquet_files, field)
        if stats is None:
            notes.append(f"{rel}: match column {field!r} not found in any "
                          "local parquet; (d) skipped")
            continue
        path, is_numeric, values, _, _ = stats
        branch_values = {str(v) for v in match_branch_values(expr)}
        missing = branch_values - values if values is not None else set()
        if missing:
            # A note, not an error: a match can legitimately cover a
            # published code domain wider than one data snapshot uses
            # (see the module docstring). Still surfaced, so a genuine
            # typo is visible to a reviewer, just not gate-failing.
            notes.append(
                f"{rel}: match branch value(s) {sorted(missing)!r} for "
                f"column {field!r} never occur in {path.name}"
            )

    for kind, stop_fn in (("step", step_stops), ("interpolate", interpolate_stops)):
        found = []
        find_expressions(doc.get("layers", []), kind, found)
        for expr in found:
            field = get_field(expr[1]) if len(expr) > 1 else None
            if field is None:
                continue
            stops = [s for s in stop_fn(expr) if isinstance(s, (int, float))]
            if not stops:
                continue
            stats = column_stats(con, parquet_files, field)
            if stats is None:
                notes.append(f"{rel}: {kind} column {field!r} not found in "
                             "any local parquet; (e) skipped")
                continue
            path, is_numeric, _, lo, hi = stats
            if not is_numeric or lo is None or hi is None:
                continue
            if max(stops) < lo or min(stops) > hi:
                errors.append(
                    f"{rel}: {kind} on {field!r} has stops {stops!r}, "
                    f"which never overlap {path.name}'s measured "
                    f"[{lo}, {hi}]"
                )

if con is not None:
    con.close()

# A style's fill/circle/circle-stroke layers often repeat the same
# match/step/interpolate expression (or the same branch values with
# different output colors), which would otherwise report the identical
# finding once per layer. dict.fromkeys() dedupes while keeping order.
notes = list(dict.fromkeys(notes))
errors = list(dict.fromkeys(errors))

if notes:
    print("\n".join(f"note   {n}" for n in notes))

if errors:
    print("\n".join(f"error  {e}" for e in errors))
    raise SystemExit(1)
suffix = " (CI_LIGHT=1: (d)/(e) skipped, no parquet bytes)" if CI_LIGHT else ""
print(f"OK: {checked} style file(s) valid{suffix}")
