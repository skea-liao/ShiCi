"""SQLite 连接、表结构与诗句读取。"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from pathlib import Path

from scripts.poetry_search import clean_title, prologue_for, split_title
from server import text_variants as _variants

DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "poetry.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS user (
    id             TEXT PRIMARY KEY,
    nickname       TEXT NOT NULL,
    created_at     TEXT NOT NULL,
    phone          TEXT,
    password_hash  TEXT,
    password_salt  TEXT,
    last_seen_at   TEXT
);

CREATE TABLE IF NOT EXISTS tree (
    id              TEXT PRIMARY KEY,
    owner_id        TEXT NOT NULL,
    root_verse_id   TEXT NOT NULL,
    poem_key        TEXT NOT NULL DEFAULT '',
    visibility      TEXT NOT NULL DEFAULT 'public',
    source_tree_id  TEXT,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS node (
    id               TEXT PRIMARY KEY,
    tree_id          TEXT NOT NULL,
    parent_id        TEXT,
    author_id        TEXT NOT NULL,
    anchor_verse_id  TEXT NOT NULL,
    anchor_source    TEXT NOT NULL DEFAULT '',
    type             TEXT NOT NULL DEFAULT 'note',
    content          TEXT NOT NULL DEFAULT '',
    verse_links      TEXT NOT NULL DEFAULT '[]',
    linked_tree_id   TEXT,
    status           TEXT NOT NULL DEFAULT 'visible',
    client_token     TEXT,
    created_at       TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_node_tree_created ON node(tree_id, created_at);
CREATE INDEX IF NOT EXISTS idx_node_parent ON node(parent_id);
CREATE INDEX IF NOT EXISTS idx_tree_owner_updated ON tree(owner_id, updated_at);

CREATE TABLE IF NOT EXISTS star (
    id             TEXT PRIMARY KEY,
    user_id        TEXT NOT NULL,
    kind           TEXT NOT NULL,
    target_id      TEXT NOT NULL,
    created_at     TEXT NOT NULL,
    UNIQUE(user_id, kind, target_id)
);
CREATE INDEX IF NOT EXISTS idx_star_user ON star(user_id, created_at DESC);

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

-- 通知：别人接力/回复时提醒树主与被回复者，供顶栏铃铛与首页提示使用。
CREATE TABLE IF NOT EXISTS notification (
    id            TEXT PRIMARY KEY,
    recipient_id  TEXT NOT NULL,
    actor_id      TEXT NOT NULL,
    tree_id       TEXT NOT NULL,
    node_id       TEXT NOT NULL,
    view          TEXT NOT NULL DEFAULT 'public',
    kind          TEXT NOT NULL DEFAULT 'reply',
    content       TEXT NOT NULL DEFAULT '',
    is_read       INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_notif_recipient ON notification(recipient_id, is_read, created_at);
CREATE UNIQUE INDEX IF NOT EXISTS idx_notif_recipient_node ON notification(recipient_id, node_id);

-- 人物长文与用户共建内容的划线评论：读者针对任意一句写下想法，正文本体不动。
-- 锚点为「段落 key + 段内起止偏移 + 选中原文」三元组。work_id 为空表示策展长文，
-- 非空表示用户上传的共建作品（文章/小说/评论等）；parent_id 串起回复。
CREATE TABLE IF NOT EXISTS profile_note (
    id            TEXT PRIMARY KEY,
    profile_id    TEXT NOT NULL,
    work_id       TEXT NOT NULL DEFAULT '',
    block_key     TEXT NOT NULL,
    start         INTEGER NOT NULL,
    end           INTEGER NOT NULL,
    end_block_key TEXT NOT NULL DEFAULT '',
    quote         TEXT NOT NULL,
    author_id     TEXT NOT NULL,
    content       TEXT NOT NULL,
    verse_links   TEXT NOT NULL DEFAULT '[]',
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL DEFAULT '',
    anchor_key    TEXT NOT NULL DEFAULT '',
    parent_id     TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_profile_note_anchor
    ON profile_note(profile_id, block_key, start, end);
CREATE INDEX IF NOT EXISTS idx_profile_note_author ON profile_note(author_id);

-- 人物志「诗词共建」：用户上传的关于人物的文章、小说、评论等作品。
-- visibility=private 仅作者自己可见；段落按 JSON 数组保存，便于逐段划线锚定。
CREATE TABLE IF NOT EXISTS profile_work (
    id             TEXT PRIMARY KEY,
    profile_id     TEXT NOT NULL,
    profile_author TEXT NOT NULL,
    author_id      TEXT NOT NULL,
    kind           TEXT NOT NULL DEFAULT 'article',
    title          TEXT NOT NULL,
    summary        TEXT NOT NULL DEFAULT '',
    paragraphs     TEXT NOT NULL DEFAULT '[]',
    styles         TEXT NOT NULL DEFAULT '[]',
    verse_links    TEXT NOT NULL DEFAULT '{}',
    visibility     TEXT NOT NULL DEFAULT 'public',
    deleted_at     TEXT NOT NULL DEFAULT '',
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_profile_work_profile
    ON profile_work(profile_author, visibility, created_at);
CREATE INDEX IF NOT EXISTS idx_profile_work_author ON profile_work(author_id);

-- 首页「查诗词」热搜：按天累计真实检索词（归一化后），不记用户身份；
-- 首页取最近 7 天按时间衰减加权排序，避免旧词长期霸榜。
CREATE TABLE IF NOT EXISTS search_hot (
    word       TEXT NOT NULL,
    day        TEXT NOT NULL,
    hits       INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (word, day)
);
CREATE INDEX IF NOT EXISTS idx_search_hot_day ON search_hot(day, hits);

-- 用户反馈：应用内「意见反馈」提交的内容，后台查看与标记已读；登录/未登录均可提交。
CREATE TABLE IF NOT EXISTS feedback (
    id          TEXT PRIMARY KEY,
    user_id     TEXT NOT NULL DEFAULT '',
    nickname    TEXT NOT NULL DEFAULT '',
    phone       TEXT NOT NULL DEFAULT '',
    contact     TEXT NOT NULL DEFAULT '',
    content     TEXT NOT NULL,
    page        TEXT NOT NULL DEFAULT '',
    status      TEXT NOT NULL DEFAULT 'new',
    created_at  TEXT NOT NULL,
    handled_at  TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_feedback_created ON feedback(created_at);

-- 每日活跃：用户每次打开应用/登录上报一次，按（北京时间日期, 用户）去重。
CREATE TABLE IF NOT EXISTS user_activity (
    day      TEXT NOT NULL,
    user_id  TEXT NOT NULL,
    last_at  TEXT NOT NULL,
    PRIMARY KEY (day, user_id)
);

-- 「回响」S2：待续话题（问题出自真实 node，答案按 verse_id 回查主库）
CREATE TABLE IF NOT EXISTS my_pending (
    id                TEXT PRIMARY KEY,
    owner_id          TEXT NOT NULL,
    question_node_id  TEXT NOT NULL,
    tree_id           TEXT NOT NULL,
    question          TEXT NOT NULL DEFAULT '',
    note              TEXT NOT NULL DEFAULT '',
    answer_verse_ids  TEXT NOT NULL DEFAULT '[]',
    status            TEXT NOT NULL DEFAULT 'open',
    created_at        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_my_pending_owner ON my_pending(owner_id, created_at);
CREATE INDEX IF NOT EXISTS idx_my_pending_tree ON my_pending(tree_id);
CREATE INDEX IF NOT EXISTS idx_my_pending_question ON my_pending(question_node_id);

-- 「回响」S2：用户回复里人工核对出的诗句引用边
CREATE TABLE IF NOT EXISTS my_link (
    id             TEXT PRIMARY KEY,
    user_id        TEXT NOT NULL,
    source_node_id TEXT NOT NULL,
    verse_id       TEXT NOT NULL,
    quote          TEXT NOT NULL DEFAULT '',
    created_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_my_link_user ON my_link(user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_my_link_node ON my_link(source_node_id);
CREATE INDEX IF NOT EXISTS idx_my_link_verse ON my_link(user_id, verse_id);

-- 诗友圈：读者表态（一题一票，可改选）与读者附写（不混进诗人策展发言）
CREATE TABLE IF NOT EXISTS friend_topic_vote (
    id             TEXT PRIMARY KEY,
    topic_id       TEXT NOT NULL,
    user_id        TEXT NOT NULL,
    option         TEXT NOT NULL,
    created_at     TEXT NOT NULL,
    UNIQUE(topic_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_ft_vote_user ON friend_topic_vote(user_id);
CREATE INDEX IF NOT EXISTS idx_ft_vote_topic ON friend_topic_vote(topic_id, option);

CREATE TABLE IF NOT EXISTS friend_topic_note (
    id             TEXT PRIMARY KEY,
    topic_id       TEXT NOT NULL,
    user_id        TEXT NOT NULL,
    body           TEXT NOT NULL,
    created_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ft_note_topic ON friend_topic_note(topic_id, created_at);
CREATE INDEX IF NOT EXISTS idx_ft_note_user ON friend_topic_note(user_id, created_at);
"""


