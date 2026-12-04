"""GEOID join against US Census TIGER/Line boundaries, pinned to one vintage.

This module is a stub. Phase 2 of the build plan
(``economy/qcew_county`` and ``economy/bea_regional_accounts``) implements
the real join, proves the county/state joined-copy pattern, and freezes
``tools/lib`` once both builders have used it. Until then every function
here raises ``NotImplementedError``, so an early builder fails loudly
instead of silently shipping un-joined geometry.

The vintage every GEOID join must use is pinned in ``tools/sources.yaml``
under the top-level ``tiger_vintage`` key, not in this module, so bumping it
is one deliberate edit that every dependent collection re-gates against
together (see the plan's "TIGER vintage drift" risk).
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
SOURCES = ROOT / "tools" / "sources.yaml"


def tiger_vintage() -> int:
    """The TIGER/Line year every GEOID join must use.

    Reads ``tiger_vintage`` from ``tools/sources.yaml``. A builder that
    wants the pinned year without joining anything yet (for a README
    sentence, say) can call this alone.
    """
    import yaml

    config = yaml.safe_load(SOURCES.read_text())
    return config["tiger_vintage"]


def tiger_base_url() -> str:
    """The base URL of the pinned us-census-tiger catalog, from sources.yaml."""
    import yaml

    config = yaml.safe_load(SOURCES.read_text())
    return config["tiger_base_url"]


def join_geoid(df, geoid_column: str, level: str):
    """Join `df` to TIGER/Line geometry at `level` ('county', 'state', ...).

    Not implemented yet. Reads the pinned vintage from `tiger_vintage()`,
    fetches that level's GeoParquet from `tiger_base_url()`, and joins on
    `geoid_column`, reporting the unmatched-row count the way AGENTS.md
    documentation requires it measured. Lands in Phase 2.
    """
    raise NotImplementedError(
        "tiger_join.join_geoid lands in Phase 2 of the build plan, with "
        "economy/qcew_county and economy/bea_regional_accounts."
    )
