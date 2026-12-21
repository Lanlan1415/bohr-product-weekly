"""EXAMPLE ONLY regressions for the two deterministic opt-v1 gaps.

All fixtures are synthetic.  This file neither reads official/hidden cases nor
makes infringement/FTO conclusions.  Run: python -I -X utf8 scripts/smoke_opt_v1.py
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import search  # noqa: E402

SCENARIOS = []


def scenario(fn):
    SCENARIOS.append(fn)
    return fn


def patent(doc_id="p-opt-example", **overrides):
    fields = {
        "id": doc_id, "document_type": "patent", "number": "US20000001B2",
        "application_number": "US17/000001", "grant_number": "US20000001B2",
        "priority_number": "US62/000001", "family": "S-EXAMPLE",
        "inpadoc_family": "I-EXAMPLE", "priority_date": "2020-02-29",
        "filing_date": "2021-03-01", "publication_date": "2022-04-02",
        "status": "pending", "status_date": "2025-01-01", "cpc": "C09D5/08",
        "claim_version": "publication-v1", "claims_source": "synthetic page 7",
        "source": "synthetic source only", "source_type": "provided_snapshot",
        "source_version": "opt-example-v1", "query_date": "2025-01-01",
        "access": "green", "license": "synthetic reusable fixture",
    }
    fields.update(overrides)
    return fields


def run(docs, query):
    _, result = search.search({"corpus": docs, "query": query})
    return result


def rules(result):
    return {item["rule"] for item in result.get("findings", [])}


@scenario
def number_kind_collision_and_no_substitution(tmp):
    docs = [patent("a"), patent("b", application_number="US20/000002",
                                grant_number="US20000003B2",
                                priority_number="US63/000003")]
    app = run(docs, {"application_number": "US 17/000,001"})
    wrong_kind = run(docs, {"application_number": "US20000001B2"})
    app_fields = app["hits"][0]["metadata"]
    return (app["hits"][0]["doc_id"] == "a"
            and app_fields["application_number"] == "US17000001"
            and app_fields["publication_number"] == "US20000001B2"
            and wrong_kind["empty"])


@scenario
def dates_missing_and_independent(tmp):
    docs = [patent("valid", priority_date="2020-06"), patent("missing", priority_date=None)]
    result = run(docs, {"date_field": "priority_date", "date_from": "2020-01-01",
                        "date_to": "2020-12-31"})
    hit = result["hits"][0]
    return ([h["doc_id"] for h in result["hits"]] == ["valid"]
            and hit["dates"]["priority_date"][0]["precision"] == "month"
            and hit["dates"]["filing_date"][0]["normalized"] == "2021-03-01"
            and "patent.date_missing" in rules(result))


@scenario
def families_separate_and_query_battery_union(tmp):
    docs = [patent("us", family="S1", inpadoc_family="I1"),
            patent("ep", number="EP20000001A1", grant_number=None,
                   family="S1", inpadoc_family="I1"),
            patent("wo", number="WO2020000001A1", grant_number=None,
                   family="S2", inpadoc_family="I1")]
    simple = run(docs, {"family_of": "US20000001B2", "family_scope": "simple"})
    extended = run(docs, {"family_of": "US20000001B2", "family_scope": "inpadoc"})
    _, battery = search.search({"corpus": docs, "queries": [
        {"id": "number", "query": "US20000001B2"},
        {"id": "inpadoc", "query": {"family": "I1", "family_scope": "inpadoc"}},
        {"id": "empty", "query": {"claim_version": "absent-example"}}]})
    return ({h["doc_id"] for h in simple["hits"]} == {"us", "ep"}
            and {h["doc_id"] for h in extended["hits"]} == {"us", "ep", "wo"}
            and {h["doc_id"] for h in battery["hits"]} == {"us", "ep", "wo"}
            and battery["query_coverage"]["empty_queries"] == ["empty"]
            and battery["query_coverage"]["failed"] == 0)


@scenario
def claim_version_conflict_is_not_an_authoritative_version(tmp):
    docs = [patent("conflict", claim_version=["publication-v1", "granted-v2"])]
    plain = run(docs, {"number": "US20000001B2"})
    filtered = run(docs, {"claim_version": "publication-v1"})
    return (plain["status"] == "review" and "patent.claim_version_conflict" in rules(plain)
            and plain["hits"][0]["claim_version"] is None
            and plain["hits"][0]["claim_version_status"] == "conflict"
            and plain["claim_version_summary"]["versions"]["conflict"] == ["publication-v1", "granted-v2"]
            and filtered["hits"][0]["claim_version"] is None
            and "patent.claim_version_conflict" in rules(filtered))


@scenario
def single_and_missing_claim_versions_are_not_conflicts(tmp):
    single = run([patent("single")], {"claim_version": "publication-v1"})
    missing = run([patent("missing", claim_version=None)], {"claim_version": "publication-v1"})
    return (single["status"] == "clean" and single["hits"][0]["claim_version"] == "publication-v1"
            and "patent.claim_version_conflict" not in rules(single)
            and "patent.claim_version_missing" in rules(missing)
            and "patent.claim_version_conflict" not in rules(missing))


@scenario
def battery_field_evidence_union_survives_different_probes(tmp):
    docs = [patent("one", claim_version=["publication-v1", "granted-v2"])]
    _, result = search.search({"corpus": docs, "queries": [
        {"id": "version", "query": {"claim_version": "publication-v1"}},
        {"id": "number", "query": {"number": "US20000001B2"}}]})
    checks = result["hits"][0]["field_evidence"]
    by_field = {check["field"]: check for check in checks}
    return ({"claim_version", "publication_number"} <= set(by_field)
            and by_field["claim_version"]["verified"]
            and result["hits"][0]["claim_version_status"] == "conflict"
            and "patent.claim_version_conflict" in rules(result))


@scenario
def battery_order_does_not_change_conflict_or_evidence(tmp):
    docs = [patent("one", claim_version=["publication-v1", "granted-v2"])]
    probes = [{"id": "version", "query": {"claim_version": "publication-v1"}},
              {"id": "number", "query": {"number": "US20000001B2"}}]
    _, first = search.search({"corpus": docs, "queries": probes})
    _, second = search.search({"corpus": docs, "queries": list(reversed(probes))})
    def content(value):
        return json.dumps({"hits": value["hits"], "status": value["status"],
                           "rules": sorted(rules(value))}, sort_keys=True, ensure_ascii=False)
    return content(first) == content(second)


@scenario
def current_status_needs_status_token_official_type_and_date(tmp):
    absent = run([patent("absent", status=None, registry_verified=True,
                         source_type="uspto", query_date="2025-01-01")],
                 {"number": "US20000001B2", "require_current_status": True})
    undated = run([patent("undated", registry_verified=True,
                          source_type="uspto", query_date=None)],
                  {"number": "US20000001B2", "require_current_status": True})
    aggregator = run([patent("aggregator", registry_verified=True,
                             source_type="aggregator", query_date="2025-01-01")],
                     {"number": "US20000001B2", "require_current_status": True})
    official = run([patent("official", registry_verified=True,
                           source_type="uspto", query_date="2025-01-01")],
                   {"number": "US20000001B2", "require_current_status": True})
    return (all(r["hits"][0]["legal_status"]["current_status"] == "undetermined"
                for r in (absent, undated, aggregator))
            and all("patent.status_unverified" in rules(r) for r in (absent, undated, aggregator))
            and official["hits"][0]["legal_status"]["current_status"] == "pending"
            and official["status"] == "clean")


def main():
    reports = []
    with tempfile.TemporaryDirectory(prefix="patent-opt-example-") as raw:
        root = Path(raw)
        for index, fn in enumerate(SCENARIOS):
            tmp = root / fn.__name__
            tmp.mkdir()
            try:
                passed = bool(fn(tmp))
            except Exception as exc:
                passed, detail = False, type(exc).__name__ + ": " + str(exc)
            else:
                detail = ""
            reports.append({"scenario": fn.__name__, "pass": passed, "detail": detail})
            print(("PASS  " if passed else "FAIL  ") + fn.__name__ + ("  " + detail if detail else ""))
    passed = sum(item["pass"] for item in reports)
    report = {"schema_version": "patent-opt-smoke/v1",
              "fixture_notice": "EXAMPLE ONLY; synthetic fixtures, not official/hidden cases or legal opinions",
              "scenarios": reports, "totals": {"passed": passed, "of": len(reports)}}
    (Path(__file__).resolve().parent / "report_opt_v1.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{passed}/{len(reports)} EXAMPLE ONLY scenarios pass")
    return 0 if passed == len(reports) else 1


if __name__ == "__main__":
    raise SystemExit(main())
