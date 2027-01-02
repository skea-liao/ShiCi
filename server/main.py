"""诗词互联 · 后端（里程碑 v0.5.0）。

实现 docs/API.md 中的 health、检索、单句/单首详情、建树、推荐、
树页、接力、手账与游标分页，以及开发态登录（DEV_AUTH=1 时开放）。
可见祖先链在读取时实时计算。
"""

from __future__ import annotations

import hmac
import json
import logging
import os
import re
import sqlite3
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, Header, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.gzip import GZipMiddleware

from scripts.poetry_search import VerseIndex, clean_title, fold_key, prologue_for
from server import accounts
from server import admin as admin_mod
from server.clues import (
    build_context,
    clue_overview,
    extract_author_mentions,
    extract_clues,
    extract_clues_from_path,
    my_overview,
)
from server.auth import dev_auth_enabled, make_token, optional_user, require_user
from server.changelog_data import RELEASES as CHANGELOG_RELEASES, latest_version
from server.db import (
    add_subscription,
    bind_phone_to_user,
    connect,
    db_path,
    fetch_poem,
    fetch_user,
    fetch_user_by_phone,
    fetch_verse,
    get_db,
    group_stanzas,
    init_schema,
    insert_account,
    list_subscriptions,
    poem_identity,
    remove_subscription,
    parse_verse_links,
)
from server import collections as collections_mod
from server import materials as materials_mod
from server import profile_notes as profile_notes_mod
from server import profile_works as profile_works_mod
from server import work_import as work_import_mod
from server import profiles as profiles_mod
from server import people_featured as people_featured_mod
from server import people_board as people_board_mod
from server import people_guide as people_guide_mod
from server import tang_timeline as tang_timeline_mod
from server import friend_topics as friend_topics_mod
from server import text_variants as variants_mod
from server.attribution import comment_attribution
from server import readings as readings_mod
from server import search_hot as search_hot_mod
from server import echo as echo_mod
from server.discover import associate_text, recommendations
from server.errors import ApiError
from server.feed import discover_feed, discover_stream, my_conversations, my_discussions
from server.stars import add_star, my_stars, remove_star, star_ids
from server.poem_stats import attach_poem_stats, comments_for_poem
from server.ids import new_id, now_iso
from server.pagination import decode_cursor, encode_cursor
from server.themes import (
    latest_settled_date,
    normalize_date,
    rank_page,
    settled_at_for,
    settle_daily,
    theme_detail,
    theme_page,
    utc_today,
)
from server.trees import build_nodes, public_stats, serialize_tree

VERSION_FILE = Path(__file__).resolve().parent.parent / "VERSION"
WEB_DIR = Path(__file__).resolve().parent.parent / "web"

ERROR_CODES = {
    400: "VALIDATION_ERROR",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    409: "CONFLICT",
    429: "RATE_LIMITED",
    500: "INTERNAL",
}


def app_version() -> str:
    try:
        return VERSION_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return "0.0.0"


@asynccontextmanager
async def lifespan(_: FastAPI):
    # 测试夹具库已是 init_schema 后的完整模板，且各用例独立临时库；
    # 跳过逐用例重复 DDL、日榜结算与诗单预热，实测全量测试提速约 10 倍。
    if os.environ.get("SHICI_FAST_TEST") == "1":
        yield
        return
    conn = connect()
    try:
        init_schema(conn)
        if echo_mod.enabled():
            echo_mod.init_echo_seed(conn)
    finally:
        conn.close()
    # 启动即结算当天主题，避免榜单停在历史快照；空库时写入 0 条，幂等无副作用。
    settle_daily()
    # 后台预热诗单成员缓存：冷启动解析 247 个锚点约 4~5s，提前算好，
    # 避免用户首次进「打卡挑战」时一直转圈；缓存命中时此步仅毫秒级。
    import threading

    def _warm_collections():
        c = connect()
        try:
            ids = [x["id"] for x in collections_mod.COLLECTION_DEFS]
            collections_mod.load_collections(c, str(db_path()), ids)
        finally:
            c.close()

    threading.Thread(target=_warm_collections, daemon=True).start()

    # 后台预热意象候选池：订阅「酒 / 月」等意象的换一批需要大池子，
    # 每个标签首次构建一次 LIKE 扫描（约 1~3s），提前算好落盘缓存。
    from server.discover import warm_imagery_pools

    threading.Thread(target=warm_imagery_pools, args=(str(db_path()),), daemon=True).start()
    yield


app = FastAPI(title="诗词互联 API", version=app_version(), lifespan=lifespan)

if WEB_DIR.is_dir():
    app.mount("/app", StaticFiles(directory=str(WEB_DIR), html=True), name="web")

# 网关每次往返约 240ms，响应体大小直接决定弱网首屏快慢：
# 文本资源（JS/CSS/HTML/JSON）统一 gzip，app.js 166KB → 49KB、样式 63KB → 13KB、
# 更新日志 56KB → 8KB。小于 1KB 的不压（压了反而多字节）；压缩级别 5 兼顾 CPU 与体积。
app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=5)


@app.middleware("http")
async def static_cache_policy(request, call_next):
    """静态资源缓存策略：带版本号的可长期强缓存，其余每次重新校验。

    历史教训（v0.37.2）：app.js 无版本号、只靠启发式缓存，用户长期看到旧界面，
    于是曾一刀切加 no-store。但 no-store 让浏览器每次打开都重新下载 287KB 静态资源，
    在网关 240ms 往返下首屏要多花数秒。
    现在分层：
    - URL 带 `?v=<当前版本>` 的 js/css：内容随版本变化，可 `immutable` 缓存一年，
      发新版时 index.html 里版本号一起改，自然换 URL；
    - 其它 /app/ 资源（index.html、manifest、sw.js、图标、旧链接）：`no-cache`
      每次协商校验（etag 命中 304，不重新下载正文），保证版本更新即时可见。
    API 响应不在此列，各自用 no-store 保证数据实时。
    """
    response = await call_next(request)
    path = request.url.path
    if path.startswith("/app/") or path == "/app":
        v = request.query_params.get("v", "")
        versioned = bool(v) and v == app_version() and path.endswith((".js", ".css"))
        if versioned:
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
            for header in ("Pragma", "Expires"):
                if header in response.headers:
                    del response.headers[header]
        else:
            response.headers["Cache-Control"] = "no-cache, must-revalidate"
            response.headers["Pragma"] = "no-cache"
            response.headers["Expires"] = "0"
    return response


@app.get("/", include_in_schema=False)
def index():
    """页面原型入口：静态站点挂载在 /app/，根路径做重定向。"""
    return RedirectResponse(url="/app/")


# ---------- 错误处理 ----------


def error_response(status: int, code: str, message: str, details=None) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={"error": {"code": code, "message": message, "details": details}},
    )


@app.exception_handler(ApiError)
async def handle_api_error(_request, exc: ApiError):
    return error_response(exc.status, exc.code, exc.message, exc.details)


@app.exception_handler(RequestValidationError)
async def handle_validation_error(_request, exc: RequestValidationError):
    return error_response(
        400, "VALIDATION_ERROR", "参数缺失或格式错误", jsonable_encoder(exc.errors())
    )


@app.exception_handler(StarletteHTTPException)
async def handle_http_error(_request, exc: StarletteHTTPException):
    code = ERROR_CODES.get(exc.status_code, "INTERNAL")
    return error_response(exc.status_code, code, str(exc.detail))


@app.exception_handler(Exception)
async def handle_unexpected_error(_request, exc: Exception):
    # 未预期异常不能静默吞掉：留一行带路径的堆栈，线上 500 才有据可查。
    logging.getLogger("shici").exception(
        "unhandled error: %s %s", _request.method, _request.url.path
    )
    return error_response(500, "INTERNAL", "服务端异常")


# ---------- 请求体 ----------


class LoginBody(BaseModel):
    nickname: str


class RegisterBody(BaseModel):
    phone: str
    password: str
    nickname: str


class PasswordLoginBody(BaseModel):
    phone: str
    password: str


class BindPhoneBody(BaseModel):
    phone: str
    password: str


class FeedbackBody(BaseModel):
    content: str
    contact: str = ""
    page: str = ""


class AdminLoginBody(BaseModel):
    password: str


class FeedbackStatusBody(BaseModel):
    read: bool = True


class TreeCreateBody(BaseModel):
    root_verse_id: str
    visibility: Literal["public", "private"] = "public"


class TreePatchBody(BaseModel):
    visibility: Literal["public", "private"]


class NodeCreateBody(BaseModel):
    parent_id: str | None = None
    type: Literal["note", "reference"]
    content: str = ""
    anchor_verse_id: str | None = None
    anchor_source: str | None = None
    verse_links: list[dict] = Field(default_factory=list)
    client_token: str | None = None


class BranchCreateBody(BaseModel):
    """v0.50.0：以选中诗句新起一棵树，同时作为分支挂回原树。"""
    parent_id: str | None = None
    root_verse_id: str
    type: Literal["note", "reference"] = "note"
    content: str = ""
    anchor_verse_id: str | None = None
    verse_links: list[dict] = Field(default_factory=list)
    client_token: str | None = None


class NodePatchBody(BaseModel):
    """编辑接力：只改正文与文字内诗句关联；类型/锚点/父节点保持不变。"""
    content: str = ""
    verse_links: list[dict] = Field(default_factory=list)


class DetectBody(BaseModel):
    text: str
    limit: int = Field(default=30, ge=1, le=50)


class SuggestionsBody(BaseModel):
    text: str
    limit: int = Field(default=3, ge=1, le=10)


class SubscriptionBody(BaseModel):
    kind: Literal["poet", "imagery", "collection"]
    value: str = Field(min_length=1, max_length=40)


