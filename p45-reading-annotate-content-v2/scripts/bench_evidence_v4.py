"""v4 regressions plus v5 evidence/provenance/failure-contract additions.

All fixtures are synthetic and temporary; no platform case or gold answer is used.
Each scenario is independently runnable by importing this module.
"""
from __future__ import annotations

import csv
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLI = HERE / "annotate_cli.py"
sys.path.insert(0, str(HERE))
import annotate  # noqa: E402
import reader  # noqa: E402

SOURCE = ("1 Results\n"
          "Porous coatings raise the uptake rate three-fold in the pilot and six replicates agreed.\n"
          "\f2 Limits\n"
          "Only one coating thickness was tested.\n")


def cli(*args):
    return subprocess.run([sys.executable, "-I", "-X", "utf8", str(CLI)] + list(args),
                          capture_output=True, text=True, timeout=120)


def clean(proc):
    return "Traceback" not in proc.stderr and "Traceback" not in proc.stdout


def make(root, name="evidence"):
    store = root / (name + ".json")
    doc = root / (name + ".txt")
    doc.write_text(SOURCE, encoding="utf-8", newline="")
    annotations = root / (name + "-ann.json")
    annotations.write_text(json.dumps([{
        "quote": "three-fold", "page": 1, "type": "highlight", "color": "yellow",
        "note": "结果：吸收速率提高三倍", "kind": "result",
        "evidence_claims": [
            {"text": "吸收速率提高三倍", "evidence_quote": "raise the uptake rate three-fold"},
            {"text": "六个重复一致", "evidence_quote": "six replicates agreed"},
            {"text": "这个结果不存在的断言", "evidence_quote": "not in this source"},
            {"text": "重复证据需要消歧", "evidence_quote": "the"},
            {"text": "证据记录形状错误"},
        ],
    }], ensure_ascii=False), encoding="utf-8")
    case = root / (name + "-case.json")
    case.write_text(json.dumps({"case_id": "evidence-v4", "output_contract": {
        "annotations": [], "knowledge_cards": [], "claim_evidence": [],
        "evidence": [], "failures": [], "deliverable": "verified claim evidence"}}),
        encoding="utf-8")
    procs = [cli("--store", str(store), "load", "--doc-id", "paper", "--doc-file", str(doc)),
             cli("--store", str(store), "ingest", "--doc-id", "paper",
                 "--annotations", str(annotations))]
    if any(p.returncode != 0 or not clean(p) for p in procs):
        raise AssertionError([(p.returncode, p.stdout, p.stderr) for p in procs])
    return store, doc, annotations, case


def evidence_claims_verified(tmp):
    store, doc, annotations, case = make(tmp)
    proc = cli("--store", str(store), "result", "--out", str(tmp / "out"), "--case", str(case))
    if proc.returncode != 3 or not clean(proc):
        return False
    result = json.loads((tmp / "out" / "result.json").read_text(encoding="utf-8"))
    claims = result["claim_evidence"]
    return (result["status"] == "partial" and len(claims) == 5
            and [c["claim"]["status"] for c in claims] ==
            ["verified", "verified", "unsupported", "ambiguous", "invalid"]
            and claims[0]["claim"]["anchor"]["start"] ==
            SOURCE.split("\f")[0].splitlines()[1].index("raise the uptake rate three-fold")
            and claims[0]["claim"]["anchor"]["quote"] == "raise the uptake rate three-fold"
            and result["evidence"] == claims and result["failures"] == []
            and len(result["uncertainty"]) == 3)


def exact_source_file_hash_preserved(tmp):
    store, doc, annotations, case = make(tmp)
    proc = cli("--store", str(store), "result", "--out", str(tmp / "out"), "--case", str(case))
    result = json.loads((tmp / "out" / "result.json").read_text(encoding="utf-8"))
    document = result["documents"][0]
    expected = hashlib.sha256(doc.read_bytes()).hexdigest()
    raw = doc.read_text(encoding="utf-8").replace("\r\n", "\n").replace("\r", "\n")
    normalized = "\n".join(page.strip("\n") for page in raw.split("\f"))
    normalized_sha = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    return (proc.returncode == 3 and document["source_sha256"] == expected
            and document["text_sha256"] == normalized_sha
            and expected != normalized_sha
            and result["cards"][0]["source_sha256"] == expected
            and "source_file_sha256: " + expected in
            (tmp / "out" / "cards.md").read_text(encoding="utf-8"))


