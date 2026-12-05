# Decision log

Running log, appended as decisions were made (times are NYC, 4 Dec 2026). Each entry records what
we chose, the alternatives, the evidence and reason, the trade-off, and what would make us revisit it.
A separate **Errors found** section records real mistakes when they happened.
AI assistance: Claude (Claude Code) drafted the code and these entries; the author reviewed and decided every entry. See WRITEUP.md, "AI use".

---

### D1 — Sampling frame: EDGAR quarterly form indexes, not the SEC Form D bulk data sets (20:25)
- **Chose:**
  - Every `D` and `D/A` row in `full-index/{2025Q2..2026Q4}/form.idx`, filed 2025-06-04 to 2026-12-03 (the last date in the index at retrieval, 2026-12-05 01:25 UTC).
  - That gives 92,423 filings (58,958 D, 33,465 D/A).
  - From these, a seeded uniform random sample of 300 accessions (seed 20261204), then `primary_doc.xml` fetched for each.
- **Alternatives:**
  - The SEC Form D quarterly bulk data sets: a full census, one download per quarter.
  - Scraping all ~92k filings.
- **Evidence / reason:**
  - The bulk sets are published with a lag and do not cover the last months of the 18-month window. The index covers to the day.
  - 300 XML fetches take about 1 minute at our 6 req/s limit.
- **Trade-off:**
  - We report sample estimates, not census counts. The 95% margin on a 50% share is about ±5.7 pp.
  - Small states and entity types get few or no observations.
- **Revisit if:** precise per-state counts are needed. Then use the bulk sets for the overlapping quarters plus the index for the tail.

### D2 — State table uses jurisdiction of registration; HQ state kept separately (20:25)
- **Chose:** `jurisdictionOfInc` for the "state of registration" breakdown, as the brief asks. `issuerAddress/stateOrCountry` is kept as `hq_state` in its own table.
- **Alternatives:** report HQ state only, or a combined field.
- **Reason:** a Delaware registration says little about where the business operates or where its people live. The difference between the two tables is itself the coverage gap the brief describes.
- **Trade-off:** two tables instead of one.
- **Revisit if:** the bank's reach is regional. Then HQ state becomes the primary cut.

### D3 — Counting units: accession for filings, CIK for legal issuers, previousAccessionNumber for offerings (20:25)
- **Chose:**
  - Each accession counts once in the filing coverage, with amendments (D/A) included.
  - For classification, legal issuers are deduplicated on the primary-issuer CIK, using the latest sampled filing.
  - Amendments are linked to their original via `previousAccessionNumber`, never by assuming one CIK = one offering.
  - Joint filings (`issuerList` present) are counted under the primary issuer and flagged `is_joint_filing`.
- **Alternatives:** drop D/A; deduplicate filings by CIK.
- **Reason:**
  - The brief asks about filings.
  - One CIK can run several offerings.
  - In a joint filing, a related person may belong to a co-issuer.
- **Observed:** 300 sampled filings came from 300 distinct CIKs, so there was nothing to collapse in this sample.
- **Revisit if:** the sample is enlarged enough for CIK collisions to matter.

### D4 — "Named individual" requires a real first name and no organisation token (20:35)
- **Chose:** a related person counts as an individual only if neither name field is a placeholder (N/A, none, …) and the full name contains no organisation token (LLC, LP, Inc, Ltd, Fund, Capital, Management, GP, Holdings, Trust, …).
- **Alternatives:** count every related-person row (the naive approach).
- **Evidence:** the first filing inspected listed `firstName=N/A, lastName=0x Limited` as a Promoter. That is an organisation stored in the person fields.
- **Trade-off:** surnames such as "Trust" or "Capital" would be missed. False negatives are accepted in exchange for not inflating coverage.
- **Revisit if:** the false-negative list (`related_persons.csv`, `is_individual = False`) shows real people being excluded.

### D5 — Labelling set: 50 unique issuers drawn uniformly at random; dev set of 15 drawn from the rest (20:40)
- **Chose:** seeded uniform draws (seed+1) from the 300 sampled issuers. The test set is fixed before any classifier code exists.
- **Alternatives:** stratify or oversample operating companies so that class has more support.
- **Reason:** a uniform draw measures performance on the population the dataset actually faces. The feedback we followed asked for a random draw.
- **Trade-off:** the 50 are dominated by funds and SPVs, as the population is. Operating companies have small support, so per-class operating metrics will be wide; support is reported next to every metric.
- **Revisit if:** operating-class precision is the decision metric. Then draw a second, operating-enriched set.

### D8 — Part 1 metric definitions and denominators (20:45)
- **Chose:** every headline share uses the 300 sampled filings as its denominator, with a Wilson 95% interval.
  - Person-level conditions are tested with `EXISTS`/`COUNT(DISTINCT accession)`, so a filing with 40 related people counts once.
  - pandas reproduces the SQL figures independently (260 / 214 / 205 / 55).
- **Three tiers are reported, never merged:**
  1. any related-person row (100%)
  2. a **named individual** (86.7%)
  3. a named individual who is an **Executive Officer** (71.3%)
  - "Independently corroborated person" is a separate figure with its own denominator (Part 2). It is not inferred from (2).