class AssociateBody(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    limit: int = Field(default=6, ge=1, le=12)


class ClueExtractBody(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class ProfileNoteBody(BaseModel):
    block_key: str = Field(min_length=1, max_length=40)
    start: int = Field(ge=0)
    end: int = Field(ge=1)
    end_block_key: str = Field(default="", max_length=40)
    quote: str = Field(min_length=1, max_length=500)
    content: str = Field(min_length=1, max_length=1000)
    verse_links: list[dict] | None = None


class ProfileNoteTextBody(BaseModel):
    content: str = Field(min_length=1, max_length=1000)
    verse_links: list[dict] | None = None


class ProfileWorkBody(BaseModel):
    kind: Literal["article", "novel", "comment", "essay", "other"] = "article"
    title: str = Field(min_length=1, max_length=100)
    summary: str = Field(default="", max_length=300)
    content: str = Field(min_length=1, max_length=50000)
    styles: list[str] | None = Field(default=None, max_length=2000)
    visibility: Literal["public", "private"] = "public"


class ProfileWorkPatchBody(BaseModel):
    profile_author: str | None = Field(default=None, min_length=1, max_length=40)
    kind: Literal["article", "novel", "comment", "essay", "other"] | None = None
    title: str | None = Field(default=None, min_length=1, max_length=100)
    summary: str | None = Field(default=None, max_length=300)
    content: str | None = Field(default=None, min_length=1, max_length=50000)
    styles: list[str] | None = Field(default=None, max_length=2000)
    visibility: Literal["public", "private"] | None = None


class WorkImportBody(BaseModel):
    source: Literal["file", "url"]
    filename: str = Field(default="", max_length=255)
    data: str = Field(default="", max_length=12000000)
    url: str = Field(default="", max_length=2000)


# ---------- 系统 ----------


def _count_cache_path(db: str) -> Path:
    """计数缓存与库同目录、按库名派生，测试临时库天然隔离。"""
    return Path(f"{db}.counts.json")


def _read_count_cache(db: str) -> tuple[int, int] | None:
    """读磁盘缓存；库文件大小变化（重新导入数据）则失效。"""
    try:
        size = os.path.getsize(db)
        raw = json.loads(_count_cache_path(db).read_text(encoding="utf-8"))
        if raw.get("size") == size and isinstance(raw.get("poems"), int) and isinstance(raw.get("verses"), int):
            return raw["poems"], raw["verses"]
    except (OSError, ValueError, TypeError):
        pass
    return None


def _write_count_cache(db: str, poems: int, verses: int) -> None:
    """原子写缓存，避免半截 JSON 被读到。"""
    try:
        size = os.path.getsize(db)
        path = _count_cache_path(db)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps({"size": size, "poems": poems, "verses": verses}),
            encoding="utf-8",
        )
        tmp.replace(path)
    except OSError:
        pass  # 只读目录/无写权限时静默降级，下次仍走 COUNT


@lru_cache(maxsize=4)
def _db_counts(db: str) -> tuple[int, int]:
    """诗/句总数：进程内缓存 + 磁盘缓存，冷启动不再全表 COUNT（v0.40.0）。

    v0.36.0 只用进程内 lru_cache，进程重启后第一次 health 仍要扫 992 万行
    verse（隔夜冷启动实测 51s），线上首次访问因此超时。诗/句总数只在导入
    数据时变化，故把结果落盘复用：冷启动只读一个小 JSON（毫秒级），库文件
    大小变化即失效重算。进程内 lru_cache 保留，稳态零磁盘 IO。
    """
    cached = _read_count_cache(db)
    if cached is not None:
        return cached
    import sqlite3
    conn = sqlite3.connect(db)
    try:
        poems = conn.execute("SELECT COUNT(*) FROM poem").fetchone()[0]
        verses = conn.execute("SELECT COUNT(*) FROM verse").fetchone()[0]
    finally:
        conn.close()
    _write_count_cache(db, poems, verses)
    return poems, verses


@app.get("/api/v1/health")
def health(response: Response, conn=Depends(get_db)):
    # 版本/服务状态必须实时，禁止中间缓存（移动端浏览器会启发式缓存 GET）。
    response.headers["Cache-Control"] = "no-store, max-age=0"
    poems, verses = _db_counts(str(db_path()))
    return {
        "status": "ok",
        "version": app_version(),
        "db": {"poems": poems, "verses": verses},
        "settled_date": latest_settled_date(conn),
    }


# ---------- 认证 ----------


@app.post("/api/v1/auth/login")
def login(body: LoginBody, conn=Depends(get_db)):
    if not dev_auth_enabled():
        raise ApiError("FORBIDDEN", 403, "开发态登录未开启（需 DEV_AUTH=1）")
    nickname = body.nickname.strip()
    if not nickname or len(nickname) > 64:
        raise ApiError("VALIDATION_ERROR", 400, "nickname 需为 1–64 字")
    user_id = new_id("usr_")
    conn.execute(
        "INSERT INTO user (id, nickname, created_at) VALUES (?, ?, ?)",
        (user_id, nickname, now_iso()),
    )
    conn.commit()
    admin_mod.touch_activity(conn, user_id)
    return {"token": _token_for(user_id), "user": {"id": user_id, "nickname": nickname}}


def _token_for(user_id: str) -> str:
    """签发 HMAC 签名令牌（v0.76.0 起替代可伪造的 dev_<user_id>）。"""
    return make_token(user_id)


@app.post("/api/v1/auth/register")
def register(body: RegisterBody, conn=Depends(get_db)):
    """手机号 + 密码注册；手机号唯一，成功后即为持久账号。"""
    try:
        phone = accounts.normalize_phone(body.phone)
        password = accounts.validate_password(body.password)
    except ValueError as exc:
        raise ApiError("VALIDATION_ERROR", 400, str(exc))
    nickname = (body.nickname or "").strip()
    if not nickname or len(nickname) > 32:
        raise ApiError("VALIDATION_ERROR", 400, "昵称需为 1–32 字")
    if fetch_user_by_phone(conn, phone) is not None:
        raise ApiError("CONFLICT", 409, "该手机号已注册，请直接登录")

    user_id = new_id("usr_")
    salt, digest = accounts.hash_password(password)
    insert_account(conn, user_id, nickname, phone, digest, salt, now_iso())
    admin_mod.touch_activity(conn, user_id)
    user = {"id": user_id, "nickname": nickname, "phone": phone}
    return {"token": _token_for(user_id), "user": user}


@app.post("/api/v1/auth/login/password")
def login_password(body: PasswordLoginBody, conn=Depends(get_db)):
    """手机号 + 密码登录；同一手机号始终返回同一 user_id，数据延续。"""
    try:
        phone = accounts.normalize_phone(body.phone)
    except ValueError as exc:
        raise ApiError("VALIDATION_ERROR", 400, str(exc))
    row = fetch_user_by_phone(conn, phone)
    if row is None or not row["password_hash"]:
        raise ApiError("UNAUTHORIZED", 401, "手机号或密码错误")
    if not accounts.verify_password(body.password or "", row["password_salt"], row["password_hash"]):
        raise ApiError("UNAUTHORIZED", 401, "手机号或密码错误")
    admin_mod.touch_activity(conn, row["id"])
    user = {"id": row["id"], "nickname": row["nickname"], "phone": phone}
    return {"token": _token_for(row["id"]), "user": user}


@app.post("/api/v1/auth/bind")
def bind_phone(
    body: BindPhoneBody,
    user: dict = Depends(require_user),
    conn=Depends(get_db),
):
    """给当前（开发态）账号绑定手机号+密码，user_id 不变，已建数据保留。"""
    try:
        phone = accounts.normalize_phone(body.phone)
        password = accounts.validate_password(body.password)
    except ValueError as exc:
        raise ApiError("VALIDATION_ERROR", 400, str(exc))
    existing = fetch_user_by_phone(conn, phone)
    if existing is not None and existing["id"] != user["id"]:
        raise ApiError("CONFLICT", 409, "该手机号已绑定到其它账号")
    salt, digest = accounts.hash_password(password)
    bind_phone_to_user(conn, user["id"], phone, digest, salt)
    bound = fetch_user_by_phone(conn, phone)
    nickname = bound["nickname"] if bound else user["nickname"]
    return {"token": _token_for(user["id"]), "user": {"id": user["id"], "nickname": nickname, "phone": phone}}


@app.get("/api/v1/me/account")
def my_account(user: dict = Depends(require_user), conn=Depends(get_db)):
    """返回当前账号信息，供前端判断是否需要绑定手机号。"""
    row = conn.execute(
        "SELECT id, nickname, phone, created_at FROM user WHERE id = ?", (user["id"],)
    ).fetchone()
    if row is None:
        raise ApiError("UNAUTHORIZED", 401, "账号不存在")
    return {
        "id": row["id"],
        "nickname": row["nickname"],
        "phone": row["phone"],
        "bound": bool(row["phone"]),
        "created_at": row["created_at"],
    }


@app.get("/api/v1/me/overview")
def my_path_overview(
    recent_limit: int = Query(default=6, ge=1, le=500),
    poems_limit: int = Query(default=12, ge=1, le=500),
    imagery_limit: int = Query(default=12, ge=1, le=40),
    user=Depends(require_user),
    conn=Depends(get_db),
):
    """我的诗路首页：两个真实数字（写了多少句 / 关联多少首）+ 对应全量列表。"""
    data = my_overview(
        conn, user["id"], db_path(),
        recent_limit=recent_limit, poems_limit=poems_limit,
        imagery_limit=imagery_limit,
    )
    attach_poem_stats(conn, data.get("poems"), user["id"])
    attach_poem_stats(conn, data.get("starters"), user["id"])
    return data


@app.get("/api/v1/changelog")
def changelog(response: Response):
    """内置更新日志与最新版本，供版本记录页与检查更新使用。"""
    # 禁止缓存：否则移动端浏览器会展示旧版本列表（如停在 v0.10.1）。
    response.headers["Cache-Control"] = "no-store, max-age=0"
    return {
        "current_version": app_version(),
        "latest_version": latest_version(),
        "releases": CHANGELOG_RELEASES,
    }


@app.get("/api/v1/changelog/latest")
def changelog_latest(response: Response):
    """只返回最新一版（标题 + 前 3 条变更）：启动时检查更新用。

    完整 /changelog 含全部历史版本约 56KB，每次启动都拉一遍是首屏主要流量之一；
    这里只发几百字节，版本记录页仍走完整接口。
    """
    response.headers["Cache-Control"] = "no-store, max-age=0"
    latest = latest_version()
    rel = next((r for r in CHANGELOG_RELEASES if r.get("version") == latest), {})
    return {
        "current_version": app_version(),
        "latest_version": latest,
        "date": rel.get("date", ""),
        "title": rel.get("title", ""),
        "changes": list(rel.get("changes") or [])[:3],
    }


# ---------- 诗库 ----------


class VerseSearchBody(BaseModel):
    q: str = Field(min_length=1, max_length=100)
    limit: int = Field(default=10, ge=1)
    offset: int = Field(default=0, ge=0)
    fuzzy: bool = True
    include: str | None = None
    track: bool = True


def _search_verses(q, limit, fuzzy, include, offset=0, conn=None, viewer_id=None, track=True):
    if not q or not q.strip():
        raise ApiError("VALIDATION_ERROR", 400, "q 不能为空")
    limit = min(limit, 50)
    offset = max(0, min(offset, 200))
    index = VerseIndex(db_path())
    try:
        results = index.search(q.strip(), limit=limit, fuzzy=fuzzy, offset=offset)
        author_match = index.exact_author(q.strip())
        items = []
        for result in results:
            item = {
                key: result[key]
                for key in (
                    "verse_id",
                    "poem_id",
                    "dynasty",
                    "author",
                    "title",
                    "line_no",
                    "content",
                    "content_simple",
                    "match",
                    "fame",
                )
            }
            if include == "poem":
                poem = index.get_poem(result["poem_id"])
                if poem:
                    # 组诗分首：与 /verses/{id} 一致，搜索结果也带 stanzas，
                    # 保证从「看全文」搜索路径点开的弹层同样能分段展示。
                    stanzas = group_stanzas(
                        index.conn,
                        result.get("title", "") or poem.get("title", ""),
                        result.get("author", "") or poem.get("author", ""),
                        poem["paragraphs"],
                    )
                    item["poem"] = {
                        "poem_id": poem["poem_id"],
                        "paragraphs": variants_mod.correct_lines(poem["paragraphs"], poem["poem_id"]),
                        "stanzas": variants_mod.correct_stanzas(stanzas, poem["poem_id"]),
                    }
                else:
                    item["poem"] = None
            # 词前小序：按作者 + 首句补齐，供诗笺弹层展示
            pro = result.get("prologue", "")
            if not pro:
                pro = prologue_for(db_path(), result["author"], result["content"])
            item["prologue"] = pro
            items.append(item)
    finally:
        index.close()
    if conn is not None:
        attach_poem_stats(conn, items, viewer_id)
    works = (
        profile_works_mod.search_works(conn, q.strip(), viewer_id)
        if conn is not None else {"total": 0, "items": []}
    )
    # 首页热搜只记「首屏成功检索」：翻页 / 内部联动查询（track=false）/ 无结果不记，
    # 也不记录用户身份；写库失败不影响搜索返回。
    if track and offset == 0 and conn is not None and (items or author_match):
        search_hot_mod.record_search(conn, q.strip())
    return {
        "items": items,
        "next_cursor": None,
        "author": author_match,
        "works": works,
    }


@app.get("/api/v1/search/hot")
def search_hot(
    response: Response,
    limit: int = Query(default=search_hot_mod.HOT_LIMIT, ge=1, le=search_hot_mod.HOT_MAX_LIMIT),
    conn=Depends(get_db),
):
    """首页「查诗词」热搜：近 7 天真实检索词按时间衰减热度排序，不足用默认词补齐（匿名可用）。"""
    response.headers["Cache-Control"] = "no-store, max-age=0"
    return search_hot_mod.hot_searches(conn, limit=limit)


@app.get("/api/v1/verses/search")
def search_verses(
    q: str | None = Query(default=None),
    limit: int = Query(default=10, ge=1),
    offset: int = Query(default=0, ge=0),
    fuzzy: bool = Query(default=True),
    include: str | None = Query(default=None),
    track: bool = Query(default=True),
    user=Depends(optional_user),
    conn=Depends(get_db),
):
    return _search_verses(
        q, limit, fuzzy, include, offset,
        conn=conn, viewer_id=user["id"] if user else None, track=track,
    )


@app.post("/api/v1/verses/search")
def search_verses_post(
    body: VerseSearchBody,
    user=Depends(optional_user),
    conn=Depends(get_db),
):
    return _search_verses(
        body.q, body.limit, body.fuzzy, body.include, body.offset,
        conn=conn, viewer_id=user["id"] if user else None, track=body.track,
    )


@app.get("/api/v1/verses/{verse_id}")
def get_verse(verse_id: str, conn=Depends(get_db)):
    verse = fetch_verse(conn, verse_id)
    if verse is None:
        raise ApiError("NOT_FOUND", 404, "诗句不存在")
    return {
        "verse_id": verse["verse_id"],
        "poem_id": verse["poem_id"],
        "dynasty": verse["dynasty"],
        "author": verse["author"],
        "title": verse["title"],
        "prologue": verse.get("prologue", ""),
        "line_no": verse["line_no"],
        "content": verse["content"],
        "content_simple": verse["content_simple"],
        "fame": verse["fame"],
        "kind": verse.get("kind", ""),
        "genre": verse.get("genre", ""),
        "poem": {
            "poem_id": verse["poem_id"],
            "paragraphs": verse["paragraphs"],
            "stanzas": verse.get("stanzas"),
        },
    }


@app.get("/api/v1/poems/{poem_id}")
def get_poem(poem_id: str, conn=Depends(get_db)):
    poem = fetch_poem(conn, poem_id)
    if poem is None:
        raise ApiError("NOT_FOUND", 404, "诗不存在")
    return poem


@app.get("/api/v1/poems/{poem_id}/verses")
def get_poem_verses(poem_id: str, conn=Depends(get_db)):
    """整诗逐句 verse_id + 原文，供全诗弹层点选任意一句时精确绑定挂诗。"""
    exists = conn.execute("SELECT 1 FROM poem WHERE id = ?", (poem_id,)).fetchone()
    if exists is None:
        raise ApiError("NOT_FOUND", 404, "诗不存在")
    rows = conn.execute(
        """
        SELECT id, line_no, content, content_simple
        FROM verse WHERE poem_id = ?
        ORDER BY line_no, id
        """,
        (poem_id,),
    ).fetchall()
    return {
        "items": [
            {
                "verse_id": row["id"],
                "line_no": row["line_no"],
                "content": variants_mod.correct(row["content"], poem_id),
                "content_simple": variants_mod.correct(row["content_simple"], poem_id),
            }
            for row in rows
        ]
    }


@app.get("/api/v1/poems/{poem_id}/comments")
def get_poem_comments(
    poem_id: str,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    conn=Depends(get_db),
):
    """某首诗的公开评论（与卡片上的「N 条评论」同口径，匿名可用）。

    评论挂靠树的根诗、锚定的诗句、正文关联引用到这首诗都算；同评论者同正文
    的复制副本去重。每条带评论者、正文、关联诗句与挂靠树，点一条可进树定位。
    """
    exists = conn.execute("SELECT 1 FROM poem WHERE id = ?", (poem_id,)).fetchone()
    if exists is None:
        raise ApiError("NOT_FOUND", 404, "诗不存在")
    total, items = comments_for_poem(conn, poem_id, offset=offset, limit=limit)
    return {"poem_id": poem_id, "total": total, "items": items}


@app.get("/api/v1/authors/{author}")
def get_author_poems(
    author: str,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=30, ge=1, le=200),
    user=Depends(optional_user),
    conn=Depends(get_db),
):
    """作者索引：某作者全部诗词，名篇优先排序后分页。匿名可用。

    每首附 comment_count（公开评论数）与 my_comment（我是否评过/提到过）。
    """
    index = VerseIndex(db_path())
    try:
        data = index.author_poems(author, offset, limit)
        attach_poem_stats(conn, data.get("items"), user["id"] if user else None)
        return data
    finally:
        index.close()


