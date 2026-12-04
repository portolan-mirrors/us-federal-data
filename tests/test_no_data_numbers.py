#!/usr/bin/env python3
"""No hand-typed measured number in a collection's authored metadata.yaml.

``.portolan/metadata.yaml`` is the one human-authored source per
collection (``tools/lib/metadata.py``); everything measured from the data
— row counts, percentages, extents — belongs in ``collection.json``,
``README.md`` and ``AGENTS.md``, generated or computed at build time, never
typed by hand into the one file nothing re-renders. A hand-typed count
drifts the moment the data changes underneath it and nothing catches it,
which is exactly the "keep the documentation honest" failure mode
portolan-spec's documentation.md best practice warns about.

Two patterns catch almost every real offender with few false positives:

- A comma-grouped number (``40,194``). Thousands separators show up in
  measured counts and nowhere else in this catalog's authored prose: no
  code, year, OMB number, or URL is ever written with one.
- A percentage (``12.4%``). Always derived from the data; never an
  authored fact about a source.

This does not scan README.md or AGENTS.md, which are expected to carry
measured numbers (the build plan requires it — "numbers build trust" per
documentation.md); it scans only the one file where a number should never
have been typed in the first place.

No network, no data bytes.

Run: python3 tests/test_no_data_numbers.py
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from publish import load_config  # noqa: E402

config = load_config()
BASE = ROOT / config["publish_dir"]

COMMA_NUMBER = re.compile(r"\d{1,3}(?:,\d{3})+")
PERCENTAGE = re.compile(r"\d+(?:\.\d+)?%")

errors: list[str] = []
checked = 0

for path in sorted(BASE.glob("*/*/.portolan/metadata.yaml")):
    checked += 1
    rel = path.relative_to(ROOT)
    text = path.read_text()
    for lineno, line in enumerate(text.splitlines(), start=1):
        if line.lstrip().startswith("#"):
            continue
        for pattern, kind in ((COMMA_NUMBER, "comma-grouped number"),
                               (PERCENTAGE, "percentage")):
            match = pattern.search(line)
            if match:
                errors.append(
                    f"{rel}:{lineno}: looks like a hand-typed measured "
                    f"{kind} ({match.group()!r}); move it to "
                    "collection.json/README.md/AGENTS.md, generated at "
                    "build time"
                )

if errors:
    print("\n".join(f"error  {e}" for e in errors))
    raise SystemExit(1)
print(f"OK: {checked} metadata.yaml file(s) carry no hand-typed measured number")
