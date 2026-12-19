// Serves models from GOLEM_MODELS and keeps review comments beside each GLB.
//   GET  /api/info?f=<rel>            <name>.scene.json: the script, its params and the CAD face table
//   GET  /api/variants?f=<rel>        prebuilt variants of the model that are still current: [{params, url}]
//   GET  /variant/<path>              a prebuilt variant's GLB from golem's cache
//   POST /api/rebuild?f=<rel>         {param: value}: rerun the model's script (golem.rebuild), or copy in a prebuilt variant
//   GET  /api/list                    every .glb under the models folder, with its thumbnail when current
//   POST /api/thumb?f=<rel>           PNG data URL -> <name>.thumb.png beside the model, for the model list
//   GET  /api/stat?f=<rel>            mtimes of a model and its sidecars (lods, checks, swaps, overhangs), polled for live reload
//   GET  /model/<rel>                 the file itself (?download=1 saves it)
//   GET  /api/files?f=<glb>           the model's printable files, to download
//   GET  /api/comments?f=<rel>        <name>.comments.json beside the model, or []
//   POST /api/comments?f=<rel>        {upsert: note, shot: PNG data URL} or {delete: id}, merged into that file
//   GET  /api/review?f=<rel>          {listening, sent, seen}: is an agent waiting, and has it taken the last send
//   POST /api/review?f=<rel>          send the notes to the waiting agent (golem.review)
//   GET  /api/lods?f=<rel>            <stem>.lods.json beside the model (its LoD variants), or []
//   GET  /api/checks?f=<rel>          <file>.checks.json for that exact file (each detail version has its own) (golem.printcheck overlays per nozzle), or []
//   GET  /api/swaps?f=<rel>           <file>.swaps.json (golem.swaps color changes by layer), or null
//   GET  /api/overhangs?f=<rel>       <file>.overhangs.json (golem.overhang faces that need support), or null
//   POST /api/check?f=<rel>           run golem.printcheck, golem.swaps and golem.overhang on that file unless its checks are newer
//   GET  /api/lodmix?f=<rel>          <stem>.lodmix.json, the detail level picked per part or group
//   POST /api/lodmix?f=<rel>          save it and compose the "mix" variant (golem.lod --mix)
//   GET  /api/printer                 printer, nozzles and layer from golem's config.md
//   POST /api/snap?f=<rel>            PNG data URL -> <dir>/_out/snaps/<name>-<time>.png
import { execFile } from "node:child_process";
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const ROOT = path.resolve(process.env.GOLEM_MODELS || process.cwd());
const SKIP = new Set(["node_modules", ".git", "_old", "downloads"]);

function safe(rel) {
  const p = path.resolve(ROOT, rel || "");
  if (!p.startsWith(ROOT + path.sep)) throw new Error("outside models folder");
  return p;
}

// The files a person would print from: the model's own STL, STEP and 3MF, and files that start with
// its name (a bin's label parts) in the folders its rebuild writes, never sidecars or overlays.
const PRINTABLE = /\.(stl|step|stp|3mf)$/i;
function printable(glb) {
  const stem = path.basename(glb, ".glb");
  const info = readJson(glb.replace(/\.glb$/, ".scene.json"), null);
  const dirs = [...new Set([path.dirname(glb), ...(info?.source?.dirs || [])])].filter((d) => d.startsWith(ROOT) && fs.existsSync(d));
  const out = [];
  for (const d of dirs) {
    for (const name of fs.readdirSync(d).sort()) {
      if (!PRINTABLE.test(name) || !(name === stem || name.startsWith(stem + ".") || name.startsWith(stem + "_"))) continue;
      const p = path.join(d, name);
      out.push({ name, url: `/model/${path.relative(ROOT, p)}?download=1`, bytes: fs.statSync(p).size });
    }
  }
  return out;
}

function walk(dir, out = []) {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    if (SKIP.has(e.name) || e.name.startsWith(".")) continue;
    const p = path.join(dir, e.name);
    if (e.isDirectory()) walk(p, out);
    else if (e.name.endsWith(".glb")) {
      const notes = readJson(commentsPath(p), []).filter((c) => c.status !== "resolved").length;
      const mtime = fs.statSync(p).mtimeMs, th = thumbPath(p);
      const thumb = fs.existsSync(th) && fs.statSync(th).mtimeMs >= mtime ? path.relative(ROOT, th) : null;
      out.push({ f: path.relative(ROOT, p), mtime, open: notes, thumb });
    }
  }
  return out;
}

