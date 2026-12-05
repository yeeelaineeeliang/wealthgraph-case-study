"""Part 2, source 2: public press, discovered via the GDELT DOC 2.0 API (public, no key, no login).

The feed only DISCOVERS articles; the article page itself is the evidence (DECISIONS.md D11).
An article counts for an issuer only if its text shows the legal-name core AND an independent anchor
(the Form D HQ city or a Form D person with a compatible title) - the same rule as websites (E6),
which guards against look-alikes such as "Xona Space Systems Canada" or a different "Planar".
Each article is tagged `editorial` or `company_press_release` (wire services / press-release paths):
a press release is written by the company and is NOT third-party evidence.
Dated funding/valuation/exit sentences are kept as Part 4 inputs.
"""
from __future__ import annotations

import re
from urllib.parse import urlencode, urlparse

import pandas as pd

from .config import AS_OF, PROCESSED, WINDOW_START
from .http import Client, host_of
from .web import DIRECTOR_WORDS, EXEC_WORDS, _norm, _person_regex, name_core, page_text

GDELT = "https://api.gdeltproject.org/api/v2/doc/doc?"
MAX_ARTICLES = 10  # raised from 5: the Xona Series D article was crowded out by 5 look-alike "Canada" articles
WIRE_DOMAINS = {"prnewswire.com", "businesswire.com", "globenewswire.com", "accesswire.com", "einpresswire.com",
                "newswire.ca", "prweb.com", "newsfilecorp.com", "issuewire.com"}
WIRE_PATH = re.compile(r"press-release|news-releases?|pr-newswire|newswires?/|/pressreleases?/|/press/", re.I)
_NOT_END = r"(?:[^.]|\.(?=\d))"  # a '.' inside a number ("$2.45 billion") does not end a sentence
FUNDING = re.compile(rf"{_NOT_END}{{0,200}}\b(rais(?:e|es|ed|ing)|funding|series [a-f]\b|seed round|valuation|valued at|"
                     rf"acqui(?:re|red|res|sition)|merger|ipo|initial public offering|tender offer|went public|shut(?:ting)? down|closed)\b"
                     rf"{_NOT_END}{{0,200}}\.", re.I)
ROLE_BACK_CHARS = 40  # press style: "Xona CEO Brian Manning" (title just before the name)


def gdelt_url(core: str) -> str:
    q = {"query": f'"{core}"', "mode": "artlist", "format": "json", "maxrecords": "25", "sort": "datedesc",
         "startdatetime": WINDOW_START.strftime("%Y%m%d000000"), "enddatetime": AS_OF.strftime("%Y%m%d235959")}
    return GDELT + urlencode(q)


def source_type(url: str) -> str:
    host = host_of(url)
    if any(host == d or host.endswith("." + d) for d in WIRE_DOMAINS) or WIRE_PATH.search(url):
        return "company_press_release"
    return "editorial"


def _press_role(text: str, start: int, end: int, rels: str) -> tuple[str, bool]:
    fwd = text[end:end + 80]
    back = text[max(0, start - ROLE_BACK_CHARS):start]
    want = []
    if "Executive Officer" in rels or "Promoter" in rels:
        want.append(EXEC_WORDS)
    if "Director" in rels or "Promoter" in rels:
        want.append(DIRECTOR_WORDS)
    for window, where in ((fwd, "after"), (back, "before")):
        for pat in want:
            m = re.search(pat, window, re.I)
            if m:
                return f"{m.group(0).lower()} ({where} name)", True
    return "", False