- **"Operating" share:** a classifier-v1 output (18.3%, 14.7% at high confidence). It must always be quoted next to the measured precision.
- **Alternatives:** counting person rows (1,075) instead of filings; quoting a single "has people" number.
- **Trade-off:** more numbers to read. Without them, though, a fund that lists only its GP LLC would look "covered".
- **Revisit if:** the bank needs issuer-level rather than filing-level coverage. They are identical in this sample (300 filings, 300 CIKs) but will diverge in larger samples.

### D10 — Part 2 source 1: official company websites, strict three-part test (21:20)
- **Chose:** guessed domains (`{name}.com/.ai/.io`, plus a variant with generic tail words dropped, plus a manual-override CSV, currently empty), robots.txt respected, 7 standard paths (/, about, about-us, team, our-team, company, leadership).
- **A person counts as corroborated only if all three hold:**
  1. **Verified domain:** the homepage shows the legal-name core, AND there is no off-domain redirect, AND there is an **independent anchor** (Form D HQ city, the full legal name with its suffix, or a Form D person with a compatible title).
  2. The person's first and last name appear on that domain.
  3. The title right after the name is compatible with the Form D relationship.
  - Name-only hits are kept as `unresolved`. Every hit stores page URL, retrieval time, the supporting text snippet, and all titles seen on the site.
- **Scope:** the 55 issuers classifier v1 predicts as operating. Funds and SPVs rarely have team pages and are not Part 4 targets. The denominator is stated as "attempted issuers", not the full sample.
- **Evidence (manual probe of 5, then the full run):**
  - A 200 response is not evidence: therini.com is a for-sale page, and polyarc.com redirects to Shimadzu.
  - Result: 19/55 domains verified; 13/55 issuers (23.6%) have ≥1 corroborated person; 25/223 named individuals corroborated, 2 unresolved.
- **Alternatives:**
  - Search APIs to find domains: paid or keyed, excluded.
  - LinkedIn: behind a login, excluded.
  - Accepting a domain on name match alone: rejected, see E6.
- **Trade-offs:**
  - **Recall is low.** Corrected after audit A2: most short pages were **parked "/lander" domains**, not JavaScript sites. After audit A2-recheck, 2 issuers end as `possible_js_site_unverified`. Only **Intuitive Autonomy** plausibly has a JavaScript-rendered site. Planar's flag comes from planar.ai, a different company (a digital-transformation consultancy). gsfinance.com is a parked "Resources and Information" page, now caught by the parked check. Domains that don't follow the name pattern are missed (finwavesemi.com).
  - **Single observation for 4 people.** Their domain was verified only by their own name and title (Epoch/Aceti, Babyark/Mindel, Kippy/Palivathukal, PRhobe/Pearce). For them, "verified site + corroborated person" is one observation, not two. They are flagged in `domain_verified_only_by_this_person`.
  - **Not third-party.** The issuer publishes its own website, so this source is independent of EDGAR but not of the company itself.
  - **Visibility bias.** Issuers with polished sites are over-represented among the corroborated.
  - **Nicknames are missed.** "Mike Ross" does not match "Michael Ross".
- **Revisit if:** a licensed search API is available (domain discovery), or a headless browser is allowed (JavaScript sites).

### D11 — Part 2 source 2: press, discovered via GDELT, evidenced by the article itself (21:20)
- **Chose:** the GDELT DOC 2.0 API (public, no key, no login): a quoted legal-name-core query over the sample window, English results, titles containing the name's first distinctive token (fetch filter only), at most 10 articles per issuer (raised from 5 after Xona's Series D article was crowded out by look-alike "Canada" articles). Then each article page is fetched.
- **An article counts for the issuer only if** its text shows the name core AND an independent anchor (Form D HQ city, or a Form D person with a compatible title). This is the same rule as websites (E6).
- **A person counts as press-corroborated only if** they appear in a linked article with a compatible title, either after the name or ≤40 characters before it ("Xona CEO Brian Manning").
- **Articles are tagged** `editorial` or `company_press_release` (wire domains and press-release paths). A press release is written by the company and **is not third-party evidence**.
- **Funding, valuation and exit sentences** are kept with the article date as Part 4 inputs.
- **Alternatives:**
  - Google News RSS: its links are redirect wrappers, not article URLs (probe), so it was rejected as an evidence source.
  - Paid news APIs: excluded.
- **Probe evidence:** GDELT returned dated direct URLs for Xona, and also a look-alike entity, "Xona Space Systems **Canada**" (a subsidiary). That is why the anchor rule applies to press too.
- **Trade-offs:**
  - Slow: GDELT throttles, so we space requests 10 s apart.
  - Coverage is biased toward well-covered issuers.
  - Raw cache keeps full article HTML so offline replay is exact. A production system should keep only the evidence snippets and URLs, for copyright reasons.
- **Revisit if:** a licensed news API is available.

