"""诗词共建：作品导入与自动整理格式（Word .docx / Markdown / TXT / 网页链接）。

- 上传文件走 JSON base64（不依赖 multipart），网页链接由服务端抓取并抽取正文；
- 普通网页优先提取文章主体容器，公众号文章专用提取 #js_content 正文与标题；
- 抓取链接前校验协议与解析后的 IP，禁止访问内网 / 本机地址，避免 SSRF；
- 所有来源统一整理成「一行一段」的纯文本，返回可编辑的正文与识别出的标题；
- 仅用标准库实现（zipfile + ElementTree 解析 .docx，HTMLParser 抽取网页正文）。
"""

from __future__ import annotations

import base64
import binascii
import io
import ipaddress
import re
import socket
import zipfile
from html.parser import HTMLParser
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener
from xml.etree import ElementTree as ET

from server.errors import ApiError

MAX_IMPORT_CHARS = 50000
MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_URL_BYTES = 6 * 1024 * 1024
MAX_URL_REDIRECTS = 3
URL_TIMEOUT = 15

FORMAT_LABELS = {"docx": "Word", "md": "Markdown", "txt": "文本", "url": "网页"}

_W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_BLOCK_TAGS = {
    "p", "div", "section", "article", "main", "h1", "h2", "h3", "h4", "h5",
    "h6", "li", "blockquote", "pre", "tr", "table", "ul", "ol", "figure",
    "figcaption", "dt", "dd", "header", "footer",
}
_SKIP_TAGS = {
    "script", "style", "noscript", "svg", "nav", "aside", "form", "button",
    "select", "textarea", "iframe", "template", "head",
}


def _err(message: str) -> ApiError:
    return ApiError("VALIDATION_ERROR", 400, message)


# ── 文本清洗与自动整理 ──


def _clean_raw(text: str) -> str:
    s = str(text or "")
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    s = s.replace("\ufeff", "").replace("\u00a0", " ").replace("\u3000", " ")
    s = re.sub(r"[\u200b-\u200d\u2060]", "", s)
    return s


def _collapse_inline(line: str) -> str:
    return re.sub(r"[ \t]+", " ", line).strip()


def _join_wrapped(lines: list[str]) -> str:
    """把同一段里被硬换行拆开的行接回去：中文直接相连，英文补一个空格。"""
    out = ""
    for raw in lines:
        line = _collapse_inline(raw)
        if not line:
            continue
        if not out:
            out = line
            continue
        if ord(out[-1]) > 127 or ord(line[0]) > 127:
            out += line
        else:
            out += " " + line
    return out


def _normalize_markdown(text: str) -> list[str]:
    paragraphs: list[str] = []
    buf: list[str] = []

    def flush() -> None:
        if buf:
            joined = _join_wrapped(buf)
            if joined:
                paragraphs.append(joined)
            buf.clear()

    in_code = False
    for raw_line in text.split("\n"):
        line = raw_line.strip()
        if re.match(r"^(`{3,}|~{3,})", line):
            flush()
            in_code = not in_code
            continue
        if in_code:
            if line:
                paragraphs.append(_collapse_inline(line))
            continue
        if not line:
            flush()
            continue
        if re.match(r"^([-*_]\s*){3,}$", line):
            flush()
            continue
        # 表格分隔行直接跳过；表格数据行按单元格整理成一段。
        if re.match(r"^\|?[\s:|-]+\|?$", line) and "|" in line:
            continue
        if line.startswith("|") or line.count("|") >= 2:
            cells = [_md_inline(c) for c in line.strip("|").split("|")]
            cells = [c for c in cells if c]
            if cells:
                flush()
                paragraphs.append(" ".join(cells))
            continue
        heading = re.match(r"^#{1,6}\s*(.+?)\s*#*$", line)
        if heading:
            flush()
            paragraphs.append(_md_inline(heading.group(1)))
            continue
        item = re.match(r"^(?:[-*+]|\d+[.)])\s+(.+)$", line)
        if item:
            flush()
            paragraphs.append(_md_inline(item.group(1)))
            continue
        quote = re.match(r"^>\s?(.*)$", line)
        if quote:
            line = quote.group(1)
            if not line.strip():
                flush()
                continue
        buf.append(_md_inline(line))
    flush()
    return paragraphs


