# Global Wall Street Intelligence

**版本：v1.0.0** ｜ 发布日期：2026-12-29

全球华尔街机构研究情报系统。它持续追踪全球大型金融机构官网公开的英文原始研究/观点，抽取正文、用 LLM 提炼成结构化中文情报，并汇总为每日中文简报（Markdown + HTML）。

重点不是普通财经新闻，而是回答：**大型机构如何判断全球经济、行业、资产价格与资本流向。**

---

## 当前能做什么

- **发现**：从机构官网的 sitemap、索引页、RSS 中发现最新研究文章（当前接入 4 家机构）。
- **抓取与抽取**：抓取 HTML 正文并保留标题、发布日期、原文链接；按站点做定向抽取（高盛 `__NEXT_DATA__`、摩根大通 `.cmp-text`），其余用通用正文抽取。
- **逐条中文提炼**：调用 LLM（默认 DeepSeek）输出中文标题、一句话结论、类别、立场、重要度、核心观点、关键数字、跟踪信号、风险提示、标签；同时判断内容与市场研究的相关度。
- **每日简报**：生成当日要点、机构观点速览表、重点情报卡片、跨机构主题与资金流向、共识/分歧、跟踪清单。
- **本地数据库**：SQLite 保存原文、结构化分析、运行记录和简报索引，避免重复抓取，支持增量更新。

当前接入（tier 1）：

| 机构 | id | 发现方式 | 正文抽取 | 备注 |
|---|---|---|---|---|
| 高盛 Goldman Sachs | `goldman_sachs` | sitemap（`sitemap-1.xml`） | `gs_next`（`__NEXT_DATA__` 中的 `text`/`body`/`copy` 等字段） | 只取 articles、the-markets、outlooks、goldman-sachs-research；排除播客与 top-of-mind 博客、PDF |
| 摩根士丹利 Morgan Stanley | `morgan_stanley` | sitemap | `auto`（通用正文抽取） | 日期来自 meta `content_publishedat` |
| 摩根大通 J.P. Morgan | `jpmorgan` | sitemap（`/US/en/sitemap.xml`） | `jpm`（`.cmp-text` 区块） | 只取 global-research、markets-and-economy、research |
| 德意志银行研究 Deutsche Bank Research | `deutsche_bank` | 首页链接（`html_links`） | `auto` | 抓取首页的 `PROD…` HTML 文章/报告；PDF 暂不支持 |

---

## 快速开始

环境：Windows（也可在 Linux/macOS 运行），Python 3.10+（开发环境 3.13.1）。依赖只有 `requests`、`PyYAML`、`Jinja2`。

```powershell
cd .\wallstreet-intel
python -m pip install -r requirements.txt

# 配置 LLM API Key（三种方式任选其一，优先级从上到下）
# 1. 环境变量
$env:DEEPSEEK_API_KEY = "sk-..."
# 2. 项目根目录 .env（参考 .env.example）
# 3. 复用本机 DSH 凭据：~/.dsh/.credentials.yaml 中的 refs.DEEPSEEK_API_KEY

# 查看版本
python -m wsi --version
# 看状态
python -m wsi status --recent 5
# 先看看发现了哪些候选链接
python -m wsi discover --limit 5
# 一键：抓取 -> 分析 -> 生成简报
python -m wsi run
```

完成后打开：

- `data/briefings/latest.html`（最新简报，可直接用浏览器打开）
- `data/briefings/index.html`（历史简报索引）
- `data/briefings/YYYY-MM-DD.md`（Markdown 版本）

也可以分步运行：

```powershell
python -m wsi fetch          # 抓取并入库
python -m wsi analyze        # 用 LLM 分析待处理条目
python -m wsi brief          # 只用已有分析生成简报
python -m wsi brief --date 2026-12-29 --lookback 2
python -m wsi run --limit 2 --analyze-limit 10
```

常用参数：`--source <id>` 只处理某个来源；`--limit N` 每个来源最多抓 N 条；`--quiet` 减少日志；`run --no-fetch / --no-analyze / --no-brief` 跳过对应阶段。

