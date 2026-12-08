#!/usr/bin/env python3
"""Builder for education/ipeds_institutions.

NCES publishes the Integrated Postsecondary Education Data System (IPEDS)
as one zip of CSV for each survey component and collection year. The
data center page is https://nces.ed.gov/ipeds/datacenter/DataFiles.aspx.

The builder joins five files on UNITID into one row for each institution
of the directory file:

- ``HD{HD_YEAR}``, the directory. It gives the institution list, the
  location and the classification columns.
- ``EFFY{EFFY_YEAR}``, 12-month enrollment.
- ``EFFY{EFFY_PRIOR_YEAR}``, 12-month enrollment five files before.
- ``GR{GR_YEAR}``, graduation rates.
- ``C{C_YEAR}_A``, completions by award level.

Sources for the facts in the generated docs:

- The Introduction sheet of each dictionary gives the title and the
  release status of its file. ``dictionary_titles`` reads the titles at
  build time, and the build records them in collection.json.
- ``decode_dictionary`` reads the code labels from the Frequencies sheet
  of a dictionary. The builder types no code list by hand.
- The quotes from the dictionaries are constants in this file.
  ``check_dictionary_quotes`` stops the build if a dictionary does not
  contain its quote.
- Each zip of EFFY, GR and C has a plain CSV and an ``_rv`` CSV.
  ``extracted_csv`` reads the ``_rv`` file.
- ``EFFY{EFFY_PRIOR_YEAR}`` has no EFFYALEV column. The builder reads its
  row with EFFYLEV = 1 and LSTUDY = 999.
- A row of ``C{C_YEAR}_A`` with CIPCODE = 99 is the total of the other
  CIPCODE rows for the same UNITID, AWLEVEL and MAJORNUM.
  ``load_completions`` checks each group, and the build records the
  result in ``ipeds:cipcode99_check``.
- The docs path (``--docs-only``) measures all other facts from the
  published GeoParquet file.

Probe type in tools/sources.yaml is "manual". ``probe()`` checks if the
data center has a directory file for a year after the recorded year.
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
from lib import tiger_join as tiger_lib
from lib.fedcommon import HOST_PROVIDER, STAGING, log, now_iso

SUB_CATALOG = "education"
COLLECTION_ID = "ipeds_institutions"
TITLE = "IPEDS institutions"
DATACENTER_URL = "https://nces.ed.gov/ipeds/use-the-data"
USER_AGENT = (
    "portolan-mirrors-us-federal-data "
    "(+https://github.com/portolan-mirrors/us-federal-data)"
)

STAGE = STAGING / "ipeds"
COLL_DIR = stac_lib.CATALOG / SUB_CATALOG / COLLECTION_ID

# The year of each file. The directory is the latest directory file. The
# EFFY, GR and C files are the latest files with the dictionary status
# "(Final/revised release)".
HD_YEAR = 2024
EFFY_YEAR = 2023
EFFY_PRIOR_YEAR = 2018  # five-year-earlier comparison vintage, also final
GR_YEAR = 2022
C_YEAR = 2023  # completions award-level file, suffix "_A"

# The cohort years in the title of the GR dictionary.
GR_ENTRY_YEAR_4YR = 2016
GR_ENTRY_YEAR_2YR = 2019

# The AWLEVEL codes of the certificate and the doctor's degree levels,
# from the Frequencies sheet of the C dictionary.
AWLEVEL_CERT = {1, 2, 4, 6, 8, 20, 21}
AWLEVEL_DOCTOR = {17, 18, 19}

# The data files, in the order of the "Source files" table in AGENTS.md.
SOURCE_FILES = (
    f"HD{HD_YEAR}", f"EFFY{EFFY_YEAR}", f"EFFY{EFFY_PRIOR_YEAR}",
    f"GR{GR_YEAR}", f"C{C_YEAR}_A",
)

# Quotes from the dictionaries. `check_dictionary_quotes` stops the build
# if a dictionary does not contain its quote. Update a quote when a year
# constant changes.
HD_UNIVERSE_QUOTE = (
    "This file contains directory information for every institution in the "
    "2024-25 IPEDS universe."
)
EFFY_PERIOD_QUOTE = (
    "This file contains the unduplicated headcount of students enrolled "
    "over the 12-month period (July 1, 2022 - June 30, 2023)"
)
C_PERIOD_QUOTE = (
    "Data covers all awards granted between July 1, 2022 and June 30, 2023."
)
GR_STATUS_QUOTE = "graduation rate status as of August 31, 2022"
FINAL_RELEASE_QUOTE = (
    "Final release data include revisions to the provisional release data "
    "that have been made by institutions during the subsequent data "
    "collection year."
)
COUNTYCD_QUOTE = "County codes are based on TIGER 2023."
CBSA_QUOTE = (
    "If an institution is not associated with a CBSA the value of this "
    "variable is not applicable (-2)."
)
INSTSIZE_QUOTE = (
    "Institution size category based on total students enrolled for "
    "credit, Fall 2019"
)
OPEID_QUOTE = (
    "Identification number used by the U.S. Department of Education's "
    "Office of Postsecondary Education (OPE)"
)
IMPUTATION_H_QUOTE = "Value not derived - data not usable"
DICTIONARY_QUOTES = {
    f"HD{HD_YEAR}": (
        HD_UNIVERSE_QUOTE, COUNTYCD_QUOTE, CBSA_QUOTE, INSTSIZE_QUOTE,
        OPEID_QUOTE,
    ),
    f"EFFY{EFFY_YEAR}": (
        EFFY_PERIOD_QUOTE, FINAL_RELEASE_QUOTE, IMPUTATION_H_QUOTE,
    ),
    f"GR{GR_YEAR}": (GR_STATUS_QUOTE, FINAL_RELEASE_QUOTE),
    f"C{C_YEAR}_A": (C_PERIOD_QUOTE, FINAL_RELEASE_QUOTE),
}

# Quote from an NCES page, and the date on which a person read the page.
ENROLLMENT_PAGE_URL = "https://nces.ed.gov/ipeds/survey-components/5"
ENROLLMENT_PAGE_QUOTE = (
    "The 12-month Enrollment count is the unduplicated headcount of "
    "students enrolled over a 12-month period."
)
PAGES_READ = "2026-12-08"

# The next file of each survey component. On PAGES_READ, the dictionary
# title of each one had the status "(Provisional release)". Update this
# tuple and PAGES_READ when a year constant changes.
PROVISIONAL_FILES = ("EFFY2024", "C2024_A", "GR2023")

# The decoded text columns and the code column of each one.
DECODED_COLUMNS = (
    "opeflag", "sector", "control", "iclevel", "locale", "inst_size",
    "carnegie_basic_2021", "cbsa_type",
)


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
    """Return ``{VARNAME: {code: label}}`` from the Frequencies sheet of
    an IPEDS dictionary.

    The case of the header names is not the same in each dictionary. The
    function ignores the case.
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

    # OPEFLAG is the Title IV eligibility code. The dictionary labels the
    # codes 1, 2 and 3 as participation, and the codes 5 and 6 as "Not
    # currently participating in Title IV". The file has rows of each
    # group, so the builder keeps the code and adds a boolean.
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
    """Return the 12-month total of all students from EFFY_PRIOR_YEAR.

    That file has no EFFYALEV column. The function reads the row with
    EFFYLEV = 1 and LSTUDY = 999.
    """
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
    """Return one graduation-rate row for each institution.

    A 4-year institution has its adjusted cohort in GRTYPE 2 and its
    completers in GRTYPE 3. A 2-year-or-less institution has them in
    GRTYPE 29 and GRTYPE 30. The function uses the GRTYPE 2 value when
    the institution has one.
    """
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
    """Return the completions for each institution and the CIPCODE check.

    The function reads the rows with CIPCODE = 99 and MAJORNUM = 1. For
    each UNITID and AWLEVEL it also compares the CIPCODE = 99 row with
    the sum of the other CIPCODE rows. The second result holds the number
    of groups, of institutions and of groups that differ.
    """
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


