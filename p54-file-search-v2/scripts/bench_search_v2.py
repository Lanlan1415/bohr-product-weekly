"""v2 recall/locator/evidence/contract regression scenarios.

These are author-side property tests, not official challenge answers. Run with:
    python -I -X utf8 scripts/bench_search_v2.py
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import localfiles  # noqa: E402
import search  # noqa: E402

CLI = Path(__file__).resolve().parent / "search_cli.py"


def _run(args):
    return subprocess.run([sys.executable, "-I", "-X", "utf8", str(CLI)] + list(map(str, args)),
                          capture_output=True, text=True, timeout=120)


def scen_fullwidth_query(tmp, name):
    _, res = search.search({"corpus": [{"id": "full", "text": "２０２４年 batch B17 完成。"}],
                            "query": "２０２４"})
    hit = res["hits"][0]
    loc = hit["passages"][0]["locator"]
    return not res["empty"] and loc["quote"] == "２０２４" and loc["start"] == 0 and loc["end"] == 4


def scen_accent_query(tmp, name):
    corpus = [{"id": "paper", "text": "Café uptake increased.\nRésumé evidence."}]
    _, res = search.search({"corpus": corpus, "query": "cafe"})
    hit = res["hits"][0]
    loc = hit["passages"][0]["locator"]
    return hit["doc_id"] == "paper" and loc["quote"] == "Café" and loc["start"] == 0


def scen_filter_only(tmp, name):
    corpus = [{"id": "a", "meta": {"project": "P1"}, "text": "alpha"},
              {"id": "b", "meta": {"project": "P2"}, "text": "beta"},
              {"id": "c", "text": "gamma"}]
    _, yes = search.search({"corpus": corpus, "query": {"filters": {"project": "P2"}}})
    _, no = search.search({"corpus": corpus, "query": {"filters": {"project": "P3"}}})
    return [h["doc_id"] for h in yes["hits"]] == ["b"] and yes["hits"][0]["passages"] == [] \
        and no["empty"] and no["no_result"]["reason"] == "filters_match_no_document"


def scen_docx_paragraph_locator(tmp, name):
    root = tmp / "docx"
    root.mkdir(exist_ok=True)
    with zipfile.ZipFile(root / "protocol.docx", "w") as zf:
        zf.writestr("word/document.xml",
                    "<w:document xmlns:w='w'><w:body>"
                    "<w:p><w:r><w:t>1 缓冲液配制</w:t></w:r></w:p>"
                    "<w:p><w:r><w:t>加入 Tris 缓冲液。</w:t></w:r></w:p>"
                    "<w:p><w:r><w:t>2 保存</w:t></w:r></w:p>"
                    "<w:p><w:r><w:t>4 C 保存。</w:t></w:r></w:p>"
                    "</w:body></w:document>")
    got = localfiles.build_corpus(root)
    doc = got["corpus"][0]
    idx = search.build_index(got["corpus"])["index"]
    res = search.run_query(idx, "Tris")["result"]
    loc = res["hits"][0]["passages"][0]["locator"]
    return doc["text"].splitlines() == ["1 缓冲液配制", "加入 Tris 缓冲液。", "2 保存", "4 C 保存。"] \
        and loc["paragraph"] == 1 and loc["section"] == "1 缓冲液配制" and loc["line"] == 2


def scen_xlsx_shared_strings(tmp, name):
    root = tmp / "xlsx"
    root.mkdir(exist_ok=True)
    with zipfile.ZipFile(root / "results.xlsx", "w") as zf:
        zf.writestr("xl/sharedStrings.xml",
                    "<sst xmlns:s='s'><si><t>Buffer uptake</t></si></sst>")
        zf.writestr("xl/worksheets/sheet1.xml",
                    "<worksheet xmlns:x='x'><sheetData><row r='1'>"
                    "<c r='A1' t='s'><v>0</v></c><c r='B1'><v>42</v></c>"
                    "</row></sheetData></worksheet>")
    got = localfiles.build_corpus(root)
    text = got["corpus"][0]["text"]
    _, res = search.search({"corpus": got["corpus"], "query": "Buffer"})
    loc = res["hits"][0]["passages"][0]["locator"]
    return text == "Buffer uptake | 42" and loc["quote"] == "Buffer" and loc["page"] == 1


def scen_alias_source_group(tmp, name):
    root = tmp / "aliases"
    root.mkdir(exist_ok=True)
    (root / "original.txt").write_text("Buffer formula version one.", encoding="utf-8")
    (root / "renamed.txt").write_text("Buffer formula version one.", encoding="utf-8")
    (root / "metadata.json").write_text(json.dumps({"records": [
        {"path": "original.txt", "meta": {"year": 2024}, "aliases": ["renamed.txt"]}
    ]}), encoding="utf-8")
    got = localfiles.build_corpus(root)
    _, res = search.search({"corpus": got["corpus"], "query": "Buffer"})
    alias = next(h for h in res["hits"] if h["doc_id"] == "renamed.txt")
    return alias["canonical_path"] == "original.txt" and alias["meta"]["year"] == 2024 \
        and res["evidence"]["independent_document_count"] == 1 \
        and res["evidence"]["alias_doc_id_sets"] == [["original.txt", "renamed.txt"]]


def scen_distinct_revisions(tmp, name):
    corpus = [{"id": "v1", "text": "Buffer recipe 50 mM.", "meta": {"version": "v1"}},
              {"id": "v2", "text": "Buffer recipe 60 mM revised.", "meta": {"version": "v2"}}]
    _, res = search.search({"corpus": corpus, "query": "Buffer"})
    return len(res["hits"]) == 2 and res["evidence"]["independent_document_count"] == 2 \
        and res["evidence"]["alias_doc_id_sets"] == []


def scen_cli_empty_exit3(tmp, name):
    corpus = tmp / "corpus.json"
    corpus.write_text(json.dumps({"documents": [{"id": "a", "text": "alpha"}]}), encoding="utf-8")
    out = tmp / "empty-out"
    proc = _run(["--corpus", corpus, "--query", "absent", "--out", out, "--empty-exit", "3"])
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    return proc.returncode == 3 and result["status"] == "ok" and result["empty"] \
        and result["no_result"]["reason"] == "no_term_match"


def scen_cli_bad_query_keeps_index(tmp, name):
    root = tmp / "root"
    root.mkdir(exist_ok=True)
    (root / "protocol.txt").write_text("Buffer recipe 50 mM.", encoding="utf-8")
    bad = tmp / "query.json"
    bad.write_text("{oops", encoding="utf-8")
    case = tmp / "case.json"
    case.write_text(json.dumps({"case_id": name, "output_contract": {
        "search_result": {}, "operation_evidence": {}, "failure_recovery": {}, "required": 7}}), encoding="utf-8")
    out = tmp / "out"
    proc = _run(["--root", root, "--query-file", bad, "--case", case, "--out", out])
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    return proc.returncode == 5 and (out / "index.json").is_file() and (out / "coverage.json").is_file() \
        and result["case_id"] == name and result["required"] == 7 \
        and result["operation_evidence"]["wrote_index"].endswith("index.json")


def scen_bom_corpus(tmp, name):
    corpus = tmp / "bom.json"
    corpus.write_text(json.dumps({"documents": [{"id": "a", "text": "缓冲液"}]}, ensure_ascii=False),
                      encoding="utf-8-sig")
    out = tmp / "bom-out"
    proc = _run(["--corpus", corpus, "--query", "缓冲液", "--out", out])
    return proc.returncode == 0 and json.loads((out / "result.json").read_text(encoding="utf-8"))["hits"]


SCENARIOS = [
    ("fullwidth_query", scen_fullwidth_query),
    ("accent_query", scen_accent_query),
    ("filter_only", scen_filter_only),
    ("docx_paragraph_locator", scen_docx_paragraph_locator),
    ("xlsx_shared_strings", scen_xlsx_shared_strings),
    ("alias_source_group", scen_alias_source_group),
    ("distinct_revisions", scen_distinct_revisions),
    ("cli_empty_exit3", scen_cli_empty_exit3),
    ("cli_bad_query_keeps_index", scen_cli_bad_query_keeps_index),
    ("bom_corpus", scen_bom_corpus),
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
            print(("PASS" if ok else "FAIL") + f"  {name:<34}" + why)
    passed = sum(row["pass"] for row in rows)
    report = {"schema_version": "file-search-v2-bench/v2", "scenarios": rows,
              "totals": {"passed": passed, "of": len(rows)}}
    (Path(__file__).resolve().parent / "report_search_v2.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n{passed}/{len(rows)} scenarios pass")
    return int(passed != len(rows))


if __name__ == "__main__":
    raise SystemExit(main())
