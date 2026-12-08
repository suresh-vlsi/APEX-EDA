"""SQLite persistence with explicit transactions and stable project identity."""
import os
import sqlite3
from pathlib import Path

DATA_DIR = Path(
    os.environ.get(
        "APEX_DATA_DIR",
        Path.home() / ".apex-eda"
    )
).expanduser()

DB = Path(
    os.environ.get("APEX_DB", DATA_DIR / "apex.db")
).expanduser()


def conn():
    DB.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB, timeout=30)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    c.execute("PRAGMA journal_mode=WAL")
    c.executescript("""
    CREATE TABLE IF NOT EXISTS projects(
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL UNIQUE,
        path TEXT NOT NULL UNIQUE
    );
    CREATE TABLE IF NOT EXISTS runs(
        id INTEGER PRIMARY KEY,
        project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
        stage TEXT NOT NULL,
        status TEXT NOT NULL,
        started REAL NOT NULL,
        duration REAL NOT NULL,
        run_dir TEXT NOT NULL UNIQUE
    );
    CREATE INDEX IF NOT EXISTS idx_runs_project_started
        ON runs(project_id, started DESC);
    """)
    return c
