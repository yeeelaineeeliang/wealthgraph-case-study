"""Part 1: run sql/coverage.sql in DuckDB over the processed CSVs and write output/coverage.md
plus one CSV per query. Adds Wilson 95% intervals to the headline shares."""
from __future__ import annotations

import json
import re

import duckdb
import pandas as pd

from .config import AS_OF, OUTPUT, PROCESSED, RAW, SAMPLE_SIZE, SEED, SQL_DIR, WINDOW_START
from .evaluate import wilson


def queries() -> dict[str, str]:
    text = (SQL_DIR / "coverage.sql").read_text()
    parts = re.split(r"^-- name: (\w+)\s*$", text, flags=re.M)
    return {parts[i]: parts[i + 1].strip().rstrip(";") for i in range(1, len(parts), 2)}


def _share(k: int, n: int) -> str:
    lo, hi = wilson(k, n) or (None, None)
    return f"{k}/{n} = {100 * k / n:.1f}% (95% CI {100 * lo:.1f}–{100 * hi:.1f}%)" if n else "undefined (n=0)"


def corroboration_row() -> str:
    """Corroborated identities use their own denominator: only predicted-operating issuers were attempted."""
    f = PROCESSED / "web_person_matches.csv"
    if not f.exists():
        return "| ≥1 independently corroborated person | not yet measured (Part 2) |"
    m = pd.read_csv(f, dtype={"cik": str})
    d = pd.read_csv(PROCESSED / "web_domains.csv", dtype={"cik": str})
    n_att = d.cik.nunique()
    k_iss = m[m.web_status == "corroborated"].cik.nunique()
    k_p, n_p = int((m.web_status == "corroborated").sum()), len(m)
    return (f"| ≥1 person corroborated on the issuer's verified website (attempted only for the {n_att} predicted-operating "
            f"issuers) | {_share(k_iss, n_att)} of attempted issuers; {k_p}/{n_p} named individuals at those issuers; "
            f"see `data/processed/web_person_matches.csv` |") + press_row()


def press_row() -> str:
    f = PROCESSED / "press_person_matches.csv"
    if not f.exists():
        return ""
    q = pd.read_csv(PROCESSED / "press_queries.csv", dtype={"cik": str})
    a = pd.read_csv(PROCESSED / "press_articles.csv", dtype={"cik": str})
    m = pd.read_csv(f, dtype={"cik": str})
    ok = q[q.query_status == "ok"]
    linked = a[a.status == "linked_to_issuer"].cik.nunique() if len(a) else 0
    third = m[(m.press_status == "corroborated") & (m.source_type == "editorial")]
    own = m[(m.press_status == "corroborated") & (m.source_type != "editorial")]
    return ("\n| Press (GDELT → article), same 55 issuers | " +
            f"queried successfully {len(ok)}/{len(q)} (rest rate-limited or not attempted); issuers with a linked article "
            f"{linked}/{len(ok)} queried; persons corroborated by **editorial (third-party)** press {len(third)}, by company "
            f"press release {len(own)}; see `data/processed/press_*.csv` |")


