// Client half of the Global Wall Street Intelligence sidebar panel.
// Registered as a lazy factory in the host page's module table; React comes
// from the host, styles are component-local and use only --dsw-alias-* tokens.
window.__ModuleLoader__.load({
  id: "dsh-wsi-intel",
  factory(require) {
    const React = require("react");
    const h = React.createElement;
    const { useState, useEffect, useMemo, useCallback } = React;

    const PANEL_ID = "wsi-intel";

    const CSS = `
.wsi-panel{box-sizing:border-box;height:100%;min-height:0;display:flex;flex-direction:column;padding:calc(28px + var(--dsh-frame-top-clearance,0px)) 0 0;background:var(--dsw-alias-bg-base,#f5f6f8);color:var(--dsw-alias-label-primary,#172033);font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;font-size:14px;line-height:1.65}
.wsi-scroll{flex:1;min-height:0;overflow-y:auto;padding:16px max(16px,min(4vw,48px)) 48px}
.wsi-hero{background:var(--dsw-alias-brand-primary,#0f3d91);color:var(--dsw-alias-label-primary-foreground,#fff);border-radius:16px;padding:22px 26px}
.wsi-eyebrow{letter-spacing:.16em;font-size:11px;opacity:.78}
.wsi-hero h1{margin:6px 0 2px;font-size:23px;font-weight:650}
.wsi-sub{opacity:.85;font-size:13px}
.wsi-bar{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:14px 0 6px}
.wsi-btn{appearance:none;border:1px solid var(--dsw-alias-border-l2,rgba(0,0,0,.12));background:var(--dsw-alias-bg-layer-2,#fff);color:var(--dsw-alias-label-primary,#172033);border-radius:9px;padding:7px 13px;font-size:13px;font-weight:600;cursor:pointer;font-family:inherit;transition:background .12s ease}
.wsi-btn:hover:not(:disabled){background:var(--dsw-alias-interactive-bg-hover,rgba(0,0,0,.05))}
.wsi-btn:disabled{opacity:.5;cursor:default}
.wsi-btn.primary{background:var(--dsw-alias-button-primary-fill,#0f3d91);border-color:transparent;color:var(--dsw-alias-label-primary-foreground,#fff)}
.wsi-btn.primary:hover:not(:disabled){filter:brightness(1.06);background:var(--dsw-alias-button-primary-fill,#0f3d91)}
.wsi-status{display:flex;align-items:center;gap:7px;margin-left:auto;font-size:12.5px;color:var(--dsw-alias-label-tertiary,#667085)}
.wsi-dot{width:8px;height:8px;border-radius:50%;background:var(--dsw-alias-state-business-primary,#12b76a);flex:none}
.wsi-dot.busy{background:var(--dsw-alias-state-warn-primary,#f79009);animation:wsi-pulse 1.1s ease-in-out infinite}
.wsi-dot.err{background:var(--dsw-alias-state-error-primary,#d92d20)}
@keyframes wsi-pulse{0%,100%{opacity:1}50%{opacity:.35}}
.wsi-select{font:inherit;font-size:13px;padding:6px 10px;border-radius:9px;border:1px solid var(--dsw-alias-border-l2,rgba(0,0,0,.12));background:var(--dsw-alias-bg-layer-2,#fff);color:var(--dsw-alias-label-primary,#172033);max-width:240px}
.wsi-link{color:var(--dsw-alias-link,#0f3d91);text-decoration:none;font-weight:600;font-size:13px}
.wsi-link:hover{text-decoration:underline}
.wsi-card{margin-top:12px;background:var(--dsw-alias-bg-layer-1,#fff);border:1px solid var(--dsw-alias-border-l2,rgba(0,0,0,.1));border-radius:16px;padding:22px clamp(16px,3vw,32px);overflow-wrap:anywhere}
.wsi-card h2{font-size:19px;margin:4px 0 8px;line-height:1.35}
.wsi-card h3{font-size:16px;margin:22px 0 8px;line-height:1.4;padding-bottom:6px;border-bottom:1px solid var(--dsw-alias-border-l1,rgba(0,0,0,.08))}
.wsi-card h4{font-size:14.5px;margin:20px 0 6px;line-height:1.45}
.wsi-card h5{font-size:14px;margin:16px 0 6px;line-height:1.45}
.wsi-card p{margin:8px 0}
.wsi-card ul,.wsi-card ol{margin:6px 0 10px;padding-left:22px}
.wsi-card li{margin:4px 0}
.wsi-card li.task{list-style:none;margin-left:-18px;display:flex;gap:8px;align-items:flex-start}
.wsi-card li.task input{margin-top:5px;flex:none;accent-color:var(--dsw-alias-brand-primary,#0f3d91)}
.wsi-card blockquote{margin:10px 0;padding:8px 14px;border-left:3px solid var(--dsw-alias-brand-primary,#0f3d91);background:var(--dsw-alias-bg-layer-2,#f5f7fb);border-radius:0 8px 8px 0;color:var(--dsw-alias-label-secondary,#475467)}
.wsi-card blockquote p{margin:2px 0}
.wsi-card hr{border:none;border-top:1px solid var(--dsw-alias-border-l2,rgba(0,0,0,.12));margin:22px 0}
.wsi-card a{color:var(--dsw-alias-link,#0f3d91);text-decoration:none;font-weight:600}
.wsi-card a:hover{text-decoration:underline}
.wsi-card code{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:12.5px;background:var(--dsw-alias-bg-layer-2,#f2f4f7);padding:1px 5px;border-radius:5px}
.wsi-table-wrap{overflow-x:auto;margin:10px 0}
.wsi-card table{border-collapse:collapse;width:100%;font-size:13px}
.wsi-card th,.wsi-card td{border-bottom:1px solid var(--dsw-alias-border-l1,rgba(0,0,0,.08));padding:7px 10px;text-align:left;vertical-align:top}
.wsi-card th{background:var(--dsw-alias-bg-layer-2,#f5f6f8);font-weight:650;white-space:nowrap}
.wsi-card tr:last-child td{border-bottom:none}
.wsi-card .wsi-tasklist{padding-left:0;list-style:none}
.wsi-log{margin-top:12px;border:1px solid var(--dsw-alias-border-l2,rgba(0,0,0,.1));border-radius:12px;background:var(--dsw-alias-bg-layer-1,#fff);overflow:hidden}
.wsi-log summary{cursor:pointer;padding:10px 14px;font-size:13px;color:var(--dsw-alias-label-secondary,#475467);user-select:none}
.wsi-log pre{margin:0;padding:10px 14px;border-top:1px solid var(--dsw-alias-border-l1,rgba(0,0,0,.08));max-height:280px;overflow:auto;font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:12px;line-height:1.55;white-space:pre-wrap;color:var(--dsw-alias-label-secondary,#475467);background:var(--dsw-alias-bg-layer-2,#f8f9fb)}
.wsi-error{margin-top:10px;padding:10px 14px;border-radius:10px;border:1px solid var(--dsw-alias-state-error-primary,#d92d20);color:var(--dsw-alias-state-error-primary,#d92d20);background:transparent;font-size:13px}
.wsi-empty{color:var(--dsw-alias-label-tertiary,#667085);font-size:13px;padding:26px 0;text-align:center}
`;

    // ---------- markdown ----------
    const INLINE_RE = /(\*\*[^*\n]+\*\*|`[^`\n]+`|\[[^\]\n]+\]\([^)\n]+\)|\*[^*\n]+\*|https?:\/\/[^\s<>()]+)/g;

    function renderInline(text, keyPrefix) {
      const re = new RegExp(INLINE_RE.source, "g");
      const out = [];
      let last = 0;
      let n = 0;
      let m;
      const nextKey = () => `${keyPrefix}-i${n++}`;
      while ((m = re.exec(text)) !== null) {
        if (m.index > last) out.push(text.slice(last, m.index));
        const tok = m[0];
        if (tok.startsWith("**") && tok.endsWith("**") && tok.length > 4) {
          out.push(h("strong", { key: nextKey() }, renderInline(tok.slice(2, -2), `${keyPrefix}-s${n}`)));
        } else if (tok.startsWith("`")) {
          out.push(h("code", { key: nextKey() }, tok.slice(1, -1)));
        } else if (tok.startsWith("[")) {
          const mm = /^\[([^\]]+)\]\(([^)]+)\)$/.exec(tok);
          if (mm) {
            const url = mm[2].trim();
            if (/^https?:\/\//i.test(url)) {
              out.push(h("a", { key: nextKey(), href: url, target: "_blank", rel: "noreferrer noopener" }, renderInline(mm[1], `${keyPrefix}-a${n}`)));
            } else {
              out.push(tok);
            }
          } else {
            out.push(tok);
          }
        } else if (tok.startsWith("*") && tok.endsWith("*") && tok.length > 2) {
          out.push(h("em", { key: nextKey() }, renderInline(tok.slice(1, -1), `${keyPrefix}-e${n}`)));
        } else if (/^https?:\/\//i.test(tok)) {
          out.push(h("a", { key: nextKey(), href: tok, target: "_blank", rel: "noreferrer noopener" }, tok));
        } else {
          out.push(tok);
        }
        last = m.index + tok.length;
      }
      if (last < text.length) out.push(text.slice(last));
      return out;
    }

    const TABLE_SEP = /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/;
    const TASK_RE = /^\s*[-*]\s+\[([ xX])\]\s+(.*)$/;
    const UL_RE = /^\s*[-*]\s+(.*)$/;
    const OL_RE = /^\s*\d+[.)]\s+(.*)$/;
    const HEADING_RE = /^(#{1,4})\s+(.*)$/;

    function splitTableRow(line) {
      let s = line.trim();
      if (s.startsWith("|")) s = s.slice(1);
      if (s.endsWith("|")) s = s.slice(0, -1);
      return s.split("|").map((c) => c.trim());
    }

    function isBlockStart(line) {
      const t = line.trim();
      return (
        !t ||
        HEADING_RE.test(line) ||
        /^-{3,}$/.test(t) ||
        t.startsWith("|") ||
        t.startsWith(">") ||
        TASK_RE.test(line) ||
        UL_RE.test(line) ||
        OL_RE.test(line)
      );
    }

    function renderMarkdown(source) {
      const lines = String(source || "").replace(/\r\n?/g, "\n").split("\n");
      const out = [];
      let i = 0;
      let k = 0;
      const nextKey = () => `b${k++}`;
      while (i < lines.length) {
        const line = lines[i];
        if (!line.trim()) {
          i++;
          continue;
        }
        if (/^-{3,}\s*$/.test(line.trim())) {
          out.push(h("hr", { key: nextKey() }));
          i++;
          continue;
        }
        let m = HEADING_RE.exec(line);
        if (m) {
          const level = Math.min(m[1].length + 1, 5);
          out.push(h("h" + level, { key: nextKey() }, renderInline(m[2].trim(), `h${k}`)));
          i++;
          continue;
        }
        if (line.trim().startsWith("|") && i + 1 < lines.length && TABLE_SEP.test(lines[i + 1])) {
          const header = splitTableRow(line);
          i += 2;
          const rows = [];
          while (i < lines.length && lines[i].trim().startsWith("|")) {
            rows.push(splitTableRow(lines[i]));
            i++;
          }
          out.push(
            h(
              "div",
              { key: nextKey(), className: "wsi-table-wrap" },
              h(
                "table",
                null,
                h("thead", null, h("tr", null, header.map((c, ci) => h("th", { key: ci }, renderInline(c, `th${k}-${ci}`))))),
                h(
                  "tbody",
                  null,
                  rows.map((r, ri) => h("tr", { key: ri }, r.map((c, ci) => h("td", { key: ci }, renderInline(c, `td${k}-${ri}-${ci}`))))),
                ),
              ),
            ),
          );
          continue;
        }
        if (line.trim().startsWith(">")) {
          const parts = [];
          while (i < lines.length && lines[i].trim().startsWith(">")) {
            parts.push(lines[i].trim().replace(/^>\s?/, ""));
            i++;
          }
          out.push(h("blockquote", { key: nextKey() }, parts.map((p, pi) => h("p", { key: pi }, renderInline(p, `q${k}-${pi}`)))));
          continue;
        }
        const isTask = TASK_RE.test(line);
        const isUl = UL_RE.test(line);
        const isOl = OL_RE.test(line);
        if (isTask || isUl || isOl) {
          const ordered = isOl && !isTask;
          const items = [];
          while (i < lines.length) {
            const l = lines[i];
            const t = TASK_RE.exec(l);
            if (t) {
              items.push(
                h(
                  "li",
                  { key: items.length, className: "task" },
                  h("input", { type: "checkbox", checked: t[1].toLowerCase() === "x", readOnly: true }),
                  h("span", null, renderInline(t[2], `li${k}-${items.length}`)),
                ),
              );
              i++;
              continue;
            }
            if (!ordered && UL_RE.test(l)) {
              items.push(h("li", { key: items.length }, renderInline(UL_RE.exec(l)[1], `li${k}-${items.length}`)));
              i++;
              continue;
            }
            if (ordered && OL_RE.test(l)) {
              items.push(h("li", { key: items.length }, renderInline(OL_RE.exec(l)[1], `li${k}-${items.length}`)));
              i++;
              continue;
            }
            break;
          }
          out.push(h(ordered ? "ol" : "ul", { key: nextKey() }, items));
          continue;
        }
        const para = [];
        while (i < lines.length && !isBlockStart(lines[i])) {
          para.push(lines[i].trim());
          i++;
        }
        if (para.length === 0) para.push(lines[i++].trim());
        out.push(h("p", { key: nextKey() }, renderInline(para.join(" "), `p${k}`)));
      }
      return out;
    }

    // ---------- panel ----------
    const MODE_BUTTONS = [
      { mode: "full", label: "一键更新", primary: true, title: "抓取原文 → 分析新文章 → 生成简报" },
      { mode: "brief", label: "生成简报", title: "用已分析的文章重新生成中文简报" },
      { mode: "analyze", label: "分析新文章", title: "把已抓取但未分析的文章交给 AI 分析" },
      { mode: "fetch", label: "抓取原文", title: "从各机构公开页面抓取最新研究文章" },
    ];
    const MODE_TEXT = { full: "一键更新", fetch: "抓取原文", analyze: "分析新文章", brief: "生成简报" };

    function formatTime(iso) {
      if (!iso) return "";
      const d = new Date(iso);
      if (Number.isNaN(d.getTime())) return "";
      const pad = (x) => String(x).padStart(2, "0");
      return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
    }

    function WsiPanel() {
      const [status, setStatus] = useState(null);
      const [error, setError] = useState(null);
      const [selectedDate, setSelectedDate] = useState("");
      const [brief, setBrief] = useState("");
      const [briefError, setBriefError] = useState(null);
      const [briefLoading, setBriefLoading] = useState(false);
      const [busyClick, setBusyClick] = useState(false);
      const [refreshKey, setRefreshKey] = useState(0);
      const [logOpen, setLogOpen] = useState(false);

      const runningRef = React.useRef(false);

      useEffect(() => {
        let alive = true;
        let timer = null;
        const tick = async () => {
          try {
            const res = await fetch("/api/wsi/state", { cache: "no-store" });
            const data = await res.json();
            if (!alive) return;
            if (res.ok && data && data.ok) {
              setStatus(data);
              setError(null);
              runningRef.current = !!(data.job && data.job.running);
            } else {
              runningRef.current = false;
              setError("读取状态失败");
            }
          } catch (e) {
            if (!alive) return;
            runningRef.current = false;
            setError("无法连接本地服务，请确认 DeepSeek Harness 正在运行。");
          }
          if (alive) timer = setTimeout(tick, runningRef.current ? 1200 : 4000);
        };
        tick();
        return () => {
          alive = false;
          if (timer) clearTimeout(timer);
        };
      }, [refreshKey]);

      const briefings = (status && status.briefings) || [];
      const activeDate =
        selectedDate && briefings.some((b) => b.date === selectedDate)
          ? selectedDate
          : (briefings[0] && briefings[0].date) || "";
      const activeEntry = briefings.find((b) => b.date === activeDate) || null;
      const job = (status && status.job) || null;
      const running = !!(job && job.running);
      const jobFailed = !!(job && !job.running && job.finished_at && job.exit_code !== 0);
      const runningKey = running ? `${job.id}:${job.mode}` : "";
      const jobKey = job && job.finished_at ? `${job.id}:${job.finished_at}:${job.exit_code}` : "";

      useEffect(() => {
        if (!activeDate) {
          setBrief("");
          setBriefError(null);
          return;
        }
        let alive = true;
        setBriefLoading(true);
        setBriefError(null);
        fetch(`/api/wsi/briefing?date=${encodeURIComponent(activeDate)}&format=md`, { cache: "no-store" })
          .then(async (res) => {
            if (!res.ok) throw new Error(res.status === 404 ? "该日期暂无简报文件" : `读取简报失败（${res.status}）`);
            return res.text();
          })
          .then((text) => {
            if (alive) setBrief(text);
          })
          .catch((e) => {
            if (alive) {
              setBrief("");
              setBriefError((e && e.message) || "读取失败");
            }
          })
          .finally(() => {
            if (alive) setBriefLoading(false);
          });
        return () => {
          alive = false;
        };
      }, [activeDate, jobKey]);

      useEffect(() => {
        if (jobFailed) setLogOpen(true);
      }, [jobKey]);

      const runMode = useCallback(async (mode) => {
        setBusyClick(true);
        setError(null);
        try {
          const res = await fetch("/api/wsi/run", {
            method: "POST",
            headers: { "content-type": "application/json" },
            body: JSON.stringify({ mode }),
          });
          const data = await res.json();
          if (!res.ok) {
            if (data && data.error === "busy") setError("已有任务在运行，请等待它结束。");
            else if (data && data.error === "root_missing") setError("找不到 WSI 项目目录，请检查插件配置。");
            else setError("启动任务失败：" + ((data && data.error) || res.status));
          } else {
            setRefreshKey((n) => n + 1);
          }
        } catch (e) {
          setError("启动任务失败：无法连接本地服务。");
        } finally {
          setBusyClick(false);
        }
      }, []);

      const rendered = useMemo(() => renderMarkdown(brief), [brief]);
      const disabled = running || busyClick;

      let statusText = "就绪";
      let dotClass = "wsi-dot";
      if (running) {
        statusText = `${MODE_TEXT[job.mode] || "任务"} 运行中…`;
        dotClass += " busy";
      } else if (job && job.finished_at) {
        if (job.exit_code === 0) {
          statusText = `上次${MODE_TEXT[job.mode] || "任务"}完成 ${formatTime(job.finished_at)}`;
        } else {
          statusText = `上次${MODE_TEXT[job.mode] || "任务"}失败（${job.exit_code}）`;
          dotClass += " err";
        }
      } else if (!status) {
        statusText = "正在读取…";
      }

      return h(
        "div",
        { className: "wsi-panel" },
        h("style", null, CSS),
        h(
          "div",
          { className: "wsi-scroll" },
          h(
            "div",
            { className: "wsi-hero" },
            h("div", { className: "wsi-eyebrow" }, "GLOBAL WALL STREET INTELLIGENCE"),
            h("h1", null, "华尔街机构研究情报"),
            h("div", { className: "wsi-sub" }, "全球大型金融机构英文原始研究 → 中文情报"),
            h(
              "div",
              { className: "wsi-sub", style: { marginTop: 6 } },
              activeDate ? `最新简报：${activeDate} · ${(activeEntry && activeEntry.items) || 0} 条` : "暂无简报",
            ),
          ),
          h(
            "div",
            { className: "wsi-bar" },
            MODE_BUTTONS.map((b) =>
              h(
                "button",
                {
                  key: b.mode,
                  type: "button",
                  title: b.title,
                  className: "wsi-btn" + (b.primary ? " primary" : ""),
                  disabled,
                  onClick: () => runMode(b.mode),
                },
                running && job.mode === b.mode ? "运行中…" : b.label,
              ),
            ),
            h("div", { className: "wsi-status" }, h("span", { className: dotClass }), h("span", null, statusText)),
          ),
          h(
            "div",
            { className: "wsi-bar", style: { marginTop: 0 } },
            h(
              "select",
              {
                className: "wsi-select",
                value: activeDate,
                onChange: (e) => setSelectedDate(e.target.value),
                disabled: !briefings.length,
              },
              briefings.length
                ? briefings.map((b) => h("option", { key: b.date, value: b.date }, `${b.date} · ${b.items} 条`))
                : h("option", { value: "" }, "暂无简报"),
            ),
            activeDate && activeEntry && activeEntry.has_html
              ? h(
                  "a",
                  {
                    className: "wsi-link",
                    href: `/api/wsi/briefing?date=${encodeURIComponent(activeDate)}&format=html`,
                    target: "_blank",
                    rel: "noreferrer noopener",
                  },
                  "打开完整网页版 ↗",
                )
              : null,
          ),
          error ? h("div", { className: "wsi-error" }, error) : null,
          h(
            "div",
            { className: "wsi-card" },
            briefLoading
              ? h("div", { className: "wsi-empty" }, "正在读取简报…")
              : briefError
                ? h("div", { className: "wsi-empty" }, briefError)
                : rendered.length
                  ? rendered
                  : h("div", { className: "wsi-empty" }, "尚未生成简报。点击「一键更新」或「生成简报」开始。"),
          ),
          job && job.log && job.log.length
            ? h(
                "details",
                {
                  className: "wsi-log",
                  open: logOpen,
                  onToggle: (e) => {
                    if (e && e.currentTarget) setLogOpen(!!e.currentTarget.open);
                  },
                },
                h("summary", null, `任务日志（${job.log.length} 行）`),
                h("pre", null, job.log.slice(-300).join("\n")),
              )
            : null,
        ),
      );
    }

    function WsiIcon(props) {
      const size = (props && props.size) || 16;
      return h(
        "svg",
        {
          width: size,
          height: size,
          viewBox: "0 0 24 24",
          fill: "none",
          stroke: "currentColor",
          strokeWidth: 1.7,
          strokeLinecap: "round",
          strokeLinejoin: "round",
          "aria-hidden": true,
          style: { display: "block" },
        },
        h("circle", { cx: 12, cy: 12, r: 9 }),
        h("path", { d: "M3 12h18" }),
        h("path", { d: "M12 3c2.6 2.5 4 5.5 4 9s-1.4 6.5-4 9c-2.6-2.5-4-5.5-4-9s1.4-6.5 4-9z" }),
      );
    }

    return {
      inject: ["slots"],
      apply(ctx) {
        ctx.slots.inject("sidebar.panellist", () =>
          ctx.slots.register(
            {
              name: "sidebar.panellist",
              id: PANEL_ID,
              order: 20,
              label: "华尔街情报",
            },
            WsiIcon,
          ),
        );
        ctx.slots.inject("main", () =>
          ctx.slots.register(
            {
              name: "main",
              key: PANEL_ID,
            },
            WsiPanel,
          ),
        );
      },
    };
  },
});
