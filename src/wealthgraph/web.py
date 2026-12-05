"""Part 2, source 1: official company websites as independent corroboration of WHO is behind an issuer.

Scope: issuers that classifier v1 predicts as operating (funds/SPVs rarely have team pages and are
not Part 4 targets). The denominator is reported as such (DECISIONS.md D10).

A website counts as evidence for a person only if ALL hold (manual probe, D10):
  1. the domain is verified as the issuer's: the page text contains the issuer's legal-name core
     (legal name minus the legal suffix) and the fetch did not redirect to an unrelated host;
     a 200 alone proved nothing in the probe (domain-for-sale page; polyarc.com -> Shimadzu);
  2. the person's first and last name appear on a page of that domain;
  3. a role word near the name is compatible with the Form D relationship.
Name-only hits are kept as `unresolved` with a reason, never promoted (identity tiers, D7-tiers).
"""
from __future__ import annotations

import html
import re
from urllib import robotparser
from urllib.parse import urlparse

import pandas as pd

from .config import PROCESSED, ROOT
from .http import Client, host_of

LEGAL_SUFFIX = re.compile(
    r"[,\s]+(inc|incorporated|corp|corporation|llc|l\.l\.c|ltd|limited|pbc|co|company|lp|l\.p|plc|gmbh|sa|ag)\.?\s*$"
    r"|\s*/[a-z]{2}/\s*$", re.I)
GENERIC_TAIL = {"systems", "technologies", "technology", "tech", "therapeutics", "labs", "group", "solutions",
                "semiconductor", "sciences", "networks", "software", "studios", "network"}
PAGES = ["", "about", "about-us", "team", "our-team", "company", "leadership"]
EXEC_WORDS = (r"\b(ceo|chief|founder|co-founder|cofounder|president|cto|coo|cfo|cso|cmo|cbo|vice president|s?vp|"
              r"head of|general manager|managing director|managing partner|executive officer|partner)\b")
DIRECTOR_WORDS = r"\b(directors?|board members?|board of directors|chair|chairman|chairwoman|chairperson)\b"
ROLE_FORWARD_CHARS = 80     # titles on team pages follow the name ("Brian Manning Co-founder and CEO")
HEADING_BACK_CHARS = 400    # a preceding "Board of Directors" heading supports a Director role only
LISTING_RX = re.compile(r"\b(NASDAQ|NYSE(?: American)?|TSXV?|TSX-V|CSE|OTCQ[XB]|OTC|ASX|LSE|AIM)\s*[:\-]\s*[A-Z]{1,6}\b")
MIN_TEXT_CHARS = 300  # below this the page is treated as having no readable text (e.g. JS-rendered)
UA_TOKEN = "WealthGraphCaseStudy"
MANUAL_DOMAINS = ROOT / "data" / "manual" / "domains.csv"


def name_core(legal_name: str) -> str:
    core = legal_name.strip()
    for _ in range(3):  # "Foo Bio, Inc. /DE/" -> "Foo Bio"
        core = LEGAL_SUFFIX.sub("", core).strip(" ,.")
    return core


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def candidate_domains(legal_name: str) -> list[str]:
    toks = _norm(name_core(legal_name)).split()
    if not toks:
        return []
    full = "".join(toks)
    drop = "".join(t for t in toks if t not in GENERIC_TAIL) or full
    out: list[str] = []
    for d in (f"{full}.com", f"{drop}.com", f"{full}.ai", f"{full}.io", f"{drop}.ai"):
        if d not in out:
            out.append(d)
    return out


def page_text(raw: str) -> str:
    raw = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", raw)
    raw = re.sub(r"(?s)<[^>]+>", " ", raw)
    return re.sub(r"\s+", " ", html.unescape(raw)).strip()


def _host_ok(candidate: str, final_url: str) -> bool:
    """Redirects within the same registrable name are fine (www., https); to another host are not."""
    host = host_of(final_url)
    return host == candidate or host.endswith("." + candidate)


def _robots(client: Client, domain: str) -> robotparser.RobotFileParser | None:
    f = client.get(f"https://{domain}/robots.txt", max_tries=1, timeout=10)
    if f is None:
        return None  # no robots.txt => no restriction declared
    rp = robotparser.RobotFileParser()
    rp.parse(f.text().splitlines())
    return rp


def _person_regex(first: str, last: str) -> re.Pattern:
    first_tok = re.escape(first.split()[0])
    return re.compile(rf"\b{first_tok}\b(?:\s+[\w.\-]+){{0,2}}?\s+\b{re.escape(last)}\b", re.I)


