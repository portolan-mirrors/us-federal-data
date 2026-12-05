#!/usr/bin/env python3
"""Builder for education/ipeds_institutions.

NCES publishes the Integrated Postsecondary Education Data System (IPEDS)
as one zip of CSV per survey component per collection year. Source:
https://nces.ed.gov/ipeds/datacenter/DataFiles.aspx

Research facts recorded here, each with its source, per the bootstrap
discipline (attested/cited/derived):

- **Attested** (NCES's own survey-component page text, fetched
  2026-12-04): the Institutional Characteristics component "gathers basic
  institutional contact information; student services information;
  tuition/fees and other student charges; control or affiliation; type of
  calendar system; and levels of awards and types of programs offered."
  12-month Enrollment (E12/EFFY) is "the unduplicated headcount of
  students enrolled over a 12-month period," giving "a more complete
  picture of the number of students at non-traditional institutions" than
  a single fall snapshot. Completions (C) "collects data on the number of
  students who complete a postsecondary education program (completers)
  and the number of postsecondary awards earned (completions)," coded by
  the Classification of Instructional Programs (CIP). Graduation Rates
  (GR) tracks "full-time, first-time degree or certificate-seeking
  undergraduate students" entering in a cohort year, measuring the number
  "completing their program within a time period equal to one and a half
  times (150%) the normal period of time."
- **Attested** (each file's own dictionary Introduction sheet): HD2024 is
  "Release 1" of the 2024-25 directory; EFFY2024 and C2024_A are each
  marked "(Provisional release)" for 2023-24; GR2023 is "(Provisional
  release)" for cohort years 2017 (4-year) / 2020 (2-year). This
  collection instead uses EFFY2023, C2023_A and GR2022, each one
  collection-year older and each marked "(Final/revised release)" in its
  own dictionary, following IPEDS's own data-quality note (wording
  differs slightly per file; this sentence is verbatim in all three):
  "Final release data include revisions to the provisional release data
  that have been made by institutions during the subsequent data
  collection year." HD carries no
  provisional/final split (it is revised in place through the collection
  year, "Release 1" through "Release 4" seen across years), so this
  collection uses the newest HD (HD2024) for the institution directory
  itself, deliberately one-to-two collection years ahead of the
  survey-component figures joined onto it. This vintage mismatch is
  attested policy, not an oversight; see README.md and AGENTS.md.
- **Derived** (measured against C2023_A_RV, institution 100654 and
  others): a completions row with `CIPCODE = 99` at a given `AWLEVEL` and
  `MAJORNUM` equals the sum of every other `CIPCODE` row at that same
  `AWLEVEL`/`MAJORNUM` — NCES's own all-fields-of-study total row, not a
  separate category. This builder reads only `CIPCODE = 99, MAJORNUM = 1`
  rows for the headline `completions_*` columns, never summing the
  individual-CIP rows itself.
- **Derived** (measured against GR2022_rv): a 4-year institution reports
  its overall cohort under `GRTYPE` 1/2/3/4 (revised/adjusted/completers-
  within-150%/transfer-out); a 2-year-or-less institution reports the
  equivalent under `GRTYPE` 27/29/30/33. This builder picks whichever
  branch is present per institution (an institution never reports both)
  to compute one `grad_rate_150pct`, rather than shipping eight raw
  `GRTYPE` columns.
- **Derived** (measured: every zip for EFFY2023, EFFY2018, GR2022 and
  C2023_A contains two CSVs, a plain one and an `_rv`/`_RV` one with a few
  dozen added or changed rows). This builder reads the `_rv`/`_RV` file,
  the one each dictionary's own text describes as carrying "revisions...
  made by institutions during the subsequent data collection year."
- **Derived** (measured against HD2024.csv and the EFFY2024/EFFY2018
  dictionaries): `EFFYALEV` (the full/part-time, first-time/continuing
  breakdown) is absent from the 2017-18 file (EFFY2018 carries only
  `EFFYLEV`/`LSTUDY`); this builder's 5-year enrollment-change figure
  therefore joins 2022-23's `EFFYALEV = 1` row to 2017-18's
  `EFFYLEV = 1, LSTUDY = 999` row — the one "all students total" row
  every vintage of this file carries, under whichever column exists.
- **Derived** (measured against the HD2024 dictionary's Frequencies
  sheet): its header row is `VarName`/`CodeValue`/`ValueLabel`
  (mixed-case), while GR2022's own Frequencies sheet header is
  `varname`/`codevalue`/`valuelabel` (all lowercase) — the same four
  files otherwise share one dictionary format. `decode_dictionary` below
  lowercases every header before matching, so one function reads both.
- **Derived** (measured via `tools/lib/tiger_join.py`'s `spatial_join`,
  added to this catalog's shared library after this collection's data
  work began): `county_geoid`, a point-in-polygon join against Census
  TIGER county polygons, disagrees with HD's own `COUNTYCD` for a
  measured share of institutions (see collection.json's
  `ipeds:county_fips_vs_geoid` and this collection's own AGENTS.md for
  the exact count). This builder wires in the shared helper rather than
  implementing its own spatial join, per the build plan.
- **Cited** (17 U.S.C. 105, via law.cornell.edu, fetched 2026-12-04):
  "Copyright protection under this title is not available for any work of
  the United States Government." See metadata.yaml's `license_note` for
  why this collection cites the statute directly rather than an
  NCES-specific reuse page.

Probe type in tools/sources.yaml is "manual"; this builder's probe()
checks whether a newer HD directory year than the one recorded in
collection.json has appeared on the IPEDS data center.
"""
from __future__ import annotations

import json
import zipfile
from pathlib import Path
from urllib.request import Request, urlopen

import pandas as pd

from lib import metadata as meta_lib
from lib import readme as readme_lib
from lib import stac as stac_lib
from lib import styles as styles_lib
from lib import thumbnails as thumb_lib
from lib import tiles as tiles_lib
from lib.fedcommon import STAGING, log, now_iso

SUB_CATALOG = "education"
COLLECTION_ID = "ipeds_institutions"
DATACENTER_URL = "https://nces.ed.gov/ipeds/use-the-data"
USER_AGENT = (
    "portolan-mirrors-us-federal-data "
    "(+https://github.com/portolan-mirrors/us-federal-data)"
)

STAGE = STAGING / "ipeds"
COLL_DIR = stac_lib.CATALOG / SUB_CATALOG / COLLECTION_ID

# Vintages. See the module docstring's provisional-vs-final note: HD uses
# the newest directory year; EFFY/GR/C each use the newest year NCES's own
# dictionary marks "Final/revised release" rather than the newer
# "Provisional release" year.
HD_YEAR = 2024
EFFY_YEAR = 2023
EFFY_PRIOR_YEAR = 2018  # five-year-earlier comparison vintage, also final
GR_YEAR = 2022
C_YEAR = 2023  # completions award-level file, suffix "_A"

# GR's own cohort-entry years for the GR_YEAR release (from its
# dictionary's Introduction sheet, quoted in the module docstring).
GR_ENTRY_YEAR_4YR = 2016
GR_ENTRY_YEAR_2YR = 2019

# Completions AWLEVEL buckets (Form/AWLEVEL code list, from the C
# dictionary's Description sheet).
AWLEVEL_CERT = {1, 2, 4, 6, 8, 20, 21}
AWLEVEL_DOCTOR = {17, 18, 19}


def _fetch(url: str) -> bytes:
    req = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(req, timeout=180) as resp:  # noqa: S310 - fixed https NCES URL
        return resp.read()


def _zip_url(name: str) -> str:
    return f"https://nces.ed.gov/ipeds/datacenter/data/{name}.zip"


def download(url: str, dest: Path) -> Path:
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    part.write_bytes(_fetch(url))
    part.rename(dest)
    return dest


def _extract(zip_name: str) -> Path:
    """Download and unzip ``zip_name`` under staging, once; return its dir."""
    extract_dir = STAGE / zip_name
    marker = extract_dir / ".extracted"
    if marker.is_file():
        return extract_dir
    zip_path = download(_zip_url(zip_name), STAGE / f"{zip_name}.zip")
    extract_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(extract_dir)
    marker.write_text("")
    return extract_dir


def extracted_csv(zip_name: str) -> Path:
    """The data CSV from ``zip_name``'s zip, preferring an ``_rv``/``_RV``
    revised file over the plain one when both exist (see module
    docstring)."""
    extract_dir = _extract(zip_name)
    csvs = sorted(extract_dir.glob("*.csv"))
    if not csvs:
        raise SystemExit(f"no CSV found in {zip_name}.zip")
    revised = [p for p in csvs if "_rv" in p.name.lower().replace(".csv", "")]
    return revised[0] if revised else csvs[0]


def extracted_dict_xlsx(zip_name: str) -> Path:
    extract_dir = _extract(zip_name)
    xlsxs = sorted(extract_dir.glob("*.xlsx"))
    if not xlsxs:
        raise SystemExit(f"no dictionary xlsx found in {zip_name}.zip")
    return xlsxs[0]


# --- Dictionary decoding --------------------------------------------------
def decode_dictionary(xlsx_path: Path) -> dict[str, dict[str, str]]:
    """``{VARNAME: {code: label}}`` from an IPEDS dictionary's own
    Frequencies sheet, never hand-transcribed.

    Header names vary in case across dictionaries (see module docstring);
    this matches case-insensitively.
    """
    import openpyxl

    wb = openpyxl.load_workbook(xlsx_path, read_only=True, data_only=True)
    ws = wb["Frequencies"]
    rows = ws.iter_rows(values_only=True)
    header = [str(h).strip().lower() if h is not None else "" for h in next(rows)]
    idx = {h: i for i, h in enumerate(header)}
    vn, cv, vl = idx["varname"], idx["codevalue"], idx["valuelabel"]
    table: dict[str, dict[str, str]] = {}
    for row in rows:
        if row[vn] is None:
            continue
        varname = str(row[vn]).strip().upper()
        code = str(row[cv]).strip() if row[cv] is not None else ""
        label = str(row[vl]).strip() if row[vl] is not None else ""
        table.setdefault(varname, {})[code] = label
    return table


