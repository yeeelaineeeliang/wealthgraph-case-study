# Wealth Graph case

This pipeline measures how much of the SEC Form D population (filed 2025-06-04 to 2026-12-03) is useful for finding private wealth. It also confirms who is behind operating issuers using two further public sources, classifies each issuer as an operating company or an investment vehicle, and scores 30 individuals. Every output figure traces back to a cached source document with a retrieval date.

- **Results:** [Elaine_Liang_WealthGraph_Case_Writeup.pdf](Elaine_Liang_WealthGraph_Case_Writeup.pdf) (two-page write-up)
- **Every decision, audit verdict and error found:** [DECISIONS.md](DECISIONS.md)

## Run

Requires Python 3.10+.

```bash
uv venv && uv pip install -e .        # or: python -m venv .venv && .venv/bin/pip install -e .
.venv/bin/python -m wealthgraph all   # rebuilds all outputs from cached raw data (offline, ~2 s)
```

The default run is offline. It replays `data/raw/http/`, which holds every response received, including failures, so the outputs reproduce byte for byte.

To re-fetch from the network:

```bash
export SEC_USER_AGENT="Your Name your.email@example.com"   # SEC requires a contact
.venv/bin/python -m wealthgraph all --live
```

Live mode fetches only what is missing, and retries rate-limited requests. Expect 10+ minutes, mostly waiting on GDELT.

## Pipeline

| Stage | Does | Output |
|---|---|---|
| `sample` | Draws 300 Form D filings from the EDGAR indexes (seeded). | `data/processed/sample_filings.csv` |
| `formd` | Parses each filing's XML. | `filings.csv`, `related_persons.csv` |
| `labelsheet` | Draws the 50 test issuers for hand labelling. | `data/labels/evidence_sheet_test.csv` |
| `classify` | Rule classifier, frozen at git tag `classifier-v1`. | `classified_issuers.csv` |
| `evaluate` | Scores the classifier against the hand labels. | `output/eval_v1.json` |
| `web` | Source 2: company websites. | `web_person_matches.csv` |
| `press` | Source 3: press articles found through GDELT. | `press_person_matches.csv` |
| `coverage` | Part 1 figures (SQL in `src/wealthgraph/sql/`). | `output/coverage.md` |
| `score` | Part 4 records. | `output/scored_30.csv` |

Run a single stage with `python -m wealthgraph <stage>`.

## How a person gets confirmed

A name match alone never confirms anyone. Every website or article must first be tied to the *legal issuer* through an independent anchor. The person's title must then fit their Form D role. All other outcomes are kept with a reason, never dropped or promoted.

```mermaid
flowchart TD
    FD["Form D filing<br/>(legal issuer, named people, roles)"] --> CL{"Classifier:<br/>operating?"}
    CL -- "no (fund / SPV / holding)" --> OUT1["not searched"]
    CL -- yes --> SRC["Search sources"]

    SRC --> WEB["Company website<br/>(guessed domain)"]
    SRC --> PRESS["Press article<br/>(found via GDELT)"]

    WEB -- "parked, redirected,<br/>or empty page" --> REJ["rejected:<br/>no domain attributed"]
    PRESS -- "query rate-limited<br/>or not attempted" --> NQ["press_not_queried<br/>(not 'no press')"]

    WEB --> ANCHOR{"Shows issuer name<br/>AND an independent anchor?<br/>HQ city · full legal name ·<br/>Form D person with matching title"}
    PRESS --> ANCHOR
    ANCHOR -- no --> REJ2["rejected<br/>(e.g. planar.com, Xona Canada)"]
    ANCHOR -- yes --> NAME{"Person's full name<br/>on the page?"}
    NAME -- no --> NOS["not found"]
    NAME -- yes --> ROLE{"Title right after the name<br/>fits the Form D role?"}
    ROLE -- no --> UNR["unresolved<br/>(kept, with reason)"]
    ROLE -- yes --> OK["confirmed<br/>+ URL, retrieval date, supporting text"]
    OK -.-> TAG["press is also tagged:<br/>editorial (third-party) vs<br/>company press release"]
```

Each outcome above is a status in `data/processed/web_person_matches.csv` or `press_person_matches.csv`.

**Folders:**
- `src/wealthgraph/`: code
- `data/raw/`: cached source responses
- `data/processed/`: intermediate tables
- `data/labels/`: hand labels, which are an input and are never overwritten
- `output/`: deliverables

## What breaks first

1. **Press (GDELT).** The API is aggressively rate-limited. Unqueried issuers are recorded as `press_not_queried`, not as "no press", and a `--live` rerun resumes them.
2. **Company websites.** Domains are guessed, and sites change. A failed check leaves the issuer unverified; it never attributes the wrong company.
3. **EDGAR index format.** If the layout changes, the run stops with a clear "zero rows" error instead of building a partial sample.
4. **Form D XML.** Missing tags become nulls, counted in `data/processed/formd_missing_fields.csv`.

## Notes

- **Sources:** only public ones (SEC EDGAR, company websites, GDELT and the linked articles). Nothing behind a login, and no paid data.
- **Privacy:** addresses never appear in outputs, and no one named in the data was contacted. The repo is private because outputs pair real names with wealth estimates.
- **AI use:**
  - Claude (Claude Code) wrote the code and drafted these documents.
  - An independent auditor agent, defined in `.claude/agents/`, reviewed each part. Its verdicts are recorded in DECISIONS.md.
  - The author labelled the 50 issuers by hand and made the decisions.