def _comment_attribution(row, links, ctx, canon):
    """兼容入口：评论按内容归属作者（实现见 server.attribution）。"""
    return comment_attribution(row, links, ctx, canon)


@app.get("/api/v1/authors/{author}/comments")
def get_author_comments(
    author: str,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=10, ge=1, le=50),
    conn=Depends(get_db),
):
    """关于某位作者诗词的全部公开评论（按时间倒序，匿名可用）。

    评论按内容归属：正文提到的作者、正文引用诗句的作者、锚点诗作者都算；
    只有没有任何其他作者信号时才归到挂靠树根诗 / 人物志所属作者。因此挂在苏轼
    《题西林壁》下、实际大谈曹操/杜甫等诗人的评论，会出现在曹操/杜甫的评论里，
    而不再算进苏轼。来源包含公共树节点与人物志公开划线评论（长文 / 共建作品 /
    年谱小说素材；私密作品与回收站排除），每条附 target 作者相关的诗篇名供展示。
    """
    index = VerseIndex(db_path())
    try:
        canonical, variants = index.author_variants(author)
        if not variants:
            return {"author": canonical, "total": 0, "items": []}
        canon_cache: dict[str, str] = {}

        def canon(name: str) -> str:
            raw = (name or "").strip()
            if not raw:
                return ""
            if raw not in canon_cache:
                canon_cache[raw] = index.author_variants(raw)[0] or raw
            return canon_cache[raw]

        ctx = build_context(str(db_path()))
        node_rows = conn.execute(
            """
            SELECT n.id, n.tree_id, n.author_id, n.content, n.verse_links,
                   n.created_at, t.root_verse_id,
                   rv.author AS root_author, rv.title AS root_title,
                   rv.poem_id AS root_poem_id,
                   av.author AS anchor_author, av.poem_id AS anchor_poem_id
            FROM node n
            JOIN tree t ON t.id = n.tree_id
            JOIN verse rv ON rv.id = t.root_verse_id
            LEFT JOIN verse av ON av.id = n.anchor_verse_id
            WHERE t.visibility = 'public' AND n.status = 'visible'
            ORDER BY n.created_at DESC, n.id DESC
            """
        ).fetchall()
        candidates = [
            {
                "created": row["created_at"] or "",
                "id": row["id"] or "",
                "kind": "tree",
                "row": row,
                "links": parse_verse_links(row),
            }
            for row in node_rows
        ]
        for row in profile_notes_mod.fetch_note_rows(conn):
            if not profile_notes_mod.note_is_public(row):
                continue
            candidates.append(
                {
                    "created": row["created_at"] or "",
                    "id": row["id"] or "",
                    "kind": "profile",
                    "row": row,
                    "links": parse_verse_links(row),
                }
            )
        candidates.sort(key=lambda c: (c["created"], c["id"]), reverse=True)
        matched = []
        seen_bodies: set[tuple[str, str]] = set()
        for cand in candidates:
            row = cand["row"]
            links = cand["links"]
            origin = None
            if cand["kind"] == "tree":
                attribution_row = row
            else:
                origin = profile_notes_mod.note_origin(row)
                attribution_row = {
                    "content": row["content"] or "",
                    "anchor_author": "",
                    "anchor_poem_id": "",
                    "root_author": origin["profile_author"],
                    "root_poem_id": "",
                }
            owner_authors = _comment_attribution(attribution_row, links, ctx, canon)
            if canonical not in owner_authors:
                continue
            user = fetch_user(conn, row["author_id"])
            # 同一段评论可能被复制到多棵树（例如同一内容同时挂在《桂枝香》与
            # 《月下独酌》树下，两棵树各存一份），聚合到作者页时按「评论者 + 正文」
            # 去重（繁简/标点/空白归一），只保留一条，避免出现两条一模一样的评论。
            body = fold_key(row["content"] or "")
            if body:
                body_key = (row["author_id"] or (user["nickname"] if user else ""), body)
                if body_key in seen_bodies:
                    continue
                seen_bodies.add(body_key)
            # 这条评论在该作者名下具体谈到的诗篇（引用到的该作者诗句标题），
            # 没有则树评论回落到根诗标题；最多给 3 首，避免一行过长。
            poems: list[str] = []
            for link in links:
                if not isinstance(link, dict):
                    continue
                if canon(link.get("author") or "") != canonical:
                    continue
                title = clean_title(link.get("title") or "")
                if title and title not in poems:
                    poems.append(title)
                if len(poems) >= 3:
                    break
            if cand["kind"] == "tree":
                if not poems and canon(row["root_author"]) == canonical:
                    root_title = clean_title(row["root_title"] or "")
                    if root_title:
                        poems.append(root_title)
                verse = fetch_verse(conn, row["root_verse_id"]) or {}
                matched.append(
                    {
                        "source": "tree",
                        "node_id": row["id"],
                        "tree_id": row["tree_id"],
                        "content": row["content"] or "",
                        "verse_links": links,
                        "clues": extract_clues_from_path(
                            row["content"] or "", str(db_path())
                        ),
                        "author": user["nickname"] if user else "匿名",
                        "created_at": row["created_at"],
                        "poems": poems,
                        "root": {
                            "verse_id": row["root_verse_id"],
                            "title": verse.get("title", ""),
                            "author": verse.get("author", ""),
                            "content": verse.get("content", ""),
                            "paragraphs": verse.get("paragraphs", []),
                        },
                    }
                )
            else:
                matched.append(
                    {
                        "source": "profile",
                        "note_id": row["id"],
                        "parent_id": row["parent_id"] or "",
                        "profile_id": row["profile_id"] or "",
                        "profile_author": origin["profile_author"],
                        "source_kind": origin["source_kind"],
                        "source_title": origin["source_title"],
                        "material_key": origin["material_key"],
                        "work_id": row["work_id"] or "",
                        "anchor_key": row["anchor_key"] or "",
                        "content": row["content"] or "",
                        "verse_links": links,
                        "clues": extract_clues_from_path(
                            row["content"] or "", str(db_path())
                        ),
                        "author": user["nickname"] if user else "匿名",
                        "created_at": row["created_at"],
                        "poems": poems,
                        "root": {
                            "verse_id": "",
                            "title": "",
                            "author": "",
                            "content": "",
                            "paragraphs": [],
                        },
                    }
                )
    finally:
        index.close()
    total = len(matched)
    return {"author": canonical, "total": total, "items": matched[offset: offset + limit]}


@app.get("/api/v1/dynasties/{dynasty}")
def get_dynasty_overview(
    dynasty: str,
    user=Depends(optional_user),
    conn=Depends(get_db),
):
    """朝代索引：诗人榜（按作品数）+ 名篇精选 + 总数。匿名可用。"""
    index = VerseIndex(db_path())
    try:
        data = index.dynasty_overview(dynasty)
        attach_poem_stats(conn, data.get("featured"), user["id"] if user else None)
        return data
    finally:
        index.close()


# ---------- 建树 / 推荐 / 树页 ----------


CJK_RUN = re.compile(r"[\u4e00-\u9fff]+")


def extract_terms(text: str) -> list[str]:
    """从自由文本提取检索关键词：中文片段 + 相邻二字组合。"""
    terms: list[str] = []
    for run in CJK_RUN.findall(text):
        if len(run) == 1:
            terms.append(run)
            continue
        if len(run) <= 8:
            terms.append(run)
        terms.extend(run[index:index + 2] for index in range(len(run) - 1))
    seen: set[str] = set()
    unique: list[str] = []
    for term in terms:
        if term not in seen:
            seen.add(term)
            unique.append(term)
    return unique[:16]


@app.post("/api/v1/trees/suggestions")
def tree_suggestions(body: SuggestionsBody):
    text = body.text.strip()
    if not text:
        raise ApiError("VALIDATION_ERROR", 400, "text 不能为空")
    index = VerseIndex(db_path())
    try:
        terms = extract_terms(text)
        items, matched = index.suggest(terms, limit=body.limit) if terms else ([], [])
        if items:
            matched_set = set(matched)
            response_terms = [term for term in terms if term in matched_set][:5]
        else:
            items = index.top_verses(body.limit)
            response_terms = []
    finally:
        index.close()
    return {"terms": response_terms, "items": items}


@app.post("/api/v1/verses/detect")
def detect_verses(body: DetectBody):
    """从一段文字里识别引用的诗句，逐句溯源到全诗（带原文位置）。"""
    text = body.text.strip()
    if not text:
        raise ApiError("VALIDATION_ERROR", 400, "text 不能为空")
    index = VerseIndex(db_path())
    try:
        links = index.detect(text, limit=body.limit)
    finally:
        index.close()
    return {"items": links}


# ---------- 内容线索（自生长索引） ----------


@app.post("/api/v1/clues/extract")
def extract_clue_items(body: ClueExtractBody):
    """从接力正文里提取朝代/作者/意象线索，供输入实时预览。匿名可用。"""
    items = extract_clues_from_path(body.text.strip(), str(db_path()))
    return {"items": items}


@app.get("/api/v1/clues/{kind}/{value}")
def clue_index(
    kind: Literal["imagery", "emotion"],
    value: str,
    limit: int = Query(default=24, ge=1, le=48),
    user=Depends(optional_user),
    conn=Depends(get_db),
):
    """意象/情感索引页：由接力里写下的线索进入，取相关名篇（带全诗段落）。"""
    data = clue_overview(str(db_path()), kind, value, limit=limit)
    attach_poem_stats(conn, data.get("items"), user["id"] if user else None)
    return data


# ---------- 订阅 / 发现 / 意念匹配 ----------


