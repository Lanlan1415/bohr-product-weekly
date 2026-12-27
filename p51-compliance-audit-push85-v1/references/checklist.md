# Check-item checklist (full-text route)

Every item below is a deterministic rule in `scripts/compliancecheck.py` /
`scripts/compliance_extra.py`. "Present" lists wording that already counts as the
statement being present; "Not judged" states what the rule deliberately leaves alone.
Severity and type are defined in references/finding-schema.md; norm anchors in
references/norm-sources.md. Items marked *pending* never become problems - they go to
`pending_review` for a human.

## Declarations and ethics

| # | check item | rule id | trigger | sev | type | counts as present | not judged |
|-|-|-|-|-|-|-|-|
| 1 | Conflict-of-interest statement | compliance.coi_not_reported | complete manuscript (>= 800 chars and a Methods-like heading, >= 2 headings, or >= 2500 chars) | medium | norm_problem | "conflict(s) of interest", "competing interests", "nothing to disclose", "disclosure statement", "no disclosures", 利益冲突 | whether the declared interests are true/complete |
| 2 | Ethics approval statement | compliance.ethics_approval_not_reported | human/animal subjects detected in a Methods-like section, or self-report phrases ("we recruited", "participants were", 知情同意) | high | norm_problem | ethics committee/approval/review, IRB, IACUC, animal care/welfare/ethics committee, "approved by ... (ethics/institutional/committee/board/authority)", 伦理委员会/伦理审批/动物福利 | whether approval was really obtained |
| 3 | Approval/protocol identifier | compliance.ethics_identifier_not_reported | statement present, no identifier in the statement or the 80 characters after it | medium | norm_problem | "protocol IRB-2024-017", "(approval 2018-114)", "No. 017-0392", "reference number 2019-123", "(2018/114)", 批件号：2018-114 | validity of the identifier |
| 4 | Informed consent statement | compliance.informed_consent_not_reported | human subjects | high | norm_problem | "informed consent", "consent was obtained/waived", "obtained/signed/gave/provided (written) consent", "consent form", "consent to participate/publish", 知情同意 | whether consent was really obtained |
| 5 | Data availability statement | compliance.data_availability_not_reported | original data generated/collected ("we collected/measured/generated", "data were collected", "our dataset", questionnaire) | medium | norm_problem | "data availability", "data are available", "available on (reasonable) request", repository/accession/Dryad/Zenodo/GEO, "data sharing", 数据可用性/数据共享/应要求提供 | licence compatibility of the repository |
| 6 | Code availability statement | compliance.code_availability_not_reported | study code developed ("we implemented/developed ... code/software/pipeline", "our code/scripts", "custom scripts") | medium | norm_problem | "code availability", "code is available", GitHub/GitLab/Zenodo/OSF URL, "software availability", 代码可用性 | whether the repository really exists |
| 7 | AI-assistance disclosure | compliance.ai_use_disclosure_not_reported | AI assistance stated ("we used GPT-4", "AI-assisted editing", "drafted with ChatGPT") | medium | norm_problem | "AI use disclosure", "during the preparation ... (tool)", a sentence naming tool + task + "reviewed/verified/full responsibility", 使用声明 | a policy requiring disclosure when no AI use is stated (AI as research subject is not use) |
| 8 | Funding / support statement | compliance.funding_not_reported | complete manuscript, no funding wording at all | low | suggestion | "funding", "financial support", "grant", "supported/funded by", "funder/sponsor", 基金/资助/经费 | truth of the funding statement |
| 9 | Trial registration | compliance.trial_registration_not_reported | manuscript describes itself as a clinical/randomised trial | medium | norm_problem | "trial registration", "registered at/with", registry ids (NCT, ISRCTN, ChiCTR, ...), 注册号 | whether registration was prospective |
| 10 | Author-contributions mapping | compliance.author_contribution_not_mapped / contributor_not_in_author_list | structured `authors` + `author_contributions` supplied | medium | norm_problem | consistent identifiers on both sides | guest/gift/ghost authorship |

## Integrity signals (need supplied comparison evidence)

