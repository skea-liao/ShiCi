"""游标分页工具。

游标对客户端不透明，内部为 `base64(<排序键>|<id>)`，见 docs/API.md §1.4。
"""

from __future__ import annotations

import base64
import binascii


def encode_cursor(sort_value: str, item_id: str) -> str:
    raw = f"{sort_value}|{item_id}".encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_cursor(cursor: str) -> tuple[str, str]:
    padding = "=" * (-len(cursor) % 4)
    try:
        raw = base64.urlsafe_b64decode(cursor + padding).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError, ValueError) as exc:
        raise ValueError("invalid cursor") from exc
    sort_value, sep, item_id = raw.rpartition("|")
    if not sep or not sort_value or not item_id:
        raise ValueError("invalid cursor")
    return sort_value, item_id
