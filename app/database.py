"""Tiny sqlite3 data layer — no ORM, so it's robust on any Python version.

Provides a dict-row connection, schema bootstrap, and small CRUD helpers.
All timestamps are stored as ISO-8601 strings in UTC.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from . import config


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _connect() -> sqlite3.Connection:
    Path(config.DATABASE_PATH).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(config.DATABASE_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS properties (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    address TEXT,
    city TEXT,
    state TEXT,
    zip TEXT,
    price INTEGER,
    bedrooms INTEGER,
    bathrooms REAL,
    sqft INTEGER,
    property_type TEXT,          -- house / condo / townhouse / land
    status TEXT DEFAULT 'draft', -- draft / active / pending / sold / withdrawn
    description TEXT,
    seller_id INTEGER,
    mls_id TEXT,
    listed_on TEXT,              -- comma list of portals synced to
    image_url TEXT,
    created_at TEXT,
    updated_at TEXT,
    FOREIGN KEY (seller_id) REFERENCES sellers(id)
);

CREATE TABLE IF NOT EXISTS property_images (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    property_id INTEGER,
    url TEXT,                    -- /uploads/<file> or external URL
    caption TEXT,
    sort_order INTEGER DEFAULT 0,
    created_at TEXT,
    FOREIGN KEY (property_id) REFERENCES properties(id)
);

CREATE TABLE IF NOT EXISTS sellers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT,
    phone TEXT,
    notes TEXT,
    status TEXT DEFAULT 'prospect', -- prospect / signed / active / closed
    created_at TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS customers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT,
    phone TEXT,
    customer_type TEXT DEFAULT 'buyer', -- buyer / renter
    status TEXT DEFAULT 'new',          -- new / contacted / nurturing / touring / offer / closed / lost
    -- interest preferences
    min_price INTEGER,
    max_price INTEGER,
    min_bedrooms INTEGER,
    preferred_city TEXT,
    preferred_type TEXT,
    interests TEXT,                     -- free text
    source TEXT,                        -- open_house / referral / portal / manual
    opt_in_email INTEGER DEFAULT 1,
    opt_in_whatsapp INTEGER DEFAULT 0,
    opt_in_voice INTEGER DEFAULT 0,
    last_contacted_at TEXT,
    created_at TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS interactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    channel TEXT NOT NULL,        -- email / whatsapp / voice
    direction TEXT DEFAULT 'outbound', -- outbound / inbound
    customer_id INTEGER,
    seller_id INTEGER,
    property_id INTEGER,
    subject TEXT,
    body TEXT,                    -- transcript / message body
    summary TEXT,                 -- AI summary for long convos
    status TEXT DEFAULT 'sent',   -- queued / sent / delivered / failed / received
    mode TEXT DEFAULT 'mock',     -- mock / real
    created_at TEXT,
    FOREIGN KEY (customer_id) REFERENCES customers(id),
    FOREIGN KEY (seller_id) REFERENCES sellers(id),
    FOREIGN KEY (property_id) REFERENCES properties(id)
);

CREATE TABLE IF NOT EXISTS open_houses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    property_id INTEGER,
    title TEXT,
    scheduled_for TEXT,
    public_token TEXT UNIQUE,     -- used for the public signup URL
    status TEXT DEFAULT 'scheduled', -- scheduled / live / done
    synced_to TEXT,               -- comma list of portals the schedule was pushed to
    last_synced_at TEXT,
    created_at TEXT,
    FOREIGN KEY (property_id) REFERENCES properties(id)
);

CREATE TABLE IF NOT EXISTS openhouse_signups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    open_house_id INTEGER,
    name TEXT,
    email TEXT,
    phone TEXT,
    interests TEXT,
    opt_in_email INTEGER DEFAULT 1,
    opt_in_whatsapp INTEGER DEFAULT 0,
    customer_id INTEGER,          -- linked customer once captured
    processed INTEGER DEFAULT 0,  -- auto follow-up sent?
    created_at TEXT,
    FOREIGN KEY (open_house_id) REFERENCES open_houses(id)
);

CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    doc_type TEXT,                -- listing_proposal / sale_proposal / transcript / note
    body TEXT,
    property_id INTEGER,
    customer_id INTEGER,
    seller_id INTEGER,
    external_url TEXT,            -- google doc link when synced
    created_at TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    detail TEXT,
    category TEXT DEFAULT 'general', -- listing / outreach / followup / openhouse / document / admin
    priority TEXT DEFAULT 'normal',  -- low / normal / high
    status TEXT DEFAULT 'todo',      -- todo / in_progress / done
    assigned_to TEXT DEFAULT 'AI',   -- AI / agent name
    due_date TEXT,
    related_customer_id INTEGER,
    related_property_id INTEGER,
    created_by TEXT DEFAULT 'agent', -- agent / assistant / automation
    created_at TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER,
    property_id INTEGER,
    open_house_id INTEGER,
    rating INTEGER,
    comments TEXT,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS assistant_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    role TEXT,                    -- user / assistant
    content TEXT,
    meta TEXT,                    -- JSON: actions taken
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS social_accounts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    platform TEXT NOT NULL,       -- facebook / instagram / whatsapp_group / twitter / linkedin
    name TEXT NOT NULL,           -- display label
    target TEXT,                  -- page id / handle / group/channel id or invite link
    access_token TEXT,            -- encrypted
    enabled INTEGER DEFAULT 1,
    mode TEXT DEFAULT 'mock',     -- mock / real
    last_posted_at TEXT,
    last_status TEXT,
    created_at TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS connections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    description TEXT,
    base_url TEXT NOT NULL,
    auth_type TEXT DEFAULT 'none',   -- none / api_key_header / bearer / basic / query_param
    auth_key_name TEXT,              -- header/param name, or username for basic
    auth_secret TEXT,                -- encrypted (api key / token / password)
    extra_headers TEXT,              -- optional JSON of static headers
    test_path TEXT,                  -- relative path used by Test connection
    http_method TEXT DEFAULT 'GET',
    enabled INTEGER DEFAULT 1,
    last_tested_at TEXT,
    last_test_status TEXT,
    created_at TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS workflows (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    description TEXT,
    trigger_type TEXT,            -- manual / schedule / open_house_signup / new_lead / inbound_message
    schedule TEXT,                -- e.g. 'every 15m' or 'daily 09:00'
    definition TEXT,             -- Drawflow export JSON (nodes + connections)
    enabled INTEGER DEFAULT 1,
    last_run_at TEXT,
    last_run_status TEXT,
    created_at TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS workflow_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    workflow_id INTEGER,
    status TEXT,
    log TEXT,
    created_at TEXT,
    FOREIGN KEY (workflow_id) REFERENCES workflows(id)
);

CREATE TABLE IF NOT EXISTS templates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,           -- email / whatsapp / voice / listing_proposal / sale_proposal
    purpose TEXT,                 -- new_listing / open_house_invite / followup / feedback / proposal ...
    subject TEXT,                 -- email subject line
    body TEXT,                    -- supports {{placeholders}}
    is_default INTEGER DEFAULT 0, -- proposed-by-system default
    active INTEGER DEFAULT 1,
    created_at TEXT,
    updated_at TEXT
);
"""


