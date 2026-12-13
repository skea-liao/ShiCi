"""开发态鉴权：`Authorization: Bearer dev_<user_id>`。"""

from __future__ import annotations

import os

from fastapi import Depends, Header

from server.db import fetch_user, get_db
from server.errors import ApiError


def dev_auth_enabled() -> bool:
    return os.environ.get("DEV_AUTH") == "1"


def resolve_token(conn, authorization: str | None) -> dict | None:
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.startswith("dev_"):
        raise ApiError("UNAUTHORIZED", 401, "token 无效")
    user = fetch_user(conn, token[4:])
    if user is None:
        raise ApiError("UNAUTHORIZED", 401, "token 无效")
    return user


def optional_user(
    authorization: str | None = Header(default=None),
    conn=Depends(get_db),
) -> dict | None:
    """没有 Authorization 头视为匿名访客；有头但无效则 401。"""
    return resolve_token(conn, authorization)


def require_user(user: dict | None = Depends(optional_user)) -> dict:
    if user is None:
        raise ApiError("UNAUTHORIZED", 401, "请先登录")
    return user