def _md_inline(s: str) -> str:
    s = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", s)
    s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"\[\^[^\]]+\]", "", s)
    s = re.sub(r"`([^`]+)`", r"\1", s)
    s = re.sub(r"(\*\*\*|___)(.+?)\1", r"\2", s)
    s = re.sub(r"(\*\*|__)(.+?)\1", r"\2", s)
    s = re.sub(r"~~(.+?)~~", r"\1", s)
    s = re.sub(r"(?<![\w*])\*([^*\n]+)\*(?!\w)", r"\1", s)
    s = re.sub(r"(?<![\w_])_([^_\n]+)_(?!\w)", r"\1", s)
    s = re.sub(r"\\([\\`*_{}\[\]()#+\-.!>])", r"\1", s)
    s = re.sub(r"<[^>]+>", "", s)
    return _collapse_inline(s)


def _normalize_lines(text: str) -> list[str]:
    paragraphs: list[str] = []
    for raw_line in text.split("\n"):
        line = _collapse_inline(raw_line)
        if line:
            paragraphs.append(line)
    return paragraphs


def _normalize_plain(text: str) -> list[str]:
    """TXT：有分段空行时把段内硬换行接回一段；没有空行时按一行一段。"""
    has_blank = bool(re.search(r"\n[ \t]*\n", text))
    if not has_blank:
        return _normalize_lines(text)
    paragraphs: list[str] = []
    buf: list[str] = []
    for raw_line in text.split("\n"):
        line = _collapse_inline(raw_line)
        if not line:
            if buf:
                joined = _join_wrapped(buf)
                if joined:
                    paragraphs.append(joined)
                buf.clear()
            continue
        buf.append(line)
    if buf:
        joined = _join_wrapped(buf)
        if joined:
            paragraphs.append(joined)
    return paragraphs


def normalize_import_text(text: str, fmt: str) -> list[str]:
    cleaned = _clean_raw(text)
    if fmt == "md":
        paragraphs = _normalize_markdown(cleaned)
    elif fmt == "txt":
        paragraphs = _normalize_plain(cleaned)
    else:
        # docx / 网页抽取结果本身已按段落换行，一行一段。
        paragraphs = _normalize_lines(cleaned)
    return [p for p in (str(x).strip() for x in paragraphs) if p]


# ── Word .docx ──


