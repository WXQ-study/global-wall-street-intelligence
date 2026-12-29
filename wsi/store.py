"""SQLite persistence."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source_id TEXT NOT NULL,
  institution TEXT,
  institution_zh TEXT,
  url TEXT NOT NULL UNIQUE,
  title TEXT,
  published_at TEXT,
  fetched_at TEXT NOT NULL,
  language TEXT,
  content_text TEXT,
  content_hash TEXT,
  status TEXT NOT NULL DEFAULT 'fetched',
  error TEXT,
  meta_json TEXT
);
CREATE INDEX IF NOT EXISTS idx_items_status ON items(status);
CREATE INDEX IF NOT EXISTS idx_items_published ON items(published_at);

CREATE TABLE IF NOT EXISTS analyses (
  item_id INTEGER PRIMARY KEY REFERENCES items(id),
  analyzed_at TEXT NOT NULL,
  model TEXT,
  payload_json TEXT NOT NULL,
  importance INTEGER,
  category TEXT,
  stance TEXT
);

CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT,
  started_at TEXT,
  finished_at TEXT,
  stats_json TEXT
);

CREATE TABLE IF NOT EXISTS briefings (
  date TEXT PRIMARY KEY,
  path_md TEXT,
  path_html TEXT,
  created_at TEXT,
  item_count INTEGER
);
"""


def connect(path: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path), timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
    except Exception:  # noqa: BLE001
        pass
    return conn


def init_db(path: str | Path) -> sqlite3.Connection:
    conn = connect(path)
    conn.executescript(SCHEMA)
    conn.commit()
    return conn


def item_id_by_url(conn: sqlite3.Connection, url: str) -> int | None:
    row = conn.execute("SELECT id FROM items WHERE url=?", (url,)).fetchone()
    return int(row["id"]) if row else None


def insert_item(conn: sqlite3.Connection, **fields: Any) -> int:
    data = {
        "source_id": fields.get("source_id", ""),
        "institution": fields.get("institution"),
        "institution_zh": fields.get("institution_zh"),
        "url": fields["url"],
        "title": fields.get("title"),
        "published_at": fields.get("published_at"),
        "fetched_at": fields.get("fetched_at"),
        "language": fields.get("language", "en"),
        "content_text": fields.get("content_text"),
        "content_hash": fields.get("content_hash"),
        "status": fields.get("status", "fetched"),
        "error": fields.get("error"),
        "meta_json": fields.get("meta_json"),
    }
    cur = conn.execute(
        """INSERT OR IGNORE INTO items
        (source_id, institution, institution_zh, url, title, published_at, fetched_at,
         language, content_text, content_hash, status, error, meta_json)
        VALUES (:source_id, :institution, :institution_zh, :url, :title, :published_at,
                :fetched_at, :language, :content_text, :content_hash, :status, :error, :meta_json)""",
        data,
    )
    conn.commit()
    if cur.rowcount > 0 and cur.lastrowid:
        return int(cur.lastrowid)
    existing = item_id_by_url(conn, data["url"])
    return int(existing) if existing else 0


def pending_items(conn: sqlite3.Connection, limit: int = 20) -> list[sqlite3.Row]:
    return conn.execute(
        """SELECT i.* FROM items i
        LEFT JOIN analyses a ON a.item_id = i.id
        WHERE i.status = 'fetched' AND a.item_id IS NULL
        ORDER BY COALESCE(i.published_at, '') DESC, i.id DESC
        LIMIT ?""",
        (limit,),
    ).fetchall()


def save_analysis(
    conn: sqlite3.Connection,
    item_id: int,
    payload: dict[str, Any],
    model: str,
    analyzed_at: str,
) -> None:
    conn.execute(
        """INSERT OR REPLACE INTO analyses
        (item_id, analyzed_at, model, payload_json, importance, category, stance)
        VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (
            item_id,
            analyzed_at,
            model,
            json.dumps(payload, ensure_ascii=False),
            int(payload.get("importance") or 3),
            payload.get("category") or "其他",
            payload.get("stance") or "观察",
        ),
    )
    conn.execute("UPDATE items SET status='analyzed', error=NULL WHERE id=?", (item_id,))
    conn.commit()


def set_item_error(conn: sqlite3.Connection, item_id: int, error: str) -> None:
    conn.execute("UPDATE items SET error=? WHERE id=?", (error[:500], item_id))
    conn.commit()


def set_status(conn: sqlite3.Connection, item_id: int, status: str, error: str | None = None) -> None:
    conn.execute("UPDATE items SET status=?, error=? WHERE id=?", (status, error, item_id))
    conn.commit()


def all_analyzed_items(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(
        """SELECT i.*, a.payload_json, a.importance, a.category, a.stance,
                  a.analyzed_at, a.model
        FROM items i JOIN analyses a ON a.item_id = i.id"""
    ).fetchall()


def record_run(
    conn: sqlite3.Connection,
    kind: str,
    started_at: str,
    finished_at: str,
    stats: dict[str, Any],
) -> None:
    conn.execute(
        "INSERT INTO runs (kind, started_at, finished_at, stats_json) VALUES (?, ?, ?, ?)",
        (kind, started_at, finished_at, json.dumps(stats, ensure_ascii=False)),
    )
    conn.commit()


def record_briefing(
    conn: sqlite3.Connection,
    date: str,
    path_md: str,
    path_html: str,
    created_at: str,
    item_count: int,
) -> None:
    conn.execute(
        """INSERT OR REPLACE INTO briefings (date, path_md, path_html, created_at, item_count)
        VALUES (?, ?, ?, ?, ?)""",
        (date, path_md, path_html, created_at, item_count),
    )
    conn.commit()


def counts(conn: sqlite3.Connection) -> dict[str, Any]:
    out: dict[str, Any] = {}
    out["items_by_status"] = {
        r["status"]: r["c"] for r in conn.execute("SELECT status, COUNT(*) AS c FROM items GROUP BY status")
    }
    out["analyzed"] = conn.execute("SELECT COUNT(*) AS c FROM analyses").fetchone()["c"]
    out["sources"] = {
        r["source_id"]: r["c"]
        for r in conn.execute("SELECT source_id, COUNT(*) AS c FROM items GROUP BY source_id")
    }
    out["briefings"] = [
        dict(r)
        for r in conn.execute("SELECT date, item_count, created_at FROM briefings ORDER BY date DESC LIMIT 7")
    ]
    row = conn.execute("SELECT COUNT(*) AS c FROM items").fetchone()
    out["total_items"] = row["c"] if row else 0
    return out


def recent_items(conn: sqlite3.Connection, limit: int = 20) -> list[sqlite3.Row]:
    return conn.execute(
        """SELECT i.id, i.source_id, i.title, i.published_at, i.status,
                  a.importance, a.category
        FROM items i LEFT JOIN analyses a ON a.item_id=i.id
        ORDER BY i.id DESC LIMIT ?""",
        (limit,),
    ).fetchall()