def run() -> dict[str, pd.DataFrame]:
    con = duckdb.connect()
    con.execute(f"CREATE TABLE filings AS SELECT * FROM read_csv_auto('{PROCESSED / 'filings.csv'}', all_varchar=false, types={{'cik':'VARCHAR'}})")
    con.execute(f"CREATE TABLE persons AS SELECT * FROM read_csv_auto('{PROCESSED / 'related_persons.csv'}', types={{'cik':'VARCHAR'}})")
    con.execute(f"CREATE TABLE classified AS SELECT * FROM read_csv_auto('{PROCESSED / 'classified_issuers.csv'}', types={{'cik':'VARCHAR'}})")
    frame = pd.read_csv(PROCESSED / "frame_summary.csv")
    snap = pd.read_csv(RAW / "edgar_index_formd_rows.csv.gz", usecols=["date_filed"])
    frame_first, frame_last = snap.date_filed.min(), snap.date_filed.max()
    eval_note = "Precision/recall not yet measured (Part 3 pending)."
    for tag, label in (("v1", "frozen classifier v1"), ("v2_post_freeze", "POST-FREEZE classifier (tuned on the test labels; optimistic)")):
        eval_file = OUTPUT / f"eval_{tag}.json"
        if eval_file.exists():
            op = json.loads(eval_file.read_text())["all_labels"]["per_class"]["operating"]
            eval_note = (f"Measured on 50 hand labels for the {label} (`output/eval_{tag}.json`): operating precision "
                         f"{op['precision']} ({op['tp']}/{op['predicted']}; 95% CI {op['precision_ci95']}), recall {op['recall']} "
                         f"({op['tp']}/{op['support_true']}; 95% CI {op['recall_ci95']}).")
            break  # v1 is the headline whenever it exists
    res = {name: con.execute(sql).df() for name, sql in queries().items()}
    OUTPUT.mkdir(exist_ok=True)
    for name, df in res.items():
        df.to_csv(OUTPUT / f"coverage_{name}.csv", index=False)

    h = res["headline"].iloc[0]
    if h.n_filings != h.n_distinct_accessions:
        raise SystemExit("[coverage] duplicate accessions in filings table")
    ni = res["named_individuals"].iloc[0]
    uf = res["useful_funnel"].iloc[0]
    n = int(ni.denominator_filings)
    md = [
        "# Part 1 — Coverage of Form D filings for the Wealth Graph\n",
        "## How the sample was produced",
        f"- Frame: all distinct `D` and `D/A` accessions in the EDGAR quarterly `form.idx` files filed "
        f"{frame_first} to {frame_last} (the last filing date in the index at retrieval; window start {WINDOW_START}). "
        f"{int(frame.n.sum()):,} filings: " + ", ".join(f"{r.form_type} {r.n:,}" for r in frame.itertuples())
        + ". Joint filings appear under several CIKs in form.idx and are counted once per accession.",
        f"- Sample: {SAMPLE_SIZE} accessions drawn uniformly at random (seed {SEED}); each `primary_doc.xml` parsed. "
        f"As-of date {AS_OF}. Index URLs and retrieval times: `data/processed/frame_sources.csv`.",
        f"- Parsed {int(h.n_filings)} filings = {int(h.n_distinct_accessions)} distinct accessions from "
        f"{int(h.n_distinct_issuers)} distinct issuer CIKs; {int(h.n_new_D)} new (D), {int(h.n_amendments)} amendments (D/A), "
        f"{int(h.n_joint_filings)} joint filings. Filed {pd.Timestamp(h.first_filed_in_sample).date()} to {pd.Timestamp(h.last_filed_in_sample).date()}.",
        "",
        "## Headline shares (denominator = sampled filings)",
        "| Metric | Value |", "|---|---|",
        f"| ≥1 related-person row of any kind | {_share(int(ni.with_any_related_person_row), n)} |",
        f"| ≥1 **named individual** (organisation/placeholder names excluded, D4) | {_share(int(ni.with_named_individual), n)} |",
        f"| ≥1 named individual who is an Executive Officer | {_share(int(ni.with_named_individual_exec_officer), n)} |",
        f"| Issuer predicted **operating company** (classifier v1) | {_share(int(uf.predicted_operating), n)} |",
        f"| …operating with high classifier confidence | {_share(int(uf.predicted_operating_high_conf), n)} |",
        f"| Predicted operating with ≥1 named (uncorroborated) individual | {_share(int(uf.operating_with_named_individual), n)} |",
        corroboration_row(),
        "",
        "**Reading the operating rows.** They are classifier-v1 predictions, not verified facts. " + eval_note +
        " The intervals cover sampling error only, not classifier error. Apart from bank holding companies (rule O1), "
        "'operating' is the classifier's default when no vehicle evidence is found (rule O2), so low-confidence "
        "operating rows have little positive evidence. "
        "Named individuals are names on the filing. Corroboration (website so far) is reported separately, with its own denominator.",
        "",
    ]
    for name, title in [("by_jurisdiction", "By state/country of registration (jurisdictionOfInc)"),
                        ("by_entity_type", "By entity type"),
                        ("by_hq_state", "By headquarters state (kept separate from registration, D2) — top 15"),
                        ("jurisdiction_vs_hq", "Delaware-registered filings by HQ state — top 10"),
                        ("by_class", "By predicted class (classifier v1)")]:
        df = res[name].head(15) if name == "by_hq_state" else res[name]
        md += [f"## {title}", df.to_markdown(index=False), ""]
    (OUTPUT / "coverage.md").write_text("\n".join(md))
    print(f"[coverage] n={n}; named individual {int(ni.with_named_individual)}; operating {int(uf.predicted_operating)} "
          f"-> output/coverage.md")
    return res
