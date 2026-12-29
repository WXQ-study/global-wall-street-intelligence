"""Article extraction from raw HTML.

Generic path: a small DOM tree + paragraph-density scoring.
Site-specific path: Goldman Sachs keeps article bodies inside __NEXT_DATA__.
"""
from __future__ import annotations

import html as html_lib
import json
import re
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin

from .util import clean_ws, parse_datetime, strip_html, to_iso

VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link",
    "meta", "param", "source", "track", "wbr",
}
SKIP_TAGS = {
    "script", "style", "noscript", "template", "svg", "nav", "header",
    "footer", "aside", "form", "button", "iframe", "select", "option",
    "input", "textarea", "canvas", "dialog", "menu",
}
AUTOCLOSE = {
    "p", "li", "dt", "dd", "td", "th", "tr", "h1", "h2", "h3", "h4",
    "h5", "h6", "option",
}
BLOCK_TAGS = {
    "p", "div", "section", "article", "main", "li", "blockquote", "h1",
    "h2", "h3", "h4", "h5", "h6", "tr", "td", "pre", "figure",
}
TEXT_BLOCKS = {"p", "li", "blockquote"}
HEADING_BLOCKS = {"h2", "h3", "h4"}
CANDIDATE_TAGS = {"article", "main", "section", "div", "td"}

MONTHS = (
    "January|February|March|April|May|June|July|August|September|October|"
    "November|December"
)
DATE_TEXT_RE = re.compile(rf"\b(?:{MONTHS})\s+\d{{1,2}},?\s+20\d{{2}}\b")


class Node:
    __slots__ = ("tag", "attrs", "children", "parent")

    def __init__(self, tag: str, attrs=None, parent: "Node | None" = None) -> None:
        self.tag = tag
        self.attrs: dict[str, str] = dict(attrs or [])
        self.children: list = []
        self.parent = parent


class TreeBuilder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node("root")
        self.stack: list[Node] = [self.root]

    def handle_starttag(self, tag, attrs):  # noqa: ANN001
        tag = tag.lower()
        if tag in AUTOCLOSE and self.stack[-1].tag == tag:
            self.stack.pop()
        node = Node(tag, attrs, self.stack[-1])
        self.stack[-1].children.append(node)
        if tag not in VOID_TAGS:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):  # noqa: ANN001
        node = Node(tag.lower(), attrs, self.stack[-1])
        self.stack[-1].children.append(node)

    def handle_endtag(self, tag):  # noqa: ANN001
        tag = tag.lower()
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):  # noqa: ANN001
        if data:
            self.stack[-1].children.append(data)


def parse_html(html: str) -> Node:
    builder = TreeBuilder()
    try:
        builder.feed(html or "")
        builder.close()
    except Exception:  # noqa: BLE001
        pass
    return builder.root


def _is_hidden(node: Node) -> bool:
    if "hidden" in node.attrs:
        return True
    if node.attrs.get("aria-hidden", "").lower() == "true":
        return True
    style = node.attrs.get("style", "").replace(" ", "").lower()
    return "display:none" in style or "visibility:hidden" in style


def prune(node: Node) -> None:
    kept = []
    for child in node.children:
        if isinstance(child, str):
            kept.append(child)
        else:
            if child.tag in SKIP_TAGS or _is_hidden(child):
                continue
            prune(child)
            kept.append(child)
    node.children = kept


def node_text(node: Node | str) -> str:
    if isinstance(node, str):
        return node
    if node.tag in SKIP_TAGS:
        return " "
    if node.tag == "br":
        return "\n"
    inner = "".join(node_text(c) for c in node.children)
    if node.tag in BLOCK_TAGS:
        return " " + inner + " "
    return inner


def _score(node: Node, scores: dict[int, int]) -> int:
    total = 0
    for child in node.children:
        if isinstance(child, Node):
            total += _score(child, scores)
    if node.tag in TEXT_BLOCKS:
        text = clean_ws(node_text(node))
        if len(text) >= 40:
            total += len(text) + 20
    elif node.tag in {"h2", "h3"}:
        text = clean_ws(node_text(node))
        if 15 <= len(text) <= 200:
            total += min(len(text), 80)
    scores[id(node)] = total
    return total


