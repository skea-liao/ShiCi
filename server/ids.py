"""ULID 与 UTC 时间戳工具。

ULID 可按时间排序，契约中的 user / tree / node ID 均使用它。
"""

from __future__ import annotations

import os
import time
from datetime import datetime, timezone

_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def _encode(value: int, length: int) -> str:
    chars = []
    for _ in range(length):
        chars.append(_ALPHABET[value & 31])
        value >>= 5
    return "".join(reversed(chars))


def new_id(prefix: str) -> str:
    """生成 `<prefix><26 位 ULID>`，例如 `tre_01J...`。"""
    milliseconds = int(time.time() * 1000)
    randomness = int.from_bytes(os.urandom(10), "big")
    return f"{prefix}{_encode(milliseconds, 10)}{_encode(randomness, 16)}"


def now_iso() -> str:
    """RFC 3339 UTC 时间戳，保留微秒以保证排序稳定。"""
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="microseconds")
        .replace("+00:00", "Z")
    )
