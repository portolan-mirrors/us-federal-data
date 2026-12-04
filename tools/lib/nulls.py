"""Suppression handling: a withheld value becomes NULL, never 0.

Several of this catalog's sources code a withheld cell as a sentinel (BLS
QCEW's disclosure codes) or, worse, leave it as a literal 0 that reads the
same as a real zero measurement. Downstream math — a mean, a sum, a choropleth
break — cannot tell the difference between "zero" and "we don't know", so
this module exists to make that distinction explicit and catch the case
where a source already baked a 0 in.

These functions take and return anything that answers to pandas'
``DataFrame`` API (indexing by column, boolean masks, ``.isin()``); pandas
itself is not imported here, so a builder using a different frame library
can still use this module as long as it implements that surface.
"""
from __future__ import annotations

from typing import Any


def suppress_to_null(
    df: Any,
    columns: list,
    codes: list,
    reason_labels: dict | None = None,
) -> Any:
    """Replace `codes` with NULL in `columns`, and record why.

    For each column in `columns`, mutates `df` in place: any value in
    `codes` becomes NULL (``None``), and a sibling column
    ``<col>_suppressed`` holds the reason, from `reason_labels` when the code
    is a key there, else the code itself as a string. A row that was never
    suppressed gets NULL in the ``_suppressed`` column too, not an empty
    string, so an aggregate can filter on it being non-null. Returns `df`.
    """
    reason_labels = reason_labels or {}
    for column in columns:
        is_suppressed = df[column].isin(codes)
        reason_column = f"{column}_suppressed"
        df[reason_column] = None
        df.loc[is_suppressed, reason_column] = [
            reason_labels.get(code, str(code))
            for code in df.loc[is_suppressed, column]
        ]
        df.loc[is_suppressed, column] = None
    return df


def assert_no_zero_filled(df: Any, columns: list) -> None:
    """Raise if any of `columns` still holds a literal 0.

    Call this after `suppress_to_null`. Some sources fill a withheld cell
    with a literal 0 instead of a code this module can catch. If a 0
    survives in `columns`, the source's suppression coding did not mark it,
    and a mean or sum over the column would quietly undercount. Raising here
    turns that into a build failure instead of a silently wrong number in a
    published collection.
    """
    bad = [column for column in columns if (df[column] == 0).any()]
    if bad:
        raise ValueError(
            f"columns still contain a literal 0 after suppression handling: "
            f"{bad}. Check the source's suppression codes in "
            "tools/sources.yaml and the collection's metadata.yaml."
        )