def _pick_content(scores: dict[int, int], root: Node) -> Node | None:
    best: Node | None = None
    best_rank = 0.0
    for node in _walk(root):
        if node.tag not in CANDIDATE_TAGS or id(node) not in scores:
            continue
        score = scores[id(node)]
        if score <= 0:
            continue
        rank = float(score)
        if node.tag in {"article", "main"}:
            rank *= 1.25
        hint = (node.attrs.get("class", "") + " " + node.attrs.get("id", "")).lower()
        if any(k in hint for k in ("content", "article", "story", "body", "post", "entry")):
            rank *= 1.15
        if any(k in hint for k in ("comment", "related", "footer", "sidebar", "promo", "newsletter")):
            rank *= 0.6
        if rank > best_rank:
            best_rank = rank
            best = node
    return best


def _walk(node: Node):
    yield node
    for child in node.children:
        if isinstance(child, Node):
            yield from _walk(child)


def _collect_blocks(node: Node, out: list[tuple[str, str]]) -> None:
    if isinstance(node, str):
        return
    if node.tag in SKIP_TAGS:
        return
    if node.tag in TEXT_BLOCKS:
        text = clean_ws(node_text(node))
        if text:
            out.append(("p", text))
        return
    if node.tag in HEADING_BLOCKS:
        text = clean_ws(node_text(node))
        if text:
            out.append(("h", text))
        return
    for child in node.children:
        _collect_blocks(child, out)


def render_blocks(blocks: list[tuple[str, str]]) -> str:
    parts: list[str] = []
    last = ""
    for kind, text in blocks:
        if text == last:
            continue
        if kind == "p":
            if len(text) < 20 and not re.search(r"[.!?。！？]", text):
                continue
            parts.append(text)
        elif kind == "h":
            parts.append("## " + text)
        last = text
    return "\n\n".join(parts).strip()


def generic_extract_text(html: str) -> str:
    root = parse_html(html)
    prune(root)
    scores: dict[int, int] = {}
    total = _score(root, scores)
    if total <= 0:
        return ""
    node = _pick_content(scores, root)
    if node is None:
        return ""
    blocks: list[tuple[str, str]] = []
    _collect_blocks(node, blocks)
    return render_blocks(blocks)


# ---------------------------------------------------------------------------
# Meta / date extraction
# ---------------------------------------------------------------------------

