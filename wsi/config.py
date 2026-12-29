"""Configuration loading."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "config" / "sources.yaml"


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    cfg_path = Path(path) if path else DEFAULT_CONFIG
    data = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    data.setdefault("settings", {})
    data.setdefault("sources", [])
    data["_path"] = str(cfg_path)
    data["_root"] = str(ROOT)
    return data


def settings(cfg: dict[str, Any]) -> dict[str, Any]:
    return cfg.get("settings", {})


def data_dir(cfg: dict[str, Any]) -> Path:
    base = Path(cfg["_root"])
    rel = settings(cfg).get("data_dir", "data")
    p = Path(rel)
    if not p.is_absolute():
        p = base / p
    p.mkdir(parents=True, exist_ok=True)
    return p


def db_path(cfg: dict[str, Any]) -> Path:
    return data_dir(cfg) / "state.sqlite3"


def briefings_dir(cfg: dict[str, Any]) -> Path:
    p = data_dir(cfg) / "briefings"
    p.mkdir(parents=True, exist_ok=True)
    return p
