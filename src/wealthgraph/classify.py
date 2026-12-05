"""Rule-based issuer classifier: operating | fund | spv | shell_holding.

Ordered rules, first match wins, every decision carries a `reason` and a `confidence`.
Rule order encodes the tie-breaks in data/labels/LABELLING_RULE.md:
  1. single-deal evidence beats generic fund evidence (SPVs also tick "Pooled Investment Fund" + 3(c)(1));
  2. multi-deal fund / manager evidence;
  3. holding/shell evidence;
  4. operating is the residual, high confidence only with positive operating evidence.

Every rule was derived from the 250 non-test issuers (dev set + pool); the example in each comment
is from that pool, never from the 50-issuer test set (DECISIONS.md D9, E2).
"""
from __future__ import annotations

import re

import pandas as pd

from .config import PROCESSED

POOLED = "Pooled Investment Fund"
REAL_ESTATE = {"Commercial", "Residential", "Other Real Estate", "REITS and Finance", "Construction"}
OPERATING_INDUSTRIES = {
    "Other Technology", "Biotechnology", "Pharmaceuticals", "Other Health Care", "Health Insurance",
    "Hospitals and Physicians", "Medical Devices", "Telecommunications", "Computers", "Retailing",
    "Restaurants", "Manufacturing", "Agriculture", "Business Services", "Energy Conservation",
    "Environmental Services", "Electric Utilities", "Other Energy", "Coal Mining", "Airlines and Airports",
    "Lodging and Conventions", "Tourism and Travel Services", "Other Travel", "Commercial Banking",
    "Insurance", "Investment Banking", "Other Banking and Financial Services",
}


def _rx(p: str) -> re.Pattern:
    return re.compile(p, re.I)


# Single-deal / syndicate evidence (rule family S)
RX_SERIES = _rx(r"\ba\s+series\s+of\b|\bseries\s+(of|interests)\b|\s-\s*series\s+\w+|\bseries\s+[A-Z]?\d+\b")
RX_SPV = _rx(r"\bspvs?\b|\bspv\d+\b")             # "Blitz SPV II, LLC", "Steel Atlas SPV8 a Series of CGF2026 LLC"
RX_COINVEST = _rx(r"\bco-?invest(ment)?\b|\bcoinvest\b|\bsidecar\b")  # "Resurgens III Co-Invest A, L.P."
RX_TENDER = _rx(r"\btender\b")                     # "SpaceX Tender Dec 2025 a Series of CGF2021 LLC"
RX_INVESTORS_VEHICLE = _rx(r"\binvestors?,?\s+(llc|lp|l\.p\.)|\binvestments?,?\s+(llc|lp)\b|\binvestment,?\s+lp\b")
RX_STREET_ADDRESS = _rx(r"^\d{2,6}\s+[A-Za-z]")    # "151 N Chestnut Holdings LLC", "200 IRVING HILL LLC"
RX_DST = _rx(r"\bdst\b|statutory trust")           # "Origin Nona, DST"

# Fund / manager evidence (rule family F)
RX_FUND = _rx(r"\bfunds?\b|\bmaster\b|\bfeeder\b|\boffshore\b|\bparallel\b|\bsub-fund\b|\bportfolio\b|\bblocker\b|\bspc\b|\bsma\b")
RX_MANAGER = _rx(r"\bmanagement\b|\badvis[eo]rs?\b|\bgp\b|\bgeneral partner\b|\basset management\b")
RX_PROGRAM = _rx(r"\bprogram\b|\bincentive\b")

# Holding / shell evidence (rule family H)
RX_HOLDING = _rx(r"\bholdings?\b|\bholdco\b|\btopco\b|\bparent\b|\baggregator\b|\bacquisition\s+(corp|co|company|inc)\b|\bblank check\b")
RX_BANK_HOLDING = _rx(r"\bbancorp\b|\bbancshares\b|\bfinancial (corp|inc)|\bbank\b")  # "Orange County Bancorp, Inc."


def _exempt(row) -> set[str]:
    return set(str(row.exemptions).split(";")) if isinstance(row.exemptions, str) else set()


