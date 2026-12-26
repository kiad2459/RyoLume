"""Regression probes for stale Studio approvals and interrupted work."""
import json
import tempfile
import unittest
from unittest.mock import patch

from agent_studio import AgentStudio, StudioError, _write
from agent_studio_ui import StudioAPI
from test_agent_studio import provider, SKILL, reply
from test_streaming import fixture
from studio_scoped_tools import prepare, run
from studio_task_graph import build_plan, execute
from studio_parallel_tools import prepare_parallel, run_parallel


class StudioReliabilityTests(unittest.TestCase):
    def test_changed_skill_and_provider_reject_stale_group_approval(self):
        with tempfile.TemporaryDirectory() as d, fixture(lambda h, r: reply(h, "proposal")) as (base, calls):
            s = AgentStudio(d)
            p = provider(base, "m")
            m = s.create_agent("Manager", "Coordinate", SKILL, p, "manager")
            a = s.create_agent("Worker", "Review", SKILL, p)
            g = s.create_group("Team", m["id"], [m["id"], a["id"]])
            old = s.roster(g["id"])
            s.update_agent(a["id"], "Worker", "Review", SKILL+"\nNew instruction.", p, "specialist")
            with self.assertRaises(StudioError):
                s.run_group(g["id"], "Review", old, 4)
            old = s.roster(g["id"])
            s.update_agent(a["id"], "Worker", "Review", SKILL+"\nNew instruction.", dict(p, max_output_tokens=1024), "specialist")
            with self.assertRaises(StudioError):
                s.run_group(g["id"], "Review", old, 4)
            self.assertEqual(calls, [])

    def test_credential_rotation_invalidates_approval_without_persisting_secret(self):
        with tempfile.TemporaryDirectory() as d, fixture(lambda h, r: reply(h, "done")) as (base, calls):
            s = AgentStudio(d)
            a = s.create_agent("Worker", "Review", SKILL, provider(base, "m", "session"))
            s.set_key(a["id"], "first-fake-secret")
            old = s._recipient(s.get_agent(a["id"]))
            c = s.new_private_chat(a["id"])
            s.set_key(a["id"], "second-fake-secret")
            new = s._recipient(s.get_agent(a["id"]))
            self.assertNotEqual(new, old)
            with self.assertRaises(StudioError):
                s.chat_agent(a["id"], c["id"], "Review", old)
            with self.assertRaises(StudioError):
                s.chat_agent(a["id"], c["id"], "Review", new)
            self.assertFalse(calls)
            self.assertNotIn("fake-secret", json.dumps(s.get_agent(a["id"])))

    def test_interrupted_status_is_visible_without_replaying(self):
        with tempfile.TemporaryDirectory() as d:
            s = AgentStudio(d)
            p = provider("http://127.0.0.1:1/v1", "m")
            m = s.create_agent("Manager", "Coordinate", SKILL, p, "manager")
            a = s.create_agent("Worker", "Review", SKILL, p)
            g = s.create_group("Team", m["id"], [m["id"], a["id"]])
            c = s.new_private_chat(a["id"])
            g["status"] = "running"
            c["status"] = "running"
            c["messages"] = [{"role":"user", "content":"Unfinished"}]
            _write(s._record("groups", g["id"]), g)
            _write(s._private_path(a["id"], c["id"]), c)
            fresh = AgentStudio(d)
            api = StudioAPI(fresh)
            self.assertEqual(api.group(g["id"])["value"]["status"], "interrupted")
            self.assertEqual(api.initial()["value"]["groups"][0]["status"], "interrupted")
            pc = api.private_chat(a["id"], c["id"])["value"]
            self.assertEqual(pc["status"], "interrupted")
            self.assertEqual(pc["messages"], c["messages"])
            self.assertFalse(api.busy())
            self.assertFalse(fresh.cancel(g["id"]))

    def test_failed_initial_save_releases_job_slot(self):
        with tempfile.TemporaryDirectory() as d:
            s = AgentStudio(d)
            p = provider("http://127.0.0.1:1/v1", "m")
            a = s.create_agent("Worker", "Review", SKILL, p)
            c = s.new_private_chat(a["id"])
            with patch("agent_studio._write", side_effect=OSError("disk fault")):
                with self.assertRaises(OSError):
                    s.chat_agent(a["id"], c["id"], "Review", s._recipient(a))
            self.assertFalse(s._running)
            self.assertFalse(s._cancel)
            self.assertEqual(s.get_private_chat(a["id"], c["id"])["status"], "idle")

    def test_final_write_failure_does_not_strand_studio(self):
        with tempfile.TemporaryDirectory() as d, fixture(lambda h, r: reply(h, "done")) as (base, calls):
            s = AgentStudio(d)
            a = s.create_agent("Worker", "Review", SKILL, provider(base, "m"))
            c = s.new_private_chat(a["id"])
            real_write = _write
            def writing(path, value):
                if value.get("status") == "discussion_complete":
                    raise OSError("disk fault on final persist")
                return real_write(path, value)
            with patch("agent_studio._write", side_effect=writing):
                with self.assertRaises(OSError):
                    s.chat_agent(a["id"], c["id"], "Review", s._recipient(a))
            self.assertEqual(len(calls),1)
            self.assertFalse(s._running)
            self.assertFalse(s._cancel)
            self.assertEqual(s.get_private_chat(a["id"], c["id"])["status"], "interrupted")

    def test_group_running_state_not_reported_as_interrupted(self):
        with tempfile.TemporaryDirectory() as d:
            s = AgentStudio(d)
            p = provider("http://127.0.0.1:1/v1", "m")
            m = s.create_agent("Manager", "Coordinate", SKILL, p, "manager")
            a = s.create_agent("Worker", "Review", SKILL, p)
            g = s.create_group("Team", m["id"], [m["id"], a["id"]])
            g["status"] = "running"
            _write(s._record("groups", g["id"]), g)
            s._running.add(g["id"])
            self.assertEqual(s.get_group(g["id"])["status"], "running")
            self.assertEqual(s.list_groups()[0]["status"], "running")
            s._running.clear()
            self.assertEqual(s.get_group(g["id"])["status"], "interrupted")

    def test_scoped_native_tool_approval_invalid_after_key_rotation(self):
        worker_id=[]
        def manager(h, req):
            if "Stage: planning" in req[-1]["messages"][0]["content"]:
                reply(h,json.dumps({"assignments":[{"agent_id":worker_id[0],"task":"Review evidence"}]}))
            else: reply(h,"Synthesis")
        with tempfile.TemporaryDirectory() as d, fixture(manager) as (murl, mc), fixture(lambda h,r: reply(h,"Evidence")) as (wurl, wc):
            s=AgentStudio(d)
            m=s.create_agent("Manager","Coordinate",SKILL,provider(murl,"m"),"manager")
            a=s.create_agent("Worker","Review",SKILL,provider(wurl,"w","session"),artifact_tools=True)
            s.set_key(a["id"], "first-fake-key")
            worker_id.append(a["id"])
            g=s.create_group("Team",m["id"],[m["id"],a["id"]])
            self.assertEqual(s.run_group(g["id"],"Review source",s.roster(g["id"]),4)["status"],"discussion_complete")
            self.assertEqual(execute(s,g["id"],build_plan(s,g["id"]))["state"],"verified")
            plan=prepare(s,g["id"],a["id"],"agent-01.md","Review")
            spec=[{"agent_id":a["id"],"filename":"agent-01.md","instruction":"Review"}]
            parallel=prepare_parallel(s,g["id"],spec,max_workers=1)
            s.set_key(a["id"],"second-fake-key")
            before=len(wc)
            with self.assertRaises(StudioError): run(s,g["id"],plan)
            with self.assertRaises(StudioError): run_parallel(s,g["id"],parallel)
            self.assertEqual(len(wc),before)
            self.assertNotEqual(prepare_parallel(s,g["id"],spec,max_workers=1)["approval_digest"],parallel["approval_digest"])
            self.assertNotEqual(prepare(s,g["id"],a["id"],"agent-01.md","Review")["approval_digest"],plan["approval_digest"])

if __name__ == "__main__":
    unittest.main()