---

## 侧边栏插件（DeepSeek Harness）

使用 DeepSeek Harness 的桌面端 / Web 界面时，项目自带一个本地插件，在左侧导航加入 **华尔街情报** 入口，全部点按操作：

- **一键更新**（抓取 → 分析 → 生成简报）、**生成简报**、**分析新文章**、**抓取原文**
- 日期下拉切换历史简报，查看任务状态与日志，`打开完整网页版 ↗`

安装（已在本机 `desktop` profile 安装）：

```powershell
dsh plugin --profile desktop add .\wallstreet-intel\dsh-plugin\dsh-wsi-intel
```

安装后左侧栏会出现「华尔街情报」（若未显示，刷新页面或重启应用）。插件按本项目的 `data/briefings` 读取简报，并以子进程运行 `python -m wsi ...`；项目路径与 Python 路径可用 `WSI_ROOT` / `WSI_PYTHON` 覆盖。详见 `dsh-plugin/dsh-wsi-intel/README.md`。

---

## 工作原理

```
config/sources.yaml
      │
      ▼
[discover]  sitemap / html_links / next_index / rss
      │  生成候选 {source_id, url, date_hint, title_hint}
      ▼
[fetch]     去重 → 日期窗口 → 抓取 → 抽取正文/标题/日期
      │      校验：正文长度、是否英文、是否有发布日期
      ▼
state.sqlite3: items (status=fetched)
      │
      ▼
[analyze]   LLM 逐条 → 中文结构化 JSON
      │      保存 analyses，items.status=analyzed
      ▼
[brief]     按日期窗口收集条目 → LLM 综合 → Markdown/HTML + index
```

### 关键规则

- **抓取窗口**：`settings.lookback_days`（默认 30 天）内发布/更新的文章进入抓取；发布频率低的机构（如 JPM）也能覆盖。该窗口只约束抓取阶段。
- **每来源上限**：`settings.max_items_per_source`（默认 4 条/次），`max_scan_per_source`（默认 30 个候选）防止误抓太多。
- **日期策略**：优先用页面 meta/JSON-LD 中的发布日期；缺失时回退到 sitemap lastmod；整页都取不到日期时仍保留并标记 `date_missing`。
- **相关度过滤**：LLM 为每条内容打 `relevance`（1–5），低于 2（如生活/娱乐/纯宣传）不进入简报。
- **编报窗口**：`settings.brief.lookback_days`（默认 2 天）指“目标日及其前 2 天”，即 D-2 至 D 共 3 个自然日内发布的文章。
- **旧文补录**：目标日（D）当天新完成分析的旧文，即使发布日期早于编报窗口，也补入 D 日简报并标注“旧文补录”。
- **引用日期**：一律以原文发布日期为准，补录条目同时标注分析日期。例：12 月 20 日发布、12 月 29 日分析的文章进入 12 月 29 日简报，标注“发布 2026-12-20 · 分析 2026-12-29（补录）”，不写成“12 月 29 日发布”。
- **失败处理**：单条抓取/分析失败不中断整次运行；错误写入 `items.error`，下次 `analyze` 自动重试。
- **LLM 输出截断**：`finish_reason=length` 时自动加大 `max_tokens` 重试一次，减少长报告 JSON 被截断导致的失败。
- **回退**：LLM 不可用或条目少于 2 条时，简报会使用本地回退摘要（不中断生成）。

---

## 配置

`config/sources.yaml` 分为 `settings` 与 `sources` 两部分。

### settings

