"""Isolated checks for the Lume v4 companion presentation (0.4.3.11 scope)."""
import base64, io, json, re, shutil, tempfile, unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from credential_store import InMemoryCredentialStore
from desktop_shell import Bridge
import desktop_companion as dc
from desktop_companion import CompanionHost, CompanionAPI, probe_lume_assets, resolve_state_frame, COMPANION_STATES

ROOT = Path(__file__).resolve().parent
FRAMES = ("idle_open.png", "idle_half.png", "idle_closed.png", "greet_1.png", "greet_2.png", "greet_3.png",
          "lifted.png", "think.png", "work.png", "receive.png", "success.png", "error.png")
EIGHT = {"idle", "greet", "lifted", "thinking", "working", "receiving", "complete", "error"}


def _png():
    from PIL import Image
    out = io.BytesIO()
    Image.new("RGBA", (8, 8), (107, 91, 168, 255)).save(out, "PNG")
    return out.getvalue()


class LumeCompanionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.bridge = Bridge(data_dir=self.root / "profile", credential_backend=InMemoryCredentialStore())
        self.workspace = self.root / "work"
        self.workspace.mkdir()
        self.bridge.add_workspace(str(self.workspace))
        self.now = [100.0]
        self.host = self.bridge._ensure_companion()
        self.host.clock = lambda: self.now[0]
        self.host.visible = True
        self.host.window = MagicMock()

    def drive(self, phase, task="t1"):
        if phase == "preparing":
            self.host.observe("state", "preparing", task)
        elif phase in ("complete", "failed", "paused", "cancelled", "budget_exceeded"):
            self.host.observe("done", "", task, state=phase)
        else:
            self.host.observe("state", phase, task)

    def test_eight_states_declared_and_no_locomotion_state(self):
        self.assertEqual(set(COMPANION_STATES), EIGHT)
        self.assertEqual(len(COMPANION_STATES), 8)
        source = (ROOT / "desktop_companion.py").read_text(encoding="utf8")
        html = (ROOT / "companion_ui.html").read_text(encoding="utf8")
        self.assertIsNone(re.search(r"walk_\w+\.png|walk_strip\.png", source + html))
        for bad in ("walk", "patrol", "wander", "roam"):
            self.drive("preparing", "bad")
            self.host.observe("state", bad, "bad")
            self.assertNotIn(self.host.snapshot()["display_state"], ("walk", "patrol", "wander", "roam"))

    def test_phase_mapping_waiting_approval_is_confirm_and_complete_uses_success(self):
        expected = {
            "preparing": "thinking", "preparing_account": "thinking", "waiting_model": "thinking",
            "running_tool": "working", "writing": "working", "stopping": "working",
            "waiting_approval": "error", "complete": "complete", "failed": "error",
            "paused": "error", "budget_exceeded": "error", "cancelled": "idle",
        }
        for i, (phase, state) in enumerate(expected.items()):
            self.drive("preparing", "m%d" % i)
            self.now[0] += 1
            self.drive(phase, "m%d" % i)
            self.now[0] += 1
            snap = self.host.snapshot()
            self.assertEqual(snap["display_state"], state, phase)
        self.drive("preparing", "wa")
        self.drive("waiting_approval", "wa")
        snap = self.host.snapshot()
        self.assertEqual(snap["display_state"], "error")
        self.assertEqual(snap["state_label"], "需确认")
        self.assertEqual(dc.STATE_FRAMES["complete"], "success.png")
        self.assertEqual(dc.STATE_FRAMES["error"], "error.png")
        html = (ROOT / "companion_ui.html").read_text(encoding="utf8")
        self.assertIn("waiting_approval:'需确认'", html)
        self.assertIn('data-state="idle"', html)

    def test_bundled_assets_present_and_locomotion_files_never_loaded(self):
        folder = ROOT / "assets" / "companion" / "lume-v4"
        self.assertTrue(folder.is_dir())
        names = sorted(p.name for p in folder.iterdir())
        self.assertEqual(names, sorted(FRAMES))
        self.assertFalse(any(n.startswith("walk") for n in names))
        probe = probe_lume_assets(ROOT)
        self.assertTrue(probe["available"])
        self.assertEqual(set(probe["frames"]), set(FRAMES))
        self.assertEqual(resolve_state_frame("complete", probe), "success.png")
        self.assertEqual(resolve_state_frame("lifted", probe), "lifted.png")
        self.assertEqual(resolve_state_frame("greet", probe), "greet_1.png")
        # A locomotion frame placed beside the bundled art is ignored.
        extra = self.root / "art"
        shutil.copytree(folder, extra)
        (extra / "walk_1.png").write_bytes(_png())
        (extra / "walk_strip.png").write_bytes(_png())
        probe2 = probe_lume_assets(ROOT, directory=extra)
        self.assertEqual(set(probe2["frames"]), set(FRAMES))
        self.assertNotIn("walk_1.png", json.dumps(probe2["states"]))
        payload = self.host.lume_assets()
        self.assertTrue(payload["available"])
        self.assertEqual(set(payload["states_available"]), EIGHT)

    def test_missing_state_falls_back_to_idle_and_missing_directory_keeps_builtin(self):
        folder = self.root / "art"
        shutil.copytree(ROOT / "assets" / "companion" / "lume-v4", folder)
        (folder / "work.png").unlink()
        probe = probe_lume_assets(ROOT, directory=folder)
        self.assertTrue(probe["available"])
        self.assertEqual(resolve_state_frame("working", probe), "idle_open.png")
        self.assertEqual(resolve_state_frame("thinking", probe), "think.png")
        (folder / "work.png").write_bytes(b"corrupt")
        probe = probe_lume_assets(ROOT, directory=folder)
        self.assertEqual(resolve_state_frame("working", probe), "idle_open.png")
        missing = probe_lume_assets(ROOT, directory=self.root / "no-such-dir")
        self.assertFalse(missing["available"])
        self.assertEqual(missing["fallback"], "builtin")
        self.assertIsNone(resolve_state_frame("working", missing))
        self.host._lume_cache = missing
        payload = self.host.lume_assets()
        self.assertFalse(payload["available"])
        self.assertEqual(self.host.snapshot()["display_state"], "idle")

    def test_drag_lift_buffers_latest_agent_state_and_applies_on_drop(self):
        self.drive("preparing", "d1")
        self.now[0] += 1
        with patch("desktop_companion.native_bounds", return_value=(1, (100, 200, 210, 240))), \
             patch("desktop_companion.cursor_position", side_effect=[(10, 10), (40, 30), (60, 40), (80, 50)]), \
             patch("desktop_companion.move_native", side_effect=lambda w, x, y, clamp=False: (x, y)):
            self.assertTrue(self.host.drag_start()["ok"])
            self.assertFalse(self.host.snapshot()["lifted"])
            self.assertTrue(self.host.drag_move()["ok"])
            self.assertEqual(self.host.snapshot()["display_state"], "lifted")
            self.drive("running_tool", "d1")
            self.assertEqual(self.host.snapshot()["display_state"], "lifted")
            self.drive("complete", "d1")
            self.assertEqual(self.host.snapshot()["display_state"], "lifted")
            self.assertEqual(self.host.pendingAgentState, "complete")
            self.drive("preparing", "d2")
            self.drive("failed", "d2")
            self.assertEqual(self.host.snapshot()["display_state"], "lifted")
            self.assertEqual(self.host.snapshot()["pendingAgentState"], "error")
            self.host.observe("state", "walk", "d2")
            self.assertEqual(self.host.pendingAgentState, "error")
            self.assertTrue(self.host.drag_move()["ok"])
            self.assertTrue(self.host.drag_end()["ok"])
        snap = self.host.snapshot()
        self.assertFalse(snap["lifted"])
        self.assertIsNone(snap["pendingAgentState"])
        self.assertEqual(snap["display_state"], "error")
        self.assertIsNone(self.host.pendingAgentState)

    def test_small_pointer_move_does_not_lift(self):
        with patch("desktop_companion.native_bounds", return_value=(1, (100, 200, 210, 240))), \
             patch("desktop_companion.cursor_position", side_effect=[(10, 10), (13, 12)]), \
             patch("desktop_companion.move_native", side_effect=lambda w, x, y, clamp=False: (x, y)):
            self.host.drag_start()
            self.host.drag_move()
            self.assertFalse(self.host.snapshot()["lifted"])
            self.host.drag_end()
        self.assertEqual(self.host.snapshot()["display_state"], "idle")

    def test_hide_clears_lift_and_snapshot_stays_private(self):
        secret = "sk-TESTSECRET-04311"
        body = "PRIVATE CHAT BODY 04311"
        self.drive("preparing", "p1")
        self.host.observe("delta", body + " " + secret, "p1")
        snap = self.host.snapshot()
        blob = json.dumps(snap, ensure_ascii=False) + json.dumps(self.host.lume_assets().get("states"))
        self.assertNotIn(secret, blob)
        self.assertNotIn(body, blob)
        self.assertNotIn(str(self.root), blob)
        html = (ROOT / "companion_ui.html").read_text(encoding="utf8")
        self.assertNotIn(secret, html)
        api = CompanionAPI(self.host)
        exposed = [n for n in dir(api) if not n.startswith("_")]
        self.assertIn("lume_assets", exposed)
        for name in exposed:
            self.assertIsNone(re.search(r"task|command|shell|config|credential|secret|history|conversation|workspace|path|model", name), name)
        self.host.hide()
        self.assertFalse(self.host.lifted)
        self.assertIsNone(self.host.pendingAgentState)

    def test_page_pauses_animation_when_hidden_and_has_glow_contract(self):
        html = (ROOT / "companion_ui.html").read_text(encoding="utf8")
        self.assertIn("function lumePause()", html)
        self.assertIn("lumePause()", html)
        self.assertIn("document.hidden", html)
        self.assertIn("prefers-reduced-motion", html)
        for color in ("#6B5BA8", "#9B86FF", "#F4EFFF"):
            self.assertIn(color, html)
        self.assertIn("pendingAgentState", html)
        self.assertNotIn("requestAnimationFrame", html.split("Lume v4 presentation", 1)[1])