@app.get("/api/v1/subscriptions")
def get_subscriptions(user=Depends(require_user), conn=Depends(get_db)):
    return {"items": list_subscriptions(conn, user["id"])}


@app.post("/api/v1/subscriptions", status_code=201)
def post_subscription(
    body: SubscriptionBody,
    user=Depends(require_user),
    conn=Depends(get_db),
):
    value = body.value.strip()
    if not value:
        raise ApiError("VALIDATION_ERROR", 400, "订阅内容不能为空")
    add_subscription(conn, user["id"], body.kind, value, now_iso())
    return {"items": list_subscriptions(conn, user["id"])}


@app.delete("/api/v1/subscriptions")
def delete_subscription(
    body: SubscriptionBody,
    user=Depends(require_user),
    conn=Depends(get_db),
):
    remove_subscription(conn, user["id"], body.kind, body.value.strip())
    return {"items": list_subscriptions(conn, user["id"])}


@app.get("/api/v1/discover")
def discover(
    limit: int = Query(default=6, ge=1, le=12),
    offset: int = Query(default=0, ge=0, le=200),
    user=Depends(optional_user),
    conn=Depends(get_db),
):
    """诗库首页流：订阅推荐 + 冷启动精选（匿名可用）；offset 用于换一批。"""
    subs = list_subscriptions(conn, user["id"]) if user else []
    data = recommendations(db_path(), subs, limit=limit, offset=offset)
    attach_poem_stats(conn, data.get("items"), user["id"] if user else None)
    return data


@app.get("/api/v1/collections")
def get_collections(
    user=Depends(require_user),
    conn=Depends(get_db),
):
    """诗单目录与挑战进度：已订阅 + 可选挑战，同一套诗单（需登录）。"""
    subs = list_subscriptions(conn, user["id"])
    return collections_mod.challenge_overview(conn, user["id"], str(db_path()), subs)


@app.get("/api/v1/collections/{collection_id}")
def get_collection_detail(
    collection_id: str,
    user=Depends(optional_user),
    conn=Depends(get_db),
):
    """一份诗单的全部诗词，附「是否遇见过」点亮状态（匿名可用）。"""
    data = collections_mod.collection_poems(
        conn, str(db_path()), collection_id, user["id"] if user else ""
    )
    if data is None:
        raise ApiError("NOT_FOUND", 404, "诗单不存在")
    attach_poem_stats(conn, data.get("items"), user["id"] if user else None)
    return data


@app.get("/api/v1/people/featured")
def get_people_featured(conn=Depends(get_db)):
    """首页人物志轮播：长文 / 年谱 / 小说 / 公开共建作品中自动挑选吸引力片段并四类穿插。"""
    return people_featured_mod.list_people_featured(conn)


@app.get("/api/v1/people/board")
def get_people_board(conn=Depends(get_db)):
    """首页「读人物」：人物 + 总评论数，按知名度与评论数综合排序（匿名可用）。"""
    return people_board_mod.board_people(conn, str(db_path()))


@app.get("/api/v1/people/guide")
def get_people_guide(conn=Depends(get_db)):
    """人物志群像页：处境对照、按活法看人物（存诗/评论/资料标）、深读入口（匿名可用）。"""
    return people_guide_mod.guide_payload(conn, str(db_path()))


@app.get("/api/v1/people/random")
def get_people_random():
    """随机遇见一位不在策展名单里的诗人（匿名可用）。"""
    return people_guide_mod.random_author(str(db_path()))


@app.get("/api/v1/timeline/tang")
def get_tang_timeline(conn=Depends(get_db)):
    """唐诗三百年：51 位诗人按出生先后的极简时间线（匿名可用，代表作定位到库内诗篇）。"""
    return tang_timeline_mod.payload(conn, str(db_path()))


class FriendTopicVoteBody(BaseModel):
    option: str


class FriendTopicNoteBody(BaseModel):
    body: str


@app.get("/api/v1/friend-topics")
def get_friend_topics(user=Depends(optional_user), conn=Depends(get_db)):
    """诗友圈话题列表：编辑策展的五题，票数含读者实时表态（匿名可读）。"""
    return friend_topics_mod.list_payload(conn, user["id"] if user else None)


@app.get("/api/v1/friend-topics/{topic_id}")
def get_friend_topic(topic_id: str, user=Depends(optional_user), conn=Depends(get_db)):
    """单个话题：诗人发言、引文、批注、三派表态与读者附写（匿名可读）。"""
    payload = friend_topics_mod.topic_payload(conn, topic_id, user["id"] if user else None)
    if payload is None:
        raise ApiError("NOT_FOUND", 404, "没有这个话题")
    return payload


@app.get("/api/v1/friend-topics/{topic_id}/notes")
def get_friend_topic_notes(topic_id: str, conn=Depends(get_db)):
    """话题下的读者回答（匿名可读）。"""
    if friend_topics_mod.get_topic(topic_id) is None:
        raise ApiError("NOT_FOUND", 404, "没有这个话题")
    return {"items": friend_topics_mod.list_notes(conn, topic_id)}


@app.post("/api/v1/friend-topics/{topic_id}/votes")
def post_friend_topic_vote(
    topic_id: str, body: FriendTopicVoteBody,
    user=Depends(require_user), conn=Depends(get_db),
):
    """在一题的三派里表态，可改选；一题一票。"""
    try:
        payload = friend_topics_mod.cast_vote(conn, topic_id, user["id"], body.option)
    except ValueError as error:
        raise ApiError("VALIDATION_ERROR", 400, str(error))
    if payload is None:
        raise ApiError("NOT_FOUND", 404, "没有这个话题")
    return payload


@app.post("/api/v1/friend-topics/{topic_id}/notes", status_code=201)
def post_friend_topic_note(
    topic_id: str, body: FriendTopicNoteBody,
    user=Depends(require_user), conn=Depends(get_db),
):
    """读者附一条自己的回答，青绿显示，不混进诗人发言。"""
    try:
        note = friend_topics_mod.add_note(conn, topic_id, user["id"], body.body)
    except ValueError as error:
        raise ApiError("VALIDATION_ERROR", 400, str(error))
    if note is None:
        raise ApiError("NOT_FOUND", 404, "没有这个话题")
    return note


@app.get("/api/v1/profiles")
def get_profiles():
    """已上架的人物串诗长文摘要（匿名可用），供订阅页判断是否有人物文章入口。"""
    return {"items": profiles_mod.list_profiles()}


@app.get("/api/v1/profiles/{author}")
def get_profile(author: str, conn=Depends(get_db)):
    """一位名人的生平串诗长文，文中每句引诗可点开全诗、人名可进作者页（匿名可用）。"""
    data = profiles_mod.load_profile(conn, author)
    if data is None:
        raise ApiError("NOT_FOUND", 404, "还没有这位名人的串诗长文")
    return data


@app.get("/api/v1/profiles/{author}/notes")
def get_profile_note_anchors(author: str, conn=Depends(get_db)):
    """长文共建批注的锚点汇总（匿名可用），供正文就地渲染极淡标记与上标数字。"""
    data = profiles_mod.get_profile(author)
    if data is None:
        raise ApiError("NOT_FOUND", 404, "还没有这位名人的串诗长文")
    return profile_notes_mod.list_anchors(conn, data["id"])


@app.get("/api/v1/profiles/{author}/notes/all")
def get_profile_note_groups(
    author: str, user=Depends(optional_user), conn=Depends(get_db)
):
    """长文全文划线评论汇总（按正文顺序，含划线句、评论与回复）。"""
    data = profiles_mod.get_profile(author)
    if data is None:
        raise ApiError("NOT_FOUND", 404, "还没有这位名人的串诗长文")
    return profile_notes_mod.list_note_groups(
        conn, data["id"], work_id="", viewer_id=user["id"] if user else None
    )


@app.get("/api/v1/profiles/{author}/notes/{anchor_key}")
def get_profile_note_items(
    author: str,
    anchor_key: str,
    user=Depends(optional_user),
    conn=Depends(get_db),
):
    """某一句下的全部共建想法（匿名可用）。"""
    data = profiles_mod.get_profile(author)
    if data is None:
        raise ApiError("NOT_FOUND", 404, "还没有这位名人的串诗长文")
    return profile_notes_mod.list_notes(
        conn, data["id"], anchor_key, viewer_id=user["id"] if user else None
    )


@app.post("/api/v1/profiles/{author}/notes", status_code=201)
def create_profile_note(
    author: str,
    body: ProfileNoteBody,
    user=Depends(require_user),
    conn=Depends(get_db),
):
    """针对长文里选中的一句追加一条想法；诗句走 detect 识别挂链。"""
    data = profiles_mod.get_profile(author)
    if data is None:
        raise ApiError("NOT_FOUND", 404, "还没有这位名人的串诗长文")
    links = resolve_note_links(conn, body.content, body.verse_links)
    return profile_notes_mod.add_note(
        conn,
        data["id"],
        user["id"],
        body.block_key,
        body.start,
        body.end,
        body.quote,
        body.content,
        verse_links=links,
        end_block_key=body.end_block_key,
    )


@app.delete("/api/v1/profiles/{author}/notes/{note_id}", status_code=204)
def remove_profile_note(
    author: str,
    note_id: str,
    user=Depends(require_user),
    conn=Depends(get_db),
):
    """作者删除自己写的一条长文想法。"""
    data = profiles_mod.get_profile(author)
    if data is None:
        raise ApiError("NOT_FOUND", 404, "还没有这位名人的串诗长文")
    profile_notes_mod.delete_note(
        conn, note_id, user["id"], profile_id=data["id"], work_id=""
    )
    return Response(status_code=204)


@app.patch("/api/v1/profiles/{author}/notes/{note_id}")
def edit_profile_note(
    author: str,
    note_id: str,
    body: ProfileNoteTextBody,
    user=Depends(require_user),
    conn=Depends(get_db),
):
    """作者编辑自己写在长文某一句下的评论。"""
    data = profiles_mod.get_profile(author)
    if data is None:
        raise ApiError("NOT_FOUND", 404, "还没有这位名人的串诗长文")
    links = resolve_note_links(conn, body.content, body.verse_links)
    return profile_notes_mod.edit_note(
        conn,
        note_id,
        user["id"],
        body.content,
        verse_links=links,
        profile_id=data["id"],
        work_id="",
    )


@app.post("/api/v1/profiles/{author}/notes/{note_id}/replies", status_code=201)
def reply_profile_note(
    author: str,
    note_id: str,
    body: ProfileNoteTextBody,
    user=Depends(require_user),
    conn=Depends(get_db),
):
    """在长文某句的一条评论下回复。"""
    data = profiles_mod.get_profile(author)
    if data is None:
        raise ApiError("NOT_FOUND", 404, "还没有这位名人的串诗长文")
    links = resolve_note_links(conn, body.content, body.verse_links)
    return profile_notes_mod.add_reply(
        conn,
        note_id,
        user["id"],
        body.content,
        verse_links=links,
        profile_id=data["id"],
        work_id="",
    )


@app.get("/api/v1/works")
def list_profile_works(
    profile_author: str | None = Query(default=None, max_length=40),
    kind: str | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=50),
    mine: bool = Query(default=False),
    user=Depends(optional_user),
    conn=Depends(get_db),
):
    """诗词共建作品列表：公开作品所有人可看；登录用户附带自己的私密作品。"""
    return profile_works_mod.list_works(
        conn,
        profile_author=profile_author,
        kind=kind,
        viewer_id=user["id"] if user else None,
        offset=offset,
        limit=limit,
        mine=mine,
    )


@app.post("/api/v1/profiles/{author}/works", status_code=201)
def create_profile_work(
    author: str,
    body: ProfileWorkBody,
    user=Depends(require_user),
    conn=Depends(get_db),
):
    """上传一篇关于该人物的文章 / 小说 / 评论作品。"""
    return profile_works_mod.create_work(
        conn,
        author,
        user["id"],
        body.kind,
        body.title,
        body.summary,
        body.content,
        body.visibility,
        styles=body.styles,
    )


@app.post("/api/v1/works/import")
def import_profile_work(
    body: WorkImportBody,
    user=Depends(require_user),
):
    """识别并整理上传来源：Word(.docx) / Markdown / TXT 文件或公开网页链接。

    登录后可用，只做解析不落库；返回标题与整理后的正文，前端可继续编辑后发布。
    """
    if body.source == "url":
        return work_import_mod.import_url(body.url)
    return work_import_mod.import_file(body.filename, body.data)


