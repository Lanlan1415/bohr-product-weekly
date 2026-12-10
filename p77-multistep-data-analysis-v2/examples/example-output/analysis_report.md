# 多步骤科研数据分析报告（示例）

- 案例：`example-multistep-001`
- 状态：**clean**
- 计划：example-dose-response-v2；4 步

## 真实输入发现
```json
{
  "source_path": "C:\\Users\\lanlan\\.zcode\\workspace\\1af5c7ed-669c-418e-b4a0-ea894ffa677f\\p3work\\stage\\p77-multistep-data-analysis-v2\\examples\\runtime-input\\experiment.sqlite",
  "source_format": "sqlite",
  "sha256": "67a88ed4d61258470358dccaa0e9c0ee25486da5a6d41595ddc59f869b130e5d",
  "size_bytes": 12288,
  "tables": [
    "experiments",
    "measurements"
  ],
  "schema": {
    "path": "C:\\Users\\lanlan\\.zcode\\workspace\\1af5c7ed-669c-418e-b4a0-ea894ffa677f\\p3work\\stage\\p77-multistep-data-analysis-v2\\examples\\runtime-input\\experiment.sqlite",
    "sha256": "67a88ed4d61258470358dccaa0e9c0ee25486da5a6d41595ddc59f869b130e5d",
    "objects": {
      "experiments": {
        "type": "table",
        "sql": "CREATE TABLE experiments (\n            experiment_id INTEGER PRIMARY KEY,\n            name TEXT NOT NULL,\n            arm TEXT NOT NULL\n        )",
        "columns": [
          {
            "cid": 0,
            "name": "experiment_id",
            "type": "INTEGER",
            "notnull": 0,
            "dflt_value": null,
            "pk": 1
          },
          {
            "cid": 1,
            "name": "name",
            "type": "TEXT",
            "notnull": 1,
            "dflt_value": null,
            "pk": 0
          },
          {
            "cid": 2,
            "name": "arm",
            "type": "TEXT",
            "notnull": 1,
            "dflt_value": null,
            "pk": 0
          }
        ],
        "foreign_keys": [],
        "row_count": 4
      },
      "measurements": {
        "type": "table",
        "sql": "CREATE TABLE measurements (\n            measurement_id INTEGER PRIMARY KEY,\n            experiment_id INTEGER NOT NULL REFERENCES experiments(experiment_id),\n            day INTEGER NOT NULL,\n            response REAL NOT NULL,\n            quality_flag TEXT NOT NULL,\n            note TEXT\n        )",
        "columns": [
          {
            "cid": 0,
            "name": "measurement_id",
            "type": "INTEGER",
            "notnull": 0,
            "dflt_value": null,
            "pk": 1
          },
          {
            "cid": 1,
            "name": "experiment_id",
            "type": "INTEGER",
            "notnull": 1,
            "dflt_value": null,
            "pk": 0
          },
          {
            "cid": 2,
            "name": "day",
            "type": "INTEGER",
            "notnull": 1,
            "dflt_value": null,
            "pk": 0
          },
          {
            "cid": 3,
            "name": "response",
            "type": "REAL",
            "notnull": 1,
            "dflt_value": null,
            "pk": 0
          },
          {
            "cid": 4,
            "name": "quality_flag",
            "type": "TEXT",
            "notnull": 1,
            "dflt_value": null,
            "pk": 0
          },
          {
            "cid": 5,
            "name": "note",
            "type": "TEXT",
            "notnull": 0,
            "dflt_value": null,
            "pk": 0
          }
        ],
        "foreign_keys": [
          {
            "from": "experiment_id",
            "table": "experiments",
            "to": "experiment_id"
          }
        ],
        "row_count": 8
      }
    }
  },
  "dictionary_coverage": {
    "declared_columns": 5,
    "inferred_from": "actual sqlite_master/table_info"
  },
  "snapshot_artifact": "p3work\\stage\\p77-multistep-data-analysis-v2\\examples\\example-output\\database_snapshot.sqlite",
  "task_sha256": null,
  "case_sha256": "0ce6dc389d559b01e92bea370dd589ddc447a3172a5e26bb00282cae9433e733"
}
```

## 声明计划与分阶段执行
| 步骤 | 问题 | 依赖 | 状态 | 行数 | 独立复算 |
|---|---|---|---|---:|---|
| S01 | What tables, columns and relationships actually exist? | 无 | completed | 2 | not_requested |
| S02 | What is the valid observation count by experimental arm? | S01 | completed | 2 | passed |
| S03 | How does mean response differ by arm and day? | S02 | completed | 4 | passed |
| S04 | Is day associated with response in valid observations? | S03 | completed | 1 | passed |

## 汇总与限制
```json
{
  "deliverable_status": "clean",
  "usable": true,
  "completed_steps": [
    "S01",
    "S02",
    "S03",
    "S04"
  ],
  "skipped_or_failed_steps": [],
  "verified_steps": [
    "S02",
    "S03",
    "S04"
  ],
  "unverified_steps": [
    "S01"
  ],
  "high_severity_findings": [],
  "scientific_claims": "Only claims explicitly supported by completed, non-truncated steps and declared verification are usable.",
  "causal_claim": "Not inferred from observational queries or correlations."
}
```

本报告是合成示例，不是官方案例答案。相关性不等于因果；SQL 成功不证明科学解释成立。
