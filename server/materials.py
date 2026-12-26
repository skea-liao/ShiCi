"""人物志静态素材（年谱 / 小说等）的可批注段落目录与评论域映射。

和策展长文、共建作品共用 profile_note 表与同一套锚点规则：
- 长文：profile_id + work_id='' + block_key=intro:0 / s0:b1 / outro:0
- 共建作品：profile_id + work_id=<作品ID> + block_key=p0 / p1 …
- 静态素材：profile_id + work_id='mat:<material_key>' + block_key=b0 / b1 …
所以编辑、删除、相互回复、回复再回复、划选高亮与评论弹层全部复用同一套实现。

block_key 按素材 HTML 中 <p> 的出现顺序编号，后端与前端同口径；
写入评论时校验 block_key 与 quote 确属该段，杜绝伪造锚点。
"""

from __future__ import annotations

from functools import lru_cache
from html.parser import HTMLParser
from pathlib import Path

from server.errors import ApiError
from server.profile_works import profile_id_for

WEB_DIR = Path(__file__).resolve().parent.parent / "web"

MATERIALS: dict[str, dict] = {
    "chronicle:sushi": {
        "profile_author": "苏轼",
        "kind": "chronicle",
        "title": "苏轼一生年谱长卷",
        "files": ["chronicle_sushi.html"],
    },
    "novel:xinqiji": {
        "profile_author": "辛弃疾",
        "kind": "novel",
        "title": "刀与词 · 稼轩自叙",
        # index.html 已内嵌第 1—2 章，分页从第 3 章起追加
        "files": ["novel_xinqiji/index.html"]
        + [f"novel_xinqiji/ch{n}.html" for n in range(3, 41)],
    },
}


class _ParagraphParser(HTMLParser):
    """按文档顺序提取每个 <p> 的纯文本，与浏览器 element.textContent 对齐。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.paragraphs: list[str] = []
        self._buf: list[str] = []
        self._in_p = False
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("style", "script"):
            self._skip += 1
            return
        if self._skip:
            return
        if tag == "p":
            self._in_p = True
            self._buf = []

    def handle_endtag(self, tag: str) -> None:
        if tag in ("style", "script"):
            self._skip = max(0, self._skip - 1)
            return
        if self._skip:
            return
        if tag == "p" and self._in_p:
            self._in_p = False
            self.paragraphs.append("".join(self._buf))

    def handle_data(self, data: str) -> None:
        if not self._skip and self._in_p:
            self._buf.append(data)


@lru_cache(maxsize=8)
def load_material_blocks(key: str) -> dict[str, str]:
    """返回该素材 block_key -> 显示文本；静态文件不变，进程内缓存。"""
    meta = MATERIALS.get(key)
    if meta is None:
        raise ApiError("NOT_FOUND", 404, "这份人物志资料不存在")
    out: dict[str, str] = {}
    for rel in meta["files"]:
        path = WEB_DIR / rel
        if not path.is_file():
            continue
        parser = _ParagraphParser()
        parser.feed(path.read_text(encoding="utf-8"))
        parser.close()
        for text in parser.paragraphs:
            out[f"b{len(out)}"] = text
    return out


def get_material(key: str) -> dict:
    """素材元信息 + 归属人物 + 评论域 work_id + 可批注段落目录。"""
    if key not in MATERIALS:
        raise ApiError("NOT_FOUND", 404, "这份人物志资料不存在")
    meta = MATERIALS[key]
    author = meta["profile_author"]
    return {
        "key": key,
        "profile_author": author,
        "profile_id": profile_id_for(author),
        "kind": meta["kind"],
        "title": meta["title"],
        "work_id": f"mat:{key}",
        "blocks": load_material_blocks(key),
    }
