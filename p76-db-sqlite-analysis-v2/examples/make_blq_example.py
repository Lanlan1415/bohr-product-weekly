"""Create a tiny synthetic SQLite fixture for the BLQ source-scan example.

EXAMPLE ONLY: this is not an official challenge case or a real experiment.
"""
from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, help="output directory")
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    db = out / "blq_example.sqlite"
    if db.exists():
        db.unlink()
    connection = sqlite3.connect(db)
    connection.executescript("""
        CREATE TABLE experiments (id INTEGER PRIMARY KEY, name TEXT NOT NULL);
        CREATE TABLE measurements (
            id INTEGER PRIMARY KEY,
            experiment_id INTEGER NOT NULL,
            value,
            note TEXT,
            FOREIGN KEY (experiment_id) REFERENCES experiments(id)
        );
        INSERT INTO experiments VALUES (1, 'Control'), (2, 'Treated');
        INSERT INTO measurements VALUES
            (1, 1, 10.0, 'numeric'),
            (2, 1, 20.0, 'numeric'),
            (3, 2, 30.0, 'numeric'),
            (4, 2, 'BLQ', 'below quantification limit');
    """)
    connection.close()
    print(db)


if __name__ == "__main__":
    main()
