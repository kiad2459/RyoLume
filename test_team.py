"""Opt-in role collaboration with one shared task budget; loopback only."""
import json
from pathlib import Path
import tempfile
import unittest

from agent_engine import agent_run
from conversation_flow import route,team_requested
from core import Endpoint,Tools
from task_metrics import TaskBudget,TaskMetrics
from test_streaming import fixture


class TeamTests(unittest.TestCase):
    def test_opt_in(self):
        self.assertTrue(team_requested("/team review project"))
        self.assertEqual(route("/team review project"),"tools")
        self.assertFalse(team_requested("quote /team test"))
        self.assertEqual(route("你好"),"chat")

    def run_team(self,limit,enabled=True,review=True):
        approvals=[]
        logs=[]
        streams=[]
        def service(h,requests):
            body=requests[-1]
            system=body["messages"][0]["content"]
            if "read-only task planner" in system:
                text="PLAN_FIXTURE"
            elif "read-only reviewer" in system:
                text="REVIEW_FIXTURE"
            else:
                text="EXECUTOR_FIXTURE"
            value={"id":"r","object":"chat.completion","created":1,"model":"fixture",
                "choices":[{"index":0,"message":{"role":"assistant","content":text},"finish_reason":"stop"}]}
            h.start(False)
            h.send(json.dumps(value).encode())
        with tempfile.TemporaryDirectory() as d,fixture(service) as (base,requests):
            t=Tools(Path(d).resolve(),lambda *a:approvals.append(a) or False,logs.append)
            t.team_mode=enabled
            t.team_review_guard=lambda:review
            t.user_text="/team audit"
            t.stream_sink=streams.append
            metrics=TaskMetrics("team",budget=TaskBudget(max_model_requests=limit))
            result=agent_run(t.user_text,Endpoint(base,"fixture",kind="custom"),t,logs.append,
                             provider={"kind":"custom","rate_limit_retries":0},task_metrics=metrics)
            self.assertEqual(len(requests),metrics.api_calls)
            return result,list(requests),logs,approvals

    def test_agent_roles_share_budget_and_only_executor_has_tools(self):
        result,requests,logs,approvals=self.run_team(3)
        self.assertEqual(len(requests),3)
        self.assertNotIn("tools",requests[0])
        self.assertTrue(requests[1]["tools"])
        self.assertNotIn("tools",requests[2])
        self.assertIn("PLAN_FIXTURE",requests[1]["messages"][-1]["content"])
        self.assertIn("EXECUTOR_FIXTURE",requests[2]["messages"][-1]["content"])
        self.assertIn("EXECUTOR_FIXTURE",result)
        self.assertIn("REVIEW_FIXTURE",result)
        self.assertFalse(approvals)
        self.assertEqual(sum("协作 ·" in s for s in logs),3)

    def test_no_review_after_denied_execution(self):
        result,requests,logs,approvals=self.run_team(3,review=False)
        self.assertEqual(len(requests),2)
        self.assertNotIn("REVIEW_FIXTURE",result)
        self.assertTrue(any("不进行复核" in line for line in logs))

    def test_low_budget_and_default_use_one_agent_request(self):
        for limit,enabled in ((2,True),(12,False)):
            result,requests,logs,approvals=self.run_team(limit,enabled)
            self.assertEqual(len(requests),1)
            self.assertEqual(result,"EXECUTOR_FIXTURE")
            self.assertFalse(approvals)
