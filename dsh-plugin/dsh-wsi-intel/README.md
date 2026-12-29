# dsh-wsi-intel

**版本：1.0.0**

Global Wall Street Intelligence（全球华尔街机构研究情报系统）的 DeepSeek Harness 侧边栏插件。在应用左侧导航加入 **华尔街情报** 入口，点开即可一键更新、生成简报、切换历史简报，无需再手敲命令。

## 功能

- 左侧栏地球图标 **华尔街情报** → 主面板（`sidebar.panellist` + `main` 槽位）。
- 面板按钮：
  - **一键更新**：抓取原文 → 分析新文章 → 生成简报（`python -m wsi run`）
  - **生成简报**：只用已有分析重新生成（`python -m wsi brief`）
  - **分析新文章**：分析已抓取待处理条目（`python -m wsi analyze`）
  - **抓取原文**：从各机构公开页面抓取最新研究（`python -m wsi fetch`）
- 任务状态（运行中/上次完成/失败）、任务日志（失败自动展开）、同一时间只允许一个任务。
- 日期下拉切换历史简报；简报以 Markdown 渲染（标题、列表、表格、引用、任务清单、链接）。
- **打开完整网页版 ↗** 在新标签页打开对应 HTML 简报。
- 运行中自动轮询状态（1.2s），任务结束后自动刷新简报。

## 安装

本机 `desktop` profile 已安装（以 `link:` 指向本目录）：

```powershell
dsh plugin --profile desktop add C:\Users\PC\Documents\deepseek-harness\default-workspace\wallstreet-intel\dsh-plugin\dsh-wsi-intel
```

卸载：

```powershell
dsh plugin --profile desktop remove dsh-wsi-intel
```

该插件为本地链接目录：修改 `client.js` 后，`dsh-client-hmr` 会通过 `/plugins/events` 发出 `rebuilt`，页面自动替换插件（无需刷新）；修改 `lib/index.js` 后，宿主插件随 profile 重载。

## 配置

- 默认项目目录：`C:/Users/PC/Documents/deepseek-harness/default-workspace/wallstreet-intel`
- 默认 Python：`C:/Users/PC/AppData/Local/Programs/Python/Python313/python.exe`
- 覆盖方式：环境变量 `WSI_ROOT` / `WSI_PYTHON`，或在 profile 的 Cordis patch 中给 `dsh-wsi-intel` 传 `{ "root": "...", "python": "..." }`
- LLM 的 API Key 由 Python 项目自行读取（环境变量 / `.env` / `~/.dsh/.credentials.yaml` 的 `refs.DEEPSEEK_API_KEY`），插件不接触密钥。

## 本地接口（仅本机 / 同源请求）

宿主插件用 `webServer.register({ kind: "prefix", path: "/api/wsi" })` 注册，带 Host/Origin/`sec-fetch-site` 校验：

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/wsi/state` | 简报列表（日期、条数、是否有 HTML）+ 当前/上次任务 |
| POST | `/api/wsi/run` | 请求体 `{"mode":"full|fetch|analyze|brief"}`，启动子进程；运行中返回 409 `busy` |
| GET | `/api/wsi/briefing?date=YYYY-MM-DD&format=md\|html` | 返回对应简报文件（不带 date 取最新） |

## 文件

| 文件 | 作用 |
|---|---|
| `lib/index.js` | 宿主插件：webServer prefix 路由、状态读取、子进程运行 `python -m wsi <mode>` |
| `client.js` | 客户端面板：模块加载器 CJS 工厂，React 由宿主提供，无构建步骤 |
| `package.json` | 导出宿主入口、`./client`、locale、图标；`dsh.client.platform = "web"`、`immediately = true` |
| `cordis.patch.yml` | 插入 `dsh-wsi-intel` 插件条目 |
| `locale/*.json`、`icon.svg` | 中英文名称/描述与侧边栏图标 |
| `test/plugin.mjs` | 离线测试：槽位注册 + Markdown 渲染（样本与最新简报） |

## 开发与测试

```powershell
node --check lib/index.js
node --check client.js
node test/plugin.mjs
```

`test/plugin.mjs` 用假 React / 假 ctx 运行 `client.js` 的工厂与 `apply`，断言注册了 `sidebar.panellist`（id `wsi-intel`、标签“华尔街情报”）与 `main`（key `wsi-intel`），并用项目最新的 `data/briefings/*.md` 验证 Markdown 渲染器。若项目还没有简报，会退回到内置样本。