def extract_docx(raw: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            xml = zf.read("word/document.xml")
    except (zipfile.BadZipFile, KeyError, OSError):
        raise _err("这个 Word 文件无法解析，请确认是 .docx 格式")
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        raise _err("这个 Word 文件内容损坏，无法读取")
    parents = {child: parent for parent in root.iter() for child in parent}

    def inside_paragraph(node: ET.Element) -> bool:
        cur = parents.get(node)
        while cur is not None:
            if cur.tag == f"{_W_NS}p":
                return True
            cur = parents.get(cur)
        return False

    paragraphs: list[str] = []
    for p in root.iter(f"{_W_NS}p"):
        if inside_paragraph(p):
            continue
        parts: list[str] = []
        for node in p.iter():
            tag = node.tag
            if tag == f"{_W_NS}t" and node.text:
                parts.append(node.text)
            elif tag == f"{_W_NS}tab":
                parts.append("\t")
            elif tag in (f"{_W_NS}br", f"{_W_NS}cr"):
                parts.append("\n")
        for line in "".join(parts).split("\n"):
            value = _collapse_inline(line)
            if value:
                paragraphs.append(value)
    if not paragraphs:
        raise _err("Word 文档里没有识别到文字")
    return "\n".join(paragraphs)


# ── 网页链接 ──


class _TextExtractor(HTMLParser):
    """抽取网页标题与正文；可选 scope 定位文章主体，scope 外的文字另存以作回退。"""

    def __init__(self, scope=None) -> None:
        super().__init__(convert_charrefs=True)
        self.scope = scope
        self.scope_found = False
        self.scope_active = scope is None
        self.scope_tag = ""
        self.scope_depth = 0
        self.all_parts: list[str] = []
        self.scope_parts: list[str] = []
        self.title_parts: list[str] = []
        self.h1_parts: list[str] = []
        self.scope_h1_parts: list[str] = []
        self.meta_title = ""
        self.skip = 0
        self.in_title = False
        self.in_h1 = False

    def _emit_newline(self) -> None:
        self.all_parts.append("\n")
        if self.scope is not None and self.scope_active:
            self.scope_parts.append("\n")

    def handle_starttag(self, tag: str, attrs) -> None:
        tag = tag.lower()
        attrs_map = {str(k).lower(): str(v or "") for k, v in attrs}
        if tag == "meta":
            prop = (attrs_map.get("property") or attrs_map.get("name") or "").lower()
            if prop in ("og:title", "twitter:title") and attrs_map.get("content") and not self.meta_title:
                self.meta_title = attrs_map["content"]
            return
        if self.scope is not None and not self.skip:
            if not self.scope_found:
                if self.scope(tag, attrs_map):
                    self.scope_found = True
                    self.scope_active = True
                    self.scope_tag = tag
                    self.scope_depth = 1
            elif self.scope_active and tag == self.scope_tag:
                self.scope_depth += 1
        if tag in _SKIP_TAGS or tag.startswith("mp-"):
            self.skip += 1
        if tag == "title":
            self.in_title = True
            return
        if tag == "h1":
            self.in_h1 = True
            return
        if self.skip:
            return
        if tag == "br" or tag in _BLOCK_TAGS:
            self._emit_newline()

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag == "title":
            self.in_title = False
        if tag in _SKIP_TAGS or tag.startswith("mp-"):
            if self.skip:
                self.skip -= 1
            return
        if self.scope is not None and self.scope_active and tag == self.scope_tag:
            self.scope_depth -= 1
            if self.scope_depth <= 0:
                self.scope_active = False
            return
        if tag == "h1":
            self.in_h1 = False
            return
        if self.skip:
            return
        if tag in _BLOCK_TAGS:
            self._emit_newline()

    def handle_startendtag(self, tag: str, attrs) -> None:
        if tag.lower() == "br":
            self._emit_newline()

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title_parts.append(data)
            return
        if self.skip:
            return
        if self.in_h1:
            self.h1_parts.append(data)
            if self.scope is not None and self.scope_active:
                self.scope_h1_parts.append(data)
            return
        self.all_parts.append(data)
        if self.scope is not None and self.scope_active:
            self.scope_parts.append(data)


_SCOPE_ID_HINTS = {
    "js_content", "article-content", "article_content", "article-body",
    "article_body", "post-content", "entry-content", "rich_media_content",
}
_SCOPE_CLASS_HINTS = (
    "article-content", "article_content", "article-body", "article_body",
    "post-content", "entry-content", "rich_media_content",
)


def _match_article_scope(tag: str, attrs: dict[str, str]) -> bool:
    if tag in ("article", "main"):
        return True
    if str(attrs.get("itemprop", "")).lower() == "articlebody":
        return True
    if str(attrs.get("id", "")).lower() in _SCOPE_ID_HINTS:
        return True
    cls = str(attrs.get("class", "")).lower()
    return any(hint in cls for hint in _SCOPE_CLASS_HINTS)


def _match_wechat_scope(tag: str, attrs: dict[str, str]) -> bool:
    if tag not in ("div", "section"):
        return False
    return (
        str(attrs.get("id", "")) == "js_content"
        or "rich_media_content" in str(attrs.get("class", ""))
    )


def _parse_html(html: str, scope=None) -> _TextExtractor:
    parser = _TextExtractor(scope)
    try:
        parser.feed(html or "")
        parser.close()
    except Exception:  # noqa: BLE001 - 畸形 HTML 尽量取出已解析部分
        pass
    return parser


def html_to_text(html: str) -> tuple[str, str]:
    """普通网页：优先取 article / main / 常见正文容器，取不到再退回整页文字。"""
    parser = _parse_html(html, _match_article_scope)
    text = "".join(parser.scope_parts)
    if not text.strip():
        text = "".join(parser.all_parts)
    title = _collapse_inline(parser.meta_title)
    if not title:
        title = _collapse_inline("".join(parser.scope_h1_parts))
    if not title:
        title = _collapse_inline("".join(parser.title_parts))
    if not title:
        title = _collapse_inline("".join(parser.h1_parts))
    return title[:100], text


def wechat_to_text(html: str) -> tuple[str, str]:
    """公众号文章：只取 #js_content 正文容器与文章标题，避开二维码、推荐等杂项。"""
    parser = _parse_html(html, _match_wechat_scope)
    text = "".join(parser.scope_parts)
    if not text.strip():
        raise _err("这篇公众号文章没有读取到正文，请复制正文后上传为 Word / TXT")
    title = _collapse_inline(parser.meta_title)
    if not title:
        title = _collapse_inline("".join(parser.h1_parts))
    if not title:
        title = _collapse_inline("".join(parser.title_parts))
    return title[:100], text


def _looks_like_wechat(host: str, html: str) -> bool:
    h = str(host or "").lower().rstrip(".")
    if h == "mp.weixin.qq.com" or h.endswith(".mp.weixin.qq.com"):
        return True
    return "rich_media_content" in html or 'id="js_content"' in html


def _decode_bytes(raw: bytes, content_type: str = "") -> str:
    samples = [content_type or ""]
    head = raw[:4096].decode("ascii", errors="ignore")
    meta = re.search(r"charset=[\"']?\s*([\w-]+)", head, re.I)
    if meta:
        samples.append(f"charset={meta.group(1)}")
    charsets: list[str] = []
    for sample in samples:
        m = re.search(r"charset=[\"']?\s*([\w-]+)", sample, re.I)
        if m:
            charsets.append(m.group(1))
    charsets += ["utf-8", "gb18030"]
    seen: set[str] = set()
    for enc in charsets:
        key = enc.lower()
        if key in seen:
            continue
        seen.add(key)
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="replace")