### D12 — Part 4 scoring: selection, wealth bands, liquidity, introduction path (22:15)
- **Selection (deterministic, no padding):**
  - First, all 25 website-corroborated people at v1-operating issuers.
  - Then executive officers at issuers with an **editorial** press article linked to the issuer: Polyarc ×3, Tycho ×2.
  - That gives 30 records with a shortfall of 0. The funnel is in `output/scored_30_funnel.csv`.
  - The 5 additions are `named_only`, a lower identity tier, and the column says so.
  - Bias: selection favours issuers with websites or press (visibility bias).
- **Wealth band = paper stake in this issuer only, never total net worth. Three bases:**
  1. `valuation_evidenced (stake assumed)`: a dated valuation from editorial press times an assumed stake. This is Xona only: $2.45B, giving $100M+ for co-founder/CEO Manning.
  2. `conditional_scenario (low confidence)`: the Form D **equity amount sold** (not the offering amount), divided by an assumed 15–25% of the company sold in the round, gives an implied post-money. That is multiplied by an assumed stake: founder executive 5–25%, non-founder executive 0.25–2%. 13 records.
  3. `insufficient evidence`: non-executive directors (holdings likely through a fund), offerings mixing equity and debt (not separable), option-only offerings, or nothing sold. 16 records.
  - **These ranges are the author's assumptions, not sourced benchmarks.** "Founder" is credited only when "founder" appears in the title text right after the person's name.
  - Closure evidence overrides the band (Polyarc: shut down Sept 2026, so its stake is likely ~0).
- **Liquidity:** dated milestones only.
  - "Unlikely" when closure is evidenced (Polyarc ×3).
  - Otherwise "Cannot tell", citing the latest dated milestone. A financing round dates the company's stage, not an exit.
  - An S-1 or draft registration filing would only be treated as a filing step; none was found.
- **Introduction path:** rated only from verified relationships.
  - Moderate: a co-listed director is described in press as a partner at an investor (BiomEdit: Brett Wong, Anterra Capital; the source is a company press release).
  - Weak: Form D co-listing only.
  - None verified: no co-listed individuals.
  - The bank's own reach is always "unknown"; we hold no client network.
- **Provenance:** every field has `*_source_url` and `*_retrieved_at`, asserted in code. Derived fields carry their inputs and assumptions in text. No addresses.
- **Alternatives rejected:** a cumulative raise → valuation → stake chain presented as an estimate (feedback: valuation and ownership stay unresolved); padding to 30 with weaker identities hidden.
- **Revisit if:** cap-table data, priced-round valuations or a bank client network become available.

### D13 — Part 3 results: headline is frozen v1; no post-freeze tuning (22:40)
- **Handoff:**
  - The author's `labelled_50.csv` covers 50 unique issuers, matching the test split exactly. Every label is one of the 4 classes.
  - Labels: 29 fund, 10 SPV, 8 operating, 3 shell/holding. 14 are marked ambiguous.
  - `classify.py` is byte-identical to tag `classifier-v1` (fcb6361), which was committed before the labels existed.
- **Measured (`output/eval_v1.json`), n=50, accuracy 0.78:**
  - **operating:** precision 0.889 (8/9), recall 1.0 (8/8)
  - fund: P 0.833 (25/30), R 0.862 (25/29)
  - spv: P 0.5 (5/10), R 0.5 (5/10)
  - shell_holding: P 1.0 (1/1), R 0.333 (1/3)
  - On the 36 clear labels, accuracy is 0.917. There, shell_holding is undefined: 0 true, 0 predicted.
  - High-confidence predictions are 0.818 accurate; low-confidence ones 0.5.
- **Error patterns:**
  1. **Fund ↔ SPV (9 of 11 errors).** "a Series of" vehicles that the author judged multi-deal funds, 3 of them ambiguous. Plus "Fund"-named single-project vehicles (EB-5 Tamarack, ALC 135, Tierra Viva) and a single-acquisition LLC (Vesalius), whose single purpose appears only in sources outside Form D.
  2. **Holding of an operating business called operating:** Llama Group SA, which holds Winamp. This is the predicted unsolvable pattern.
- **Chose not to tune (no v2):** with 22 minutes of budget left, any rule change would be tuned on the test set and would need a fresh test sample to mean anything.
- **Revisit with:** a second labelled sample; an external-evidence feature (sponsor or project pages) for single-project detection.

### D14 — Sources excluded, and the write-up revision (22:55)
- **Excluded sources (moved here from the write-up):**
  - Delaware registry: paid per record.
  - California bizfile: captcha.
  - LinkedIn, Crunchbase, PitchBook: login or paid.
  - Google News RSS: redirect links, not article URLs.
  - Form 4/13D/13G: they cover public-company insiders only.
  - NY open data: not attempted, for lack of time.
- **Write-up revised after review feedback:**
  - The opening states what was measured (55/300 flagged; 13/55 website-confirmed; 1 editorial confirmation of an already-confirmed person), not a population estimate.
  - Press is reported as 24 ok / 16 rate-limited / 15 not attempted.
  - Leads are separated from what was verified.
  - ALC 135 and Tierra Viva are described as *possible* examples of the Tamarack pattern.
  - The next step is now the single-deal-evidence test on a fresh sample, replacing "an LLM pass".
  - Evidence files and traced filings are linked. The audit history stays here.
