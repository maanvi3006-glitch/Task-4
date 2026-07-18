"""
database.py
-----------
Loads the CSVs into a normalized SQLite schema and keeps an audit log of
every load, so any number downstream can be traced back to "which file,
which row, loaded when."
"""
import sqlite3
import pandas as pd
import os
from datetime import datetime, timezone

BASE_DIR = os.path.join(os.path.dirname(__file__), "..")
DATA_DIR = os.path.join(BASE_DIR, "data")
DB_PATH = os.path.join(BASE_DIR, "db", "placemux.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    role TEXT NOT NULL CHECK(role IN ('student','employer')),
    signup_date TEXT NOT NULL,
    country TEXT,
    verified INTEGER,
    profile_completed INTEGER
);

CREATE TABLE IF NOT EXISTS sessions (
    session_id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(user_id),
    date TEXT NOT NULL,
    duration_seconds REAL,
    pages_viewed INTEGER,
    bounce INTEGER
);

CREATE TABLE IF NOT EXISTS jobs (
    job_id INTEGER PRIMARY KEY,
    employer_id INTEGER NOT NULL REFERENCES users(user_id),
    category TEXT,
    posted_date TEXT NOT NULL,
    closed_date TEXT,
    status TEXT CHECK(status IN ('filled','expired','open'))
);

CREATE TABLE IF NOT EXISTS applications (
    application_id INTEGER PRIMARY KEY,
    job_id INTEGER NOT NULL REFERENCES jobs(job_id),
    user_id INTEGER NOT NULL REFERENCES users(user_id),
    applied_date TEXT NOT NULL,
    stage TEXT CHECK(stage IN ('applied','interview','offer','accepted','rejected')),
    stage_date TEXT
);

CREATE TABLE IF NOT EXISTS payments (
    payment_id INTEGER PRIMARY KEY,
    employer_id INTEGER NOT NULL REFERENCES users(user_id),
    application_id INTEGER REFERENCES applications(application_id),
    date TEXT NOT NULL,
    amount REAL,
    status TEXT CHECK(status IN ('success','failed'))
);

CREATE TABLE IF NOT EXISTS audit_log (
    audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
    loaded_at TEXT NOT NULL,
    source_file TEXT NOT NULL,
    row_count INTEGER NOT NULL,
    checksum TEXT
);
"""

CSV_TABLE_MAP = {
    "users.csv": "users",
    "sessions.csv": "sessions",
    "jobs.csv": "jobs",
    "applications.csv": "applications",
    "payments.csv": "payments",
}


def get_connection():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    return sqlite3.connect(DB_PATH)


def init_schema(conn):
    conn.executescript(SCHEMA)
    conn.commit()


def _checksum(df: pd.DataFrame) -> str:
    import hashlib
    return hashlib.sha256(pd.util.hash_pandas_object(df, index=True).values.tobytes()).hexdigest()[:16]


def load_all_csvs(conn, data_dir=DATA_DIR, verbose=True):
    """Loads every known CSV into its table, replacing existing contents,
    and writes an audit_log row per file so loads are traceable."""
    for filename, table in CSV_TABLE_MAP.items():
        path = os.path.join(data_dir, filename)
        if not os.path.exists(path):
            if verbose:
                print(f"[skip] {filename} not found at {path}")
            continue
        df = pd.read_csv(path)
        # normalize booleans stored as True/False strings
        for col in ("verified", "profile_completed", "bounce"):
            if col in df.columns:
                df[col] = df[col].astype(str).map({"True": 1, "False": 0, "1": 1, "0": 0}).fillna(df[col])
        df.to_sql(table, conn, if_exists="replace", index=False)
        conn.execute(
            "INSERT INTO audit_log (loaded_at, source_file, row_count, checksum) VALUES (?, ?, ?, ?)",
            (datetime.now(timezone.utc).isoformat(), filename, len(df), _checksum(df)),
        )
        conn.commit()
        if verbose:
            print(f"[loaded] {filename} -> {table} ({len(df)} rows)")


def build_database(data_dir=DATA_DIR, db_path=DB_PATH, verbose=True):
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    conn = sqlite3.connect(db_path)
    init_schema(conn)
    load_all_csvs(conn, data_dir=data_dir, verbose=verbose)
    return conn


def trace(conn, table: str, row_id_col: str, row_id) -> dict:
    """Given a table and a primary key value, returns the exact raw row plus
    which CSV load produced it — the mechanism behind every 'trace this
    number back to source' requirement in the brief."""
    cur = conn.execute(f"SELECT * FROM {table} WHERE {row_id_col} = ?", (row_id,))
    cols = [d[0] for d in cur.description]
    row = cur.fetchone()
    if row is None:
        return {"error": f"no row {row_id} in {table}"}
    result = dict(zip(cols, row))
    audit = conn.execute(
        "SELECT loaded_at, source_file, row_count, checksum FROM audit_log "
        "WHERE source_file LIKE ? ORDER BY audit_id DESC LIMIT 1",
        (f"{table}%",),
    ).fetchone()
    result["_source"] = {
        "loaded_at": audit[0], "source_file": audit[1],
        "row_count_at_load": audit[2], "checksum": audit[3],
    } if audit else None
    return result


if __name__ == "__main__":
    conn = build_database()
    print("\nAudit log:")
    for row in conn.execute("SELECT * FROM audit_log"):
        print(" ", row)
    conn.close()
