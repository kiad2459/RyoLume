"""Isolated tests for 0.4.3.12 companion polish and tray notification attribution."""
from __future__ import annotations

import json
import math
import os
import sys
import threading
import types
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import desktop_companion as dc
import tray_runtime as tr
import version_info
from credential_store import InMemoryCredentialStore
from desktop_shell import Bridge

ROOT = Path(__file__).resolve().parent


class FakeParent:
    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self._config = {"general": {"language": "zh-CN"}, "appearance": {"theme": "light", "accent_color": "#6B5BA8"}}
        self.events = []

    def _emit(self, kind, value, **extra):
        self.events.append((kind, value, extra))


class TrayAttributionTests(unittest.TestCase):
    def test_aumid_and_icon_resolution(self):
        self.assertEqual(tr.aumid_for_version("0.4.3.11beta"), "LumeGlide.Desktop.Beta")
        self.assertEqual(tr.aumid_for_version("0.4.3.12beta"), "LumeGlide.Desktop.Beta")
        self.assertEqual(tr.aumid_for_version("0.4.3.08"), "LumeGlide.Desktop")
        self.assertEqual(tr.aumid_for_version(None), "LumeGlide.Desktop.Beta")

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ico = base / "plume.ico"
            ico.write_bytes(b"ico")
            self.assertEqual(Path(tr.resolve_toast_icon(ico)), ico.resolve())
            png = base / "icon-256.png"
            png.write_bytes(b"png")
            self.assertEqual(Path(tr.resolve_toast_icon(ico)), png.resolve())
            self.assertIsNone(tr.resolve_toast_icon(base / "empty_sub" / "missing.ico"))

    def test_registry_isolation_never_writes_real_hkcu(self):
        with patch("winreg.CreateKeyEx", side_effect=AssertionError("Must not touch real HKCU")):
            r1 = tr.register_app_user_model_id("LumeGlide.Desktop.Beta", "LumeGlide", test=True)
            self.assertTrue(r1.get("skipped"))
            with patch.dict(os.environ, {"LUMEGLIDE_DISABLE_REGISTRY": "1"}):
                r2 = tr.register_app_user_model_id("LumeGlide.Desktop.Beta", "LumeGlide", test=False)
                self.assertTrue(r2.get("skipped"))
                r3 = tr.set_process_aumid("LumeGlide.Desktop.Beta", test=False)
                self.assertTrue(r3.get("skipped"))

        # Invalid AUMIDs are rejected before any hook or registry access.
        self.assertFalse(tr.register_app_user_model_id("bad/aumid", "LumeGlide", test=True)["ok"])
        self.assertFalse(tr.set_process_aumid("", test=True)["ok"])

    def test_hooks_and_toast_xml_escaping_and_fallback(self):
        captured = {}
        r_set = tr.set_process_aumid("LumeGlide.Desktop.Beta", setter=lambda a: captured.setdefault("aumid", a))
        self.assertTrue(r_set["ok"])
        self.assertEqual(captured["aumid"], "LumeGlide.Desktop.Beta")

        r_reg = tr.register_app_user_model_id(
            "LumeGlide.Desktop.Beta",
            "LumeGlide",
            ROOT / "assets" / "branding" / "ryolume" / "plume.ico",
            writer=lambda a, d, i: captured.update(reg=(a, d, i)),
        )
        self.assertTrue(r_reg["ok"])
        self.assertEqual(captured["reg"][0], "LumeGlide.Desktop.Beta")
        self.assertEqual(captured["reg"][1], "LumeGlide")
        self.assertTrue(str(captured["reg"][2]).endswith("icon-256.png"))

        xml = tr.build_toast_xml("LumeGlide", "A < B & C > D")
        self.assertIn("A &lt; B &amp; C &gt; D", xml)
        self.assertNotIn("< B", xml)

        sent = []
        ok = tr.send_windows_toast("LumeGlide", "已收起到系统托盘", aumid="LumeGlide.Desktop.Beta", runner=lambda a, x: sent.append((a, x)) or True)
        self.assertTrue(ok)
        self.assertEqual(sent[0][0], "LumeGlide.Desktop.Beta")
        self.assertFalse(tr.send_windows_toast("LumeGlide", "msg", test=True))

        # Test WindowsTray.ball() toast-first + balloon fallback without WinForms host.
        fake_tray = object.__new__(tr.WindowsTray)
        fake_tray.test = False
        fake_tray.disposed = False
        fake_tray.exiting = False
        fake_tray.aumid = "LumeGlide.Desktop.Beta"
        fake_tray.icon = Mock()
        fake_tray.toast_runner = lambda a, x: True
        fake_tray.ball("hello")
        fake_tray.icon.ShowBalloonTip.assert_not_called()

        fake_tray.toast_runner = lambda a, x: False
        fake_tray.ball("fallback msg")
        fake_tray.icon.ShowBalloonTip.assert_called_once_with(2500)
        self.assertEqual(fake_tray.icon.BalloonTipTitle, "LumeGlide")
        self.assertEqual(fake_tray.icon.BalloonTipText, "fallback msg")


class CompanionScaleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data_dir = Path(self.tmp.name)

    def test_normalize_scale_presets_clamping_and_invalid_inputs(self):
        self.assertEqual(dc.normalize({})["scale"], 1.0)
        for preset in (0.75, 1.0, 1.25, 1.50, 1.60, 1.15):
            self.assertEqual(dc.normalize({"scale": preset})["scale"], preset)
        self.assertEqual(dc.normalize({"scale": 0})["scale"], 0.75)
        self.assertEqual(dc.normalize({"scale": -1})["scale"], 0.75)
        self.assertEqual(dc.normalize({"scale": 0.2})["scale"], 0.75)
        self.assertEqual(dc.normalize({"scale": 999})["scale"], 1.60)
        for bad in ("bad", None, True, False, float("nan"), float("inf"), float("-inf"), [1.0], {"v": 1}):
            self.assertEqual(dc.normalize({"scale": bad})["scale"], 1.0, f"failed for {bad!r}")

    def test_window_dimensions_min_size_and_work_area_clamp(self):
        w_s, h_s = dc.window_dimensions(0.75)
        self.assertEqual((w_s, h_s), (158, 180))
        mw_s, mh_s = dc.min_window_size(w_s, h_s)
        self.assertLessEqual(mw_s, w_s)
        self.assertLessEqual(mh_s, h_s)

        self.assertEqual(dc.window_dimensions(1.0), (210, 240))
        self.assertEqual(dc.window_dimensions(1.25), (262, 300))
        self.assertEqual(dc.window_dimensions(1.50), (315, 360))
        self.assertEqual(dc.window_dimensions(1.60), (336, 384))

        work = (0, 0, 1920, 1040)  # 40px taskbar at bottom
        # Near right & bottom edges: growing from 1.0 -> 1.5 stays strictly inside work area.
        nx, ny = dc.anchored_position(1700, 790, 210, 240, 315, 360, work_rect=work)
        self.assertGreaterEqual(nx, work[0])
        self.assertGreaterEqual(ny, work[1])
        self.assertLessEqual(nx + 315, work[2])
        self.assertLessEqual(ny + 360, work[3])

        # Near top-left corner: growing stays >= (0, 0)
        lx, ly = dc.anchored_position(10, 10, 210, 240, 336, 384, work_rect=work)
        self.assertEqual((lx, ly), (0, 0))

    def test_set_scale_resizes_clamps_persists_and_syncs_with_bridge(self):
        parent = FakeParent(self.data_dir)
        host = dc.CompanionHost(parent, ROOT)
        fake_win = Mock()
        host.window = fake_win
        host.visible = True

        with patch("desktop_companion.native_bounds", return_value=(1, (1700, 790, 210, 240))), \
             patch("desktop_companion.bounded_position", side_effect=lambda x, y, w, h: dc.clamp_to_work_area(x, y, w, h, (0, 0, 1920, 1040))), \
             patch("desktop_companion.resize_native", side_effect=lambda win, x, y, w, h, clamp=True: (*dc.clamp_to_work_area(x, y, w, h, (0, 0, 1920, 1040)), w, h)) as resize_mock:
            res = host.set_scale(1.50)
            self.assertTrue(res["ok"])
            self.assertEqual(res["scale"], 1.50)
            self.assertEqual((res["width"], res["height"]), (315, 360))
            self.assertLessEqual(res["x"] + 315, 1920)
            self.assertLessEqual(res["y"] + 360, 1040)
            resize_mock.assert_called_once()

        self.assertIn(("companion_scale", 1.5, {}), parent.events)

        # Restart persistence: new CompanionHost restores saved scale and creates scaled window.
        restarted = dc.CompanionHost(parent, ROOT)
        self.assertEqual(restarted.prefs["scale"], 1.50)
        self.assertEqual(restarted.snapshot()["scale"], 1.50)

        # Bridge dual-entry API
        bridge = Bridge(data_dir=self.data_dir, credential_backend=InMemoryCredentialStore(), seed_bundle=False)
        self.assertEqual(bridge.companion_info()["scale"], 1.50)
        self.assertFalse(bridge.set_companion_scale(True)["ok"])
        self.assertFalse(bridge.set_companion_scale("bad")["ok"])
        self.assertFalse(bridge.set_companion_scale(float("nan"))["ok"])
        out = bridge.set_companion_scale(0.75)
        self.assertTrue(out["ok"])
        self.assertEqual(out["scale"], 0.75)
        self.assertEqual(bridge.companion_info()["scale"], 0.75)