const HOME = process.env.GOLEM_HOME || path.join(process.env.HOME || "", ".golem");

function printerConfig() {
  const p = path.join(HOME, "config.md");
  const txt = fs.existsSync(p) ? fs.readFileSync(p, "utf8") : "";
  const get = (k) => (txt.match(new RegExp("^- " + k + ": `([^`]+)`", "m")) || [])[1];
  const nums = (v) => (v ? v.split(/[ ,]+/).map(Number).filter((n) => n > 0) : []);
  return { printer: get("Printer") || null, nozzles: nums(get("Nozzles")), layer: nums(get("Layer"))[0] || null };
}

const sidecar = (glb, suffix) => path.join(path.dirname(glb), path.basename(glb).split(".")[0] + suffix);

// Run golem modules in order with golem's Python, beside the model; stops at the first failure.
const golem = (glb, ...jobs) => jobs.reduce((prev, args) => prev.then((r) => (r.ok === false ? r : new Promise((done) =>
  execFile(path.join(HOME, "venv", "bin", "python"), ["-m", ...args], { cwd: path.dirname(glb), timeout: 600000, env: { ...process.env, PYTHONPATH: path.join(HOME, "lib") } },
    (err, stdout, stderr) => done({ ok: !err, log: String(err ? stderr || stdout : stdout).slice(-2000) }))))), Promise.resolve({}));

// Rebuilds per model, newest wins: while one runs, only the latest request waits, and every
// caller in between gets that latest result.
const latest = new Map();
function rebuildLatest(glb, args) {
  return new Promise((done) => {
    const slot = latest.get(glb) || { waiters: [] };
    slot.args = args;
    slot.waiters.push(done);
    latest.set(glb, slot);
    if (slot.running) return;
    slot.running = true;
    (async () => {
      while (slot.args) {
        const run = slot.args, waiters = slot.waiters;
        slot.args = null;
        slot.waiters = [];
        const result = await golem(glb, ["golem", "rebuild", glb, ...run]);
        waiters.forEach((w) => w(result));
      }
      latest.delete(glb);
    })();
  });
}

// One job per key at a time; a second request waits for the first.
const running = new Map();
const once = (key, job) => {
  if (!running.has(key)) running.set(key, job().finally(() => running.delete(key)));
  return running.get(key);
};

// Prebuilt variants of a model that still match its script and golem: [{params, url}]. The
// viewer preloads them and swaps the mesh at once when a param lands on one.
const VARIANTS = path.join(HOME, "cache", "variants");
const golemVersion = () => (fs.readFileSync(path.join(HOME, "lib", "golem", "__init__.py"), "utf8").match(/__version__ = "(.*)"/) || [])[1];
function variants(glb) {
  const source = readJson(glb.replace(/\.glb$/, ".scene.json"), {})?.source;
  const dir = path.join(VARIANTS, crypto.createHash("sha1").update(glb).digest("hex").slice(0, 12));
  if (!source?.prebuild || !fs.existsSync(dir)) return [];
  const stamp = fs.existsSync(source.script) ? fs.statSync(source.script).mtimeMs / 1000 : 0;
  const version = golemVersion(), rebuild = JSON.stringify(source.rebuild);
  return fs.readdirSync(dir).flatMap((slot) => {
    const v = readJson(path.join(dir, slot, "variant.json"), null);
    const file = path.join(dir, slot, "d0", path.basename(glb));
    if (!v || !fs.existsSync(path.join(dir, slot, "done")) || !fs.existsSync(file)) return [];
    if (v.version !== version || v.script !== source.script || Math.abs(v.stamp - stamp) > 0.01 || JSON.stringify(v.rebuild) !== rebuild) return [];
    return [{ params: v.params, url: `/variant/${path.relative(VARIANTS, file)}?v=${slot}` }];
  });
}

// Variants one choice away, built in the background one model at a time, so a toggle in the
// editor lands at once (golem rebuild --prebuild; only for models whose source asks for it).
let prebuilding = Promise.resolve();
const queued = new Set();
const prebuild = (glb) => {
  if (queued.has(glb)) return;
  queued.add(glb);
  prebuilding = prebuilding.then(() => golem(glb, ["golem", "rebuild", glb, "--prebuild"])).catch(() => {}).then(() => queued.delete(glb));
};

const thumbPath = (glb) => glb.replace(/\.glb$/, ".thumb.png");

const commentsPath = (glb) => glb.replace(/\.glb$/, ".comments.json");

const readJson = (p, fallback) => (fs.existsSync(p) ? JSON.parse(fs.readFileSync(p, "utf8")) : fallback);