def _decode(series: pd.Series, table: dict[str, str]) -> pd.Series:
    return series.map(lambda v: table.get(str(v).strip()) if pd.notna(v) else None)


# --- HD directory ----------------------------------------------------------
def load_hd() -> pd.DataFrame:
    csv_path = extracted_csv(f"HD{HD_YEAR}")
    dict_path = extracted_dict_xlsx(f"HD{HD_YEAR}_Dict")
    codes = decode_dictionary(dict_path)
    df = pd.read_csv(csv_path, dtype=str, encoding="utf-8-sig")

    out = pd.DataFrame()
    out["unitid"] = pd.to_numeric(df["UNITID"]).astype("int64")
    out["institution_name"] = df["INSTNM"].str.strip()
    out["alias"] = df["IALIAS"].str.strip().replace({"": None})
    out["address"] = df["ADDR"].str.strip()
    out["city"] = df["CITY"].str.strip()
    out["state"] = df["STABBR"].str.strip()
    out["zip"] = df["ZIP"].str.strip()
    out["website"] = df["WEBADDR"].str.strip().replace({"": None})
    out["opeid"] = df["OPEID"].str.strip().replace({"": None})

    # OPEFLAG: HD's own Title IV participation flag. 1/2/3 all mean "has
    # some current Title IV relationship" (full participant, a branch
    # campus of one, or deferment-only limited participation); 5/6 mean
    # "not currently participating" (with or without an OPE ID on file).
    # This collection's universe is every HD{HD_YEAR} institution, not
    # only Title IV participants (see module docstring/AGENTS.md) -- ship
    # this so a reader who does want only Title IV participants can
    # filter instead of assuming every row already is one.
    out["opeflag_code"] = pd.to_numeric(df["OPEFLAG"], errors="coerce").astype("Int64")
    out["opeflag"] = _decode(df["OPEFLAG"].str.strip(), codes.get("OPEFLAG", {}))
    out["title_iv_participant"] = out["opeflag_code"].isin([1, 2, 3]).astype("boolean")
    out.loc[out["opeflag_code"].isna(), "title_iv_participant"] = pd.NA

    out["sector_code"] = pd.to_numeric(df["SECTOR"], errors="coerce").astype("Int64")
    out["sector"] = _decode(df["SECTOR"].str.strip(), codes.get("SECTOR", {}))
    out["control_code"] = pd.to_numeric(df["CONTROL"], errors="coerce").astype("Int64")
    out["control"] = _decode(df["CONTROL"].str.strip(), codes.get("CONTROL", {}))
    out["iclevel_code"] = pd.to_numeric(df["ICLEVEL"], errors="coerce").astype("Int64")
    out["iclevel"] = _decode(df["ICLEVEL"].str.strip(), codes.get("ICLEVEL", {}))
    out["locale_code"] = pd.to_numeric(df["LOCALE"], errors="coerce").astype("Int64")
    out["locale"] = _decode(df["LOCALE"].str.strip(), codes.get("LOCALE", {}))
    out["inst_size_code"] = pd.to_numeric(df["INSTSIZE"], errors="coerce").astype("Int64")
    out["inst_size"] = _decode(df["INSTSIZE"].str.strip(), codes.get("INSTSIZE", {}))

    out["carnegie_basic_2021_code"] = pd.to_numeric(
        df["C21BASIC"], errors="coerce"
    ).astype("Int64")
    out["carnegie_basic_2021"] = _decode(
        df["C21BASIC"].str.strip(), codes.get("C21BASIC", {})
    )
    tier_map = {15: "R1", 16: "R2"}
    out["carnegie_research_tier"] = out["carnegie_basic_2021_code"].apply(
        lambda v: tier_map.get(v) if pd.notna(v) else None
    )

    hbcu = _decode(df["HBCU"].str.strip(), codes.get("HBCU", {}))
    out["hbcu"] = (hbcu == "Yes").astype("boolean")
    out.loc[hbcu.isna(), "hbcu"] = pd.NA
    tribal = _decode(df["TRIBAL"].str.strip(), codes.get("TRIBAL", {}))
    out["tribal_college"] = (tribal == "Yes").astype("boolean")
    out.loc[tribal.isna(), "tribal_college"] = pd.NA
    out["is_active_cycle"] = (df["CYACTIVE"].str.strip() == "1").astype("boolean")

    cbsa_num = pd.to_numeric(df["CBSA"], errors="coerce")
    out["cbsa_geoid"] = cbsa_num.where(cbsa_num > 0).apply(
        lambda v: f"{int(v):05d}" if pd.notna(v) else None
    )
    out["cbsa_type_code"] = pd.to_numeric(df["CBSATYPE"], errors="coerce").astype("Int64")
    out["cbsa_type"] = _decode(df["CBSATYPE"].str.strip(), codes.get("CBSATYPE", {}))

    countycd_num = pd.to_numeric(df["COUNTYCD"], errors="coerce")
    out["county_fips_ipeds"] = countycd_num.where(countycd_num > 0).apply(
        lambda v: f"{int(v):05d}" if pd.notna(v) else None
    )
    out["county_name_ipeds"] = df["COUNTYNM"].str.strip().replace({"": None})

    out["longitude"] = pd.to_numeric(df["LONGITUD"], errors="coerce")
    out["latitude"] = pd.to_numeric(df["LATITUDE"], errors="coerce")
    return out


# --- EFFY 12-month enrollment ----------------------------------------------
def load_effy_current() -> pd.DataFrame:
    """Headline 12-month enrollment pivot for ``EFFY_YEAR`` (all/undergrad/
    grad totals), keyed on ``unitid``."""
    csv_path = extracted_csv(f"EFFY{EFFY_YEAR}")
    df = pd.read_csv(csv_path, dtype=str, encoding="utf-8-sig")
    df["unitid"] = pd.to_numeric(df["UNITID"]).astype("int64")
    df["effyalev"] = pd.to_numeric(df["EFFYALEV"], errors="coerce").astype("Int64")
    value = pd.to_numeric(df["EFYTOTLT"], errors="coerce")
    value = value.where(df["XEYTOTLT"].str.strip() != "H")

    wanted = {1: "enrollment_12mo_total", 2: "enrollment_12mo_undergrad",
              12: "enrollment_12mo_grad"}
    sub = df.assign(value=value)
    sub = sub[sub["effyalev"].isin(wanted)]
    pivot = sub.pivot_table(index="unitid", columns="effyalev", values="value",
                             aggfunc="first")
    pivot.columns = [wanted[int(c)] for c in pivot.columns]
    return pivot.reset_index()


def load_effy_prior() -> pd.DataFrame:
    """The 2017-18 "all students" 12-month total, for the 5-year change
    figure. EFFY_PRIOR_YEAR predates EFFYALEV; see module docstring."""
    csv_path = extracted_csv(f"EFFY{EFFY_PRIOR_YEAR}")
    df = pd.read_csv(csv_path, dtype=str, encoding="utf-8-sig")
    df["unitid"] = pd.to_numeric(df["UNITID"]).astype("int64")
    df["effylev"] = pd.to_numeric(df["EFFYLEV"], errors="coerce").astype("Int64")
    df["lstudy"] = pd.to_numeric(df["LSTUDY"], errors="coerce").astype("Int64")
    mask = (df["effylev"] == 1) & (df["lstudy"] == 999)
    sub = df[mask].copy()
    value = pd.to_numeric(sub["EFYTOTLT"], errors="coerce")
    value = value.where(sub["XEYTOTLT"].str.strip() != "H")
    sub = sub.assign(enrollment_12mo_total_5yr_prior=value)
    sub = sub.drop_duplicates(subset="unitid")
    return sub[["unitid", "enrollment_12mo_total_5yr_prior"]]


# --- GR graduation rates ----------------------------------------------------
def load_gr() -> pd.DataFrame:
    """One ``grad_rate_150pct`` row per institution, picking the 4-year or
    2-year-or-less GRTYPE branch per institution (see module docstring)."""
    csv_path = extracted_csv(f"GR{GR_YEAR}")
    df = pd.read_csv(csv_path, dtype=str, encoding="utf-8-sig")
    df["unitid"] = pd.to_numeric(df["UNITID"]).astype("int64")
    df["grtype"] = pd.to_numeric(df["GRTYPE"], errors="coerce").astype("Int64")
    value = pd.to_numeric(df["GRTOTLT"], errors="coerce")
    value = value.where(df["XGRTOTLT"].str.strip() != "H")
    wanted = {1, 2, 3, 4, 27, 29, 30, 33}
    sub = df.assign(value=value)
    sub = sub[sub["grtype"].isin(wanted)][["unitid", "grtype", "value"]]
    pivot = sub.pivot_table(index="unitid", columns="grtype", values="value",
                             aggfunc="first")
    pivot.columns = [int(c) for c in pivot.columns]

    def compute(row: pd.Series) -> pd.Series:
        adj4, comp4 = row.get(2), row.get(3)
        adj2, comp2 = row.get(29), row.get(30)
        if pd.notna(adj4):
            level, entry_year, adjusted, completers = (
                "4-year", GR_ENTRY_YEAR_4YR, adj4, comp4,
            )
        elif pd.notna(adj2):
            level, entry_year, adjusted, completers = (
                "2-year-or-less", GR_ENTRY_YEAR_2YR, adj2, comp2,
            )
        else:
            return pd.Series({
                "grad_cohort_level": None, "grad_cohort_entry_year": pd.NA,
                "grad_cohort_adjusted": pd.NA,
                "grad_cohort_completers_150pct": pd.NA,
                "grad_rate_150pct": pd.NA,
            })
        rate = (
            round(100.0 * completers / adjusted, 1)
            if pd.notna(adjusted) and pd.notna(completers) and adjusted > 0
            else pd.NA
        )
        return pd.Series({
            "grad_cohort_level": level, "grad_cohort_entry_year": entry_year,
            "grad_cohort_adjusted": adjusted,
            "grad_cohort_completers_150pct": completers,
            "grad_rate_150pct": rate,
        })

    result = pivot.apply(compute, axis=1)
    return result.reset_index()


