"""Real-file, contract and non-destruction checks for library-filecare."""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import filecare  # noqa: E402

CLI = Path(__file__).resolve().parent / "filecare_cli.py"


def _run(args):
    return subprocess.run([sys.executable, "-I", "-X", "utf8", str(CLI)] + list(map(str, args)),
                          capture_output=True, text=True, timeout=120)


def _fingerprints(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob("*") if p.is_file()}


def scen_raw_hash_not_filename(tmp, name):
    root = tmp / ("root-" + name); root.mkdir()
    (root / "a.txt").write_text("identical bytes", encoding="utf-8")
    (root / "renamed.txt").write_text("identical bytes", encoding="utf-8")
    (root / "same-title.txt").write_text("different bytes", encoding="utf-8")
    result = filecare.run({}, root)
    group = result["duplicates"][0]
    assert len(group["sha256"]) == 64
    return group["paths"] == ["a.txt", "renamed.txt"] and len(result["documents"]) == 3


def scen_sidecar_provenance_conflicts(tmp, name):
    root = tmp / ("root-" + name); root.mkdir()
    (root / "preprint.txt").write_text("first content", encoding="utf-8")
    (root / "published.txt").write_text("second content", encoding="utf-8")
    (root / "metadata.json").write_text(json.dumps({"records": [
        {"path": "preprint.txt", "meta": {"title": "Same paper", "year": 2023, "doi": "DOI:10.1/X"}},
        {"path": "published.txt", "meta": {"title": "Same paper", "year": 2024, "doi": "10.1/x"}},
    ]}), encoding="utf-8")
    r = filecare.run({"meta_fields": ["author"]}, root)
    docs = {d["path"]: d for d in r["documents"]}
    return r["version_candidates"] and r["version_candidates"][0]["authoritative"] is None \
        and r["metadata_conflicts"][0]["field"] == "year" \
        and docs["preprint.txt"]["meta_src"]["doi"].endswith(":doi") \
        and docs["published.txt"]["metadata_missing"] == ["author"]


def scen_attachment_links(tmp, name):
    root = tmp / ("root-" + name); root.mkdir()
    for rel in ("main.txt", "supplement.txt", "orphan.dat"):
        (root / rel).write_text(rel, encoding="utf-8")
    spec = {"records": [{"id": "main", "path": "main.txt", "aliases": ["alias-main"],
                         "attachments": ["supplement.txt", "missing.pdf"]},
                        {"path": "main.txt", "attachments": ["alias-main", "../outside.txt"]}]}
    r = filecare.run(spec, root)
    return len(r["attachments"]["missing"]) == 2 and r["attachments"]["orphans"] == ["orphan.dat"] \
        and r["attachments"]["referenced_files"] == ["main.txt", "supplement.txt"]


def scen_plan_readonly_and_collisions(tmp, name):
    root = tmp / ("root-" + name); root.mkdir()
    (root / "a.txt").write_text("one", encoding="utf-8")
    (root / "b.txt").write_text("two", encoding="utf-8")
    spec = {"structure": [{"folder": "papers", "cues": ["one", "two"]}],
            "records": [{"path": "a.txt", "meta": {"title": "A/B: same"}},
                        {"path": "b.txt", "meta": {"title": "A/B: same"}}]}
    before = _fingerprints(root)
    r = filecare.run(spec, root)
    after = _fingerprints(root)
    targets = [p["recommended_path"] for p in r["operation_plan"]]
    return before == after and len(set(targets)) == 2 and all(p["executed"] is False for p in r["operation_plan"]) \
        and r["counts"]["executed_moves"] == 0 and r["operation_evidence"]["input_writes"] == 0


def scen_missing_metadata_never_invented(tmp, name):
    root = tmp / ("root-" + name); root.mkdir()
    (root / "Author 2024 DOI 10.1-fake.txt").write_text("just body", encoding="utf-8")
    r = filecare.run({"meta_fields": ["author", "year", "doi"]}, root)
    doc = r["documents"][0]
    return doc["meta"] == {} and doc["metadata_missing"] == ["author", "year", "doi"] \
        and doc["title"] == "Author 2024 DOI 10.1-fake"  # display fallback only, not metadata


def scen_real_ooxml_extraction(tmp, name):
    root = tmp / ("root-" + name); root.mkdir()
    with zipfile.ZipFile(root / "paper.docx", "w") as zf:
        zf.writestr("docProps/core.xml", "<cp:coreProperties xmlns:cp='x' xmlns:dc='d'><dc:title>Real title</dc:title><dc:creator>Li</dc:creator></cp:coreProperties>")
        zf.writestr("word/document.xml", "<w:document xmlns:w='w'><w:p><w:r><w:t>缓冲液配方正文</w:t></w:r></w:p></w:document>")
    (root / "archive.zip").write_bytes(b"not a text document")
    r = filecare.run({}, root)
    docs = {d["path"]: d for d in r["documents"]}
    return docs["paper.docx"]["text_extraction"]["status"] == "extracted" \
        and docs["paper.docx"]["meta"] == {"title": "Real title", "author": "Li"} \
        and docs["archive.zip"]["text_extraction"]["status"] == "unsupported" \
        and r["status"] == "partial"


