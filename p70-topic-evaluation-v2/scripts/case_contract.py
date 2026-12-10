"""Authoritative Harbor case identity and output_contract completion for topicrun."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def load_case(path: str | Path | None) -> tuple[dict, str | None]:
    if path is None:
        return {}, None
    try:
        case = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return {}, f"case.json unavailable or invalid: {exc}"
    if not isinstance(case, dict):
        return {}, "case.json is not an object; identity and contract are undetermined"
    return case, None


def field_names(contract: Any) -> tuple[list[str], list[str]]:
    warnings: list[str] = []
    if contract is None:
        return [], warnings
    if isinstance(contract, dict):
        return [str(key) for key in contract], warnings
    if isinstance(contract, str):
        return [contract], warnings
    if isinstance(contract, list):
        names = []
        for pos, entry in enumerate(contract):
            if isinstance(entry, str):
                names.append(entry)
            elif isinstance(entry, dict):
                name = entry.get("field", entry.get("name", entry.get("key")))
                if name is None:
                    warnings.append(f"output_contract entry {pos} has no field/name/key")
                else:
                    names.append(str(name))
            else:
                warnings.append(f"output_contract entry {pos} has unsupported type {type(entry).__name__}")
        return list(dict.fromkeys(names)), warnings
    warnings.append(f"output_contract has unsupported type {type(contract).__name__}")
    return [], warnings


def complete(result: dict, spec: dict, case: dict) -> dict:
    """Mirror every declared field and return an auditable completeness report."""
    values = dict(spec)
    values.update(case)  # original case metadata and values are authoritative
    if not case.get("case_id") and spec.get("case_id") is not None:
        values["case_id"] = spec["case_id"]
    result["case_id"] = values.get("case_id")
    contract = case.get("output_contract", spec.get("output_contract"))
    names, warnings = field_names(contract)
    result.setdefault("limits", []).extend(warnings)
    if contract is not None:
        result["output_contract"] = contract
    result["output_contract_fields"] = names
    field_report = []
    paths = {
        "research_product": result.get("research_product"),
        "topic_evaluation": result.get("research_product"),
        "decision": result.get("decision"),
        "recommendation": result.get("decision"),
        "comparison_matrix": result.get("comparison_matrix"),
        "evidence_matrix": result.get("evidence_matrix"),
        "evidence_matrix_file": result.get("evidence_matrix_file"),
        "novelty_assessment": result.get("novelty_assessment"),
        "innovation_assessment": result.get("novelty_assessment"),
        "feasibility_assessment": result.get("feasibility_assessment"),
        "search_protocol": result.get("search_protocol"),
        "uncertainties": result.get("uncertainties"),
        "uncertainty": result.get("uncertainties"),
        "limitations": result.get("uncertainties"),
        "research_gaps": result.get("research_gaps"),
        "change_records": result.get("change_records"),
        "artifacts": result.get("artifacts"),
        "deliverables": result.get("deliverables"),
    }
    bulky = {"works", "materials", "source_excerpt", "output_contract", "innovation_claims"}
    for name in names:
        if name in {"output_contract", "output_contract_fields", "contract_validation"}:
            field_report.append({"field": name, "present": name in result,
                                 "non_null": result.get(name) is not None, "provenance": "reserved"})
            continue
        if name in result:
            field_report.append({"field": name, "present": True,
                                 "non_null": result[name] is not None,
                                 "provenance": "engine"})
            continue
        value = paths.get(name)
        if value is not None:
            result[name] = value
            field_report.append({"field": name, "present": True,
                                 "non_null": True, "provenance": "engine_alias"})
        elif name in values and name not in bulky:
            result[name] = values[name]
            field_report.append({"field": name, "present": True,
                                 "non_null": result[name] is not None,
                                 "provenance": "original_case" if name in case else "spec_fallback"})
        else:
            result[name] = None
            result.setdefault("limits", []).append(
                f"output_contract field '{name}' remains null: not derivable from this run")
            field_report.append({"field": name, "present": True, "non_null": False,
                                 "provenance": "undetermined_null"})
    missing = [row["field"] for row in field_report if not row["present"]]
    null_fields = [row["field"] for row in field_report if not row["non_null"]]
    # A usable empty matrix is non-null; None is the only unresolved value.
    result["contract_validation"] = {
        "schema_version": "output-contract-check/v2",
        "valid": not missing and not null_fields and not warnings,
        "declared_fields": names,
        "missing_fields": missing,
        "null_fields": null_fields,
        "warning_count": len(warnings),
        "warnings": warnings,
        "field_report": field_report,
        "policy": "engine values outrank original case metadata; unknown fields are null and limited, never invented",
    }
    return result["contract_validation"]