NODE_CANDIDATES = (
    "node",
    r"C:\Users\Administrater\.cache\codex-runtimes\codex-primary-runtime\dependencies\node\bin\node.exe",
)


def _node():
    for candidate in NODE_CANDIDATES:
        found = shutil.which(candidate) if candidate == "node" else (candidate if Path(candidate).is_file() else None)
        if found:
            return found
    return None


PAGE_DRIVER = r'''// Regression driver: pywebview startup race + glow guard. Usage: node driver.js <html> <scenario>
"use strict";
const fs = require("fs");
const vm = require("vm");
const [,, htmlPath, scenario] = process.argv;
const html = fs.readFileSync(htmlPath, "utf8");
const errors = [];
class El {
  constructor(tag, id) {
    this.tagName = String(tag).toUpperCase(); this.id = id || ""; this.attributes = {}; this.dataset = {};
    this._cls = new Set(); this._listeners = {}; this.style = { setProperty() {}, display: "" };
    this.textContent = ""; this.hidden = false; this.children = [];
    const self = this;
    this.classList = {
      add: (...c) => c.forEach(x => self._cls.add(x)),
      remove: (...c) => c.forEach(x => self._cls.delete(x)),
      toggle: (c, f) => { const on = f === undefined ? !self._cls.has(c) : !!f; on ? self._cls.add(c) : self._cls.delete(c); return on; },
      contains: c => self._cls.has(c),
    };
  }
  setAttribute(k, v) { this.attributes[k] = String(v); if (k.startsWith("data-")) this.dataset[k.slice(5)] = String(v); }
  getAttribute(k) { return k in this.attributes ? this.attributes[k] : null; }
  removeAttribute(k) { delete this.attributes[k]; }
  hasAttribute(k) { return k in this.attributes; }
  addEventListener(t, fn) { (this._listeners[t] = this._listeners[t] || []).push(fn); }
  removeEventListener() {}
  appendChild(c) { this.children.push(c); return c; }
  replaceChildren() {}
  querySelector() { return null; }
  querySelectorAll() { return []; }
  setPointerCapture() {}
  focus() {}
  contains() { return false; }
  getBoundingClientRect() { return { left: 0, top: 0, width: 210, height: 240 }; }
}
const registry = new Map();
const all = [];
for (const m of html.matchAll(/<([a-zA-Z][\w-]*)\b([^>]*)>/g)) {
  const tag = m[1].toLowerCase();
  if (["script", "style", "meta", "!doctype"].includes(tag)) continue;
  const idm = /\bid\s*=\s*["']([^"']+)["']/.exec(m[2]);
  const el = new El(tag, idm ? idm[1] : "");
  const cm = /\bclass\s*=\s*["']([^"']+)["']/.exec(m[2]);
  if (cm) cm[1].split(/\s+/).filter(Boolean).forEach(c => el._cls.add(c));
  for (const dm of m[2].matchAll(/\b(data-[\w-]+)\s*=\s*["']([^"']*)["']/g)) el.dataset[dm[1].slice(5)] = dm[2];
  const sm = /\bstyle\s*=\s*["']([^"']*)["']/.exec(m[2]);
  if (sm && /display\s*:\s*none/.test(sm[1])) el.style.display = "none";
  all.push(el);
  if (el.id) registry.set(el.id, el);
}
const docL = {}, winL = {};
const documentMock = {
  hidden: false, visibilityState: "visible", readyState: "complete",
  documentElement: new El("html"), body: all.find(e => e.tagName === "BODY") || new El("body"),
  getElementById: id => registry.get(id) || null,
  querySelector: () => null, querySelectorAll: () => [],
  createElement: t => new El(t), createElementNS: (n, t) => new El(t),
  addEventListener: (t, fn) => { (docL[t] = docL[t] || []).push(fn); },
  removeEventListener() {},
};
const timers = new Set();
const win = {
  addEventListener: (t, fn) => { (winL[t] = winL[t] || []).push(fn); },
  removeEventListener() {},
  setTimeout: (fn, d) => { const id = setTimeout(fn, d); timers.add(id); return id; },
  clearTimeout: id => clearTimeout(id),
  setInterval: (fn, d) => { const id = setInterval(fn, d); timers.add(id); return id; },
  clearInterval: id => clearInterval(id),
  matchMedia: () => ({ matches: false, addEventListener() {}, addListener() {} }),
  getComputedStyle: () => ({}),
  performance: { now: () => Date.now() },
  console: { log() {}, warn() {}, error: (...a) => errors.push(a.map(String).join(" ")), info() {} },
  devicePixelRatio: 1,
};
win.window = win; win.self = win; win.globalThis = win; win.document = documentMock;
const ctx = vm.createContext(win);
const scripts = [...html.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script>/gi)].filter(m => !/\bsrc\s*=/.test(m[1])).map(m => m[2]);
let loadError = null;
try { for (const s of scripts) vm.runInContext(s, ctx, { timeout: 5000 }); } catch (e) { loadError = String(e && e.stack || e); }

const PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==";
const frames = {};
for (const n of ["idle_open.png", "idle_half.png", "idle_closed.png", "greet_1.png", "greet_2.png", "greet_3.png", "lifted.png", "think.png", "work.png", "receive.png", "success.png", "error.png"]) frames[n] = PNG;
const calls = { lume_assets: 0, snapshot: 0 };
let snapState = { phase: "idle", avatar: "", avatar_variant: "idle" };
function makeApi(assetReply) {
  return {
    snapshot: async () => { calls.snapshot++; return { phase: snapState.phase, elapsed: 0, accent: "#6B5BA8", theme: "system", language: "zh-CN", topmost: true, locked: false, avatar: snapState.avatar, avatar_variant: snapState.avatar_variant, custom_states: [], interaction_avatars: {}, enabled: true, visible: true, drop_feedback: null }; },
    lume_assets: async () => { calls.lume_assets++; return assetReply; },
    avatar: async () => PNG,
  };
}
const sleep = ms => new Promise(r => setTimeout(r, ms));
function fireReady() { for (const f of (winL["pywebviewready"] || []).slice()) f({ type: "pywebviewready" }); }
function observe() {
  const root = registry.get("companion"), glow = registry.get("lumeGlow"), img = registry.get("customAvatar");
  return { state: root.dataset.state, glow: root.dataset.glow, glowDisplay: glow.style.display, lumeArt: root.classList.contains("lume-art"), href: img.getAttribute("href") || "", calls: { ...calls } };
}
(async () => {
  const out = { scenario, loadError, pywebviewUndefinedAtLoad: typeof win.pywebview === "undefined" };
  await sleep(50);
  out.beforeBridge = observe();
  if (scenario === "race") {
    win.pywebview = { api: makeApi({ available: true, frames, states: {} }) };
    fireReady();
    await sleep(300);
    snapState = { phase: "running_tool", avatar: "", avatar_variant: "working" };
    await sleep(1600);
    out.afterReady = observe();
  } else if (scenario === "missing") {
    win.pywebview = { api: makeApi({ available: false, frames: {}, states: {}, fallback: "builtin" }) };
    fireReady();
    await sleep(300);
    snapState = { phase: "running_tool", avatar: "", avatar_variant: "working" };
    await sleep(1600);
    out.afterReady = observe();
  } else if (scenario === "custom") {
    win.pywebview = { api: makeApi({ available: true, frames, states: {} }) };
    fireReady();
    await sleep(300);
    snapState = { phase: "waiting_model", avatar: "a".repeat(64), avatar_variant: "thinking" };
    await sleep(1600);
    out.afterReady = observe();
  } else if (scenario === "retry") {
    // Bridge present but first call fails; a later pywebviewready must retry.
    let fail = true;
    const api = makeApi(null);
    api.lume_assets = async () => { calls.lume_assets++; if (fail) { fail = false; throw new Error("bridge not ready"); } return { available: true, frames, states: {} }; };
    win.pywebview = { api };
    fireReady();
    await sleep(300);
    out.afterFirst = observe();
    fireReady();
    await sleep(300);
    out.afterReady = observe();
  }
  out.errors = errors;
  for (const id of timers) { clearTimeout(id); clearInterval(id); }
  process.stdout.write(JSON.stringify(out));
  process.exit(0);
})().catch(e => { process.stdout.write(JSON.stringify({ scenario, fatal: String(e && e.stack || e) })); process.exit(0); });
'''