class BorderAndDropStateTests(unittest.TestCase):
    def test_css_removes_purple_focus_border_and_adds_scale_controls(self):
        html = (ROOT / "companion_ui.html").read_text(encoding="utf8")
        self.assertNotIn("#figure:focus-visible{outline:2px solid var(--accent)", html)
        self.assertIn("#figure:focus-visible,#lumeGlow{outline:none;border:none;box-shadow:none}", html)
        self.assertIn("calc(156px * var(--companion-scale))", html)
        self.assertIn("calc(174px * var(--companion-scale))", html)
        self.assertIn('id="sizeRow"', html)

        ui_html = (ROOT / "desktop_ui.html").read_text(encoding="utf8")
        self.assertIn('id="companionSizeSetting"', ui_html)
        self.assertIn('id="companionScaleSlider"', ui_html)
        self.assertIn("companion_scale", ui_html)

    def test_dom_idle_focus_drag_drop_ready_and_scale_sync(self):
        node = shutil.which("node") or next(
            (c for c in (r"C:\Users\Administrater\.cache\codex-runtimes\codex-primary-runtime\dependencies\node\bin\node.exe",) if Path(c).is_file()),
            None,
        )
        if not node:
            self.skipTest("node not installed")
        html = (ROOT / "companion_ui.html").read_text(encoding="utf8")
        m = re.search(r"<script>([\s\S]*?)</script>", html)
        self.assertIsNotNone(m)
        script = m.group(1)

        harness = r'''
const fs = require("fs");
const vm = require("vm");
const script = fs.readFileSync(process.argv[2], "utf8");

function makeClassList() {
  const s = new Set();
  return {
    add(...a) { a.forEach(x => s.add(x)); },
    remove(...a) { a.forEach(x => s.delete(x)); },
    contains(x) { return s.has(x); },
    toggle(x, f) { if (f === undefined) { if (s.has(x)) { s.delete(x); return false; } s.add(x); return true; } if (f) s.add(x); else s.delete(x); return !!f; }
  };
}
function makeEl(id) {
  const listeners = new Map();
  const attrs = new Map();
  const styleProps = new Map();
  return {
    id, hidden: false, textContent: "", dataset: {}, classList: makeClassList(),
    style: {
      setProperty(k, v) { styleProps.set(k, v); },
      getPropertyValue(k) { return styleProps.get(k) || ""; },
      display: "", opacity: ""
    },
    addEventListener(t, fn) { if (!listeners.has(t)) listeners.set(t, []); listeners.get(t).push(fn); },
    dispatch(t, e = {}) { (listeners.get(t) || []).forEach(fn => fn(e)); },
    setAttribute(k, v) { attrs.set(k, String(v)); },
    getAttribute(k) { return attrs.get(k); },
    contains() { return false; },
    setPointerCapture() {},
    focus() {},
    replaceChildren() {},
    append() {},
    querySelectorAll() { return []; },
    click() {}
  };
}
const ids = ["companion","figure","status","menu","primaryActions","statePanel","interactionPanel","packPanel","packConfirm","packName","stateRows","interactionRows","openMain","toggleTop","toggleLock","resetPosition","chooseAvatar","stateAvatars","interactionAvatars","packMenu","resetAvatar","hideCompanion","stateBack","interactionBack","packBack","choosePack","exportPack","confirmPack","cancelPack","iconUpload","packUpload","customAvatar","lumeGlow","lumeWrist","lumeSash"];
const els = new Map(ids.map(id => [id, makeEl(id)]));
const sizeBtns = ["0.75","1","1.25","1.5"].map(s => { const b = makeEl("size-"+s); b.dataset.scale = s; return b; });
const sizeRow = makeEl("sizeRow");
sizeRow.querySelectorAll = () => sizeBtns;
els.set("sizeRow", sizeRow);

const winListeners = new Map();
const docEl = makeEl("html");
const sandbox = {
  console, Math, Number, String, Object, Array, Set, Map, JSON, Promise, Error,
  performance: { now: () => 1000 },
  setTimeout: () => 1, clearTimeout: () => {},
  document: {
    hidden: false,
    body: makeEl("body"),
    documentElement: docEl,
    getElementById: id => els.get(id) || null,
    createElement: () => makeEl("dyn"),
    addEventListener: () => {}
  },
  window: {
    addEventListener(t, fn) { if (!winListeners.has(t)) winListeners.set(t, []); winListeners.get(t).push(fn); },
    dispatch(t, e = {}) { (winListeners.get(t) || []).forEach(fn => fn(e)); },
    matchMedia: () => ({ matches: false }),
    pywebview: { api: { snapshot: async () => ({ phase: "idle", scale: 1.25, language: "zh-CN", theme: "light", topmost: true, locked: false }), lume_assets: async () => ({ available: false, frames: {} }), set_scale: async () => ({ ok: true }) } }
  }
};
sandbox.globalThis = sandbox;
vm.runInNewContext(script, sandbox);

const root = els.get("companion");
// 1. Non-file drag never activates drop-ready
root.dispatch("dragenter", { preventDefault(){}, dataTransfer: { types: ["text/plain"] } });
if (root.classList.contains("drop-ready")) throw new Error("drop-ready should stay off for text/plain");

// 2. Files drag activates drop-ready; dragleave clears it
root.dispatch("dragenter", { preventDefault(){}, dataTransfer: { types: ["Files"], dropEffect: "" } });
if (!root.classList.contains("drop-ready")) throw new Error("drop-ready should activate for Files");
root.dispatch("dragleave", { relatedTarget: null });
if (root.classList.contains("drop-ready")) throw new Error("drop-ready not cleared on dragleave");

// 3. Files drag cleared on dragend, blur, and hide
root.dispatch("dragover", { preventDefault(){}, dataTransfer: { types: ["Files"], dropEffect: "" } });
sandbox.window.dispatch("dragend", {});
if (root.classList.contains("drop-ready")) throw new Error("drop-ready not cleared on dragend");

root.dispatch("dragover", { preventDefault(){}, dataTransfer: { types: ["Files"], dropEffect: "" } });
sandbox.window.dispatch("blur", {});
if (root.classList.contains("drop-ready")) throw new Error("drop-ready not cleared on blur");

root.dispatch("dragover", { preventDefault(){}, dataTransfer: { types: ["Files"], dropEffect: "" } });
sandbox.setCompanionVisible(false);
if (root.classList.contains("drop-ready")) throw new Error("drop-ready not cleared on hide");

// 4. applyScale syncs CSS var, dataset, and active preset button
sandbox.applyScale(1.25);
if (docEl.style.getPropertyValue("--companion-scale") !== "1.25") throw new Error("CSS scale var mismatch");
if (root.dataset.scale !== "1.25") throw new Error("data-scale mismatch");
if (!sizeBtns[2].classList.contains("active") || sizeBtns[1].classList.contains("active")) throw new Error("active preset mismatch");

console.log("DOM_POLISH_OK");
'''
        with tempfile.TemporaryDirectory() as tmp:
            sp = Path(tmp) / "inline.js"
            hp = Path(tmp) / "harness.js"
            sp.write_text(script, encoding="utf8")
            hp.write_text(harness, encoding="utf8")
            proc = subprocess.run([node, str(hp), str(sp)], capture_output=True, text=True, timeout=15)
            self.assertEqual(proc.returncode, 0, f"node failed: {proc.stdout}\n{proc.stderr}")
            self.assertIn("DOM_POLISH_OK", proc.stdout)


