"""管理后台：管理口令会话、用户与使用统计、用户反馈。

口令来自环境变量 `SHICI_ADMIN_PASSWORD`（不进仓库、不进数据库）；未设置时后台
登录一律拒绝。登录成功后签发 `a1.<过期时间戳>.<签名>` 令牌（与用户登录令牌
同用站内 HMAC 密钥，但前缀与用途不同，互为隔离），通过 `X-Admin-Token` 头发送。

统计口径（北京时间，日期前缀直接与 UTC 存储的 ISO 时间比较）：
- 用户：user 表总数 / 今日与近 7 天新注册；
- 活跃：user_activity 每日去重（打开应用或登录时上报）；
- 内容：tree（帖子）、node（评论/回复）、profile_note（划线共评）总量与今日新增；
- 反馈：feedback 总数与未读（status='new'）数。
"""

from __future__ import annotations

import hashlib
import hmac
import os
import threading
import time
from datetime import datetime, timedelta, timezone

from server.auth import _secret
from server.db import fetch_user
from server.ids import new_id, now_iso

ADMIN_TOKEN_PREFIX = "a1."
ADMIN_TTL_SECONDS = 12 * 3600
BEIJING = timezone(timedelta(hours=8))

# 口令尝试限速：同一 IP 10 分钟内最多失败 5 次，超过后暂时拒绝（进程内计数，重启清空）。
LOGIN_WINDOW_SECONDS = 600
LOGIN_MAX_FAILS = 5
LOGIN_LOCK_SECONDS = 300
_fails: dict[str, list[float]] = {}
_fail_lock = threading.Lock()

FEEDBACK_MAX_LEN = 1000
CONTACT_MAX_LEN = 60
PAGE_MAX_LEN = 120


def admin_password() -> str | None:
    """读取管理口令；未配置或为空视为后台未启用。"""
    value = (os.environ.get("SHICI_ADMIN_PASSWORD") or "").strip()
    return value or None


def admin_enabled() -> bool:
    return admin_password() is not None


# ---------- 管理令牌 ----------


def _sign(exp: str) -> str:
    return hmac.new(_secret(), f"a1.{exp}".encode("utf-8"), hashlib.sha256).hexdigest()[:32]


def make_admin_token(now_ts: int | None = None) -> tuple[str, int]:
    """签发管理令牌，返回 (token, 过期时间戳)。"""
    exp = int(now_ts if now_ts is not None else time.time()) + ADMIN_TTL_SECONDS
    return f"{ADMIN_TOKEN_PREFIX}{exp}.{_sign(str(exp))}", exp


def verify_admin_token(token: str | None) -> bool:
    if not token or not token.startswith(ADMIN_TOKEN_PREFIX):
        return False
    exp_s, sep, sig = token[len(ADMIN_TOKEN_PREFIX):].rpartition(".")
    if not sep or not exp_s.isdigit() or not sig:
        return False
    if not hmac.compare_digest(sig, _sign(exp_s)):
        return False
    return int(exp_s) >= int(time.time())


# ---------- 口令尝试限速 ----------


def login_wait_seconds(ip: str) -> int:
    """距离可以再次尝试登录还需等待的秒数；0 表示允许尝试。"""
    now = time.time()
    with _fail_lock:
        items = [t for t in _fails.get(ip, []) if now - t < LOGIN_WINDOW_SECONDS]
        _fails[ip] = items
        if len(items) < LOGIN_MAX_FAILS:
            return 0
        wait = int(LOGIN_LOCK_SECONDS - (now - items[-1]))
        return max(wait, 1)


def record_login_failure(ip: str) -> None:
    now = time.time()
    with _fail_lock:
        items = [t for t in _fails.get(ip, []) if now - t < LOGIN_WINDOW_SECONDS]
        items.append(now)
        _fails[ip] = items


def clear_login_failures(ip: str) -> None:
    with _fail_lock:
        _fails.pop(ip, None)