def db_path() -> Path:
    return Path(os.environ.get("SHICI_DB", str(DEFAULT_DB)))


def connect() -> sqlite3.Connection:
    # FastAPI 的同步依赖与端点可能落在不同线程，连接按请求独享，
    # 因此关闭线程归属检查。
    # timeout=30 给写操作足够的等锁时间：93 万首库上检索/识别等读操作
    # 会占共享锁较久，默认 5s 常常等不到排他锁而抛 database is locked
    # （线上建树时曾报 500「服务端异常」）。真正的读写并发由 WAL 解决，
    # 这里再兜一层等待，双保险。
    conn = sqlite3.connect(db_path(), check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    # 启用 WAL：读不阻塞写、写不阻塞读。93 万首大库上检索/识别等查询
    # 会长时间持有读锁，rollback journal 模式下建树/写节点的 commit
    # 会与读锁冲突而抛 database is locked。WAL 是持久设置，一次生效。
    conn.execute("PRAGMA journal_mode=WAL")
    # 整个建表脚本包进一个事务：逐条 DDL 各自提交时每条都要一次 fsync
    # （新库实测约 0.24s），合并后只落一次盘（约 0.02s）。测试每个用例新建
    # 临时库、服务冷启动都走这里，是唯一明显的固定开销。
    conn.executescript("BEGIN;\n" + SCHEMA + "\nCOMMIT;")
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(node)")}
    if "client_token" not in columns:
        conn.execute("ALTER TABLE node ADD COLUMN client_token TEXT")
    if "verse_links" not in columns:
        conn.execute("ALTER TABLE node ADD COLUMN verse_links TEXT NOT NULL DEFAULT '[]'")
    if "linked_tree_id" not in columns:
        conn.execute("ALTER TABLE node ADD COLUMN linked_tree_id TEXT")
    if "anchor_source" not in columns:
        conn.execute("ALTER TABLE node ADD COLUMN anchor_source TEXT NOT NULL DEFAULT ''")
    tree_columns = {row["name"] for row in conn.execute("PRAGMA table_info(tree)")}
    if "source_tree_id" not in tree_columns:
        conn.execute("ALTER TABLE tree ADD COLUMN source_tree_id TEXT")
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
    for column in ("phone", "password_hash", "password_salt", "last_seen_at"):
        if column not in user_columns:
            conn.execute(f"ALTER TABLE user ADD COLUMN {column} TEXT")
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_user_phone "
        "ON user(phone) WHERE phone IS NOT NULL"
    )
    # 批注锚点键落列：详情按 anchor_key 直接走索引，不再全表取回后逐行算哈希。
    note_columns = {row["name"] for row in conn.execute("PRAGMA table_info(profile_note)")}
    if "anchor_key" not in note_columns:
        conn.execute("ALTER TABLE profile_note ADD COLUMN anchor_key TEXT NOT NULL DEFAULT ''")
        missing = conn.execute(
            "SELECT id, profile_id, block_key, start, end, quote FROM profile_note"
        ).fetchall()
        if missing:
            from server.profile_notes import anchor_key

            for row in missing:
                conn.execute(
                    "UPDATE profile_note SET anchor_key = ? WHERE id = ?",
                    (
                        anchor_key(
                            row["profile_id"], row["block_key"], row["start"], row["end"], row["quote"]
                        ),
                        row["id"],
                    ),
                )
    # v0.96.0 人物志共建：批注扩展到用户作品，并支持编辑 / 回复。
    for column in ("work_id", "parent_id", "updated_at", "end_block_key"):
        if column not in note_columns:
            conn.execute(f"ALTER TABLE profile_note ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_profile_note_anchor_key "
        "ON profile_note(profile_id, anchor_key)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_profile_note_work "
        "ON profile_note(work_id, anchor_key)"
    )
    # v0.99.0：作品保留段落样式（标题/章节/诗句/注解等）与诗句识别结果。
    work_columns = {row["name"] for row in conn.execute("PRAGMA table_info(profile_work)")}
    if "styles" not in work_columns:
        conn.execute("ALTER TABLE profile_work ADD COLUMN styles TEXT NOT NULL DEFAULT '[]'")
    if "verse_links" not in work_columns:
        conn.execute("ALTER TABLE profile_work ADD COLUMN verse_links TEXT NOT NULL DEFAULT '{}'")
    # v0.99.4：作品删除改为移入回收站（软删除），保留评论可恢复。
    if "deleted_at" not in work_columns:
        conn.execute("ALTER TABLE profile_work ADD COLUMN deleted_at TEXT NOT NULL DEFAULT ''")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_profile_work_profile "
        "ON profile_work(profile_author, visibility, created_at)"
    )
    # v0.51.0 回填：旧分枝挂接节点 content 为空、只显示「另起一树」引用卡片，
    # 用新树首节点的评论正文补齐，使其在原树上直接显示这条评论。幂等。
    conn.execute(
        """
        UPDATE node
        SET content = (
              SELECT n2.content FROM node n2
              WHERE n2.tree_id = node.linked_tree_id AND n2.parent_id IS NULL
              ORDER BY n2.created_at, n2.id LIMIT 1
            ),
            verse_links = (
              SELECT n2.verse_links FROM node n2
              WHERE n2.tree_id = node.linked_tree_id AND n2.parent_id IS NULL
              ORDER BY n2.created_at, n2.id LIMIT 1
            ),
            type = 'note'
        WHERE linked_tree_id IS NOT NULL AND (content IS NULL OR content = '')
          AND EXISTS (
            SELECT 1 FROM node n2
            WHERE n2.tree_id = node.linked_tree_id AND n2.parent_id IS NULL
          )
        """
    )
    # v0.87.0：「一首诗 = 一棵树」，按诗的归一身份归并历史同诗多树。幂等。
    _migrate_tree_poem_identity(conn)
    conn.commit()


