"""Create the documented EXAMPLE ONLY input spec from the editable example."""
import json
import sys
from pathlib import Path


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--package", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    package, out = Path(a.package), Path(a.out)
    example = json.loads((package / "examples/spec.json").read_text(encoding="utf-8"))
    results = example["deliverable_text"]["results"]
    discussion = example["deliverable_text"]["discussion"]
    example["results_text"] = results
    example["discussion_text"] = discussion
    example["comparisons"][0].update({
        "test_name": "t-test",
        "source_ref": "EXAMPLE ONLY Table 1, coated-control row",
        "source_sentence": results.split(" Arm B")[0]})
    example["comparisons"][1].update({
        "test_name": "test not reported",
        "inference_status": "not_computable",
        "inference_not_computable": "EXAMPLE ONLY: no Arm B statistical output was supplied.",
        "source_ref": "EXAMPLE ONLY source note: Arm B output absent",
        "source_sentence": "Arm B showed a higher response but did not reach significance."})
    example["literature"][1].update({
        "response_type": "reconcile",
        "response_reason": "EXAMPLE ONLY: low-dose conditions differ.",
        "this_study_evidence": "coated samples showed higher uptake",
        "response_sentence": "Roe reports a conflicting result at low dose [roe2021], whereas this study found that coated samples showed higher uptake."})
    example["discussion_text"] = discussion.replace(
        "Roe reports a conflicting result [roe2021].",
        "Roe reports a conflicting result at low dose [roe2021], whereas this study found that coated samples showed higher uptake.")
    example["limits"] = ["EXAMPLE ONLY synthetic demonstration; not an official case or scientific result"]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(example, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
