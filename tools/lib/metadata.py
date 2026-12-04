"""Load ``.portolan/metadata.yaml``, the one authored source per collection.

Every per-collection fact that a human writes once — producer, license,
attribution, citation, the source page, the links to a data dictionary or a
methodology page — lives in ``catalog/<sub_catalog>/<id>/.portolan/metadata.yaml``.
``lib.stac.write_collection`` reads it to fill in ``collection.json``, and
``lib.readme.write_readme`` reads the generated ``collection.json`` plus this
file to render ``README.md``. Neither file is ever hand-edited; the metadata
is.

Required keys (see ``docs/METADATA_SCHEMA`` once a real collection documents
one): ``source_name``, ``source_page``, ``license``, ``license_title``,
``license_url``, ``attribution``, ``providers``. Optional: ``license_note``,
``citation``, ``source_assets``, ``links``, ``changes_note``, ``release``,
``tagline`` (one authored sentence for a catalog-level collections table;
see ``lib.stac.catalog_table_row``), ``suggested_uses`` (a list of
attributed, linked real uses; see ``lib.metadata.render_suggested_uses``).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .fedcommon import CATALOG

REQUIRED_KEYS = (
    "source_name", "source_page", "license", "license_title",
    "license_url", "attribution", "providers",
)


def metadata_path(sub_catalog: str, collection_id: str) -> Path:
    return CATALOG / sub_catalog / collection_id / ".portolan" / "metadata.yaml"


def load_metadata(sub_catalog: str, collection_id: str) -> dict[str, Any]:
    """Read and validate a collection's ``.portolan/metadata.yaml``.

    Raises ``FileNotFoundError`` if the collection has not authored one yet,
    and ``ValueError`` if it is missing a required key. A collection with no
    metadata.yaml has nothing for ``write_collection`` to render, so failing
    loudly here beats a `collection.json` with an invented license.
    """
    import yaml

    path = metadata_path(sub_catalog, collection_id)
    if not path.is_file():
        raise FileNotFoundError(
            f"no metadata.yaml for {sub_catalog}/{collection_id}: {path}"
        )
    meta = yaml.safe_load(path.read_text()) or {}
    missing = [key for key in REQUIRED_KEYS if key not in meta]
    if missing:
        raise ValueError(
            f"{path} is missing required key(s): {', '.join(missing)}"
        )
    return meta


def render_description(meta: dict[str, Any], body: str) -> str:
    """The STAC ``description`` field for a collection: `body` plus a citation line.

    `body` is the builder-authored summary (what the collection covers, the
    area and time range); this appends one sentence naming the source and
    license, so the description never drifts from what metadata.yaml states
    once someone edits the license there.
    """
    return (
        f"{body.strip()} Source: {meta['source_name']} "
        f"({meta['source_page']}). License: {meta['license_title']}."
    )


def render_suggested_uses(meta: dict[str, Any]) -> str:
    """Markdown bullets from authored ``suggested_uses``, or "" if none.

    ``suggested_uses`` is a list of one-sentence, attributed, linked real
    uses (documentation.md: "attributed real uses beat abstract claims").
    Each entry is already-written markdown, authored once in
    ``.portolan/metadata.yaml`` and rendered here, never typed twice.
    """
    uses = meta.get("suggested_uses") or []
    return "\n".join(f"- {use.strip()}" for use in uses)