# --- C completions -----------------------------------------------------------
def load_completions() -> tuple[pd.DataFrame, dict]:
    """(Headline completions-by-award-level pivot, CIPCODE=99 identity
    check). The pivot is built from ``CIPCODE = 99`` (NCES's own
    all-fields total; see module docstring), ``MAJORNUM = 1`` rows of
    ``C{C_YEAR}_A``. The identity check verifies that claim exhaustively
    against every unitid/AWLEVEL group in the file this builder reads,
    not a handful of spot-checked institutions."""
    csv_path = extracted_csv(f"C{C_YEAR}_A")
    df = pd.read_csv(csv_path, dtype=str, encoding="utf-8-sig")
    df["unitid"] = pd.to_numeric(df["UNITID"]).astype("int64")
    cipcode = df["CIPCODE"].str.strip()
    majornum = pd.to_numeric(df["MAJORNUM"], errors="coerce").astype("Int64")
    awlevel = pd.to_numeric(df["AWLEVEL"], errors="coerce").astype("Int64")
    value = pd.to_numeric(df["CTOTALT"], errors="coerce")
    value = value.where(df["XCTOTALT"].str.strip() != "H")

    def bucket(level) -> str | None:
        if pd.isna(level):
            return None
        level = int(level)
        if level == 3:
            return "completions_associate"
        if level == 5:
            return "completions_bachelor"
        if level == 7:
            return "completions_master"
        if level in AWLEVEL_DOCTOR:
            return "completions_doctor"
        if level in AWLEVEL_CERT:
            return "completions_certificate"
        return None

    sub = pd.DataFrame({
        "unitid": df["unitid"], "cipcode": cipcode, "majornum": majornum,
        "awlevel": awlevel, "bucket": awlevel.apply(bucket), "value": value,
    })
    majornum1 = sub[sub["majornum"] == 1]
    total99 = (
        majornum1[majornum1["cipcode"] == "99"]
        .groupby(["unitid", "awlevel"])["value"].sum(min_count=1)
    )
    others = (
        majornum1[majornum1["cipcode"] != "99"]
        .groupby(["unitid", "awlevel"])["value"].sum(min_count=1)
    )
    compared = pd.concat(
        [total99.rename("total99"), others.rename("others")], axis=1,
    ).dropna()
    mismatches = compared[compared["total99"] != compared["others"]]
    cipcode99_check = {
        "groups_checked": int(len(compared)),
        "institutions_checked": int(
            compared.index.get_level_values("unitid").nunique()
        ),
        "mismatches": int(len(mismatches)),
    }

    sub = majornum1[majornum1["cipcode"] == "99"].dropna(subset=["bucket"])
    grouped = sub.groupby(["unitid", "bucket"])["value"].sum(min_count=1).unstack("bucket")
    grouped["completions_total"] = grouped.sum(axis=1, min_count=1)
    return grouped.reset_index(), cipcode99_check


# --- probe -------------------------------------------------------------------
def _hd_year_exists(year: int) -> bool:
    import urllib.error

    req = Request(_zip_url(f"HD{year}"), method="HEAD",
                  headers={"User-Agent": USER_AGENT})
    try:
        with urlopen(req, timeout=60) as resp:  # noqa: S310 - fixed https NCES URL
            return resp.status == 200
    except urllib.error.HTTPError:
        return False


def probe() -> bool:
    """True when a newer HD directory year than the one recorded in
    collection.json has appeared on the IPEDS data center."""
    coll_path = COLL_DIR / "collection.json"
    recorded = None
    if coll_path.is_file():
        recorded = json.loads(coll_path.read_text()).get("ipeds:hd_vintage")
    next_year = (recorded or 0) + 1
    due = recorded is None or _hd_year_exists(max(next_year, HD_YEAR + 1))
    log(COLLECTION_ID, f"recorded HD vintage {recorded}; due={due}")
    return due