def _role_check(text: str, start: int, end: int, fd_relationships: str) -> tuple[str, bool, str, int]:
    """Role evidence = title words in the text right AFTER the name (not the neighbours' titles).
    Returns (role words, compatible?, basis, distance in chars from name to the nearest compatible title;
    9999 when not compatible). The distance lets the caller prefer "Jared Suchan, Chief Executive Officer"
    over "Jared Suchan ... backed by directors" (audit A2)."""
    fwd = text[end:end + ROLE_FORWARD_CHARS]
    rels = fd_relationships or ""
    exec_m = list(re.finditer(EXEC_WORDS, fwd, re.I))
    dir_m = list(re.finditer(DIRECTOR_WORDS, fwd, re.I))
    compatible = []
    if "Executive Officer" in rels or "Promoter" in rels:
        compatible += exec_m
    if "Director" in rels or "Promoter" in rels:
        compatible += dir_m
    words = ";".join(sorted({m.group(0).lower() for m in exec_m + dir_m}))
    if compatible:
        first = min(compatible, key=lambda m: m.start())
        return first.group(0).lower(), True, "title after name", first.start()
    back = text[max(0, start - HEADING_BACK_CHARS):start].lower()
    if "Director" in rels and "board of directors" in back and not exec_m:
        return "listed under 'Board of Directors' heading", True, "section heading (weaker)", 5000
    return words, False, "title after name", 9999


def _fetch_pages(client: Client, domain: str) -> list[tuple[str, str, str]]:
    rp = _robots(client, domain)
    pages = []
    for path in PAGES:
        url = f"https://{domain}/{path}"
        if rp is not None and not rp.can_fetch(UA_TOKEN, url):
            continue
        f = client.get(url, max_tries=1, timeout=12)
        if f is not None and _host_ok(domain, f.final_url):
            pages.append((f.url, f.retrieved_at, page_text(f.text())))
    return pages


def _find_person(pages, first: str, last: str, rels: str):
    """Scan every mention on every page. Evidence = the compatible mention whose title is nearest the
    name (title-after-name beats a section heading). Titles from ALL mentions are kept in `all_titles`
    so conflicting roles stay visible to the reviewer."""
    rx = _person_regex(first, last)
    best, titles = None, []
    for url, ts, text in pages:
        for m in rx.finditer(text):
            role, ok, basis, dist = _role_check(text, m.start(), m.end(), rels)
            if role:
                titles.append(role)
            hit = {"url": url, "ts": ts, "role": role, "ok": ok, "basis": basis, "dist": dist,
                   "fact": text[max(0, m.start() - 60): m.end() + ROLE_FORWARD_CHARS]}
            if best is None or (not best["ok"] and ok) or (ok == best["ok"] and dist < best["dist"]):
                best = hit
    if best is not None:
        best["all_titles"] = " | ".join(sorted(set(titles)))
    return best


def verify_domain(client: Client, iss, people: pd.DataFrame, overrides: dict[str, str]) -> tuple[dict, list]:
    """A candidate domain is accepted only if (a) its homepage shows the legal-name core and did not
    redirect off-domain AND (b) an independent anchor ties it to THIS issuer: the Form D HQ city, the
    legal name with its suffix, or a Form D individual with a compatible role (DECISIONS.md E6)."""
    legal = iss.entity_name
    core = _norm(name_core(legal))
    tried = []
    cands = ([overrides[legal]] if legal in overrides else []) + candidate_domains(legal)
    for d in cands:
        f = client.get(f"https://{d}/", max_tries=1, timeout=12)
        if f is None:
            tried.append(f"{d}:fetch_failed"); continue
        if not _host_ok(d, f.final_url):
            tried.append(f"{d}:redirected_to:{host_of(f.final_url)}"); continue
        raw = f.text()
        home = page_text(raw)
        if len(home) < MIN_TEXT_CHARS:
            # Audit A2: most short pages were parked "/lander" redirects, not JS-rendered company sites.
            parked = bool(re.search(r"/lander|parked|domain (is )?for sale|buy this domain|resources and information", raw, re.I)) or len(raw) < 1000
            tried.append(f"{d}:{'parked_or_placeholder' if parked else 'short_page_possibly_js_rendered'}")
            continue
        if not core or core not in _norm(home):
            tried.append(f"{d}:legal_name_core_absent"); continue
        pages = _fetch_pages(client, d)
        alltext = _norm(" ".join(t for _, _, t in pages))
        anchors = []
        city = _norm(str(iss.hq_city or ""))
        if city and len(city) > 2 and re.search(rf"\b{re.escape(city)}\b", alltext):
            anchors.append(f"HQ city '{iss.hq_city}' from Form D appears on site")
        if _norm(legal) != core and _norm(legal) in alltext:
            anchors.append(f"full legal name '{legal}' appears on site")
        for p in people.itertuples():
            h = _find_person(pages, str(p.first_name), str(p.last_name), p.relationships)
            if h and h["ok"]:
                anchors.append(f"Form D person '{p.first_name} {p.last_name}' appears with compatible role")
                break
        if anchors:
            i = _norm(home).find(core)
            # Audit A4: some Form D filers are LISTED (e.g. "CSE: NOR OTCQB: NDMTF"); record the evidence.
            listing = sorted({m.group(0) for _, _, t in pages for m in LISTING_RX.finditer(t)})
            person_only = all(a.startswith("Form D person") for a in anchors)
            return ({"domain": d, "status": "verified", "anchor": " ; ".join(anchors), "person_only_anchor": person_only,
                     "listing_evidence": " ; ".join(listing),
                     "tried": " | ".join(tried + [f"{d}:verified"]), "evidence_url": f.url, "retrieved_at": f.retrieved_at,
                     "fact": f"homepage shows legal-name core '{core}': …{_norm(home)[max(0, i - 60): i + 80]}…"}, pages)
        tried.append(f"{d}:name_core_found_but_no_independent_anchor")
    status = "possible_js_site_unverified" if any("possibly_js_rendered" in t for t in tried) else "no_verified_domain"
    return ({"domain": None, "status": status, "anchor": "", "person_only_anchor": False, "listing_evidence": "",
             "tried": " | ".join(tried),
             "evidence_url": None, "retrieved_at": None, "fact": ""}, [])