def run(gdelt: Client, web: Client) -> tuple[pd.DataFrame, pd.DataFrame]:
    issuers = pd.read_csv(PROCESSED / "issuers.csv", dtype={"cik": str})
    pred = pd.read_csv(PROCESSED / "classified_issuers.csv", dtype={"cik": str})
    persons = pd.read_csv(PROCESSED / "related_persons.csv", dtype={"cik": str}, keep_default_na=False, na_values=[""])
    persons["is_individual"] = persons.is_individual.astype(str).str.lower() == "true"
    targets = issuers.merge(pred[["cik", "pred"]], on="cik")
    targets = targets[targets.pred == "operating"].sort_values("cik")

    art_rows, match_rows, query_rows = [], [], []
    for iss in targets.itertuples():
        core = name_core(iss.entity_name)
        ncore = _norm(core)
        people = persons[(persons.accession == iss.accession) & persons.is_individual].drop_duplicates(
            ["first_name", "last_name"])
        feed_url = gdelt_url(core)
        feed = gdelt.get(feed_url, max_tries=3, timeout=30, backoff=15.0)
        rec = gdelt.manifest.get(feed_url)
        if feed is not None:
            try:
                listed = feed.json().get("articles", [])
                query_status = "ok"
            except ValueError:  # GDELT returns plain text on errors / throttling
                listed, query_status = [], "error_response"
        else:
            listed = []
            query_status = (f"failed_http_{rec.get('status')}" if rec else "not_attempted")
        query_rows.append({"cik": iss.cik, "entity_name": iss.entity_name, "feed_url": feed_url,
                           "query_status": query_status, "n_listed": len(listed),
                           "retrieved_at": rec.get("retrieved_at") if rec else None})
        # Title filter only selects what to FETCH; linking still needs the full core + an anchor in the text.
        # Headlines shorten names ("Xona Raises $250 Million"), so the first distinctive token suffices here.
        lead = ncore.split()[0] if ncore and len(ncore.split()[0]) >= 4 else ncore
        listed = [a for a in listed if a.get("language", "English") == "English"
                  and re.search(rf"\b{re.escape(lead)}\b", _norm(a.get("title", "")))]
        articles = []
        for a in listed[:MAX_ARTICLES]:
            f = web.get(a["url"], max_tries=1, timeout=15)
            if f is None:
                art_rows.append({"cik": iss.cik, "entity_name": iss.entity_name, "url": a["url"], "seendate": a.get("seendate"),
                                 "title": a.get("title"), "source_type": source_type(a["url"]), "status": "fetch_failed",
                                 "anchors": "", "retrieved_at": None, "feed_url": feed_url, "funding_facts": ""})
                continue
            text = page_text(f.text())
            nt = _norm(text)
            anchors = []
            city = _norm(str(iss.hq_city or ""))
            if ncore in nt and city and len(city) > 2 and re.search(rf"\b{re.escape(city)}\b", nt):
                anchors.append(f"HQ city '{iss.hq_city}'")
            person_hits = {}
            for p in people.itertuples():
                for m in _person_regex(str(p.first_name), str(p.last_name)).finditer(text):
                    role, ok = _press_role(text, m.start(), m.end(), p.relationships)
                    prev = person_hits.get(p.Index)
                    if prev is None or (ok and not prev[1]):
                        person_hits[p.Index] = (role, ok, text[max(0, m.start() - 80): m.end() + 100])
                if person_hits.get(p.Index, ("", False))[1]:
                    anchors.append(f"Form D person '{p.first_name} {p.last_name}' with compatible title")
            linked = ncore in nt and bool(anchors)
            funding = [s.group(0).strip() for s in FUNDING.finditer(text) if ncore.split()[0] in _norm(s.group(0))][:3]
            art_rows.append({"cik": iss.cik, "entity_name": iss.entity_name, "url": f.url, "seendate": a.get("seendate"),
                             "title": a.get("title"), "source_type": source_type(f.url),
                             "status": "linked_to_issuer" if linked else ("name_only_no_anchor" if ncore in nt else "issuer_name_absent"),
                             "anchors": " ; ".join(anchors), "retrieved_at": f.retrieved_at, "feed_url": feed_url,
                             "funding_facts": " || ".join(funding)})
            if linked:
                articles.append((f.url, f.retrieved_at, a.get("seendate"), source_type(f.url), person_hits))
        for p in people.itertuples():
            best = None
            for url, ts, seen, stype, hits in articles:
                h = hits.get(p.Index)
                if h is None:
                    continue
                cand = {"evidence_url": url, "retrieved_at": ts, "article_date": seen, "source_type": stype,
                        "role_in_article": h[0], "ok": h[1], "fact": f"…{h[2]}…"}
                # prefer compatible title, then editorial over press release
                key = (cand["ok"], stype == "editorial")
                if best is None or key > (best["ok"], best["source_type"] == "editorial"):
                    best = cand
            base = {"cik": iss.cik, "entity_name": iss.entity_name, "person": f"{p.first_name} {p.last_name}",
                    "form_d_relationships": p.relationships, "form_d_url": iss.source_url,
                    "n_linked_articles": len(articles)}
            if best is None:
                status = ("press_not_queried" if query_status != "ok" else
                          "no_linked_article" if not articles else "not_in_linked_articles")
                match_rows.append({**base, "press_status": status,
                                   "evidence_url": None, "retrieved_at": None, "article_date": None, "source_type": None,
                                   "role_in_article": "", "fact": ""})
            else:
                ok = best.pop("ok")
                match_rows.append({**base, "press_status": "corroborated" if ok else "unresolved", **best})
    art_df, match_df = pd.DataFrame(art_rows), pd.DataFrame(match_rows)
    q_df = pd.DataFrame(query_rows)
    q_df.to_csv(PROCESSED / "press_queries.csv", index=False)
    art_df.to_csv(PROCESSED / "press_articles.csv", index=False)
    match_df.to_csv(PROCESSED / "press_person_matches.csv", index=False)
    n_link = art_df[art_df.status == "linked_to_issuer"].cik.nunique() if len(art_df) else 0
    print(f"[press] query status={q_df.query_status.value_counts().to_dict()}")
    print(f"[press] issuers={len(targets)}; articles fetched={len(art_df)}; issuers with linked article={n_link}; "
          f"person statuses={match_df.press_status.value_counts().to_dict() if len(match_df) else {}}")
    return art_df, match_df