# 反馈提交限速：同一 IP 5 分钟内最多 6 条，防匿名接口被刷。
FEEDBACK_WINDOW_SECONDS = 300
FEEDBACK_MAX_HITS = 6
_fb_hits: dict[str, list[float]] = {}


def feedback_wait_seconds(ip: str) -> int:
    now = time.time()
    with _fail_lock:
        items = [t for t in _fb_hits.get(ip, []) if now - t < FEEDBACK_WINDOW_SECONDS]
        _fb_hits[ip] = items
        if len(items) < FEEDBACK_MAX_HITS:
            return 0
        return max(int(FEEDBACK_WINDOW_SECONDS - (now - items[0])), 1)


def record_feedback_hit(ip: str) -> None:
    now = time.time()
    with _fail_lock:
        items = [t for t in _fb_hits.get(ip, []) if now - t < FEEDBACK_WINDOW_SECONDS]
        items.append(now)
        _fb_hits[ip] = items


# ---------- 时间口径 ----------


def bj_today() -> str:
    return datetime.now(BEIJING).strftime("%Y-%m-%d")


def day_key(days_ago: int = 0) -> str:
    """北京时间向前 days_ago 天的日期字符串 YYYY-MM-DD。"""
    day = (datetime.now(BEIJING) - timedelta(days=days_ago)).date()
    return day.strftime("%Y-%m-%d")


def _utc_start(days_ago: int = 0) -> str:
    """北京时间某天零时对应的 UTC ISO 时间串（与 created_at 的 Z 结尾格式可比）。"""
    day = (datetime.now(BEIJING) - timedelta(days=days_ago)).date()
    start = datetime(day.year, day.month, day.day, tzinfo=BEIJING).astimezone(timezone.utc)
    return start.strftime("%Y-%m-%dT%H:%M:%S.000000Z")


# ---------- 活跃上报 ----------


def touch_activity(conn, user_id: str) -> None:
    """记录一次活跃：更新最后活跃时间并写当天去重记录。"""
    ts = now_iso()
    conn.execute("UPDATE user SET last_seen_at = ? WHERE id = ?", (ts, user_id))
    conn.execute(
        "INSERT OR REPLACE INTO user_activity (day, user_id, last_at) VALUES (?, ?, ?)",
        (bj_today(), user_id, ts),
    )
    conn.commit()


# ---------- 反馈 ----------


def create_feedback(conn, user: dict | None, content: str, contact: str = "", page: str = "") -> dict:
    text = (content or "").strip()
    if not text:
        raise ValueError("反馈内容不能为空")
    if len(text) > FEEDBACK_MAX_LEN:
        raise ValueError(f"反馈内容最多 {FEEDBACK_MAX_LEN} 字")
    row = fetch_user(conn, user["id"]) if user else None
    fid = new_id("fb_")
    ts = now_iso()
    conn.execute(
        "INSERT INTO feedback (id, user_id, nickname, phone, contact, content, page, status, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, 'new', ?)",
        (
            fid,
            (row or {}).get("id", ""),
            (row or {}).get("nickname", ""),
            (row or {}).get("phone", ""),
            (contact or "").strip()[:CONTACT_MAX_LEN],
            text,
            (page or "").strip()[:PAGE_MAX_LEN],
            ts,
        ),
    )
    conn.commit()
    return {"id": fid, "created_at": ts}


def list_feedback(conn, limit: int = 30, offset: int = 0) -> dict:
    rows = conn.execute(
        "SELECT id, user_id, nickname, phone, contact, content, page, status, created_at, handled_at "
        "FROM feedback ORDER BY created_at DESC LIMIT ? OFFSET ?",
        (limit, offset),
    ).fetchall()
    total = conn.execute("SELECT COUNT(*) AS c FROM feedback").fetchone()["c"]
    unread = conn.execute("SELECT COUNT(*) AS c FROM feedback WHERE status = 'new'").fetchone()["c"]
    return {
        "items": [dict(row) for row in rows],
        "total": total,
        "unread": unread,
        "offset": offset,
        "limit": limit,
    }