def poem_identity(conn: sqlite3.Connection, verse_id: str) -> str:
    """诗的归一身份：规范作者 + 诗文开头归一化指纹。

    复用 scripts.poetry_search.fold_key（繁转简 + NFKC + 去标点空白）与作者别名表，
    口径与作者页、诗单、意象页一致：繁简双版本、整句版/半句版、带小序版
    都归到同一首诗，不再因选了不同诗句而各长一棵树。
    找不到对应诗时退回 verse_id，保证建树仍可用。
    """
    from scripts.poetry_search import AUTHOR_ALIAS_GROUPS, fold_key

    row = conn.execute(
        "SELECT v.author, v.content, p.paragraphs FROM verse v "
        "LEFT JOIN poem p ON p.id = v.poem_id WHERE v.id = ?",
        (verse_id,),
    ).fetchone()
    if row is None:
        return ""
    author = fold_key(row["author"] or "")
    for group in AUTHOR_ALIAS_GROUPS:
        if any(fold_key(alias) == author for alias in group):
            author = fold_key(group[0])
            break
    raw = ""
    if row["paragraphs"]:
        try:
            parsed = json.loads(row["paragraphs"])
            raw = "".join(parsed) if isinstance(parsed, list) else str(parsed)
        except (ValueError, TypeError):
            raw = ""
    if not raw:
        raw = row["content"] or ""
    opening = fold_key(raw)[:14]
    return f"{author}|{opening}" if opening else f"{author}|{verse_id}"


