"""Part 4: one scored record per individual, every field with a source URL and retrieval date.

Selection (DECISIONS.md D12), deterministic:
  1. every person corroborated on the issuer's verified website (identity_tier = corroborated);
  2. then executive officers at issuers with an editorial press article linked to the issuer, not
     already included (identity_tier = named_only) - until 30. A shortfall is reported, never padded.
All issuers are classifier-v1 'operating' predictions (Part 3), so records inherit classifier error.

Wealth band = paper stake in the Form D issuer only (not total net worth), three bases:
  * valuation_evidenced  - dated valuation from editorial press x assumed stake range (stake never evidenced)
  * conditional_scenario - equity amount SOLD on the Form D / assumed share sold in the round x assumed stake
  * insufficient_evidence - non-executive director, debt/convertible/option-only or mixed offering, nothing sold
The stake and round-share ranges are the author's stated assumptions, NOT sourced benchmarks.
"""
from __future__ import annotations

import re

import pandas as pd

from .config import N_SCORED, OUTPUT, PROCESSED

# ---- stated assumptions (author's, unsourced; see D12) -------------------------------------------
ROUND_SHARE_SOLD = (0.15, 0.25)     # share of the company sold in a typical priced round
STAKE_FOUNDER_EXEC = (0.05, 0.25)   # founder who is an executive officer
STAKE_OTHER_EXEC = (0.0025, 0.02)   # non-founder executive officer
MIN_SOLD_FOR_SCENARIO = 1_000_000   # below this the sale is likely a partial/early tranche, not a priced round (A4)
BANDS = [(0, 1e6, "<$1M"), (1e6, 5e6, "$1M–$5M"), (5e6, 25e6, "$5M–$25M"), (25e6, 100e6, "$25M–$100M"),
         (100e6, float("inf"), "$100M+")]
VALUATION_RX = re.compile(r"valu(?:ed|es|ing)\s+(?:\w+\s+){0,3}at\s+\$\s?([\d.,]+)\s*(billion|million|bn|m)\b", re.I)


def band(x: float) -> str:
    return next(lbl for lo, hi, lbl in BANDS if lo <= x < hi)


def band_range(lo: float, hi: float) -> str:
    a, b = band(lo), band(hi)
    return a if a == b else f"{a} to {b}"


def _money(num: str, unit: str) -> float:
    v = float(num.replace(",", ""))
    return v * (1e9 if unit.lower() in ("billion", "bn") else 1e6)


def evidenced_valuation(articles: pd.DataFrame, cik: str) -> dict | None:
    """Latest editorial, issuer-linked article whose funding sentence states a valuation."""
    a = articles[(articles.cik == cik) & (articles.status == "linked_to_issuer") &
                 (articles.source_type == "editorial") & articles.funding_facts.notna()]
    for r in a.sort_values("seendate", ascending=False).itertuples():
        m = VALUATION_RX.search(r.funding_facts)
        if m:
            return {"value": _money(m.group(1).rstrip("."), m.group(2)), "url": r.url, "retrieved_at": r.retrieved_at,
                    "date": str(r.seendate)[:8], "fact": m.group(0)}
    return None


KEYWORD = re.compile(r"\b(rais(?:e|es|ed|ing)|funding|series [a-f]\b|valu(?:ed|es|ing|ation)|acqui\w+|ipo|"
                     r"shut(?:ting)? down|closed|closing)\b", re.I)


def _trim(sentence: str, width: int = 120) -> str:
    """Keep only the text around the funding/exit keyword (page sidebars leak into extracted sentences)."""
    m = KEYWORD.search(sentence)
    if not m:
        return sentence[-2 * width:]
    return sentence[max(0, m.start() - width): m.end() + width].strip()


def milestones(articles: pd.DataFrame, cik: str) -> list[dict]:
    a = articles[(articles.cik == cik) & (articles.status == "linked_to_issuer") & articles.funding_facts.notna()]
    out = []
    for r in a.sort_values("seendate", ascending=False).itertuples():
        out.append({"date": str(r.seendate)[:8], "url": r.url, "retrieved_at": r.retrieved_at,
                    "source_type": r.source_type, "fact": _trim(str(r.funding_facts).split(" || ")[0])})
    return out


def is_founder(person: str, fact: str) -> bool:
    """Founder only if 'founder' appears in the 80 chars right AFTER this person's name in the evidence
    snippet (same window as the role check, so a neighbour's title is not borrowed)."""
    last = person.split()[-1]
    m = re.search(rf"\b{re.escape(last)}\b", fact or "", re.I)
    return bool(m) and bool(re.search(r"\b(co-?)?founder\b", fact[m.end():m.end() + 80], re.I))