class LumePageStartupTests(unittest.TestCase):
    """Run companion_ui.html in node with a DOM mock; pywebview is absent until pywebviewready."""

    @classmethod
    def setUpClass(cls):
        cls.node = _node()
        if not cls.node:
            raise unittest.SkipTest("node is not available for the companion page regression")

    def run_page(self, scenario):
        import subprocess
        with tempfile.TemporaryDirectory() as td:
            driver = Path(td) / "driver.js"
            driver.write_text(PAGE_DRIVER, encoding="utf8")
            cp = subprocess.run([self.node, str(driver), str(ROOT / "companion_ui.html"), scenario],
                                capture_output=True, text=True, timeout=60, encoding="utf8")
        self.assertTrue(cp.stdout.strip(), cp.stderr[-800:])
        result = json.loads(cp.stdout)
        self.assertIsNone(result.get("fatal"), result.get("fatal"))
        self.assertIsNone(result.get("loadError"), result.get("loadError"))
        self.assertEqual(result.get("errors"), [])
        self.assertTrue(result["pywebviewUndefinedAtLoad"])
        self.assertEqual(result["beforeBridge"]["calls"]["lume_assets"], 0)
        return result

    def test_assets_load_after_pywebviewready_when_bridge_is_injected_late(self):
        result = self.run_page("race")
        after = result["afterReady"]
        self.assertGreaterEqual(after["calls"]["lume_assets"], 1)
        self.assertTrue(after["lumeArt"])
        self.assertTrue(after["href"].startswith("data:image/png;base64,"))
        self.assertEqual(after["state"], "working")
        self.assertNotEqual(after["glowDisplay"], "none")

    def test_failed_asset_call_can_retry_on_later_ready(self):
        result = self.run_page("retry")
        self.assertEqual(result["afterFirst"]["calls"]["lume_assets"], 1)
        self.assertFalse(result["afterFirst"]["lumeArt"])
        self.assertEqual(result["afterReady"]["calls"]["lume_assets"], 2)
        self.assertTrue(result["afterReady"]["lumeArt"])

    def test_glow_hidden_when_assets_unavailable(self):
        after = self.run_page("missing")["afterReady"]
        self.assertEqual(after["state"], "working")
        self.assertFalse(after["lumeArt"])
        self.assertEqual(after["glowDisplay"], "none")
        self.assertEqual(after["glow"], "off")

    def test_glow_hidden_when_custom_avatar_active(self):
        after = self.run_page("custom")["afterReady"]
        self.assertEqual(after["state"], "thinking")
        self.assertFalse(after["lumeArt"])
        self.assertEqual(after["glowDisplay"], "none")
        self.assertEqual(after["glow"], "off")


if __name__ == "__main__":
    unittest.main()
