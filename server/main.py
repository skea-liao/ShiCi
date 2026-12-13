"""诗词互联 · 最小可运行后端（里程碑 v0.3.0）。

实现 docs/API.md 中的 health、诗句检索、建树、树页四个接口，
以及开发态登录（DEV_AUTH=1 时开放）。可见祖先链在读取时实时计算。
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, Query
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from scripts.poetry_search import VerseIndex
from server.auth import dev_auth_enabled, optional_user, require_user
from server.db import connect, db_path, get_db, init_schema
from server.errors import ApiError
from server.ids import new_id, now_iso
from server.trees import build_nodes, serialize_tree

VERSION_FILE = Path(__file__).resolve().parent.parent / "VERSION"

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
    conn = connect()
    try:
        init_schema(conn)
    finally:
        conn.close()
    yield


app = FastAPI(title="诗词互联 API", version=app_version(), lifespan=lifespan)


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
async def handle_unexpected_error(_request, _exc: Exception):
    return error_response(500, "INTERNAL", "服务端异常")


# ---------- 请求体 ----------


class LoginBody(BaseModel):
    nickname: str


class TreeCreateBody(BaseModel):
    root_verse_id: str
    visibility: Literal["public", "private"] = "public"


# ---------- 系统 ----------


@app.get("/api/v1/health")
def health(conn=Depends(get_db)):
    poems = conn.execute("SELECT COUNT(*) FROM poem").fetchone()[0]
    verses = conn.execute("SELECT COUNT(*) FROM verse").fetchone()[0]
    return {
        "status": "ok",
        "version": app_version(),
        "db": {"poems": poems, "verses": verses},
        "settled_date": None,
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
    return {"token": f"dev_{user_id}", "user": {"id": user_id, "nickname": nickname}}


# ---------- 诗库 ----------


@app.get("/api/v1/verses/search")
def search_verses(
    q: str | None = Query(default=None),
    limit: int = Query(default=10, ge=1),
    fuzzy: bool = Query(default=True),
    include: str | None = Query(default=None),
):
    if not q or not q.strip():
        raise ApiError("VALIDATION_ERROR", 400, "q 不能为空")
    limit = min(limit, 50)
    index = VerseIndex(db_path())
    try:
        results = index.search(q.strip(), limit=limit, fuzzy=fuzzy)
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
                item["poem"] = (
                    {"poem_id": poem["poem_id"], "paragraphs": poem["paragraphs"]}
                    if poem
                    else None
                )
            items.append(item)
    finally:
        index.close()
    return {"items": items, "next_cursor": None}


# ---------- 建树 / 树页 ----------


@app.post("/api/v1/trees", status_code=201)
def create_tree(
    body: TreeCreateBody,
    user=Depends(require_user),
    conn=Depends(get_db),
):
    root_verse_id = body.root_verse_id.strip()
    if not root_verse_id:
        raise ApiError("VALIDATION_ERROR", 400, "root_verse_id 必填")
    exists = conn.execute(
        "SELECT 1 FROM verse WHERE id = ?", (root_verse_id,)
    ).fetchone()
    if exists is None:
        raise ApiError(
            "VALIDATION_ERROR", 400, "root_verse_id 不存在", {"root_verse_id": root_verse_id}
        )
    tree_id = new_id("tre_")
    timestamp = now_iso()
    conn.execute(
        """
        INSERT INTO tree (id, owner_id, root_verse_id, visibility, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (tree_id, user["id"], root_verse_id, body.visibility, timestamp, timestamp),
    )
    conn.commit()
    tree = conn.execute("SELECT * FROM tree WHERE id = ?", (tree_id,)).fetchone()
    data = serialize_tree(conn, tree, user["id"])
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
