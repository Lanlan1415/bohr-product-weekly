"""Create synthetic multi-step research inputs and a runnable plan (EXAMPLE ONLY)."""
from __future__ import annotations

import argparse
import csv
import json
import sqlite3
from pathlib import Path


def write_json(path: Path, value) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    root = Path(args.out).resolve()
    root.mkdir(parents=True, exist_ok=True)
    database = root / "experiment.sqlite"
    if database.exists():
        database.unlink()
    connection = sqlite3.connect(database)
    connection.executescript("""
        CREATE TABLE experiments (
            experiment_id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            arm TEXT NOT NULL
        );
        CREATE TABLE measurements (
            measurement_id INTEGER PRIMARY KEY,
            experiment_id INTEGER NOT NULL REFERENCES experiments(experiment_id),
            day INTEGER NOT NULL,
            response REAL NOT NULL,
            quality_flag TEXT NOT NULL,
            note TEXT
        );
        INSERT INTO experiments VALUES
            (1, 'E01', 'Control'), (2, 'E02', 'Treated'),
            (3, 'E03', 'Control'), (4, 'E04', 'Treated');
        INSERT INTO measurements VALUES
            (1, 1, 0, 1.5, 'valid', 'A'),
            (2, 1, 1, 2.5, 'valid', NULL),
            (3, 2, 0, 3.0, 'valid', 'B'),
            (4, 2, 1, 4.0, 'valid', 'B'),
            (5, 3, 0, 2.0, 'valid', 'C'),
            (6, 3, 1, 2.0, 'excluded', 'C'),
            (7, 4, 0, 3.5, 'valid', 'D'),
            (8, 4, 1, 5.0, 'valid', 'D');
    """)
    connection.close()
    write_json(root / "dictionary.json", {
        "experiments.experiment_id": {"description": "experiment identifier", "semantic": "identifier"},
        "experiments.arm": {"description": "experimental arm", "semantic": "categorical"},
        "measurements.day": {"description": "day relative to baseline", "semantic": "temporal", "unit": "day"},
        "measurements.response": {"description": "bounded synthetic response", "semantic": "numeric", "unit": "AU"},
        "measurements.quality_flag": {"description": "inclusion decision", "semantic": "categorical"}
    })
    plan = {
        "plan_id": "example-dose-response-v2",
        "objective": "Discover the real snapshot, profile valid observations, compare arms, inspect day trends, independently recompute, and deliver bounded findings.",
        "stop_conditions": ["Stop after the frozen steps complete", "Do not promote unverified or truncated aggregates to scientific conclusions"],
        "steps": [
            {"id": "S01", "question": "What tables, columns and relationships actually exist?", "kind": "profile",
             "sql": "SELECT 'experiments' AS table_name, COUNT(*) AS row_count FROM experiments UNION ALL SELECT 'measurements', COUNT(*) FROM measurements",
             "checks": {"row_count": 2, "column_names": ["table_name", "row_count"], "not_null": ["table_name", "row_count"]}},
            {"id": "S02", "question": "What is the valid observation count by experimental arm?", "kind": "group_summary", "depends_on": ["S01"],
             "sql": "SELECT e.arm AS arm, COUNT(*) AS n FROM experiments e JOIN measurements m ON m.experiment_id=e.experiment_id WHERE m.quality_flag='valid' GROUP BY e.arm ORDER BY e.arm",
             "group_by": ["arm"], "metrics": ["n"], "evidence_columns": ["arm", "response"],
             "evidence_rows": [{"arm": "Control", "response": 1.5}, {"arm": "Control", "response": 2.5}, {"arm": "Control", "response": 2.0},
                               {"arm": "Treated", "response": 3.0}, {"arm": "Treated", "response": 4.0}, {"arm": "Treated", "response": 3.5}, {"arm": "Treated", "response": 5.0}],
             "checks": {"row_count": 2, "unique_grain": ["arm"], "value_counts": {"arm": {"Control": 1, "Treated": 1}}}},
            {"id": "S03", "question": "How does mean response differ by arm and day?", "kind": "group_summary", "depends_on": ["S02"],
             "sql": "SELECT e.arm AS arm, m.day AS day, COUNT(*) AS n, AVG(m.response) AS mean FROM experiments e JOIN measurements m ON m.experiment_id=e.experiment_id WHERE m.quality_flag='valid' GROUP BY e.arm,m.day ORDER BY e.arm,m.day",
             "group_by": ["arm", "day"], "metrics": ["n", "mean"], "evidence_columns": ["arm", "day", "response"],
             "evidence_rows": [
                 {"arm": "Control", "day": 0, "response": 1.5}, {"arm": "Control", "day": 1, "response": 2.5}, {"arm": "Control", "day": 0, "response": 2.0},
                 {"arm": "Treated", "day": 0, "response": 3.0}, {"arm": "Treated", "day": 1, "response": 4.0}, {"arm": "Treated", "day": 0, "response": 3.5}, {"arm": "Treated", "day": 1, "response": 5.0}],
             "checks": {"row_count": 4, "column_names": ["arm", "day", "n", "mean"], "unique_grain": ["arm", "day"],
                        "not_null": ["arm", "day", "n", "mean"], "numeric_ranges": {"day": {"min": 0}, "n": {"min": 1}, "mean": {"min": 0, "max": 6}}}},
            {"id": "S04", "question": "Is day associated with response in valid observations?", "kind": "relationship", "depends_on": ["S03"],
             "sql": "SELECT (SELECT AVG(CASE WHEN day=1 THEN response END)-AVG(CASE WHEN day=0 THEN response END) FROM measurements WHERE quality_flag='valid') AS mean_delta, (SELECT AVG(response) FROM measurements WHERE quality_flag='valid' AND day=1)*1.0/(SELECT AVG(response) FROM measurements WHERE quality_flag='valid' AND day=0) AS ratio",
             "pair": ["day", "response"], "evidence_pair": ["day", "response"],
             "evidence_expectations": [{"row": 0, "field": "mean_delta", "value": 4.0 / 3.0}, {"row": 0, "field": "ratio", "value": 23.0 / 15.0}],
             "evidence_rows": [
                 {"day": 0, "response": 1.5}, {"day": 1, "response": 2.5}, {"day": 0, "response": 2.0},
                 {"day": 0, "response": 3.0}, {"day": 1, "response": 4.0}, {"day": 0, "response": 3.5}, {"day": 1, "response": 5.0}],
             "checks": {"row_count": 1, "not_null": ["mean_delta", "ratio"], "numeric_ranges": {"mean_delta": {"min": 0, "max": 5}, "ratio": {"min": 1, "max": 3}}}}
        ]
    }
    write_json(root / "plan.json", plan)
    write_json(root / "case.json", {
        "case_id": "example-multistep-001",
        "output_contract": ["status", "case_id", "input_discovery", "analysis_plan", "evidence_matrix", "synthesis", "limits", "example_note"],
        "example_note": "Synthetic demonstration only; not an official case answer.",
        "db_path": "experiment.sqlite", "data_dictionary": json.loads((root / "dictionary.json").read_text(encoding="utf-8")),
        "analysis_plan": plan, "max_rows": 1000, "timeout_seconds": 10
    })
    print(root)


if __name__ == "__main__":
    main()