# --- build ---------------------------------------------------------------
def _table_columns(n_no_coords: int, n_closed: int, county_diff: dict) -> list:
    descriptions = {
        "unitid": "IPEDS unique institution identifier. Stable key; joins "
            "to every other IPEDS survey component and to the College "
            "Scorecard.",
        "institution_name": "Institution's legal name.",
        "alias": "Alternate name(s), as reported. NULL where none.",
        "address": "Street address.",
        "city": "City.",
        "state": "Two-letter state or territory postal code.",
        "zip": "ZIP code.",
        "website": "Institution's home page, as reported. NULL where none.",
        "opeid": "US Department of Education Title IV OPE ID. Joins to "
            "Federal Student Aid data; distinct from unitid.",
        "opeflag_code": "OPEFLAG numeric code, kept alongside the decoded "
            "opeflag for readers who want the source value.",
        "opeflag": f"Derived. OPEFLAG decoded from HD{HD_YEAR}'s own data "
            "dictionary: whether and how this institution currently "
            "relates to Title IV federal student aid (full participant, "
            "a branch campus of one, deferment-only, or not currently "
            "participating, with or without an OPE ID on file).",
        "title_iv_participant": "Derived. True where opeflag_code is 1, 2 "
            "or 3 (participates in Title IV, is a branch campus of a "
            "participant, or has deferment-only limited participation); "
            "False where it is 5 or 6 (not currently participating). "
            "This collection's universe is every institution in the "
            f"{HD_YEAR}-{str(HD_YEAR + 1)[-2:]} IPEDS universe "
            f"(HD{HD_YEAR}'s own wording), not only Title IV participants "
            "-- filter on this column for participants only.",
        "sector_code": "SECTOR numeric code, kept alongside the decoded "
            "sector for readers who want the source value.",
        "sector": f"Derived. SECTOR decoded from HD{HD_YEAR}'s own data "
            "dictionary: control crossed with level (e.g. 'Public, 4-year "
            "or above').",
        "control_code": "CONTROL numeric code.",
        "control": "Derived. CONTROL decoded: Public, Private "
            "not-for-profit or Private for-profit.",
        "iclevel_code": "ICLEVEL numeric code.",
        "iclevel": "Derived. ICLEVEL decoded: institution's own level "
            "(four-or-more years / at least 2 but less than 4 / less than "
            "2 years).",
        "locale_code": "LOCALE numeric code (NCES urban-centric locale).",
        "locale": "Derived. LOCALE decoded (e.g. 'City: Large', 'Rural: "
            "Remote').",
        "inst_size_code": "INSTSIZE numeric code.",
        "inst_size": "Derived. INSTSIZE decoded, a banded total-enrollment "
            "category HD reports independently of the EFFY enrollment "
            "columns in this table.",
        "carnegie_basic_2021_code": "C21BASIC numeric code (2021 edition "
            "of the Carnegie Basic Classification).",
        "carnegie_basic_2021": "Derived. C21BASIC decoded, verbatim from "
            "HD's own dictionary. See "
            "https://carnegieclassifications.acenet.edu/ for the "
            "classification's full methodology.",
        "carnegie_research_tier": "Derived. 'R1' where "
            "carnegie_basic_2021_code = 15 ('Doctoral Universities: "
            "Highest Research Activity'), 'R2' where it is 16 ('...Higher "
            "Research Activity') — the common shorthand for those two "
            "codes, not an NCES column. NULL for every other institution.",
        "hbcu": "Historically Black College or University, as HD reports "
            "it.",
        "tribal_college": "Tribal college or university, as HD reports "
            "it.",
        "is_active_cycle": "Derived from CYACTIVE. False for an "
            f"institution HD{HD_YEAR} itself marks closed, combined or "
            f"out-of-scope mid-cycle ({n_closed:,} institutions in this "
            "release). A closed institution is dropped entirely from a "
            "later HD release, not kept with this flag set — see "
            "AGENTS.md.",
        "cbsa_geoid": "Core-Based Statistical Area code (5-digit), as HD "
            "reports it. NULL where the institution is outside any CBSA.",
        "cbsa_type_code": "CBSATYPE numeric code.",
        "cbsa_type": "Derived. CBSATYPE decoded: Metropolitan or "
            "Micropolitan.",
        "county_fips_ipeds": "Derived. HD's own COUNTYCD, zero-padded to "
            "a 5-digit county FIPS, as the institution itself reported "
            "it. Compare to county_geoid, which this catalog measures "
            "independently via a spatial join; see that column's own "
            "description and AGENTS.md for what a disagreement usually "
            "means.",
        "county_name_ipeds": "County name, as HD reports it (text, not a "
            "code). Do not string-match it to a Census county table; use "
            "county_geoid instead.",
        "county_geoid": "Derived. 5-digit county GEOID from a "
            "point-in-polygon spatial join against US Census TIGER/Line "
            "county polygons (tools/lib/tiger_join.py's spatial_join), "
            "not from IPEDS's own COUNTYCD. The join key this catalog's "
            "other collections use for a county rollup. Measured against "
            f"county_fips_ipeds: {county_diff['agree']:,} agree, "
            f"{county_diff['disagree']:,} disagree, "
            f"{county_diff['ipeds_only']:,} have only the IPEDS code, "
            f"{county_diff['spatial_only']:,} have only the spatial-join "
            "code. See AGENTS.md for what a disagreement usually means.",
        "state_geoid": "Derived. 2-digit state FIPS, the first two "
            "characters of county_geoid.",
        "enrollment_12mo_total": f"12-month unduplicated headcount, all "
            f"students, {EFFY_YEAR} final/revised release "
            "(EFFYALEV = 1). Counts a student once per institution across "
            "the full year regardless of term, which counts online-only "
            "students the same as on-campus ones — see AGENTS.md's quirk "
            "note.",
        "enrollment_12mo_undergrad": "12-month unduplicated undergraduate "
            "headcount (EFFYALEV = 2), same release.",
        "enrollment_12mo_grad": "12-month unduplicated graduate headcount "
            "(EFFYALEV = 12), same release.",
        "enrollment_12mo_total_5yr_prior": f"12-month unduplicated "
            f"headcount, all students, {EFFY_PRIOR_YEAR} final/revised "
            "release, for the 5-year comparison below. That release "
            "predates EFFYALEV; see AGENTS.md.",
        "enrollment_12mo_change_5yr_pct": "Derived. 100 * "
            "(enrollment_12mo_total - enrollment_12mo_total_5yr_prior) / "
            "enrollment_12mo_total_5yr_prior, rounded to 1 decimal. NULL "
            "where either side is NULL or the prior total is 0.",
        "grad_cohort_level": "Derived. Which GRTYPE branch this "
            "institution's cohort was computed from: '4-year' or "
            "'2-year-or-less'. NULL where the institution reported "
            "neither (no first-time, full-time degree/certificate-seeking "
            "cohort that year).",
        "grad_cohort_entry_year": "Derived. The cohort's entering year: "
            f"{GR_ENTRY_YEAR_4YR} for a 4-year institution, "
            f"{GR_ENTRY_YEAR_2YR} for a 2-year-or-less one, per "
            f"GR{GR_YEAR}'s own dictionary Introduction sheet.",
        "grad_cohort_adjusted": "Adjusted cohort size (revised cohort "
            "minus allowed exclusions): GRTYPE 2 for a 4-year "
            "institution, GRTYPE 29 for a 2-year-or-less one.",
        "grad_cohort_completers_150pct": "Number of the adjusted cohort "
            "who completed any degree or certificate within 150% of "
            "normal time: GRTYPE 3 or GRTYPE 30.",
        "grad_rate_150pct": "Derived. 100 * "
            "grad_cohort_completers_150pct / grad_cohort_adjusted, "
            "rounded to 1 decimal. This is the commonly cited '150% of "
            "normal time' graduation rate (6-year rate for a bachelor's "
            "cohort, 3-year rate for an associate's/certificate cohort). "
            "NULL whenever grad_cohort_completers_150pct is NULL -- no "
            "cohort at all, or a cohort with no completers figure -- "
            "never a computed 0%; see AGENTS.md for the counts.",
        "completions_associate": "Associate's degrees conferred "
            f"{C_YEAR - 1}-{str(C_YEAR)[-2:]} (AWLEVEL 3), all fields of "
            "study (CIPCODE = 99), first major only (MAJORNUM = 1).",
        "completions_bachelor": "Bachelor's degrees conferred, same "
            "scope (AWLEVEL 5).",
        "completions_master": "Master's degrees conferred, same scope "
            "(AWLEVEL 7).",
        "completions_doctor": "Derived. Sum of AWLEVEL 17 (research/"
            "scholarship), 18 (professional practice) and 19 (other) "
            "doctor's degrees conferred, same scope.",
        "completions_certificate": "Derived. Sum of every certificate "
            "AWLEVEL (below and above the baccalaureate: 1, 2, 4, 6, 8, "
            "20, 21), same scope.",
        "completions_total": "Derived. Sum of every award level above "
            "(associate's, bachelor's, master's, doctor's, certificate). "
            "Not NCES's own AWLEVEL 15 total row, which does not appear "
            "at CIPCODE = 99 for every institution in this release; "
            "summed by this builder instead so every institution gets a "
            "total.",
        "geometry": "Derived. Point (WKB, OGC:CRS84) built from HD's own "
            "LONGITUD/LATITUDE columns, which are dropped. Every "
            f"institution in HD{HD_YEAR} carries coordinates "
            f"({n_no_coords} without, measured) so this column is "
            "essentially never NULL in this release.",
        "bbox": "Derived. GeoParquet 1.1 bounding-box covering column "
            "(xmin, ymin, xmax, ymax); for a point it repeats the "
            "coordinates.",
    }
    type_map = {
        "unitid": "int64", "institution_name": "string", "alias": "string",
        "address": "string", "city": "string", "state": "string",
        "zip": "string", "website": "string", "opeid": "string",
        "opeflag_code": "int64", "opeflag": "string",
        "title_iv_participant": "bool",
        # These 7 are cast with pandas' nullable "Int64" in load_hd()
        # (not "Int32"), so they land as BIGINT in the Parquet file;
        # declared int64 here to match, not int32.
        "sector_code": "int64", "sector": "string",
        "control_code": "int64", "control": "string",
        "iclevel_code": "int64", "iclevel": "string",
        "locale_code": "int64", "locale": "string",
        "inst_size_code": "int64", "inst_size": "string",
        "carnegie_basic_2021_code": "int64", "carnegie_basic_2021": "string",
        "carnegie_research_tier": "string",
        "hbcu": "bool", "tribal_college": "bool", "is_active_cycle": "bool",
        "cbsa_geoid": "string", "cbsa_type_code": "int64", "cbsa_type": "string",
        "county_fips_ipeds": "string", "county_name_ipeds": "string",
        "county_geoid": "string", "state_geoid": "string",
        "enrollment_12mo_total": "int32", "enrollment_12mo_undergrad": "int32",
        "enrollment_12mo_grad": "int32",
        "enrollment_12mo_total_5yr_prior": "int32",
        "enrollment_12mo_change_5yr_pct": "float64",
        "grad_cohort_level": "string", "grad_cohort_entry_year": "int32",
        "grad_cohort_adjusted": "int32", "grad_cohort_completers_150pct": "int32",
        "grad_rate_150pct": "float64",
        "completions_associate": "int32", "completions_bachelor": "int32",
        "completions_master": "int32", "completions_doctor": "int32",
        "completions_certificate": "int32", "completions_total": "int32",
    }
    cols = [
        {"name": name, "type": type_map[name], "description": descriptions[name]}
        for name in type_map
    ]
    cols.append({"name": "geometry", "type": "geometry",
                 "description": descriptions["geometry"]})
    cols.append({"name": "bbox", "type": "struct",
                 "description": descriptions["bbox"]})
    return cols


def _style_docs(pmtiles_name: str, stats: dict) -> dict:
    """The >=5 named styles, indigo/violet hue family throughout
    (distinct from every sibling collection's own hue — see the build
    plan). `stats` holds measured quantile breaks for the graduation-rate
    and 5-year-change styles; see build()'s stats computation.
    """
    match, step = styles_lib.match, styles_lib.step
    circle = styles_lib.circle_layer
    source_id = "institutions"
    layer = "institutions"
    portolan_collection = f"{SUB_CATALOG}/{COLLECTION_ID}"
    attribution = "NCES IPEDS (public domain)"

    enroll_radius = [
        "interpolate", ["linear"], ["coalesce", ["get", "enrollment_12mo_total"], 0],
        0, 1.5, 500, 3, 5000, 7, 20000, 12, 60000, 18,
    ]

    control_colors = [
        ("Public", "#312e81"),
        ("Private not-for-profit", "#7c3aed"),
        ("Private for-profit", "#c4b5fd"),
    ]
    sector = styles_lib.style_doc(
        pmtiles_name, "Sector", [
            circle(
                "institutions", source_id, layer,
                color=match("control", control_colors, fallback="#9aa0a6"),
                radius=enroll_radius,
            ),
        ], attribution, source_id=source_id,
        portolan_collection=portolan_collection,
    )

    research = styles_lib.style_doc(
        pmtiles_name, "Research universities (R1/R2)", [
            circle(
                "research-tier", source_id, layer,
                color=match("carnegie_research_tier",
                            [("R1", "#4c1d95"), ("R2", "#a78bfa")],
                            fallback="transparent"),
                radius=enroll_radius,
                filter_=["any", ["==", ["get", "carnegie_research_tier"], "R1"],
                         ["==", ["get", "carnegie_research_tier"], "R2"]],
            ),
        ], attribution, source_id=source_id,
        portolan_collection=portolan_collection,
    )

    enrollment = styles_lib.style_doc(
        pmtiles_name, "12-month enrollment", [
            circle(
                "institutions", source_id, layer,
                color="#4f46e5",
                radius=enroll_radius,
            ),
        ], attribution, source_id=source_id,
        portolan_collection=portolan_collection,
    )

    gr_edges = stats["grad_rate_edges"]
    grad_rate = styles_lib.style_doc(
        pmtiles_name, "Graduation rate (150% of normal time)", [
            circle(
                "no-grad-rate", source_id, layer,
                color="#5b5f66", radius=2,
                filter_=["!", ["has", "grad_rate_150pct"]],
            ),
            circle(
                "grad-rate", source_id, layer,
                color=step("grad_rate_150pct", gr_edges[0][1], gr_edges[1:]),
                radius=enroll_radius,
                filter_=["has", "grad_rate_150pct"],
            ),
        ], attribution, source_id=source_id,
        portolan_collection=portolan_collection,
    )

    change_edges = stats["enrollment_change_edges"]
    change = styles_lib.style_doc(
        pmtiles_name, "5-year enrollment change", [
            circle(
                "no-change-data", source_id, layer,
                color="#5b5f66", radius=2,
                filter_=["!", ["has", "enrollment_12mo_change_5yr_pct"]],
            ),
            circle(
                "change", source_id, layer,
                color=step("enrollment_12mo_change_5yr_pct", change_edges[0][1],
                            change_edges[1:]),
                radius=enroll_radius,
                filter_=["has", "enrollment_12mo_change_5yr_pct"],
            ),
        ], attribution, source_id=source_id,
        portolan_collection=portolan_collection,
    )

    return {
        "sector.json": sector,
        "research-universities.json": research,
        "enrollment.json": enrollment,
        "graduation-rate.json": grad_rate,
        "enrollment-change.json": change,
    }


