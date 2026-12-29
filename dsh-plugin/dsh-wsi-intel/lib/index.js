// Host half of the Global Wall Street Intelligence sidebar panel.
// Serves the local WSI state/briefing files and runs `python -m wsi ...`
// on demand for the client panel. No external dependencies.
import { spawn } from "node:child_process";
import { existsSync, promises as fsp } from "node:fs";
import path from "node:path";
import process from "node:process";

export const name = "dsh-wsi-intel";
export const inject = ["webServer"];

const ROUTE_PREFIX = "/api/wsi";
const DEFAULT_ROOT = "C:/Users/PC/Documents/deepseek-harness/default-workspace/wallstreet-intel";
const DEFAULT_PYTHON = "C:/Users/PC/AppData/Local/Programs/Python/Python313/python.exe";
const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
const MODE_ARGS = {
  full: ["run"],
  fetch: ["fetch"],
  analyze: ["analyze"],
  brief: ["brief"],
};
const MODE_LABELS = {
  full: "一键更新",
  fetch: "抓取原文",
  analyze: "分析新文章",
  brief: "生成简报",
};

function isTrustedRequest(req, bindHost) {
  const host = req.headers.host;
  if (!host) return false;
  if (req.headers["sec-fetch-site"] === "cross-site") return false;
  const origin = req.headers.origin;
  if (origin) {
    try {
      if (new URL(origin).host !== host) return false;
    } catch {
      return false;
    }
  }
  let hostname;
  try {
    hostname = new URL("http://" + host).hostname;
  } catch {
    return false;
  }
  const h = hostname.startsWith("[") ? hostname.slice(1, -1) : hostname;
  const local = h === "localhost" || h === "::1" || h === "0:0:0:0:0:0:0:1" || /^127\./.test(h);
  if (local) return true;
  const bind = String(bindHost || "").replace(/^\[|\]$/g, "");
  return !!bind && (bind === h || bind === hostname);
}

function sendJson(res, status, body) {
  const text = JSON.stringify(body);
  res.statusCode = status;
  res.setHeader("content-type", "application/json; charset=utf-8");
  res.setHeader("cache-control", "no-store");
  res.end(text);
}

function readJson(req, limit = 4096) {
  return new Promise((resolve, reject) => {
    const chunks = [];
    let size = 0;
    let done = false;
    req.on("data", (chunk) => {
      if (done) return;
      size += chunk.length;
      if (size > limit) {
        done = true;
        reject(new Error("too_large"));
        return;
      }
      chunks.push(chunk);
    });
    req.on("end", () => {
      if (done) return;
      done = true;
      const text = Buffer.concat(chunks).toString("utf8").trim();
      if (!text) {
        resolve({});
        return;
      }
      try {
        resolve(JSON.parse(text));
      } catch {
        reject(new Error("bad_json"));
      }
    });
    req.on("error", (err) => {
      if (!done) {
        done = true;
        reject(err);
      }
    });
  });
}

async function listBriefings(root) {
  const dir = path.join(root, "data", "briefings");
  let names;
  try {
    names = await fsp.readdir(dir);
  } catch {
    return [];
  }
  const dates = new Set();
  const htmlDates = new Set();
  for (const n of names) {
    const m = n.match(/^(\d{4}-\d{2}-\d{2})\.(md|html)$/);
    if (!m) continue;
    dates.add(m[1]);
    if (m[2] === "html") htmlDates.add(m[1]);
  }
  const out = [];
  for (const date of [...dates].sort().reverse()) {
    let items = 0;
    try {
      const md = await fsp.readFile(path.join(dir, date + ".md"), "utf8");
      const m = md.match(/本期\s*(\d+)\s*条/);
      if (m) items = Number(m[1]);
    } catch {
      // ignore unreadable file
    }
    out.push({ date, items, has_html: htmlDates.has(date) });
  }
  return out;
}

function snapshotJob(server) {
  const job = server.job;
  if (!job) {
    return { id: null, mode: null, running: false, started_at: null, finished_at: null, exit_code: null, log: [] };
  }
  return { ...job, log: job.log.slice() };
}

function startJob(server, mode) {
  const args = ["-m", "wsi", ...MODE_ARGS[mode]];
  const child = spawn(server.python, args, {
    cwd: server.root,
    env: { ...process.env, PYTHONIOENCODING: "utf-8", PYTHONUTF8: "1", PYTHONUNBUFFERED: "1" },
    windowsHide: true,
    stdio: ["ignore", "pipe", "pipe"],
  });
  const job = {
    id: `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`,
    mode,
    running: true,
    started_at: new Date().toISOString(),
    finished_at: null,
    exit_code: null,
    log: [],
  };
  server.job = job;
  const append = (chunk) => {
    for (const line of chunk.toString("utf8").split(/\r?\n/)) {
      const t = line.trimEnd();
      if (t) job.log.push(t);
    }
    if (job.log.length > 800) job.log.splice(0, job.log.length - 800);
  };
  child.stdout.on("data", append);
  child.stderr.on("data", append);
  let finished = false;
  const finish = (code) => {
    if (finished) return;
    finished = true;
    job.running = false;
    job.finished_at = new Date().toISOString();
    job.exit_code = typeof code === "number" ? code : -1;
  };
  child.on("error", (err) => {
    append("启动失败：" + ((err && err.message) || String(err)));
    finish(-1);
  });
  child.on("close", (code) => finish(code));
  return job;
}