def _migrate_tree_poem_identity(conn: sqlite3.Connection) -> None:
    """回填 poem_key 并把同诗的公开树合并为一棵；私密树不参与公开唯一约束。"""
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(tree)")}
    if "poem_key" not in columns:
        conn.execute("ALTER TABLE tree ADD COLUMN poem_key TEXT NOT NULL DEFAULT ''")
    # 回填与合并期间先摘掉唯一索引，避免历史同诗树在回填阶段撞约束；末尾重建。
    conn.execute("DROP INDEX IF EXISTS idx_tree_public_poem_key")
    for row in conn.execute("SELECT id, root_verse_id, poem_key FROM tree").fetchall():
        key = poem_identity(conn, row["root_verse_id"])
        if key != row["poem_key"]:
            conn.execute("UPDATE tree SET poem_key = ? WHERE id = ?", (key, row["id"]))
    groups: dict[str, list[str]] = {}
    for row in conn.execute(
        "SELECT id, poem_key FROM tree "
        "WHERE visibility = 'public' AND poem_key != '' ORDER BY created_at, id"
    ).fetchall():
        groups.setdefault(row["poem_key"], []).append(row["id"])
    for ids in groups.values():
        keep, *dups = ids
        for old in dups:
            # 合并后同一棵树内 client_token 不能撞唯一索引
            conn.execute(
                "UPDATE node SET client_token = NULL WHERE tree_id = ? AND client_token IS NOT NULL "
                "AND client_token IN (SELECT client_token FROM node WHERE tree_id = ?)",
                (old, keep),
            )
            conn.execute("UPDATE node SET tree_id = ? WHERE tree_id = ?", (keep, old))
            conn.execute("UPDATE node SET linked_tree_id = ? WHERE linked_tree_id = ?", (keep, old))
            conn.execute("UPDATE tree SET source_tree_id = ? WHERE source_tree_id = ?", (keep, old))
            conn.execute("UPDATE notification SET tree_id = ? WHERE tree_id = ?", (keep, old))
            for theme_row in conn.execute(
                "SELECT theme_id, weight FROM theme_tree WHERE tree_id = ?", (old,)
            ).fetchall():
                conn.execute(
                    "INSERT OR IGNORE INTO theme_tree (theme_id, tree_id, weight) VALUES (?, ?, ?)",
                    (theme_row["theme_id"], keep, theme_row["weight"]),
                )
            conn.execute("DELETE FROM theme_tree WHERE tree_id = ?", (old,))
            conn.execute("DELETE FROM tree WHERE id = ?", (old,))
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_tree_public_poem_key "
        "ON tree(poem_key) WHERE visibility = 'public' AND poem_key != ''"
    )


