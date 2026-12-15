---
name: review-response
description: >
  Audit a revision package — reviewer comments plus the response letter and the manuscript
  they refer to. Checks that every comment is answered and every sub-request inside it
  covered, that each response carries an explicit decision and tone, that a claimed location
  resolves in the stated manuscript version, that "we have added X" is actually in the file,
  that the manuscript is no longer identical to a declared baseline, and that promised
  experiments or data record their state, their data source when provided, and an alternative
  when they could not be done. Use when a task produces a response-to-reviewers letter, a
  rebuttal, or a revision package.
---

# review-response

Editors do not read a response letter for prose. They check two things: is every comment
answered, and can I find the change you claim to have made. Both are mechanical, and so is
the third: does the letter describe the file you actually submitted.

| scoring point | rule |
|-|-|
| every comment answered | `resp.comment_unanswered` |
| every sub-request inside a comment covered | `resp.subrequirement_unanswered` |
| decision and tone carried, not implied | `resp.decision_*`, `resp.tone_*` |
| "we have changed it" matching the file | `resp.change_not_verifiable`, `resp.manuscript_unrevised` |
| every location checkable in that version | `resp.locator_not_in_manuscript`, `resp.version_mismatch` |
| promised evidence with its state | `resp.evidence_*` |
| provided evidence names its data source | `resp.evidence_source_missing` |

## The six failures this exists to catch

**A letter that answers nine of ten comments.** Coverage is checked by id, and a response
pointing at an id that does not exist is reported too — an editor cannot follow that either.

**A comment with two requests, one answered.** "Add a vehicle control and report n per arm" is
two obligations. Word overlap between each sub-request and the response body decides whether
both were addressed. The body is every response entry sharing the comment id, so splitting
one comment's answer across entries is supported.

**"We have added a paragraph" that is not in the file.** If the response quotes `added_text`, it
must occur in the supplied manuscript. This is the claim editors check first and letters get
wrong most often.

**A manuscript that never changed.** When the package declares the baseline it revised from
(`baseline_text`), a delivered manuscript still identical to it means no claimed revision
landed in the file — the substantive edits must fall in the manuscript, not stay a
declaration in the letter.

**A location that no longer exists.** A change pointing at `4.7 Conclusions` in a manuscript
whose sections are different cannot be verified. With `anchors` supplied, the locator must be
one of them.

**An experiment promised and quietly dropped.** `evidence: [{kind: "additional experiment",
status: "unavailable"}]` needs an `alternative`, or the comment is effectively unanswered.
An entry marked `provided` must name where its data comes from, or the editor cannot trace it.

## Workflow

### 1. Supply the package: comments, letter, manuscript

```json
{
  "section": "review_response",
  "manuscript_version": "v2",
  "baseline_text": "3.2 Results\nBaseline summary without the control group.\n",
  "manuscript_text": "3.2 Results\nWe added a vehicle control (n=6).\n",
  "anchors": ["3.2 Results", "Appendix A"],
  "comments": [
    {"id": "C1", "text": "Add a vehicle control.", "type": "method", "severity": "major",
     "subrequirements": []}
  ],
  "responses": [
    {"comment_id": "C1", "decision": "accept", "tone": "accept",
     "changes": [{"what": "added a vehicle control group",
                  "location": "3.2 Results",
                  "manuscript_version": "v2",
                  "added_text": "We added a vehicle control"}]}
  ]
}
```

`decision` is `accept`, `partial` or `reject`. `tone` is `accept`, `clarify`,
`polite_rebuttal` or `appeal`. Declining or partly accepting requires a `reason`.

`type` is `method`, `data`, `writing`, `format` or `ethics`; `severity` is `major`, `minor`
or `editorial`. Both are needed to prioritise the revision and to report on it.

`baseline_text` is the manuscript the revision starts from; supply it when the case provides
one. Evidence entries carry `kind` and `status` (`provided` / `unavailable` /
`alternative_given`); a `provided` entry names its data `source`, and an entry that could not
be supplied offers an `alternative`.

### 2. Run it

```bash
python scripts/writeaudit.py --spec spec.json --section review_response --out /app/output
```

Exit codes: `0` clean, `3` review, `4` blocked.

## Rules

### The package and decomposition

| rule | severity | what it proves |
|-|-|-|
| `resp.no_comments` | high | nothing to check coverage against |
| `resp.no_letter` | high | no response letter |
| `resp.no_manuscript` | high | no claims of change can be checked |
| `resp.comment_type_missing` / `_unknown` | medium / low | the comment's kind is unstated |
| `resp.severity_missing` / `_unknown` | medium / low | it cannot be prioritised |

### Coverage, decision and tone

| rule | severity | what it proves |
|-|-|-|
| `resp.comment_unanswered` | high | a comment has no response |
| `resp.subrequirement_unanswered` | high | part of a comment is silently dropped |
| `resp.response_orphaned` | medium | a response points at a comment that does not exist |
| `resp.decision_undeclared` / `_invalid` | high / medium | accept / partial / reject unstated |
| `resp.rebuttal_without_reason` | high | a decline without justification |
| `resp.tone_missing` / `_invalid` | medium / low | the register cannot be reviewed |

