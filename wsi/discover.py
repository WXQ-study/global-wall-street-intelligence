"""Discovery of candidate research/article URLs."""
from __future__ import annotations

import html as html_lib
import json
import re
import xml.etree.ElementTree as ET
from typing import Any
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse

from .extract import find_links, parse_next_data
from .util import clean_ws, parse_datetime


def normalize_url(url: str) -> str:
    p = urlparse(url.strip())
    query = [
        (k, v)
        for k, v in parse_qsl(p.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in ("gclid", "fbclid", "mc_cid", "mc_eid")
    ]
    path = p.path.rstrip("/") or "/"
    return urlunparse((p.scheme.lower(), p.netloc.lower(), path, "", urlencode(query), ""))


def _compiled(src: dict[str, Any]):
    inc = re.compile(src["include"]) if src.get("include") else None
    exc = re.compile(src["exclude"]) if src.get("exclude") else None
    return inc, exc


def _matches(inc, exc, url: str) -> bool:
    if inc is not None and not inc.search(url):
        return False
    if exc is not None and exc.search(url):
        return False
    return True


def _candidate(src: dict[str, Any], url: str, date_hint: str | None = None, title_hint: str = "") -> dict[str, Any]:
    return {
        "source_id": src["id"],
        "url": normalize_url(url),
        "date_hint": date_hint,
        "title_hint": title_hint,
        "priority": int(src.get("priority", 0)),
    }


def _parse_sitemap(text: str) -> list[tuple[str, str | None]]:
    entries: list[tuple[str, str | None]] = []
    for block in re.findall(r"<url\b[^>]*>(.*?)</url>", text or "", flags=re.S | re.I):
        loc = re.search(r"<loc>\s*(.*?)\s*</loc>", block, flags=re.S | re.I)
        if not loc:
            continue
        lastmod = re.search(r"<lastmod>\s*(.*?)\s*</lastmod>", block, flags=re.S | re.I)
        entries.append(
            (
                html_lib.unescape(clean_ws(loc.group(1))),
                clean_ws(lastmod.group(1)) if lastmod else None,
            )
        )
    if not entries:
        for loc in re.findall(r"<loc>\s*(.*?)\s*</loc>", text or "", flags=re.S | re.I):
            entries.append((html_lib.unescape(clean_ws(loc)), None))
    return entries


def _discover_sitemap(src: dict[str, Any], client, cfg: dict[str, Any]) -> list[dict[str, Any]]:
    discovery_cfg = (cfg.get("settings") or {}).get("discovery", {})
    max_candidates = int(discovery_cfg.get("max_candidates_per_source", 80))
    follow_limit = int(discovery_cfg.get("follow_index_limit", 5))
    inc, exc = _compiled(src)

    entries: list[tuple[str, str | None]] = []
    for sitemap_url in src.get("urls") or []:
        text = client.get_text(sitemap_url)
        if re.search(r"<sitemapindex\b", text, flags=re.I):
            child_locs = re.findall(
                r"<sitemap\b[^>]*>.*?<loc>\s*(.*?)\s*</loc>.*?</sitemap>",
                text,
                flags=re.S | re.I,
            )
            for child in child_locs[:follow_limit]:
                try:
                    child_text = client.get_text(html_lib.unescape(clean_ws(child)))
                    entries.extend(_parse_sitemap(child_text))
                except Exception:  # noqa: BLE001
                    continue
        else:
            entries.extend(_parse_sitemap(text))

    def sort_key(entry: tuple[str, str | None]) -> float:
        dt = parse_datetime(entry[1]) if entry[1] else None
        return dt.timestamp() if dt else -1.0

    entries.sort(key=sort_key, reverse=True)
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for loc, lastmod in entries:
        if not _matches(inc, exc, loc):
            continue
        cand = _candidate(src, loc, date_hint=lastmod)
        if cand["url"] in seen:
            continue
        seen.add(cand["url"])
        out.append(cand)
        if len(out) >= max_candidates:
            break
    return out


def _discover_html_links(src: dict[str, Any], client, cfg: dict[str, Any]) -> list[dict[str, Any]]:
    discovery_cfg = (cfg.get("settings") or {}).get("discovery", {})
    max_candidates = int(discovery_cfg.get("max_candidates_per_source", 80))
    inc, exc = _compiled(src)
    urls = src.get("urls") or ([src["url"]] if src.get("url") else [])
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for page_url in urls:
        try:
            text = client.get_text(page_url)
        except Exception:  # noqa: BLE001
            continue
        for link in find_links(text, page_url):
            href = link["href"]
            if not _matches(inc, exc, href):
                continue
            cand = _candidate(src, href, title_hint=link.get("title", ""))
            if cand["url"] in seen:
                continue
            seen.add(cand["url"])
            out.append(cand)
            if len(out) >= max_candidates:
                return out
    return out


def _discover_next_index(src: dict[str, Any], client, cfg: dict[str, Any]) -> list[dict[str, Any]]:
    discovery_cfg = (cfg.get("settings") or {}).get("discovery", {})
    max_candidates = int(discovery_cfg.get("max_candidates_per_source", 80))
    inc, exc = _compiled(src)
    page_url = src.get("url") or (src.get("urls") or [""])[0]
    text = client.get_text(page_url)
    data = parse_next_data(text)
    if not data:
        return []
    blob = json.dumps(data, ensure_ascii=False)
    raw_urls = set(re.findall(r"https?://[^\"'\\\s]+", blob))
    raw_urls |= {urljoin(page_url, p) for p in re.findall(r"[\"'](/[^\"'\\\s]+)[\"']", blob)}
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for url in raw_urls:
        url = url.split("\\")[0]
        if not _matches(inc, exc, url):
            continue
        cand = _candidate(src, url)
        if cand["url"] in seen:
            continue
        seen.add(cand["url"])
        out.append(cand)
        if len(out) >= max_candidates:
            break
    return out


def _local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _discover_rss(src: dict[str, Any], client, cfg: dict[str, Any]) -> list[dict[str, Any]]:
    discovery_cfg = (cfg.get("settings") or {}).get("discovery", {})
    max_candidates = int(discovery_cfg.get("max_candidates_per_source", 80))
    inc, exc = _compiled(src)
    urls = src.get("urls") or ([src["url"]] if src.get("url") else [])
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for feed_url in urls:
        try:
            text = client.get_text(feed_url)
            root = ET.fromstring(text)
        except Exception:  # noqa: BLE001
            continue
        for node in root.iter():
            if _local_tag(node.tag) != "item":
                continue
            link = ""
            title = ""
            date_hint = None
            for child in node:
                tag = _local_tag(child.tag)
                value = (child.text or "").strip()
                if tag == "link":
                    link = value or (child.attrib.get("href") or "")
                elif tag == "title":
                    title = clean_ws(value)
                elif tag in ("pubdate", "published", "updated", "date"):
                    date_hint = value or date_hint
            if not link or not _matches(inc, exc, link):
                continue
            cand = _candidate(src, link, date_hint=date_hint, title_hint=title)
            if cand["url"] in seen:
                continue
            seen.add(cand["url"])
            out.append(cand)
            if len(out) >= max_candidates:
                return out
    return out


_DISCOVERERS = {
    "sitemap": _discover_sitemap,
    "html_links": _discover_html_links,
    "next_index": _discover_next_index,
    "rss": _discover_rss,
}


def discover(cfg: dict[str, Any], client, source_id: str | None = None) -> tuple[list[dict[str, Any]], list[str]]:
    candidates: list[dict[str, Any]] = []
    warnings: list[str] = []
    for src in cfg.get("sources") or []:
        if not src.get("enabled", True):
            continue
        if source_id and src.get("id") != source_id:
            continue
        discoverer = _DISCOVERERS.get(src.get("type"))
        if discoverer is None:
            warnings.append(f"{src.get('id')}: 不支持的发现方式 {src.get('type')!r}")
            continue
        try:
            found = discoverer(src, client, cfg)
            candidates.extend(found)
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"{src.get('id')}: 发现失败 {exc}")

    order = {src.get("id"): index for index, src in enumerate(cfg.get("sources") or [])}
    candidates.sort(key=lambda c: (order.get(c["source_id"], 999), -c.get("priority", 0)))
    unique: list[dict[str, Any]] = []
    seen: set[str] = set()
    for cand in candidates:
        if cand["url"] in seen:
            continue
        seen.add(cand["url"])
        unique.append(cand)
    return unique, warnings
