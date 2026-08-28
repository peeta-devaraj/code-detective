"""SQLite persistence, FR8. Section 19 default: stdlib sqlite3, WAL mode."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager

from detective.config import DETECTIVE_DB
from detective.models import ReviewRun

_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    payload_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    issue_index INTEGER NOT NULL,
    verdict TEXT NOT NULL,
    note TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
"""


@contextmanager
def _connect():
    conn = sqlite3.connect(DETECTIVE_DB)
    conn.execute("PRAGMA journal_mode=WAL")
    try:
        yield conn
    finally:
        conn.close()


def init_db() -> None:
    with _connect() as conn:
        conn.executescript(_SCHEMA)
        conn.commit()


def save_run(run: ReviewRun) -> None:
    with _connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO runs (run_id, created_at, payload_json) VALUES (?, ?, ?)",
            (run.run_id, run.created_at, run.model_dump_json()),
        )
        conn.commit()


def load_run(run_id: str) -> ReviewRun | None:
    with _connect() as conn:
        row = conn.execute("SELECT payload_json FROM runs WHERE run_id = ?", (run_id,)).fetchone()
    if row is None:
        return None
    return ReviewRun.model_validate_json(row[0])


def save_feedback(run_id: str, issue_index: int, verdict: str, note: str | None) -> None:
    with _connect() as conn:
        conn.execute(
            "INSERT INTO feedback (run_id, issue_index, verdict, note) VALUES (?, ?, ?, ?)",
            (run_id, issue_index, verdict, note),
        )
        conn.commit()


def feedback_metrics() -> dict:
    with _connect() as conn:
        total_runs = conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
        accepts = conn.execute("SELECT COUNT(*) FROM feedback WHERE verdict = 'accept'").fetchone()[0]
        rejects = conn.execute("SELECT COUNT(*) FROM feedback WHERE verdict = 'reject'").fetchone()[0]
    total_feedback = accepts + rejects
    acceptance_rate = accepts / total_feedback if total_feedback else None
    return {
        "run_count": total_runs,
        "accepts": accepts,
        "rejects": rejects,
        "acceptance_rate": acceptance_rate,
    }
