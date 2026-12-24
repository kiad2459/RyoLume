"""Recording demo tests: only mocked capture events and synthetic affinity."""
import json
import queue
import threading
import time
import unittest
from pathlib import Path
from subprocess import TimeoutExpired
from optical_runtime import OpticalSession,DisplayAffinity


class FakeAffinity(DisplayAffinity):
    def __init__(self,events,prior=0,fail_release=False,fail_resume=False):
        super().__init__(123)
        self.events=events;self.value=prior;self.fail_release=fail_release;self.fail_resume=fail_resume
    def _get(self):return self.value
    def _set(self,value):
        self.events.append(("affinity",value));self.value=value;return True
    def release_for_demo(self):
        self.events.append(("release_requested",None))
        return False if self.fail_release else super().release_for_demo()
    def resume_exclude(self):
        self.events.append(("resume_requested",None))
        return False if self.fail_resume else super().resume_exclude()


class Pipe:
    def __init__(self,events):self.events=events
    def write(self,line):self.events.append(("command",json.loads(line)["cmd"]))
    def flush(self):pass


class Process:
    def __init__(self,events):
        self.events=events;self.incoming=queue.Queue();self.stdin=Pipe(events);self.stdout=self
        self.dead=threading.Event()
    def __iter__(self):
        while True:
            item=self.incoming.get()
            if item is None:return
            yield json.dumps(item)
    def emit(self,name,**fields):
        self.events.append(("event",name));self.incoming.put({"eventName":name,**fields})
    def finish(self):
        self.emit("stopped");self.dead.set();self.incoming.put(None)
    def wait(self,timeout=None):
        if not self.dead.wait(timeout):raise TimeoutExpired("fixture",timeout)
        return 0
    def poll(self):return 0 if self.dead.is_set() else None
    def terminate(self):self.finish()


FROZEN=dict(captureStopped=True,poolDisposed=True,frameFrozen=True,previewRestored=True)
ACTIVE=dict(captureStopped=True,windowsRestored=True)
RESUMED=dict(hostExcluded=True,previewExcluded=True,sameDisplay=True,poolReady=True)