def score_wealth(rec: dict, iss, articles: pd.DataFrame) -> dict:
    rels = rec["form_d_relationships"]
    exec_ = "Executive Officer" in rels
    founder = is_founder(rec["person"], rec.get("identity_fact", ""))
    stake = STAKE_FOUNDER_EXEC if (exec_ and founder) else STAKE_OTHER_EXEC if exec_ else None
    stake_txt = (f"stake {stake[0]:.2%}–{stake[1]:.2%} assumed for {'a founder' if founder else 'a non-founder'} executive officer"
                 if stake else "")
    base = {"wealth_source_url": iss.source_url, "wealth_retrieved_at": iss.retrieved_at}
    if not exec_:
        return {**base, "wealth_band": "insufficient evidence", "wealth_basis": "insufficient_evidence",
                "wealth_assumptions": "Non-executive director: any holding is likely through an investing fund or nil; "
                                      "Form D gives no personal ownership."}
    val = evidenced_valuation(articles, iss.cik)
    if val:
        lo, hi = val["value"] * stake[0], val["value"] * stake[1]
        return {"wealth_band": f"{band_range(lo, hi)} under assumed {stake[0]:.0%}–{stake[1]:.0%} stake",
                "wealth_basis": "valuation_evidenced (stake assumed)",
                "wealth_assumptions": f"Valuation ${val['value']/1e9:.2f}B from editorial press dated {val['date']} "
                                      f"('{val['fact']}'); {stake_txt}; paper value {lo/1e6:,.0f}M–{hi/1e6:,.0f}M USD, illiquid.",
                "wealth_source_url": val["url"], "wealth_retrieved_at": val["retrieved_at"]}
    sold = iss.total_amount_sold if pd.notna(iss.total_amount_sold) else 0.0
    if not iss.sec_equity or iss.sec_debt or sold <= 0:
        why = ("no equity securities in the offering" if not iss.sec_equity else
               "offering mixes equity and debt; equity amount not separable" if iss.sec_debt else "nothing sold yet")
        return {**base, "wealth_band": "insufficient evidence", "wealth_basis": "insufficient_evidence",
                "wealth_assumptions": f"Form D: {why} (amount sold {sold:,.0f} USD)."}
    if sold < MIN_SOLD_FOR_SCENARIO:
        return {**base, "wealth_band": "insufficient evidence", "wealth_basis": "insufficient_evidence",
                "wealth_assumptions": f"Form D equity amount sold {sold:,.0f} USD is below the {MIN_SOLD_FOR_SCENARIO:,.0f} USD "
                                      "threshold: likely a partial or early tranche, so it cannot be read as a priced round."}
    post_lo, post_hi = sold / ROUND_SHARE_SOLD[1], sold / ROUND_SHARE_SOLD[0]
    lo, hi = post_lo * stake[0], post_hi * stake[1]
    return {**base, "wealth_band": f"{band_range(lo, hi)} (scenario: assumed round share and stake)",
            "wealth_basis": "conditional_scenario (low confidence)",
            "wealth_assumptions": f"Form D equity amount sold {sold:,.0f} USD (first sale {iss.date_of_first_sale}); "
                                  f"assume the round sold {ROUND_SHARE_SOLD[0]:.0%}–{ROUND_SHARE_SOLD[1]:.0%} of the company "
                                  f"=> implied post-money {post_lo/1e6:,.1f}M–{post_hi/1e6:,.1f}M USD; {stake_txt}; "
                                  f"paper value {lo/1e6:,.2f}M–{hi/1e6:,.2f}M USD, illiquid."
                                  + (" Options/warrants also offered." if iss.sec_option else "")}


def score_liquidity(iss, articles: pd.DataFrame) -> dict:
    ms = milestones(articles, iss.cik)
    val = evidenced_valuation(articles, iss.cik)
    if val:  # the dated valuation sentence is the cleanest milestone
        ms = [{"date": val["date"], "url": val["url"], "retrieved_at": val["retrieved_at"], "source_type": "editorial",
               "fact": val["fact"]}] + ms
    shut = next((m for m in ms if re.search(r"shut(?:ting)? down|closed|closing", m["fact"], re.I)), None)
    if shut:
        return {"liquidity_estimate": "Unlikely: company reported shut down/closing; no equity liquidity expected",
                "liquidity_basis": f"editorial press {shut['date']}: '{shut['fact'][:160]}'",
                "liquidity_source_url": shut["url"], "liquidity_retrieved_at": shut["retrieved_at"]}
    if ms:
        m = ms[0]
        return {"liquidity_estimate": "Cannot tell",
                "liquidity_basis": f"Latest dated milestone ({m['source_type']}, {m['date']}): '{m['fact'][:160]}'. "
                                   "A financing round dates the company's stage, not an exit.",
                "liquidity_source_url": m["url"], "liquidity_retrieved_at": m["retrieved_at"]}
    return {"liquidity_estimate": "Cannot tell",
            "liquidity_basis": f"Only dated milestone is the Form D offering (first sale {iss.date_of_first_sale}); "
                               "no public evidence of an IPO, sale or tender.",
            "liquidity_source_url": iss.source_url, "liquidity_retrieved_at": iss.retrieved_at}