- **Scoring labels changed to match (`score.py`):**
  - Bands carry their assumption ("$100M+ under assumed 5%–25% stake"; "… (scenario: assumed round share and stake)").
  - Polyarc is "insufficient evidence (company reported closed; shareholder recovery unknown)", not "stake likely ~0".
  - "Moderate" introductions are renamed "Possible route (to verify)".
  - No selection, number or provenance changed.
- **Second review round (23:00):**
  - **Applied:**
    - Mismatches are now called "disagreements" (Llama and Lakeview carry ambiguous labels).
    - The E2 test-field disclosure is restored in the write-up.
    - Each traced example links the evidence that decided it (Xona: website + article; Tamarack: sponsor document).
    - "Title next to the name" is used, because press also accepts a title just before the name.
    - The liquidity breakdown is restored.
    - Press is "16 rate-limited + 15 not reached".
    - Dollar signs are replaced with "USD" (GitHub renders `$…$` as math).
  - **Not applied:** the suggested relabelling disclosure ("36 chosen with AI review, 1 delegated, 13 AI drafts"). The author confirmed all 50 labels are their own.

### D9 — Freeze the classifier before reading the labels (planned 20:40)
- **Chose:**
  - The classifier is committed and tagged `classifier-v1` before `labelled_50.csv` is read.
  - The headline metrics are v1 only.
  - Any change made after seeing errors is reported as v2, "tuned on the test set", with its own commit hash.
- **Reason:** otherwise the 50 labels stop being an independent test.
- **Revisit if:** never, for this submission.

### D6 — Rule classifier with explicit tie-breaks and confidence, not a trained model or LLM (20:45)
- **Chose:** ordered rules in `classify.py`. Families run in order: single-deal (S), then fund/manager (F), then holding (H), then operating as the residual (O). Each prediction carries a `reason` and a `confidence`.
- **Alternatives:**
  - A trained model: only 50 labels exist, and they are the test set.
  - An LLM zero-shot classifier: needs an API key on the reviewer's machine, costs money and is non-deterministic.
- **Trade-off:** rules miss cases their names don't anticipate, and the coverage figures inherit those errors.
- **Key tie-break:** single-deal evidence outranks fund evidence. In the pool, 54 of 165 "Pooled Investment Fund" issuers carry SPV, series or co-invest names, so industry alone would call every one of them a fund.
- **Operating needs positive evidence for high confidence:** at least two of an operating industry, a corporation, a disclosed revenue range and a **named individual executive officer**. Without a named executive, the confidence is always low.
- **Revisit if:** the low-confidence share stays high after labelling. Then add an LLM pass for low-confidence rows only, scored against the same frozen labels.

### D7 — Classify the legal issuer, not the brand (20:45)
- **Chose:** "GROQ Opportunity 7 a Series of CGF2021 LLC" is an `spv`, even though Groq the brand is an operating company.
- **Reason:** the Wealth Graph needs to know whose money sits in the vehicle. The brand's operators are not this issuer's related persons.
- **Trade-off:** the target brand is a useful lead, and is not yet extracted into its own field (left partial; see WRITEUP).

---

> **Note on git history:** this submission repo has a single commit, because the development history was squashed for submission. Commit hashes and the `classifier-v1` tag cited below refer to the development repository, which is kept unchanged and private and is available on request. That history shows `classify.py` was committed and tagged (`fcb6361`, 19:33 NYC) before `labelled_50.csv` existed (`ff24bb5`, 21:43 NYC). The independent audit verified this (A5).
>
> **Note on the write-up file:** the final write-up is `Elaine_Liang_WealthGraph_Case_Writeup.pdf` (2 pages). Earlier entries below refer to `WRITEUP.md`, its Markdown draft, which has been removed from the submission.

## Audit verdicts (independent wealthgraph-auditor, per CLAUDE.md)

**How the auditor was run:** the project agent `.claude/agents/wealthgraph-auditor.md` was not loadable in this session, because the session was started from the parent folder. It was therefore run as a general-purpose subagent given the **verbatim** auditor definition. It worked read-only on the repo, with scratch files in /tmp/claude-501/audit/.

### A1 — Part 1, snapshot `c101956` (21:00): **REVISE**
- **Reproduced independently:**
  - **Frame:** 92,423 accessions, 2025-06-04..2026-12-03.
  - **Sample:** the seed-20261204 redraw matches exactly.
  - **Re-parse:** all 300 XMLs and all 1,075 person rows match.
  - **Headline figures:** 260 / 214 / 205 / 55 / 44, Wilson CIs included, with no double counting from the person join.
  - **Traces:**
    - a joint filing indexed under a co-issuer CIK is correctly keyed to the primary CIK
    - "LLLP / WS MANAGEMENT" is correctly excluded
    - "OCRA Senior Opportunity Partners, LLC" is predicted operating (low confidence, "signals: none"), but its only related persons are a GP LLC and that LLC's manager, so it looks like a vehicle
  - **Evidence behind the material finding:** 7 of 55 operating predictions have at most one positive signal (6 have only a named executive officer, and OCRA has none). 54 of 55 come from the O2 default; 1 is O1, a bank holding company.