class RecordingDemoTests(unittest.TestCase):
    def wait_for(self,predicate):
        end=time.monotonic()+2
        while time.monotonic()<end:
            if predicate():return
            time.sleep(.01)
        self.fail("Recording fixture did not reach expected state")
    def case(self,**options):
        events=[];aff=FakeAffinity(events,**options);proc=Process(events)
        session=OpticalSession(Path("fixture.exe"),123,spawn=lambda *a,**k:proc,affinity=aff)
        session.start();proc.emit("selected");proc.emit("active")
        self.wait_for(lambda:session.status()["state"]=="active")
        def cleanup():
            if proc.poll() is None:proc.finish()
            session._reader.join(2)
        self.addCleanup(cleanup)
        return session,proc,aff,events
    def ready(self,s,p):
        p.emit("demo_ready");self.wait_for(lambda:s._demo_ready)
    def frozen(self,s,p):
        self.assertNotIn("error",s.demo(True));p.emit("demo_frozen",**FROZEN)
        self.wait_for(lambda:s.status()["demo_state"]=="awaiting_host")
        p.emit("demo_active",**ACTIVE);self.wait_for(lambda:s.status()["demo_state"]=="demo")
    def test_full_order_freeze_before_release_then_exclude_before_resume(self):
        s,p,a,events=self.case();self.ready(s,p)
        self.assertNotIn("error",s.demo(True))
        self.assertEqual(a.value,0x11);self.assertNotIn(("release_requested",None),events)
        p.emit("demo_frozen",**FROZEN);self.wait_for(lambda:s.status()["demo_state"]=="awaiting_host")
        self.assertEqual(a.value,0)
        self.assertLess(events.index(("command","demo_freeze")),events.index(("event","demo_frozen")))
        self.assertLess(events.index(("event","demo_frozen")),events.index(("affinity",0)))
        self.assertLess(events.index(("affinity",0)),events.index(("command","demo_visible")))
        p.emit("demo_active",**ACTIVE);self.wait_for(lambda:s.status()["demo_state"]=="demo")
        self.assertNotIn("error",s.demo(False));self.assertEqual(a.value,0x11)
        request=events.index(("resume_requested",None))
        self.assertLess(request,events.index(("affinity",0x11),request))
        self.assertLess(events.index(("affinity",0x11),request),events.index(("command","demo_resume")))
        self.assertEqual(s.status()["demo_state"],"resuming")
        p.emit("demo_resumed",**RESUMED);self.wait_for(lambda:s.status()["demo_state"]=="live")
    def test_no_frame_or_original_protection_disallows_demo(self):
        s,p,a,events=self.case();self.assertIn("error",s.demo(True))
        self.assertNotIn(("command","demo_freeze"),events)
        s2,p2,a2,e2=self.case(prior=1);self.ready(s2,p2)
        self.assertFalse(s2.status()["demo_available"]);self.assertIn("error",s2.demo(True))
        self.assertNotIn(("affinity",0),e2)
        p2.finish();s2._reader.join(2);self.assertEqual(a2.value,1)
    def test_missing_proof_never_releases_host(self):
        s,p,a,events=self.case();self.ready(s,p);s.demo(True)
        p.emit("demo_frozen",captureStopped=True,poolDisposed=False,frameFrozen=True,previewRestored=True)
        self.wait_for(lambda:s.status()["state"]=="failed")
        self.assertEqual(a.value,0x11)
        self.assertNotIn(("release_requested",None),events)
        self.assertIn(("command","stop"),events);self.assertNotIn(("command","demo_visible"),events)
    def test_preview_release_host_failure_does_not_ack(self):
        s,p,a,events=self.case(fail_release=True);self.ready(s,p);s.demo(True)
        p.emit("demo_frozen",**FROZEN);self.wait_for(lambda:s.status()["state"]=="failed")
        self.assertEqual(a.value,0x11);self.assertNotIn(("command","demo_visible"),events)
        self.assertIn(("command","stop"),events)
    def test_reexclude_failure_never_requests_restart(self):
        s,p,a,events=self.case(fail_resume=True);self.ready(s,p);self.frozen(s,p)
        self.assertIn("error",s.demo(False));self.assertEqual(a.value,0)
        self.assertNotIn(("command","demo_resume"),events);self.assertIn(("command","stop"),events)
        self.assertEqual(s.status()["state"],"failed")
    def test_native_resume_denial_preserves_protection_until_process_exits(self):
        s,p,a,events=self.case();self.ready(s,p);self.frozen(s,p);s.demo(False)
        p.emit("error",detail="Original display changed");self.wait_for(lambda:s.status()["state"]=="failed")
        self.assertEqual(a.value,0x11);self.assertEqual(events.count(("command","demo_resume")),1)
        p.finish();s._reader.join(2);self.assertEqual(a.value,0)
    def test_invalid_resume_ack_stops_instead_of_declaring_live(self):
        s,p,a,events=self.case();self.ready(s,p);self.frozen(s,p);s.demo(False)
        p.emit("demo_resumed",hostExcluded=True,previewExcluded=False,sameDisplay=True,poolReady=True)
        self.wait_for(lambda:s.status()["state"]=="failed")
        self.assertIn(("command","stop"),events);self.assertEqual(a.value,0x11)
    def test_real_prior_protection_never_bypassed_or_overwritten(self):
        events=[];a=FakeAffinity(events,prior=1)
        self.assertTrue(a.exclude());self.assertFalse(a.release_for_demo())
        self.assertTrue(a.restore());self.assertEqual(a.value,1)
        a=FakeAffinity(events);a.exclude();a.value=1
        self.assertFalse(a.restore());self.assertEqual(a.value,1)
    def test_still_running_helper_never_releases_host_on_stop_failure(self):
        class Stuck(Process):
            def wait(self,timeout=None):raise TimeoutExpired("fixture",timeout)
            def terminate(self):raise OSError("fixture refuses to terminate")
        events=[];a=FakeAffinity(events);a.exclude()
        p=Stuck(events);s=OpticalSession(Path("fixture.exe"),123,affinity=a)
        s._process=p;s._state="active"
        s.stop()
        self.assertEqual(a.value,0x11);self.assertEqual(s.status()["state"],"failed")
