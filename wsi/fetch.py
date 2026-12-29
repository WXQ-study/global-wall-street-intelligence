"""Fetch pipeline: discover candidate URLs, extract article text, store items."""
from __future__ import annotations

import json
from datetime import timedelta
from typing import Any
from urllib.parse import unquote, urlparse

from .config import settings
from .discover import discover
from .extract import extract_article
from .store import insert_item, item_id_by_url
from .util import (
    clean_ws,
    from_iso,
    is_mostly_english,
    now_utc,
    parse_datetime,
    sha256,
    to_iso,
)


def _title_from_url(url: str) -> str:
    slug = unquote(urlparse(url).path.rstrip("/").rsplit("/", 1)[-1])
    slug = slug.rsplit(".", 1)[0]
    title = clean_ws(slug.replace("-", " ").replace("_", " "))
    return title[:120]


def fetch_items(
    cfg: dict[str, Any],
    client,
    conn,
    source_id: str | None = None,
    limit: int | None = None,
    quiet: bool = False,
) -> dict[str, Any]:
    """Fetch new items for enabled sources (or one source).

    Returns a stats dict; never raises for per-candidate errors (they go to
    ``warnings`` and ``failed``), so one bad page cannot abort a daily run.
    """
    st = settings(cfg)
    window_days = int(st.get("lookback_days", 12))
    cutoff = now_utc() - timedelta(days=window_days)
    min_chars = int(st.get("min_content_chars", 400))
    max_per_source = int(st.get("max_items_per_source", 4))
    if limit is not None:
        max_per_source = max(0, int(limit))
    disc = st.get("discovery", {})
    max_scan = int(disc.get("max_scan_per_source", 30))

    sources = {
        s["id"]: s
        for s in (cfg.get("sources") or [])
        if s.get("enabled", True)
    }
    candidates, warnings = discover(cfg, client, source_id=source_id)
    stats: dict[str, Any] = {
        "candidates": len(candidates),
        "fetched": 0,
        "undated": 0,
        "skipped_existing": 0,
        "skipped_old": 0,
        "skipped_short": 0,
        "skipped_language": 0,
        "failed": 0,
        "sources": {},
        "warnings": list(warnings),
    }
    scan_count: dict[str, int] = {}
    for sid in sources:
        stats["sources"][sid] = {"fetched": 0, "scanned": 0, "failed": 0, "stopped": False}
        scan_count[sid] = 0

    for cand in candidates:
        sid = cand["source_id"]
        src = sources.get(sid)
        if src is None:
            continue
        sstat = stats["sources"].setdefault(
            sid, {"fetched": 0, "scanned": 0, "failed": 0, "stopped": False}
        )
        if sstat["fetched"] >= max_per_source or scan_count.get(sid, 0) >= max_scan:
            sstat["stopped"] = True
            continue
        url = cand["url"]
        if item_id_by_url(conn, url):
            stats["skipped_existing"] += 1
            continue
        hint_dt = parse_datetime(cand.get("date_hint")) if cand.get("date_hint") else None
        if hint_dt is not None and hint_dt < cutoff:
            stats["skipped_old"] += 1
            continue
        scan_count[sid] = scan_count.get(sid, 0) + 1
        sstat["scanned"] += 1
        try:
            html = client.get_text(url)
        except Exception as exc:  # noqa: BLE001
            stats["failed"] += 1
            sstat["failed"] += 1
            stats["warnings"].append(f"{sid}: 抓取失败 {url} — {exc}")
            continue
        try:
            article = extract_article(html, url, extractor=src.get("extractor", "auto"))
        except Exception as exc:  # noqa: BLE001
            stats["failed"] += 1
            sstat["failed"] += 1
            stats["warnings"].append(f"{sid}: 解析失败 {url} — {exc}")
            continue
        text = article.get("text") or ""
        title = article.get("title") or cand.get("title_hint") or ""
        if not title:
            title = _title_from_url(url)
        if len(text) < min_chars:
            stats["skipped_short"] += 1
            continue
        if not is_mostly_english(text):
            stats["skipped_language"] += 1
            continue
        published_at = article.get("published_at")
        if not published_at and hint_dt is not None:
            published_at = to_iso(hint_dt)
        if published_at:
            pub_dt = from_iso(published_at)
            if pub_dt is not None and pub_dt < cutoff:
                stats["skipped_old"] += 1
                continue
        else:
            stats["undated"] += 1
        meta = {
            "description": article.get("description") or "",
            "extractor": src.get("extractor", "auto"),
            "date_missing": published_at is None,
            "candidate_date_hint": cand.get("date_hint"),
            "candidate_title_hint": cand.get("title_hint") or "",
            "html_len": len(html),
        }
        insert_item(
            conn,
            source_id=sid,
            institution=src.get("name") or src.get("institution") or sid,
            institution_zh=src.get("name_zh") or src.get("name") or sid,
            url=url,
            title=title,
            published_at=published_at,
            fetched_at=to_iso(now_utc()),
            language="en",
            content_text=text,
            content_hash=sha256(text),
            status="fetched",
            error=None,
            meta_json=json.dumps(meta, ensure_ascii=False),
        )
        stats["fetched"] += 1
        sstat["fetched"] += 1
        if not quiet:
            inst = src.get("name_zh") or src.get("name") or sid
            date_label = (published_at or "无日期")[:10]
            print(f"[fetch] {inst} | {title[:80]} | {date_label} | {len(text)} 字符", flush=True)

    return stats