def evidence_offsets_and_ambiguous_refused(tmp):
    ws = reader.Workspace(tmp / "offset.json")
    ws.add_document("d", "The result replicated the result of the pilot.", [])
    ann = annotate.Annotator(ws)
    base = {"quote": "result", "start": 26, "type": "underline", "note": "结果：重复",
            "evidence_claims": [{"text": "第二次 result", "evidence_quote": "result"}]}
    result = ann.ingest("d", [base])
    notes = ann.structured_notes()
    claim = notes[0]["evidence_claims"][0]
    resolved = dict(base, evidence_claims=[{"text": "第二次 result", "evidence_quote": "result",
                                            "start": 26, "end": 32}])
    again = ann.ingest("d", [resolved])
    claim2 = ann.structured_notes()[0]["evidence_claims"][0]
    return (result["ok"] and again["ok"] and claim["status"] == "ambiguous"
            and claim["candidate_ranges"] == [{"start": 4, "end": 10},
                                               {"start": 26, "end": 32}]
            and claim2["status"] == "verified" and claim2["anchor"]["start"] == 26)


def invalid_coordinate_types_refused(tmp):
    ws = reader.Workspace(tmp / "types.json")
    ws.add_document("d", "Porous coatings raise uptake.", [])
    ann = annotate.Annotator(ws)
    result = ann.ingest("d", [
        {"quote": "uptake", "page": True, "type": "highlight"},
        {"quote": "uptake", "start": False, "type": "underline"},
        {"quote": "uptake", "start": 1.5, "type": "margin"},
        {"quote": "uptake", "page": [1], "type": "web-clip"},
    ])
    return (not result["accepted"] and len(result["refused"]) == 4
            and {r["rule"] for r in result["refused"]} ==
            {"ann.anchor_page_conflict", "ann.anchor_offset_conflict"})


def reload_changed_document_protected(tmp):
    store = tmp / "reload.json"
    doc = tmp / "reload.txt"
    doc.write_text("Alpha result.\n", encoding="utf-8")
    first = cli("--store", str(store), "load", "--doc-id", "paper", "--doc-file", str(doc))
    doc.write_text("Beta result.\n", encoding="utf-8")
    second = cli("--store", str(store), "load", "--doc-id", "paper", "--doc-file", str(doc))
    workspace = reader.Workspace(store)
    return (first.returncode == 0 and second.returncode == 4 and clean(second)
            and workspace.data["documents"]["paper"]["paragraphs"] == ["Alpha result."]
            and workspace.data["failures"][0]["rule"] == "ann.document_changed")


def command_failures_reach_result_and_clear_on_success(tmp):
    store = tmp / "failure.json"
    doc = tmp / "failure.txt"
    annfile = tmp / "failure-ann.json"
    doc.write_text("Alpha result.\n", encoding="utf-8")
    annfile.write_text(json.dumps([{"quote": "result", "type": "highlight"}]), encoding="utf-8")
    loaded = cli("--store", str(store), "load", "--doc-id", "paper", "--doc-file", str(doc))
    bad = cli("--store", str(store), "ingest", "--doc-id", "missing", "--annotations", str(annfile))
    proc = cli("--store", str(store), "result", "--out", str(tmp / "out"))
    result = json.loads((tmp / "out" / "result.json").read_text(encoding="utf-8"))
    # A successful retry for the same document resolves its command failure.
    cli("--store", str(store), "load", "--doc-id", "missing", "--doc-file", str(doc))
    good = cli("--store", str(store), "ingest", "--doc-id", "missing", "--annotations", str(annfile))
    final = cli("--store", str(store), "result", "--out", str(tmp / "final"))
    final_result = json.loads((tmp / "final" / "result.json").read_text(encoding="utf-8"))
    return (loaded.returncode == 0 and bad.returncode == 4 and proc.returncode == 4
            and good.returncode == 0 and final.returncode == 0
            and result["status"] == "failed"
            and any(f["rule"] == "ann.doc_not_loaded" for f in result["failure_recovery"])
            and final_result["status"] == "done" and final_result["failure_recovery"] == [])


def claim_evidence_retrieval_gate(tmp):
    ws = reader.Workspace(tmp / "retrieval.json")
    ws.add_document("d", "Absorption increased three-fold in this experiment.", [])
    ann = annotate.Annotator(ws)
    ann.ingest("d", [{"quote": "three-fold", "type": "highlight", "note": "结果：三倍",
                      "evidence_claims": [
                          {"text": "催化效率提升", "evidence_quote": "Absorption increased"},
                          {"text": "量子纠缠增强", "evidence_quote": "not present"},
                      ]}])
    notes = ann.structured_notes()
    return (len(ann.retrieve("催化效率", notes)) == 1
            and ann.retrieve("量子纠缠", notes) == [])


