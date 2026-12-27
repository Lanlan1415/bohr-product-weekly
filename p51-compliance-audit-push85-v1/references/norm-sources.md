# Norm sources used as basis (category-level, verified anchors)

Every engine finding carries a `basis_source` with the **category** of norm it relies on
and the documents listed here. The engine never quotes clause text at run time and never
invents a provision: what it reports is "this statement was not located in the supplied
text" (a reporting gap), not "the authors violated article X".

Rules of use:

- The **target journal's own instructions prevail** wherever they differ from these
  documents. When the case supplies a guideline, journal findings quote it verbatim
  (`guideline_quote`, `guideline_locator`, `guideline.version`) instead of these anchors.
- Versions change. The "verified" column records when the anchor was checked against the
  publisher's page while this package was built (2026-12-27). Re-check before quoting a
  clause in a submission letter.
- This file is not legal advice and not an ethics-committee opinion.

## ICMJE Recommendations for the Conduct, Reporting, Editing, and Publication of Scholarly Work in Medical Journals

Source: <https://www.icmje.org/recommendations/> (page shows "Updated January 2026"; outline verified 2026-12-27).

| Anchor (as numbered on the site) | What it says (short quote or topic) | Engine category |
|-|-|-|
| II.A.2 Who Is an Author? | Four authorship criteria; one author is designated corresponding author | authorship |
| II.A.3 Non-Author Contributors | "Contributors who meet fewer than all 4 of the above criteria for authorship should not be listed as authors, but they should be acknowledged." | authorship |
| II.A.4 Artificial Intelligence (AI)-Assisted Technology | Section title verified in the outline; text not quoted here | ai_use_disclosure |
| II.B.1.a Authors | Authors "are responsible for disclosing all relationships and activities that might bias or be seen to bias their work." | conflicts_of_interest |
| II.B.2 Reporting Relationships and Activities | "Sources of support for the work, including sponsor names along with explanations of the role of those sources"; whether the authors had access to the study data | funding, data_availability |
| II.E Protection of Research Participants | "All authors should seek approval to conduct research from an independent local, regional or national review body"; "When informed consent has been obtained, it should be indicated in the published article."; "Identifying information, including names, initials, or hospital numbers, should not be published" unless essential and consented to | ethics_approval, informed_consent, privacy |
| III.B Scientific Misconduct / III.C Copyright / III.D Overlapping Publications | Section titles verified in the outline | duplicate_publication, copyright_license |
| III.L.1 Registration | "The ICMJE recommends that all medical journal editors require registration of clinical trials in a public trials registry"; "journals publish the trial registration number at the end of the abstract"; review-body approval "does not fulfill the ICMJE requirement for prospective clinical trial registration" | trial_registration |
| III.L.3 Data Sharing | Section title verified in the outline | data_availability |
| IV.A.3.a Title Page | Sources of support (grants, equipment, drugs, other support) belong on the title page | funding |
| IV.A.3.b Abstract | "Original research, systematic reviews, and meta-analyses require structured abstracts."; "Funding sources should be listed separately after the abstract." | funding, journal_requirements |
| IV.A.3.d Methods | Methods should contain "a statement indicating that the research was approved by an independent local, regional or national review body (e.g., ethics committee, institutional review board)." | ethics_approval |
| IV.A.3.g.i References | "references should be verified using either a bibliographic source, such as PubMed, or original sources"; authors check "that none of the references cite retracted articles except in the context of referring to the retraction"; "the references cited support the associated statement" | citation_integrity |
| V.A Use of AI by Authors | Section title verified in the outline; the page text could not be fetched at build time and is not quoted | ai_use_disclosure |

## WMA Declaration of Helsinki (2024 revision)

Source: <https://www.wma.net/policies-post/wma-declaration-of-helsinki/> (2024 revision, adopted 1964, amended through the 75th WMA General Assembly, October 2024; verified 2026-12-27).
Article numbers were not visible on the fetched page, so the engine cites section titles only.

| Section title | What it says (short quote) | Engine category |
|-|-|-|
| Research Ethics Committees | "The protocol must be submitted for consideration, comment, guidance, and approval to the concerned research ethics committee before the research begins" | ethics_approval |
| Free and Informed Consent | "Participation by individuals capable of giving informed consent in medical research must be voluntary." | informed_consent |
| Privacy and Confidentiality | "Every precaution must be taken to protect the privacy of research participants and the confidentiality of their personal information." | privacy |

## COPE Principles of Transparency and Best Practice in Scholarly Publishing

Source: <https://publicationethics.org/guidance/guideline/principles-transparency-and-best-practice-scholarly-publishing> (the page's change history showed "Version 5" when accessed on 2026-12-27).

| Section | Topic | Engine category |
|-|-|-|
| 7. Publication ethics and related editorial policies - Authorship and contributorship, including the use of AI | Journals state who contributed in what capacity and who takes responsibility | authorship |
| 7. - Conflicts of interest | Journals state which conflicts must be declared, by whom, how and when | conflicts_of_interest |
| 7. - Research ethics | Policies cover ethics board approval, informed consent and confidential data handling; exempt research needs proof of exemption | ethics_approval, informed_consent |
| 7. - Data sharing and reproducibility | Journals state data-sharing, publication and access policies | data_availability |
| 5. Copyright / 6. Licensing | Copyright and licensing terms must be stated for every article | copyright_license |

## Target author guidelines (supplied with a case)

When the case carries a guideline (structured `journal_requirements`, or guideline text as a
material / `--guideline` file), every journal finding quotes it:

- `guideline_quote` - the verbatim sentence the requirement was parsed from;
- `guideline_locator` - `p.<page>; <section>; para <n>; sentence <n>; lines <a>-<b>` inside the guideline document;
- `guideline.version` - the version/date found in the guideline text or the structured
  record; when none is found the run says so in `pending_review` instead of guessing.

Requirements the engine can verify from extracted text: abstract/manuscript word limits,
figure/table/reference/keyword limits, required declarations, required sections, structured
abstract labels, trial registration, reference style (marker level). Requirements about
page/line numbers, spacing, fonts, blinding, cover letters or separate files are reported as
`not_checked` with the reason - they need the rendered file.