def _validate_public_url(url: str):
    parsed = urlparse(str(url or "").strip())
    if parsed.scheme not in ("http", "https"):
        raise _err("只支持 http 或 https 开头的网页链接")
    host = parsed.hostname
    if not host:
        raise _err("网页链接格式不正确")
    if host.lower() == "localhost" or host.lower().endswith(".localhost"):
        raise _err("不支持读取内网或本机链接")
    try:
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
    except ValueError:
        raise _err("网页链接端口不正确")
    try:
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except OSError:
        raise _err("链接无法解析，请检查地址是否写对")
    if not infos:
        raise _err("链接无法解析，请检查地址是否写对")
    for info in infos:
        try:
            ip = ipaddress.ip_address(info[4][0].split("%")[0])
        except ValueError:
            continue
        if (
            ip.is_private or ip.is_loopback or ip.is_link_local
            or ip.is_reserved or ip.is_multicast or ip.is_unspecified
        ):
            raise _err("不支持读取内网或本机链接")
    return parsed


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch_url(url: str) -> str:
    """抓取公开网页 HTML（限制跳转、大小与超时，跳转逐跳校验目标地址）。"""
    current = str(url or "").strip()
    if not current:
        raise _err("请填写网页链接")
    for _ in range(MAX_URL_REDIRECTS + 1):
        _validate_public_url(current)
        request = Request(
            current,
            headers={
                "User-Agent": "Mozilla/5.0 (compatible; ShiCiBot/1.0; +https://laoliao.net.cn)",
                "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.5",
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.6",
            },
        )
        opener = build_opener(_NoRedirect)
        try:
            with opener.open(request, timeout=URL_TIMEOUT) as resp:
                content_type = resp.headers.get("Content-Type", "")
                ctype = content_type.lower()
                if "pdf" in ctype:
                    raise _err("暂不支持读取 PDF 链接，请复制文字后上传为 Word / TXT")
                if ctype and not any(k in ctype for k in ("html", "xml", "text/")):
                    raise _err("这个链接不是网页文章，请改用文字内容上传")
                length = resp.headers.get("Content-Length")
                if length and length.isdigit() and int(length) > MAX_URL_BYTES:
                    raise _err("网页内容过大，请复制正文后上传为 Word / TXT")
                raw = resp.read(MAX_URL_BYTES + 1)
        except HTTPError as exc:
            if exc.code in (301, 302, 303, 307, 308):
                location = exc.headers.get("Location")
                if not location:
                    raise _err("网页跳转地址缺失，无法读取")
                current = urljoin(current, location)
                continue
            raise _err(f"网页返回 {exc.code}，无法读取")
        except (URLError, TimeoutError, OSError):
            raise _err("网页打开失败，请检查链接或稍后再试")
        if len(raw) > MAX_URL_BYTES:
            raise _err("网页内容过大，请复制正文后上传为 Word / TXT")
        return _decode_bytes(raw, content_type)
    raise _err("网页跳转次数过多，无法读取")