def _measure_edges(values: pd.Series, colors: list) -> list:
    """Quantile-break `step()` edges over `values`' non-null distribution."""
    clean = values.dropna()
    if clean.empty:
        return [(None, colors[0])]
    n = len(colors)
    breaks = [round(float(clean.quantile((i + 1) / n)), 1) for i in range(n - 1)]
    return [(None, colors[0])] + list(zip(breaks, colors[1:]))


def docs() -> None:
    """Regenerate README.md/AGENTS.md with no network call and no rebuild.

    Run: python3 tools/build_ipeds.py --docs-only
    """
    coll = json.loads((COLL_DIR / "collection.json").read_text())
    data_path = COLL_DIR / f"{COLLECTION_ID}.parquet"

    import duckdb
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    con.execute(f"CREATE VIEW t AS SELECT * FROM read_parquet('{data_path}')")
    stats_rows = _measure_common(con)
    row_count = coll["table:row_count"]
    cipcode99_check = coll["ipeds:cipcode99_check"]
    body = _readme_body(row_count, stats_rows)
    readme_lib.write_readme(SUB_CATALOG, COLLECTION_ID, body)
    _write_agents_md(row_count, stats_rows, con, cipcode99_check)
    con.close()
    log(COLLECTION_ID, "README.md/AGENTS.md regenerated (docs-only; no network, no rebuild)")


def _measure_common(con) -> dict:
    sector_counts = con.execute(
        "SELECT control, count(*) FROM t GROUP BY control ORDER BY 2 DESC"
    ).fetchall()
    tier_counts = con.execute(
        "SELECT carnegie_research_tier, count(*) FROM t "
        "WHERE carnegie_research_tier IS NOT NULL "
        "GROUP BY carnegie_research_tier ORDER BY 1"
    ).fetchall()
    n_total = con.execute("SELECT count(*) FROM t").fetchone()[0]
    n_closed = con.execute(
        "SELECT count(*) FROM t WHERE is_active_cycle = false"
    ).fetchone()[0]
    n_no_coords = con.execute(
        "SELECT count(*) FROM t WHERE geometry IS NULL"
    ).fetchone()[0]
    n_enroll = con.execute(
        "SELECT count(*) FROM t WHERE enrollment_12mo_total IS NOT NULL"
    ).fetchone()[0]
    n_gr = con.execute(
        "SELECT count(*) FROM t WHERE grad_rate_150pct IS NOT NULL"
    ).fetchone()[0]
    # n_gr (above) is institutions with a computed *rate*; n_grad_cohort
    # is the larger set with a reported *cohort* -- some of those have a
    # cohort but no completers figure, which is why n_grad_cohort > n_gr
    # (see AGENTS.md's grad_rate_150pct quirk).
    n_grad_cohort = con.execute(
        "SELECT count(*) FROM t WHERE grad_cohort_adjusted IS NOT NULL"
    ).fetchone()[0]
    n_completions = con.execute(
        "SELECT count(*) FROM t WHERE completions_total IS NOT NULL"
    ).fetchone()[0]
    n_county = con.execute(
        "SELECT count(*) FROM t WHERE county_fips_ipeds IS NOT NULL"
    ).fetchone()[0]
    county_diff = {
        "agree": con.execute(
            "SELECT count(*) FROM t WHERE county_fips_ipeds IS NOT NULL "
            "AND county_geoid IS NOT NULL AND county_fips_ipeds = county_geoid"
        ).fetchone()[0],
        "disagree": con.execute(
            "SELECT count(*) FROM t WHERE county_fips_ipeds IS NOT NULL "
            "AND county_geoid IS NOT NULL AND county_fips_ipeds != county_geoid"
        ).fetchone()[0],
        "ipeds_only": con.execute(
            "SELECT count(*) FROM t WHERE county_fips_ipeds IS NOT NULL "
            "AND county_geoid IS NULL"
        ).fetchone()[0],
        "spatial_only": con.execute(
            "SELECT count(*) FROM t WHERE county_fips_ipeds IS NULL "
            "AND county_geoid IS NOT NULL"
        ).fetchone()[0],
    }
    disagree_examples = con.execute(
        "SELECT institution_name, state, county_name_ipeds, county_fips_ipeds, "
        "county_geoid FROM t WHERE county_fips_ipeds IS NOT NULL "
        "AND county_geoid IS NOT NULL AND county_fips_ipeds != county_geoid "
        "LIMIT 5"
    ).fetchall()
    bbox_row = con.execute(
        "SELECT min(ST_X(geometry)), min(ST_Y(geometry)), "
        "max(ST_X(geometry)), max(ST_Y(geometry)) FROM t "
        "WHERE geometry IS NOT NULL"
    ).fetchone()
    top_enroll = con.execute(
        "SELECT institution_name, state, enrollment_12mo_total FROM t "
        "WHERE enrollment_12mo_total IS NOT NULL "
        "ORDER BY enrollment_12mo_total DESC LIMIT 5"
    ).fetchall()
    top_grad = con.execute(
        "SELECT institution_name, state, grad_rate_150pct FROM t "
        "WHERE grad_rate_150pct IS NOT NULL AND grad_cohort_adjusted >= 100 "
        "ORDER BY grad_rate_150pct DESC LIMIT 5"
    ).fetchall()
    return {
        "sector_counts": sector_counts, "tier_counts": tier_counts,
        "n_total": n_total, "n_closed": n_closed, "n_no_coords": n_no_coords,
        "n_enroll": n_enroll, "n_gr": n_gr, "n_grad_cohort": n_grad_cohort,
        "n_completions": n_completions,
        "n_county": n_county, "county_diff": county_diff,
        "disagree_examples": disagree_examples,
        "bbox": bbox_row, "top_enroll": top_enroll,
        "top_grad": top_grad,
    }


