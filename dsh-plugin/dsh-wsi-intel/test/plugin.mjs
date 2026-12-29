// Offline checks for the dsh-wsi-intel client bundle:
// 1) module-loader wrapper + slot registrations, 2) Markdown renderer on a sample
// and on the newest generated briefing (when one exists).
import fs from "node:fs";
import path from "node:path";
import process from "node:process";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const pkgDir = path.resolve(here, "..");
const projectDir = path.resolve(pkgDir, "..", "..");
const clientPath = path.join(pkgDir, "client.js");
const src = fs.readFileSync(clientPath, "utf8");

let failed = 0;
function check(cond, label, detail = "") {
  if (cond) {
    console.log(`ok   ${label}`);
  } else {
    failed++;
    console.log(`FAIL ${label} ${detail}`);
  }
}

// --- 1) registration ---
let def = null;
const hostWindow = { __ModuleLoader__: { load(d) { def = d; } } };
const fakeReact = {
  createElement: (tag, props, ...children) => ({ tag, props, children }),
  useState: () => [],
  useEffect: () => {},
  useMemo: (f) => f(),
  useRef: (v) => ({ current: v }),
  useCallback: (f) => f,
};
new Function("window", src)(hostWindow);
check(def && typeof def.factory === "function", "module loader receives factory");
const plugin = def.factory((id) => {
  if (id === "react") return fakeReact;
  throw new Error("unexpected require: " + id);
});
check(Array.isArray(plugin.inject) && plugin.inject.includes("slots"), "inject includes slots");
const regs = [];
plugin.apply({
  slots: {
    inject(_name, cb) { cb(); },
    register(opts, comp) { regs.push({ opts, comp }); return () => {}; },
  },
});
const row = regs.find((r) => r.opts.name === "sidebar.panellist");
const main = regs.find((r) => r.opts.name === "main");
check(row && row.opts.id === "wsi-intel" && row.comp.name === "WsiIcon", "sidebar row registered", JSON.stringify(row && row.opts));
check(row && row.opts.label === "华尔街情报", "sidebar label is Chinese");
check(main && main.opts.key === "wsi-intel" && main.comp.name === "WsiPanel", "main panel registered", JSON.stringify(main && main.opts));

// --- 2) markdown ---
const start = src.indexOf("const INLINE_RE");
const end = src.indexOf("// ---------- panel ----------");
check(start >= 0 && end > start, "markdown section found");
const factory = new Function("h", src.slice(start, end) + "\nreturn { renderInline, renderMarkdown };");
const { renderMarkdown } = factory(fakeReact.createElement);

function walk(node, tags, text) {
  if (typeof node === "string") { text.push(node); return; }
  if (!node || typeof node !== "object") return;
  if (Array.isArray(node)) { node.forEach((n) => walk(n, tags, text)); return; }
  if (node.tag) tags[node.tag] = (tags[node.tag] || 0) + 1;
  (node.children || []).forEach((n) => walk(n, tags, text));
}
function inspect(md) {
  const tags = {};
  const text = [];
  walk(renderMarkdown(md), tags, text);
  return { tags, text: text.join("") };
}

const sample = "## 一、测试\n\n1. 第一条 **粗体**\n2. 第二条 [链接](https://example.com)\n\n- [ ] 跟踪事项\n\n| A | B |\n| --- | --- |\n| 1 | 2 |\n\n> 引用\n\n---\n\n*斜体*";
const s = inspect(sample);
check(s.tags.h3 === 1 && s.tags.ol === 1 && s.tags.ul === 1 && s.tags.table === 1, "sample headings/lists/table", JSON.stringify(s.tags));
check(s.tags.strong >= 1 && s.tags.a >= 1 && s.tags.em >= 1 && s.tags.blockquote >= 1, "sample inline styles", JSON.stringify(s.tags));
check(s.tags.input >= 1, "sample task checkbox");
check(s.text.includes("粗体") && s.text.includes("链接"), "sample text preserved");

let md = "";
try {
  const briefDir = path.join(projectDir, "data", "briefings");
  const newest = fs.readdirSync(briefDir).filter((f) => /^\d{4}-\d{2}-\d{2}\.md$/.test(f)).sort().reverse()[0];
  if (newest) md = fs.readFileSync(path.join(briefDir, newest), "utf8");
} catch {
  // no generated briefing yet; sample above is enough
}
if (md) {
  const b = inspect(md);
  check(b.tags.table >= 1 && b.tags.strong >= 1 && b.tags.h3 >= 1, "brief renders tables and sections", JSON.stringify(b.tags));
  check(b.text.includes("本期要点") && b.text.includes("编报口径") && b.text.includes("高盛"), "brief text contains key sections");
} else {
  console.log("skip brief checks (no generated briefing found)");
}

console.log(failed ? `\n${failed} check(s) failed` : "\nall checks passed");
process.exitCode = failed ? 1 : 0;