def run(client: Client) -> tuple[pd.DataFrame, pd.DataFrame]:
    issuers = pd.read_csv(PROCESSED / "issuers.csv", dtype={"cik": str})
    pred = pd.read_csv(PROCESSED / "classified_issuers.csv", dtype={"cik": str})
    persons = pd.read_csv(PROCESSED / "related_persons.csv", dtype={"cik": str}, keep_default_na=False,
                          na_values=[""])
    persons["is_individual"] = persons.is_individual.astype(str).str.lower() == "true"
    overrides = {}
    if MANUAL_DOMAINS.exists():
        m = pd.read_csv(MANUAL_DOMAINS)
        overrides = dict(zip(m.entity_name, m.domain))
    targets = issuers.merge(pred[["cik", "pred", "confidence"]], on="cik")
    targets = targets[targets.pred == "operating"].sort_values("cik")

    dom_rows, match_rows = [], []
    for iss in targets.itertuples():
        people = persons[(persons.accession == iss.accession) & persons.is_individual].drop_duplicates(
            ["first_name", "last_name"])
        dom, pages = verify_domain(client, iss, people, overrides)
        dom_rows.append({"cik": iss.cik, "entity_name": iss.entity_name, "filing_url": iss.source_url,
                         "filing_date": iss.date_filed, **dom})
        for p in people.itertuples():
            base = {"cik": iss.cik, "entity_name": iss.entity_name, "accession": iss.accession,
                    "person": f"{p.first_name} {p.last_name}", "form_d_relationships": p.relationships,
                    "form_d_url": iss.source_url, "form_d_retrieved_at": iss.retrieved_at,
                    "filing_date": iss.date_filed, "domain": dom["domain"], "domain_anchor": dom["anchor"]}
            empty = {"evidence_url": None, "retrieved_at": None, "fact": "", "role_on_page": "", "role_basis": "",
                     "domain_verified_only_by_this_person": False}
            if dom["status"] != "verified":
                match_rows.append({**base, **empty, "web_status": dom["status"], "reason": dom["tried"]})
                continue
            h = _find_person(pages, str(p.first_name), str(p.last_name), p.relationships)
            if h is None:
                match_rows.append({**base, **empty, "web_status": "not_on_site",
                                   "reason": f"name not found on {len(pages)} fetched page(s)"})
                continue
            single_obs = bool(dom.get("person_only_anchor")) and f"'{p.first_name} {p.last_name}'" in dom["anchor"]
            match_rows.append({**base, "web_status": "corroborated" if h["ok"] else "unresolved",
                               "domain_verified_only_by_this_person": single_obs,
                               "reason": ("name + compatible role on the issuer's verified site" if h["ok"] else
                                          f"name found; title after it ('{h['role'] or 'none'}') not compatible with Form D '{p.relationships}'"),
                               "evidence_url": h["url"], "retrieved_at": h["ts"], "fact": f"…{h['fact']}…",
                               "role_on_page": h["role"], "role_basis": h["basis"], "all_titles_on_site": h["all_titles"]})
    dom_df, match_df = pd.DataFrame(dom_rows), pd.DataFrame(match_rows)
    dom_df.to_csv(PROCESSED / "web_domains.csv", index=False)
    match_df.to_csv(PROCESSED / "web_person_matches.csv", index=False)
    n_iss = len(dom_df)
    n_ver = int((dom_df.status == "verified").sum()) if n_iss else 0
    n_corr_iss = match_df[match_df.web_status == "corroborated"].cik.nunique() if len(match_df) else 0
    print(f"[web] operating issuers attempted={n_iss}; verified domain={n_ver}; "
          f"issuers with >=1 corroborated person={n_corr_iss}; person statuses={match_df.web_status.value_counts().to_dict() if len(match_df) else {}}")
    return dom_df, match_df