async function handleRequest(server, req, res) {
  const url = new URL(req.url || "/", "http://localhost");
  const pathname = url.pathname;
  const { root, bindHost } = server;

  if (!isTrustedRequest(req, bindHost)) {
    sendJson(res, 403, { ok: false, error: "forbidden" });
    return;
  }

  if (pathname === ROUTE_PREFIX + "/state") {
    if (req.method !== "GET") {
      sendJson(res, 405, { ok: false, error: "method_not_allowed" });
      return;
    }
    sendJson(res, 200, {
      ok: true,
      briefings: await listBriefings(root),
      job: snapshotJob(server),
      modes: MODE_LABELS,
    });
    return;
  }

  if (pathname === ROUTE_PREFIX + "/run") {
    if (req.method !== "POST") {
      sendJson(res, 405, { ok: false, error: "method_not_allowed" });
      return;
    }
    let body;
    try {
      body = await readJson(req);
    } catch (err) {
      sendJson(res, 400, { ok: false, error: (err && err.message) || "bad_request" });
      return;
    }
    const mode = body && typeof body.mode === "string" ? body.mode : "full";
    if (!Object.prototype.hasOwnProperty.call(MODE_ARGS, mode)) {
      sendJson(res, 400, { ok: false, error: "bad_mode" });
      return;
    }
    if (server.job && server.job.running) {
      sendJson(res, 409, { ok: false, error: "busy", job: snapshotJob(server) });
      return;
    }
    if (!existsSync(path.join(root, "wsi", "__main__.py"))) {
      sendJson(res, 500, { ok: false, error: "root_missing" });
      return;
    }
    try {
      const job = startJob(server, mode);
      sendJson(res, 202, { ok: true, job_id: job.id });
    } catch (err) {
      sendJson(res, 500, { ok: false, error: (err && err.message) || "spawn_failed" });
    }
    return;
  }

  if (pathname === ROUTE_PREFIX + "/briefing") {
    if (req.method !== "GET") {
      sendJson(res, 405, { ok: false, error: "method_not_allowed" });
      return;
    }
    const dateParam = url.searchParams.get("date") || "";
    if (dateParam && !DATE_RE.test(dateParam)) {
      sendJson(res, 400, { ok: false, error: "bad_date" });
      return;
    }
    const format = url.searchParams.get("format") === "html" ? "html" : "md";
    let date = dateParam;
    if (!date) {
      const briefings = await listBriefings(root);
      date = (briefings[0] && briefings[0].date) || "";
    }
    if (!date) {
      sendJson(res, 404, { ok: false, error: "no_briefing" });
      return;
    }
    const filePath = path.join(root, "data", "briefings", `${date}.${format}`);
    try {
      const text = await fsp.readFile(filePath, "utf8");
      res.statusCode = 200;
      res.setHeader(
        "content-type",
        format === "html" ? "text/html; charset=utf-8" : "text/markdown; charset=utf-8",
      );
      res.setHeader("cache-control", "no-store");
      res.end(text);
    } catch {
      sendJson(res, 404, { ok: false, error: "not_found" });
    }
    return;
  }

  sendJson(res, 404, { ok: false, error: "not_found" });
}

export function apply(ctx, config = {}) {
  const root = path.resolve(config.root || process.env.WSI_ROOT || DEFAULT_ROOT);
  const python =
    config.python ||
    process.env.WSI_PYTHON ||
    (existsSync(DEFAULT_PYTHON) ? DEFAULT_PYTHON : "python");
  const bindHost = typeof ctx.webServer?.host === "string" ? ctx.webServer.host : "";
  const server = { root, python, bindHost, job: null };

  ctx.effect(
    () =>
      ctx.webServer.register({
        kind: "prefix",
        path: ROUTE_PREFIX,
        handler: (req, res) => {
          handleRequest(server, req, res).catch((err) => {
            if (!res.headersSent) {
              sendJson(res, 500, { ok: false, error: "internal_error" });
            } else {
              try {
                res.end();
              } catch {
                // socket already gone
              }
            }
            void err;
          });
        },
      }),
    "dsh-wsi-intel: routes",
  );
}
