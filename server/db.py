"""SQLite 连接、表结构与诗句读取。"""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path

from scripts.poetry_search import clean_title, prologue_for, split_title

DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "poetry.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS user (
    id             TEXT PRIMARY KEY,
    nickname       TEXT NOT NULL,
    created_at     TEXT NOT NULL,
    phone          TEXT,
    password_hash  TEXT,
    password_salt  TEXT
);

CREATE TABLE IF NOT EXISTS tree (
    id             TEXT PRIMARY KEY,
    owner_id       TEXT NOT NULL,
    root_verse_id  TEXT NOT NULL,
    visibility     TEXT NOT NULL DEFAULT 'public',
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS node (
    id               TEXT PRIMARY KEY,
    tree_id          TEXT NOT NULL,
    parent_id        TEXT,
    author_id        TEXT NOT NULL,
    anchor_verse_id  TEXT NOT NULL,
    type             TEXT NOT NULL DEFAULT 'note',
    content          TEXT NOT NULL DEFAULT '',
    verse_links      TEXT NOT NULL DEFAULT '[]',
    status           TEXT NOT NULL DEFAULT 'visible',
    client_token     TEXT,
    created_at       TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_node_tree_created ON node(tree_id, created_at);
CREATE INDEX IF NOT EXISTS idx_node_parent ON node(parent_id);
CREATE INDEX IF NOT EXISTS idx_tree_owner_updated ON tree(owner_id, updated_at);

CREATE TABLE IF NOT EXISTS theme (
    id            TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    imagery_tags  TEXT NOT NULL DEFAULT '[]',
    date          TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'published'
);

CREATE TABLE IF NOT EXISTS theme_tree (
    theme_id  TEXT NOT NULL,
    tree_id   TEXT NOT NULL,
    weight    REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (theme_id, tree_id)
);

CREATE TABLE IF NOT EXISTS daily_rank (
    date          TEXT NOT NULL,
    theme_id      TEXT NOT NULL,
    replies       INTEGER NOT NULL DEFAULT 0,
    participants  INTEGER NOT NULL DEFAULT 0,
    score         REAL NOT NULL DEFAULT 0,
    rank          INTEGER NOT NULL,
    settled_at    TEXT,
    PRIMARY KEY (date, theme_id)
);

CREATE INDEX IF NOT EXISTS idx_theme_date ON theme(date);
CREATE INDEX IF NOT EXISTS idx_theme_tree_tree ON theme_tree(tree_id);
CREATE INDEX IF NOT EXISTS idx_daily_rank_date_rank ON daily_rank(date, rank);

-- 订阅：诗人（poet）/ 意象（imagery），用于诗库页「为你而选」。
CREATE TABLE IF NOT EXISTS subscription (
    user_id     TEXT NOT NULL,
    kind        TEXT NOT NULL,
    value       TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    PRIMARY KEY (user_id, kind, value)
);
CREATE INDEX IF NOT EXISTS idx_subscription_user ON subscription(user_id, kind);
"""


def db_path() -> Path:
    return Path(os.environ.get("SHICI_DB", str(DEFAULT_DB)))


def connect() -> sqlite3.Connection:
    # FastAPI 的同步依赖与端点可能落在不同线程，连接按请求独享，
    # 因此关闭线程归属检查。
    conn = sqlite3.connect(db_path(), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(node)")}
    if "client_token" not in columns:
        conn.execute("ALTER TABLE node ADD COLUMN client_token TEXT")
    if "verse_links" not in columns:
        conn.execute("ALTER TABLE node ADD COLUMN verse_links TEXT NOT NULL DEFAULT '[]'")
    conn.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS idx_node_client_token
        ON node(tree_id, client_token)
        WHERE client_token IS NOT NULL
        """
    )
    rank_columns = {row["name"] for row in conn.execute("PRAGMA table_info(daily_rank)")}
    if "settled_at" not in rank_columns:
        conn.execute("ALTER TABLE daily_rank ADD COLUMN settled_at TEXT")
    # 账号体系：旧库 user 表补列（CREATE TABLE IF NOT EXISTS 不会改已有表）
    user_columns = {row["name"] for row in conn.execute("PRAGMA table_info(user)")}
    for column in ("phone", "password_hash", "password_salt"):
        if column not in user_columns:
            conn.execute(f"ALTER TABLE user ADD COLUMN {column} TEXT")
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_user_phone "
        "ON user(phone) WHERE phone IS NOT NULL"
    )
    conn.commit()


def get_db():
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


def fetch_user(conn: sqlite3.Connection, user_id: str | None) -> dict | None:
    if not user_id:
        return None
    row = conn.execute(
        "SELECT id, nickname, phone FROM user WHERE id = ?", (user_id,)
    ).fetchone()
    if row is None:
        return None
    result = {"id": row["id"], "nickname": row["nickname"]}
    if row["phone"]:
        result["phone"] = row["phone"]
    return result