def scen_retrieval_hit_and_miss(tmp, name):
    root = tmp / ("root-" + name); root.mkdir()
    (root / "protocol.txt").write_text("Tris 缓冲液 50 mM，pH 7.4。", encoding="utf-8")
    hit = filecare.run({}, root, query="缓冲液")
    miss = filecare.run({}, root, query="quantum chromodynamics")
    return hit["retrieval"]["hits"][0]["path"] == "protocol.txt" \
        and "缓冲液" in hit["retrieval"]["hits"][0]["snippet"] \
        and miss["retrieval"]["empty"] and miss["retrieval"]["hits"] == []


def scen_cli_refusal_full_contract(tmp, name):
    root = tmp / ("root-" + name); root.mkdir(); (root / "a.txt").write_text("a", encoding="utf-8")
    case = tmp / "case.json"
    case.write_text(json.dumps({"case_id": name, "output_contract": {
        "library_result": {}, "operation_evidence": {}, "failure_recovery": {}, "required": "yes"}}), encoding="utf-8")
    bad = tmp / "bad.json"; bad.write_text("{oops", encoding="utf-8")
    out = tmp / "out"
    p = _run(["--root", root, "--spec", bad, "--case", case, "--out", out])
    r = json.loads((out / "result.json").read_text(encoding="utf-8"))
    return p.returncode == 5 and r["case_id"] == name and r["required"] == "yes" \
        and "library_result" in r and "failure_recovery" in r and r["status"] == "undetermined"


def scen_cli_deterministic_idempotent(tmp, name):
    root = tmp / ("root-" + name); root.mkdir(); (root / "a.txt").write_text("alpha beta", encoding="utf-8")
    case = tmp / "case.json"; case.write_text(json.dumps({"case_id": name, "output_contract": {"library_result": {}}}), encoding="utf-8")
    out = tmp / "out"
    args = ["--root", root, "--case", case, "--out", out, "--query", "alpha"]
    p1 = _run(args); raw1 = (out / "result.json").read_bytes()
    p2 = _run(args); raw2 = (out / "result.json").read_bytes()
    return p1.returncode == p2.returncode == 0 and raw1 == raw2 \
        and (out / "file_inventory.json").is_file() and (out / "operation_plan.json").is_file()


def scen_cli_missing_root_contract(tmp, name):
    case = tmp / "case.json"; case.write_text(json.dumps({
        "case_id": name, "output_contract": {"library_result": {}, "failure_recovery": {}, "n": 4}}), encoding="utf-8")
    out = tmp / "out"
    p = _run(["--root", tmp / "absent", "--case", case, "--out", out])
    r = json.loads((out / "result.json").read_text(encoding="utf-8"))
    return p.returncode == 5 and r["case_id"] == name and r["n"] == 4 \
        and r["refusal"]["rule"] == "filecare.root_missing"


def scen_version_lineage_diagnostics(tmp, name):
    root = tmp / ("root-" + name); root.mkdir()
    for rel in ("a.txt", "b.txt", "c.txt", "d.txt"):
        (root / rel).write_text(rel, encoding="utf-8")
    spec = {"records": [
        {"path": "a.txt", "supersedes": "b.txt"},
        {"path": "b.txt", "supersedes": "a.txt"},
        {"path": "c.txt", "supersedes": "b.txt"},
        {"path": "d.txt", "version_of": "missing.txt"},
    ]}
    r = filecare.run(spec, root)
    rules = {f["rule"]: f["entries"] for f in r["findings"]}
    return r["status"] == "partial" and rules["filecare.version_cycle"][0]["paths"] == ["a.txt", "b.txt", "a.txt"] \
        and rules["filecare.version_branch"][0]["to"] == "b.txt" \
        and rules["filecare.version_dangling"][0]["reference"] == "missing.txt" \
        and any(x["field"] == "version_of" for x in r["attachments"]["missing"]) \
        and len(r["declared_version_links"]) == 4