- **Material finding:** `coverage.md` presented the operating share as validated. It pointed to a non-existent `eval_v1.json`, used the label "usable slice", and did not say the CI covers sampling error only.
  - *Fix:* the note now says precision/recall is not yet measured, the CI covers sampling error only, and operating is the O2 default. It switches automatically to the measured numbers once `eval_v1.json` exists. The row was renamed "predicted operating with ≥1 named (uncorroborated) individual".
- **Minor findings, all fixed or noted:**
  - The actual cutoff (2026-12-03) is now stated.
  - "Distinct accessions" replaces "every row".
  - The failure log and the leftover first-draw XMLs are noted in E1.
- **Left unverified by the auditor:**
  - completeness of the frame (the full index files are not committed)
  - whether cached XML still matches live EDGAR
  - operating-share accuracy, which waits for Part 3
- **Open item:** recheck the operating share after Part 3 (CLAUDE.md).

### A2 — Part 2 step 1 (websites), snapshot `5bc7032` (21:15): **REVISE**
- **Reproduced:**
  - **Text extraction:** anchors and person titles were checked with the auditor's own HTML parser.
  - **Rejections are correct:** Planar, Bluefields, Polyarc, Patrol 6 (conservative miss).
  - **Recount:** 13/55 issuers and 25/223 people (Wilson 14.4–36.3%).
  - **Offline replay:** byte-identical; negative entries replay; deleting one cached body logs the failure and the run continues.
- **Material finding:** a page under 300 characters returned `no_readable_text` immediately. That attributed the domain to the issuer, stopped the candidate search (11 issuers had untried candidates), and was misdocumented as "JavaScript-rendered". 10 of the 13 were parked "/lander" pages.
  - **Root cause:** the same "a fetched page proves something" assumption as E6, left in one branch.
  - **Fixed at the source (E8).**
- **Also fixed:**
  - Suchan's role is now cited from the nearest compatible title.
  - A single-observation flag was added.
- **Independence note accepted:** websites are issuer-published, so they are not third-party evidence. Press (source 2) supplies the third party.

### A5-recheck / final — HEAD `1bb91d1` (22:55): **PASS. Part 3 is closed; all parts passed.**
- **Reproduced:**
  - The confusion counts and caveats are fixed.
  - Every write-up number matches the outputs: Part 1, eval, scored counts, web and press figures, and the Xona trace.
  - The README is accurate.
  - In a `git clone`, `python -m wealthgraph all` leaves `git status` empty: every tracked file, including `eval_v1.json`, `data/raw` and `data/labels`, is byte-identical.
- **"The author hand-labelled the 50"** cannot be verified from git; it is the author's statement.
- **Small fixes applied:**
  - §6 browser wording corrected.
  - In a copy without `.git`, `evaluate` now reports "freeze unverifiable (no git metadata)" and keeps writing `eval_v1`, instead of a false post-freeze warning.

### A5 — Part 3, snapshot `ff24bb5` (22:50): **REVISE**
- **Reproduced:**
  - All 300 issuers have exactly one class.
  - The labels match the test split: 50 unique.
  - `labelled_50.csv` was first committed at `ff24bb5`. `classify.py` was only ever committed at `fcb6361` and equals the tag; `is_frozen_v1` is true.
  - Every metric matches `eval_v1.json`.
  - The Tamarack explanation is supported by the Form D fields.
  - Part 4 issuers in the test set (Tycho AI, PRhobe) are both labelled operating, so there is no contradiction.
- **Not verifiable from git:** when the labels were first opened, and who wrote them.
- **Material finding:** the write-up swapped the confusion counts. Correct: 4 funds → SPV, 5 SPVs → fund, and the 2 other errors are shell/holding issuers (Llama → operating, Lakeview → SPV).
- **Fixed:**
  - Corrected confusion counts and the auditor's caveats added to the write-up: 14 ambiguous labels; the labelling rule starts from Form D fields, so agreement partly reuses the same evidence; operating recall rests on 8 cases.
  - `coverage.md` now shows the 95% CIs for operating precision and recall.
- **Dependent recheck (CLAUDE.md):** the Part 1 operating share now quotes measured precision 0.889 (8/9), recall 1.0 (8/8). No Part 4 record is contradicted by a label.

### A4-recheck — snapshot `03860a5` (22:35): **PASS** (Part 4 closed, pending the Part 3 recheck)
- **Reproduced:**
  - Only Northern Discovery has listing evidence, with no false hits.
  - The smallest sale still in a conditional band is $2.0M (Babyark).
  - The BiomEdit wording is fixed.
  - Web outputs are unchanged apart from the new column.
  - Offline `all` is byte-identical.
  - The write-up counts match the data.
- **Noted miss:** Smith Micro Software (Nasdaq-listed, per the auditor) is not detected, because its cached pages show no ticker. None of its people are in the 30, so no output changes. It is noted in the write-up.