// write then rename, so the agent never reads half a file
function writeJson(p, data) {
  fs.writeFileSync(p + ".tmp", JSON.stringify(data, null, 1) + "\n");
  fs.renameSync(p + ".tmp", p);
}

const reviewPath = (glb) => glb.replace(/\.glb$/, ".review.json");

function listening() {
  const p = path.join(ROOT, ".golem-listening");
  return fs.existsSync(p) && Date.now() - fs.statSync(p).mtimeMs < 5000;
}

// Merge one note into the file rather than replacing it: the agent writes replies there too.
function changeComments(glb, { upsert, delete: gone, shot }) {
  const p = commentsPath(glb);
  let list = readJson(p, []);
  if (gone) list = list.filter((c) => c.id !== gone);
  if (upsert) {
    const old = list.find((c) => c.id === upsert.id);
    const note = { ...upsert, n: old?.n ?? list.reduce((m, c) => Math.max(m, c.n || 0), 0) + 1 };
    if (old?.thread || upsert.thread) {
      const seen = new Map([...(old?.thread || []), ...(upsert.thread || [])].map((t) => [t.by + t.at, t]));
      note.thread = [...seen.values()].sort((a, b) => a.at.localeCompare(b.at));
    }
    if (shot) {
      const dir = path.join(path.dirname(glb), "_out", "notes");
      fs.mkdirSync(dir, { recursive: true });
      const file = `${path.basename(glb, ".glb")}-${note.id.replace(/\W/g, "")}.png`;
      fs.writeFileSync(path.join(dir, file), Buffer.from(shot.replace(/^data:image\/png;base64,/, ""), "base64"));
      note.shot = `_out/notes/${file}`;
    }
    list = old ? list.map((c) => (c.id === note.id ? note : c)) : [...list, note];
  }
  writeJson(p, list);
  return list;
}

function body(req) {
  return new Promise((res) => {
    let b = "";
    req.on("data", (c) => (b += c));
    req.on("end", () => res(b));
  });
}