@app.get("/api/v1/works/recycle")
def list_recycled_profile_works(
    user=Depends(require_user), conn=Depends(get_db)
):
    """作者自己的共建作品回收站（仅显示已移入回收站的作品）。"""
    return profile_works_mod.list_recycled_works(conn, user["id"])


@app.get("/api/v1/works/{work_id}")
def get_profile_work(work_id: str, user=Depends(optional_user), conn=Depends(get_db)):
    """共建作品全文与可用批注锚点。"""
    return profile_works_mod.get_work(conn, work_id, user["id"] if user else None)


@app.patch("/api/v1/works/{work_id}")
def edit_profile_work(
    work_id: str,
    body: ProfileWorkPatchBody,
    user=Depends(require_user),
    conn=Depends(get_db),
):
    """作者编辑自己的共建作品。"""
    patch = body.model_dump(exclude_unset=True)
    return profile_works_mod.update_work(conn, work_id, user["id"], **patch)


@app.delete("/api/v1/works/{work_id}", status_code=204)
def remove_profile_work(
    work_id: str,
    user=Depends(require_user),
    conn=Depends(get_db),
):
    """作者删除自己的共建作品：移入回收站，可恢复；评论一并保留直到彻底删除。"""
    profile_works_mod.delete_work(conn, work_id, user["id"])
    return Response(status_code=204)


@app.post("/api/v1/works/{work_id}/restore")
def restore_profile_work(
    work_id: str,
    user=Depends(require_user),
    conn=Depends(get_db),
):
    """从回收站恢复自己的作品。"""
    return profile_works_mod.restore_work(conn, work_id, user["id"])


@app.delete("/api/v1/works/{work_id}/permanent", status_code=204)
def purge_profile_work(
    work_id: str,
    user=Depends(require_user),
    conn=Depends(get_db),
):
    """彻底删除回收站里的作品，连同其划线评论一并清理，不可恢复。"""
    profile_works_mod.purge_work(conn, work_id, user["id"])
    return Response(status_code=204)


@app.get("/api/v1/works/{work_id}/notes")
def get_work_note_anchors(
    work_id: str, user=Depends(optional_user), conn=Depends(get_db)
):
    """共建作品划线评论的锚点汇总（公开作品匿名可读）。"""
    row, _ = profile_works_mod.get_work_blocks(
        conn, work_id, user["id"] if user else None
    )
    return profile_notes_mod.list_anchors(conn, row["profile_id"], work_id=work_id)


@app.get("/api/v1/works/{work_id}/notes/all")
def get_work_note_groups(
    work_id: str, user=Depends(optional_user), conn=Depends(get_db)
):
    """共建作品全文划线评论（按正文顺序，含划线句、评论与回复），供一键跳转定位。"""
    row, _ = profile_works_mod.get_work_blocks(
        conn, work_id, user["id"] if user else None
    )
    return profile_notes_mod.list_note_groups(
        conn,
        row["profile_id"],
        work_id=work_id,
        viewer_id=user["id"] if user else None,
    )


@app.get("/api/v1/works/{work_id}/notes/{anchor_key}")
def get_work_note_items(
    work_id: str,
    anchor_key: str,
    user=Depends(optional_user),
    conn=Depends(get_db),
):
    """某一句共建作品下的全部评论与回复。"""
    row, _ = profile_works_mod.get_work_blocks(
        conn, work_id, user["id"] if user else None
    )
    return profile_notes_mod.list_notes(
        conn,
        row["profile_id"],
        anchor_key,
        viewer_id=user["id"] if user else None,
        work_id=work_id,
    )


@app.post("/api/v1/works/{work_id}/notes", status_code=201)
def create_work_note(
    work_id: str,
    body: ProfileNoteBody,
    user=Depends(require_user),
    conn=Depends(get_db),
):
    """在共建作品某一句下写评论；诗句走 detect 识别挂链。"""
    row, blocks = profile_works_mod.get_work_blocks(conn, work_id, user["id"])
    links = resolve_note_links(conn, body.content, body.verse_links)
    return profile_notes_mod.add_note(
        conn,
        row["profile_id"],
        user["id"],
        body.block_key,
        body.start,
        body.end,
        body.quote,
        body.content,
        verse_links=links,
        work_id=work_id,
        blocks=blocks,
        end_block_key=body.end_block_key,
    )


@app.patch("/api/v1/works/{work_id}/notes/{note_id}")
def edit_work_note(
    work_id: str,
    note_id: str,
    body: ProfileNoteTextBody,
    user=Depends(require_user),
    conn=Depends(get_db),
):
    """作者编辑自己写在共建作品上的评论。"""
    row, _ = profile_works_mod.get_work_blocks(conn, work_id, user["id"])
    links = resolve_note_links(conn, body.content, body.verse_links)
    return profile_notes_mod.edit_note(
        conn,
        note_id,
        user["id"],
        body.content,
        verse_links=links,
        profile_id=row["profile_id"],
        work_id=work_id,
    )


@app.delete("/api/v1/works/{work_id}/notes/{note_id}", status_code=204)
def remove_work_note(
    work_id: str,
    note_id: str,
    user=Depends(require_user),
    conn=Depends(get_db),
):
    """作者删除自己写在共建作品上的评论。"""
    row, _ = profile_works_mod.get_work_blocks(conn, work_id, user["id"])
    profile_notes_mod.delete_note(
        conn, note_id, user["id"], profile_id=row["profile_id"], work_id=work_id
    )
    return Response(status_code=204)


@app.post("/api/v1/works/{work_id}/notes/{note_id}/replies", status_code=201)
def reply_work_note(
    work_id: str,
    note_id: str,
    body: ProfileNoteTextBody,
    user=Depends(require_user),
    conn=Depends(get_db),
):
    """在共建作品的一条评论下回复。"""
    row, _ = profile_works_mod.get_work_blocks(conn, work_id, user["id"])
    links = resolve_note_links(conn, body.content, body.verse_links)
    return profile_notes_mod.add_reply(
        conn,
        note_id,
        user["id"],
        body.content,
        verse_links=links,
        profile_id=row["profile_id"],
        work_id=work_id,
    )


# 人物志静态素材（年谱 / 小说等）的划线评论：与长文、共建作品完全同一套规格。
@app.get("/api/v1/materials/{material_key}")
def get_material_notes_catalog(
    material_key: str, conn=Depends(get_db)
):
    """素材可批注段落目录与锚点汇总，供正文就地渲染淡虚线、上标数字与划选锚定。"""
    mat = materials_mod.get_material(material_key)
    anchors = profile_notes_mod.list_anchors(
        conn, mat["profile_id"], work_id=mat["work_id"]
    )
    return {
        "key": mat["key"],
        "title": mat["title"],
        "kind": mat["kind"],
        "profile_author": mat["profile_author"],
        "blocks": [{"block_key": k, "text": v} for k, v in mat["blocks"].items()],
        "anchors": anchors["anchors"],
        "total": anchors["total"],
    }


@app.get("/api/v1/materials/{material_key}/notes")
def get_material_note_anchors(
    material_key: str, conn=Depends(get_db)
):
    """静态素材划线评论的锚点汇总（匿名可用）。"""
    mat = materials_mod.get_material(material_key)
    return profile_notes_mod.list_anchors(
        conn, mat["profile_id"], work_id=mat["work_id"]
    )


@app.get("/api/v1/materials/{material_key}/notes/all")
def get_material_note_groups(
    material_key: str, user=Depends(optional_user), conn=Depends(get_db)
):
    """年谱/小说全文划线评论汇总（按正文顺序，含划线句、评论与回复）。"""
    mat = materials_mod.get_material(material_key)
    return profile_notes_mod.list_note_groups(
        conn, mat["profile_id"], work_id=mat["work_id"],
        viewer_id=user["id"] if user else None,
    )


@app.get("/api/v1/materials/{material_key}/notes/{anchor_key}")
def get_material_note_items(
    material_key: str,
    anchor_key: str,
    user=Depends(optional_user),
    conn=Depends(get_db),
):
    """某一句下的全部评论与回复（匿名可读）。"""
    mat = materials_mod.get_material(material_key)
    return profile_notes_mod.list_notes(
        conn,
        mat["profile_id"],
        anchor_key,
        viewer_id=user["id"] if user else None,
        work_id=mat["work_id"],
    )


@app.post("/api/v1/materials/{material_key}/notes", status_code=201)
def create_material_note(
    material_key: str,
    body: ProfileNoteBody,
    user=Depends(require_user),
    conn=Depends(get_db),
):
    """在年谱/小说里选中的一句下写评论；诗句走 detect 识别挂链。"""
    mat = materials_mod.get_material(material_key)
    links = resolve_note_links(conn, body.content, body.verse_links)
    return profile_notes_mod.add_note(
        conn,
        mat["profile_id"],
        user["id"],
        body.block_key,
        body.start,
        body.end,
        body.quote,
        body.content,
        verse_links=links,
        work_id=mat["work_id"],
        blocks=mat["blocks"],
        end_block_key=body.end_block_key,
    )


@app.patch("/api/v1/materials/{material_key}/notes/{note_id}")
def edit_material_note(
    material_key: str,
    note_id: str,
    body: ProfileNoteTextBody,
    user=Depends(require_user),
    conn=Depends(get_db),
):
    """作者编辑自己写在年谱/小说上的评论。"""
    mat = materials_mod.get_material(material_key)
    links = resolve_note_links(conn, body.content, body.verse_links)
    return profile_notes_mod.edit_note(
        conn,
        note_id,
        user["id"],
        body.content,
        verse_links=links,
        profile_id=mat["profile_id"],
        work_id=mat["work_id"],
    )


@app.delete("/api/v1/materials/{material_key}/notes/{note_id}", status_code=204)
def remove_material_note(
    material_key: str,
    note_id: str,
    user=Depends(require_user),
    conn=Depends(get_db),
):
    """作者删除自己写在年谱/小说上的评论。"""
    mat = materials_mod.get_material(material_key)
    profile_notes_mod.delete_note(
        conn, note_id, user["id"], profile_id=mat["profile_id"], work_id=mat["work_id"]
    )
    return Response(status_code=204)


@app.post("/api/v1/materials/{material_key}/notes/{note_id}/replies", status_code=201)
def reply_material_note(
    material_key: str,
    note_id: str,
    body: ProfileNoteTextBody,
    user=Depends(require_user),
    conn=Depends(get_db),
):
    """在年谱/小说的一条评论下回复，回复可再回复。"""
    mat = materials_mod.get_material(material_key)
    links = resolve_note_links(conn, body.content, body.verse_links)
    return profile_notes_mod.add_reply(
        conn,
        note_id,
        user["id"],
        body.content,
        verse_links=links,
        profile_id=mat["profile_id"],
        work_id=mat["work_id"],
    )


@app.get("/api/v1/readings")
def get_readings(
    poem_id: str = Query(..., min_length=1),
    limit: int = Query(default=100, ge=1, le=200),
    conn=Depends(get_db),
):
    """共读：按 poem_id 聚合所有公共树上围绕同一首诗的读者评论（匿名可用）。

    读者对同一首词各写的评论原本分散在不同树上，这里按诗聚到一起，
    形成「共读一首词」的视图；正文保持策展不变。
    """
    return readings_mod.poem_readings(conn, poem_id, limit=limit)


@app.post("/api/v1/verses/associate")
def associate_verses(body: AssociateBody):
    """意念匹配：想法里没有诗句也能联想到相关诗（词典规则，带 reason）。"""
    return associate_text(db_path(), body.text.strip(), limit=body.limit)