### A4 — Part 4, snapshot `c06554c` (22:30): **REVISE**
- **Reproduced:**
  - 30 rows, 30 distinct people, 15 issuers, with no empty provenance.
  - The Manning valuation sentence really is about Xona.
  - Manzar is a founder, from the title after his name.
  - The Polyarc closure is supported (Push Square, 11 Sep 2026).
  - The insufficient-evidence cases are correctly withheld.
- **Material findings:**
  1. Northern Discovery Metals is **listed** ("CSE: NOR OTCQB: NDMTF" on its verified site), yet it was scored as a private stake with "Cannot tell" liquidity.
  2. Tiny sales ($52K–$240K) were treated as full priced rounds, producing "<$1M" bands that come purely from the assumptions.
- **Fixed (E10):**
  - The website step records `listing_evidence`. The scorer marks those records "insufficient evidence (public company)" with liquidity "Already listed".
  - A **$1M minimum equity amount sold** is required before any round scenario; below it, the result is "insufficient evidence (partial or early tranche)".
- **Minor fixed:** the BiomEdit introduction text now says the source is a company press release and that the director-to-firm link rests on a name match.
- **Carried forward:** PRhobe (CIK 2161210) is in the test set. All 30 records depend on the v1 operating prediction, so recheck them after the labels.

### A3-recheck — snapshot `1f0efa4` (22:20): **PASS. Part 2 is closed.**
- **Reproduced:**
  - `host_of()` is used in both steps.
  - The PR Newswire URL is now tagged as a press release.
  - The press row in `coverage.md` is correct.
  - An offline `python -m wealthgraph all` in a disposable copy exits 0, and every processed CSV, output CSV and `coverage.md` is byte-identical.
- **Nit:** besides the 4 Llama Group rows, 12 web rows (Polyarc, DVM, Artis) changed only in their `reason` text: the redirect host is now written without "www."/":443". This is cosmetic; no outcome changed.

### A3 — Part 2 step 2 (press) and Part 2 overall, snapshot `6397501` (22:15): **REVISE**
- **Reproduced:**
  - **Linked articles:** Polyarc (IGN: Seattle studio shutting down), Xona (anchored by "spacecraft production in Burlingame") and Tycho ("CAMBRIDGE, Mass." dateline) are correctly linked. The "Xona Space Systems Canada" article without an anchor is correctly rejected.
  - **People:** Manning is editorial-corroborated; Wong is correctly unresolved.
  - **Query status:** 24 ok, 16 HTTP 429, 15 not attempted, matching the manifest. All 104 `press_not_queried` rows are honest.
  - **First single-command check:** `python -m wealthgraph all`, offline in a disposable copy, rebuilds every processed CSV and `coverage.md` byte-identically.
- **Material finding:** the BiomEdit source is a **PR Newswire release** (`prnewswire.com:443/news-releases/…`) but was tagged `editorial`. The host comparison used `netloc`, which includes the port, and the wire-path pattern lacked "news-releases".
  - **Root cause:** the same netloc comparison sat in the website step's same-site check.
  - **Fixed at the source** with a shared `http.host_of()` (hostname, no port, no "www."), used by both steps, and "news-releases" was added to the path pattern.
- **Effect:**
  - Schacht is now `company_press_release`, so **editorial (third-party) press corroborates exactly 1 person (Manning)**.
  - In the website step, llama.ai → us.llama.ai is now correctly treated as the same site (a subdomain). It is still unverified (short page), so no attribution changed: 4 Llama Group person rows moved from `no_verified_domain` to `possible_js_site_unverified`. All other web outcomes are identical.
- **Minor fixed:**
  - D11 now says 10 articles, not 5.
  - `coverage.md` has a press row.
- **Gaps carried into the write-up:**
  - Weak independence: websites are self-published, and press adds no newly corroborated person; both press-corroborated people were already website-corroborated. Press does add issuer-level links for Polyarc and Tycho, and the Polyarc shutdown.
  - Press coverage is partial (31/55 queries unqueried).
  - No live run on another machine.

### A2-recheck — Part 2 step 1, snapshot `8bf4c21` (21:15): **PASS**
- **Reproduced:**
  - 0 of 36 unverified rows carry a domain.
  - The parked bodies (wrapped.com, tychoai.com, planar.io) are 114-byte "/lander" redirects.
  - Previously untried candidates are now tried and in the manifest.
  - No corroborated or unresolved outcome changed against `5bc7032`.
  - The single-observation flag is True for exactly Aceti, Mindel, Palivathukal and Pearce. Bawa is correctly False, since his domain was verified by Pearce.
  - Offline replay is byte-identical.
- **Notes applied:**
  - The "3 possible JS sites" overstatement was corrected (gsfinance.com is parked; planar.ai is another company).
  - "Resources and Information" was added to the parked pattern.
  - `role_on_page` shows only the nearest title word; the full title is in `fact`. Not changed.
- **Step 1 (websites) is closed.**

### A1-recheck — Part 1, snapshot `c2a5e31` (21:10): **PASS**
- **Reproduced:**
  - `coverage.run()` on `git archive c2a5e31` regenerates a byte-identical `coverage.md` and identical CSVs.
  - The branch that runs when an eval file exists was tested with a synthetic `eval_v1.json`, including the 0-predicted case.
  - No regression: 260 / 214 / 205 / 55 / 44, n=300.