def get_db():
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


def parse_verse_links(row) -> list[dict]:
    """解析节点的诗句关联注释；旧库/非法 JSON 优雅降级为空。

    原先 trees / readings / profile_notes 各写了一份同样的实现，统一到这里。
    """
    try:
        raw = row["verse_links"]
    except (IndexError, KeyError):
        return []
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return []
    return data if isinstance(data, list) else []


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


_CN_NUM = {
    "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5,
    "六": 6, "七": 7, "八": 8, "九": 9, "十": 10,
}
_STANZA_NUM_RE = re.compile(r"([一二两三四五六七八九十]+)首$")
_STANZA_QI_RE = re.compile(r"其([一二两三四五六七八九十]+)$")


def _qi_order(title: str) -> int:
    """从「…其二」标题取序号用于排序；取不到排末尾。"""
    m = _STANZA_QI_RE.search(title or "")
    return _CN_NUM.get(m.group(1), 999) if m else 999


def _qi_label(title: str, fallback: int) -> str:
    """取「其二」这类小标；取不到用「其+中文数字」兜底。"""
    m = _STANZA_QI_RE.search(title or "")
    if m and m.group(1) in _CN_NUM:
        return "其" + m.group(1)
    zh = {v: k for k, v in _CN_NUM.items() if k != "两"}
    return "其" + zh.get(fallback, str(fallback))


