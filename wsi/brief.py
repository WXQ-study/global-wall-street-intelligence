"""Daily Chinese briefing generation."""
from __future__ import annotations

import json
from datetime import date as date_cls
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader

from .config import briefings_dir, settings
from .llm import LlmClient, LlmError
from .store import all_analyzed_items, record_briefing
from .util import fmt_date, from_iso, local_today, local_tz, now_utc, to_iso, weekday_zh

TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates"

STANCE_CLASS = {"看多": "bull", "看空": "bear", "中性": "neutral", "观察": "watch"}

SYNTH_SYSTEM = """你是 Global Wall Street Intelligence（全球华尔街机构研究情报系统）的主编。
你需要把本期已提炼的机构研究情报，综合成一份克制的、可执行的中文每日简报要点。
注意：“本期”不等于“今天发布”：本期由编报窗口内发布的条目，以及目标日当天新分析的旧文补录组成；每条情报的发布日期、分析日期和是否补录见输入。

硬性要求：
1. 只依据提供的中文情报内容，不引入外部事实；信息不足时写“信息有限”，不要编造。
2. 区分“机构观点”与“事实”，使用“该机构认为/预计/指出”等表述。
3. 指出跨机构的分歧、共识与资金流向含义；不要堆砌形容词。
4. 引用观点时以原文发布日期为准；对旧文补录条目，须注明“旧文补录”或“原文发布于 X 日、本期新分析”，不得把旧文说成当期新发布。
5. 只输出一个 JSON 对象，不要 markdown 代码块、不要解释。

JSON 字段（必须全部出现）：
{
  "top_takeaways": ["3-5 条本期最值得关注的中文要点，具体、可执行；涉及旧文补录时注明发布日期/补录"],
  "themes": [{"title": "主题", "summary": "跨机构综合", "institutions": ["相关机构"], "assets": ["相关资产"], "implication": "对资产/行业/资金流向的含义"}],
  "consensus": [{"topic": "议题", "view": "多数机构的共同看法"}],
  "divergence": [{"topic": "议题", "views": "主要分歧及各自观点"}],
  "capital_flow_signals": ["机构观点中指向的资金流向/配置变化信号"],
  "watchlist": ["未来需要跟踪的催化剂或指标"]
}"""


def _payload(row) -> dict[str, Any]:
    try:
        data = json.loads(row["payload_json"] or "{}")
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _plain(text: Any) -> str:
    return str(text or "").strip()


def collect_items(
    conn,
    target_date: date_cls,
    lookback_days: int,
    tz_name: str,
) -> list[dict[str, Any]]:
    tz = local_tz(tz_name)
    start = datetime.combine(target_date - timedelta(days=lookback_days), datetime.min.time(), tzinfo=tz)
    end = datetime.combine(target_date + timedelta(days=1), datetime.min.time(), tzinfo=tz)
    items: list[dict[str, Any]] = []
    for row in all_analyzed_items(conn):
        published_dt = from_iso(row["published_at"])
        analyzed_dt = from_iso(row["analyzed_at"])
        published_in_window = published_dt is not None and start <= published_dt < end
        analyzed_on_target = analyzed_dt is not None and analyzed_dt.astimezone(tz).date() == target_date
        analyzed_in_window = analyzed_dt is not None and start <= analyzed_dt < end
        in_window = published_in_window or analyzed_on_target or (
            published_dt is None and analyzed_in_window
        )
        if not in_window:
            continue
        # 旧文补录：发布日期不在编报窗口内，但因目标日当天新完成分析而入选
        is_backfill = analyzed_on_target and not published_in_window
        data = _payload(row)
        try:
            importance = int(data.get("importance") or row["importance"] or 3)
        except Exception:  # noqa: BLE001
            importance = 3
        importance = max(1, min(5, importance))
        try:
            relevance = int(data.get("relevance", 3))
        except Exception:  # noqa: BLE001
            relevance = 3
        if relevance < 2:
            # 与市场研究无关的内容（生活/娱乐/纯宣传）不进入每日简报
            continue
        items.append(
            {
                "id": row["id"],
                "source_id": row["source_id"],
                "institution": row["institution"] or "",
                "institution_zh": row["institution_zh"] or row["institution"] or row["source_id"],
                "title": row["title"] or "",
                "title_zh": _plain(data.get("title_zh")) or row["title"] or "",
                "url": row["url"],
                "published_at": row["published_at"],
                "published_date": fmt_date(row["published_at"], tz_name),
                "analyzed_at": row["analyzed_at"],
                "analyzed_date": fmt_date(row["analyzed_at"], tz_name),
                "published_in_window": published_in_window,
                "is_backfill": is_backfill,
                "category": data.get("category") or row["category"] or "其他",
                "stance": data.get("stance") or row["stance"] or "观察",
                "stance_cls": STANCE_CLASS.get(data.get("stance") or row["stance"] or "观察", "watch"),
                "importance": importance,
                "stars": "★" * importance + "☆" * (5 - importance),
                "summary_zh": _plain(data.get("summary_zh")),
                "key_points_zh": [_plain(x) for x in _as_list(data.get("key_points_zh")) if _plain(x)],
                "notable_numbers": [_plain(x) for x in _as_list(data.get("notable_numbers")) if _plain(x)],
                "signals": [_plain(x) for x in _as_list(data.get("signals")) if _plain(x)],
                "risk_flags": [_plain(x) for x in _as_list(data.get("risk_flags")) if _plain(x)],
                "tags": [_plain(x) for x in _as_list(data.get("tags")) if _plain(x)],
                "regions": [_plain(x) for x in _as_list(data.get("regions")) if _plain(x)],
                "assets": [_plain(x) for x in _as_list(data.get("assets")) if _plain(x)],
                "information_completeness": data.get("information_completeness") or "full_text",
            }
        )
    items.sort(key=lambda it: it["published_at"] or "", reverse=True)
    items.sort(key=lambda it: -it["importance"])
    return items


