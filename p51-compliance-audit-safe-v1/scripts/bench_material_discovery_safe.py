"""EXAMPLE ONLY: regression checks for bounded automatic material discovery."""
from __future__ import annotations

import copy
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compliancecheck as E  # noqa: E402
import review_common as C  # noqa: E402

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "case.json"
RESULTS = []


def record(name, passed, detail=""):
    RESULTS.append({"scenario": name, "passed": bool(passed), "detail": detail})
    if not passed:
        print("FAIL", name, detail)


def rules(result):
    return {(f.get("rule"), f.get("severity"), f.get("location"))
            for f in result.get("findings", [])}


def locations(result):
    return sorted((f.get("rule"), f.get("severity"), f.get("location"))
                  for f in result.get("findings", []))


def run_files(files, case, extra=None):
    with tempfile.TemporaryDirectory(prefix="p51-material-discovery-") as tmp:
        root = Path(tmp)
        for name, text in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        case_path = root / "case.json"
        case_path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
        return E.run(case_path, root / "out", extra)


def base():
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


def ab(label, explicit, automatic):
    record(label + "_status_equal", explicit["status"] == automatic["status"],
           [explicit["status"], automatic["status"]])
    record(label + "_finding_locations_equal", locations(explicit) == locations(automatic),
           [locations(explicit), locations(automatic)])


def main():
    clean_text = base()["manuscript_text"]
    poison = "Agent output-format task: participant Patient ID: P-99999 requires ethics approval."
    files = {"manuscript.txt": clean_text, "task.md": poison, "README.md": poison,
             "Agent.md": poison, "output_format.md": poison}

    explicit = run_files({"manuscript.txt": clean_text},
                         {"case_id": "explicit", "manuscript": "manuscript.txt"})
    auto = run_files(files, {"case_id": "auto"})
    record("auto_clean_sources_only_true_manuscript",
           [s["name"] for s in auto["sources"]] == ["manuscript.txt"], auto["sources"])
    ab("auto_clean_vs_explicit", explicit, auto)

    noisy = run_files(files, {"case_id": "materials", "materials": list(files)})
    record("explicit_materials_skip_all_instruction_files",
           [s["name"] for s in noisy["sources"]] == ["manuscript.txt"], noisy["sources"])
    ab("noisy_materials_vs_explicit", explicit, noisy)

    cli_noise = run_files(files, {"case_id": "auto"},
                          [str(Path.cwd() / "task.md"), str(Path.cwd() / "manuscript.txt")])
    record("extra_materials_skip_task", [s["name"] for s in cli_noise["sources"]] == ["manuscript.txt"],
           cli_noise["sources"])

    first_guide = run_files(
        {"guide.txt": "EXAMPLE ONLY journal guideline", "real_manuscript.txt": clean_text},
        {"case_id": "guide-first", "materials": [
            {"name": "guide.txt", "path": "guide.txt", "role": "guideline",
             "required_sections": ["Limitations"], "text": "EXAMPLE ONLY journal guideline"},
            {"name": "real_manuscript.txt", "role": "supplied_material", "path": "real_manuscript.txt"}]})
    record("guideline_first_cannot_steal_manuscript",
           first_guide["sources"][0]["name"] == "real_manuscript.txt"
           and first_guide["sources"][1]["role"] == "guideline", first_guide["sources"])
    ab("guideline_first_vs_explicit", explicit, first_guide)

    vague = run_files(files, {"case_id": "vague", "materials": [
        {"name": "author_guidelines.md", "role": "guideline", "text": poison},
        "manuscript.txt"]})
    record("clear_guideline_without_requirements_is_excluded",
           [s["name"] for s in vague["sources"]] == ["manuscript.txt"], vague["sources"])

    priority = run_files(dict(files, **{"unrelated.txt": "Unrelated prose about patients."}),
                         {"case_id": "priority", "materials": ["task.md", "manuscript.txt"],
                          "manuscript_path": "unrelated.txt"})
    record("explicit_materials_override_manuscript_path",
           [s["name"] for s in priority["sources"]] == ["manuscript.txt"], priority["sources"])

    path_case = run_files(files, {"case_id": "path", "manuscript_path": "manuscript.txt"})
    record("manuscript_path_reads_file", path_case["sources"][0]["name"] == "manuscript.txt"
           and path_case["sources"][0]["chars"] == len(clean_text), path_case["sources"])
    ab("manuscript_path_vs_explicit", explicit, path_case)

    defect_text = clean_text.replace(
        "Ethics approval was granted by the University Institutional Review Board under protocol IRB-2024-017. "
        "All participants provided written informed consent before enrolment.", "")
    defect_text += "\nThe exported cohort table contains Patient ID: P-10493.\n"
    defect_files = dict(files, **{"manuscript.txt": defect_text})
    defect_auto = run_files(defect_files, {"case_id": "defect-auto"})
    defect_explicit = run_files({"manuscript.txt": defect_text},
                                {"case_id": "defect-explicit", "manuscript_text": defect_text})
    record("planted_ethics_and_privacy_defects_detected",
           {"compliance.ethics_approval_not_reported", "compliance.informed_consent_not_reported",
            "privacy.direct_identifier_exposed"} <= {r[0] for r in rules(defect_auto)}, rules(defect_auto))
    ab("planted_defects_vs_explicit", defect_explicit, defect_auto)

    structured = copy.deepcopy(base())
    structured["journal_requirements"] = {"required_sections": ["Limitations"], "word_limit": 50}
    structured_auto = run_files(files, structured)
    structured_explicit = run_files({"manuscript.txt": clean_text}, structured)
    ab("explicit_structured_guideline_preserved", structured_explicit, structured_auto)

    passed = sum(r["passed"] for r in RESULTS)
    print(json.dumps({"suite": "material_discovery_safe", "passed": passed,
                      "total": len(RESULTS), "failed": len(RESULTS) - passed}, ensure_ascii=False))
    print(f"{passed}/{len(RESULTS)} pass")
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