def classify_row(row, has_exec: bool = True) -> tuple[str, str, str]:
    """Return (label, confidence, reason)."""
    name = str(row.entity_name or "")
    ind = row.industry_group if isinstance(row.industry_group, str) else ""
    ftype = row.investment_fund_type if isinstance(row.investment_fund_type, str) else ""
    ex = _exempt(row)
    has_3c = bool({"3C", "3C.1", "3C.7"} & ex)
    hedge = ftype == "Hedge Fund"

    # --- S: single-deal evidence first ---------------------------------------------------------
    if RX_SPV.search(name):
        return "spv", "high", "S1 name contains SPV"
    if RX_TENDER.search(name):
        return "spv", "high", "S2 tender-offer vehicle for one company"
    if RX_SERIES.search(name):
        if hedge:  # "AQR Flex 1 Series LLC - Series L4", "Seven Bridges ... Series Interests of the SALI Multi-Series Fund"
            return "fund", "low", "S3x series vehicle but hedge-fund type: treated as multi-asset fund"
        return "spv", "high" if (ind == POOLED or has_3c) else "low", \
            "S3 'a series of' platform vehicle (one series per deal, e.g. '... a Series of CGF2021 LLC')"
    if RX_COINVEST.search(name):
        if hedge or RX_PROGRAM.search(name):  # "Investcorp Employee Co-Investment Program", "BASSWOOD CO-INVESTMENT PARTNERS" (hedge)
            return "fund", "low", "S4x co-invest name but program/hedge-fund: multi-deal"
        return "spv", "high", "S4 co-invest / sidecar vehicle (single deal)"
    if ind in REAL_ESTATE or RX_DST.search(name):
        if RX_FUND.search(name) or "reit" in name.lower():  # "Midloch Value Fund III", "Driftwood ... Portfolio, LP"
            return "fund", "low", "S5x real estate with fund/portfolio/REIT name: multi-asset"
        if RX_DST.search(name) or RX_STREET_ADDRESS.search(name) or row.entity_type in ("Limited Liability Company", "Limited Partnership", "Other", "Business Trust"):
            # "4PT Jackson 1, LLC", "Roers Eden Prairie Apartments LLC", "Origin Nona, DST"
            return "spv", "low", "S5 real-estate LLC/LP/DST without fund name: assumed single-asset vehicle"
    if RX_STREET_ADDRESS.search(name) and not RX_FUND.search(name) and ind != POOLED:
        # ind != POOLED: dev issuer "1315 Capital Emerging Growth & Buyout II, L.P." is a PE fund (E3)
        return "spv", "low", "S6 name is a street address: single-property vehicle"
    if RX_INVESTORS_VEHICLE.search(name) and not RX_FUND.search(name):
        # "MJS Investors LLC", "JPB-ML Investors, LLC", "BMP II Meal Prep Sunday Investment, LP"
        return "spv", "low", "S7 '<X> Investors/Investment LLC/LP' with no fund name: single-deal investor vehicle"

    # --- F: multi-deal fund / manager --------------------------------------------------------
    if ind == POOLED:
        conf = "high" if (has_3c or ftype) else "low"
        return "fund", conf, f"F1 Pooled Investment Fund ({ftype or 'type n/a'}) with no single-deal evidence"
    if RX_FUND.search(name):  # "Primada Capital Early Stage Fund I, LLC", "USEDC 2026 Drilling Fund 2 LP"
        return "fund", "low", "F2 fund/master/feeder token in name outside Pooled Investment Fund industry"
    if RX_MANAGER.search(name) and ind in ("", "Other", "Investing", "Other Banking and Financial Services"):
        return "fund", "low", "F3 manager/adviser/GP entity"
    if has_3c and ind in ("Other", "Investing", ""):
        return "fund", "low", "F4 claims 3(c) investment-company exclusion in non-operating industry"
    if ind == "Investing":  # "AstroX"? industry 'Investing' is self-described investment activity
        return "fund", "low", "F5 industry group 'Investing'"

    # --- H: holding / shell ------------------------------------------------------------------
    if RX_BANK_HOLDING.search(name):
        return "operating", "high", "O1 bank holding company (holds an operating bank)"
    if RX_HOLDING.search(name):
        conf = "low" if ind in OPERATING_INDUSTRIES else "high"
        return "shell_holding", conf, "H1 holding/aggregator/acquisition token in name"
    if ind == "Other" and str(row.revenue_range) == "No Revenues" and (row.n_investors or 0) == 0:
        return "shell_holding", "low", "H2 industry 'Other', no revenues, no investors yet"

    # --- O: operating residual ---------------------------------------------------------------
    positive = []
    if ind in OPERATING_INDUSTRIES:
        positive.append(f"industry={ind}")
    if row.entity_type == "Corporation":
        positive.append("corporation")
    if isinstance(row.revenue_range, str) and row.revenue_range.startswith("$"):
        positive.append("discloses revenue range")
    if has_exec:
        positive.append("named executive officer")
    conf = "high" if len(positive) >= 3 or (len(positive) >= 2 and has_exec) else "low"
    if not has_exec:
        conf = "low"  # no named individual executive: a vehicle run by entities is more likely
    return "operating", conf, "O2 no vehicle evidence; operating signals: " + (", ".join(positive) or "none")


def classify(df: pd.DataFrame, persons: pd.DataFrame | None = None) -> pd.DataFrame:
    out = df[["cik", "entity_name"]].copy()
    execs: set[str] = set()
    if persons is not None and len(persons):
        m = persons.is_individual.astype(bool) & persons.relationships.fillna("").str.contains("Executive Officer")
        execs = set(persons[m].accession)
    res = [classify_row(r, r.accession in execs) for r in df.itertuples()]
    out["pred"], out["confidence"], out["reason"] = zip(*res) if res else ([], [], [])
    return out


def run() -> pd.DataFrame:
    issuers = pd.read_csv(PROCESSED / "issuers.csv", dtype={"cik": str})
    persons = pd.read_csv(PROCESSED / "related_persons.csv", dtype={"cik": str})
    pred = classify(issuers, persons)
    pred.to_csv(PROCESSED / "classified_issuers.csv", index=False)
    print("[classify]", pred.pred.value_counts().to_dict(), "| low-confidence:", int((pred.confidence == "low").sum()))
    return pred