def fetch_user_by_phone(conn: sqlite3.Connection, phone: str) -> dict | None:
    """按手机号查账号，返回含密码哈希的完整行（供登录校验）。"""
    row = conn.execute(
        "SELECT id, nickname, phone, password_hash, password_salt, created_at "
        "FROM user WHERE phone = ?",
        (phone,),
    ).fetchone()
    if row is None:
        return None
    return {
        "id": row["id"],
        "nickname": row["nickname"],
        "phone": row["phone"],
        "password_hash": row["password_hash"],
        "password_salt": row["password_salt"],
        "created_at": row["created_at"],
    }


def insert_account(
    conn: sqlite3.Connection,
    user_id: str,
    nickname: str,
    phone: str,
    password_hash: str,
    password_salt: str,
    created_at: str,
) -> None:
    conn.execute(
        "INSERT INTO user (id, nickname, created_at, phone, password_hash, password_salt) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (user_id, nickname, created_at, phone, password_hash, password_salt),
    )
    conn.commit()


def bind_phone_to_user(
    conn: sqlite3.Connection,
    user_id: str,
    phone: str,
    password_hash: str,
    password_salt: str,
) -> None:
    """给已有（开发态）账号绑定手机号与密码，user_id 不变。"""
    conn.execute(
        "UPDATE user SET phone = ?, password_hash = ?, password_salt = ? "
        "WHERE id = ?",
        (phone, password_hash, password_salt, user_id),
    )
    conn.commit()


def list_subscriptions(conn: sqlite3.Connection, user_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT kind, value, created_at FROM subscription "
        "WHERE user_id = ? ORDER BY created_at, kind, value",
        (user_id,),
    ).fetchall()
    return [{"kind": r["kind"], "value": r["value"]} for r in rows]


def add_subscription(
    conn: sqlite3.Connection, user_id: str, kind: str, value: str, created_at: str
) -> bool:
    """新增订阅；已存在返回 False（幂等）。"""
    cur = conn.execute(
        "INSERT OR IGNORE INTO subscription (user_id, kind, value, created_at) "
        "VALUES (?, ?, ?, ?)",
        (user_id, kind, value, created_at),
    )
    conn.commit()
    return cur.rowcount > 0


def remove_subscription(conn: sqlite3.Connection, user_id: str, kind: str, value: str) -> bool:
    cur = conn.execute(
        "DELETE FROM subscription WHERE user_id = ? AND kind = ? AND value = ?",
        (user_id, kind, value),
    )
    conn.commit()
    return cur.rowcount > 0


def fetch_verse(conn: sqlite3.Connection, verse_id: str) -> dict | None:
    """返回 verse 及所属 poem 的段落。"""
    row = conn.execute(
        """
        SELECT v.id AS verse_id, v.poem_id, v.dynasty, v.author, v.title,
               v.line_no, v.content, v.content_simple, v.fame,
               p.paragraphs, p.kind AS kind, p.rhythmic AS genre
        FROM verse v
        JOIN poem p ON p.id = v.poem_id
        WHERE v.id = ?
        """,
        (verse_id,),
    ).fetchone()
    if row is None:
        return None
    paragraphs = json.loads(row["paragraphs"])
    # 小序：优先取本条 title 自带的，缺失时按作者+首句从索引补齐到重复版本
    prologue = split_title(row["title"])[1]
    if not prologue:
        prologue = prologue_for(db_path(), row["author"], paragraphs)
    return {
        "verse_id": row["verse_id"],
        "poem_id": row["poem_id"],
        "dynasty": row["dynasty"],
        "author": row["author"],
        "title": clean_title(row["title"]),
        "prologue": prologue,
        "line_no": row["line_no"],
        "content": row["content"],
        "content_simple": row["content_simple"],
        "fame": row["fame"] or 0.0,
        "kind": row["kind"] if "kind" in row.keys() else "",
        "genre": (row["genre"] if "genre" in row.keys() else "") or "",
        "paragraphs": paragraphs,
    }


def fetch_poem(conn: sqlite3.Connection, poem_id: str) -> dict | None:
    """返回单首诗及按句序排列的全部诗句。"""
    row = conn.execute("SELECT * FROM poem WHERE id = ?", (poem_id,)).fetchone()
    if row is None:
        return None
    verses = conn.execute(
        """
        SELECT id, line_no, content
        FROM verse
        WHERE poem_id = ?
        ORDER BY line_no, id
        """,
        (poem_id,),
    ).fetchall()
    paragraphs = json.loads(row["paragraphs"])
    prologue = split_title(row["title"])[1]
    if not prologue:
        prologue = prologue_for(db_path(), row["author"], paragraphs)
    return {
        "poem_id": row["id"],
        "dynasty": row["dynasty"],
        "kind": row["kind"],
        "author": row["author"],
        "title": clean_title(row["title"]),
        "prologue": prologue,
        "paragraphs": paragraphs,
        "verses": [
            {
                "verse_id": verse["id"],
                "line_no": verse["line_no"],
                "content": verse["content"],
            }
            for verse in verses
        ],
    }