def dictionary_text(zip_name: str) -> str:
    """Return the text of each sheet of one dictionary, as one string."""
    xl = pd.ExcelFile(extracted_dict_xlsx(f"{zip_name}_Dict"))
    parts: list[str] = []
    for sheet in xl.sheet_names:
        frame = xl.parse(sheet, header=None, dtype=str)
        parts.extend(v for v in frame.values.ravel() if isinstance(v, str))
    return " ".join(" ".join(parts).split())


def dictionary_titles() -> dict[str, str]:
    """Return the title of each source file from its dictionary.

    The title is the text of the Introduction sheet before the first
    "Filename" label. It gives the collection year and the release status.
    """
    titles = {}
    for name in SOURCE_FILES:
        xl = pd.ExcelFile(extracted_dict_xlsx(f"{name}_Dict"))
        frame = xl.parse("Introduction", header=None, dtype=str)
        text = " ".join(" ".join(
            v for v in frame.values.ravel() if isinstance(v, str)
        ).split())
        titles[name] = text.split(" Filename ")[0].strip()
    return titles


def check_dictionary_quotes() -> None:
    """Stop if a dictionary does not contain a quote that the docs use."""
    for name, quotes in DICTIONARY_QUOTES.items():
        text = dictionary_text(name)
        for quote in quotes:
            if quote not in text:
                raise SystemExit(
                    f"{name}_Dict does not contain the quote {quote!r}. "
                    "Update the quote in tools/build_ipeds.py."
                )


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


# --- Column docs ------------------------------------------------------------
def _value_list(s: dict, column: str) -> str:
    """Return the measured values of one decoded column, as quoted text."""
    return ", ".join(
        f"'{label}' ({code})" for code, label, _ in s["value_lists"][column]
    )


