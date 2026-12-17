"""开发态鉴权：`Bearer dev_<user_id>`。

token 来源按优先级：Authorization 头 -> query 参数 `token` -> Cookie `shici_token`。
后两者用于兼容会覆盖 Authorization 头的反向代理 / 发布网关。
"""

from __future__ import annotations

import os

from fastapi import Cookie, Depends, Header, Query

from server.db import fetch_user, get_db
from server.errors import ApiError


def dev_auth_enabled() -> bool:
    return os.environ.get("DEV_AUTH") == "1"


def _extract_token(
    authorization: str | None,
    token_query: str | None,
    token_cookie: str | None,
) -> str | None:
    """从多个来源解析出裸 token 字符串。"""
    # 1) Authorization: Bearer <token>
    if authorization:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() == "bearer" and token.startswith("dev_"):
            return token
        # 头存在但不是 dev_ token（例如被网关替换为平台 token）：
        # 不在此报错，继续尝试 query / cookie。
    # 2) ?token=dev_xxx
    if token_query and token_query.startswith("dev_"):
        return token_query
    # 3) Cookie: shici_token=dev_xxx
    if token_cookie and token_cookie.startswith("dev_"):
        return token_cookie
    # 有头但都不是合法 dev_ token，且没有其它来源 -> 无效
    if authorization and not (token_query or token_cookie):
        raise ApiError("UNAUTHORIZED", 401, "token 无效")
    return None


def resolve_token(
    conn,
    authorization: str | None,
    token_query: str | None = None,
    token_cookie: str | None = None,
) -> dict | None:
    token = _extract_token(authorization, token_query, token_cookie)
    if token is None:
        return None
    user = fetch_user(conn, token[4:])
    if user is None:
        raise ApiError("UNAUTHORIZED", 401, "token 无效")
    return user


def optional_user(
    authorization: str | None = Header(default=None),
    token_query: str | None = Query(default=None, alias="token"),
    token_cookie: str | None = Cookie(default=None, alias="shici_token"),
    conn=Depends(get_db),
) -> dict | None:
    """没有凭证视为匿名访客；有凭证但无效则 401。"""
    return resolve_token(conn, authorization, token_query, token_cookie)


def require_user(user: dict | None = Depends(optional_user)) -> dict:
    if user is None:
        raise ApiError("UNAUTHORIZED", 401, "请先登录")
    return user