def scen_version_difference_evidence(tmp, name):
    root = tmp / ("root-" + name); root.mkdir()
    (root / "v1.txt").write_text("same\nold line\nend\n", encoding="utf-8")
    (root / "v2.txt").write_text("same\nnew line\nend\n", encoding="utf-8")
    spec = {"records": [{"path": "v1.txt", "meta": {"title": "Paper", "year": 2024}},
                        {"path": "v2.txt", "meta": {"title": "Paper", "year": 2024}}]}
    r = filecare.run(spec, root)
    group = r["version_candidates"][0]
    diff = group["comparisons"][0]
    return group["difference_status"] == "text_compared" and group["authoritative"] is None \
        and "-old line" in diff["unified_diff"] and "+new line" in diff["unified_diff"] \
        and len(diff["diff_sha256"]) == 64 and diff["text_delta_chars"] == 0 \
        and diff["evidence"]["from_locator"].startswith("filecare.text:v1.txt#")


def scen_source_and_search_locators(tmp, name):
    root = tmp / ("root-" + name); root.mkdir()
    (root / "a.txt").write_text("prefix target suffix", encoding="utf-8")
    (root / "metadata.json").write_text(json.dumps({"a.txt": {"author": "Li"}}), encoding="utf-8")
    r = filecare.run({}, root, query="target")
    doc = next(d for d in r["documents"] if d["path"] == "a.txt")
    evidence = doc["meta_evidence"]["author"]
    return evidence["source_locator"] == "metadata.json:author" \
        and len(evidence["value_sha256"]) == 64 and doc["title_source"] == "filecare.display_fallback:a.txt#stem" \
        and doc["stat"]["source_locator"] == "root:a.txt#stat" \
        and r["retrieval"]["hits"][0]["evidence"]["start_char"] == 7 \
        and r["retrieval"]["hits"][0]["snippet"] == "prefix target suffix"


def scen_operation_log_and_contract(tmp, name):
    root = tmp / ("root-" + name); root.mkdir()
    (root / "a.txt").write_text("body", encoding="utf-8")
    case = tmp / "case.json"
    case.write_text(json.dumps({"case_id": name, "output_contract": {
        "operation_log": {}, "changes": {}, "sources": {}}}), encoding="utf-8")
    out = tmp / "out"
    p = _run(["--root", root, "--case", case, "--out", out])
    r = json.loads((out / "result.json").read_text(encoding="utf-8"))
    plan = json.loads((out / "operation_plan.json").read_text(encoding="utf-8"))
    row = r["operation_plan"][0]
    log = r["operation_log"][0]
    before = _fingerprints(root)
    p2 = _run(["--root", root, "--case", case, "--out", out])
    after = _fingerprints(root)
    return p.returncode == p2.returncode == 0 and before == after \
        and plan["log"] == r["operation_log"] and r["operation_log"] == r["changes"]["operations"] \
        and row["operation_id"] == log["operation_id"] and log["executed"] is False \
        and row["preconditions"] and row["rollback_sha256"] == row["source_sha256"] \
        and len(r["operation_evidence"]["post_inventory_hash_errors"]) == 0


def scen_invalid_folder_falls_back_safely(tmp, name):
    root = tmp / ("root-" + name); root.mkdir()
    (root / "a.txt").write_text("body", encoding="utf-8")
    spec = {"structure": [{"folder": "../escape", "cues": ["body"]}]}
    before = _fingerprints(root)
    r = filecare.run(spec, root)
    row = r["operation_plan"][0]
    return before == _fingerprints(root) and row["recommended_path"] == "review/未归类/a.txt" \
        and any(f["rule"] == "filecare.plan_path_invalid" for f in r["findings"]) \
        and r["status"] == "partial"


def scen_collision_suffix_cannot_repeat(tmp, name):
    root = tmp / ("root-" + name); root.mkdir()
    values = ["one", "two", "three"]
    for i, value in enumerate(values):
        (root / f"{i}.txt").write_text(value, encoding="utf-8")
    spec = {"records": [{"path": f"{i}.txt", "meta": {"title": "Same"}} for i in range(3)]}
    r = filecare.run(spec, root)
    targets = [row["recommended_path"] for row in r["operation_plan"]]
    return len(set(targets)) == 3 and all(not target.startswith("../") for target in targets)


def scen_export_failure_recovery(tmp, name):
    import filecare_cli
    root = tmp / ("root-" + name); root.mkdir()
    (root / "a.txt").write_text("body", encoding="utf-8")
    case = tmp / "case.json"
    case.write_text(json.dumps({"case_id": name, "output_contract": {"failure_recovery": {}}}), encoding="utf-8")
    out = tmp / "out"
    original = filecare_cli.filecare.render_inventory

    def fail_render(result):
        raise OSError("simulated disk full")

    filecare_cli.filecare.render_inventory = fail_render
    try:
        r = filecare_cli.run(root, None, case, None, out)
    finally:
        filecare_cli.filecare.render_inventory = original
    return r["status"] == "undetermined" and r["refusal"]["rule"] == "filecare.export_failed" \
        and r["recovery"]["action"] == "remove the listed partial output files before retrying" \
        and any(n.endswith("file_inventory.json") for n in r["recovery"]["partial_outputs"]) \
        and r["failure_recovery"]["recovery"]["required"] is True \
        and r["failure_recovery"]["recovery"]["partial_outputs_removed"] is False


