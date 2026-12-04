"""Shim so tools/refresh.py finds this source's builder by convention.

tools/sources.yaml keys this source ``openfema`` (sub_catalog hazards,
collection fema_disaster_declarations), and tools/refresh.py's
``load_builder`` always imports ``tools/build_<source_id>.py`` -- it never
takes a filename override. The real builder lives in ``build_fema.py`` (the
name this collection's build task was given); this file exists only so
``python3 tools/refresh.py --phase probe --source openfema`` (and
``build``) actually find it, by re-exporting the same ``probe``/``build``/
``docs`` the refresh pipeline calls.
"""
from build_fema import build, docs, probe

__all__ = ["build", "docs", "probe"]