class VersionAndNoWalkGuardTests(unittest.TestCase):
    def test_version_not_bumped_and_no_walk_assets(self):
        from release_version import version_key
        self.assertGreaterEqual(version_key(version_info.APP_VERSION), version_key("0.4.3.12beta"))
        self.assertEqual(len(dc.COMPANION_STATES), 8)
        asset_dir = ROOT / "assets" / "companion" / "lume-v4"
        pngs = sorted(p.name for p in asset_dir.glob("*.png"))
        self.assertEqual(len(pngs), 12)
        self.assertEqual([n for n in pngs if "walk" in n.lower()], [])



class NativeContextMenuTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data_dir = Path(self.tmp.name)

    def test_native_menu_spec_contains_size_submenu_and_all_actions(self):
        spec_zh = dc.build_native_menu_spec({"scale": 1.25, "topmost": True, "locked": False}, "zh-CN")
        submenu = next(e for e in spec_zh if e.get("kind") == "submenu")
        self.assertEqual(submenu["label"], "小助手大小")
        items = submenu["items"]
        self.assertEqual([i["value"] for i in items], [0.75, 1.0, 1.25, 1.50])
        self.assertEqual([i["checked"] for i in items], [False, False, True, False])
        actions = {e.get("action") for e in spec_zh if e.get("kind") == "item"}
        self.assertTrue({"open_main", "toggle_top", "toggle_lock", "reset_position", "ui_action", "reset_avatar", "hide"}.issubset(actions))

        spec_en = dc.build_native_menu_spec({"scale": 0.75, "topmost": False, "locked": True}, "en")
        submenu_en = next(e for e in spec_en if e.get("kind") == "submenu")
        self.assertEqual(submenu_en["label"], "Companion Size")
        self.assertEqual([i["checked"] for i in submenu_en["items"]], [True, False, False, False])

    def test_track_native_popup_menu_win32_foreground_and_wm_null_contract(self):
        calls = []
        handles = iter([5001, 5002])

        class FakeUser32:
            def CreatePopupMenu(self):
                h = next(handles)
                calls.append(("CreatePopupMenu", h))
                return h
            def AppendMenuW(self, hmenu, flags, item_id, label):
                calls.append(("AppendMenuW", hmenu, flags, item_id, label))
                return 1
            def SetForegroundWindow(self, hwnd):
                calls.append(("SetForegroundWindow", hwnd))
                return 1
            def TrackPopupMenuEx(self, hmenu, flags, x, y, hwnd, params):
                calls.append(("TrackPopupMenuEx", hmenu, flags, x, y, hwnd))
                return 103
            def PostMessageW(self, hwnd, msg, wp, lp):
                calls.append(("PostMessageW", hwnd, msg, wp, lp))
                return 1
            def DestroyMenu(self, hmenu):
                calls.append(("DestroyMenu", hmenu))
                return 1

        spec = dc.build_native_menu_spec({"scale": 1.0}, "zh-CN")
        cmd = dc.track_native_popup_menu(999, spec, 400, 300, user32=FakeUser32())
        self.assertEqual(cmd, 103)
        names = [c[0] for c in calls]
        fg_idx = names.index("SetForegroundWindow")
        trk_idx = names.index("TrackPopupMenuEx")
        pm_idx = names.index("PostMessageW")
        des_idx = names.index("DestroyMenu")
        self.assertLess(fg_idx, trk_idx)
        self.assertLess(trk_idx, pm_idx)
        self.assertLess(pm_idx, des_idx)
        self.assertEqual(calls[pm_idx], ("PostMessageW", 999, dc.WM_NULL, 0, 0))
        self.assertTrue(any(c[0] == "AppendMenuW" and (c[2] & dc.MF_POPUP) and c[3] == 5002 for c in calls))
        self.assertTrue(any(c[0] == "AppendMenuW" and c[1] == 5002 and (c[2] & dc.MF_CHECKED) and c[3] == 102 for c in calls))

    def test_context_menu_dispatches_scale_toggle_and_dismiss(self):
        parent = FakeParent(self.data_dir)
        host = dc.CompanionHost(parent, ROOT)
        r_dismiss = host.context_menu(popup_runner=lambda spec: 0)
        self.assertTrue(r_dismiss["ok"])
        self.assertTrue(r_dismiss["result"]["dismissed"])

        r_scale = host.context_menu(popup_runner=lambda spec: 103)
        self.assertTrue(r_scale["ok"])
        self.assertEqual(host.prefs["scale"], 1.25)

        r_lock = host.context_menu(popup_runner=lambda spec: 3)
        self.assertTrue(r_lock["ok"])
        self.assertTrue(host.prefs["locked"])

    def test_html_fallback_menu_closes_on_outside_click_blur_esc_item_drag_and_hide(self):
        node = shutil.which("node") or next(
            (c for c in (r"C:\Users\Administrater\.cache\codex-runtimes\codex-primary-runtime\dependencies\node\bin\node.exe",) if Path(c).is_file()),
            None,
        )
        if not node:
            self.skipTest("node not installed")
        html = (ROOT / "companion_ui.html").read_text(encoding="utf8")
        m = re.search(r"<script>([\s\S]*?)</script>", html)
        self.assertIsNotNone(m)
        script = m.group(1)

        harness = r'''
const fs = require("fs");
const vm = require("vm");
const script = fs.readFileSync(process.argv[2], "utf8");

function makeClassList() {
  const s = new Set();
  return {
    add(...a) { a.forEach(x => s.add(x)); },
    remove(...a) { a.forEach(x => s.delete(x)); },
    contains(x) { return s.has(x); },
    toggle(x, f) { if (f === undefined) { if (s.has(x)) { s.delete(x); return false; } s.add(x); return true; } if (f) s.add(x); else s.delete(x); return !!f; }
  };
}
function makeEl(id) {
  const listeners = new Map();
  const attrs = new Map();
  const styleProps = new Map();
  return {
    id, hidden: id === "menu", textContent: "", dataset: {}, classList: makeClassList(),
    style: { setProperty(k, v) { styleProps.set(k, v); }, getPropertyValue(k) { return styleProps.get(k) || ""; }, display: "", opacity: "" },
    addEventListener(t, fn) { if (!listeners.has(t)) listeners.set(t, []); listeners.get(t).push(fn); },
    dispatch(t, e = {}) { (listeners.get(t) || []).forEach(fn => fn(e)); },
    setAttribute(k, v) { attrs.set(k, String(v)); },
    getAttribute(k) { return attrs.get(k); },
    contains(target) { return target === this; },
    setPointerCapture() {}, focus() {}, replaceChildren() {}, append() {}, querySelectorAll() { return []; }, click() {}
  };
}
const ids = ["companion","figure","status","menu","primaryActions","statePanel","interactionPanel","packPanel","packConfirm","packName","stateRows","interactionRows","openMain","toggleTop","toggleLock","resetPosition","chooseAvatar","stateAvatars","interactionAvatars","packMenu","resetAvatar","hideCompanion","stateBack","interactionBack","packBack","choosePack","exportPack","confirmPack","cancelPack","iconUpload","packUpload","customAvatar","lumeGlow","lumeWrist","lumeSash"];
const els = new Map(ids.map(id => [id, makeEl(id)]));
const sizeBtns = ["0.75","1","1.25","1.5"].map(s => { const b = makeEl("size-"+s); b.dataset.scale = s; return b; });
const sizeRow = makeEl("sizeRow");
sizeRow.querySelectorAll = () => sizeBtns;
els.set("sizeRow", sizeRow);

const winListeners = new Map();
const docListeners = new Map();
const docEl = makeEl("html");
let nativeMode = false;
const sandbox = {
  console, Math, Number, String, Object, Array, Set, Map, JSON, Promise, Error,
  performance: { now: () => 1000 },
  setTimeout: () => 1, clearTimeout: () => {},
  document: {
    hidden: false, body: makeEl("body"), documentElement: docEl,
    getElementById: id => els.get(id) || null,
    createElement: () => makeEl("dyn"),
    addEventListener(t, fn) { if (!docListeners.has(t)) docListeners.set(t, []); docListeners.get(t).push(fn); },
    dispatch(t, e = {}) { (docListeners.get(t) || []).forEach(fn => fn(e)); }
  },
  window: {
    addEventListener(t, fn) { if (!winListeners.has(t)) winListeners.set(t, []); winListeners.get(t).push(fn); },
    dispatch(t, e = {}) { (winListeners.get(t) || []).forEach(fn => fn(e)); },
    matchMedia: () => ({ matches: false }),
    pywebview: { api: {
      context_menu: async () => ({ ok: nativeMode, native: nativeMode }),
      snapshot: async () => ({ phase: "idle", scale: 1.0, language: "zh-CN", theme: "light", topmost: true, locked: false }),
      lume_assets: async () => ({ available: false, frames: {} }),
      set_scale: async () => ({ ok: true }),
      drag_start: async () => ({ ok: true }), drag_move: async () => ({ ok: true }), drag_end: async () => ({ ok: true })
    } }
  }
};
sandbox.globalThis = sandbox;
vm.runInNewContext(script, sandbox);

(async () => {
  const root = els.get("companion"), menu = els.get("menu"), fig = els.get("figure");
  async function openFallback() {
    nativeMode = false;
    root.dispatch("contextmenu", { preventDefault(){} });
    await new Promise(r => setImmediate(r));
    if (menu.hidden) throw new Error("fallback menu did not open");
  }

  // 1. Outside pointerdown closes menu
  await openFallback();
  sandbox.document.dispatch("pointerdown", { target: root, stopPropagation(){} });
  if (!menu.hidden) throw new Error("menu not closed on outside pointerdown");

  // 2. Escape closes menu
  await openFallback();
  sandbox.window.dispatch("keydown", { key: "Escape", preventDefault(){} });
  if (!menu.hidden) throw new Error("menu not closed on Escape");

  // 3. Window blur & native Deactivate close menu
  await openFallback();
  sandbox.window.dispatch("blur", {});
  if (!menu.hidden) throw new Error("menu not closed on blur");

  await openFallback();
  sandbox.window.companionWindowBlur();
  if (!menu.hidden) throw new Error("menu not closed on companionWindowBlur");

  // 4. Clicking a size preset item closes menu
  await openFallback();
  await sizeBtns[2].onclick();
  if (!menu.hidden) throw new Error("menu not closed on size preset click");

  // 4b. Starting a drag closes menu (and clicking figure while menu open closes it)
  await openFallback();
  fig.dispatch("pointerdown", { button: 0, pointerId: 1, screenX: 100, screenY: 100, currentTarget: fig });
  if (!menu.hidden) throw new Error("menu not closed on figure pointerdown");

  // 5. Hiding window closes menu
  await openFallback();
  sandbox.setCompanionVisible(false);
  if (!menu.hidden) throw new Error("menu not closed on hide");
  sandbox.setCompanionVisible(true);

  // 6. Native menu mode keeps HTML menu hidden
  nativeMode = true;
  root.dispatch("contextmenu", { preventDefault(){} });
  await new Promise(r => setImmediate(r));
  if (!menu.hidden) throw new Error("HTML menu should stay hidden when native menu succeeds");

  console.log("MENU_DISMISS_OK");
})().catch(e => { console.error(e); process.exit(1); });
'''
        with tempfile.TemporaryDirectory() as tmp:
            sp = Path(tmp) / "inline.js"
            hp = Path(tmp) / "harness.js"
            sp.write_text(script, encoding="utf8")
            hp.write_text(harness, encoding="utf8")
            proc = subprocess.run([node, str(hp), str(sp)], capture_output=True, text=True, timeout=15)
            self.assertEqual(proc.returncode, 0, f"node failed: {proc.stdout}\n{proc.stderr}")
            self.assertIn("MENU_DISMISS_OK", proc.stdout)