- **Nits applied in the next commit:**
  - the OCRA trace and the 7/55 evidence were added to A1
  - the wording now says "O2 default apart from O1 bank holding companies"
  - E1 now separates fact from claim
- **Risk closed:** `coverage.py` previously read only `eval_v1.json`. It now also reports `eval_v2_post_freeze.json`, labelled as post-freeze and optimistic, when v1 is absent.

### R1 — Root-cause review of every error to date, under the CLAUDE.md "correct foundational mistakes at the source" rule (21:15)
| Error | Underlying cause | Foundation or local? | What was rebuilt / regenerated |
|---|---|---|---|
| E1 corrupted CIKs | **Assumption** that `form.idx` is strictly fixed-width | **Foundation** (the sampling frame) | Parser rewritten. The frame was rebuilt from all 7 indexes and the sample redrawn. Form D parse, issuers and evidence sheets were all generated *after* the fix. Raw XML was preserved. The auditor re-derived the frame and sample independently (A1). |
| E2 test features viewed | **Process:** no separation between test-set data and dev tooling | Process, not code | Cannot be undone, so it is disclosed. Classifier rules cite pool/dev evidence only. |
| E3 street-address rule hit a fund | Local rule-scope bug | Local | Rule scoped to non-pooled issuers. Found on dev, fixed before the freeze. |
| E4 surname "Na" excluded | Local constant (placeholder list) | Local | Constant fixed. formd → classify → coverage regenerated. Predictions and coverage were checked identical. |
| A1 operating share presented as validated | **Design:** the report text was hard-coded instead of derived from the evaluation state | Design of the report generator | `coverage.py` now derives the note from the eval file that exists (none / v1 / v2). Regenerated, and the auditor confirmed it byte-identical. |

**Design reviewed and kept:** the auditor noted that "operating" is the classifier's residual class (54 of 55 operating predictions come from rule O2).
- **Assessment:** sound. The brief requires one of four classes for every issuer, so a residual class is unavoidable. The risk is carried by the `confidence` flag and gets measured, not assumed, in Part 3.
- **Revisit if:** Part 3 shows low-confidence operating precision is poor. Then the fix is at the source: require positive operating evidence and route the rest to a separate review state reported alongside the four classes. It is not a patch to individual rules.

---

## Errors found

### E1 — form.idx fixed-width parsing corrupted CIKs (20:28)
- **What:** column offsets were read from the header line. Company names longer than their column shifted the CIK field (e.g. `"aym  1610784"`).
- **Impact:** 16 of 300 sampled filings got HTTP 403, and the sample silently lost June 2025.
- **How found:** `_failures.jsonl` had 16 entries, and the frame's minimum date (07-01) was later than the window start (06-04).
- **Fix:** a parser anchored on the right-hand columns (CIK, date, path), which have a fixed shape. The rerun gave 300/300 parsed and a window of 2025-06-04..2026-12-03. The sample was redrawn after the fix and was not reused.
- **Evidence gap (found by audit A1):** the audit verified only that `_failures.jsonl` is absent. Our account of why: the rerun command began with `rm -f data/raw/_failures.jsonl` to clear stale failures. As a result the 16 HTTP 403s are not preserved, and this entry is the only record of them.
- **Leftover cache:** `manifest.jsonl` still holds 282 XMLs from the discarded first draw. They are kept as genuinely retrieved raw data but unused, because only accessions in `sample_filings.csv` are read.

### E2 — Test-set features were viewed before the classifier was written (20:29)
- **What:** while checking the evidence sheet, the 50 test issuers' Form D fields (name, entity type, industry, exemptions, offering amount) were printed to the console. No labels existed or were seen.
- **Risk:** the rules could be shaped by test-set names. Example: the `CGF2021` series-LLC pattern.
- **Mitigation:** every rule cites evidence from the 250 non-test issuers (dev + pool) in `classify.py`.
- **Disclosure:** reported in the write-up as a limit on the "blind" claim.

### E3 — Street-address rule caught a private-equity fund (dev set, before freeze, 20:50)
- **What:** "1315 Capital Emerging Growth & Buyout II, L.P." matched the "name starts with a number" rule and was called an SPV. It is a pooled PE fund.
- **Fix:** the rule now applies only outside the Pooled Investment Fund industry.
- **Status:** found on a dev issuer and fixed before freezing, so it does not affect the test numbers.

### E4 — Name filter excluded a real person with the surname "Na" (after freeze, before labels, 20:55)
- **What:** "na" was in the placeholder list, so `Nari Na` (Executive Officer, two Apollo fund filings) was treated as not-an-individual.
- **How found:** auditing all 67 excluded rows that had a non-placeholder first name. The other 66 are genuine organisations (Sydecar, GP LLCs, management companies).
- **Fix:** "NA" is now a placeholder only in the first-name field.
- **Impact, checked:**
  - Classifier predictions are byte-identical before and after (`diff` of `classified_issuers.csv`).
  - Coverage shares are unchanged, because both filings already had other named individuals.
  - Individual person rows went from 837 to 839.
  - Neither issuer is in the test set.
  - `classify.py` is unchanged, so the `classifier-v1` freeze still holds.