def _fallback_synthesis(items: list[dict[str, Any]]) -> dict[str, Any]:
    takeaways = []
    for it in items[:4]:
        if it["summary_zh"]:
            takeaways.append(f"{it['institution_zh']}：{it['summary_zh']}")
    watchlist: list[str] = []
    for it in items:
        watchlist.extend(it["signals"][:1])
    return {
        "top_takeaways": takeaways,
        "themes": [],
        "consensus": [],
        "divergence": [],
        "capital_flow_signals": [],
        "watchlist": watchlist[:6],
        "source": "fallback",
    }


def _normalize_synthesis(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "top_takeaways": [_plain(x) for x in _as_list(payload.get("top_takeaways")) if _plain(x)][:6],
        "themes": [
            {
                "title": _plain(x.get("title")),
                "summary": _plain(x.get("summary")),
                "institutions": [_plain(y) for y in _as_list(x.get("institutions")) if _plain(y)],
                "assets": [_plain(y) for y in _as_list(x.get("assets")) if _plain(y)],
                "implication": _plain(x.get("implication")),
            }
            for x in _as_list(payload.get("themes"))
            if isinstance(x, dict)
        ],
        "consensus": [
            {"topic": _plain(x.get("topic")), "view": _plain(x.get("view"))}
            for x in _as_list(payload.get("consensus"))
            if isinstance(x, dict)
        ],
        "divergence": [
            {"topic": _plain(x.get("topic")), "views": _plain(x.get("views"))}
            for x in _as_list(payload.get("divergence"))
            if isinstance(x, dict)
        ],
        "capital_flow_signals": [_plain(x) for x in _as_list(payload.get("capital_flow_signals")) if _plain(x)],
        "watchlist": [_plain(x) for x in _as_list(payload.get("watchlist")) if _plain(x)],
        "source": "llm",
    }


def synthesize(llm: LlmClient, items: list[dict[str, Any]], cfg: dict[str, Any]) -> dict[str, Any]:
    lines = []
    for index, it in enumerate(items[:20], start=1):
        backfill = " | 旧文补录" if it.get("is_backfill") else ""
        lines.append(
            "[{n}] {inst} | 发布:{pub} | 分析:{ana}{backfill} | {title} | 类别:{cat} | 立场:{stance} | 重要度:{imp} | 摘要:{summary} | 标签:{tags}".format(
                n=index,
                inst=it["institution_zh"],
                pub=it.get("published_date") or "未知",
                ana=it.get("analyzed_date") or "未知",
                backfill=backfill,
                title=it["title_zh"],
                cat=it["category"],
                stance=it["stance"],
                imp=it["importance"],
                summary=it["summary_zh"],
                tags="、".join(it["tags"]),
            )
        )
    user_prompt = (
        "本期（编报窗口内发布 + 目标日新分析补录）提炼后的中文情报如下：\n\n"
        + "\n".join(lines)
        + "\n\n请输出综合概览 JSON。"
    )
    llm_cfg = settings(cfg).get("llm", {})
    payload = llm.chat_json(
        [
            {"role": "system", "content": SYNTH_SYSTEM},
            {"role": "user", "content": user_prompt},
        ],
        model=llm_cfg.get("synthesis_model") or llm_cfg.get("model"),
        max_tokens=int(llm_cfg.get("synthesis_max_tokens", 2000)),
    )
    return _normalize_synthesis(payload)