def build() -> None:
    log(COLLECTION_ID, f"building IPEDS institutions: HD{HD_YEAR} directory, "
        f"EFFY{EFFY_YEAR} enrollment, EFFY{EFFY_PRIOR_YEAR} prior enrollment, "
        f"GR{GR_YEAR} graduation rates, C{C_YEAR}_A completions")

    hd = load_hd()
    log(COLLECTION_ID, f"HD{HD_YEAR}: {len(hd)} institutions")
    effy_cur = load_effy_current()
    effy_prior = load_effy_prior()
    gr = load_gr()
    completions, cipcode99_check = load_completions()
    log(COLLECTION_ID, f"CIPCODE=99 identity check: {cipcode99_check}")

    merged = hd.merge(effy_cur, on="unitid", how="left")
    merged = merged.merge(effy_prior, on="unitid", how="left")
    merged = merged.merge(gr, on="unitid", how="left")
    merged = merged.merge(completions, on="unitid", how="left")

    def pct_change(row):
        cur, prior = row["enrollment_12mo_total"], row["enrollment_12mo_total_5yr_prior"]
        if pd.isna(cur) or pd.isna(prior) or prior == 0:
            return pd.NA
        return round(100.0 * (cur - prior) / prior, 1)

    merged["enrollment_12mo_change_5yr_pct"] = merged.apply(pct_change, axis=1)

    # These 13 are true counts (enrollment headcounts, cohort sizes,
    # completions), but every one of them arrives here as float64 --
    # pivot_table/groupby.sum both default to float, and a merge's left
    # join introduces NaN for an institution missing from that survey
    # component. Cast to a nullable 32-bit int (not plain int32: NaN has
    # no int32 representation) so table:columns' own "int32" declaration
    # matches what actually lands in the Parquet file (INTEGER, not
    # DOUBLE) and a reader stops seeing "251,081.0" for a headcount.
    for col in (
        "enrollment_12mo_total", "enrollment_12mo_undergrad",
        "enrollment_12mo_grad", "enrollment_12mo_total_5yr_prior",
        "grad_cohort_entry_year", "grad_cohort_adjusted",
        "grad_cohort_completers_150pct", "completions_associate",
        "completions_bachelor", "completions_master", "completions_doctor",
        "completions_certificate", "completions_total",
    ):
        merged[col] = merged[col].astype("Int32")

    n_no_coords = int(
        merged["longitude"].isna().sum() | merged["latitude"].isna().sum()
    )
    n_closed = int((~merged["is_active_cycle"].astype(bool)).sum())
    log(COLLECTION_ID, f"{n_no_coords} row(s) with no coordinates; "
        f"{n_closed} marked closed/combined/out-of-scope mid-cycle")

    import geopandas as gpd
    from shapely.geometry import Point

    no_coords = merged["longitude"].isna() | merged["latitude"].isna()
    geometry = [
        None if bad else Point(lon, lat)
        for bad, lon, lat in zip(no_coords, merged["longitude"], merged["latitude"])
    ]
    gdf = gpd.GeoDataFrame(
        merged.drop(columns=["longitude", "latitude"]),
        geometry=geometry, crs="EPSG:4326",
    )

    from lib import tiger_join as tiger_lib

    gdf, sj_report = tiger_lib.spatial_join(gdf, level="county")
    log(COLLECTION_ID, f"spatial_join report: {sj_report}")

    COLL_DIR.mkdir(parents=True, exist_ok=True)
    unsorted = STAGE / "unsorted.parquet"
    gdf.to_parquet(unsorted)
    final_parquet = STAGE / f"{COLLECTION_ID}.parquet"
    check = tiles_lib.gpio_sort(unsorted, final_parquet)
    log(COLLECTION_ID, f"gpio check: {check}")

    import duckdb
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    con.execute(f"CREATE VIEW t AS SELECT * FROM read_parquet('{final_parquet}')")

    gr_values = merged["grad_rate_150pct"].astype("Float64").astype("float64")
    gr_colors = ["#ede9fe", "#c4b5fd", "#8b5cf6", "#6d28d9", "#4c1d95"]
    gr_edges = _measure_edges(gr_values, gr_colors)

    change_values = merged["enrollment_12mo_change_5yr_pct"].astype("Float64").astype("float64")
    change_edges, change_breaks = styles_lib.diverging_edges(
        change_values.dropna(),
        neg_colors=["#1e1b4b", "#3730a3", "#818cf8"],
        pos_colors=["#ddd6fe", "#8b5cf6", "#4c1d95"],
    )
    log(COLLECTION_ID, f"grad rate edges: {gr_edges}; "
        f"5yr change edges (breaks {change_breaks}): {change_edges}")

    stats = {"grad_rate_edges": gr_edges, "enrollment_change_edges": change_edges}

    include_props = [
        "unitid", "institution_name", "city", "state", "sector", "control",
        "iclevel", "carnegie_research_tier", "locale",
        "enrollment_12mo_total", "grad_rate_150pct",
        "enrollment_12mo_change_5yr_pct", "completions_total",
        "is_active_cycle", "county_geoid", "state_geoid",
    ]
    pmtiles_path = COLL_DIR / f"{COLLECTION_ID}.pmtiles"
    tile_stats = tiles_lib.tylertoo(
        final_parquet, pmtiles_path,
        layer="institutions", name="IPEDS institutions",
        description="US postsecondary institutions from IPEDS, with "
                     "sector, enrollment, completions and graduation rate",
        attribution="NCES IPEDS (public domain)",
        include=include_props,
    )
    log(COLLECTION_ID, f"tylertoo: {tile_stats}")

    styles_lib.write_style_files(COLL_DIR, _style_docs(pmtiles_path.name, stats))

    import shutil
    shutil.copy2(final_parquet, COLL_DIR / final_parquet.name)
    data_path = COLL_DIR / final_parquet.name

    stats_rows = _measure_common(con)
    # Explicit style path, not render_default_thumbnail: collection.json
    # does not exist yet at this point in the build (write_collection is
    # called below, and it reads thumbnail.png's bytes once it exists),
    # so default_style_path's own collection.json lookup would fail. The
    # default style is "sector.json" (see _style_docs), known here
    # without needing to ask collection.json for it.
    thumb_lib.render_thumbnail(
        COLL_DIR / "styles" / "sector.json", data_path, COLL_DIR / "thumbnail.png",
    )

    columns = _table_columns(n_no_coords, n_closed, stats_rows["county_diff"])
    row_count = stats_rows["n_total"]

    stac_lib.write_collection(
        sub_catalog=SUB_CATALOG,
        collection_id=COLLECTION_ID,
        title="IPEDS institutions",
        description=_description(stats_rows),
        keywords=[
            "education", "colleges", "universities", "higher education",
            "IPEDS", "enrollment", "graduation rate", "completions",
            "Carnegie classification", "student aid",
        ],
        bbox=list(stats_rows["bbox"]),
        temporal=(f"{EFFY_YEAR - 1}-07-01T00:00:00Z", f"{EFFY_YEAR}-06-30T00:00:00Z"),
        row_count=row_count,
        columns=columns,
        data_path=data_path,
        data_title="IPEDS institutions, GeoParquet (points)",
        data_description=(
            "One row per institution in the IPEDS directory, joined to "
            "12-month enrollment, completions and graduation-rate "
            "columns, with point geometry in OGC:CRS84. Query it in "
            "place over HTTP range requests with DuckDB; see AGENTS.md "
            "for tested recipes."
        ),
        pmtiles_path=pmtiles_path,
        pmtiles_title="IPEDS institutions, PMTiles (layer: institutions)",
        pmtiles_description=(
            "Vector tiles of the same institutions for web maps, "
            "carrying the attributes the styles use."
        ),
        thumbnail_description=(
            "Continental US preview rendered from the default Sector "
            "style, one dot per institution colored by control (public, "
            "private nonprofit, private for-profit)."
        ),
        styles=[
            {"file": "sector.json", "title": "Sector", "default": True,
             "description": (
                 "Categorical circles by control (public, private "
                 "not-for-profit, private for-profit), sized by 12-month "
                 "enrollment."
             )},
            {"file": "research-universities.json",
             "title": "Research universities (R1/R2)", "default": False,
             "description": (
                 "Only institutions Carnegie classifies as R1 or R2 "
                 "('Doctoral Universities: Highest/Higher Research "
                 "Activity'), sized by 12-month enrollment."
             )},
            {"file": "enrollment.json", "title": "12-month enrollment",
             "default": False, "description": (
                 "Every institution, uniform color, sized by 12-month "
                 "unduplicated enrollment."
             )},
            {"file": "graduation-rate.json",
             "title": "Graduation rate (150% of normal time)",
             "default": False, "description": (
                 "Sequential ramp over the 150%-of-normal-time graduation "
                 "rate (6-year rate for bachelor's cohorts, 3-year rate "
                 "for associate's/certificate cohorts); a grey layer "
                 "underneath catches an institution with no cohort "
                 "reported."
             )},
            {"file": "enrollment-change.json",
             "title": "5-year enrollment change", "default": False,
             "description": (
                 f"Zero-anchored diverging ramp of the percent change in "
                 f"12-month enrollment from {EFFY_PRIOR_YEAR} to "
                 f"{EFFY_YEAR}; a grey layer underneath catches an "
                 "institution missing either year's figure."
             )},
        ],
        extra_fields={
            "ipeds:hd_vintage": HD_YEAR,
            "ipeds:effy_vintage": EFFY_YEAR,
            "ipeds:effy_prior_vintage": EFFY_PRIOR_YEAR,
            "ipeds:gr_vintage": GR_YEAR,
            "ipeds:completions_vintage": C_YEAR,
            "ipeds:county_spatial_join": sj_report,
            "ipeds:county_fips_vs_geoid": stats_rows["county_diff"],
            "ipeds:cipcode99_check": cipcode99_check,
            "ipeds:extracted": now_iso(),
        },
    )

    body = _readme_body(row_count, stats_rows)
    readme_lib.write_readme(SUB_CATALOG, COLLECTION_ID, body)
    _write_agents_md(row_count, stats_rows, con, cipcode99_check)

    touched = stac_lib.regenerate_links()
    log(COLLECTION_ID, f"regenerated child links in {len(touched)} catalog.json file(s)")
    touched_docs = stac_lib.regenerate_catalog_docs()
    log(COLLECTION_ID, f"regenerated collections tables in {len(touched_docs)} README(s)")
    con.close()
    log(COLLECTION_ID, "build complete")


def _description(stats: dict) -> str:
    body = (
        f"Every institution in the {HD_YEAR}-{str(HD_YEAR + 1)[-2:]} "
        f"IPEDS universe ({stats['n_total']:,} institutions, HD{HD_YEAR}'s "
        "own wording; not only Title IV participants, see "
        "`title_iv_participant`), as points with location, sector, "
        "Carnegie classification, 12-month enrollment, completions and "
        "the 150%-of-normal-time graduation rate. "
        f"{stats['n_enroll']:,} institutions carry a 12-month enrollment "
        f"figure, {stats['n_grad_cohort']:,} a graduation-rate cohort "
        f"({stats['n_gr']:,} of those with a computed rate) and "
        f"{stats['n_completions']:,} a completions total. The directory "
        f"itself is HD{HD_YEAR}'s latest release; the survey-component "
        "figures joined onto it use NCES's final/revised release rather "
        "than a newer still-provisional one, so they lag the directory "
        "by one to two collection years. Read the "
        "[AGENTS.md](AGENTS.md) guide for the UNITID join key and the "
        "provisional-vs-final and schema-change quirks."
    )
    return meta_lib.render_description(
        meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID), body,
    )


def _county_diff_readme_sentence(county_diff: dict) -> str:
    agree = county_diff["agree"]
    disagree = county_diff["disagree"]
    both = agree + disagree
    if disagree == 0:
        return (
            f"This release measured no disagreements: all {both:,} "
            "institutions with both columns present agree; see AGENTS.md "
            "for the full county-code comparison."
        )
    return (
        f"The two disagree for {disagree:,} of {both:,} institutions with "
        "both present; see AGENTS.md for the count and why."
    )