def parse_meta_tags(html: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for tag in re.findall(r"<meta\b[^>]*>", html or "", flags=re.I):
        attrs = dict(
            (m.group(1).lower(), m.group(2))
            for m in re.finditer(r"([\w:-]+)\s*=\s*[\"']([^\"']*)[\"']", tag)
        )
        key = attrs.get("property") or attrs.get("name") or attrs.get("itemprop")
        content = attrs.get("content")
        if key and content is not None:
            out.setdefault(key.lower(), content.strip())
    return out


def _strip_site_suffix(title: str) -> str:
    title = re.sub(
        r"\s*[|\-–—]\s*(Goldman Sachs|Morgan Stanley|J\.?P\.? Morgan|JPMorgan Chase|Deutsche Bank|Barclays|UBS)\b.*$",
        "",
        title,
        flags=re.I,
    )
    return title.strip()


def extract_title(html: str, meta: dict[str, str]) -> str:
    raw = ""
    for key in ("og:title", "twitter:title", "headline"):
        if meta.get(key):
            raw = meta[key]
            break
    if not raw:
        m = re.search(r"<title[^>]*>(.*?)</title>", html or "", flags=re.I | re.S)
        if m:
            raw = strip_html(m.group(1))
    if not raw:
        m = re.search(r"<h1[^>]*>(.*?)</h1>", html or "", flags=re.I | re.S)
        if m:
            raw = strip_html(m.group(1))
    return _strip_site_suffix(clean_ws(html_lib.unescape(raw)))


def extract_jsonld(html: str) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for raw in re.findall(
        r"<script[^>]*type=[\"']application/ld\+json[\"'][^>]*>(.*?)</script>",
        html or "",
        flags=re.I | re.S,
    ):
        try:
            data = json.loads(raw.strip())
        except Exception:  # noqa: BLE001
            continue
        stack = [data]
        while stack:
            cur = stack.pop()
            if isinstance(cur, dict):
                results.append(cur)
                stack.extend(cur.values())
            elif isinstance(cur, list):
                stack.extend(cur)
    return results


def _jsonld_date(nodes: list[dict[str, Any]]) -> str | None:
    for node in nodes:
        for key in ("datePublished", "dateCreated", "uploadDate"):
            val = node.get(key)
            if isinstance(val, str):
                dt = parse_datetime(val)
                if dt:
                    return to_iso(dt)
    return None


def _jsonld_text(nodes: list[dict[str, Any]]) -> str:
    for node in nodes:
        body = node.get("articleBody")
        if isinstance(body, str) and len(body) > 400:
            return clean_ws(body)
    return ""


def extract_date(html: str, meta: dict[str, str], jsonld: list[dict[str, Any]]) -> str | None:
    for key in (
        "article:published_time", "og:published_time", "content_publishedat",
        "publishdate", "publish_date", "date", "pubdate", "dc.date.issued",
        "article:modified_time", "content_lastmodified",
    ):
        if meta.get(key):
            dt = parse_datetime(meta[key])
            if dt:
                return to_iso(dt)
    ld = _jsonld_date(jsonld)
    if ld:
        return ld
    m = re.search(r"<time[^>]*datetime=[\"']([^\"']+)[\"']", html or "", flags=re.I)
    if m:
        dt = parse_datetime(m.group(1))
        if dt:
            return to_iso(dt)
    visible = strip_html(html or "")
    m = DATE_TEXT_RE.search(visible)
    if m:
        dt = parse_datetime(m.group(0))
        if dt:
            return to_iso(dt)
    return None


# ---------------------------------------------------------------------------
# Goldman Sachs __NEXT_DATA__ extraction
# ---------------------------------------------------------------------------

def parse_next_data(html: str) -> dict[str, Any] | None:
    m = re.search(
        r"<script[^>]*id=[\"']__NEXT_DATA__[\"'][^>]*>(.*?)</script>",
        html or "",
        flags=re.I | re.S,
    )
    if not m:
        return None
    try:
        data = json.loads(m.group(1).strip())
        return data if isinstance(data, dict) else None
    except Exception:  # noqa: BLE001
        return None


def _walk_json(obj, key=None):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from _walk_json(v, k)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk_json(v, key)
    else:
        yield key, obj


def _clean_fragment(text: str) -> str:
    if "<" in text and ">" in text:
        text = strip_html(text)
    text = clean_ws(text)
    return text


def _looks_like_json(text: str) -> bool:
    t = text.strip()
    if not t or t[0] not in "{[":
        return False
    try:
        json.loads(t)
        return True
    except Exception:  # noqa: BLE001
        return False


def extract_next_article(html: str) -> tuple[str, str, str | None]:
    """Return (title, article_text, published_iso) from a Next.js payload."""
    data = parse_next_data(html)
    if not data:
        return "", "", None
    fragments: list[str] = []
    seen: set[str] = set()
    title = ""
    date_val = None
    for key, value in _walk_json(data):
        if not isinstance(value, str) or not value.strip():
            continue
        if key in ("text", "subHead", "body", "copy"):
            if len(value.strip()) < 30 and key != "subHead":
                continue
            if _looks_like_json(value):
                # jsonProperties strings often hold {"text": "..."} / {"copyList": [...]}
                try:
                    nested = json.loads(value)
                except Exception:  # noqa: BLE001
                    continue
                for nk, nv in _walk_json(nested):
                    if nk in ("text", "subHead", "copy") and isinstance(nv, str):
                        frag = _clean_fragment(nv)
                        if len(frag) >= 30 and frag not in seen:
                            seen.add(frag)
                            fragments.append(frag)
                continue
            frag = _clean_fragment(value)
            if len(frag) < 30:
                continue
            if frag not in seen:
                seen.add(frag)
                fragments.append(frag)
        elif key == "title" and not title and 5 <= len(value) <= 300:
            title = clean_ws(value)
        elif key in ("publishDate", "publicationDate", "datePublished", "publishedDate", "lastUpdated") and date_val is None:
            dt = parse_datetime(value)
            if dt:
                date_val = to_iso(dt)
    return title, "\n\n".join(fragments), date_val


# ---------------------------------------------------------------------------
# Discovery helpers
# ---------------------------------------------------------------------------

def find_links(html: str, base_url: str) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for m in re.finditer(r"<a\b([^>]*)>", html or "", flags=re.I):
        attrs = dict(
            (a.group(1).lower(), a.group(2))
            for a in re.finditer(r"([\w:-]+)\s*=\s*[\"']([^\"']*)[\"']", m.group(1))
        )
        href = attrs.get("href", "").strip()
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        out.append({"href": urljoin(base_url, href), "title": clean_ws(attrs.get("title", ""))})
    return out


def meta_only_text(meta: dict[str, str]) -> str:
    for key in ("description", "og:description", "twitter:description"):
        if meta.get(key) and len(meta[key]) >= 80:
            return clean_ws(meta[key])
    return ""


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

JPM_SKIP_PREFIXES = (
    "This communication is provided for information purposes only",
    "This material is provided for information purposes only",
    "For Companies and Institutions",
    "Commercial Banking We provide",
    "J.P. Morgan isn",
    "J.P. Morgan isn’t responsible",
    "For Institutional Investors",
    "For Individuals",
    "For Employers",
    "Who We Serve",
    "Key Links",
)


def _dedupe_blocks(blocks: list[tuple[str, str]]) -> list[tuple[str, str]]:
    uniq: list[tuple[str, str]] = []
    seen: set[str] = set()
    for kind, text in blocks:
        key = text.strip()
        if not key or key in seen:
            continue
        seen.add(key)
        uniq.append((kind, key))
    texts = [t for _, t in uniq]
    out: list[tuple[str, str]] = []
    for kind, text in uniq:
        if any(text != other and text in other for other in texts):
            continue
        out.append((kind, text))
    return out


def extract_jpm_text(html: str) -> str:
    """J.P. Morgan renders article bodies as a series of `.cmp-text` blocks."""
    root = parse_html(html)
    prune(root)
    blocks: list[tuple[str, str]] = []
    for node in _walk(root):
        if node.tag != "div":
            continue
        cls = node.attrs.get("class", "")
        if "cmp-text" not in cls.split():
            continue
        text = clean_ws(node_text(node))
        if len(text) < 80:
            continue
        if text.startswith(JPM_SKIP_PREFIXES):
            continue
        if "cmp-article-side-panel" in cls:
            continue
        sub: list[tuple[str, str]] = []
        _collect_blocks(node, sub)
        if sub:
            blocks.extend(sub)
        elif text:
            blocks.append(("p", text))
    blocks = _dedupe_blocks(blocks)
    return render_blocks(blocks)


def clean_article_text(text: str) -> str:
    drop_markers = (
        "sign up to get",
        "thank you for subscribing",
        "would you like to help us improve",
        "sign up for our",
        "subscribe to our",
    )
    paragraphs = [p.strip() for p in re.split(r"\n{2,}", text or "") if p.strip()]
    kept = []
    for p in paragraphs:
        low = p.lower()
        if any(m in low for m in drop_markers):
            continue
        if p.startswith("© ") or p.startswith("Copyright ©"):
            continue
        kept.append(p)
    return "\n\n".join(kept)


def extract_article(html: str, url: str, extractor: str = "auto") -> dict[str, Any]:
    meta = parse_meta_tags(html)
    jsonld = extract_jsonld(html)
    title = extract_title(html, meta)
    published_iso = extract_date(html, meta, jsonld)
    description = ""
    for key in ("description", "og:description", "twitter:description"):
        if meta.get(key):
            description = clean_ws(html_lib.unescape(meta[key]))
            break

    text = ""
    if extractor == "gs_next":
        next_title, next_text, next_date = extract_next_article(html)
        text = next_text
        if next_title and (not title or len(title) < 5):
            title = next_title
        if next_date and not published_iso:
            published_iso = next_date
    elif extractor == "jpm":
        text = extract_jpm_text(html)
    if len(text) < 400:
        generic = generic_extract_text(html)
        if len(generic) > len(text):
            text = generic
    text = clean_article_text(text)
    if len(text) < 400 and extractor == "auto":
        ld_text = _jsonld_text(jsonld)
        if len(ld_text) > len(text):
            text = ld_text

    if extractor == "meta_only" and len(text) < 200:
        text = description or text
    if len(text) < 200 and description and extractor == "meta_only":
        text = description

    return {
        "title": title,
        "published_at": published_iso,
        "description": description,
        "text": text,
        "url": url,
    }