function api() {
  return {
    name: "golem-api",
    configureServer(server) {
      server.middlewares.use(async (req, res, next) => {
        const url = new URL(req.url, "http://x");
        const send = (code, obj, type = "application/json") => {
          res.statusCode = code;
          res.setHeader("content-type", type);
          res.end(type === "application/json" ? JSON.stringify(obj) : obj);
        };
        try {
          // another website open in the same browser must not be able to write or run anything
          if (req.method === "POST" && req.headers.origin && new URL(req.headers.origin).host !== req.headers.host) {
            return send(403, { error: "cross-origin" });
          }
          if (url.pathname === "/api/list") return send(200, walk(ROOT).sort((a, b) => b.mtime - a.mtime));
          if (url.pathname === "/api/stat") {
            // the model's mtime and its sidecars', so the page refetches a file only when it changed
            const g = safe(url.searchParams.get("f")), t = (p) => (fs.existsSync(p) ? fs.statSync(p).mtimeMs : 0);
            return send(200, {
              info: t(g.replace(/\.glb$/, ".scene.json")), mtime: t(g), comments: t(commentsPath(g)), lods: t(sidecar(g, ".lods.json")),
              checks: t(g.replace(/\.glb$/, ".checks.json")), swaps: t(g.replace(/\.glb$/, ".swaps.json")),
              overhangs: t(g.replace(/\.glb$/, ".overhangs.json")),
            });
          }
          if (url.pathname.startsWith("/model/")) {
            const p = safe(decodeURIComponent(url.pathname.slice(7)));
            res.setHeader("cache-control", "no-store");
            if (url.searchParams.get("download")) {
              res.setHeader("content-disposition", `attachment; filename="${path.basename(p)}"`);
              return send(200, fs.readFileSync(p), "application/octet-stream");
            }
            return send(200, fs.readFileSync(p), p.endsWith(".png") ? "image/png" : "model/gltf-binary");
          }
          if (url.pathname === "/api/comments") {
            const p = commentsPath(safe(url.searchParams.get("f")));
            if (req.method === "POST") {
              const change = JSON.parse(await body(req));
              return send(200, changeComments(safe(url.searchParams.get("f")), change));
            }
            return send(200, readJson(p, []));
          }
          if (url.pathname === "/api/files") return send(200, printable(safe(url.searchParams.get("f"))));
          if (url.pathname === "/api/variants") return send(200, variants(safe(url.searchParams.get("f"))));
          if (url.pathname.startsWith("/variant/")) {
            const file = path.resolve(VARIANTS, decodeURIComponent(url.pathname.slice("/variant/".length)));
            if (!file.startsWith(VARIANTS + path.sep) || !fs.existsSync(file)) return send(404, { error: "no such variant" });
            res.setHeader("Content-Type", "model/gltf-binary");
            return fs.createReadStream(file).pipe(res);
          }
          if (url.pathname === "/api/info") {
            const g = safe(url.searchParams.get("f"));
            const info = readJson(g.replace(/\.glb$/, ".scene.json"), null);
            if (info?.source?.prebuild) prebuild(g);
            return send(200, info);
          }
          if (url.pathname === "/api/rebuild" && req.method === "POST") {
            const g = safe(url.searchParams.get("f"));
            const args = Object.entries(JSON.parse(await body(req))).flatMap(([k, v]) => ["--param", `${k}=${v}`]);
            const result = await rebuildLatest(g, args);
            if (result.ok !== false) prebuild(g);
            return send(200, result);
          }
          if (url.pathname === "/api/review") {
            const p = reviewPath(safe(url.searchParams.get("f")));
            if (req.method === "POST") writeJson(p, { ...readJson(p, {}), sent: new Date().toISOString() });
            return send(200, { ...readJson(p, {}), listening: listening() });
          }
          if (url.pathname === "/api/swaps" || url.pathname === "/api/overhangs") {
            const p = safe(url.searchParams.get("f")).replace(/\.glb$/, `.${url.pathname.slice(5)}.json`);
            return send(200, fs.existsSync(p) ? JSON.parse(fs.readFileSync(p, "utf8")) : null);
          }
          if (url.pathname === "/api/lods" || url.pathname === "/api/checks") {
            const g = safe(url.searchParams.get("f"));
            const p = url.pathname === "/api/lods" ? sidecar(g, ".lods.json") : g.replace(/\.glb$/, ".checks.json");
            return send(200, fs.existsSync(p) ? JSON.parse(fs.readFileSync(p, "utf8")) : []);
          }
          if (url.pathname === "/api/check" && req.method === "POST") {
            const g = safe(url.searchParams.get("f"));
            const fresh = (p) => fs.existsSync(p) && fs.statSync(p).mtimeMs >= fs.statSync(g).mtimeMs;
            if (fresh(g.replace(/\.glb$/, ".checks.json")) && fresh(g.replace(/\.glb$/, ".swaps.json"))
              && fresh(g.replace(/\.glb$/, ".overhangs.json"))) return send(200, { fresh: true });
            return send(200, await once(g, () => golem(g, ["golem.printcheck", g], ["golem.swaps", g], ["golem.overhang", g])));
          }
          if (url.pathname === "/api/lodmix") {
            const g = safe(url.searchParams.get("f")), p = sidecar(g, ".lodmix.json");
            if (req.method !== "POST") return send(200, fs.existsSync(p) ? JSON.parse(fs.readFileSync(p, "utf8")) : {});
            fs.writeFileSync(p, JSON.stringify(JSON.parse(await body(req)), null, 1) + "\n");
            return send(200, await once(p, () => golem(g, ["golem.lod", g, "--mix"])));
          }
          if (url.pathname === "/api/thumb" && req.method === "POST") {
            const png = (await body(req)).replace(/^data:image\/png;base64,/, "");
            fs.writeFileSync(thumbPath(safe(url.searchParams.get("f"))), Buffer.from(png, "base64"));
            return send(200, { ok: true });
          }
          if (url.pathname === "/api/printer") return send(200, printerConfig());
          if (url.pathname === "/api/snap" && req.method === "POST") {
            const glb = safe(url.searchParams.get("f"));
            const here = path.dirname(glb);
            const dir = path.join(here, ...(path.basename(here) === "_out" ? [] : ["_out"]), "snaps");
            fs.mkdirSync(dir, { recursive: true });
            const stamp = new Date().toISOString().replace(/[:.]/g, "-").slice(0, 19);
            const p = path.join(dir, `${path.basename(glb, ".glb")}-${url.searchParams.get("view") || "view"}-${stamp}.png`);
            const data = (await body(req)).replace(/^data:image\/png;base64,/, "");
            fs.writeFileSync(p, Buffer.from(data, "base64"));
            return send(200, { path: p });
          }
        } catch (e) {
          return send(400, { error: String(e.message || e) });
        }
        next();
      });
    },
  };
}

export default defineConfig({
  plugins: [react(), api()],
  server: { port: Number(process.env.GOLEM_VIEWER_PORT || 3940), strictPort: true, host: "127.0.0.1" },
});