def result_refusal_preserves_valid_case_contract(tmp):
    store = tmp / "broken.json"
    store.write_text("{broken", encoding="utf-8")
    case = tmp / "case.json"
    case.write_text(json.dumps({"case_id": "broken-store-v4", "output_contract": {
        "annotations": [], "claim_evidence": [], "failures": [], "deliverable": "partial"}}),
        encoding="utf-8")
    proc = cli("--store", str(store), "result", "--out", str(tmp / "out"), "--case", str(case))
    result = json.loads((tmp / "out" / "result.json").read_text(encoding="utf-8"))
    return (proc.returncode == 5 and clean(proc) and result["status"] == "undetermined"
            and result["case_id"] == "broken-store-v4"
            and result["annotations"] == [] and result["claim_evidence"] == []
            and result["failures"] == result["failure_recovery"]
            and result["failure_recovery"][0]["rule"] == "ann.store_unreadable")


def csv_and_index_claim_evidence(tmp):
    store, doc, annotations, case = make(tmp)
    proc = cli("--store", str(store), "result", "--out", str(tmp / "out"), "--case", str(case))
    with (tmp / "out" / "review.csv").open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    index = json.loads((tmp / "out" / "index.json").read_text(encoding="utf-8"))
    verified = json.loads(rows[0]["verified_claim_evidence"])
    unresolved = json.loads(rows[0]["unresolved_claim_evidence"])
    return (proc.returncode == 3 and len(verified) == 2 and len(unresolved) == 3
            and rows[0]["source_sha256"] == hashlib.sha256(doc.read_bytes()).hexdigest()
            and index["schema_version"] == "annotate/v5"
            and len(index["cards"][0]["claim_evidence"]) == 5
            and index["documents"][0]["source_sha256"] == rows[0]["source_sha256"])


def explicit_cross_paragraph_evidence(tmp):
    ws = reader.Workspace(tmp / "cross.json")
    ws.add_document("d", "Result three-fold.\f\nLimits: one thickness only.", [1])
    ann = annotate.Annotator(ws)
    claims = [
        {"text": "原文结果", "evidence_quote": "three-fold"},
        {"text": "明确跨段限制", "paragraph": 1,
         "evidence_quote": "one thickness only"},
        {"text": "页码跨段", "page": 2,
         "evidence_quote": "one thickness only"},
        {"text": "冲突定位", "paragraph": 1, "page": 1,
         "evidence_quote": "one thickness only"},
        {"text": "错误偏移", "evidence_quote": "three-fold", "start": 2, "end": 8},
        {"text": "歧义页不猜", "evidence_quote": "same", "page": 1},
    ]
    ann.ingest("d", [{"quote": "three-fold", "type": "highlight", "note": "结果",
                      "evidence_claims": claims}])
    claims2 = ann.structured_notes()[0]["evidence_claims"]
    return ([c["status"] for c in claims2] ==
            ["verified", "verified", "verified", "invalid", "invalid", "unsupported"]
            and claims2[1]["anchor"]["paragraph"] == 1
            and claims2[1]["anchor"]["page"] == 2
            and claims2[0]["claim_id"] != claims2[1]["claim_id"])


def in_place_version_change_downgrades_evidence(tmp):
    ws = reader.Workspace(tmp / "version.json")
    ws.add_document("d", "Alpha stable result.", [], source_bytes=b"Alpha stable result.\n")
    ann = annotate.Annotator(ws)
    ann.ingest("d", [{"quote": "Alpha", "type": "highlight", "note": "批注",
                      "evidence_claims": [{"text": "量子纠缠结论",
                                           "evidence_quote": "stable result"}]}])
    # Simulate an external editor changing the store without using load protection.
    ws.data["documents"]["d"]["paragraphs"][0] = "Beta stable result."
    # Change only the source-version hash; the quote may still resolve verbatim.
    ws.data["documents"]["d"]["source_sha256"] = hashlib.sha256(
        b"Beta stable result.\n").hexdigest()
    notes = ann.structured_notes()
    return (notes[0]["evidence_claims"][0]["status"] == "unsupported"
            and notes[0]["evidence_claims"][0]["rule"] == "ann.source_version_unresolved"
            and ws.annotations_verification()["ok"] is False
            and ann.retrieve("量子纠缠结论", notes) == [])