def _readme_body(row_count: int, s: dict) -> str:
    data_url = (
        "https://data.source.coop/portolan-mirrors/us-federal-data/"
        f"{SUB_CATALOG}/{COLLECTION_ID}/{COLLECTION_ID}.parquet"
    )
    row_count_check = readme_lib.claim_check(
        "ipeds-row-count",
        f"SELECT count(*) AS n FROM read_parquet('{data_url}') HAVING n != {row_count};",
    )
    sector_rows = "\n".join(f"| {c or '(unknown)'} | {n:,} |" for c, n in s["sector_counts"])
    tier_rows = "\n".join(f"| {t} | {n:,} |" for t, n in s["tier_counts"])
    top_enroll_rows = "\n".join(
        f"| {name} | {state} | {n:,} |" for name, state, n in s["top_enroll"]
    )
    bbox = s["bbox"]
    return f"""
Every institution in the **{HD_YEAR}-{str(HD_YEAR + 1)[-2:]}**
[IPEDS](https://nces.ed.gov/ipeds/use-the-data) universe (HD{HD_YEAR}'s own
wording, not only Title IV participants — see `title_iv_participant`):
**{row_count:,} institutions** as points, with
location, sector, Carnegie classification, 12-month enrollment,
completions and a graduation rate, joined from five IPEDS survey-component
files on `UNITID`. NCES's own
[12-month Enrollment component page](https://nces.ed.gov/ipeds/survey-components/5)
describes that figure as "the unduplicated headcount of students enrolled
over a 12-month period" — a different, larger count than the single-term
fall enrollment most dashboards show. This collection's enrollment,
completions and graduation-rate figures come from the newest release each
file's own dictionary marks **"Final/revised release"**, not the newer
"Provisional release" year, so they lag the directory's own vintage by
one to two collection years; see [AGENTS.md](AGENTS.md) for exactly which
file-year each column comes from and why.
{row_count_check}

## What a row is

One row per institution in `HD{HD_YEAR}`, by sector (`control`):

| Sector | Institutions |
|---|---:|
{sector_rows}

Of these, Carnegie classifies the following as research universities:

| Tier | Institutions |
|---|---:|
{tier_rows}

## Coverage

{s['n_enroll']:,} institutions carry a 12-month enrollment figure,
{s['n_grad_cohort']:,} a graduation-rate cohort (an institution with no
first-time, full-time degree-seeking cohort that year reports none) and
{s['n_completions']:,} a completions total. Of the
{s['n_grad_cohort']:,} institutions with a cohort,
{s['n_gr']:,} also have a computed `grad_rate_150pct`; the remaining
{s['n_grad_cohort'] - s['n_gr']:,} report a cohort but no completers
figure, which leaves the rate NULL (see AGENTS.md).
{readme_lib.claim_check(
    "ipeds-grad-rate-null-not-zero",
    f"SELECT unitid, grad_cohort_completers_150pct, grad_rate_150pct FROM "
    f"read_parquet('{data_url}') WHERE grad_cohort_completers_150pct IS "
    "NULL AND grad_rate_150pct IS NOT NULL LIMIT 10;",
)}
{s['n_closed']:,} institutions are marked closed, combined or
out-of-scope partway through this directory's own collection cycle — see
AGENTS.md's quirk note on this before filtering on `is_active_cycle`.
{s['n_no_coords']} row(s) have no coordinates. The measured spatial extent
is [{bbox[0]:.4f}, {bbox[1]:.4f}, {bbox[2]:.4f}, {bbox[3]:.4f}] (lon/lat),
reaching into Alaska, Hawaii, Puerto Rico and other US territories IPEDS
covers. `county_geoid` (this catalog's own spatial join against Census
TIGER county polygons) agrees with IPEDS's own `county_fips_ipeds` for
{s['county_diff']['agree']:,} of {s['county_diff']['agree'] + s['county_diff']['disagree']:,}
institutions where both are present ({s['county_diff']['disagree']:,}
disagree); see AGENTS.md for the detail.

## Quick Start

```sql
INSTALL spatial; LOAD spatial;
SELECT institution_name, state, sector, enrollment_12mo_total, grad_rate_150pct
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/ipeds_institutions/ipeds_institutions.parquet')
ORDER BY enrollment_12mo_total DESC NULLS LAST
LIMIT 10;
```

## Largest institutions by 12-month enrollment

```sql
SELECT institution_name, state, enrollment_12mo_total
FROM read_parquet('https://data.source.coop/portolan-mirrors/us-federal-data/education/ipeds_institutions/ipeds_institutions.parquet')
ORDER BY enrollment_12mo_total DESC NULLS LAST
LIMIT 10;
```

Result:

| Institution | State | 12-month enrollment |
|---|---|---:|
{top_enroll_rows}

## Suggested uses

{meta_lib.render_suggested_uses(meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID))}

Beyond those attested uses: mapping research-university density by
region (`carnegie_research_tier`); finding where enrollment grew or
shrank over five years (`enrollment_12mo_change_5yr_pct`); comparing
graduation rates across sectors; counting institutions per county on
`county_geoid`, joined to other county-level collections in this catalog.

## Limitations

The directory (`HD{HD_YEAR}`) and the enrollment/completions/
graduation-rate columns are not the same vintage; see AGENTS.md before
treating any of this as a single snapshot year. 12-month enrollment
counts a student once regardless of delivery mode, which inflates the
figure for institutions with a large online-only program relative to
their physical campus. A closed institution disappears from a later HD
release entirely rather than staying with a closed flag, so this
collection's own `is_active_cycle = false` rows are institutions that
closed *during* `HD{HD_YEAR}`'s own cycle, not every closed institution
IPEDS has ever recorded. `county_fips_ipeds` and `county_name_ipeds` are
as NCES reports them; `county_geoid` is this catalog's own independent
spatial join against Census TIGER county polygons. {_county_diff_readme_sentence(s['county_diff'])}
""".strip()