def init_db() -> None:
    conn = _connect()
    try:
        conn.executescript(SCHEMA)
        conn.commit()
    finally:
        conn.close()
    _migrate()


def _migrate() -> None:
    """Add columns introduced after a table already existed (sqlite has no
    'ADD COLUMN IF NOT EXISTS', so we check PRAGMA first)."""
    migrations = [
        ("open_houses", "synced_to", "ALTER TABLE open_houses ADD COLUMN synced_to TEXT"),
        ("open_houses", "last_synced_at", "ALTER TABLE open_houses ADD COLUMN last_synced_at TEXT"),
    ]
    conn = _connect()
    try:
        for table, col, sql in migrations:
            cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
            if col not in cols:
                conn.execute(sql)
        conn.commit()
    finally:
        conn.close()
    _COLUMN_CACHE.clear()


# ---------------------------------------------------------------- CRUD helpers
def insert(table: str, data: dict[str, Any]) -> int:
    data = {**data}
    data.setdefault("created_at", now_iso())
    if _has_column(table, "updated_at"):
        data.setdefault("updated_at", now_iso())
    cols = ", ".join(data.keys())
    placeholders = ", ".join(["?"] * len(data))
    conn = _connect()
    try:
        cur = conn.execute(
            f"INSERT INTO {table} ({cols}) VALUES ({placeholders})",
            list(data.values()),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def update(table: str, row_id: int, data: dict[str, Any]) -> None:
    data = {**data}
    if _has_column(table, "updated_at"):
        data["updated_at"] = now_iso()
    assignments = ", ".join(f"{k} = ?" for k in data)
    conn = _connect()
    try:
        conn.execute(
            f"UPDATE {table} SET {assignments} WHERE id = ?",
            [*data.values(), row_id],
        )
        conn.commit()
    finally:
        conn.close()


def get(table: str, row_id: int) -> dict[str, Any] | None:
    conn = _connect()
    try:
        row = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (row_id,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def query(sql: str, params: Iterable[Any] = ()) -> list[dict[str, Any]]:
    conn = _connect()
    try:
        rows = conn.execute(sql, tuple(params)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def query_one(sql: str, params: Iterable[Any] = ()) -> dict[str, Any] | None:
    rows = query(sql, params)
    return rows[0] if rows else None


def delete(table: str, row_id: int) -> None:
    conn = _connect()
    try:
        conn.execute(f"DELETE FROM {table} WHERE id = ?", (row_id,))
        conn.commit()
    finally:
        conn.close()


def execute(sql: str, params: Iterable[Any] = ()) -> None:
    """Run an arbitrary write (UPDATE/DELETE) and commit."""
    conn = _connect()
    try:
        conn.execute(sql, tuple(params))
        conn.commit()
    finally:
        conn.close()


def count(table: str, where: str = "", params: Iterable[Any] = ()) -> int:
    sql = f"SELECT COUNT(*) AS c FROM {table}"
    if where:
        sql += f" WHERE {where}"
    return int(query_one(sql, params)["c"])


_COLUMN_CACHE: dict[str, set[str]] = {}


def _has_column(table: str, column: str) -> bool:
    if table not in _COLUMN_CACHE:
        conn = _connect()
        try:
            cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
        finally:
            conn.close()
        _COLUMN_CACHE[table] = cols
    return column in _COLUMN_CACHE[table]


# ----------------------------------------------------------------- settings kv
def set_setting(key: str, value: str) -> None:
    conn = _connect()
    try:
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        conn.commit()
    finally:
        conn.close()


def get_setting(key: str, default: str = "") -> str:
    row = query_one("SELECT value FROM settings WHERE key = ?", (key,))
    return row["value"] if row else default


def all_settings() -> dict[str, str]:
    return {r["key"]: r["value"] for r in query("SELECT key, value FROM settings")}