| 键 | 默认 | 说明 |
|---|---|---|
| `timezone` | `Asia/Hong_Kong` | 简报日期与显示时区 |
| `data_dir` | `data` | 数据目录（SQLite、简报） |
| `lookback_days` | 30 | 抓取阶段只处理最近 N 天的文章 |
| `max_items_per_source` | 4 | 每来源每次最多新增条数 |
| `min_content_chars` | 400 | 少于该字符数视为抽取失败 |
| `discovery.max_candidates_per_source` | 80 | 每来源候选数上限 |
| `discovery.follow_index_limit` | 5 | sitemap index 最多跟进子 sitemap 数 |
| `discovery.max_scan_per_source` | 30 | 每来源最多尝试抓取的候选数 |
| `http.respect_robots` | `true` | 抓取前检查 robots.txt |
| `http.delay` | 0.3 | 请求间隔（秒） |
| `llm.base_url` | `https://api.deepseek.com` | OpenAI 兼容接口地址 |
| `llm.model` | `deepseek-flash` | 逐条分析模型 |
| `llm.synthesis_model` | `deepseek-flash` | 简报综合模型 |
| `llm.item_max_tokens` / `synthesis_max_tokens` | 3000 / 3000 | 输出 token 预算 |
| `llm.use_dsh_credentials` | `true` | 是否尝试读取 `~/.dsh/.credentials.yaml` |
| `brief.max_items` | 20 | 简报最多条目数 |
| `brief.lookback_days` | 2 | 编报窗口回看天数（D-2 至 D 共 3 个自然日；旧文补录另计） |

API Key 读取顺序：环境变量 `DEEPSEEK_API_KEY` → `LLM_API_KEY` → `OPENAI_API_KEY` → 项目根目录 `.env` → `~/.dsh/.credentials.yaml` 的 `refs.DEEPSEEK_API_KEY` → `settings.llm.api_key`。

### 新增一个来源

在 `sources` 里追加一项，最小字段：

```yaml
- id: example_bank
  name: Example Bank
  name_zh: 示例银行
  type: sitemap            # sitemap | html_links | next_index | rss
  urls:
    - https://example.com/sitemap.xml
  include: '^https://example\.com/research/[^/]+$'   # 候选 URL 正则（可选）
  exclude: '\.(?:pdf|xml)$'                          # 排除正则（可选）
  extractor: auto          # auto | gs_next | jpm | meta_only
  priority: 5
  enabled: true
```

调试方式：

```powershell
python -m wsi discover --source example_bank --limit 10
python -m wsi fetch --source example_bank --limit 1
```

`type` 说明：

- `sitemap`：`urls` 为 sitemap 地址；支持 sitemap index（按 `follow_index_limit` 跟进子 sitemap），按 lastmod 倒序。
- `html_links`：`urls` 为列表页地址，抓取页面中的 `<a href>`。
- `next_index`：从 Next.js 页面（`__NEXT_DATA__`）提取站内链接，适合索引页。
- `rss`：`urls` 为 RSS/Atom feed 地址。

自动抽取对 meta / JSON-LD / `<time>` / 可见日期的解析已覆盖上述 4 家。如果新站点有特殊正文结构，可以在 `wsi/extract.py` 中新增 extractor，并在来源配置里指定。

### 开发阶段对更多机构的探测结论

- UBS 返回 403；Citi 返回 404；BofA、美联储相关页面在探测时出现 SSL 失败；IMF 返回 403。
- 德意志银行研究站点的 `sitemap.xml` 返回 404（尽管 robots.txt 中有声明），因此用首页链接发现。
- Google News RSS 可以访问，但链接是新闻跳转页，且与“原始研究”目标不符，所以未默认启用。
- 很多报告正文以 PDF 形式提供。当前依赖仅用标准库解析 HTML，**PDF 尚未支持**（可后续用 pypdf 等扩展）。

---

## 简报包含什么

每天生成 `data/briefings/YYYY-MM-DD.{md,html}`（同时写入 `latest.md`、`latest.html` 和 `index.html`）：

1. **编报口径**：并列说明 30 天抓取窗口、2 天编报窗口、旧文补录规则和引用日期（附 12 月 20 日发布、12 月 29 日分析的示例）。
2. **本期要点**：LLM 综合的 3–5 条；开头注明“本期”由编报窗口内条目与目标日补录的旧文组成，不代表都是目标日发布的新观点。
3. **机构观点速览**：编号表格（机构、标题、类别、立场、重要度、发布日期）。
4. **重点情报**：每条一段/多段结构化中文（标题、机构、**发布日期与分析日期**、补录标识、类别、立场、重要度、结论、核心观点、关键数字、跟踪信号、风险提示、标签、原文链接）。
5. **跨机构主题与资金流向**：LLM 分主题综合并给出资产含义。
6. **共识 / 分歧**（如有）。
7. **跟踪清单**：可执行的观察指标。