def set_feedback_status(conn, feedback_id: str, read: bool) -> dict:
    row = conn.execute("SELECT id FROM feedback WHERE id = ?", (feedback_id,)).fetchone()
    if row is None:
        raise LookupError("反馈不存在")
    if read:
        conn.execute(
            "UPDATE feedback SET status = 'read', handled_at = ? WHERE id = ?",
            (now_iso(), feedback_id),
        )
    else:
        conn.execute(
            "UPDATE feedback SET status = 'new', handled_at = '' WHERE id = ?", (feedback_id,)
        )
    conn.commit()
    return {"ok": True, "id": feedback_id, "status": "read" if read else "new"}


# ---------- 统计 ----------


def overview(conn) -> dict:
    today_start = _utc_start(0)
    week_start = _utc_start(6)

    def count(sql: str, params: tuple = ()) -> int:
        return int(conn.execute(sql, params).fetchone()[0])

    users_total = count("SELECT COUNT(*) FROM user")
    users_today = count("SELECT COUNT(*) FROM user WHERE created_at >= ?", (today_start,))
    users_week = count("SELECT COUNT(*) FROM user WHERE created_at >= ?", (week_start,))
    active_today = count("SELECT COUNT(*) FROM user_activity WHERE day = ?", (day_key(0),))
    active_week = count("SELECT COUNT(*) FROM user_activity WHERE day >= ?", (day_key(6),))

    posts = count("SELECT COUNT(*) FROM tree")
    posts_today = count("SELECT COUNT(*) FROM tree WHERE created_at >= ?", (today_start,))
    replies = count("SELECT COUNT(*) FROM node")
    replies_today = count("SELECT COUNT(*) FROM node WHERE created_at >= ?", (today_start,))
    notes = count("SELECT COUNT(*) FROM profile_note")
    notes_today = count("SELECT COUNT(*) FROM profile_note WHERE created_at >= ?", (today_start,))

    feedback_total = count("SELECT COUNT(*) FROM feedback")
    feedback_new = count("SELECT COUNT(*) FROM feedback WHERE status = 'new'")

    return {
        "today": day_key(0),
        "server_time": now_iso(),
        "users": {"total": users_total, "today": users_today, "week": users_week},
        "active": {"today": active_today, "week": active_week},
        "content": {
            "posts": posts,
            "posts_today": posts_today,
            "replies": replies,
            "replies_today": replies_today,
            "notes": notes,
            "notes_today": notes_today,
        },
        "feedback": {"total": feedback_total, "new": feedback_new},
    }


def list_users(conn, q: str = "", limit: int = 50, offset: int = 0) -> dict:
    kw = (q or "").strip()[:40]
    where = ""
    params: list = []
    if kw:
        where = "WHERE (u.nickname LIKE ? OR IFNULL(u.phone, '') LIKE ?)"
        params = [f"%{kw}%", f"%{kw}%"]
    total = int(
        conn.execute(f"SELECT COUNT(*) FROM user u {where}", tuple(params)).fetchone()[0]
    )
    rows = conn.execute(
        f"""
        SELECT u.id, u.nickname, u.phone, u.created_at, u.last_seen_at,
               (SELECT COUNT(*) FROM tree t WHERE t.owner_id = u.id) AS posts,
               (SELECT COUNT(*) FROM node n WHERE n.author_id = u.id) AS replies,
               (SELECT COUNT(*) FROM profile_note p WHERE p.author_id = u.id) AS notes,
               (SELECT COUNT(*) FROM subscription s WHERE s.user_id = u.id) AS subs,
               (SELECT MAX(n.created_at) FROM node n WHERE n.author_id = u.id) AS last_reply_at
        FROM user u
        {where}
        ORDER BY COALESCE(u.last_seen_at, u.created_at) DESC, u.id DESC
        LIMIT ? OFFSET ?
        """,
        (*params, limit, offset),
    ).fetchall()
    return {
        "items": [dict(row) for row in rows],
        "total": total,
        "offset": offset,
        "limit": limit,
    }