@app.post("/api/v1/trees", status_code=201)
def create_tree(
    body: TreeCreateBody,
    user=Depends(require_user),
    conn=Depends(get_db),
):
    root_verse_id = body.root_verse_id.strip()
    if not root_verse_id:
        if body.visibility != "public":
            raise ApiError("VALIDATION_ERROR", 400, "root_verse_id 必填")
        # v0.104.0 纯文字帖：不挂诗也能公开成帖；每帖一棵独立空根树，不复用自由想法树。
        tree_id = new_id("tre_")
        timestamp = now_iso()
        conn.execute(
            "INSERT INTO tree (id, owner_id, root_verse_id, poem_key, visibility, "
            "created_at, updated_at) VALUES (?, ?, '', '', 'public', ?, ?)",
            (tree_id, user["id"], timestamp, timestamp),
        )
        conn.commit()
        tree = conn.execute("SELECT * FROM tree WHERE id = ?", (tree_id,)).fetchone()
        data = serialize_tree(conn, tree, user["id"])
        data["nodes"] = []
        return data
    exists = conn.execute(
        "SELECT 1 FROM verse WHERE id = ?", (root_verse_id,)
    ).fetchone()
    if exists is None:
        raise ApiError(
            "VALIDATION_ERROR", 400, "root_verse_id 不存在", {"root_verse_id": root_verse_id}
        )
    key = poem_identity(conn, root_verse_id)
    # v0.87.0：一首诗 = 一棵树。公开树按诗的归一身份复用，选了另一句也不会再起新树。
    if body.visibility == "public":
        existing = conn.execute(
            "SELECT * FROM tree WHERE poem_key = ? AND visibility = 'public' "
            "ORDER BY created_at, id LIMIT 1",
            (key,),
        ).fetchone()
        if existing is not None:
            data = serialize_tree(conn, existing, user["id"])
            data["nodes"] = []
            return JSONResponse(status_code=200, content=data)

    tree_id = new_id("tre_")
    timestamp = now_iso()
    try:
        conn.execute(
            """
            INSERT INTO tree (id, owner_id, root_verse_id, poem_key, visibility, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (tree_id, user["id"], root_verse_id, key, body.visibility, timestamp, timestamp),
        )
        conn.commit()
    except sqlite3.IntegrityError:
        # 并发下另一请求先种下同一首诗，回查复用，绝不建第二棵公开树
        conn.rollback()
        existing = conn.execute(
            "SELECT * FROM tree WHERE poem_key = ? AND visibility = 'public' "
            "ORDER BY created_at, id LIMIT 1",
            (key,),
        ).fetchone()
        if existing is None:
            raise
        data = serialize_tree(conn, existing, user["id"])
        data["nodes"] = []
        return JSONResponse(status_code=200, content=data)
    tree = conn.execute("SELECT * FROM tree WHERE id = ?", (tree_id,)).fetchone()
    data = serialize_tree(conn, tree, user["id"])
    data["nodes"] = []
    return data


@app.post("/api/v1/trees/free")
def get_or_create_free_tree(
    user=Depends(require_user),
    conn=Depends(get_db),
):
    """v0.102.0：不挂诗的个人想法树。

    无命中且用户不选推荐时，想法不再强行挂到某首诗下；每个用户复用一棵
    私密空根树（root_verse_id=''、poem_key=''），节点 anchor 为空。
    私密且无诗，不进入公共树流、诗页统计与人物志。
    """
    existing = conn.execute(
        "SELECT * FROM tree WHERE owner_id = ? AND visibility = 'private' "
        "AND root_verse_id = '' AND poem_key = '' ORDER BY created_at, id LIMIT 1",
        (user["id"],),
    ).fetchone()
    if existing is None:
        tree_id = new_id("tre_")
        timestamp = now_iso()
        conn.execute(
            "INSERT INTO tree (id, owner_id, root_verse_id, poem_key, visibility, "
            "created_at, updated_at) VALUES (?, ?, '', '', 'private', ?, ?)",
            (tree_id, user["id"], timestamp, timestamp),
        )
        conn.commit()
        existing = conn.execute("SELECT * FROM tree WHERE id = ?", (tree_id,)).fetchone()
    data = serialize_tree(conn, existing, user["id"])
    data["nodes"] = []
    return data


@app.get("/api/v1/trees/{tree_id}")
def get_tree(
    tree_id: str,
    view: Literal["public", "owner"] = Query(default="public"),
    user=Depends(optional_user),
    conn=Depends(get_db),
):
    tree = conn.execute("SELECT * FROM tree WHERE id = ?", (tree_id,)).fetchone()
    if tree is None:
        raise ApiError("NOT_FOUND", 404, "树不存在")
    viewer_id = user["id"] if user else None
    if view == "owner" and viewer_id != tree["owner_id"]:
        raise ApiError("FORBIDDEN", 403, "仅树主可查看树主视图")
    data = serialize_tree(conn, tree, viewer_id)
    data["nodes"] = build_nodes(conn, tree, viewer_id, view)
    return data


# ---------- 接力 / 删除 / 折叠 ----------


def tree_or_404(conn, tree_id: str):
    tree = conn.execute("SELECT * FROM tree WHERE id = ?", (tree_id,)).fetchone()
    if tree is None:
        raise ApiError("NOT_FOUND", 404, "树不存在")
    return tree


def node_or_404(conn, node_id: str):
    node = conn.execute("SELECT * FROM node WHERE id = ?", (node_id,)).fetchone()
    if node is None:
        raise ApiError("NOT_FOUND", 404, "节点不存在")
    return node


def node_payload(conn, tree, viewer_id: str, node_id: str) -> dict:
    view = "owner" if viewer_id == tree["owner_id"] else "public"
    for item in build_nodes(conn, tree, viewer_id, view):
        if item["id"] == node_id:
            return item
    raise ApiError("INTERNAL", 500, "节点不可见")


def tree_summary(conn, tree, viewer_id: str) -> dict:
    stats = serialize_tree(conn, tree, viewer_id)["stats"]
    return {"id": tree["id"], "stats": stats, "updated_at": tree["updated_at"]}


_LINK_FIELDS = ("start", "end", "text", "verse_id", "poem_id", "dynasty", "author", "title", "content")


def sanitize_verse_links(conn, links: list[dict], content: str) -> list[dict]:
    """校验并规范化诗句关联注释：字段白名单、位置合法、verse_id 存在。"""
    clean: list[dict] = []
    for item in links or []:
        if not isinstance(item, dict):
            continue
        vid = str(item.get("verse_id") or "").strip()
        if not vid or conn.execute("SELECT 1 FROM verse WHERE id = ?", (vid,)).fetchone() is None:
            continue
        try:
            start = int(item.get("start", -1))
            end = int(item.get("end", -1))
        except (ValueError, TypeError):
            continue
        if not (0 <= start < end <= len(content)):
            continue
        link = {key: item.get(key, "") for key in _LINK_FIELDS if key not in ("start", "end")}
        link["start"], link["end"] = start, end
        # 顺序稳定：按出现位置排
        clean.append(link)
    clean.sort(key=lambda x: x["start"])
    return clean[:30]


def resolve_note_links(conn, content: str, links: list[dict] | None) -> list[dict]:
    """评论/回复的诗句关联，与站外节点统一：显式传参走同一套白名单校验。

    不传 verse_links 时仍自动 detect，兼容旧客户端与接口调用；传 [] 表示
    用户取消了全部关联，尊重其选择不再自动挂链。
    """
    body = content.strip()
    if links is None:
        index = VerseIndex(db_path())
        try:
            return index.detect(body, limit=6)
        finally:
            index.close()
    return sanitize_verse_links(conn, links, body)


def notify_for_node(conn, tree, parent, node_id, actor, content, timestamp):
    """新节点落地后，给树主与被回复者各生成一条通知（同一人同一节点只一条）。

    - 直接回复某节点：该节点作者收到 node_reply（优先）。
    - 在树上接力但非回复某节点：树主收到 tree_reply。
    - 树主本人若也是被回复者，以 node_reply 为准，避免重复。
    - 自己回复自己、自己给自己接力都不生成通知。
    """
    recipients: dict[str, str] = {}
    if parent is not None and parent["author_id"] != actor["id"]:
        recipients[parent["author_id"]] = "node_reply"
    if tree["owner_id"] != actor["id"] and tree["owner_id"] not in recipients:
        recipients[tree["owner_id"]] = "tree_reply"
    for recipient_id, kind in recipients.items():
        view = "owner" if recipient_id == tree["owner_id"] else "public"
        conn.execute(
            """
            INSERT OR IGNORE INTO notification
                (id, recipient_id, actor_id, tree_id, node_id, view, kind,
                 content, is_read, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
            """,
            (
                new_id("ntf_"), recipient_id, actor["id"], tree["id"], node_id,
                view, kind, content[:120], timestamp,
            ),
        )


@app.post("/api/v1/trees/{tree_id}/nodes")
def create_node(
    tree_id: str,
    body: NodeCreateBody,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    user=Depends(require_user),
    conn=Depends(get_db),
):
    tree = tree_or_404(conn, tree_id)
    if tree["visibility"] == "private" and user["id"] != tree["owner_id"]:
        raise ApiError("FORBIDDEN", 403, "私密树不接受外部接力")

    content = body.content.strip()
    if body.type == "note" and not 1 <= len(content) <= 2000:
        raise ApiError("VALIDATION_ERROR", 400, "笔记内容需为 1–2000 字")
    if body.type == "reference" and len(content) > 2000:
        raise ApiError("VALIDATION_ERROR", 400, "内容不能超过 2000 字")

    parent = None
    if body.parent_id:
        parent = conn.execute(
            "SELECT * FROM node WHERE id = ? AND tree_id = ?",
            (body.parent_id, tree_id),
        ).fetchone()
        if parent is None:
            raise ApiError(
                "VALIDATION_ERROR", 400, "parent_id 不属于该树",
                {"parent_id": body.parent_id},
            )
        if parent["status"] == "deleted":
            raise ApiError("VALIDATION_ERROR", 400, "parent_id 已删除")

    # v0.102.0：显式传空串 = 不挂诗；未传（None）才沿用父节点/树根。
    if body.anchor_verse_id is not None:
        anchor_verse_id = body.anchor_verse_id
    else:
        anchor_verse_id = parent["anchor_verse_id"] if parent else tree["root_verse_id"]
    if anchor_verse_id:
        anchor = conn.execute(
            "SELECT 1 FROM verse WHERE id = ?", (anchor_verse_id,)
        ).fetchone()
        if anchor is None:
            raise ApiError(
                "VALIDATION_ERROR", 400, "anchor_verse_id 不存在",
                {"anchor_verse_id": anchor_verse_id},
            )

    idem_key = body.client_token or idempotency_key
    if idem_key:
        existing = conn.execute(
            "SELECT * FROM node WHERE tree_id = ? AND client_token = ?",
            (tree_id, idem_key),
        ).fetchone()
        if existing is not None:
            tree = tree_or_404(conn, tree_id)
            return JSONResponse(
                status_code=200,
                content={
                    "node": node_payload(conn, tree, user["id"], existing["id"]),
                    "tree": tree_summary(conn, tree, user["id"]),
                },
            )

    node_id = new_id("nod_")
    timestamp = now_iso()
    verse_links = sanitize_verse_links(conn, body.verse_links, content)
    anchor_source = (body.anchor_source or "").strip()[:20]
    conn.execute(
        """
        INSERT INTO node (id, tree_id, parent_id, author_id, anchor_verse_id,
                          anchor_source, type, content, verse_links, status,
                          client_token, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'visible', ?, ?)
        """,
        (
            node_id,
            tree_id,
            body.parent_id,
            user["id"],
            anchor_verse_id,
            anchor_source,
            body.type,
            content,
            json.dumps(verse_links, ensure_ascii=False),
            idem_key,
            timestamp,
        ),
    )
    # 通知：给树主（接力）与被回复节点作者（回复）各记一条，幂等分支已提前返回。
    notify_for_node(conn, tree, parent, node_id, user, content, timestamp)
    conn.execute("UPDATE tree SET updated_at = ? WHERE id = ?", (timestamp, tree_id))
    conn.commit()
    tree = tree_or_404(conn, tree_id)
    return JSONResponse(
        status_code=201,
        content={
            "node": node_payload(conn, tree, user["id"], node_id),
            "tree": tree_summary(conn, tree, user["id"]),
        },
    )


@app.post("/api/v1/trees/{tree_id}/branches", status_code=201)
def create_branch(
    tree_id: str,
    body: BranchCreateBody,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    user=Depends(require_user),
    conn=Depends(get_db),
):
    """v0.87.0：选句写评论不再另起新树，改为在当前树内以所选句为锚点接力/回复。

    一首诗只对应一棵树；root_verse_id 决定本条接力的锚点与标红，
    不再决定树的归属。保留路由与 tree+node 返回结构以兼容前端。
    """
    tree = tree_or_404(conn, tree_id)
    if tree["visibility"] == "private" and user["id"] != tree["owner_id"]:
        raise ApiError("FORBIDDEN", 403, "私密树不接受外部接力")

    content = body.content.strip()
    if body.type == "note" and not 1 <= len(content) <= 2000:
        raise ApiError("VALIDATION_ERROR", 400, "笔记内容需为 1–2000 字")
    if body.type == "reference" and len(content) > 2000:
        raise ApiError("VALIDATION_ERROR", 400, "内容不能超过 2000 字")

    parent = None
    if body.parent_id:
        parent = conn.execute(
            "SELECT * FROM node WHERE id = ? AND tree_id = ?",
            (body.parent_id, tree_id),
        ).fetchone()
        if parent is None:
            raise ApiError("VALIDATION_ERROR", 400, "parent_id 不属于该树", {"parent_id": body.parent_id})
        if parent["status"] == "deleted":
            raise ApiError("VALIDATION_ERROR", 400, "parent_id 已删除")

    root_verse_id = body.root_verse_id.strip()
    if conn.execute("SELECT 1 FROM verse WHERE id = ?", (root_verse_id,)).fetchone() is None:
        raise ApiError("VALIDATION_ERROR", 400, "root_verse_id 不存在", {"root_verse_id": root_verse_id})

    anchor_verse_id = body.anchor_verse_id or root_verse_id
    if conn.execute("SELECT 1 FROM verse WHERE id = ?", (anchor_verse_id,)).fetchone() is None:
        raise ApiError("VALIDATION_ERROR", 400, "anchor_verse_id 不存在", {"anchor_verse_id": anchor_verse_id})

    idem_key = body.client_token or idempotency_key
    if idem_key:
        existing = conn.execute(
            "SELECT * FROM node WHERE tree_id = ? AND client_token = ?",
            (tree_id, idem_key),
        ).fetchone()
        if existing is not None:
            return JSONResponse(
                status_code=200,
                content={
                    "tree": serialize_tree(conn, tree, user["id"]),
                    "node": node_payload(conn, tree, user["id"], existing["id"]),
                },
            )

    node_id = new_id("nod_")
    timestamp = now_iso()
    verse_links = sanitize_verse_links(conn, body.verse_links, content)
    conn.execute(
        """
        INSERT INTO node (id, tree_id, parent_id, author_id, anchor_verse_id,
                          type, content, verse_links, status, client_token, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'visible', ?, ?)
        """,
        (
            node_id, tree_id, body.parent_id, user["id"], anchor_verse_id,
            body.type, content, json.dumps(verse_links, ensure_ascii=False), idem_key, timestamp,
        ),
    )
    notify_for_node(conn, tree, parent, node_id, user, content, timestamp)
    conn.execute("UPDATE tree SET updated_at = ? WHERE id = ?", (timestamp, tree_id))
    conn.commit()
    return JSONResponse(
        status_code=201,
        content={
            "tree": serialize_tree(conn, tree, user["id"]),
            "node": node_payload(conn, tree, user["id"], node_id),
        },
    )


@app.patch("/api/v1/nodes/{node_id}")
def update_node(
    node_id: str,
    body: NodePatchBody,
    user=Depends(require_user),
    conn=Depends(get_db),
):
    """编辑自己的接力：仅可改正文与文字内诗句关联，类型/锚点/父节点不变。"""
    node = node_or_404(conn, node_id)
    if node["status"] == "deleted":
        raise ApiError("CONFLICT", 409, "节点已删除")
    if node["author_id"] != user["id"]:
        raise ApiError("FORBIDDEN", 403, "只能编辑自己的节点")

    content = body.content.strip()
    if node["type"] == "note" and not 1 <= len(content) <= 2000:
        raise ApiError("VALIDATION_ERROR", 400, "笔记内容需为 1–2000 字")
    if node["type"] == "reference" and len(content) > 2000:
        raise ApiError("VALIDATION_ERROR", 400, "内容不能超过 2000 字")

    verse_links = sanitize_verse_links(conn, body.verse_links, content)
    timestamp = now_iso()
    conn.execute(
        "UPDATE node SET content = ?, verse_links = ? WHERE id = ?",
        (content, json.dumps(verse_links, ensure_ascii=False), node_id),
    )
    conn.execute("UPDATE tree SET updated_at = ? WHERE id = ?", (timestamp, node["tree_id"]))
    conn.commit()
    tree = tree_or_404(conn, node["tree_id"])
    return {
        "node": node_payload(conn, tree, user["id"], node_id),
        "tree": tree_summary(conn, tree, user["id"]),
    }


@app.delete("/api/v1/nodes/{node_id}", status_code=204)
def delete_node(
    node_id: str,
    user=Depends(require_user),
    conn=Depends(get_db),
):
    node = node_or_404(conn, node_id)
    if node["status"] == "deleted":
        raise ApiError("CONFLICT", 409, "节点已删除")
    if node["author_id"] != user["id"]:
        raise ApiError("FORBIDDEN", 403, "只能删除自己的节点")
    timestamp = now_iso()
    conn.execute("UPDATE node SET status = 'deleted' WHERE id = ?", (node_id,))
    conn.execute(
        "UPDATE tree SET updated_at = ? WHERE id = ?", (timestamp, node["tree_id"])
    )
    conn.commit()
    return Response(status_code=204)


def fold_node(conn, node_id: str, user: dict, hide: bool) -> dict:
    node = node_or_404(conn, node_id)
    tree = tree_or_404(conn, node["tree_id"])
    if user["id"] != tree["owner_id"]:
        raise ApiError("FORBIDDEN", 403, "仅树主可折叠或展开节点")
    if node["author_id"] == tree["owner_id"]:
        raise ApiError("VALIDATION_ERROR", 400, "树主请删除自己的节点")
    if node["status"] == "deleted":
        raise ApiError("CONFLICT", 409, "节点已删除")
    target = "hidden_by_owner" if hide else "visible"
    if node["status"] != target:
        conn.execute(
            "UPDATE node SET status = ? WHERE id = ?", (target, node_id)
        )
        conn.execute(
            "UPDATE tree SET updated_at = ? WHERE id = ?",
            (now_iso(), tree["id"]),
        )
        conn.commit()
        tree = tree_or_404(conn, tree["id"])
    payload = node_payload(conn, tree, user["id"], node_id)
    return {
        "id": payload["id"],
        "status": payload["status"],
        "folded": payload["folded"],
        "has_lifted_descendants": payload["has_lifted_descendants"],
    }


@app.post("/api/v1/nodes/{node_id}/hide")
def hide_node(
    node_id: str,
    user=Depends(require_user),
    conn=Depends(get_db),
):
    return fold_node(conn, node_id, user, hide=True)


@app.post("/api/v1/nodes/{node_id}/unhide")
def unhide_node(
    node_id: str,
    user=Depends(require_user),
    conn=Depends(get_db),
):
    return fold_node(conn, node_id, user, hide=False)


@app.patch("/api/v1/trees/{tree_id}")
def update_tree(
    tree_id: str,
    body: TreePatchBody,
    user=Depends(require_user),
    conn=Depends(get_db),
):
    tree = tree_or_404(conn, tree_id)
    if user["id"] != tree["owner_id"]:
        raise ApiError("FORBIDDEN", 403, "仅树主可切换可见性")
    if not tree["root_verse_id"] and body.visibility == "public":
        raise ApiError("VALIDATION_ERROR", 400, "不挂诗的想法不能公开")
    conn.execute(
        "UPDATE tree SET visibility = ?, updated_at = ? WHERE id = ?",
        (body.visibility, now_iso(), tree_id),
    )
    conn.commit()
    tree = tree_or_404(conn, tree_id)
    return serialize_tree(conn, tree, user["id"])


# ---------- 通知 ----------


def notification_item(conn, row) -> dict:
    actor = fetch_user(conn, row["actor_id"]) or {"id": row["actor_id"], "nickname": "诗友"}
    # 取树的根诗句/诗名，供列表展示「在《诗名》树上接力」。
    tree = conn.execute("SELECT * FROM tree WHERE id = ?", (row["tree_id"],)).fetchone()
    root_title = ""
    root_line = ""
    if tree is not None:
        verse = fetch_verse(conn, tree["root_verse_id"])
        if verse is not None:
            root_title = verse["title"] or ""
            root_line = verse["content"] or ""
    return {
        "id": row["id"],
        "kind": row["kind"],
        "actor": {"id": actor["id"], "nickname": actor["nickname"]},
        "tree_id": row["tree_id"],
        "node_id": row["node_id"],
        "view": row["view"],
        "content": row["content"],
        "root_title": root_title,
        "root_line": root_line,
        "is_read": bool(row["is_read"]),
        "created_at": row["created_at"],
    }


@app.get("/api/v1/notifications")
def list_notifications(
    limit: int = Query(default=30, ge=1, le=100),
    user=Depends(require_user),
    conn=Depends(get_db),
):
    rows = conn.execute(
        "SELECT * FROM notification WHERE recipient_id = ? "
        "ORDER BY created_at DESC LIMIT ?",
        (user["id"], min(limit, 100)),
    ).fetchall()
    unread = conn.execute(
        "SELECT COUNT(*) FROM notification WHERE recipient_id = ? AND is_read = 0",
        (user["id"],),
    ).fetchone()[0]
    return {
        "items": [notification_item(conn, row) for row in rows],
        "unread_count": unread,
    }


@app.get("/api/v1/notifications/unread-count")
def unread_count(
    user=Depends(require_user),
    conn=Depends(get_db),
):
    count = conn.execute(
        "SELECT COUNT(*) FROM notification WHERE recipient_id = ? AND is_read = 0",
        (user["id"],),
    ).fetchone()[0]
    return {"count": count}


class NotificationReadBody(BaseModel):
    ids: list[str] | None = None
    all: bool = False


@app.post("/api/v1/notifications/read")
def mark_notifications_read(
    body: NotificationReadBody,
    user=Depends(require_user),
    conn=Depends(get_db),
):
    if body.all:
        conn.execute(
            "UPDATE notification SET is_read = 1 WHERE recipient_id = ?",
            (user["id"],),
        )
    elif body.ids:
        placeholders = ",".join("?" for _ in body.ids)
        conn.execute(
            f"UPDATE notification SET is_read = 1 "
            f"WHERE recipient_id = ? AND id IN ({placeholders})",
            [user["id"], *body.ids],
        )
    conn.commit()
    count = conn.execute(
        "SELECT COUNT(*) FROM notification WHERE recipient_id = ? AND is_read = 0",
        (user["id"],),
    ).fetchone()[0]
    return {"ok": True, "unread_count": count}


# ---------- 手账 ----------


@app.get("/api/v1/me/discussions")
def my_discussions_endpoint(
    user=Depends(require_user),
    conn=Depends(get_db),
):
    """v0.104.0 讨论广场「我参与的」：我发的帖（公开帖 + 仅自己可见想法）与我的回复。"""
    return my_discussions(conn, user["id"])


@app.get("/api/v1/me/conversations")
def my_conversations_endpoint(
    user=Depends(require_user),
    conn=Depends(get_db),
):
    """讨论页「我的」：按对话（树）去重，一场对话只列一次，合并我发的帖与我的回复。"""
    return my_conversations(conn, user["id"])


@app.get("/api/v1/discover/stream")
def discover_stream_endpoint(conn=Depends(get_db)):
    """讨论页「最近」：公开树上的全部可见节点按时间混排（匿名可用）。"""
    return discover_stream(conn)


@app.get("/api/v1/stars/ids")
def star_ids_endpoint(
    user=Depends(require_user),
    conn=Depends(get_db),
):
    """我的星标 id 集合，供前端渲染星标态。"""
    return star_ids(conn, user["id"])


@app.get("/api/v1/stars")
def my_stars_endpoint(
    user=Depends(require_user),
    conn=Depends(get_db),
):
    """我的收藏：作者 / 诗句 / 评论，按加星时间倒序带摘要。"""
    return my_stars(conn, user["id"])


@app.post("/api/v1/stars")
def add_star_endpoint(
    body: dict,
    user=Depends(require_user),
    conn=Depends(get_db),
):
    """加星标（幂等）。"""
    return add_star(conn, user["id"], body.get("kind", ""), body.get("target_id", ""))


@app.delete("/api/v1/stars/{kind}/{target_id}")
def remove_star_endpoint(
    kind: str,
    target_id: str,
    user=Depends(require_user),
    conn=Depends(get_db),
):
    """取消星标。"""
    return remove_star(conn, user["id"], kind, target_id)


@app.get("/api/v1/me/trees")
def list_my_trees(
    sort: Literal["active", "created"] = Query(default="active"),
    visibility: Literal["public", "private"] | None = Query(default=None),
    limit: int = Query(default=20, ge=1),
    cursor: str | None = Query(default=None),
    user=Depends(require_user),
    conn=Depends(get_db),
):
    limit = min(limit, 100)
    sort_column = "updated_at" if sort == "active" else "created_at"
    conditions = ["owner_id = ?"]
    params: list = [user["id"]]
    if visibility:
        conditions.append("visibility = ?")
        params.append(visibility)
    if cursor:
        try:
            sort_value, item_id = decode_cursor(cursor)
        except ValueError:
            raise ApiError(
                "VALIDATION_ERROR", 400, "cursor 无效", {"cursor": cursor}
            )
        conditions.append(
            f"({sort_column} < ? OR ({sort_column} = ? AND id < ?))"
        )
        params.extend([sort_value, sort_value, item_id])

    rows = conn.execute(
        f"""
        SELECT * FROM tree
        WHERE {' AND '.join(conditions)}
        ORDER BY {sort_column} DESC, id DESC
        LIMIT ?
        """,
        (*params, limit + 1),
    ).fetchall()
    page = rows[:limit]
    next_cursor = None
    if len(rows) > limit and page:
        last = page[-1]
        next_cursor = encode_cursor(last[sort_column], last["id"])
    # v0.92.0：隐私页面向用户展示「我写的评论」，附上本人在该树下的首条可见评论正文。
    items = []
    for tree in page:
        data = serialize_tree(conn, tree, user["id"])
        note = conn.execute(
            "SELECT content FROM node WHERE tree_id = ? AND author_id = ? "
            "AND status = 'visible' AND content != '' ORDER BY created_at, id LIMIT 1",
            (tree["id"], user["id"]),
        ).fetchone()
        data["note"] = note["content"] if note else ""
        items.append(data)
    return {
        "items": items,
        "next_cursor": next_cursor,
    }


@app.get("/api/v1/public/trees")
def list_public_trees(
    limit: int = Query(default=100, ge=1, le=100),
    conn=Depends(get_db),
):
    """发现页：列出全部公共树，按最近活跃降序（匿名可用）。"""
    rows = conn.execute(
        "SELECT * FROM tree WHERE visibility = 'public'"
    ).fetchall()
    items = []
    for tree in rows:
        stats = public_stats(conn, tree)
        verse = fetch_verse(conn, tree["root_verse_id"])
        owner = fetch_user(conn, tree["owner_id"])
        items.append(
            {
                "tree_id": tree["id"],
                "owner": {
                    "id": tree["owner_id"],
                    "nickname": owner["nickname"] if owner else "匿名",
                },
                "root": {
                    "verse_id": tree["root_verse_id"],
                    "author": verse["author"] if verse else "",
                    "title": verse["title"] if verse else "",
                    "content": verse["content"] if verse else "",
                    "paragraphs": verse["paragraphs"] if verse else [],
                },
                "public_nodes": stats["public_nodes"],
                "participants": stats["participants"],
                "last_active_at": stats["last_active_at"],
                "created_at": tree["created_at"],
            }
        )
    items.sort(key=lambda x: (x["last_active_at"] or "", x["tree_id"]), reverse=True)
    return {"items": items[:limit], "total": len(items)}


@app.get("/api/v1/discover/feed")
def discover_feed_endpoint(conn=Depends(get_db)):
    """发现页聚合：今日一树、动人一评、全部公共树、按意象逛（匿名可用）。

    当天尚未结算主题时顺带结算，保证跨天不用重启也能刷新意象入口。
    """
    if latest_settled_date(conn) != utc_today():
        settle_daily()
    return discover_feed(conn)


@app.get("/api/v1/discover/topics")
def discover_topics(
    user: dict | None = Depends(optional_user),
    conn=Depends(get_db),
):
    """讨论广场「待续话题」：公开树上的真实提问，按最近有人接话排序（匿名可用）。

    问题、回答诗句与接话全部来自真实 node / verse，私密树不进广场。
    """
    _echo_guard()
    data = echo_mod.pending_for_user(conn, user)
    items = [
        {
            "id": p["id"],
            "question_node_id": p["question_node_id"],
            "tree_id": p["tree_id"],
            "short": p["short"],
            "question": p["question"],
            "asker": p["asker"],
            "date": p["date"],
            "answers": p["answers"],
            "replies": p["replies"],
            "can_answer": p["can_answer"],
        }
        for p in data["items"]
        if not p["private_tree"]
    ]
    items.sort(key=lambda p: (len(p["replies"]), p["date"]), reverse=True)
    return {
        "items": items,
        "total": len(items),
        "answered": sum(1 for p in items if p["replies"]),
    }


# ---------- 主题 / 日榜 ----------


def settlement_date_or_400(conn, date: str | None) -> str | None:
    if date is not None:
        try:
            return normalize_date(date)
        except ValueError:
            raise ApiError(
                "VALIDATION_ERROR", 400, "date 需为 YYYY-MM-DD", {"date": date}
            )
    return latest_settled_date(conn)


@app.get("/api/v1/themes")
def list_themes(
    date: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1),
    cursor: str | None = Query(default=None),
    conn=Depends(get_db),
):
    limit = min(limit, 100)
    target = settlement_date_or_400(conn, date)
    if target is None:
        return {"date": None, "settled_at": None, "items": [], "next_cursor": None}
    try:
        items, next_cursor = theme_page(conn, target, limit, cursor)
    except ValueError:
        raise ApiError("VALIDATION_ERROR", 400, "cursor 无效", {"cursor": cursor})
    return {
        "date": target,
        "settled_at": settled_at_for(conn, target),
        "items": items,
        "next_cursor": next_cursor,
    }


@app.get("/api/v1/themes/{theme_id}")
def get_theme(theme_id: str, conn=Depends(get_db)):
    data = theme_detail(conn, theme_id)
    if data is None:
        raise ApiError("NOT_FOUND", 404, "主题不存在")
    return data


@app.get("/api/v1/rank/daily")
def daily_rank(
    date: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1),
    cursor: str | None = Query(default=None),
    conn=Depends(get_db),
):
    limit = min(limit, 100)
    target = settlement_date_or_400(conn, date)
    if target is None:
        return {"date": None, "settled_at": None, "items": [], "next_cursor": None}
    try:
        items, next_cursor = rank_page(conn, target, limit, cursor)
    except ValueError:
        raise ApiError("VALIDATION_ERROR", 400, "cursor 无效", {"cursor": cursor})
    return {
        "date": target,
        "settled_at": settled_at_for(conn, target),
        "items": items,
        "next_cursor": next_cursor,
    }


# ---------- 用户反馈与管理后台 ----------


def client_ip(request: Request) -> str:
    """取客户端 IP 做限速：经反代时优先 X-Forwarded-For 第一段，直连时用对端地址。"""
    forwarded = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
    if forwarded:
        return forwarded
    return request.client.host if request.client else ""


def require_admin(x_admin_token: str | None = Header(default=None, alias="X-Admin-Token")) -> None:
    """管理接口统一校验：必须先配置管理口令，并带有效的管理令牌。"""
    if not admin_mod.admin_enabled():
        raise ApiError("FORBIDDEN", 403, "管理后台未开启（未配置管理口令）")
    if not admin_mod.verify_admin_token(x_admin_token):
        raise ApiError("UNAUTHORIZED", 401, "管理口令无效或已过期")


@app.post("/api/v1/feedback")
def submit_feedback(
    body: FeedbackBody,
    request: Request,
    user: dict | None = Depends(optional_user),
    conn=Depends(get_db),
):
    """用户反馈：登录与未登录都可提交；登录用户自动带上昵称与手机号。"""
    ip = client_ip(request)
    wait = admin_mod.feedback_wait_seconds(ip)
    if wait:
        raise ApiError("RATE_LIMITED", 429, f"提交太频繁，请 {wait} 秒后再试")
    try:
        saved = admin_mod.create_feedback(conn, user, body.content, body.contact, body.page)
    except ValueError as exc:
        raise ApiError("VALIDATION_ERROR", 400, str(exc))
    admin_mod.record_feedback_hit(ip)
    return {"ok": True, **saved}


@app.post("/api/v1/me/ping")
def me_ping(user: dict = Depends(require_user), conn=Depends(get_db)):
    """应用打开时上报活跃（每日去重），并刷新最后活跃时间。"""
    admin_mod.touch_activity(conn, user["id"])
    return {"ok": True}


def _echo_guard() -> None:
    if not echo_mod.enabled():
        raise ApiError("NOT_FOUND", 404, "回响未开启")


@app.get("/api/v1/me/pending")
def me_pending(user: dict = Depends(require_user), conn=Depends(get_db)):
    """待续主轴：本人及公开树上的真实提问、人工核对答案与接上的回答。"""
    _echo_guard()
    return echo_mod.pending_for_user(conn, user)


@app.get("/api/v1/me/echo")
def me_echo(day: str = Query(default=""), user: dict = Depends(require_user), conn=Depends(get_db)):
    """辅线：当日一条「旧句回响」＋其中引用句。"""
    _echo_guard()
    return echo_mod.echo_for_user(conn, user["id"], day)


@app.get("/api/v1/me/links")
def me_links(
    verse_id: str = Query(default=""),
    node_id: str = Query(default=""),
    user: dict = Depends(require_user),
    conn=Depends(get_db),
):
    """辅线：用户亲手写的诗句联想边。"""
    _echo_guard()
    return echo_mod.link_groups_for_user(conn, user["id"], verse_id, node_id)


@app.get("/api/v1/me/taste")
def me_taste(user: dict = Depends(require_user), conn=Depends(get_db)):
    """辅线：兴趣地图，全部来自自己的树与回复。"""
    _echo_guard()
    return echo_mod.taste_for_user(conn, user["id"])


@app.get("/api/v1/echo/pending")
def echo_pending(
    tree_id: str = Query(default=""),
    user: dict | None = Depends(optional_user),
    conn=Depends(get_db),
):
    """新用户／未登录可用：公开树上可接的待续问题；tree_id 用于树下入口。"""
    _echo_guard()
    data = echo_mod.pending_for_user(conn, user, tree_id)
    items = [p for p in data["items"] if not p["private_tree"]]
    return {
        "items": items,
        "total": len(items),
        "answered": sum(1 for p in items if p["replies"]),
    }


@app.get("/api/v1/echo/first")
def echo_first(
    request: Request,
    q: str = Query(default=""),
    user: dict | None = Depends(optional_user),
    conn=Depends(get_db),
):
    """新用户「自己写一句」：1 句古人＋1 条真人旧话，找不到就诚实说空。"""
    _echo_guard()
    ip = client_ip(request)
    wait = echo_mod.echo_wait_seconds(ip)
    if wait:
        raise ApiError("RATE_LIMITED", 429, f"查询太频繁，请 {wait} 秒后再试")
    result = echo_mod.first_echo(conn, q, (user or {}).get("id", ""))
    echo_mod.record_echo_hit(ip)
    return result


@app.post("/api/v1/admin/login")
def admin_login(body: AdminLoginBody, request: Request):
    """管理口令登录：成功返回管理令牌（12 小时有效），失败按 IP 限速。"""
    if not admin_mod.admin_enabled():
        raise ApiError("FORBIDDEN", 403, "管理后台未开启（未配置管理口令）")
    ip = client_ip(request)
    wait = admin_mod.login_wait_seconds(ip)
    if wait:
        raise ApiError("RATE_LIMITED", 429, f"尝试次数过多，请 {wait} 秒后再试")
    expected = admin_mod.admin_password() or ""
    if not hmac.compare_digest(body.password or "", expected):
        admin_mod.record_login_failure(ip)
        raise ApiError("UNAUTHORIZED", 401, "管理口令不对")
    admin_mod.clear_login_failures(ip)
    token, expires_at = admin_mod.make_admin_token()
    return {"token": token, "expires_at": expires_at}


@app.get("/api/v1/admin/overview")
def admin_overview(conn=Depends(get_db), _=Depends(require_admin)):
    """后台概览：用户数、活跃、内容与反馈计数。"""
    return admin_mod.overview(conn)


@app.get("/api/v1/admin/users")
def admin_users(
    q: str = Query(default=""),
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    conn=Depends(get_db),
    _=Depends(require_admin),
):
    """后台用户列表：昵称/手机号搜索 + 每人发帖、回复、划线、订阅计数。"""
    return admin_mod.list_users(conn, q, limit, offset)


@app.get("/api/v1/admin/feedback")
def admin_feedback(
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    conn=Depends(get_db),
    _=Depends(require_admin),
):
    """后台反馈列表：最新在前，附未读总数。"""
    return admin_mod.list_feedback(conn, limit, offset)


@app.post("/api/v1/admin/feedback/{feedback_id}/status")
def admin_feedback_status(
    feedback_id: str,
    body: FeedbackStatusBody,
    conn=Depends(get_db),
    _=Depends(require_admin),
):
    try:
        return admin_mod.set_feedback_status(conn, feedback_id, body.read)
    except LookupError:
        raise ApiError("NOT_FOUND", 404, "反馈不存在")
