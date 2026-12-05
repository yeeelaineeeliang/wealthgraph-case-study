"""Fetch and parse Form D primary_doc.xml for each sampled accession.

Parsing is tag-name based with defaults: a missing tag becomes None and is counted in
data/processed/formd_missing_fields.csv instead of raising, so a schema change degrades
gracefully and visibly (README: "what breaks first").
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from collections import Counter

import pandas as pd

from .config import PROCESSED
from .http import Client, log_failure

DOC_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/primary_doc.xml"
FILING_INDEX_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/"

# Tokens that mark a related-person "name" as an organisation rather than an individual (D4).
ORG_TOKENS = re.compile(
    r"\b(llc|l\.l\.c|lp|l\.p|llp|inc|incorporated|corp|corporation|co|company|ltd|limited|gmbh|"
    r"plc|trust|fund|partners|partnership|capital|management|advisors|advisers|holdings|group|"
    r"ventures|gp|associates|bank|foundation|s\.a|sa|ag|bv|n\.a)\b\.?", re.I)
PLACEHOLDER = {"", "n/a", ".n/a", "n.a", "none", "(none)", "[none]", "-", "--", "*", "not applicable", "."}
# "NA" is a placeholder only in the first-name field: as a surname it is a real Korean name
# (found: "Nari Na", Executive Officer, was excluded by the first version; DECISIONS.md E4).
FIRST_NAME_ONLY_PLACEHOLDER = {"na"}


def _strip_ns(root: ET.Element) -> ET.Element:
    for el in root.iter():
        if "}" in el.tag:
            el.tag = el.tag.split("}", 1)[1]
    return root


def _t(el: ET.Element | None, path: str) -> str | None:
    if el is None:
        return None
    found = el.find(path)
    if found is None or found.text is None:
        return None
    v = found.text.strip()
    return v or None


def _num(v: str | None) -> float | None:
    if v is None:
        return None
    try:
        return float(v.replace(",", ""))
    except ValueError:
        return None  # e.g. "Indefinite"


def is_individual(first: str | None, last: str | None) -> bool:
    """A related person counts as a named individual only if it has a real first name and the
    full name carries no organisation token. Conservative by design: 'N/A 0x Limited' -> False."""
    f = (first or "").strip()
    l = (last or "").strip()
    if f.lower() in PLACEHOLDER | FIRST_NAME_ONLY_PLACEHOLDER or l.lower() in PLACEHOLDER:
        return False
    return not ORG_TOKENS.search(f"{f} {l}")


def parse(xml_text: str, accession: str, cik_hint: str) -> dict:
    root = _strip_ns(ET.fromstring(xml_text))
    pi = root.find("primaryIssuer")
    od = root.find("offeringData")
    exemptions = [e.text.strip() for e in root.iterfind("offeringData/federalExemptionsExclusions/item") if e.text]
    sec_types = {c.tag: (c.text or "").strip() for c in (od.find("typesOfSecuritiesOffered") if od is not None and od.find("typesOfSecuritiesOffered") is not None else [])}
    co_issuers = root.findall("issuerList/issuer")
    filing = {
        "accession": accession,
        "submission_type": _t(root, "submissionType"),
        "cik": (_t(pi, "cik") or cik_hint).lstrip("0"),
        "entity_name": _t(pi, "entityName"),
        "jurisdiction_of_inc": _t(pi, "jurisdictionOfInc"),
        "hq_state": _t(pi, "issuerAddress/stateOrCountry"),
        "hq_state_desc": _t(pi, "issuerAddress/stateOrCountryDescription"),
        "hq_city": _t(pi, "issuerAddress/city"),
        "hq_street1": _t(pi, "issuerAddress/street1"),
        "entity_type": _t(pi, "entityType"),
        "entity_type_other": _t(pi, "entityTypeOtherDesc"),
        "year_of_inc": _t(pi, "yearOfInc/value"),
        "over_five_years": _t(pi, "yearOfInc/overFiveYears"),
        "previous_names": "; ".join(v.text.strip() for v in pi.iterfind("issuerPreviousNameList/value") if v.text and v.text.strip() != "None") if pi is not None else None,
        "is_joint_filing": len(co_issuers) > 0,
        "n_co_issuers": len(co_issuers),
        "co_issuer_names": "; ".join(filter(None, (_t(c, "entityName") for c in co_issuers))) or None,
        "industry_group": _t(od, "industryGroup/industryGroupType"),
        "investment_fund_type": _t(od, "industryGroup/investmentFundInfo/investmentFundType"),
        "is_40_act": _t(od, "industryGroup/investmentFundInfo/is40Act"),
        "revenue_range": _t(od, "issuerSize/revenueRange"),
        "nav_range": _t(od, "issuerSize/aggregateNetAssetValueRange"),
        "exemptions": ";".join(exemptions) or None,
        "is_amendment": _t(od, "typeOfFiling/newOrAmendment/isAmendment"),
        "previous_accession": _t(od, "typeOfFiling/newOrAmendment/previousAccessionNumber"),
        "date_of_first_sale": _t(od, "typeOfFiling/dateOfFirstSale/value"),
        "first_sale_yet_to_occur": _t(od, "typeOfFiling/dateOfFirstSale/yetToOccur"),
        "more_than_one_year": _t(od, "durationOfOffering/moreThanOneYear"),
        "sec_equity": sec_types.get("isEquityType") == "true",
        "sec_debt": sec_types.get("isDebtType") == "true",
        "sec_pooled_fund": sec_types.get("isPooledInvestmentFundType") == "true",
        "sec_option": sec_types.get("isOptionToAcquireType") == "true",
        "sec_security_to_be_acquired": sec_types.get("isSecurityToBeAcquiredType") == "true",
        "sec_other": sec_types.get("isOtherType") == "true",
        "sec_other_desc": sec_types.get("descriptionOfOtherType"),
        "is_business_combination": _t(od, "businessCombinationTransaction/isBusinessCombinationTransaction"),
        "min_investment": _num(_t(od, "minimumInvestmentAccepted")),
        "total_offering_amount": _num(_t(od, "offeringSalesAmounts/totalOfferingAmount")),
        "total_offering_raw": _t(od, "offeringSalesAmounts/totalOfferingAmount"),
        "total_amount_sold": _num(_t(od, "offeringSalesAmounts/totalAmountSold")),
        "n_investors": _num(_t(od, "investors/totalNumberAlreadyInvested")),
        "has_non_accredited": _t(od, "investors/hasNonAccreditedInvestors"),
        "n_sales_recipients": len(root.findall("offeringData/salesCompensationList/recipient")),
        "sales_recipient_names": "; ".join(filter(None, (_t(r, "recipientName") for r in root.iterfind("offeringData/salesCompensationList/recipient")))) or None,
        "signer_name": _t(od, "signatureBlock/signature/nameOfSigner"),
        "signer_title": _t(od, "signatureBlock/signature/signatureTitle"),
        "signature_date": _t(od, "signatureBlock/signature/signatureDate"),
    }
    persons = []
    for i, rp in enumerate(root.iterfind("relatedPersonsList/relatedPersonInfo")):
        first, middle, last = (_t(rp, "relatedPersonName/firstName"), _t(rp, "relatedPersonName/middleName"),
                               _t(rp, "relatedPersonName/lastName"))
        rels = [r.text.strip() for r in rp.iterfind("relatedPersonRelationshipList/relationship") if r.text]
        persons.append({
            "accession": accession, "cik": filing["cik"], "person_idx": i,
            "first_name": first, "middle_name": middle, "last_name": last,
            "is_individual": is_individual(first, last),
            "relationships": ";".join(rels),
            "clarification": _t(rp, "relationshipClarification"),
            # Only city/state kept downstream; street addresses never leave raw data (privacy).
            "addr_city": _t(rp, "relatedPersonAddress/city"),
            "addr_state": _t(rp, "relatedPersonAddress/stateOrCountry"),
            "addr_street1_has_co": bool(re.search(r"\bc/o\b", _t(rp, "relatedPersonAddress/street1") or "", re.I)),
        })
    return {"filing": filing, "persons": persons}


def run(client: Client, sample: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    filings, persons, missing = [], [], Counter()
    for row in sample.itertuples():
        acc_nodash = row.accession.replace("-", "")
        url = DOC_URL.format(cik=row.cik, acc=acc_nodash)
        f = client.get(url)
        if f is None:
            continue
        try:
            parsed = parse(f.text(), row.accession, str(row.cik))
        except ET.ParseError as e:
            log_failure("formd", url, f"XML parse error: {e}")
            continue
        fil = parsed["filing"]
        fil.update({"form_type_index": row.form_type, "date_filed": row.date_filed,
                    "source_url": url, "filing_index_url": FILING_INDEX_URL.format(cik=row.cik, acc=acc_nodash),
                    "retrieved_at": f.retrieved_at})
        for k, v in fil.items():
            if v is None:
                missing[k] += 1
        filings.append(fil)
        for p in parsed["persons"]:
            p.update({"source_url": url, "retrieved_at": f.retrieved_at})
            persons.append(p)
    fdf, pdf = pd.DataFrame(filings), pd.DataFrame(persons)
    fdf.to_csv(PROCESSED / "filings.csv", index=False)
    pdf.to_csv(PROCESSED / "related_persons.csv", index=False)
    pd.Series(missing, name="n_missing").sort_values(ascending=False).to_csv(PROCESSED / "formd_missing_fields.csv")
    print(f"[formd] parsed {len(fdf)}/{len(sample)} filings, {len(pdf)} related persons")
    return fdf, pdf