def group_stanzas(
    conn: sqlite3.Connection, title: str, author: str, paragraphs: list[str]
) -> list[dict] | None:
    """把「合排组诗」拆成若干首，供前端在首与首之间空一行展示。

    只信一种精确信号：同作者、同标题前缀的「其一/其二…」分首版按顺序拼接后
    与合排版 paragraphs 逐句完全一致。此时用各分首版的真实句数当边界，
    长短不等也能精确切分；切不出来一律返回 None（保持原样，绝不切坏）。

    返回 [{"label": "其一", "paragraphs": [...]}, ...] 或 None。
    """
    if not isinstance(paragraphs, list) or len(paragraphs) < 2:
        return None
    m = _STANZA_NUM_RE.search(title or "")
    if not m or _CN_NUM.get(m.group(1), 1) < 2:
        return None
    try:
        rows = conn.execute(
            "SELECT title, paragraphs FROM poem "
            "WHERE author = ? AND title LIKE ? AND title LIKE '%其%' LIMIT 30",
            (author, (title or "") + "%"),
        ).fetchall()
    except sqlite3.Error:
        return None
    parts: list[tuple[int, str, list[str]]] = []
    for row in rows:
        try:
            para = json.loads(row["paragraphs"])
        except (ValueError, TypeError):
            continue
        if isinstance(para, list) and para:
            parts.append((_qi_order(row["title"]), row["title"], para))
    if len(parts) < 2:
        return None
    parts.sort(key=lambda x: x[0])
    # 拼接必须与合排版逐句一致，才认可这些边界
    flat = [line for _, _, para in parts for line in para]
    if flat != paragraphs:
        return None
    return [
        {"label": _qi_label(t, i + 1), "paragraphs": para}
        for i, (_, t, para) in enumerate(parts)
    ]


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
    paragraphs = _variants.correct_lines(json.loads(row["paragraphs"]), row["poem_id"])
    # 小序：优先取本条 title 自带的，缺失时按作者+首句从索引补齐到重复版本
    prologue = split_title(row["title"])[1]
    if not prologue:
        prologue = prologue_for(db_path(), row["author"], paragraphs)
    stanzas = _variants.correct_stanzas(
        group_stanzas(conn, row["title"], row["author"], paragraphs), row["poem_id"]
    )
    return {
        "verse_id": row["verse_id"],
        "poem_id": row["poem_id"],
        "dynasty": row["dynasty"],
        "author": row["author"],
        "title": clean_title(row["title"]),
        "prologue": prologue,
        "line_no": row["line_no"],
        "content": _variants.correct(row["content"], row["poem_id"]),
        "content_simple": _variants.correct(row["content_simple"], row["poem_id"]),
        "fame": row["fame"] or 0.0,
        "kind": row["kind"] if "kind" in row.keys() else "",
        "genre": (row["genre"] if "genre" in row.keys() else "") or "",
        "paragraphs": paragraphs,
        "stanzas": stanzas,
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
    paragraphs = _variants.correct_lines(json.loads(row["paragraphs"]), row["id"])
    prologue = split_title(row["title"])[1]
    if not prologue:
        prologue = prologue_for(db_path(), row["author"], paragraphs)
    stanzas = _variants.correct_stanzas(
        group_stanzas(conn, row["title"], row["author"], paragraphs), row["id"]
    )
    return {
        "poem_id": row["id"],
        "dynasty": row["dynasty"],
        "kind": row["kind"],
        "author": row["author"],
        "title": clean_title(row["title"]),
        "prologue": prologue,
        "paragraphs": paragraphs,
        "stanzas": stanzas,
        "verses": [
            {
                "verse_id": verse["id"],
                "line_no": verse["line_no"],
                "content": _variants.correct(verse["content"], row["id"]),
            }
            for verse in verses
        ],
    }
