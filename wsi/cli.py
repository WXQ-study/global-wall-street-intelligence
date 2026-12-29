"""Command line interface."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date as date_cls

from . import __version__
from .analyze import analyze_item
from .brief import generate_brief
from .config import db_path, load_config, settings
from .discover import discover
from .fetch import fetch_items
from .http import HttpClient
from .llm import LlmClient, LlmError
from .store import (
    counts,
    init_db,
    pending_items,
    recent_items,
    record_run,
    save_analysis,
    set_item_error,
)
from .util import now_utc, to_iso


def _http_client(cfg) -> HttpClient:
    http_cfg = settings(cfg).get("http", {})
    return HttpClient(
        timeout=int(http_cfg.get("timeout", 40)),
        retries=int(http_cfg.get("retries", 3)),
        backoff=float(http_cfg.get("backoff", 1.5)),
        respect_robots=bool(http_cfg.get("respect_robots", True)),
        delay=float(http_cfg.get("delay", 0.3)),
    )


def _open(cfg):
    return init_db(db_path(cfg))


def analyze_pending(cfg, conn, limit: int = 20, quiet: bool = False) -> dict:
    rows = pending_items(conn, limit=limit)
    if not rows:
        if not quiet:
            print("没有待分析的条目。", flush=True)
        return {"analyzed": 0, "failed": 0, "remaining": 0}
    llm = LlmClient(cfg)
    stats = {"analyzed": 0, "failed": 0}
    for row in rows:
        item = dict(row)
        url = item.get("url") or ""
        try:
            payload = analyze_item(llm, item, cfg)
        except Exception as exc:  # noqa: BLE001
            stats["failed"] += 1
            set_item_error(conn, int(item["id"]), str(exc))
            print(f"[analyze] 失败 {url} — {exc}", file=sys.stderr)
            continue
        save_analysis(conn, int(item["id"]), payload, llm.model, to_iso(now_utc()) or "")
        stats["analyzed"] += 1
        if not quiet:
            print(
                f"[analyze] {item.get('institution_zh') or ''} | {payload.get('title_zh')} | "
                f"{payload.get('category')}/{payload.get('stance')} | {payload.get('importance')}★",
                flush=True,
            )
    return stats


def cmd_discover(cfg, args) -> int:
    client = _http_client(cfg)
    candidates, warnings = discover(cfg, client, source_id=args.source)
    for warning in warnings:
        print(f"[warn] {warning}", file=sys.stderr)
    if args.json:
        print(json.dumps(candidates, ensure_ascii=False, indent=2))
        return 0
    print(f"共发现 {len(candidates)} 个候选链接")
    by_source: dict[str, list[dict]] = {}
    for cand in candidates:
        by_source.setdefault(cand["source_id"], []).append(cand)
    for sid, items in by_source.items():
        print(f"\n[{sid}] {len(items)} 个")
        for cand in items[: args.limit]:
            date_hint = (cand.get("date_hint") or "")[:10]
            print(f"  {date_hint:10} {cand['url']}")
    return 0


def cmd_fetch(cfg, args) -> int:
    conn = _open(cfg)
    started = to_iso(now_utc()) or ""
    stats = fetch_items(
        cfg, _http_client(cfg), conn, source_id=args.source, limit=args.limit, quiet=args.quiet
    )
    record_run(conn, "fetch", started, to_iso(now_utc()) or "", stats)
    print(
        f"抓取完成：候选 {stats['candidates']}，新增 {stats['fetched']}，失败 {stats['failed']}，"
        f"已存在 {stats['skipped_existing']}，过期 {stats['skipped_old']}，"
        f"太短 {stats['skipped_short']}，非英文 {stats['skipped_language']}",
        flush=True,
    )
    for warning in stats["warnings"][:15]:
        print(f"[warn] {warning}", file=sys.stderr)
    return 0


def cmd_analyze(cfg, args) -> int:
    conn = _open(cfg)
    started = to_iso(now_utc()) or ""
    stats = analyze_pending(cfg, conn, limit=args.limit, quiet=args.quiet)
    stats["remaining"] = len(pending_items(conn, limit=1000))
    record_run(conn, "analyze", started, to_iso(now_utc()) or "", stats)
    print(
        f"分析完成：成功 {stats['analyzed']}，失败 {stats['failed']}，剩余待分析 {stats['remaining']}",
        flush=True,
    )
    return 0


def cmd_brief(cfg, args) -> int:
    conn = _open(cfg)
    target = date_cls.fromisoformat(args.date) if args.date else None
    result = generate_brief(cfg, conn, target_date=target, lookback_days=args.lookback)
    for warning in result.get("warnings") or []:
        print(f"[warn] {warning}", file=sys.stderr)
    print(f"简报已生成：{result['html_path']}", flush=True)
    print(f"Markdown：{result['markdown_path']}", flush=True)
    print(f"条目数：{result['item_count']}", flush=True)
    if result.get("synthesis", {}).get("source") == "fallback":
        print("（综合概览使用回退摘要）", flush=True)
    return 0


def cmd_run(cfg, args) -> int:
    conn = _open(cfg)
    if not args.no_fetch:
        started = to_iso(now_utc()) or ""
        stats = fetch_items(
            cfg, _http_client(cfg), conn, source_id=args.source, limit=args.limit, quiet=args.quiet
        )
        record_run(conn, "fetch", started, to_iso(now_utc()) or "", stats)
        if not args.quiet:
            print(
                f"抓取完成：候选 {stats['candidates']}，新增 {stats['fetched']}，失败 {stats['failed']}",
                flush=True,
            )
        for warning in stats["warnings"][:10]:
            print(f"[warn] {warning}", file=sys.stderr)
    if not args.no_analyze:
        started = to_iso(now_utc()) or ""
        stats = analyze_pending(cfg, conn, limit=args.analyze_limit, quiet=args.quiet)
        stats["remaining"] = len(pending_items(conn, limit=1000))
        record_run(conn, "analyze", started, to_iso(now_utc()) or "", stats)
        if not args.quiet:
            print(
                f"分析完成：成功 {stats['analyzed']}，失败 {stats['failed']}，剩余待分析 {stats['remaining']}",
                flush=True,
            )
    if not args.no_brief:
        target = date_cls.fromisoformat(args.date) if args.date else None
        result = generate_brief(cfg, conn, target_date=target, lookback_days=args.lookback)
        for warning in result.get("warnings") or []:
            print(f"[warn] {warning}", file=sys.stderr)
        if not args.quiet:
            print(f"简报已生成：{result['html_path']}（{result['item_count']} 条）", flush=True)
    return 0


def cmd_status(cfg, args) -> int:
    conn = _open(cfg)
    print(json.dumps(counts(conn), ensure_ascii=False, indent=2))
    if args.recent:
        rows = recent_items(conn, limit=args.recent)
        print("\n最近条目：")
        for row in rows:
            title = (row["title"] or "")[:80]
            print(f"  #{row['id']} [{row['source_id']}] {row['status']} | {title}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--config", default=None, help="配置文件路径（默认 config/sources.yaml）")

    parser = argparse.ArgumentParser(
        prog="wsi",
        description="Global Wall Street Intelligence — 全球华尔街机构研究情报系统",
    )
    parser.add_argument(
        "--version", action="version", version=f"Global Wall Street Intelligence {__version__}"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("discover", parents=[common], help="发现候选文章链接")
    p.add_argument("--source", help="只处理某个来源 id")
    p.add_argument("--json", action="store_true", help="以 JSON 输出")
    p.add_argument("--limit", type=int, default=10, help="每个来源最多展示多少条")
    p.set_defaults(func=cmd_discover)

    p = sub.add_parser("fetch", parents=[common], help="抓取并解析文章，写入本地数据库")
    p.add_argument("--source", help="只处理某个来源 id")
    p.add_argument("--limit", type=int, default=None, help="每个来源最多抓取多少条")
    p.add_argument("--quiet", action="store_true")
    p.set_defaults(func=cmd_fetch)

    p = sub.add_parser("analyze", parents=[common], help="用 LLM 分析待处理文章")
    p.add_argument("--limit", type=int, default=20, help="本次最多分析多少条")
    p.add_argument("--quiet", action="store_true")
    p.set_defaults(func=cmd_analyze)

    p = sub.add_parser("brief", parents=[common], help="生成中文每日简报")
    p.add_argument("--date", help="目标日期 YYYY-MM-DD（默认今天）")
    p.add_argument("--lookback", type=int, default=None, help="编报窗口回看天数（默认 2，含目标日共 3 天）")
    p.set_defaults(func=cmd_brief)

    p = sub.add_parser("run", parents=[common], help="一键运行：抓取 → 分析 → 简报")
    p.add_argument("--source", help="只处理某个来源 id（仅影响抓取）")
    p.add_argument("--limit", type=int, default=None, help="每个来源最多抓取多少条")
    p.add_argument("--analyze-limit", type=int, default=20, help="本次最多分析多少条")
    p.add_argument("--date", help="目标日期 YYYY-MM-DD（默认今天）")
    p.add_argument("--lookback", type=int, default=None, help="编报窗口回看天数（默认 2，含目标日共 3 天）")
    p.add_argument("--quiet", action="store_true")
    p.add_argument("--no-fetch", action="store_true")
    p.add_argument("--no-analyze", action="store_true")
    p.add_argument("--no-brief", action="store_true")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("status", parents=[common], help="查看数据库统计与最近条目")
    p.add_argument("--recent", type=int, default=10)
    p.set_defaults(func=cmd_status)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    cfg = load_config(args.config)
    try:
        return int(args.func(cfg, args))
    except LlmError as exc:
        print(f"LLM 错误：{exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("已中断。", file=sys.stderr)
        return 130
