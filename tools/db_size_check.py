"""Print NetWatch table row counts and the SQLite database size."""
import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import store  # noqa: E402


TABLES = ("flows", "hosts", "alerts", "dns_queries", "usage_hourly", "meta")


def main():
    """Report row counts without initializing or modifying the database."""
    database_path = store.DB_PATH
    print(f"Database: {database_path}")
    if not os.path.isfile(database_path):
        print("Database file not found; row counts and size are unavailable.")
        return

    database_uri = Path(database_path).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(database_uri, uri=True)) as con:
        existing = {
            row[0]
            for row in con.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        for table in TABLES:
            if table not in existing:
                print(f"{table}: n/a (table not initialized)")
                continue
            count = con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            print(f"{table}: {count:,}")

    print(f"Database size: {store.db_size_bytes():,} bytes")


if __name__ == "__main__":
    main()
