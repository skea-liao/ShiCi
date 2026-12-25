"""账号体系：手机号 + 密码。

密码用标准库 PBKDF2-HMAC-SHA256 加盐哈希，不引入额外依赖。
手机号是唯一身份；登录令牌由 server.auth.make_token 签发（v0.76.0 起为 HMAC 签名）。
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets

# 中国大陆手机号；放宽到 1 开头 11 位，兼顾测试与虚拟号段。
PHONE_RE = re.compile(r"^1\d{10}$")
PBKDF2_ROUNDS = 100_000


def normalize_phone(phone: str) -> str:
    value = (phone or "").strip()
    if not PHONE_RE.match(value):
        raise ValueError("手机号需为 11 位数字，且以 1 开头")
    return value


def validate_password(password: str) -> str:
    value = password or ""
    if len(value) < 6 or len(value) > 64:
        raise ValueError("密码长度需在 6–64 位之间")
    return value


def hash_password(password: str, salt: bytes | None = None) -> tuple[str, str]:
    """返回 (salt_hex, hash_hex)。"""
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PBKDF2_ROUNDS
    )
    return salt.hex(), digest.hex()


def verify_password(password: str, salt_hex: str, hash_hex: str) -> bool:
    try:
        salt = bytes.fromhex(salt_hex)
    except (ValueError, TypeError):
        return False
    _, candidate = hash_password(password, salt)
    return hmac.compare_digest(candidate, hash_hex)