系统提示词要求：只用原文、区分“机构观点”与“事实”、保留数字/时间/资产/机构名称；如果原文只是摘要，标注“仅摘要”。综合要点时须以原文发布日期为引用日期，旧文补录不得写成当期新发布。

---

## 数据存储

`data/state.sqlite3`：

- `items`：来源、机构、URL、标题、发布日期、抓取时间、原文、内容哈希、状态（`fetched`/`analyzed`）、错误、meta。
- `analyses`：条目分析结果（JSON）、重要度、类别、立场、模型、分析时间。
- `runs`：每次 fetch/analyze 运行的统计。
- `briefings`：每日简报路径、生成时间、条目数。

---

## 定时运行

Windows 任务计划示例（把路径改成你的项目路径）：

```powershell
schtasks /Create /TN "WSI Daily" /SC DAILY /ST 08:00 /TR "powershell -NoProfile -ExecutionPolicy Bypass -File C:\Users\PC\Documents\deepseek-harness\default-workspace\wallstreet-intel\scripts\run_daily.ps1"
```

如果 `python` 不在计划任务的 PATH 中，可在脚本里传参 `-Python C:\路径\python.exe`，或修改 `/TR` 里的命令。也可以在 Python 环境中用 cron 执行 `python -m wsi run`。

---

## 目录结构

```
wallstreet-intel/
├─ config/sources.yaml       来源与运行设置
├─ wsi/                      核心代码
│  ├─ cli.py                 命令行入口
│  ├─ config.py              配置读取
│  ├─ discover.py            候选链接发现
│  ├─ fetch.py               抓取/抽取/入库流水线
│  ├─ extract.py             HTML 正文、标题、日期抽取
│  ├─ http.py                HTTP 重试/限速/robots
│  ├─ analyze.py             逐条 LLM 中文分析
│  ├─ llm.py                 OpenAI 兼容 LLM 客户端
│  ├─ brief.py               每日简报生成
│  ├─ store.py               SQLite 读写
│  └─ util.py                文本/日期工具
├─ templates/                Jinja2 模板（HTML/Markdown/索引）
├─ scripts/run_daily.ps1     每日运行脚本
├─ dsh-plugin/dsh-wsi-intel/ DeepSeek Harness 侧边栏插件（左栏「华尔街情报」）
├─ data/                     运行产物（SQLite、简报）
├─ requirements.txt
├─ .env.example
├─ CHANGELOG.md              版本变更记录
└─ README.md
```

---

## 使用边界与注意事项

- 只访问机构官网公开页面，遵守 robots.txt，默认限速 0.3 秒/请求；不绕过登录、付费墙或访问控制。
- 简报是中文摘要 + 原文链接，不重新发布完整英文原文；机构报告受其自身版权与使用条款约束，请仅用于内部研究，商用前自行确认合规。
- LLM 可能误读数字或语气。每条简报保留原文链接与“关键数字”，重要结论请对照原文与原始报告核对。
- 系统输出不构成投资建议。
- 部分机构页面仅提供摘要或可能更新日期含糊，系统会标记 `information_completeness` 与 `date_missing`，请留意。

---

## 后续扩展方向

- PDF 报告解析（pypdf/pdfplumber），以及报告内图表/表格的抽取。
- 更多机构与语言（欧洲、日本、新兴市场），以及机构官网新闻稿/RSS 的可选接入。
- 完整版英文原文存档、检索与相似/重复内容合并。
- 每日/每周/主题级简报、邮件/IM 推送、Web 查询界面。
- 观点回溯与验证（例如利率/指数预测的事后跟踪）。
- 对每条情报的原文出处定位（段落级引用）与人工审核工作流。
