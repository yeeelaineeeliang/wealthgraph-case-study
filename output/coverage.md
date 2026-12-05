# Part 1 — Coverage of Form D filings for the Wealth Graph

## How the sample was produced
- Frame: all distinct `D` and `D/A` accessions in the EDGAR quarterly `form.idx` files filed 2025-06-04 to 2026-12-03 (the last filing date in the index at retrieval; window start 2025-06-04). 92,423 filings: D 58,958, D/A 33,465. Joint filings appear under several CIKs in form.idx and are counted once per accession.
- Sample: 300 accessions drawn uniformly at random (seed 20261204); each `primary_doc.xml` parsed. As-of date 2026-12-04. Index URLs and retrieval times: `data/processed/frame_sources.csv`.
- Parsed 300 filings = 300 distinct accessions from 300 distinct issuer CIKs; 190 new (D), 110 amendments (D/A), 6 joint filings. Filed 2025-06-06 to 2026-12-02.

## Headline shares (denominator = sampled filings)
| Metric | Value |
|---|---|
| ≥1 related-person row of any kind | 300/300 = 100.0% (95% CI 98.7–100.0%) |
| ≥1 **named individual** (organisation/placeholder names excluded, D4) | 260/300 = 86.7% (95% CI 82.4–90.1%) |
| ≥1 named individual who is an Executive Officer | 214/300 = 71.3% (95% CI 66.0–76.2%) |
| Issuer predicted **operating company** (classifier v1) | 55/300 = 18.3% (95% CI 14.4–23.1%) |
| …operating with high classifier confidence | 44/300 = 14.7% (95% CI 11.1–19.1%) |
| Predicted operating with ≥1 named (uncorroborated) individual | 55/300 = 18.3% (95% CI 14.4–23.1%) |
| ≥1 person corroborated on the issuer's verified website (attempted only for the 55 predicted-operating issuers) | 13/55 = 23.6% (95% CI 14.4–36.3%) of attempted issuers; 25/223 named individuals at those issuers; see `data/processed/web_person_matches.csv` |
| Press (GDELT → article), same 55 issuers | queried successfully 24/55 (rest rate-limited or not attempted); issuers with a linked article 4/24 queried; persons corroborated by **editorial (third-party)** press 1, by company press release 1; see `data/processed/press_*.csv` |

**Reading the operating rows.** They are classifier-v1 predictions, not verified facts. Measured on 50 hand labels for the frozen classifier v1 (`output/eval_v1.json`): operating precision 0.889 (8/9; 95% CI [0.565, 0.98]), recall 1.0 (8/8; 95% CI [0.676, 1.0]). The intervals cover sampling error only, not classifier error. Apart from bank holding companies (rule O1), 'operating' is the classifier's default when no vehicle evidence is found (rule O2), so low-confidence operating rows have little positive evidence. Named individuals are names on the filing. Corroboration (website so far) is reported separately, with its own denominator.

## By state/country of registration (jurisdictionOfInc)
| jurisdiction_of_inc      |   n_filings |   pct_of_filings |
|:-------------------------|------------:|-----------------:|
| DELAWARE                 |         205 |             68.3 |
| CAYMAN ISLANDS           |          23 |              7.7 |
| TEXAS                    |           7 |              2.3 |
| COLORADO                 |           6 |              2   |
| LUXEMBOURG               |           5 |              1.7 |
| WYOMING                  |           5 |              1.7 |
| PENNSYLVANIA             |           4 |              1.3 |
| ARIZONA                  |           3 |              1   |
| CALIFORNIA               |           3 |              1   |
| FLORIDA                  |           3 |              1   |
| TENNESSEE                |           3 |              1   |
| VIRGINIA                 |           3 |              1   |
| BRITISH COLUMBIA, CANADA |           2 |              0.7 |
| NEW YORK                 |           2 |              0.7 |
| OHIO                     |           2 |              0.7 |
| UNITED KINGDOM           |           2 |              0.7 |
| VIRGIN ISLANDS, BRITISH  |           2 |              0.7 |
| AUSTRALIA                |           1 |              0.3 |
| BELGIUM                  |           1 |              0.3 |
| BERMUDA                  |           1 |              0.3 |
| GEORGIA                  |           1 |              0.3 |
| GUERNSEY                 |           1 |              0.3 |
| INDIA                    |           1 |              0.3 |
| IRELAND                  |           1 |              0.3 |
| ISRAEL                   |           1 |              0.3 |
| KANSAS                   |           1 |              0.3 |
| MAURITIUS                |           1 |              0.3 |
| MICHIGAN                 |           1 |              0.3 |
| MISSOURI                 |           1 |              0.3 |
| NEVADA                   |           1 |              0.3 |
| NEW JERSEY               |           1 |              0.3 |
| ONTARIO, CANADA          |           1 |              0.3 |
| QUEBEC, CANADA           |           1 |              0.3 |
| SOUTH DAKOTA             |           1 |              0.3 |
| UNITED STATES            |           1 |              0.3 |
| UTAH                     |           1 |              0.3 |
| WASHINGTON               |           1 |              0.3 |

## By entity type
| entity_type               |   n_filings |   pct_of_filings |
|:--------------------------|------------:|-----------------:|
| Limited Partnership       |         121 |             40.3 |
| Limited Liability Company |         103 |             34.3 |
| Corporation               |          42 |             14   |
| Other                     |          32 |             10.7 |
| Business Trust            |           1 |              0.3 |
| General Partnership       |           1 |              0.3 |

## By headquarters state (kept separate from registration, D2) — top 15
| hq_state             |   n_filings |   pct_of_filings |
|:---------------------|------------:|-----------------:|
| NEW YORK             |          52 |             17.3 |
| DELAWARE             |          30 |             10   |
| CALIFORNIA           |          28 |              9.3 |
| TEXAS                |          21 |              7   |
| FLORIDA              |          19 |              6.3 |
| WASHINGTON           |          15 |              5   |
| CAYMAN ISLANDS       |          11 |              3.7 |
| ILLINOIS             |          11 |              3.7 |
| MASSACHUSETTS        |          10 |              3.3 |
| COLORADO             |           8 |              2.7 |
| PENNSYLVANIA         |           8 |              2.7 |
| CONNECTICUT          |           6 |              2   |
| VIRGINIA             |           5 |              1.7 |
| ARIZONA              |           4 |              1.3 |
| DISTRICT OF COLUMBIA |           4 |              1.3 |

## Delaware-registered filings by HQ state — top 10
| hq_state             |   n_delaware_registered |
|:---------------------|------------------------:|
| NEW YORK             |                      42 |
| DELAWARE             |                      29 |
| CALIFORNIA           |                      23 |
| FLORIDA              |                      15 |
| TEXAS                |                      14 |
| WASHINGTON           |                      14 |
| MASSACHUSETTS        |                       9 |
| ILLINOIS             |                       8 |
| CONNECTICUT          |                       5 |
| DISTRICT OF COLUMBIA |                       4 |

## By predicted class (classifier v1)
| predicted_class   | confidence   |   n_filings |   pct_of_filings |
|:------------------|:-------------|------------:|-----------------:|
| fund              | high         |         140 |             46.7 |
| fund              | low          |          21 |              7   |
| operating         | high         |          44 |             14.7 |
| operating         | low          |          11 |              3.7 |
| shell_holding     | high         |           2 |              0.7 |
| shell_holding     | low          |           1 |              0.3 |
| spv               | high         |          56 |             18.7 |
| spv               | low          |          25 |              8.3 |