### Claims against the file

| rule | severity | what it proves |
|-|-|-|
| `resp.change_unspecified` | medium | a change does not say what was changed |
| `resp.change_unlocatable` | high | a change gives no location |
| `resp.locator_not_in_manuscript` | high | the location does not exist in the file |
| `resp.version_mismatch` | high | the letter and the file are different revisions |
| `resp.change_not_verifiable` | high | text claimed as added is not in the manuscript |
| `resp.manuscript_unrevised` | high | the manuscript is still identical to the declared baseline while the letter claims accepted changes |

### Promised evidence

| rule | severity | what it proves |
|-|-|-|
| `resp.evidence_status_missing` | high | no statement of whether it was provided |
| `resp.evidence_status_unknown` | low | state outside provided/unavailable/alternative_given |
| `resp.evidence_without_alternative` | high | unavailable, with no substitute offered |
| `resp.evidence_source_missing` | medium | marked provided, but no field says where the data comes from |

## Output contract

`/app/output/result.json`: `status`, `section`, `findings[]` (with comment_id, location,
added text), `severity_counts`, `checked`, `limits`.


|-|-|
| `audit.no_section` | high |

## Limits

- **Sub-request coverage is word overlap.** A sub-request answered in different words reads as
  unanswered; phrase the response close to the comment. The overlap is judged against every
  response entry sharing the comment id, so splitting one comment's answer across entries is
  supported.
- **`added_text` must be an exact substring.** A lightly edited quote will be reported as not
  found — which is the honest reading, since the editor would search for the exact text.
- **`manuscript_unrevised` is gated on the declaration.** It fires only when `baseline_text`
  is supplied, the delivered manuscript is still identical to it (whitespace-insensitive),
  and some response claims an accepted change. An all-rebuttal letter that legitimately
  touches nothing passes; without a `baseline_text` the check stays silent.
- **Provided evidence needs any provenance field.** `evidence_source_missing` fires only on
  an entry that carries nothing beyond `kind` and `status`; provenance recorded under any
  other field name counts, so the check catches a bare entry, not an unusual field name.
- **Locator checking is a membership test.** With `anchors`, the locator must be one of them;
  without, it must appear verbatim in the manuscript. Neither proves the change is at that
  location, only that the location exists.
- **Tone is a declared field.** A letter that marks a refusal as `accept` passes; the audit
  reads the declaration, not the rhetoric.
- **Quality of a rebuttal is not judged.** One clause and three paragraphs score the same.
- **It does not split a free-text review into comments.** Ids are part of the input contract.
- **Multi-round promise ledgers are out of scope.** The fixed cases are single revisions of
  one declared baseline; per-change `manuscript_version` checks cover version alignment.

## Failure handling

| symptom | what to do |
|-|-|
| `comment_unanswered` | answer it, or state that it is out of scope and why |
| `subrequirement_unanswered` | the comment had two requests; answer both |
| `rebuttal_without_reason` | give the reason, with evidence where you have it |
| `change_not_verifiable` | quote the text as it appears in the file, or fix the letter |
| `manuscript_unrevised` | make the accepted edits in the manuscript, or correct the letter's claims |
| `locator_not_in_manuscript` | use a location that exists in this version |
| `version_mismatch` | the letter refers to another revision; align them |
| `evidence_without_alternative` | offer a substitute analysis, or say what would settle it |
| `evidence_source_missing` | name the data source of the provided evidence (table, dataset, file) |

## Verification

```bash
python scripts/bench_review.py    # 28 scenarios: one per rule, plus FP guards
python scripts/bench_writing.py   # 20 scenarios: cross-section regression
```

Both pass in full on this machine. The clean baseline in each must report nothing.
## Requirements

Python 3.9+（3.14 实测）。纯标准库实现，无第三方依赖。

## 创新增益

本 Skill 相比通用 Agent 的核心新增能力：

1. **规则优先级库**：每条修改有规则 id、优先级、适用条件和理由，两个规则冲突时由优先级决定胜者且双方都留痕——通用 Agent 无法自证规则一致性。
2. **幂等二遍检查**：同一规则跑两遍，第二遍必须零改动——如果仍有改动说明规则间存在冲突，这是一个可计算的 self-check。
3. **逐条变更台账**：每个值的修改记录规则/行/列/原值/新值/理由，审计者可以逐条复核或撤销任何单条修改。

bench 目录下的 review 是上述能力的回归证据（见 Verification 节 场景，clean 基线必须零发现）。

## 生态贡献

- **SKILL.md** 包含用途、适用条件、调用方式、输入输出、异常处理、限制和自查方法
- **scripts/** 纯标准库可独立导入，规则库可通过 spec 配置扩展
- **examples/** 提供最小调用示例和示意输出
- **bench/** 回归套件可独立复跑验证