def scen_real_tree_collision_rollback_readonly(tmp, name):
    root = tmp / ("root-" + name); root.mkdir()
    (root / "input").mkdir()
    (root / "input" / "a.txt").write_bytes(b"new bytes\nbody")
    (root / "papers").mkdir()
    (root / "papers" / "Shared.txt").write_bytes(b"do not overwrite")
    (root / "papers" / "shared.txt").write_bytes(b"case-folded occupant")
    spec = {"structure": [{"folder": "papers", "cues": ["new"]}],
            "records": [{"path": "input/a.txt", "meta": {"title": "Shared"}}]}
    before = _fingerprints(root)
    result = filecare.run(spec, root)
    plan = result["operation_plan"]
    row = next(p for p in plan if p["source"] == "input/a.txt")
    assert row["recommended_path"].startswith("papers/Shared-") \
        and row["recommended_path"] not in {"papers/Shared.txt", "papers/shared.txt"}
    # EXAMPLE ONLY: an untouched source makes the reversal a verified no-op.
    assert row["action"] == "review_move"
    assert not (root / row["recommended_path"]).exists()
    assert result["counts"]["destination_conflicts"] >= 1
    assert result["rollback_plan"]["status"] == "ready"
    assert all(op["executed"] is False for op in result["rollback_plan"]["operations"])
    return before == _fingerprints(root) and result["operation_evidence"]["input_writes"] == 0


def scen_rollback_blocks_conflicting_target(tmp, name):
    root = tmp / ("root-" + name); root.mkdir()
    (root / "a.txt").write_text("original", encoding="utf-8")
    result = filecare.run({"records": [{"path": "a.txt", "meta": {"title": "Moved"}}]}, root)
    row = result["operation_plan"][0]
    # EXAMPLE ONLY: model a destination that already contains another file.
    target = root / row["recommended_path"]
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("conflicting existing file", encoding="utf-8")
    (root / "a.txt").unlink()
    before = _fingerprints(root)
    rollback = filecare.plan_rollback({"operation_plan": [row]}, root)
    return rollback["status"] == "blocked" and rollback["blocked"][0]["target"] == row["recommended_path"] \
        and rollback["executed_moves"] == 0 and before == _fingerprints(root)


SCENARIOS = [
    ("raw_hash_not_filename", scen_raw_hash_not_filename),
    ("real_tree_collision_rollback_readonly", scen_real_tree_collision_rollback_readonly),
    ("rollback_blocks_conflicting_target", scen_rollback_blocks_conflicting_target),
    ("sidecar_provenance_conflicts", scen_sidecar_provenance_conflicts),
    ("attachment_links", scen_attachment_links),
    ("plan_readonly_and_collisions", scen_plan_readonly_and_collisions),
    ("missing_metadata_never_invented", scen_missing_metadata_never_invented),
    ("real_ooxml_extraction", scen_real_ooxml_extraction),
    ("retrieval_hit_and_miss", scen_retrieval_hit_and_miss),
    ("cli_refusal_full_contract", scen_cli_refusal_full_contract),
    ("cli_deterministic_idempotent", scen_cli_deterministic_idempotent),
    ("cli_missing_root_contract", scen_cli_missing_root_contract),
    ("version_lineage_diagnostics", scen_version_lineage_diagnostics),
    ("version_difference_evidence", scen_version_difference_evidence),
    ("source_and_search_locators", scen_source_and_search_locators),
    ("operation_log_and_contract", scen_operation_log_and_contract),
    ("invalid_folder_falls_back_safely", scen_invalid_folder_falls_back_safely),
    ("collision_suffix_cannot_repeat", scen_collision_suffix_cannot_repeat),
    ("export_failure_recovery", scen_export_failure_recovery),
]


def main() -> int:
    rows = []
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        for name, fn in SCENARIOS:
            try:
                ok, why = bool(fn(tmp, name)), ""
            except Exception as exc:
                ok, why = False, f"raised {type(exc).__name__}: {exc}"
            rows.append({"scenario": name, "pass": ok, "why": why})
            print(("PASS" if ok else "FAIL") + f"  {name:<40}" + why)
    passed = sum(r["pass"] for r in rows)
    report = {"schema_version": "library-filecare-bench/v1", "scenarios": rows,
              "totals": {"passed": passed, "of": len(rows)}}
    (Path(__file__).resolve().parent / "report_filecare.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n{passed}/{len(rows)} scenarios pass")
    return int(passed != len(rows))


if __name__ == "__main__":
    raise SystemExit(main())