### E5 — Offline replay could not reproduce failed fetches (design, found before it affected results, 21:15)
- **Cause:** the HTTP cache stored only 200 responses. Offline, every failed guessed domain would become a new "not in cache" failure.
- **Rebuilt at the source:** failures are written to the manifest as negative entries, and the final URL after redirects is recorded.
- **Check:** rerunning formd and sample produced no change. A live web run followed by an offline web run gives identical `web_domains.csv`.

### E6 — Domain verification was circular for one-word names (design, 21:25)
- **What:** "legal-name core on homepage" is trivially true when the core *is* the domain name.
- **False verifications it produced:**
  - **planar.com** is Planar Systems, an established display maker. The Form D issuer is "Planar Inc." (incorporated 2026, no revenue).
  - **bluefields.ai** is an AI advisory firm. The issuer files under the Insurance industry.
- **Rebuilt at the source:** the independent-anchor requirement (D10).
- **Effect:** verified domains went from 23 to 19. Planar, Bluefields, Polyarc and Patrol 6 are now rejected; Patrol 6 may be genuine but has no anchor, which is a conservative miss.

### E8 — Short or parked pages were attributed to issuers, and the candidate search stopped early (design, found by audit A2, 21:20)
- **Cause:** `verify_domain` returned on the first short page, treating "fetched" as "found".
- **Rebuilt at the source:**
  - A short page is now one candidate outcome (`parked_or_placeholder` or `short_page_possibly_js_rendered`), and the search continues.
  - `domain` is populated only when verified.
  - The live rerun fetched the previously untried candidates.
- **Effect:**
  - Unverified rows carrying a domain went from 13 to 0.
  - The possibly-JS count went from 12 to 3, then to 2 after the A2-recheck parked-pattern fix (only 1 is plausibly JS).
  - Headline unchanged: 19 verified, 13 issuers and 25 people corroborated.
  - Llama Group's further candidates redirected to Meta and to an unrelated llama.ai, and were correctly rejected.
  - Role evidence now uses the nearest compatible title (Suchan: "Chief Executive Officer" on `/company`).

### E9 — The failure cache treated "rate-limited" as a permanent failure (design, 21:20)
- **What:** at 1 request per 6 s, 7 of the first 18 GDELT queries got HTTP 429 even after retries. They were stored as negative entries, so a later live run would never retry them.
- **Root cause:** the negative cache (E5) did not distinguish transient failures (429/5xx) from permanent ones (404, DNS).
- **Rebuilt at the source:**
  - Offline runs replay every cached failure exactly as recorded.
  - Live runs retry cached transient failures only.
  - GDELT spacing raised to 10 s, with a 15 s backoff.
- **The interrupted run was discarded**, and press was re-run live.

### E10 — Scoring assumed every Form D filer is private, and every sale a priced round (design, found by audit A4, 22:30)
- **Root causes:**
  - Listed companies also raise under Regulation D, so the "private" assumption was false.
  - A Form D's amount sold can be an early or partial tranche.
- **Rebuilt at the source:**
  - Listing evidence (exchange:ticker) is extracted from the verified website pages.
  - Listed issuers are excluded from private-round scenarios.
  - The $1M minimum is applied before any round scenario.
- **Effect:**
  - Wealth bases: 1 evidenced, 4 conditional, 3 closure-overridden, 18 insufficient, 4 listed (previously 1 / 13 / 0 / 16 / 0).
  - Liquidity: 4 records are now "Already listed".

### E11 — Offline runs were appending to the raw failure log (design, found in the fresh-clone check, 22:35)
- **What:** each offline run wrote "not in cache (offline mode)" for the 15 never-attempted GDELT queries, so the raw evidence file grew on every run. The fresh clone showed `data/raw/_failures.jsonl` as modified.
- **Root cause:** a cache miss was logged as if it were a retrieval failure.
- **Fixed at the source:** offline misses are kept in memory (`Client.offline_misses`) and never written to `data/raw`.
- **Clean-up:** 105 earlier offline-miss lines were removed from `_failures.jsonl`. They record no fetch attempt. The 239 live failures are kept.
- **Check:** an offline `all` now leaves `_failures.jsonl` byte-identical.

### E7 — Role check credited neighbours' titles (design, 21:25)
- **What:** the role window was ±150 characters, symmetric, with no word boundaries. "cto" matched inside "dire**cto**r", and CeleCor's "Peter Finn — Corporate Counsel & Counsel to BOD" was accepted as an Executive Officer.
- **Rebuilt at the source:** only the 80 characters after the name are read, with word-bounded titles. Plural "Directors" is handled. A preceding "Board of Directors" heading counts for Director roles only, and is labelled weaker. All titles seen are recorded.
- **Effect:**
  - Finn and Perkins are unresolved.
  - Ritzi and Lief are corroborated, through "Board of Directors".
  - Huu Tieu is corroborated as "Director"; the site also calls him "Chief Science Officer", which is visible in `all_titles_on_site`.
