# Source-bound academic review

Case: synthetic-logic-v2-example
Status: blocked

## F001 logic.boundary_conditions_missing
- Severity: medium
- Location: p.1; Abstract; para 3; sentence 3; lines 4-4
- Excerpt: Coaching increased daily step counts in adults.
- Verdict: evidence_gap
- Basis: An absolute/strong conclusion is present but no limitation, scope condition or alternative explanation was located in the supplied text.
- Action: Add the specific result/table/figure that entails this claim, including effect size and uncertainty, or delete/narrow the sentence to the available evidence.
- Finding action id: FA001

## F002 logic.non_significant_result_claimed_as_effect
- Severity: high
- Location: p.1; Abstract; para 3; sentence 3; lines 4-4
- Excerpt: Coaching increased daily step counts in adults.
- Verdict: logic_problem
- Basis: The abstract/discussion states an effect while the linked results sentence explicitly reports non-significance.
- Action: Check both quoted locations against the underlying result, correct the inconsistent value/direction/significance wording, and record the correction.
- Finding action id: FA002

## F003 logic.support_weaker_than_claim
- Severity: high
- Location: p.1; Abstract; para 3; sentence 3; lines 4-4
- Excerpt: Coaching increased daily step counts in adults.
- Verdict: logic_problem
- Basis: The supplied claim strength (strong) exceeds its declared support strength (weak); the support text was located verbatim but its entailment is not checked.
- Action: Narrow the claim to what the cited support establishes, or add direct evidence at the claimed strength; verify the support pointer before accepting it.
- Finding action id: FA003

## Abstract-conclusion reproducible check

- Status: unavailable
- Review items: 0
- Method: unavailable

## Limits

- Attributed claims, explicit hypotheses and hedged sentences are not treated as author overclaims.
- Structured claim/paragraph fields are consumed only when their text can be located verbatim in the manuscript; unverifiable entries remain pending.
- Result links are lexical support candidates, not proof of entailment; every evidence quote and locator is exposed for human adjudication.
- No design mismatch is inferred when the design is undetermined.
- Contradiction rules require aligned source statements and report both sides rather than choosing a winner.
- Research chains and paragraph edit candidates are lexical/heuristic proposals with both source sides exposed; they require author review and never count as defects merely because alignment is weak.
- Every finding action is blocked unless its finding excerpt is an exact manuscript substring; actions are plans only and are never auto-applied.
- The front-back check compares explicit direction and population/species tokens only; a consistent narrow check is not semantic validation.
- output_contract 'fields' must be a list
- output_contract 'lists' must be a list
- output_contract field 'custom_missing' remains null: no evidenced value from this run
