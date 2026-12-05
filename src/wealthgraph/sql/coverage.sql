-- Part 1 coverage figures. Tables: filings (1 row per sampled accession),
-- persons (1 row per related person per accession), classified (1 row per issuer CIK).
-- Every share states its own denominator. Person-level joins are collapsed to one row per
-- accession with EXISTS / COUNT(DISTINCT accession), so a filing with many people counts once.

-- name: headline
SELECT
  (SELECT COUNT(*) FROM filings)                                   AS n_filings,
  (SELECT COUNT(DISTINCT accession) FROM filings)                  AS n_distinct_accessions,
  (SELECT COUNT(DISTINCT cik) FROM filings)                        AS n_distinct_issuers,
  (SELECT COUNT(*) FROM filings WHERE submission_type = 'D')       AS n_new_D,
  (SELECT COUNT(*) FROM filings WHERE submission_type = 'D/A')     AS n_amendments,
  (SELECT COUNT(*) FROM filings WHERE is_joint_filing)             AS n_joint_filings,
  (SELECT MIN(date_filed) FROM filings)                            AS first_filed_in_sample,
  (SELECT MAX(date_filed) FROM filings)                            AS last_filed_in_sample;

-- name: by_jurisdiction
SELECT COALESCE(jurisdiction_of_inc, '(missing)') AS jurisdiction_of_inc,
       COUNT(*) AS n_filings,
       ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM filings), 1) AS pct_of_filings
FROM filings GROUP BY 1 ORDER BY n_filings DESC, 1;

-- name: by_hq_state
SELECT COALESCE(hq_state_desc, hq_state, '(missing)') AS hq_state,
       COUNT(*) AS n_filings,
       ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM filings), 1) AS pct_of_filings
FROM filings GROUP BY 1 ORDER BY n_filings DESC, 1;

-- name: by_entity_type
SELECT COALESCE(entity_type, '(missing)') AS entity_type,
       COUNT(*) AS n_filings,
       ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM filings), 1) AS pct_of_filings
FROM filings GROUP BY 1 ORDER BY n_filings DESC, 1;

-- name: jurisdiction_vs_hq
-- Registration vs operating location: Delaware-registered filings by HQ state.
SELECT COALESCE(hq_state_desc, hq_state, '(missing)') AS hq_state, COUNT(*) AS n_delaware_registered
FROM filings WHERE UPPER(jurisdiction_of_inc) = 'DELAWARE'
GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 10;

-- name: named_individuals
-- Denominator: all sampled filings. One row per filing via EXISTS.
SELECT
  COUNT(*) AS denominator_filings,
  SUM(CASE WHEN EXISTS (SELECT 1 FROM persons p WHERE p.accession = f.accession) THEN 1 ELSE 0 END)
    AS with_any_related_person_row,
  SUM(CASE WHEN EXISTS (SELECT 1 FROM persons p WHERE p.accession = f.accession AND p.is_individual) THEN 1 ELSE 0 END)
    AS with_named_individual,
  SUM(CASE WHEN EXISTS (SELECT 1 FROM persons p WHERE p.accession = f.accession AND p.is_individual
                        AND p.relationships LIKE '%Executive Officer%') THEN 1 ELSE 0 END)
    AS with_named_individual_exec_officer
FROM filings f;

-- name: person_rows
-- Row-level view of related persons (not a filing-level share).
SELECT COUNT(*) AS related_person_rows,
       SUM(CASE WHEN is_individual THEN 1 ELSE 0 END) AS individual_rows,
       SUM(CASE WHEN NOT is_individual THEN 1 ELSE 0 END) AS organisation_or_placeholder_rows,
       COUNT(DISTINCT accession) AS filings_with_any_person_row
FROM persons;

-- name: by_class
-- Denominator: sampled filings (= issuers here, 1 filing per CIK in this sample; checked in headline).
SELECT c.pred AS predicted_class, c.confidence,
       COUNT(*) AS n_filings,
       ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM filings), 1) AS pct_of_filings
FROM filings f JOIN classified c USING (cik)
GROUP BY 1, 2 ORDER BY 1, 2;

-- name: useful_funnel
-- The Wealth Graph-relevant slice: predicted operating AND at least one named individual.
SELECT
  COUNT(*) AS denominator_filings,
  SUM(CASE WHEN c.pred = 'operating' THEN 1 ELSE 0 END) AS predicted_operating,
  SUM(CASE WHEN c.pred = 'operating' AND c.confidence = 'high' THEN 1 ELSE 0 END) AS predicted_operating_high_conf,
  SUM(CASE WHEN c.pred = 'operating' AND EXISTS (SELECT 1 FROM persons p WHERE p.accession = f.accession AND p.is_individual)
      THEN 1 ELSE 0 END) AS operating_with_named_individual
FROM filings f JOIN classified c USING (cik);