def _table_columns(s: dict) -> list:
    total = s["n_total"]
    hd = f"HD{HD_YEAR}"
    effy = f"EFFY{EFFY_YEAR}"
    gr = f"GR{GR_YEAR}"
    comp = f"C{C_YEAR}_A"
    scope = "rows with CIPCODE = 99 and MAJORNUM = 1"
    cert_codes = ", ".join(str(c) for c in sorted(AWLEVEL_CERT))
    doctor_codes = ", ".join(str(c) for c in sorted(AWLEVEL_DOCTOR))
    descriptions = {
        "unitid": "Unique identification number of the institution "
            "(UNITID). The builder joins the five IPEDS files on it.",
        "institution_name": f"Institution name (INSTNM in {hd}).",
        "alias": "Institution name alias (IALIAS). NULL where the source "
            "is blank.",
        "address": "Street address or post office box (ADDR).",
        "city": "City (CITY).",
        "state": "State abbreviation (STABBR). The column has "
            f"{s['n_states']} values, which include territory codes.",
        "zip": "ZIP code (ZIP).",
        "website": "Website address (WEBADDR). NULL where the source is "
            "blank.",
        "opeid": "Office of Postsecondary Education (OPE) ID number "
            "(OPEID). NULL where the source is blank.",
        "opeflag_code": "OPE Title IV eligibility indicator code (OPEFLAG).",
        "opeflag": f"Derived. opeflag_code decoded with the {hd} "
            f"dictionary. Values: {_value_list(s, 'opeflag')}.",
        "title_iv_participant": "Derived. True where opeflag_code is 1, 2 "
            "or 3. False for each other code. True on "
            f"{s['title_iv'][0]:,} rows and false on {s['title_iv'][1]:,} "
            "rows.",
        "sector_code": "Sector of institution code (SECTOR).",
        "sector": f"Derived. sector_code decoded with the {hd} dictionary, "
            "for example 'Public, 4-year or above'.",
        "control_code": "Control of institution code (CONTROL).",
        "control": f"Derived. control_code decoded with the {hd} "
            f"dictionary. Values: {_value_list(s, 'control')}.",
        "iclevel_code": "Level of institution code (ICLEVEL).",
        "iclevel": f"Derived. iclevel_code decoded with the {hd} "
            f"dictionary. Values: {_value_list(s, 'iclevel')}.",
        "locale_code": "Degree of urbanization code (LOCALE, urban-centric "
            "locale).",
        "locale": f"Derived. locale_code decoded with the {hd} dictionary, "
            "for example 'City: Large'.",
        "inst_size_code": "Institution size category code (INSTSIZE).",
        "inst_size": f"Derived. inst_size_code decoded with the {hd} "
            f"dictionary. The dictionary describes INSTSIZE as "
            f"\"{INSTSIZE_QUOTE}\". The enrollment columns of this table "
            "come from a different file.",
        "carnegie_basic_2021_code": "Carnegie Classification 2021: Basic "
            "code (C21BASIC).",
        "carnegie_basic_2021": "Derived. carnegie_basic_2021_code decoded "
            f"with the {hd} dictionary.",
        "carnegie_research_tier": "Derived. 'R1' where "
            "carnegie_basic_2021_code is 15 ('Doctoral Universities: "
            "Highest Research Activity'). 'R2' where it is 16 ('Doctoral "
            "Universities: Higher Research Activity'). NULL for each "
            "other code. The names R1 and R2 are not in the source.",
        "hbcu": "Derived. True where HBCU (Historically Black College or "
            f"University) has the label 'Yes'. True on {s['n_hbcu']:,} "
            "rows.",
        "tribal_college": "Derived. True where TRIBAL (Tribal college) "
            f"has the label 'Yes'. True on {s['n_tribal']:,} rows.",
        "is_active_cycle": "Derived. True where CYACTIVE (Institution is "
            "active in current year) is 1. False for each other code. The "
            "dictionary label of code 3 is 'No, closed, combined, or "
            f"out-of-scope'. False on {s['n_closed']:,} rows.",
        "cbsa_geoid": "Core Based Statistical Area code (CBSA), "
            "zero-padded to 5 digits. NULL where the source code is not "
            f"above zero. The dictionary says: \"{CBSA_QUOTE}\" NULL on "
            f"{s['n_cbsa_null']:,} rows.",
        "cbsa_type_code": "CBSA type code (CBSATYPE).",
        "cbsa_type": f"Derived. cbsa_type_code decoded with the {hd} "
            f"dictionary. Values: {_value_list(s, 'cbsa_type')}.",
        "county_fips_ipeds": "Derived. FIPS county code (COUNTYCD), "
            "zero-padded to 5 digits. NULL where the source code is not "
            f"above zero. The dictionary says: \"{COUNTYCD_QUOTE}\"",
        "county_name_ipeds": "County name (COUNTYNM). NULL where the "
            "source is blank.",
        "county_geoid": "Derived. County GEOID from a point-in-polygon "
            "join to the US Census TIGER county polygons of TIGER "
            f"{s['tiger_vintage']}. NULL for a point outside all county "
            f"polygons. NULL on {len(s['null_county']):,} rows.",
        "state_geoid": "Derived. The first two characters of "
            "county_geoid (state FIPS). NULL where county_geoid is NULL.",
        "enrollment_12mo_total": "12-month unduplicated headcount "
            f"(EFYTOTLT in {effy}) of the row with EFFYALEV = 1 ('All "
            "students total').",
        "enrollment_12mo_undergrad": "The same headcount for EFFYALEV = 2 "
            "('Undergraduate total').",
        "enrollment_12mo_grad": "The same headcount for EFFYALEV = 12 "
            "('Graduate').",
        "enrollment_12mo_total_5yr_prior": "12-month unduplicated "
            f"headcount (EFYTOTLT in EFFY{EFFY_PRIOR_YEAR}) of the row with "
            "EFFYLEV = 1 ('All students total') and LSTUDY = 999 "
            "('Generated total'). That file has no EFFYALEV column.",
        "enrollment_12mo_change_5yr_pct": "Derived. 100 * "
            "(enrollment_12mo_total - enrollment_12mo_total_5yr_prior) / "
            "enrollment_12mo_total_5yr_prior, rounded to 1 decimal. NULL "
            "where one of the two values is NULL or the prior total is 0.",
        "grad_cohort_level": "Derived. '4-year' where the institution has "
            f"a GRTYPE 2 value in {gr}. '2-year-or-less' where it has a "
            "GRTYPE 29 value and no GRTYPE 2 value. NULL where it has "
            "neither.",
        "grad_cohort_entry_year": "Derived. The cohort year from the "
            f"title of the {gr} dictionary: {GR_ENTRY_YEAR_4YR} where "
            f"grad_cohort_level is '4-year' and {GR_ENTRY_YEAR_2YR} where "
            "it is '2-year-or-less'.",
        "grad_cohort_adjusted": f"GRTOTLT in {gr} of the row with GRTYPE 2 "
            "('4-year institutions, Adjusted cohort (revised cohort minus "
            "exclusions)') or, for a '2-year-or-less' row, GRTYPE 29.",
        "grad_cohort_completers_150pct": f"GRTOTLT in {gr} of the row "
            "with GRTYPE 3 ('4-year institutions, Completers within 150% "
            "of normal time') or, for a '2-year-or-less' row, GRTYPE 30.",
        "grad_rate_150pct": "Derived. 100 * "
            "grad_cohort_completers_150pct / grad_cohort_adjusted, "
            "rounded to 1 decimal. NULL where one of the two values is "
            "NULL or the cohort is 0.",
        "completions_associate": "Awards (CTOTALT, 'Grand total') in "
            f"{comp} for AWLEVEL 3 (Associate's degree), from the {scope} "
            "('First major').",
        "completions_bachelor": "The same for AWLEVEL 5 (Bachelor's "
            "degree).",
        "completions_master": "The same for AWLEVEL 7 (Master's degree).",
        "completions_doctor": "Derived. The sum of the same awards for the "
            f"doctor's degree AWLEVEL codes {doctor_codes}.",
        "completions_certificate": "Derived. The sum of the same awards "
            f"for the certificate AWLEVEL codes {cert_codes}.",
        "completions_total": "Derived. The sum of the five completions "
            "columns of this table.",
        "geometry": "Derived. Point (WKB, OGC:CRS84) from LONGITUD and "
            f"LATITUDE of {hd}. NULL on {s['n_no_coords']:,} of "
            f"{total:,} rows.",
        "bbox": "Derived. GeoParquet 1.1 bounding-box covering column "
            "(xmin, ymin, xmax, ymax). For a point it repeats the "
            "coordinates.",
    }
    type_map = {
        "unitid": "int64", "institution_name": "string", "alias": "string",
        "address": "string", "city": "string", "state": "string",
        "zip": "string", "website": "string", "opeid": "string",
        "opeflag_code": "int64", "opeflag": "string",
        "title_iv_participant": "bool",
        # load_hd() casts the code columns to the pandas type "Int64", so
        # the Parquet type is BIGINT.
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


# --- Styles ---------------------------------------------------------------
def _style_docs(pmtiles_name: str, stats: dict) -> dict:
    """Return the style documents. The colors are indigo and violet.

    `stats` holds the measured class breaks of the graduation-rate style
    and of the enrollment-change style.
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
    """Write the docs again from the published file.

    This path makes no network call and changes no data file. It writes
    README.md and AGENTS.md, the generated text in collection.json and
    the description in each style file. It keeps ``updated``, the extent
    and the ``ipeds:`` fields of collection.json.

    Run: python3 tools/build_ipeds.py --docs-only
    """
    import duckdb

    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    data_path = COLL_DIR / f"{COLLECTION_ID}.parquet"
    con.execute(f"CREATE VIEW t AS SELECT * FROM read_parquet('{data_path}')")
    stamps = _stamps()
    stats = _measure_common(con, stamps)
    con.close()
    tile_fields = _tile_fields(COLL_DIR / f"{COLLECTION_ID}.pmtiles")
    _refresh_collection_text(_collection_text(stats, stamps, tile_fields))
    _write_docs(stats, stamps, tile_fields)
    log(COLLECTION_ID, "docs regenerated (docs-only; no network, no rebuild)")


def _stamps() -> dict:
    """Return the ``ipeds:`` fields and the temporal extent of the
    committed collection.json."""
    coll = json.loads((COLL_DIR / "collection.json").read_text())
    stamps = {k: v for k, v in coll.items() if k.startswith("ipeds:")}
    stamps["temporal"] = coll["extent"]["temporal"]["interval"][0]
    return stamps


def _tile_fields(pmtiles_path: Path) -> list:
    """Return the attribute names of the one vector layer in a PMTiles file."""
    layers = tiles_lib.pmtiles_layers(pmtiles_path)
    return next(iter(layers.values()))


def _refresh_collection_text(text: dict) -> None:
    """Write the generated text of collection.json again.

    ``text`` is the result of ``_collection_text``. The function also
    reads metadata.yaml again for the providers, the attribution, the
    source asset text and the authored links. It does not change
    ``updated``, the extent, the row count or an ``ipeds:`` field. It
    changes no data file.
    """
    meta = meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID)
    cpath = stac_lib.coll_path(SUB_CATALOG, COLLECTION_ID)
    path = COLL_DIR / "collection.json"
    coll = json.loads(path.read_text())

    coll["title"] = text["title"]
    coll["description"] = text["description"]
    coll["license"] = meta["license"]
    coll["keywords"] = text["keywords"]
    coll["providers"] = [*meta["providers"], HOST_PROVIDER]
    coll["attribution"] = meta["attribution"]
    coll["table:columns"] = text["columns"]

    assets = coll["assets"]
    assets["data"]["title"] = text["data_title"]
    assets["data"]["description"] = text["data_description"]
    assets["pmtiles"]["title"] = text["pmtiles_title"]
    assets["pmtiles"]["description"] = text["pmtiles_description"]
    assets["thumbnail"]["description"] = text["thumbnail_description"]
    # style_asset also writes the description into the style file, so
    # the size and the checksum of each style asset can change.
    for style in text["styles"]:
        key = "style-" + style["file"].removesuffix(".json")
        assets[key] = styles_lib.style_asset(
            path.parent, style["file"], style["title"], style["default"],
            style["description"],
        )
    for src in meta.get("source_assets", []):
        asset = assets[src["key"]]
        asset["title"] = src["title"]
        if src.get("description"):
            asset["description"] = src["description"]

    # The link order is the order that lib.stac.write_collection writes.
    authored = [
        *(
            {"rel": src.get("rel", "related"), "href": src["href"],
             "type": src["type"], "title": src["title"],
             **({"description": src["description"]}
                if src.get("description") else {})}
            for src in meta.get("source_links", [])
        ),
        *meta.get("links", []),
    ]
    structural = [
        link for link in coll["links"]
        if link.get("rel") in ("root", "parent", "describedby", "agents")
    ]
    pmtiles_links = [
        {**link, "title": text["pmtiles_title"]}
        for link in coll["links"] if link.get("rel") == "pmtiles"
    ]
    coll["links"] = [
        *structural,
        {"rel": "via", "href": meta["source_page"], "type": "text/html",
         "title": f"{meta['source_name']} (original source)"},
        {"rel": "license", "href": meta["license_url"], "type": "text/html",
         "title": meta["license_title"]},
        *stac_lib.nav_contract_links(f"{cpath}/collection.json"),
        *authored,
        *pmtiles_links,
    ]
    path.write_text(json.dumps(coll, indent=2, ensure_ascii=False) + "\n")


def _write_docs(stats: dict, stamps: dict, tile_fields: list) -> None:
    """Write README.md and AGENTS.md."""
    readme_lib.write_readme(
        SUB_CATALOG, COLLECTION_ID, _readme_body(stats, stamps),
    )
    (COLL_DIR / "AGENTS.md").write_text(
        _agents_md(stats, stamps, tile_fields)
    )


def _measure_common(con, stamps: dict) -> dict:
    """Measure the facts that the docs state about the GeoParquet file.

    ``con`` has the view ``t`` over the file.
    """
    def one(sql: str):
        return con.execute(sql).fetchone()[0]

    def rows(sql: str) -> list:
        return con.execute(sql).fetchall()

    county_diff = {
        "agree": one(
            "SELECT count(*) FROM t WHERE county_fips_ipeds = county_geoid"
        ),
        "disagree": one(
            "SELECT count(*) FROM t WHERE county_fips_ipeds != county_geoid"
        ),
        "ipeds_only": one(
            "SELECT count(*) FROM t WHERE county_fips_ipeds IS NOT NULL "
            "AND county_geoid IS NULL"
        ),
        "spatial_only": one(
            "SELECT count(*) FROM t WHERE county_fips_ipeds IS NULL "
            "AND county_geoid IS NOT NULL"
        ),
    }
    value_lists = {
        column: rows(
            f"SELECT {column}_code, {column}, count(*) FROM t "
            "GROUP BY 1, 2 ORDER BY 1 NULLS LAST"
        )
        for column in DECODED_COLUMNS
    }
    return {
        "n_total": one("SELECT count(*) FROM t"),
        "n_unitid": one("SELECT count(DISTINCT unitid) FROM t"),
        "control_counts": rows(
            "SELECT control, count(*) c FROM t GROUP BY 1 ORDER BY c DESC, 1"
        ),
        "tier_counts": rows(
            "SELECT carnegie_research_tier, count(*) FROM t "
            "WHERE carnegie_research_tier IS NOT NULL GROUP BY 1 ORDER BY 1"
        ),
        "value_lists": value_lists,
        # The codes below zero are the dictionary codes for a missing value.
        "missing_codes": [
            (column, code, label, n)
            for column in DECODED_COLUMNS
            for code, label, n in value_lists[column]
            if code is not None and code < 0
        ],
        "sector_special": rows(
            "SELECT sector_code, sector, count(*) FROM t "
            "WHERE sector_code IN (0, 99) GROUP BY 1, 2 ORDER BY 1"
        ),
        "n_cbsa_null": one("SELECT count(*) FROM t WHERE cbsa_geoid IS NULL"),
        "n_cbsa_differ": one(
            "SELECT count(*) FROM t "
            "WHERE (cbsa_geoid IS NULL) != (cbsa_type_code < 0)"
        ),
        "null_county": rows(
            "SELECT institution_name, city, state FROM t "
            "WHERE county_geoid IS NULL ORDER BY 1"
        ),
        "n_states": one("SELECT count(DISTINCT state) FROM t"),
        "title_iv": con.execute(
            "SELECT count(*) FILTER (WHERE title_iv_participant), "
            "count(*) FILTER (WHERE NOT title_iv_participant) FROM t"
        ).fetchone(),
        "n_hbcu": one("SELECT count(*) FROM t WHERE hbcu"),
        "n_tribal": one("SELECT count(*) FROM t WHERE tribal_college"),
        "n_closed": one("SELECT count(*) FROM t WHERE NOT is_active_cycle"),
        "n_no_coords": one("SELECT count(*) FROM t WHERE geometry IS NULL"),
        "n_enroll": one(
            "SELECT count(*) FROM t WHERE enrollment_12mo_total IS NOT NULL"
        ),
        "n_prior": one(
            "SELECT count(*) FROM t "
            "WHERE enrollment_12mo_total_5yr_prior IS NOT NULL"
        ),
        "n_gr": one(
            "SELECT count(*) FROM t WHERE grad_rate_150pct IS NOT NULL"
        ),
        "n_grad_cohort": one(
            "SELECT count(*) FROM t WHERE grad_cohort_adjusted IS NOT NULL"
        ),
        "n_cohort_zero": one(
            "SELECT count(*) FROM t WHERE grad_cohort_adjusted = 0"
        ),
        "n_completions": one(
            "SELECT count(*) FROM t WHERE completions_total IS NOT NULL"
        ),
        "county_diff": county_diff,
        "tiger_vintage": stamps["ipeds:county_spatial_join"]["tiger_vintage"],
        "bbox": con.execute(
            "SELECT min(ST_X(geometry)), min(ST_Y(geometry)), "
            "max(ST_X(geometry)), max(ST_Y(geometry)) FROM t "
            "WHERE geometry IS NOT NULL"
        ).fetchone(),
        "top_enroll": rows(
            "SELECT institution_name, state, enrollment_12mo_total FROM t "
            "WHERE enrollment_12mo_total IS NOT NULL "
            "ORDER BY enrollment_12mo_total DESC, 1 LIMIT 5"
        ),
        "top_grad": rows(
            "SELECT institution_name, state, grad_rate_150pct FROM t "
            "WHERE grad_rate_150pct IS NOT NULL AND grad_cohort_adjusted >= 100 "
            "ORDER BY grad_rate_150pct DESC, 1 LIMIT 5"
        ),
    }


# --- build ----------------------------------------------------------------
def build() -> None:
    log(COLLECTION_ID, f"building IPEDS institutions: HD{HD_YEAR} directory, "
        f"EFFY{EFFY_YEAR} enrollment, EFFY{EFFY_PRIOR_YEAR} prior enrollment, "
        f"GR{GR_YEAR} graduation rates, C{C_YEAR}_A completions")

    check_dictionary_quotes()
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
        (merged["longitude"].isna() | merged["latitude"].isna()).sum()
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

    # The default style is sector.json. collection.json does not exist
    # at this point, so the call gives the style path.
    thumb_lib.render_thumbnail(
        COLL_DIR / "styles" / "sector.json", data_path, COLL_DIR / "thumbnail.png",
    )

    stamps = {
        "ipeds:hd_vintage": HD_YEAR,
        "ipeds:effy_vintage": EFFY_YEAR,
        "ipeds:effy_prior_vintage": EFFY_PRIOR_YEAR,
        "ipeds:gr_vintage": GR_YEAR,
        "ipeds:completions_vintage": C_YEAR,
        "ipeds:dictionary_titles": dictionary_titles(),
        "ipeds:county_spatial_join": sj_report,
        "ipeds:cipcode99_check": cipcode99_check,
        "ipeds:extracted": now_iso(),
    }
    stats_rows = _measure_common(con, stamps)
    stamps["ipeds:county_fips_vs_geoid"] = stats_rows["county_diff"]
    temporal = (
        f"{EFFY_YEAR - 1}-07-01T00:00:00Z", f"{EFFY_YEAR}-06-30T00:00:00Z",
    )
    tile_fields = _tile_fields(pmtiles_path)

    stac_lib.write_collection(
        sub_catalog=SUB_CATALOG,
        collection_id=COLLECTION_ID,
        bbox=list(stats_rows["bbox"]),
        temporal=temporal,
        row_count=stats_rows["n_total"],
        data_path=data_path,
        pmtiles_path=pmtiles_path,
        extra_fields=stamps,
        **_collection_text(stats_rows, stamps, tile_fields),
    )

    _write_docs(stats_rows, {**stamps, "temporal": temporal}, tile_fields)

    touched = stac_lib.regenerate_links()
    log(COLLECTION_ID, f"regenerated child links in {len(touched)} catalog.json file(s)")
    touched_docs = stac_lib.regenerate_catalog_docs()
    log(COLLECTION_ID, f"regenerated collections tables in {len(touched_docs)} README(s)")
    con.close()
    log(COLLECTION_ID, "build complete")


# --- collection.json text ---------------------------------------------------
def _collection_text(s: dict, stamps: dict, tile_fields: list) -> dict:
    """Return the generated text of collection.json.

    The keys are argument names of ``lib.stac.write_collection``. The
    build path gives them to that function. The docs path gives them to
    ``_refresh_collection_text``. The two paths write the same text.
    """
    return {
        "title": TITLE,
        "description": _description(s),
        "keywords": [
            "education", "colleges", "universities", "higher education",
            "IPEDS", "enrollment", "graduation rate", "completions",
            "Carnegie classification", "student aid",
        ],
        "columns": _table_columns(s),
        "data_title": f"{TITLE}, GeoParquet (points)",
        "data_description": (
            f"One row for each institution in the IPEDS directory file "
            f"HD{HD_YEAR}, with 12-month enrollment, completions and "
            "graduation-rate columns and a point geometry in OGC:CRS84. "
            "See AGENTS.md for tested queries."
        ),
        "pmtiles_title": f"{TITLE}, PMTiles (layer: institutions)",
        "pmtiles_description": (
            "Vector tiles of the same points. The layer `institutions` has "
            f"{len(tile_fields)} attributes: {', '.join(tile_fields)}."
        ),
        "thumbnail_description": (
            "Preview rendered from the default Sector style, one dot for "
            "each institution, colored by `control`."
        ),
        "styles": [
            {"file": "sector.json", "title": "Sector", "default": True,
             "description": (
                 "Circles colored by `control` and sized by "
                 "`enrollment_12mo_total`."
             )},
            {"file": "research-universities.json",
             "title": "Research universities (R1/R2)", "default": False,
             "description": (
                 "Institutions where `carnegie_research_tier` is R1 or R2, "
                 "sized by `enrollment_12mo_total`."
             )},
            {"file": "enrollment.json", "title": "12-month enrollment",
             "default": False, "description": (
                 "Circles in one color, sized by `enrollment_12mo_total`."
             )},
            {"file": "graduation-rate.json",
             "title": "Graduation rate (150% of normal time)",
             "default": False, "description": (
                 "Circles colored by `grad_rate_150pct` on a sequential "
                 "ramp. A grey layer shows the institutions where the rate "
                 "is NULL."
             )},
            {"file": "enrollment-change.json",
             "title": "5-year enrollment change", "default": False,
             "description": (
                 "Circles colored by `enrollment_12mo_change_5yr_pct` on a "
                 "diverging ramp with its center at zero. A grey layer "
                 "shows the institutions where the value is NULL."
             )},
        ],
    }


def _description(s: dict) -> str:
    body = (
        "Postsecondary institutions from the IPEDS directory file "
        f"HD{HD_YEAR}: {s['n_total']:,} rows, one for each institution in "
        "the file, as points with location, sector, Carnegie "
        "classification, 12-month enrollment, completions and a "
        "graduation rate. The builder joins five IPEDS files on UNITID, "
        "and the files have different collection years. "
        f"{s['n_enroll']:,} rows have a 12-month enrollment value, "
        f"{s['n_grad_cohort']:,} a graduation-rate cohort, "
        f"{s['n_gr']:,} a graduation rate and {s['n_completions']:,} a "
        "completions total. `title_iv_participant` is true on "
        f"{s['title_iv'][0]:,} rows. The [AGENTS.md](AGENTS.md) guide "
        "lists the source file of each column, the keys and the codes for "
        "missing values."
    )
    return meta_lib.render_description(
        meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID), body,
    )


# --- README body ------------------------------------------------------------
def _data_url() -> str:
    return (
        "https://data.source.coop/portolan-mirrors/us-federal-data/"
        f"{SUB_CATALOG}/{COLLECTION_ID}/{COLLECTION_ID}.parquet"
    )


def _null_county_text(s: dict) -> str:
    """Name the institutions that have no county_geoid."""
    return ", ".join(
        f"{name} ({city}, {state})" for name, city, state in s["null_county"]
    )


def _readme_body(s: dict, stamps: dict) -> str:
    data_url = _data_url()
    total = s["n_total"]
    row_count_check = readme_lib.claim_check(
        "ipeds-row-count",
        f"SELECT count(*) AS n FROM read_parquet('{data_url}') "
        f"HAVING n != {total};",
    )
    control_check = readme_lib.claim_check(
        "ipeds-control-counts",
        "SELECT control, count(*) AS n FROM read_parquet('"
        f"{data_url}') GROUP BY control HAVING (control, n) NOT IN ("
        + ", ".join(
            "('" + label.replace("'", "''") + f"', {n})"
            for label, n in s["control_counts"]
        ) + ");",
    )
    grad_null_check = readme_lib.claim_check(
        "ipeds-grad-rate-null-not-zero",
        "SELECT unitid, grad_cohort_completers_150pct, grad_rate_150pct FROM "
        f"read_parquet('{data_url}') WHERE grad_cohort_completers_150pct IS "
        "NULL AND grad_rate_150pct IS NOT NULL LIMIT 10;",
    )
    null_county_check = readme_lib.claim_check(
        "ipeds-null-county",
        f"SELECT count(*) AS n FROM read_parquet('{data_url}') WHERE "
        f"county_geoid IS NULL HAVING n != {len(s['null_county'])};",
    )
    control_rows = "\n".join(
        f"| `{label}` | {n:,} |" for label, n in s["control_counts"]
    )
    tier_rows = "\n".join(f"| {t} | {n:,} |" for t, n in s["tier_counts"])
    top_enroll_rows = "\n".join(
        f"| {name} | {state} | {n:,} |" for name, state, n in s["top_enroll"]
    )
    bbox = s["bbox"]
    return f"""
Postsecondary institutions from the directory file `HD{HD_YEAR}` of
[IPEDS](https://nces.ed.gov/ipeds/use-the-data): **{total:,} rows**, one
for each institution in the file, as points. The dictionary of the file
says: "{HD_UNIVERSE_QUOTE}" Each row has location, sector, Carnegie
classification, 12-month enrollment, completions and a graduation rate.
The builder joins five IPEDS files on `UNITID`, and the files have
different collection years. [AGENTS.md](AGENTS.md#source-files-and-years)
lists the file of each column.
{row_count_check}

## What a row is

One row for each institution in `HD{HD_YEAR}`. Rows by `control`:

| `control` | Rows |
|---|---:|
{control_rows}
{control_check}

`{{Not available}}` is a dictionary label, and the braces are part of the
value. [AGENTS.md](AGENTS.md#codes-for-missing-values) lists each such
label.

Rows by `carnegie_research_tier`, for the rows where it is not NULL:

| Tier | Rows |
|---|---:|
{tier_rows}

## Coverage

- {s['n_enroll']:,} rows have an `enrollment_12mo_total`,
  {s['n_grad_cohort']:,} a `grad_cohort_adjusted`, {s['n_gr']:,} a
  `grad_rate_150pct` and {s['n_completions']:,} a `completions_total`.
- The measured extent is
  [{bbox[0]:.4f}, {bbox[1]:.4f}, {bbox[2]:.4f}, {bbox[3]:.4f}] (longitude,
  latitude).
- `county_geoid` is NULL for {_null_county_text(s)}.
  [AGENTS.md](AGENTS.md#county-columns) compares `county_geoid` with
  `county_fips_ipeds`.
- The [Schema](#schema) section gives the row counts of the flag columns
  and of the NULL values.
{grad_null_check}
{null_county_check}

## Quick Start

The largest institutions by 12-month enrollment:

```sql
SELECT institution_name, state, enrollment_12mo_total
FROM read_parquet('{data_url}')
ORDER BY enrollment_12mo_total DESC NULLS LAST, institution_name
LIMIT 5;
```

Result:

| Institution | State | 12-month enrollment |
|---|---|---:|
{top_enroll_rows}

## Suggested uses

{meta_lib.render_suggested_uses(meta_lib.load_metadata(SUB_CATALOG, COLLECTION_ID))}

Other uses: a map of institutions by `control` or
`carnegie_research_tier`, a comparison of `grad_rate_150pct` between
sectors, and a count of institutions for each county with `county_geoid`.

## Limitations

- The columns do not have one year. The directory, the enrollment, the
  completions and the graduation-rate columns come from files of different
  collection years. See [AGENTS.md](AGENTS.md#source-files-and-years).
- `enrollment_12mo_total` is a 12-month count. The
  [NCES page on 12-month enrollment]({ENROLLMENT_PAGE_URL}), read on
  {PAGES_READ}, says: "{ENROLLMENT_PAGE_QUOTE}" Do not compare it with a
  count for one term.
""".strip()


# --- AGENTS.md --------------------------------------------------------------
def _source_file_rows(stamps: dict) -> str:
    titles = stamps["ipeds:dictionary_titles"]
    columns = {
        f"HD{HD_YEAR}": "directory, location, sector, Carnegie, CBSA, county",
        f"EFFY{EFFY_YEAR}": "`enrollment_12mo_total`, `enrollment_12mo_undergrad`, `enrollment_12mo_grad`",
        f"EFFY{EFFY_PRIOR_YEAR}": "`enrollment_12mo_total_5yr_prior`",
        f"GR{GR_YEAR}": "`grad_*`",
        f"C{C_YEAR}_A": "`completions_*`",
    }
    return "\n".join(
        f"| {columns[name]} | `{name}` | {titles[name]} |"
        for name in SOURCE_FILES
    )


def _tiger_catalog_url() -> str:
    return tiger_lib.tiger_base_url().rstrip("/") + "/catalog.json"


def _county_section(s: dict, stamps: dict) -> str:
    diff = s["county_diff"]
    both = diff["agree"] + diff["disagree"]
    join = stamps["ipeds:county_spatial_join"]
    if diff["disagree"] == 0:
        heading = "`county_fips_ipeds` and `county_geoid` agree"
        result = (
            f"The two columns are equal on all {both:,} rows that have "
            "both."
        )
    else:
        heading = "`county_fips_ipeds` and `county_geoid` do not always agree"
        result = (
            f"The two columns differ on {diff['disagree']:,} of the "
            f"{both:,} rows that have both."
        )
    check = readme_lib.claim_check(
        "ipeds-county-agreement",
        "SELECT count(*) FILTER (WHERE county_fips_ipeds = county_geoid) AS "
        "agree, count(*) FILTER (WHERE county_fips_ipeds != county_geoid) AS "
        "disagree, count(*) FILTER (WHERE county_fips_ipeds IS NOT NULL AND "
        "county_geoid IS NULL) AS ipeds_only, count(*) FILTER (WHERE "
        "county_fips_ipeds IS NULL AND county_geoid IS NOT NULL) AS "
        f"spatial_only FROM read_parquet('{_data_url()}') HAVING agree != "
        f"{diff['agree']} OR disagree != {diff['disagree']} OR ipeds_only != "
        f"{diff['ipeds_only']} OR spatial_only != {diff['spatial_only']};",
    )
    return f"""## County columns

### {heading}

`county_fips_ipeds` is COUNTYCD of `HD{HD_YEAR}`. The dictionary says:
"{COUNTYCD_QUOTE}" `county_geoid` is from a point-in-polygon join of the
institution point to the
[us-census-tiger]({_tiger_catalog_url()}) county polygons of TIGER
{join['tiger_vintage']}. {result}

| | Rows |
|---|---:|
| Both columns have a value, and the values are equal | {diff['agree']:,} |
| Both columns have a value, and the values differ | {diff['disagree']:,} |
| Only `county_fips_ipeds` has a value | {diff['ipeds_only']:,} |
| Only `county_geoid` has a value | {diff['spatial_only']:,} |
| Both columns are NULL | {len(s['null_county']) - diff['ipeds_only']:,} |
{check}

The rows where `county_geoid` is NULL: {_null_county_text(s)}. The build
measured {join['unmatched']['count']:,} points outside all county polygons.
`state_geoid` is also NULL on these rows.

Use `county_geoid` for a join to another collection. The
[catalog AGENTS.md](../../AGENTS.md) lists the collections in this catalog
that have a county GEOID.
"""


def _agents_md(s: dict, stamps: dict, tile_fields: list) -> str:
    data_url = _data_url()
    total = s["n_total"]
    check99 = stamps["ipeds:cipcode99_check"]
    start, end = (value[:10] for value in stamps["temporal"])
    n_no_cohort = total - s["n_grad_cohort"]
    n_no_rate = s["n_grad_cohort"] - s["n_gr"]
    missing_rows = "\n".join(
        f"| `{column}` | {code} | `{label}` | {n:,} |"
        for column, code, label, n in s["missing_codes"]
    )
    sector_rows = "\n".join(
        f"| `sector` | {code} | `{label}` | {n:,} |"
        for code, label, n in s["sector_special"]
    )
    missing_check = readme_lib.claim_check(
        "ipeds-missing-value-labels",
        "SELECT * FROM (SELECT "
        + ", ".join(
            f"count(*) FILTER (WHERE {column}_code = {code}) AS "
            f"{column}_{abs(code)}"
            for column, code, _, _ in s["missing_codes"]
        )
        + f" FROM read_parquet('{data_url}')) WHERE "
        + " OR ".join(
            f"{column}_{abs(code)} != {n}"
            for column, code, _, n in s["missing_codes"]
        ) + ";",
    )
    cbsa_check = readme_lib.claim_check(
        "ipeds-cbsa-null",
        "SELECT count(*) FILTER (WHERE cbsa_geoid IS NULL) AS n_null, "
        "count(*) FILTER (WHERE (cbsa_geoid IS NULL) != (cbsa_type_code < "
        f"0)) AS differ FROM read_parquet('{data_url}') HAVING n_null != "
        f"{s['n_cbsa_null']} OR differ != {s['n_cbsa_differ']};",
    )
    grad_check = readme_lib.claim_check(
        "ipeds-grad-cohort-counts",
        "SELECT count(*) FILTER (WHERE grad_cohort_adjusted IS NULL) AS "
        "no_cohort, count(*) FILTER (WHERE grad_cohort_adjusted IS NOT NULL "
        "AND grad_rate_150pct IS NULL) AS no_rate, count(*) FILTER (WHERE "
        "grad_cohort_adjusted = 0) AS zero FROM read_parquet('"
        f"{data_url}') HAVING no_cohort != {n_no_cohort} OR no_rate != "
        f"{n_no_rate} OR zero != {s['n_cohort_zero']};",
    )
    provisional = ""
    if PROVISIONAL_FILES == (
        f"EFFY{EFFY_YEAR + 1}", f"C{C_YEAR + 1}_A", f"GR{GR_YEAR + 1}",
    ):
        provisional = (
            f" On {PAGES_READ}, the dictionary title of each next file "
            f"({', '.join(f'`{name}`' for name in PROVISIONAL_FILES)}) had "
            "the status \"(Provisional release)\"."
        )
    top_grad_rows = "\n".join(
        f"| {name} | {state} | {rate} |" for name, state, rate in s["top_grad"]
    )
    text = f"""# Agent guide: {TITLE}

One row for each institution in the IPEDS directory file `HD{HD_YEAR}`.
The file is GeoParquet 1.1 with WKB points in OGC:CRS84, a `bbox` covering
column and zstd compression.

Data: `{data_url}`

## Keys

| Column | Use |
|---|---|
| `unitid` | UNITID of IPEDS. The builder joins the IPEDS files on it. The file has {s['n_unitid']:,} distinct values in {total:,} rows. |
| `opeid` | OPEID. The `HD{HD_YEAR}` dictionary describes it as "{OPEID_QUOTE}". It is not `unitid`. |
| `county_geoid` | County GEOID from a spatial join. See [County columns](#county-columns). |
| `state_geoid` | The first two characters of `county_geoid`. |
| `cbsa_geoid` | CBSA code from `HD{HD_YEAR}`. See [Codes for missing values](#codes-for-missing-values). |

## Source files and years

The columns come from five files of different collection years. The title
is from the Introduction sheet of the dictionary of each file.

| Columns | File | Dictionary title |
|---|---|---|
{_source_file_rows(stamps)}

Each zip but the `HD{HD_YEAR}` zip has a plain CSV and an `_rv` CSV. The
builder reads the `_rv` file. The dictionaries of `EFFY{EFFY_YEAR}`,
`GR{GR_YEAR}` and `C{C_YEAR}_A` each say: "{FINAL_RELEASE_QUOTE}"{provisional}

The temporal extent in collection.json is {start} to {end}. It is the
period of the enrollment and completions files. The `EFFY{EFFY_YEAR}`
dictionary says: "{EFFY_PERIOD_QUOTE}". The `C{C_YEAR}_A` dictionary says:
"{C_PERIOD_QUOTE}" The `GR{GR_YEAR}` dictionary gives
"{GR_STATUS_QUOTE}".

A row of `HD{HD_YEAR}` with no row in one of the other files has NULL in
the columns of that file. [README.md](README.md#coverage) gives the number
of rows with a value.

## Codes for missing values

The decoded text columns hold the dictionary label of each code. The
dictionary uses codes below zero with labels such as `{{Not available}}`.
The labels are text, not NULL. Rows with such a code in this file:

| Column | Code | Label | Rows |
|---|---:|---|---:|
{missing_rows}
{missing_check}

Use the `_code` column to exclude these rows, for example
`WHERE control_code > 0`. `sector` has two more labels with a code that
is not below zero:

| Column | Code | Label | Rows |
|---|---:|---|---:|
{sector_rows}

`cbsa_geoid` is NULL on {s['n_cbsa_null']:,} rows. The dictionary says:
"{CBSA_QUOTE}" Rows where `cbsa_geoid` is NULL and `cbsa_type_code` is not
below zero, or the reverse: {s['n_cbsa_differ']:,}.
{cbsa_check}

{_county_section(s, stamps)}
## Quirks a query will hit

- `EFFY{EFFY_PRIOR_YEAR}` has no EFFYALEV column. For
  `enrollment_12mo_total_5yr_prior` the builder reads the row with
  `EFFYLEV = 1` ('All students total') and `LSTUDY = 999` ('Generated
  total'). {s['n_prior']:,} rows have a value.
- The completions columns come from the rows with `CIPCODE = 99` and
  `MAJORNUM = 1`. The build compared the `CIPCODE = 99` row with the sum
  of the other `CIPCODE` rows for each `unitid` and `AWLEVEL`:
  {check99['groups_checked']:,} groups of
  {check99['institutions_checked']:,} institutions, with
  {check99['mismatches']:,} groups that differ.
  `ipeds:cipcode99_check` in [collection.json](collection.json) holds this
  result.
- `grad_rate_150pct` is NULL on {total - s['n_gr']:,} rows.
  {n_no_cohort:,} rows have no cohort (`grad_cohort_adjusted` is NULL).
  {n_no_rate:,} rows have a cohort and no rate. Rows with a cohort of 0:
  {s['n_cohort_zero']:,}. A NULL rate is not a rate of 0.
{grad_check}
- The value columns that the builder reads (EFYTOTLT, GRTOTLT and
  CTOTALT) each have an imputation flag column (XEYTOTLT, XGRTOTLT and
  XCTOTALT). The dictionaries label the flag `H` as
  "{IMPUTATION_H_QUOTE}". The builder writes NULL for a value with the
  flag `H`. The file does not have the flag columns.
- The geometry is in degrees. Use `ST_Distance_Sphere` for a distance in
  meters, as in the recipe below.

## Recipes

The highest graduation rates for cohorts of 100 or more:

```sql
SELECT institution_name, state, grad_rate_150pct
FROM read_parquet('{data_url}')
WHERE grad_rate_150pct IS NOT NULL AND grad_cohort_adjusted >= 100
ORDER BY grad_rate_150pct DESC, institution_name
LIMIT 5;
```

Result:

| Institution | State | Graduation rate (%) |
|---|---|---:|
{top_grad_rows}

Institutions by `control` and research tier, without the rows that have a
code for a missing value:

```sql
SELECT control, carnegie_research_tier, count(*) AS n
FROM read_parquet('{data_url}')
WHERE control_code > 0
GROUP BY control, carnegie_research_tier
ORDER BY n DESC;
```

The largest five-year enrollment changes:

```sql
SELECT institution_name, state, enrollment_12mo_total,
       enrollment_12mo_total_5yr_prior, enrollment_12mo_change_5yr_pct
FROM read_parquet('{data_url}')
WHERE enrollment_12mo_change_5yr_pct IS NOT NULL
ORDER BY enrollment_12mo_change_5yr_pct DESC
LIMIT 10;
```

Institutions within 50 km of a point. The `bbox` filter comes first, so
DuckDB reads only the row groups near the point:

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT institution_name, state,
       round(ST_Distance_Sphere(geometry, ST_Point(-71.0589, 42.3601)) / 1000, 1) AS km
FROM read_parquet('{data_url}')
WHERE bbox.xmin BETWEEN -73 AND -69 AND bbox.ymin BETWEEN 41 AND 44
  AND ST_Distance_Sphere(geometry, ST_Point(-71.0589, 42.3601)) < 50000
ORDER BY km;
```

Institutions for each county:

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

`tools/build_ipeds.py` reads the five files of the
[Source files](#source-files-and-years) table. It decodes the coded
`HD{HD_YEAR}` columns with the Frequencies sheet of the dictionary, makes
one row for each institution from the rows of the EFFY, GR and C files,
computes the derived columns, makes the point from LONGITUD and LATITUDE,
and sorts the rows with `gpio sort hilbert`.

The PMTiles layer is `institutions`. It has {len(tile_fields)}
attributes: {", ".join(f"`{f}`" for f in tile_fields)}.
"""
    return text.strip() + "\n"


if __name__ == "__main__":
    import sys

    if "--docs-only" in sys.argv:
        docs()
    else:
        build()