def build_context(
    cfg: dict[str, Any],
    conn,
    target_date: date_cls,
    items: list[dict[str, Any]],
    synthesis: dict[str, Any],
    lookback_days: int | None = None,
) -> dict[str, Any]:
    cfg_settings = settings(cfg)
    tz_name = cfg_settings.get("timezone", "Asia/Hong_Kong")
    if lookback_days is None:
        lookback_days = int(cfg_settings.get("brief", {}).get("lookback_days", 2))
    fetch_days = int(cfg_settings.get("lookback_days", 30))
    window_start = target_date - timedelta(days=lookback_days)
    # 说明用示例：编报窗口之外、目标日新分析的旧文
    example_published = target_date - timedelta(days=9)
    window_count = sum(1 for it in items if it.get("published_in_window"))
    backfill_count = sum(1 for it in items if it.get("is_backfill"))
    other_count = len(items) - window_count - backfill_count
    institutions: list[str] = []
    for it in items:
        if it["institution_zh"] not in institutions:
            institutions.append(it["institution_zh"])
    now = now_utc().astimezone(local_tz(tz_name))
    return {
        "date": target_date.isoformat(),
        "date_label": target_date.isoformat(),
        "weekday": weekday_zh(target_date),
        "items": items,
        "synthesis": synthesis,
        "institutions": institutions,
        "item_count": len(items),
        "window_start": window_start.isoformat(),
        "window_days": lookback_days,
        "fetch_days": fetch_days,
        "example_published": example_published.isoformat(),
        "window_count": window_count,
        "backfill_count": backfill_count,
        "other_count": max(0, other_count),
        "generated_at": now.strftime("%Y-%m-%d %H:%M"),
        "is_fallback": synthesis.get("source") == "fallback",
    }


def _env(autoescape: bool, module: str) -> Environment:
    return Environment(
        loader=FileSystemLoader(str(TEMPLATE_DIR)),
        autoescape=autoescape,
        trim_blocks=True,
        lstrip_blocks=True,
    )


def _write_index(conn, out_dir: Path, cfg: dict[str, Any]) -> None:
    rows = conn.execute(
        "SELECT date, item_count, created_at FROM briefings ORDER BY date DESC LIMIT 90"
    ).fetchall()
    entries = [dict(r) for r in rows]
    template = _env(True, "index").get_template("index.html.j2")
    html_out = template.render(entries=entries, generated_at=now_utc().astimezone(local_tz(settings(cfg).get("timezone", "Asia/Hong_Kong"))).strftime("%Y-%m-%d %H:%M"))
    (out_dir / "index.html").write_text(html_out, encoding="utf-8")


def generate_brief(
    cfg: dict[str, Any],
    conn,
    target_date: date_cls | None = None,
    lookback_days: int | None = None,
    llm: LlmClient | None = None,
    quiet: bool = False,
) -> dict[str, Any]:
    tz_name = settings(cfg).get("timezone", "Asia/Hong_Kong")
    target_date = target_date or local_today(tz_name)
    brief_cfg = settings(cfg).get("brief", {})
    if lookback_days is None:
        lookback_days = int(brief_cfg.get("lookback_days", 2))
    items = collect_items(conn, target_date, lookback_days, tz_name)
    max_items = int(brief_cfg.get("max_items", 20))
    if len(items) > max_items:
        items = items[:max_items]

    synthesis: dict[str, Any]
    warnings: list[str] = []
    if len(items) >= 2:
        try:
            if llm is None:
                llm = LlmClient(cfg)
            synthesis = synthesize(llm, items, cfg)
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"综合概览生成失败，已使用回退摘要：{exc}")
            synthesis = _fallback_synthesis(items)
    else:
        synthesis = _fallback_synthesis(items)

    context = build_context(cfg, conn, target_date, items, synthesis, lookback_days=lookback_days)
    out_dir = briefings_dir(cfg)
    md_template = _env(False, "md").get_template("brief.md.j2")
    html_template = _env(True, "html").get_template("brief.html.j2")
    markdown = md_template.render(**context)
    html = html_template.render(**context)
    md_path = out_dir / f"{target_date.isoformat()}.md"
    html_path = out_dir / f"{target_date.isoformat()}.html"
    md_path.write_text(markdown, encoding="utf-8")
    html_path.write_text(html, encoding="utf-8")
    (out_dir / "latest.md").write_text(markdown, encoding="utf-8")
    (out_dir / "latest.html").write_text(html, encoding="utf-8")
    record_briefing(
        conn,
        target_date.isoformat(),
        str(md_path),
        str(html_path),
        to_iso(now_utc()) or "",
        len(items),
    )
    _write_index(conn, out_dir, cfg)
    return {
        "date": target_date.isoformat(),
        "markdown_path": str(md_path),
        "html_path": str(html_path),
        "item_count": len(items),
        "warnings": warnings,
        "synthesis": synthesis,
    }
