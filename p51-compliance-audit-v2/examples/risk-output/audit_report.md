# Source-bound academic review

Case: compliance-v2-risk-example
Status: blocked

## F001 compliance.citation_reference_mismatch
- Severity: high
- Location: p.1; 1 Introduction; para 5; sentence 9; lines 7-7
- Excerpt: Prior studies motivate controlled evaluation of coaching programmes [2].
- Verdict: numeric_citation_without_reference_entry
- Basis: Numeric citation [2] occurs in the body but no matching numbered entry was found in the supplied references.
- Action: Add the missing reference entry or correct the citation number after checking the bibliography.

## F002 compliance.funding_award_mismatch
- Severity: medium
- Location: p.1; 4 Discussion; para 13; sentence 32; lines 24-24
- Excerpt: Funding: The study received no external funding.
- Verdict: supplied_award_not_found_in_funding_statement
- Basis: Supplied award identifier 'ERC-2024-17' was not located in the manuscript funding evidence.
- Action: Reconcile the funder/award record with the actual funding statement; correct either source after verification.

## F003 compliance.restricted_data_basis_missing
- Severity: high
- Location: restricted_data[1]
- Excerpt: patient interviews
- Verdict: authorisation_not_reported_not_unlawful_verdict
- Basis: Restricted/personal/unpublished data use is declared but no authorisation, consent, ethics or licence basis is recorded.
- Action: Record the actual lawful/ethical access basis and its scope; do not infer permission from data possession.

## F004 compliance.third_party_license_missing
- Severity: medium
- Location: third_party[1]
- Excerpt: Figure 2 flowchart
- Verdict: permission_not_reported_not_infringement_verdict
- Basis: Third-party reuse is declared but no licence/permission basis is recorded.
- Action: Record the licence identifier or permission evidence and verify its reuse conditions.

## F005 compliance.third_party_source_missing
- Severity: medium
- Location: third_party[1]
- Excerpt: Figure 2 flowchart
- Verdict: source_not_reported_not_infringement_verdict
- Basis: A supplied third-party material record has no source/citation; attribution cannot be checked.
- Action: Add the original source and required attribution, or replace the material.

## Limits

- Absence findings mean 'not reported in the supplied version', not proof of misconduct or absence of approval.
- Plagiarism, fabrication, falsification and redundant publication require external/original evidence; overlap and identical hashes are investigation signals only.
- Authorship roles, funding truth, licence validity and ethics approval authenticity require human/source-document verification.
- No journal clause or AI policy is assumed when a target guideline is absent.
- output_contract field 'custom_missing' remains null: no evidenced value from this run