def _write_agents_md(row_count: int, s: dict, con, cipcode99_check: dict) -> None:
    data_url = (
        "https://data.source.coop/portolan-mirrors/us-federal-data/"
        "education/ipeds_institutions/ipeds_institutions.parquet"
    )
    top_grad_rows = "\n".join(
        f"| {name} | {state} | {rate:.1f} |" for name, state, rate in s["top_grad"]
    )
    disagree_rows = "\n".join(
        f"| {name} | {state} | {county} | {ipeds_fips} | {geoid} |"
        for name, state, county, ipeds_fips, geoid in s["disagree_examples"]
    )
    disagree_sample_note = (
        "A sample of disagreements:\n\n"
        "  | Institution | State | County (IPEDS) | county_fips_ipeds | county_geoid |\n"
        "  |---|---|---|---|---|\n"
        f"{disagree_rows}"
    ) if disagree_rows else (
        "This release measured no disagreements: every institution where "
        "both columns are present agrees."
    )
    tiger_url = "https://parquetry.geomermaids.com/census/catalog/catalog.json"
    text = f"""# Agent guide: IPEDS institutions

Points, one row per institution in the IPEDS directory ({row_count:,}
institutions, `HD{HD_YEAR}` vintage). GeoParquet 1.1, WKB point geometry
in OGC:CRS84 (longitude, latitude), a `bbox` covering column,
Hilbert-sorted, zstd. Public domain.

Data: `{data_url}`

## Keys

| Column | Use |
|---|---|
| `unitid` | IPEDS unique institution identifier. Stable; joins to every other IPEDS survey component (Finance, Human Resources, Admissions and more, none of which are in this collection yet), and to the [College Scorecard](https://collegescorecard.ed.gov/). |
| `opeid` | US Department of Education Title IV OPE ID. A different identifier than `unitid`; use it only to join to Federal Student Aid data that keys on OPE ID specifically. |
| `county_geoid` | 5-digit county GEOID from this catalog's own spatial join. Joins to any other county-level collection in this catalog on the same pinned TIGER vintage (`tools/sources.yaml`'s `tiger_vintage`). Prefer this over `county_fips_ipeds`; see the quirk below. |
| `state_geoid` | 2-digit state FIPS, derived from `county_geoid`. |

## Vintage mismatch: directory vs. survey components

This collection's five source files are not the same collection year,
on purpose. Every IPEDS enrollment/completions/graduation-rate file is
first released **provisional**, then reissued a year later as
**"Final/revised release"** once institutions have had a chance to
correct it — each file's own dictionary Introduction sheet explains
this (GR2022's wording differs slightly from EFFY2023's and
C2023_A's), but all three carry this sentence verbatim:

> "Final release data include revisions to the provisional release
> data that have been made by institutions during the subsequent data
> collection year."

At build time, `HD{HD_YEAR}` (institution directory) was the newest
available; `EFFY{HD_YEAR}` and `C{HD_YEAR}_A` (completions) were each
still "Provisional release," while `EFFY{EFFY_YEAR}`, `GR{GR_YEAR}` and
`C{C_YEAR}_A` were each the newest file marked "Final/revised release."
This collection used the **final** files, per this catalog's policy of
preferring final data where available:

| Column prefix | File used | Collection year | Release status |
|---|---|---|---|
| directory, location, sector, Carnegie | `HD{HD_YEAR}` | {HD_YEAR}-{str(HD_YEAR + 1)[-2:]} | Release 1 (HD has no provisional/final split) |
| `enrollment_12mo_*` | `EFFY{EFFY_YEAR}` | {EFFY_YEAR - 1}-{str(EFFY_YEAR)[-2:]} | Final/revised |
| `enrollment_12mo_total_5yr_prior` | `EFFY{EFFY_PRIOR_YEAR}` | {EFFY_PRIOR_YEAR - 1}-{str(EFFY_PRIOR_YEAR)[-2:]} | Final/revised |
| `grad_*` | `GR{GR_YEAR}` | {GR_ENTRY_YEAR_4YR}/{GR_ENTRY_YEAR_2YR} entering cohorts, reported {GR_YEAR} | Final/revised |
| `completions_*` | `C{C_YEAR}_A` | {C_YEAR - 1}-{str(C_YEAR)[-2:]} | Final/revised |

An institution that opened or closed between these vintages can carry a
real row with partially NULL survey-component columns; that is this
mismatch surfacing, not a bug in the join.

collection.json's own `temporal` extent is `{EFFY_YEAR - 1}-07-01` to
`{EFFY_YEAR}-06-30`: the `EFFY{EFFY_YEAR}` collection year, the oldest
and narrowest of the five files above. STAC's own temporal extent
describes the data's time coverage, not the directory's own
`HD{HD_YEAR}` vintage this collection's name and tagline lead with; a
reader filtering on `temporal` gets the enrollment/completions/
graduation-rate window, not "{HD_YEAR}-{str(HD_YEAR + 1)[-2:]}."

## Quirks a query will hit

- **12-month enrollment counts online-only students the same as
  on-campus ones.** NCES's own page describes it as "a more complete
  picture of the number of students at non-traditional institutions" —
  which also means an institution with a large fully-online program
  reports a much larger `enrollment_12mo_total` than its fall-term
  headcount would suggest. Do not treat this column as comparable to a
  fall-enrollment figure from another source.
- **A closed institution drops out of a later HD release entirely.**
  `is_active_cycle = false` ({s['n_closed']:,} rows in this release)
  marks only an institution `HD{HD_YEAR}` itself still carries but flags
  closed, combined or out-of-scope partway through *this* cycle — not
  every institution that has ever closed. A multi-campus system
  sometimes reports as one UNITID; this collection does not attempt to
  split one.
- **`EFFYALEV` is missing from the five-year-earlier enrollment file.**
  `EFFY{EFFY_PRIOR_YEAR}` predates that breakdown; this builder reads its
  `EFFYLEV = 1, LSTUDY = 999` row (the "all students total") instead,
  which is the one row both file schemas carry.
- **`CIPCODE = 99` is NCES's own all-fields-of-study total**, not a
  category this catalog invented: checked exhaustively against every
  `unitid`/`AWLEVEL` group in `C{C_YEAR}_A` (`MAJORNUM = 1`), not a
  handful of spot-checked institutions —
  {cipcode99_check['groups_checked']:,} groups across
  {cipcode99_check['institutions_checked']:,} institutions this release,
  {cipcode99_check['mismatches']:,} mismatch(es): summing every other
  `CIPCODE` row equals the `CIPCODE = 99` row for that same
  `unitid`/`AWLEVEL`.
- **`grad_rate_150pct` is NULL exactly when `grad_cohort_completers_150pct`
  is missing, which happens two ways.** {s['n_total'] - s['n_grad_cohort']:,}
  institutions report no cohort at all
  (`grad_cohort_adjusted` is NULL — {s['n_grad_cohort']:,} of
  {s['n_total']:,} do report one); of those that do,
  {s['n_grad_cohort'] - s['n_gr']:,} report a cohort but no completers
  figure (`grad_cohort_completers_150pct` is NULL). A
  `grad_cohort_adjusted` of literal 0 does not occur in this release
  (measured). Either way the rate is NULL, never a computed 0%, which
  would misread "no reported completers" as "nobody graduated."
- **`county_fips_ipeds` (IPEDS's own COUNTYCD) and `county_geoid` (this
  catalog's point-in-polygon spatial join against Census TIGER county
  polygons, via `tools/lib/tiger_join.py`'s `spatial_join`) do not
  always agree.** Measured on this release:

  | | Institutions |
  |---|---:|
  | Both present and agree | {s['county_diff']['agree']:,} |
  | Both present, disagree | {s['county_diff']['disagree']:,} |
  | Only `county_fips_ipeds` present | {s['county_diff']['ipeds_only']:,} |
  | Only `county_geoid` present | {s['county_diff']['spatial_only']:,} |

  A disagreement is usually a point that sits right on a county line,
  or an institution's reported location drifting from its county of
  record (a system headquarters address, a satellite campus). Prefer
  `county_geoid` for a join to another collection in this catalog: it is
  measured the same way, against the same pinned TIGER vintage, for
  every GEOID-keyed collection here. {disagree_sample_note}
- Geometry is OGC:CRS84 (degrees); use `ST_Distance_Sphere` for metres,
  the same pattern as every other point collection in this catalog (see
  `energy/eia860m_generators`'s AGENTS.md for the exact idiom).
- IPEDS's own imputation flag columns (`X`-prefixed, for example
  `XEYTOTLT`) are read by this builder — a flag of `H` ("value not
  derived, data not usable") turns the figure NULL rather than shipping
  a misleading number — but the flag columns themselves are not shipped.
  IPEDS carries no BLS-style disclosure-avoidance suppression codes, so
  `tools/lib/nulls.py`'s `suppress_to_null` is not used by this builder.

## Recipes (all run against this release's output)

Graduation rate leaders among larger cohorts:

```sql
SELECT institution_name, state, grad_rate_150pct
FROM read_parquet('{data_url}')
WHERE grad_rate_150pct IS NOT NULL AND grad_cohort_adjusted >= 100
ORDER BY grad_rate_150pct DESC
LIMIT 5;
```

Result:

| Institution | State | Graduation rate (%) |
|---|---|---:|
{top_grad_rows}

Institutions by sector and research tier:

```sql
SELECT control, carnegie_research_tier, count(*) AS n
FROM read_parquet('{data_url}')
GROUP BY control, carnegie_research_tier
ORDER BY n DESC;
```

Five-year enrollment change, biggest gainers:

```sql
SELECT institution_name, state, enrollment_12mo_total,
       enrollment_12mo_total_5yr_prior, enrollment_12mo_change_5yr_pct
FROM read_parquet('{data_url}')
WHERE enrollment_12mo_change_5yr_pct IS NOT NULL
ORDER BY enrollment_12mo_change_5yr_pct DESC
LIMIT 10;
```

Institutions within 50 km of a point (DuckDB spatial, filtering on
`bbox` first so only nearby row groups are read):

```sql
INSTALL spatial; LOAD spatial;
SELECT institution_name, state,
       round(ST_Distance_Sphere(ST_FlipCoordinates(geometry), ST_Point(42.3601, -71.0589)) / 1000, 1) AS km
FROM read_parquet('{data_url}')
WHERE bbox.xmin BETWEEN -73 AND -69 AND bbox.ymin BETWEEN 41 AND 44
  AND ST_Distance_Sphere(ST_FlipCoordinates(geometry), ST_Point(42.3601, -71.0589)) < 50000
ORDER BY km;
```

Institutions per county, on the spatial-join `county_geoid` (not
`county_fips_ipeds`):

```sql
SELECT county_geoid, count(*) AS institutions,
       sum(enrollment_12mo_total) AS enrollment
FROM read_parquet('{data_url}')
WHERE county_geoid IS NOT NULL
GROUP BY county_geoid
ORDER BY institutions DESC
LIMIT 10;
```

## How this file was built

`tools/build_ipeds.py` downloads `HD{HD_YEAR}`, `EFFY{EFFY_YEAR}`,
`EFFY{EFFY_PRIOR_YEAR}`, `GR{GR_YEAR}` and `C{C_YEAR}_A` (each zip's
`_rv`/`_RV` revised CSV in preference to the plain one — see the
vintage-mismatch section above), decodes every coded HD column from that
file's own dictionary Frequencies sheet (`decode_dictionary`, matching
both the mixed-case and all-lowercase header forms the dictionaries use),
pivots EFFY's and GR's long per-institution-per-category rows to one row
per institution, derives the graduation rate and 5-year enrollment
change, builds point geometry from HD's own `LONGITUD`/`LATITUDE`, then
runs `gpio sort hilbert --add-bbox --geoparquet-version 1.1 --compression
zstd`. Tiling:

```
tylertoo tiles ipeds_institutions.parquet ipeds_institutions.pmtiles --layer-name institutions --max-zoom auto:12 --name "IPEDS institutions" --description "US postsecondary institutions from IPEDS, with sector, enrollment, completions and graduation rate" --attribution "NCES IPEDS (public domain)" --no-density-drop --point-thinning 1 --include-property unitid --include-property institution_name --include-property city --include-property state --include-property sector --include-property control --include-property iclevel --include-property carnegie_research_tier --include-property locale --include-property enrollment_12mo_total --include-property grad_rate_150pct --include-property enrollment_12mo_change_5yr_pct --include-property completions_total --include-property is_active_cycle --include-property county_geoid --include-property state_geoid
```

## Related collections

- [College Scorecard](https://collegescorecard.ed.gov/) and [NSF HERD
  survey](https://ncses.nsf.gov/surveys/higher-education-research-development):
  linked only, not mirrored in this catalog.
- [us-census-tiger]({tiger_url}): the TIGER
  county polygons `county_geoid` is joined against (see the quirks
  section above for the measured agreement with IPEDS's own county
  code).
"""
    (COLL_DIR / "AGENTS.md").write_text(text.strip() + "\n")


if __name__ == "__main__":
    import sys

    if "--docs-only" in sys.argv:
        docs()
    else:
        build()
