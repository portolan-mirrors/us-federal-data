#!/usr/bin/env python3
"""Pre-publish quote-fidelity check (opt-in, network-dependent, not a gate).

Walks every `catalog/**/.portolan/metadata.yaml`, and for each entry in
`suggested_uses`, `license_note` and `changes_note` extracts every
double-quoted span of 5 words or more -- this catalog's convention for an
attributed quote from a source, as opposed to a paraphrase. For each span,
fetches the entry's own cited URL (a markdown link inside that same entry,
or `source_page` when the entry carries no link of its own) and reports
whether the span occurs verbatim, after whitespace normalization, in the
fetched page text.

This is deliberately not wired into `tests/run_all.py`: it makes a live
HTTP request per cited URL, so it is slow, flaky against a site that rate-
limits or blocks automated clients, and not something CI should fail a
pull request over. Run it by hand before a publish:

    python3 tools/check_quotes.py

A page that refuses an automated client (HTTP 403, a timeout, a DNS
failure) is reported as SKIP, not a failure -- this script cannot tell
"the quote is wrong" apart from "the page would not load" for a site that
blocks it. A FAIL means the span was not found verbatim in a page that did
load; read the FAIL line yourself before concluding the quote is wrong,
because this script has no notion of which quotes are attributed to that
exact URL versus to something else entirely (this catalog's own GitHub
issues, for one -- see `defense/mirta_ranges`' own suggested_uses, which
says in so many words that one of its quotes is "not a quote from HIFLD").
"""
from __future__ import annotations

import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

import yaml
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ROOT / "catalog"

USER_AGENT = (
    "portolan-mirrors-us-federal-data "
    "(+https://github.com/portolan-mirrors/us-federal-data)"
)

FIELDS = ("suggested_uses", "license_note", "changes_note")
MIN_WORDS = 5

QUOTE_RE = re.compile(r'"([^"]+)"')
LINK_RE = re.compile(r"\[[^\]]*\]\((https?://[^)]+)\)")


_CURLY_TO_STRAIGHT = str.maketrans({
    "‘": "'", "’": "'", "“": '"', "”": '"',
})


def normalize(text: str) -> str:
    """Collapse all whitespace runs to one space, trim the ends, and fold
    curly quotes/apostrophes to their straight equivalents -- an HTML
    page and a hand-typed `metadata.yaml` routinely disagree on which one
    they use for the exact same character, and that disagreement is a
    typesetting choice, not a wording difference this check should flag.
    """
    return re.sub(r"\s+", " ", text).strip().translate(_CURLY_TO_STRAIGHT)


def quoted_spans(text: str) -> list[str]:
    """Every double-quoted span in `text` with at least `MIN_WORDS` words."""
    return [m for m in QUOTE_RE.findall(text) if len(m.split()) >= MIN_WORDS]


def entry_links(text: str) -> list[str]:
    """Every markdown link target in `text`, in the order they appear."""
    return LINK_RE.findall(text)


_page_cache: dict[str, tuple[str | None, str | None]] = {}


def fetch_text(url: str) -> tuple[str | None, str | None]:
    """`(normalized_page_text, None)` on success, or `(None, reason)` if
    `url` could not be fetched. Cached per URL: a source page cited by
    several quotes across one or more collections is fetched once."""
    if url in _page_cache:
        return _page_cache[url]
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:  # noqa: S310
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        result = (None, f"HTTP {exc.code}")
    except Exception as exc:  # noqa: BLE001 - any network failure is a SKIP
        result = (None, f"{type(exc).__name__}: {exc}")
    else:
        text = normalize(BeautifulSoup(raw, "html.parser").get_text(" "))
        result = (text, None)
    _page_cache[url] = result
    return result


def check_entry(
    rel_path: str, field: str, entry_text: str, source_page: str,
) -> list[tuple]:
    """`(status, rel_path, field, span, detail)` for every quoted span in
    `entry_text`. `status` is "PASS", "FAIL" or "SKIP"."""
    spans = quoted_spans(entry_text)
    if not spans:
        return []
    urls = entry_links(entry_text) or ([source_page] if source_page else [])
    results = []
    for span in spans:
        norm_span = normalize(span)
        # American usage tucks a trailing comma or period inside the
        # closing quotation mark even when the source's own sentence
        # ended differently (or did not end there at all), so a span
        # ending in one is checked both as written and with that one
        # trailing mark dropped -- never more than one, so a quote that
        # itself legitimately ends mid-list is not silently truncated.
        candidates = [norm_span]
        if norm_span[-1:] in ",.":
            candidates.append(norm_span[:-1].rstrip())
        # Embedding a quote mid-sentence ("...states \"the report
        # finds...\"") conventionally lowercases a source's own
        # capitalized first word; try the opposite case on that one
        # letter too, on every trailing variant already built, rather
        # than case-folding the whole span (which could paper over a
        # real wording change deeper in the quote).
        candidates += [
            c[:1].swapcase() + c[1:] for c in candidates if c
        ]
        skip_reasons = []
        found_in = None
        for url in urls:
            text, reason = fetch_text(url)
            if reason is not None:
                skip_reasons.append(f"{url} ({reason})")
                continue
            if any(candidate in text for candidate in candidates):
                found_in = url
                break
        if found_in:
            results.append(("PASS", rel_path, field, norm_span, found_in))
        elif skip_reasons and len(skip_reasons) == len(urls):
            results.append(("SKIP", rel_path, field, norm_span, "; ".join(skip_reasons)))
        else:
            results.append(("FAIL", rel_path, field, norm_span, ", ".join(urls) or "(no URL)"))
    return results


def main() -> int:
    all_results: list[tuple] = []
    for meta_path in sorted(CATALOG.glob("*/*/.portolan/metadata.yaml")):
        meta = yaml.safe_load(meta_path.read_text()) or {}
        source_page = meta.get("source_page", "")
        rel = str(meta_path.relative_to(ROOT))
        for field in FIELDS:
            value = meta.get(field)
            entries = value if field == "suggested_uses" else ([value] if value else [])
            for entry in entries or []:
                all_results.extend(check_entry(rel, field, entry, source_page))

    for status, rel, field, span, detail in all_results:
        shown = span if len(span) <= 90 else span[:87] + "..."
        print(f"{status:4}  {rel} [{field}]")
        print(f"      \"{shown}\"")
        print(f"      {detail}")

    passed = sum(1 for r in all_results if r[0] == "PASS")
    skipped = sum(1 for r in all_results if r[0] == "SKIP")
    failed = sum(1 for r in all_results if r[0] == "FAIL")
    print()
    print(f"{len(all_results)} quoted span(s): {passed} PASS, {skipped} SKIP "
          f"(page unreachable), {failed} FAIL (not found verbatim)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