# ── 统一出口 ──


def clean_filename_title(filename: str) -> str:
    name = str(filename or "").strip().rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    name = re.sub(r"\.(docx|doc|md|markdown|txt)$", "", name, flags=re.I)
    name = _collapse_inline(name).strip(" _-·")
    return name[:100]


def _finalize(text: str, fmt: str, title: str, source_name: str) -> dict:
    paragraphs = normalize_import_text(text, fmt)
    if not paragraphs:
        raise _err("没有识别到可用的正文内容")
    truncated = False
    total = sum(len(p) for p in paragraphs)
    if total > MAX_IMPORT_CHARS:
        truncated = True
        kept: list[str] = []
        used = 0
        for p in paragraphs:
            remain = MAX_IMPORT_CHARS - used
            if remain <= 0:
                break
            if len(p) <= remain:
                kept.append(p)
                used += len(p)
            else:
                if remain >= 20:
                    kept.append(p[:remain])
                break
        paragraphs = kept
    title = _collapse_inline(title)[:100]
    if not title:
        title = source_name[:100] or "未命名作品"
    joined = "\n".join(paragraphs)
    return {
        "title": title,
        "format": fmt,
        "format_label": FORMAT_LABELS.get(fmt, fmt),
        "source_name": source_name,
        "text": joined,
        "paragraphs": paragraphs,
        "char_count": sum(len(p) for p in paragraphs),
        "truncated": truncated,
        "warning": (
            f"内容超过 {MAX_IMPORT_CHARS} 字，已保留前 {MAX_IMPORT_CHARS} 字"
            if truncated else ""
        ),
    }


def import_file(filename: str, data_base64: str) -> dict:
    name = str(filename or "").strip()
    if not name:
        raise _err("缺少文件名")
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext == "doc":
        raise _err("暂不支持旧版 .doc 文件，请在 Word 里另存为 .docx 后再上传")
    if ext == "docx":
        fmt = "docx"
    elif ext in ("md", "markdown"):
        fmt = "md"
    elif ext == "txt":
        fmt = "txt"
    else:
        raise _err("仅支持 Word（.docx）、Markdown（.md）与 TXT（.txt）文件")
    try:
        raw = base64.b64decode(str(data_base64 or ""), validate=True)
    except (binascii.Error, ValueError, TypeError):
        raise _err("文件内容无法读取，请重新选择文件")
    if not raw:
        raise _err("文件是空的")
    if len(raw) > MAX_FILE_BYTES:
        raise _err("文件过大，请控制在 8MB 以内")
    if fmt == "docx":
        text = extract_docx(raw)
    elif fmt == "md":
        text = _decode_bytes(raw)
    else:
        text = _decode_bytes(raw)
    return _finalize(text, fmt, clean_filename_title(name), name)


def import_url(url: str) -> dict:
    value = str(url or "").strip()
    if not value:
        raise _err("请填写网页链接")
    html = fetch_url(value)
    host = urlparse(value).hostname or "网页文章"
    if _looks_like_wechat(host, html):
        title, text = wechat_to_text(html)
    else:
        title, text = html_to_text(html)
    if not title:
        title = host
    return _finalize(text, "url", title, host)
