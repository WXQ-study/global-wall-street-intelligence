"""LLM client (OpenAI-compatible chat completions)."""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any

import requests
import yaml

from .config import settings


class LlmError(Exception):
    pass


def _read_env_file(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        out[key.strip()] = value.strip().strip('"').strip("'")
    return out


def resolve_api_key(cfg: dict[str, Any]) -> str | None:
    for env_name in ("DEEPSEEK_API_KEY", "LLM_API_KEY", "OPENAI_API_KEY"):
        if os.environ.get(env_name):
            return os.environ[env_name]
    env_file = _read_env_file(Path(cfg["_root"]) / ".env")
    for env_name in ("DEEPSEEK_API_KEY", "LLM_API_KEY", "OPENAI_API_KEY"):
        if env_file.get(env_name):
            return env_file[env_name]
    llm_cfg = settings(cfg).get("llm", {})
    if llm_cfg.get("use_dsh_credentials", True):
        cred = Path.home() / ".dsh" / ".credentials.yaml"
        if cred.exists():
            try:
                data = yaml.safe_load(cred.read_text(encoding="utf-8")) or {}
                key = (data.get("refs") or {}).get("DEEPSEEK_API_KEY")
                if key:
                    return str(key)
            except Exception:  # noqa: BLE001
                pass
    default_key = llm_cfg.get("api_key")
    return str(default_key) if default_key else None


def _parse_json_content(content: str) -> dict[str, Any]:
    text = (content or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        obj = json.loads(text)
        if isinstance(obj, dict):
            return obj
    except Exception:  # noqa: BLE001
        pass
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        candidate = text[start : end + 1]
        try:
            obj = json.loads(candidate)
            if isinstance(obj, dict):
                return obj
        except Exception:  # noqa: BLE001
            candidate = re.sub(r",\s*([}\]])", r"\1", candidate)
            try:
                obj = json.loads(candidate)
                if isinstance(obj, dict):
                    return obj
            except Exception:  # noqa: BLE001
                pass
    raise LlmError(f"LLM 返回内容不是合法 JSON：{text[:200]!r}")


class LlmClient:
    def __init__(self, cfg: dict[str, Any]) -> None:
        self.cfg = cfg
        llm_cfg = settings(cfg).get("llm", {})
        key = resolve_api_key(cfg)
        if not key:
            raise LlmError(
                "未找到 LLM API Key。请设置环境变量 DEEPSEEK_API_KEY，或在项目根目录 .env 写入，"
                "或确认 ~/.dsh/.credentials.yaml 中存在 refs.DEEPSEEK_API_KEY。"
            )
        self.api_key = key
        self.base_url = str(llm_cfg.get("base_url") or "https://api.deepseek.com").rstrip("/")
        self.model = str(llm_cfg.get("model") or "deepseek-flash")
        self.synthesis_model = str(llm_cfg.get("synthesis_model") or self.model)
        self.temperature = float(llm_cfg.get("temperature", 0.2))
        self.max_tokens = int(llm_cfg.get("max_tokens", 1800))
        self.timeout = int(llm_cfg.get("timeout", 120))
        http_cfg = settings(cfg).get("http", {})
        self.retries = int(llm_cfg.get("retries", 3))
        self._session = requests.Session()

    def chat_json(
        self,
        messages: list[dict[str, str]],
        model: str | None = None,
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> dict[str, Any]:
        url = self.base_url + "/chat/completions"
        payload: dict[str, Any] = {
            "model": model or self.model,
            "messages": messages,
            "temperature": self.temperature if temperature is None else temperature,
            "max_tokens": max_tokens or self.max_tokens,
            "stream": False,
            "response_format": {"type": "json_object"},
        }
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        last_exc: Exception | None = None
        for attempt in range(self.retries):
            try:
                resp = self._session.post(url, headers=headers, json=payload, timeout=self.timeout)
                if resp.status_code == 400 and "response_format" in resp.text:
                    payload.pop("response_format", None)
                    resp = self._session.post(url, headers=headers, json=payload, timeout=self.timeout)
                if resp.status_code in (429, 500, 502, 503, 504):
                    raise LlmError(f"LLM HTTP {resp.status_code}: {resp.text[:200]}")
                if resp.status_code >= 400:
                    raise LlmError(f"LLM HTTP {resp.status_code}: {resp.text[:300]}")
                data = resp.json()
                choices = data.get("choices") or []
                if not choices:
                    raise LlmError(f"LLM 没有返回 choices: {str(data)[:200]}")
                message = choices[0].get("message") or {}
                content = message.get("content") or ""
                finish_reason = choices[0].get("finish_reason")
                if finish_reason == "length" and payload.get("max_tokens", 0) < 8000:
                    # Output was cut off; retry once with a larger budget instead of
                    # failing on a truncated JSON document.
                    payload["max_tokens"] = min(8000, int(payload.get("max_tokens", 1800) * 2))
                    last_exc = LlmError("LLM 输出被截断（finish_reason=length），正在加大 max_tokens 重试")
                    continue
                return _parse_json_content(content)
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                if attempt < self.retries - 1:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                break
        raise LlmError(f"LLM 调用失败：{last_exc}")
