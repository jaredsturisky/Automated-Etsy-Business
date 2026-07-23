"""Storage layer — SQLite persistence and cross-run dedupe.

Table ``candidates`` is keyed (uniquely) by ``phrase`` so re-running the
pipeline never creates duplicates. ``phrase_angles`` is stored as a JSON string.
"""

from __future__ import annotations

import datetime as _dt
import json
import logging
import sqlite3

logger = logging.getLogger(__name__)

DB_PATH = "niches.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS candidates (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    source       TEXT,
    phrase       TEXT UNIQUE,
    score        INTEGER,
    why_now      TEXT,
    product_fit  TEXT,
    phrase_angles TEXT,            -- JSON array string
    legal_status INTEGER,          -- 1 = passed legal gate
    used         INTEGER DEFAULT 0,
    created_at   TEXT
);
"""


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute(_SCHEMA)
    return conn


def save_candidates(candidates: list[dict]) -> None:
    """Insert candidates, ignoring duplicates by phrase.

    Candidates reaching this function have already passed the legal gate, so they
    are stored with ``legal_status = 1``.
    """
    if not candidates:
        return

    now = _dt.datetime.now().isoformat(timespec="seconds")
    rows = [
        (
            c.get("source", ""),
            c.get("phrase", ""),
            int(c.get("score", 0) or 0),
            c.get("why_now", ""),
            c.get("product_fit", ""),
            json.dumps(c.get("phrase_angles", [])),
            1,  # legal_status: present here means it passed the gate
            now,
        )
        for c in candidates
    ]

    with _connect() as conn:
        conn.executemany(
            """
            INSERT OR IGNORE INTO candidates
                (source, phrase, score, why_now, product_fit, phrase_angles,
                 legal_status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
    logger.info("Saved %d candidate(s) to %s (duplicates ignored)", len(rows), DB_PATH)


def _row_to_dict(row: sqlite3.Row) -> dict:
    data = dict(row)
    try:
        data["phrase_angles"] = json.loads(data.get("phrase_angles") or "[]")
    except (json.JSONDecodeError, TypeError):
        data["phrase_angles"] = []
    data["legal_status"] = bool(data.get("legal_status"))
    data["used"] = bool(data.get("used"))
    return data


def get_all_candidates() -> list[dict]:
    """Return all stored candidates, highest score first."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM candidates ORDER BY score DESC, created_at DESC"
        ).fetchall()
    return [_row_to_dict(r) for r in rows]


def mark_used(phrase: str) -> None:
    """Mark a candidate as used (designed) so it isn't re-proposed."""
    with _connect() as conn:
        cur = conn.execute(
            "UPDATE candidates SET used = 1 WHERE phrase = ?", (phrase,)
        )
    if cur.rowcount:
        logger.info("Marked used: '%s'", phrase)
    else:
        logger.info("mark_used: no candidate found for '%s'", phrase)