def _adjust_for_listing(w: dict, liq: dict, listing: str, url: str, ts: str) -> tuple[dict, dict]:
    if not listing:
        return w, liq
    w = {"wealth_band": "insufficient evidence (public company)", "wealth_basis": "insufficient_evidence (listed issuer)",
         "wealth_assumptions": f"Issuer's verified website shows a listing ({listing}). A private-round scenario does not "
                               "apply; a stake needs insider filings and market capitalisation, which were not collected.",
         "wealth_source_url": url, "wealth_retrieved_at": ts}
    liq = {"liquidity_estimate": f"Already listed ({listing}): shares are tradable, subject to insider rules",
           "liquidity_basis": "Listing shown on the issuer's verified website.",
           "liquidity_source_url": url, "liquidity_retrieved_at": ts}
    return w, liq


def _adjust_for_closure(w: dict, liq: dict) -> dict:
    """A company reported as shut down makes any pre-closure paper stake near zero."""
    if liq["liquidity_estimate"].startswith("Unlikely") and w["wealth_basis"] != "insufficient_evidence":
        w = {**w, "wealth_band": "insufficient evidence (company reported closed; shareholder recovery unknown)",
             "wealth_basis": "insufficient_evidence (closure)",
             "wealth_assumptions": w["wealth_assumptions"] + f" OVERRIDE: {liq['liquidity_basis']}",
             "wealth_source_url": liq["liquidity_source_url"], "wealth_retrieved_at": liq["liquidity_retrieved_at"]}
    return {**w, **liq}


def score_intro(rec: dict, iss, persons: pd.DataFrame, press_m: pd.DataFrame) -> dict:
    """Rated only from verified professional relationships; the bank's own reach is unknown."""
    co = persons[(persons.accession == iss.accession) & persons.is_individual]
    co_names = [f"{a} {b}" for a, b in zip(co.first_name, co.last_name) if f"{a} {b}" != rec["person"]]
    inv = press_m[(press_m.cik == iss.cik) & press_m.role_in_article.isna() & press_m.fact.fillna("").str.contains(
        r"\b(?:Partner|Managing Director|Principal) at\b", regex=True)]
    if len(inv):
        r = inv.iloc[0]
        firm = re.search(r"(?:Partner|Managing Director|Principal) at ([A-Z][\w&.\- ]{2,40})", r.fact)
        return {"intro_rating": "Possible route (to verify)",
                "intro_relationship": f"Co-listed on the same Form D with director {r.person}, whom a "
                                      f"{'company press release' if r.source_type != 'editorial' else 'press article'} quotes as "
                                      f"'{firm.group(0).strip() if firm else 'investor'}'. The director-to-firm link rests on a "
                                      "name match (press match unresolved: title not a company role). An investor on the "
                                      "board is a common bank entry point. Bank's own reach to that firm: unknown.",
                "intro_source_url": r.evidence_url, "intro_retrieved_at": r.retrieved_at}
    rating = "Weak" if co_names else "None verified"
    return {"intro_rating": rating,
            "intro_relationship": (f"Only verified relationships are co-listings on the same Form D "
                                   f"({len(co_names)} other named individuals, e.g. {', '.join(co_names[:3])}); "
                                   "no verified shared board, employer, fund or school. Bank's own reach: unknown.")
            if co_names else "No co-listed individuals and no other verified relationship. Bank's own reach: unknown.",
            "intro_source_url": iss.source_url, "intro_retrieved_at": iss.retrieved_at}


