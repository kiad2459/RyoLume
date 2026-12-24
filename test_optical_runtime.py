import hashlib,io,json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from optical_runtime import OpticalSession,verified_helper

class Affinity:
    def __init__(self,ok=True):self.calls=[];self.ok=ok
    def exclude(self):self.calls.append("exclude");return self.ok
    def restore(self):self.calls.append("restore")

class Process:
    def __init__(self,*events):
        self.stdout=io.StringIO("\n".join(json.dumps(x if isinstance(x,dict) else {"eventName":x}) for x in events))
        self.stdin=io.StringIO();self.dead=False
    def wait(self,timeout=None):self.dead=True;return 0
    def poll(self):return 0 if self.dead else None
    def terminate(self):self.dead=True

class OpticalTests(unittest.TestCase):
    def run_case(self,events,ok=True,**kwargs):
        proc=Process(*events);aff=Affinity(ok)
        s=OpticalSession(Path("fixture.exe"),123,spawn=lambda *a,**k:proc,affinity=aff,**kwargs)
        s.settings(.7,.5,False);s.start();s._reader.join(2)
        self.assertFalse(s._reader.is_alive())
        commands=[json.loads(x)["cmd"] for x in proc.stdin.getvalue().splitlines()]
        return s,aff,commands
    def test_picker_cancel_never_excludes(self):
        s,a,c=self.run_case(["stopped"]);self.assertNotIn("exclude",a.calls);self.assertEqual(c,[])
    def test_active_requires_picker_selected(self):
        s,a,c=self.run_case(["active","stopped"]);self.assertNotIn("exclude",a.calls);self.assertEqual(c,[])
    def test_selection_ack_and_restore(self):
        s,a,c=self.run_case(["selected","active","stopped"]);self.assertEqual(a.calls,["exclude","restore"]);self.assertEqual(c,["go","settings"]);self.assertEqual(s.status()["state"],"idle")
    def test_exclusion_failure_stops_without_go(self):
        s,a,c=self.run_case(["selected","stopped"],False);self.assertEqual(c,["stop"]);self.assertEqual(s.status()["state"],"failed")
    def test_remember_only_after_matching_native_authorized_event(self):
        token="a"*64;other="b"*64;grants=[]
        selected={"eventName":"selected","monitorToken":token}
        authorized={"eventName":"authorized","monitorToken":token}
        for events in ([selected,"active","stopped"],[authorized,selected,"active","stopped"],
                       [selected,"active",{"eventName":"authorized","monitorToken":other},"stopped"]):
            self.run_case(events,mode="remember",on_authorized=grants.append)
            self.assertEqual(grants,[])
        s,a,c=self.run_case([selected,"active",authorized,authorized,"stopped"],mode="remember",on_authorized=grants.append)
        self.assertEqual(grants,[token]);self.assertNotIn(token,str(s.status()))
        self.run_case(["selected","active",authorized,"stopped"],on_authorized=grants.append)
        self.assertEqual(grants,[token])
    def test_restore_requires_same_physical_token_and_propagates_denial(self):
        token="a"*64;other="b"*64;failed=[]
        with self.assertRaises(ValueError):OpticalSession(Path("fixture.exe"),123,mode="restore")
        with self.assertRaises(ValueError):OpticalSession(Path("fixture.exe"),123,mode="picker",monitor_token=token)
        for events,expected in [([{"eventName":"selected","monitorToken":other},"stopped"],["stop"]),
                               ([{"eventName":"error","detail":"Windows denied"},"stopped"],[])]:
            s,a,c=self.run_case(events,mode="restore",monitor_token=token,on_failure=lambda:failed.append(True))
            self.assertEqual(c,expected);self.assertNotIn("exclude",a.calls);self.assertEqual(s.status()["state"],"failed")
        self.assertEqual(failed,[True,True])
        selected={"eventName":"selected","monitorToken":token}
        s,a,c=self.run_case([selected,"active","stopped"],mode="restore",monitor_token=token)
        self.assertEqual(c,["go","settings"]);self.assertEqual(a.calls,["exclude","restore"])
    def test_restore_spawn_only_the_verified_monitor_token_no_picker_retry(self):
        calls=[];proc=Process({"eventName":"error","detail":"Windows denied"},"stopped")
        with tempfile.TemporaryDirectory() as td:
            log=Path(td)/"optical.jsonl"
            s=OpticalSession(Path("fixture.exe"),123,mode="restore",monitor_token="a"*64,
                spawn=lambda *a,**k:(calls.append(a[0]) or proc),affinity=Affinity(),diagnostics_path=log)
            s.start();s._reader.join(2)
            self.assertEqual(len(calls),1);self.assertEqual(calls[0][-2:],["restore","a"*64])
            self.assertNotIn("a"*64,log.read_text("utf8"))
    def test_gpu_profile_and_transition_diagnostics(self):
        with tempfile.TemporaryDirectory() as td:
            proc=Process("selected","adapter","active","paused","resumed","metrics","error","stopped")
            calls=[]
            def spawn(*args,**kwargs):
                calls.append(args[0]);return proc
            log=Path(td)/"optical.jsonl"
            session=OpticalSession(Path("fixture.exe"),123,target=120,profile="quality",spawn=spawn,affinity=Affinity(),diagnostics_path=log)
            session.start();session._reader.join(2)
            self.assertEqual(calls[0][-2:],["120","quality"])
            self.assertEqual(session.status()["phase"],"failed")
            records=[json.loads(x) for x in log.read_text("utf8").splitlines()]
            self.assertIn("paused",[x["event"] for x in records])
            self.assertIn("error",[x["event"] for x in records])
            self.assertNotIn("metrics",[x["event"] for x in records])
            with self.assertRaises(ValueError):OpticalSession(Path("fixture.exe"),123,profile="invalid")
    def test_invalid_settings(self):
        s=OpticalSession(Path("fixture.exe"),123,affinity=Affinity())
        for vals in [(2,0,False),(0,-1,False),(float("nan"),0,False),(0,0,1)]:
            with self.assertRaises(ValueError):s.settings(*vals)
    def test_pinned_manifest_rejects_extra_and_tamper(self):
        with tempfile.TemporaryDirectory() as td:
            b=Path(td);p=b/"RyoLumeNativeGlass.exe";p.write_bytes(b"fixture")
            m=b/"RYOLUME-GLASS-MANIFEST.json";raw=json.dumps({p.name:hashlib.sha256(p.read_bytes()).hexdigest()}).encode();m.write_bytes(raw)
            env={"RYOLUME_NATIVE_GLASS_DIR":td,"RYOLUME_NATIVE_GLASS_MANIFEST_SHA256":hashlib.sha256(raw).hexdigest()}
            with patch.dict(os.environ,env):
                self.assertEqual(verified_helper(b),p.resolve())
                (b/"extra.dll").write_bytes(b"bad");self.assertIsNone(verified_helper(b));(b/"extra.dll").unlink()
                p.write_bytes(b"tamper");self.assertIsNone(verified_helper(b))
                p.write_bytes(b"fixture");m.write_text("{}");self.assertIsNone(verified_helper(b))
