"""Shared library for the us-federal-data builders.

Every dataset builder under ``tools/build_<source>.py`` imports from this
package rather than from each other, so the facts that must agree across the
catalog (paths, host provider, schema version, tiling defaults, suppression
handling) have one home. Edit them here, never in a generated
``collection.json`` or ``README.md``.

No dataset builder exists yet. The build plan freezes this package's shape
after Phase 2 (``economy/qcew_county``, ``economy/bea_regional_accounts``),
once a GEOID-table builder and an own-geometry builder have both used it.
"""