def run() -> pd.DataFrame:
    issuers = pd.read_csv(PROCESSED / "issuers.csv", dtype={"cik": str})
    pred = pd.read_csv(PROCESSED / "classified_issuers.csv", dtype={"cik": str})
    persons = pd.read_csv(PROCESSED / "related_persons.csv", dtype={"cik": str}, keep_default_na=False, na_values=[""])
    persons["is_individual"] = persons.is_individual.astype(str).str.lower() == "true"
    web = pd.read_csv(PROCESSED / "web_person_matches.csv", dtype={"cik": str})
    arts = pd.read_csv(PROCESSED / "press_articles.csv", dtype={"cik": str})
    press_m = pd.read_csv(PROCESSED / "press_person_matches.csv", dtype={"cik": str})
    op = set(pred[pred.pred == "operating"].cik)
    doms = pd.read_csv(PROCESSED / "web_domains.csv", dtype={"cik": str}).fillna({"listing_evidence": ""})

    def listing_of(cik: str) -> tuple[str, str, str]:
        d = doms[(doms.cik == cik) & (doms.status == "verified")]
        if not len(d) or not d.iloc[0].listing_evidence:
            return "", "", ""
        return d.iloc[0].listing_evidence, d.iloc[0].evidence_url, d.iloc[0].retrieved_at

    picks = []
    for r in web[(web.web_status == "corroborated") & web.cik.isin(op)].sort_values(["cik", "person"]).itertuples():
        picks.append({"cik": r.cik, "person": r.person, "form_d_relationships": r.form_d_relationships,
                      "identity_tier": "corroborated (issuer website)", "identity_source_url": r.evidence_url,
                      "identity_retrieved_at": r.retrieved_at, "identity_fact": str(r.fact)[:300],
                      "titles_on_site": str(r.all_titles_on_site or "") + " " + str(r.role_on_page or ""),
                      "single_observation": bool(r.domain_verified_only_by_this_person)})
    linked = arts[(arts.status == "linked_to_issuer") & (arts.source_type == "editorial") & arts.cik.isin(op)]
    for cik in sorted(linked.cik.unique()):
        iss = issuers[issuers.cik == cik].iloc[0]
        ex = persons[(persons.accession == iss.accession) & persons.is_individual &
                     persons.relationships.str.contains("Executive Officer")]
        for p in ex.itertuples():
            name = f"{p.first_name} {p.last_name}"
            if len(picks) >= N_SCORED or any(x["cik"] == cik and x["person"] == name for x in picks):
                continue
            a = linked[linked.cik == cik].iloc[0]
            picks.append({"cik": cik, "person": name, "form_d_relationships": p.relationships,
                          "identity_tier": "named_only (Form D); issuer linked in editorial press",
                          "identity_source_url": iss.source_url, "identity_retrieved_at": iss.retrieved_at,
                          "identity_fact": f"Named as '{p.relationships}' on the Form D; issuer linked by article "
                                           f"'{a.title}' ({a.url})", "titles_on_site": "", "single_observation": False})
    picks = picks[:N_SCORED]

    rows = []
    for rec in picks:
        iss = issuers[issuers.cik == rec["cik"]].iloc[0]
        rows.append({"person": rec["person"], "issuer_legal_name": iss.entity_name, "issuer_cik": rec["cik"],
                     "issuer_class_v1": "operating", "issuer_source_url": iss.source_url,
                     "issuer_retrieved_at": iss.retrieved_at,
                     "role_form_d": rec["form_d_relationships"], "role_source_url": iss.source_url,
                     "role_retrieved_at": iss.retrieved_at,
                     "ownership_disclosed": "No (Form D discloses roles, not ownership)",
                     "identity_tier": rec["identity_tier"], "identity_single_observation": rec["single_observation"],
                     "identity_fact": rec["identity_fact"], "identity_source_url": rec["identity_source_url"],
                     "identity_retrieved_at": rec["identity_retrieved_at"],
                     **_adjust_for_closure(*_adjust_for_listing(score_wealth(rec, iss, arts), score_liquidity(iss, arts),
                                                                *listing_of(rec["cik"]))),
                     **score_intro(rec, iss, persons, press_m)})
    out = pd.DataFrame(rows)
    url_cols = [c for c in out.columns if c.endswith("_source_url")]
    ts_cols = [c for c in out.columns if c.endswith("_retrieved_at")]
    prov = out[url_cols + ts_cols]
    missing = prov.isna() | prov.apply(lambda c: c.astype(str).str.strip() == "")
    if missing.any().any():
        raise SystemExit(f"[score] provenance missing in columns: {missing.any()[missing.any()].index.tolist()}")
    OUTPUT.mkdir(exist_ok=True)
    out.to_csv(OUTPUT / "scored_30.csv", index=False)
    funnel = {"predicted_operating_issuers": len(op),
              "named_individuals_at_those_issuers": int(web.shape[0]),
              "website_corroborated": int((web.web_status == "corroborated").sum()),
              "named_only_execs_at_press_linked_issuers_added": int((out.identity_tier.str.startswith("named_only")).sum()),
              "records": len(out), "shortfall_vs_30": max(0, N_SCORED - len(out))}
    pd.Series(funnel).to_csv(OUTPUT / "scored_30_funnel.csv", header=["n"])
    print(f"[score] {funnel}")
    print("[score] wealth basis:", out.wealth_basis.value_counts().to_dict(), "| liquidity:",
          out.liquidity_estimate.str.split(":").str[0].value_counts().to_dict(), "| intro:", out.intro_rating.value_counts().to_dict())
    return out