| # | check item | rule id | evidence needed | sev | type | not judged |
|-|-|-|-|-|-|-|
| 11 | Text reuse | integrity.possible_unattributed_text_reuse | `comparison_corpus` / `related_publications` or a comparison material | medium | insufficient_evidence | plagiarism or intent; quotation/citation markers exempt the sentence |
| 12 | Redundant publication | integrity.possible_redundant_publication | comparison document with title/abstract | high | insufficient_evidence | whether overlap is redundant |
| 13 | Identical image reuse | integrity.identical_image_reuse_undeclared | `images[]` with sha256 | high | insufficient_evidence | falsification |
| 14 | Retracted source used | compliance.retracted_source_used | `references[]` with `retracted`, or a DOI registry marking it | high | fact_error | - |

## Privacy and copyright

| # | check item | rule id | sev | type | notes |
|-|-|-|-|-|-|
| 15 | Direct identifier in the text | privacy.direct_identifier_exposed | high | norm_problem | labelled identifiers only (MRN, patient ID, SSN, passport, 病历号...); author contact details are never flagged |
| 16 | Third-party reuse without permission statement | copyright.reuse_permission_not_reported | medium | norm_problem | "reproduced/adapted/taken from" without a permission/licence sentence nearby; not an infringement verdict |

## Citations and references

| # | check item | rule id | sev | type | notes |
|-|-|-|-|-|-|
| 17 | Numbered citation without reference entry | compliance.citation_reference_mismatch | medium | fact_error | only when a numbered list was parsed and the citation points inside it |
| 18 | Duplicate reference entry | compliance.duplicate_reference_entry | medium | norm_problem | identical text after punctuation normalisation |
| 19 | Numbering gap in the reference list | compliance.reference_numbering_gap | low | suggestion | |
| 20 | Entry without a year | compliance.reference_metadata_incomplete | low | suggestion | |
| 21 | Mixed reference styles | compliance.reference_style_inconsistent | low | suggestion | author-year vs year-after-journal markers, or mixed numbering markers |
| 22 | DOI points to a different title | compliance.reference_metadata_mismatch | medium | fact_error | only against a supplied registry |
| 23 | *pending* citations beyond the last parsed entry, entries never cited, unmatched author-year citations, DOI not in registry | - | - | - | the bibliography may be truncated or cited from a table |

## Target journal requirements (only from a supplied guideline)

| # | check item | rule id | sev | type | notes |
|-|-|-|-|-|-|
| 24 | Required section / declaration missing (structured `journal_requirements`) | journal.required_section_missing / journal.required_declaration_missing | medium | norm_problem | quote of the structured requirement |
| 25 | Word limit (structured) | journal.word_limit_exceeded | medium | norm_problem | count of all non-reference text |
| 26 | Abstract / manuscript word limit from guideline text | journal.abstract_word_limit_exceeded / journal.word_limit_exceeded | medium | norm_problem | exceeded only when every plausible counting convention exceeds; otherwise pending |
| 27 | Figure / table / reference / keyword limits | journal.limit_exceeded | medium | norm_problem | observed = highest numbered figure/table, parsed entries, keyword count |
| 28 | Required declaration / section / trial registration from guideline text | journal.required_declaration_missing / journal.required_section_missing | medium | norm_problem | supersedes the general finding of the same facet, which it lists under `supersedes` |
| 29 | Structured abstract not labelled | journal.structured_abstract_not_labelled | medium | norm_problem | |
| 30 | Reference style contradicts the guideline | journal.reference_style_mismatch | low | suggestion | marker-level detection only |
| 31 | *pending* reporting checklist (PRISMA, STROBE...) not mentioned; style conformance; ambiguous counting conventions | - | - | - | |
| 32 | Page/line numbers, spacing, fonts, blinding, cover letter, separate files | - | - | not_checked | needs the rendered file |

## Never judged by the engine

Plagiarism, fabrication, falsification, redundancy (without comparison evidence); truth of
declarations; claim-citation fit; method/statistics adequacy; language quality; any journal
rule that was not supplied. These appear as `not_checked` facets or `engine_support: none`
items for the agent to judge and record in `manual_findings.json`.

## Legacy structured-spec rules

The 103 rules of the complementary spec route (resp.* 30, ew.* 25, xlate.* 17, fmt.* 30,
audit.* 1) are indexed in references/legacy-routes.md.
