import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import Mock

from optical_consent import OpticalConsentStore

A="a"*64
B="b"*64


def fixture_store(path):
    # A deterministic local test codec; actual Windows DPAPI checked separately.
    return OpticalConsentStore(path,seal=lambda b:b"fixture:"+b,
        unseal=lambda b:b[len(b"fixture:"):] if b.startswith(b"fixture:") else b"")


class OpticalConsentTests(unittest.TestCase):
    def test_grant_and_startup_preference_are_separate_and_persist(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"grant.enc";store=fixture_store(path)
            self.assertEqual(store.status(),{"remembered":False,"auto_restore":False})
            self.assertFalse(path.exists())
            with self.assertRaises(ValueError):store.set_auto(True)
            with self.assertRaises(ValueError):store.remember("bad")
            self.assertEqual(store.remember(A),{"remembered":True,"auto_restore":False})
            with self.assertRaises(ValueError):store.set_auto(1)
            self.assertEqual(store.set_auto(True),{"remembered":True,"auto_restore":True})
            reloaded=fixture_store(path)
            self.assertEqual(reloaded.read(),{"schema":1,"monitor":A,"auto":True})
            self.assertEqual(reloaded.remember(B),{"remembered":True,"auto_restore":False})
            self.assertEqual(store.read()["monitor"],B)
            self.assertEqual(store.forget(),{"remembered":False,"auto_restore":False})
            self.assertIsNone(fixture_store(path).read())
    def test_malformed_records_never_grant_permission(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"grant.enc"
            for value in [b"random",b"fixture:"+json.dumps({"schema":1,"auto":True}).encode(),
                    b"fixture:"+json.dumps({"schema":True,"auto":True,"monitor":A}).encode(),
                    b"fixture:"+json.dumps({"schema":1,"auto":1,"monitor":A}).encode(),
                    b"fixture:"+json.dumps({"schema":1,"auto":True,"monitor":"DISPLAY1"}).encode(),
                    b"fixture:"+json.dumps({"schema":1,"auto":True,"monitor":A,"extra":"yes"}).encode(),
                    b"x"*4097]:
                path.write_bytes(value);self.assertIsNone(fixture_store(path).read())
    @unittest.skipUnless(os.name=="nt","Windows DPAPI fixture")
    def test_real_dpapi_is_opaque_and_local(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"grant.enc";store=OpticalConsentStore(path)
            store.remember(A);store.set_auto(True)
            self.assertNotIn(A.encode(),path.read_bytes())
            self.assertTrue(OpticalConsentStore(path).read()["auto"])
            store.forget();self.assertFalse(path.exists())


class OpticalBridgePolicyTests(unittest.TestCase):
    @staticmethod
    def bridge(store):
        from desktop_shell import Bridge
        b=Bridge.__new__(Bridge);b._optical_grant=store
        b._optical_control_lock=threading.RLock();b._optical_startup_checked=False
        b._config={"appearance":{"material":24,"glass_blur":37,"glass_refraction":65,
              "background_mode":"default","background_rendering":False,
              "optical_target":60,"optical_profile":"quality"}}
        b.optical_start=Mock(return_value={"state":"selecting"})
        b.optical_status=Mock(return_value={"state":"idle",**store.status()})
        return b
    def test_startup_never_runs_without_explicit_auto_and_uses_saved_appearance_once(self):
        with tempfile.TemporaryDirectory() as td:
            store=fixture_store(Path(td)/"consent")
            b=self.bridge(store);b.optical_restore_startup();b.optical_start.assert_not_called()
            store.remember(A);b=self.bridge(store);b.optical_restore_startup();b.optical_start.assert_not_called()
            store.set_auto(True);b=self.bridge(store)
            b.optical_restore_startup();b.optical_restore_startup()
            b.optical_start.assert_called_once_with(24,65,37,False,60,"quality","restore")
    def test_ineligible_appearance_and_startup_denied(self):
        with tempfile.TemporaryDirectory() as td:
            store=fixture_store(Path(td)/"consent");store.remember(A);store.set_auto(True)
            for change in [{"background_mode":"global"},{"material":100},{"glass_blur":0,"glass_refraction":0}]:
                b=self.bridge(store);b._config["appearance"].update(change)
                b.optical_restore_startup();b.optical_start.assert_not_called()
            b=self.bridge(store);b.optical_start.return_value={"error":"Windows denied"}
            b.optical_restore_startup();self.assertFalse(store.read()["auto"])
            self.assertEqual(store.read()["monitor"],A)
    def test_explicit_stop_disables_auto_internal_stop_preserves_it_and_forget_revokes(self):
        with tempfile.TemporaryDirectory() as td:
            store=fixture_store(Path(td)/"consent");store.remember(A);store.set_auto(True)
            b=self.bridge(store);b.optical_stop(False);self.assertTrue(store.read()["auto"])
            b.optical_stop(True);self.assertFalse(store.read()["auto"])
            b.optical_forget();self.assertIsNone(store.read())
            self.assertIn("error",b.optical_auto(True))
    @unittest.skipUnless(shutil.which("node"),"Node runtime not available")
    def test_actual_appearance_controls_route_checkbox_and_restore(self):
        # Run the actual UI's optical section against a deterministic DOM and
        # mocked bridge: no WebView, monitor enumeration or capture API.
        source=(Path(__file__).parent/"appearance.js").read_text("utf8")
        optical=source[source.index("let opticalState="):source.index("function renderMaterial(")]
        prefix=r"""
const assert=require('node:assert/strict');
const nodes=new Map();const $=(id)=>{if(!nodes.has(id))nodes.set(id,{checked:false,value:id==='opticalFps'?'60':'auto'});return nodes.get(id)};
const tr=(zh,en)=>en;
const materialDraft={background_mode:'default',material:24,glass_blur:37,glass_refraction:65,background_rendering:false};
let calls=[],backend={available:true,state:'idle',remembered:false,auto_restore:false};
const window={addEventListener(){},pywebview:{api:{
 optical_status:async()=>({...backend}),optical_settings:async()=>({ok:true}),optical_auto:async(v)=>{calls.push(['auto',v]);backend.auto_restore=v;return {ok:true}},
 optical_start:async(...args)=>{calls.push(['start',args.at(-1)]);return {ok:true}},
 optical_stop:async(v)=>{calls.push(['stop',v]);backend.auto_restore=false;return {ok:true}},
 optical_forget:async()=>{calls.push(['forget']);backend.remembered=false;return {ok:true}},
 optical_demo:async(v)=>{calls.push(['demo',v]);backend.demo_state=v?'demo':'live';return {ok:true}},
 optical_restore_startup:async()=>{calls.push(['startup']);return {}}
}}};
const document={querySelectorAll:()=>[]},innerWidth=800,innerHeight=600;const updateGlassBlurHint=()=>{};const showToast=()=>{};const syncNativeGlass=()=>{};
const setInterval=()=>1,clearInterval=()=>{},setTimeout=(fn)=>fn();let nativeMaterialKey='';
"""
        suffix=r"""
(async()=>{
 await refreshOptical();assert.equal($('opticalAuto').disabled,true);assert.equal($('opticalToggle').textContent,'Choose display and enable');
 await opticalAction('remember');assert.deepEqual(calls.at(-1),['start','remember']);
 backend.remembered=true;await refreshOptical();assert.equal($('opticalAuto').disabled,false);
 assert.equal($('opticalToggle').textContent,'Restore authorised display');
 $('opticalAuto').checked=true;await opticalAction('auto');assert.deepEqual(calls.at(-1),['auto',true]);
 await toggleOptical();assert.deepEqual(calls.at(-1),['start','restore']);
 await opticalAction('picker');assert.deepEqual(calls.at(-1),['start','picker']);
 await opticalAction('stop');assert.deepEqual(calls.at(-1),['stop',true]);assert.equal($('opticalAuto').checked,false);
 await opticalAction('forget');assert.equal($('opticalAuto').disabled,true);
 backend.state='active';backend.demo_available=true;backend.demo_state='live';await refreshOptical();
 assert.equal($('opticalDemo').disabled,false);assert.equal($('opticalDemoBadge').hidden,true);
 await opticalAction('demo_on');assert.deepEqual(calls.at(-1),['demo',true]);assert.equal($('opticalDemoBadge').hidden,false);
 await opticalAction('demo_off');assert.deepEqual(calls.at(-1),['demo',false]);assert.equal($('opticalDemoBadge').hidden,true);
 tryOpticalStartup();tryOpticalStartup();await Promise.resolve();
 assert.equal(calls.filter(row=>row[0]==='startup').length,1);
})().catch(e=>{console.error(e);process.exitCode=1});
"""
        with tempfile.TemporaryDirectory() as td:
            script=Path(td)/"ui-fixture.js";script.write_text(prefix+optical+suffix,"utf8")
            run=subprocess.run([shutil.which("node"),str(script)],capture_output=True,text=True,encoding="utf8",timeout=15)
            self.assertEqual(run.returncode,0,run.stderr)
