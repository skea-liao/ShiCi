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
    # 头存在但不是合法 dev_ token，也没有 query/cookie 兜底：
    # 多半是发布网关注入的平台头（非本应用的凭证）。此时降级为匿名，
    # 让 discover / get_tree 等匿名端点可用；需登录端点经 require_user 仍会 401。
    # 注意：真正形状为 dev_xxx 但用户不存在的 token，仍在 resolve_token 里判 401。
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