def duplicate_and_version_relations_distinguished(tmp):
    ws = reader.Workspace(tmp / "relations.json")
    payload = b"Shared exact result."
    ws.add_document("copy-a", "Shared exact result.", [], source_bytes=payload)
    ws.add_document("copy-b", "Shared exact result.", [], source_bytes=payload)
    ws.add_document("new-version", "Shared exact result.", [],
                    source_bytes=b"Shared exact result. Version two.")
    ann = annotate.Annotator(ws)
    for doc_id in ("copy-a", "copy-b", "new-version"):
        ann.ingest(doc_id, [{"quote": "result", "type": "highlight"}])
    edges = ann.version_siblings(ann.structured_notes())
    kinds = sorted(e["kind"] for e in edges)
    return (kinds == ["duplicate-source", "version-sibling", "version-sibling"]
            and next(e for e in edges if e["kind"] == "duplicate-source")["source_sha256"] ==
            hashlib.sha256(payload).hexdigest())


def partial_ingest_keeps_failure_and_returns_partial(tmp):
    store = tmp / "partial.json"
    doc = tmp / "partial.txt"
    doc.write_text("Alpha result.\n", encoding="utf-8")
    annfile = tmp / "partial-ann.json"
    annfile.write_text(json.dumps([{"quote": "result", "type": "highlight"},
                                   {"quote": "absent", "type": "underline"}]), encoding="utf-8")
    loaded = cli("--store", str(store), "load", "--doc-id", "d", "--doc-file", str(doc))
    bad = cli("--store", str(store), "ingest", "--doc-id", "d", "--annotations", str(annfile))
    ws = reader.Workspace(store)
    return (loaded.returncode == 0 and bad.returncode == 3 and clean(bad)
            and any(f.get("rule") == "ann.anchor_mismatch" for f in ws.data["failures"])
            and len(ws.data["annotations"]) == 1)


def changed_during_read_snapshot_consistent(tmp):
    from unittest.mock import patch
    store = tmp / "snapshot.json"
    doc = tmp / "snapshot.txt"
    original = b"Alpha stable result.\r\n"
    doc.write_bytes(original)
    real_read_bytes = Path.read_bytes

    def changing_read(path):
        data = real_read_bytes(path)
        if path == doc:
            path.write_bytes(b"Beta changed result.\n")
        return data

    with patch.object(Path, "read_bytes", changing_read):
        proc = cli("--store", str(store), "load", "--doc-id", "d", "--doc-file", str(doc))
    ws = reader.Workspace(store)
    document = ws.data["documents"]["d"]
    return (proc.returncode == 0 and clean(proc)
            and document["source_sha256"] == hashlib.sha256(original).hexdigest()
            and document["paragraphs"] == ["Alpha stable result."])


SCENARIOS = [
    ("claim_evidence_verified_or_explicitly_unresolved", evidence_claims_verified),
    ("exact_source_file_hash_preserved", exact_source_file_hash_preserved),
    ("evidence_offsets_and_ambiguous_refused", evidence_offsets_and_ambiguous_refused),
    ("invalid_coordinate_types_refused", invalid_coordinate_types_refused),
    ("reload_changed_document_protected", reload_changed_document_protected),
    ("command_failures_reach_result_and_clear_on_success",
     command_failures_reach_result_and_clear_on_success),
    ("claim_evidence_retrieval_gate", claim_evidence_retrieval_gate),
    ("result_refusal_preserves_valid_case_contract", result_refusal_preserves_valid_case_contract),
    ("csv_and_index_claim_evidence", csv_and_index_claim_evidence),
    ("explicit_cross_paragraph_evidence", explicit_cross_paragraph_evidence),
    ("in_place_version_change_downgrades_evidence", in_place_version_change_downgrades_evidence),
    ("duplicate_and_version_relations_distinguished", duplicate_and_version_relations_distinguished),
    ("partial_ingest_keeps_failure_and_returns_partial", partial_ingest_keeps_failure_and_returns_partial),
    ("load_uses_one_consistent_byte_snapshot", changed_during_read_snapshot_consistent),
]


def main():
    rows = []
    for name, fn in SCENARIOS:
        try:
            with tempfile.TemporaryDirectory() as td:
                ok = bool(fn(Path(td)))
            error = ""
        except Exception as exc:
            ok, error = False, f"{type(exc).__name__}: {exc}"
        rows.append({"scenario": name, "pass": ok, "error": error})
        print(f"{'PASS' if ok else 'FAIL'}  {name:<58} {error}")
    passed = sum(row["pass"] for row in rows)
    report = {"schema_version": "annotation-evidence-v5/v1", "scenarios": rows,
              "totals": {"passed": passed, "of": len(rows)}}
    (HERE / "report_evidence_v4.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n{passed}/{len(rows)} scenarios pass")
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
