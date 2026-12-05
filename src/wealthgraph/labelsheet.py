"""Draw the blind test set (50 unique legal issuers) and a small dev set (15), and write an evidence
sheet for hand labelling. The sheet deliberately contains NO classifier output (DECISIONS.md D9).

If data/labels/labelled_50.csv already exists it is never overwritten: the submitted labels are
an input to the offline run, not an output.
"""
from __future__ import annotations

import random

import pandas as pd

from .config import LABELS, N_DEV_ISSUERS, N_TEST_ISSUERS, PROCESSED, SEED

EDGAR_COMPANY = "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}&type=D"


def issuers_from_sample(filings: pd.DataFrame) -> pd.DataFrame:
    """One row per legal issuer (primary-issuer CIK): its most recent filing in the sample."""
    f = filings.sort_values(["cik", "date_filed", "accession"])
    return f.groupby("cik", as_index=False).tail(1).reset_index(drop=True)


def split_issuers(ciks: list[str], seed: int = SEED) -> tuple[list[str], list[str]]:
    rng = random.Random(seed + 1)
    pool = sorted(ciks)
    test = sorted(rng.sample(pool, N_TEST_ISSUERS))
    rest = sorted(set(pool) - set(test))
    dev = sorted(rng.sample(rest, N_DEV_ISSUERS))
    return test, dev


def persons_summary(persons: pd.DataFrame, accession: str) -> str:
    p = persons[persons.accession == accession]
    parts = []
    for r in p.itertuples():
        name = " ".join(str(x) for x in (r.first_name, r.middle_name, r.last_name) if isinstance(x, str))
        clar = f" [{r.clarification}]" if isinstance(r.clarification, str) else ""
        parts.append(f"{name} ({r.relationships}){clar}")
    return " | ".join(parts)


def run() -> None:
    filings = pd.read_csv(PROCESSED / "filings.csv", dtype={"cik": str})
    persons = pd.read_csv(PROCESSED / "related_persons.csv", dtype={"cik": str})
    issuers = issuers_from_sample(filings)
    issuers.to_csv(PROCESSED / "issuers.csv", index=False)
    test, dev = split_issuers(issuers.cik.tolist())
    pd.DataFrame({"cik": test, "split": "test"}).pipe(
        lambda d: pd.concat([d, pd.DataFrame({"cik": dev, "split": "dev"})])
    ).to_csv(PROCESSED / "splits.csv", index=False)

    cols = ["cik", "entity_name", "entity_type", "entity_type_other", "jurisdiction_of_inc", "hq_city", "hq_state",
            "year_of_inc", "industry_group", "investment_fund_type", "exemptions", "revenue_range", "nav_range",
            "sec_equity", "sec_debt", "sec_pooled_fund", "sec_option", "sec_other_desc", "total_offering_raw",
            "total_amount_sold", "n_investors", "min_investment", "more_than_one_year", "previous_names",
            "co_issuer_names", "sales_recipient_names", "date_filed", "filing_index_url"]
    for split, ciks in (("test", test), ("dev", dev)):
        sheet = issuers[issuers.cik.isin(ciks)][cols].copy()
        sheet["related_persons"] = [persons_summary(persons, a) for a in issuers[issuers.cik.isin(ciks)].accession]
        sheet["edgar_company_url"] = sheet.cik.map(lambda c: EDGAR_COMPANY.format(cik=c))
        for c in ("label", "label_confidence", "evidence_url", "label_note"):
            sheet[c] = ""
        out = LABELS / f"evidence_sheet_{split}.csv"
        LABELS.mkdir(parents=True, exist_ok=True)
        sheet.to_csv(out, index=False)
    print(f"[labelsheet] issuers={len(issuers)} test={len(test)} dev={len(dev)} -> data/labels/evidence_sheet_*.csv")