class UiThreadDeadlockAndLauncherTests(unittest.TestCase):
    def test_eval_js_nonblocking_on_ui_thread_uses_execute_script_async(self):
        executed = []
        sync_called = []

        class FakeCore:
            def ExecuteScriptAsync(self, script):
                executed.append(script)

        class FakeWebView:
            CoreWebView2 = FakeCore()

        class FakeNative:
            InvokeRequired = False
            webview = FakeWebView()

        class FakeWindow:
            native = FakeNative()
            def evaluate_js(self, script):
                sync_called.append(script)

        ok = dc.eval_js_nonblocking(FakeWindow(), "window.companionWindowBlur()")
        self.assertTrue(ok)
        self.assertEqual(executed, ["window.companionWindowBlur()"])
        self.assertEqual(sync_called, [])

    def test_eval_js_nonblocking_on_ui_thread_falls_back_to_background_thread(self):
        caller_tid = threading.get_ident()
        seen = []
        done = threading.Event()

        class FakeNative:
            InvokeRequired = False
            webview = None

        class FakeWindow:
            native = FakeNative()
            def evaluate_js(self, script):
                seen.append((threading.get_ident(), script))
                done.set()

        ok = dc.eval_js_nonblocking(FakeWindow(), "window.companionWindowBlur()")
        self.assertTrue(ok)
        self.assertTrue(done.wait(3.0))
        self.assertEqual(len(seen), 1)
        self.assertNotEqual(seen[0][0], caller_tid)

    def test_set_scale_releases_mutex_before_resize_native(self):
        with tempfile.TemporaryDirectory() as td:
            parent = types.SimpleNamespace(
                data_dir=Path(td),
                _config={"general": {"language": "zh-CN"}},
                _emit=lambda *a, **kw: None,
            )
            host = dc.CompanionHost(parent, ROOT)
            host.window = object()
            mutex_was_locked = []

            def fake_bounds(_w):
                return (1, (100, 100, 210, 240))

            def fake_resize(_w, ax, ay, nw, nh, clamp=True):
                acquired = host.mutex.acquire(blocking=False)
                if acquired:
                    host.mutex.release()
                mutex_was_locked.append(not acquired)
                return (ax, ay, nw, nh)

            with patch.object(dc, "native_bounds", fake_bounds), patch.object(dc, "resize_native", fake_resize), patch.object(dc, "anchored_position", lambda cx, cy, cw, ch, nw, nh: (cx, cy)):
                res = host.set_scale(1.25)
            self.assertTrue(res["ok"])
            self.assertEqual(mutex_was_locked, [False])

    def test_build_launcher_source_and_config_no_pythonw_wrapper(self):
        if str(ROOT / "tools" / "windows") not in sys.path: sys.path.insert(0, str(ROOT / "tools" / "windows"))
        import build_launcher as bl
        self.assertEqual(bl.DEFAULT_ICON.name, "desktop-wordmark.ico")
        self.assertEqual(bl.assembly_version_for("0.4.3.12beta"), "0.4.26.0")
        self.assertEqual(bl.default_aumid_for("0.4.3.12beta"), "LumeGlide.Desktop.Beta")
        self.assertEqual(bl.default_aumid_for("0.4.3.08"), "LumeGlide.Desktop")
        src = bl.render_launcher_source("0.4.3.12beta")
        self.assertIn('AssemblyTitle("LumeGlide")', src)
        self.assertIn('AssemblyProduct("LumeGlide")', src)
        self.assertIn("python312.dll", src)
        self.assertIn("Py_Main", src)
        self.assertNotIn("pythonw.exe", src)
        self.assertNotIn("CreateProcess", src)
        self.assertNotIn("Process.Start", src)
        with tempfile.TemporaryDirectory() as td:
            cfg = bl.write_launcher_config(Path(td) / "LumeGlide.launcher.cfg", entry_script="Launch.pyw", default_arg="--plan-preview")
            body = cfg.read_text(encoding="utf-8")
            self.assertIn("entry_script=Launch.pyw", body)
            self.assertIn("default_arg=--plan-preview", body)

    @unittest.skipUnless(sys.platform == "win32", "Windows PE build test")
    def test_build_launcher_exe_pe_metadata(self):
        if str(ROOT / "tools" / "windows") not in sys.path: sys.path.insert(0, str(ROOT / "tools" / "windows"))
        import build_launcher as bl
        with tempfile.TemporaryDirectory() as td:
            exe = bl.build_launcher_exe(Path(td) / "LumeGlide.exe", app_version="0.4.3.12beta")
            self.assertTrue(exe.is_file())
            self.assertGreater(exe.stat().st_size, 10_000)
            ps = (
                f"$v=(Get-Item '{exe}').VersionInfo;"
                "Write-Output ($v.FileDescription+'|'+$v.ProductName+'|'+$v.OriginalFilename+'|'+$v.FileVersion)"
            )
            out = subprocess.check_output(["powershell", "-NoProfile", "-Command", ps], text=True, timeout=15).strip()
            self.assertEqual(out, "LumeGlide|LumeGlide|LumeGlide.exe|0.4.26.0")


    @unittest.skipUnless(sys.platform == "win32", "Windows native host test")
    def test_native_launcher_reports_physical_windows_build(self):
        if str(ROOT / "tools" / "windows") not in sys.path:
            sys.path.insert(0, str(ROOT / "tools" / "windows"))
        import build_launcher as bl
        runtime=Path(sys.executable).resolve().parent
        if not (runtime/"python312.dll").is_file():
            self.skipTest("Matching embedded CPython 3.12 runtime required")
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)
            exe=bl.build_launcher_exe(path/"LumeGlide.exe")
            bl.write_launcher_config(path/"LumeGlide.launcher.cfg",entry_script="probe.py",runtime_dir=str(runtime))
            (path/"probe.py").write_text("import sys,json;from pathlib import Path;v=sys.getwindowsversion();Path(__file__).with_name('probe.json').write_text(json.dumps([v.build,v.platform_version[2]]),encoding='utf8')",encoding="utf8")
            subprocess.run([str(exe)],cwd=path,timeout=20,check=True,creationflags=subprocess.CREATE_NO_WINDOW)
            import json
            reported,kernel=json.loads((path/"probe.json").read_text("utf8"))
            self.assertEqual(reported,kernel,"Host must report the real Windows build, not 9200 compatibility mode")
            self.assertEqual(reported,sys.getwindowsversion().platform_version[2])


if __name__ == "__main__":
    unittest.main()
