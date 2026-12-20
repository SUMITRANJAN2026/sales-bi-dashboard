"""Upload history in SQLite. Stores summaries and column mappings only, never the uploaded rows."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

import pandas as pd

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "history.db"


def _connect(path: Path | None = None) -> sqlite3.Connection:
    path = path or DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=5)
    con.execute("""CREATE TABLE IF NOT EXISTS uploads (
        id INTEGER PRIMARY KEY, uploaded_at TEXT, filename TEXT, sheet TEXT, file_hash TEXT,
        rows INTEGER, columns INTEGER, kpis TEXT)""")
    con.execute("CREATE TABLE IF NOT EXISTS mappings (signature TEXT PRIMARY KEY, overrides TEXT, saved_at TEXT)")
    return con


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def signature(columns) -> str:
    """Files with the same headers share one saved mapping."""
    return hashlib.sha256("\x1f".join(sorted(map(str, columns))).encode()).hexdigest()[:24]


def record(filename: str, sheet: str | None, file_hash: str, shape: tuple[int, int], kpis: dict[str, str]) -> None:
    with closing(_connect()) as con, con:
        con.execute("INSERT INTO uploads (uploaded_at, filename, sheet, file_hash, rows, columns, kpis) "
                    "VALUES (?,?,?,?,?,?,?)",
                    (_now(), filename, sheet or "", file_hash, *shape, json.dumps(kpis, ensure_ascii=False)))


def recent(limit: int = 50) -> pd.DataFrame:
    with closing(_connect()) as con:
        rows = con.execute("SELECT uploaded_at, filename, sheet, rows, columns, kpis FROM uploads "
                           "ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return pd.DataFrame([{"Uploaded": r[0], "File": r[1], "Sheet": r[2], "Rows": r[3], "Columns": r[4],
                          **json.loads(r[5])} for r in rows])


def save_mapping(columns, overrides: dict[str, str | None]) -> None:
    with closing(_connect()) as con, con:
        if overrides:
            con.execute("INSERT OR REPLACE INTO mappings VALUES (?,?,?)",
                        (signature(columns), json.dumps(overrides), _now()))
        else:
            con.execute("DELETE FROM mappings WHERE signature = ?", (signature(columns),))


def load_mapping(columns) -> dict[str, str | None]:
    with closing(_connect()) as con:
        row = con.execute("SELECT overrides FROM mappings WHERE signature = ?", (signature(columns),)).fetchone()
    return json.loads(row[0]) if row else {}


def clear() -> None:
    with closing(_connect()) as con, con:
        con.execute("DELETE FROM uploads")
        con.execute("DELETE FROM mappings")
