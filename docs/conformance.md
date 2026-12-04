# Portolan Conformance

Conformance means passing [rashid](https://github.com/portolan-sdi/rashid),
not claiming to conform, so it runs in CI:

```bash
python3 tests/test_conformance.py
```

That gate fails on any error-severity finding whose rule is not listed below.
The list starts empty and it must never grow without a row here. A known
deviation with an issue number is a debt someone can pay off. A silently
widened allow-list is a false claim about what this catalog conforms to.

## The rashid version floor

The gate needs rashid `>=0.4.0,<0.5.0`. It reads `rashid --version` and fails
outside that range. It also fails when rashid is absent, and prints the install
command. A skip would report a green run for a catalog that no validator read.

The floor is 0.4.0 because this catalog declares Portolan v0.3.0
(`tools/lib/fedcommon.py`'s `PORTOLAN_SCHEMA`), and 0.4.0 is the first rashid
release that bundles the v0.3.0 profile and its rules (PTL-AST-009,
PTL-AST-012 and PTL-PRT-002 among them). An older rashid reports a pass for a
catalog it never checked against them. The same range is in the CI and
publish install steps.

The upper bound stops an unreviewed 0.5 rule set from changing what this gate
means. Raise both bounds together when you move to 0.5, and read the new rules
first.

This file also records workarounds for the other validator CI runs. Those are
not conformance debts, because the catalog is correct and the validator is not.
They live here so nobody has to read CI code to find out why a gate skips
something.

## Accepted deviations

None.

<!--
When you accept one, add a row and a section explaining it, like this:

| Rule | Where | Why accepted | Tracking |
|---|---|---|---|
| PTL-VIZ-001 | all thumbnails | WebP is not yet permitted; the size saving is 4x | portolan-spec#121 |

Then add the rule id to ACCEPTED in tests/test_conformance.py. Both, or
neither.
-->

## Validator workarounds

None currently. `tests/test_stac_valid.py` used to exempt a stac-validator
dialect crash on the Portolan profile schema
(stac-utils/stac-check#159: the library hardcoded the JSON Schema 2020-12
dialect against a schema that declares draft-07). That exemption was
deleted once `energy/eia860m_generators`, this catalog's first real
collection, validated cleanly under stac-check 2.1.0 — upstream had fixed
it. See that file's git history if the crash ever comes back.
