"""LLM analysis of single research items."""
from __future__ import annotations

from typing import Any

from .util import clean_ws, truncate

CATEGORIES = ["宏观", "股票", "固收", "外汇", "大宗商品", "行业", "策略", "资本流动", "其他"]
STANCES = ["看多", "看空", "中性", "观察"]

SYSTEM_PROMPT = """你是 Global Wall Street Intelligence（全球华尔街机构研究情报系统）的资深研究分析师。
你的任务是把大型金融机构公开的英文研究/观点，提炼成克制、准确、可执行的中文情报。

硬性要求：
1. 只使用用户提供的原文内容，不补充原文没有的事实；原文没提到的，不要猜测。
2. 严格区分“机构观点”与“事实”：用“该机构认为/预计/指出”等表述。
3. 保留关键数字、时间范围、资产名称和机构名称，数字不要改写或换算；美元金额须换算准确（$1 billion = 10亿美元，$1 trillion = 1万亿美元），同一数字不要出现互相矛盾的中文金额；必要时在括号内保留原文写法（如“$600 billion”）。
4. 原文可能是网页抽取的正文，夹带导航、免责声明或订阅提示，请忽略与主题无关的模板内容。
5. 如果原文只是摘要/简介而非全文，information_completeness 填 "summary_only"；否则填 "full_text"。
6. 只输出一个 JSON 对象，不要 markdown 代码块、不要任何解释文字。

JSON 字段（必须全部出现）：
{
  "title_zh": "准确简洁的中文标题，不超过 40 字",
  "summary_zh": "1-2 句话的核心结论",
  "category": "宏观|股票|固收|外汇|大宗商品|行业|策略|资本流动|其他 之一",
  "stance": "看多|看空|中性|观察 之一",
  "importance": 1 到 5 的整数（5=对市场影响最大）,
  "relevance": 1 到 5 的整数（5=直接涉及经济、行业、资产价格或资本流动；1=与市场研究无关的生活/娱乐/企业宣传类内容）,
  "information_completeness": "full_text 或 summary_only",
  "regions": ["涉及的国家/地区"],
  "sectors": ["涉及的行业"],
  "assets": ["涉及的资产类别或具体资产"],
  "key_points_zh": ["3-5 条核心观点/论据，每条一句话"],
  "notable_numbers": ["原文中的关键数字/预测，含时间和口径；没有就空数组"],
  "signals": ["可跟踪的验证信号/催化剂；没有就空数组"],
  "risk_flags": ["风险或反面情形；没有就空数组"],
  "tags": ["3-6 个主题标签"]
}"""


def _str_list(value: Any) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)):
        return []
    out: list[str] = []
    for item in value:
        if item is None:
            continue
        text = clean_ws(str(item))
        if text and text not in out:
            out.append(text)
    return out


def normalize_analysis(payload: dict[str, Any], item: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    result["title_zh"] = clean_ws(str(payload.get("title_zh") or "")) or clean_ws(str(item.get("title") or ""))
    result["summary_zh"] = clean_ws(str(payload.get("summary_zh") or ""))

    category = clean_ws(str(payload.get("category") or ""))
    result["category"] = category if category in CATEGORIES else "其他"
    stance = clean_ws(str(payload.get("stance") or ""))
    result["stance"] = stance if stance in STANCES else "观察"

    try:
        importance = int(round(float(payload.get("importance", 3))))
    except Exception:  # noqa: BLE001
        importance = 3
    importance = max(1, min(5, importance))
    result["importance"] = importance

    try:
        relevance = int(round(float(payload.get("relevance", 3))))
    except Exception:  # noqa: BLE001
        relevance = 3
    result["relevance"] = max(1, min(5, relevance))

    completeness = clean_ws(str(payload.get("information_completeness") or "full_text")).lower()
    result["information_completeness"] = completeness if completeness in {"full_text", "summary_only"} else "full_text"

    result["regions"] = _str_list(payload.get("regions"))
    result["sectors"] = _str_list(payload.get("sectors"))
    result["assets"] = _str_list(payload.get("assets"))
    result["key_points_zh"] = _str_list(payload.get("key_points_zh"))
    result["notable_numbers"] = _str_list(payload.get("notable_numbers"))
    result["signals"] = _str_list(payload.get("signals"))
    result["risk_flags"] = _str_list(payload.get("risk_flags"))
    result["tags"] = _str_list(payload.get("tags"))

    if not result["key_points_zh"] and result["summary_zh"]:
        result["key_points_zh"] = [result["summary_zh"]]
    if not result["tags"]:
        result["tags"] = [result["category"]]
    return result


def analyze_item(llm, item: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    text = truncate(item.get("content_text") or "", 10000)
    user_prompt = (
        f"机构：{item.get('institution') or item.get('source_id')}\n"
        f"标题：{item.get('title') or ''}\n"
        f"发布日期：{item.get('published_at') or '未知'}\n"
        f"链接：{item.get('url') or ''}\n\n"
        f"原文（英文，网页抽取）：\n{text}\n\n"
        "请按系统要求输出中文情报 JSON。"
    )
    llm_cfg = (cfg.get("settings") or {}).get("llm", {})
    payload = llm.chat_json(
        [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        model=llm_cfg.get("model"),
        max_tokens=int(llm_cfg.get("item_max_tokens", 1800)),
    )
    return normalize_analysis(payload, item)
