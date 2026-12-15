"""Synthetic integration: preserve a real SQLite primary-key constraint failure."""
import csv
import sqlite3
import sys


def main(path):
    with sqlite3.connect(":memory:") as db:
        db.execute("CREATE TABLE records (id TEXT PRIMARY KEY, value TEXT)")
        with open(path, encoding="utf-8-sig", newline="") as stream:
            rows = csv.reader(stream, strict=True)
            if next(rows, None) != ["id", "value"]:
                raise ValueError("expected id,value header")
            try:
                db.executemany("INSERT INTO records VALUES (?, ?)", rows)
            except sqlite3.IntegrityError:
                print("ROWITNESS_SQLITE_PRIMARY_KEY", file=sys.stderr)
                return 42
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
