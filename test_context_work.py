"""History, turn commits and retry behavior under cancellation and scope changes."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from context_pack import Context
from history_store import ConversationStore
from agent_engine import final_answer,IncompleteAnswer
from task_metrics import BudgetExceeded,TaskBudget,TaskMetrics


class RecallTests(unittest.TestCase):
    def test_query_selective_recall_updates_without_resummarizing(self):
        rows=[dict(kind="user",value="保留 B31，禁止外传")]
        rows.extend(dict(kind="agent",value=("日常结果 "*20)+str(i)) for i in range(80))
        rows[24]["value"]="潮汐画册的预订号是 Q8"
        rows[28]["value"]="清泉架构的标识是 E3"
        rows.append(dict(kind="user",value="最新指示：先比较"))
        ctx=Context()
        a=ctx.render("a",rows,1000,query="潮汐画册的预订号",scope="ws/a")
        b=ctx.render("a",rows,1000,query="清泉架构",scope="ws/a")
        self.assertIn("Q8",a)
        self.assertNotIn("E3",a)
        self.assertIn("E3",b)
        self.assertNotIn("Q8",b)
        self.assertEqual(ctx.builds,1)
        self.assertNotIn("Q8",ctx.render("a",rows,1000,query="游泳课程提醒",scope="ws/a"))
        rows[24]["value"]="潮汐画册的预订号是 Q7"
        self.assertIn("Q7",ctx.render("a",rows,1000,query="潮汐画册",scope="ws/a"))
        self.assertEqual(ctx.builds,2)
        rows[24]["local_only"]=True
        self.assertNotIn("Q7",ctx.render("a",rows,1000,query="潮汐画册",scope="ws/b"))
        self.assertEqual(ctx.builds,3)

    def test_no_history_recall_of_private_rows_or_tool_text(self):
        rows=[dict(kind="user",value="只读模式"),dict(kind="agent",value="不会修改"),
              dict(kind="info",value="Evidence · src.py sha256 760a"),
              dict(kind="tool",value="forbidden_tool"),dict(kind="info",value="forbidden_info")]
        rows.extend(dict(kind=k,value="Evidence · forbidden_"+k,local_only=True) for k in ("agent","user","info"))
        result=Context().render("one",rows,1200,query="forbidden")
        self.assertNotIn("forbidden",result)
        self.assertIn("760a",result)

    def test_checkpoint_local_until_durable_finish(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=ConversationStore(Path(tmp)/"history")
            c=store.ensure("s",tmp)
            scope=dict(mode="只读规划",model="m",provider_id="local",base_url="http://localhost",workspace=tmp)
            tid="t-2-abc123"
            store.begin_turn(c,tid,"分析结构",scope,can_draft=True)
            store.add_message("s","info","Evidence · test")
            reopened=ConversationStore(Path(tmp)/"history")
            c=reopened.load("s")
            self.assertTrue(all(m["local_only"] for m in c["messages"]))
            self.assertEqual(c["checkpoint"]["state"],"running")
            args=dict(private=False,usage=dict(api_calls=1),files=[])
            with self.assertRaises(ValueError):store.finish_turn("s",tid,"reply","complete",dict(scope,model="other"),0,**args)
            with patch("history_store.os.replace",side_effect=OSError("no room")):
                with self.assertRaises(OSError):
                    store.finish_turn("s",tid,"reply","complete",scope,0,**args)
            self.assertFalse(list((Path(tmp)/"history").glob("*.tmp-*")))
            self.assertIsNone(store.load("s")["context_scope"])
            self.assertEqual(store.load("s")["usage"]["api_calls"],0)
            finished=store.finish_turn("s",tid,"reply","complete",scope,0,**args)
            self.assertEqual(finished["usage"]["api_calls"],1)
            self.assertIsNone(finished["checkpoint"])
            self.assertFalse(any(m.get("local_only") for m in finished["messages"]))
            with self.assertRaises(ValueError):store.finish_turn("s",tid,"reply","complete",scope,0,**args)
            store.begin_turn(finished,"t-3-abc123","second",scope,can_draft=True)
            failed=store.finish_turn("s","t-3-abc123","budget","budget_exceeded",scope,0,**args)
            self.assertEqual(failed["checkpoint"]["state"],"budget_exceeded")
            self.assertTrue(all(m.get("local_only") for m in failed["messages"][-2:]))
            self.assertEqual(failed["context_scope"],scope)

    def test_invisible_text_cannot_be_completed(self):
        for content in ["\ufeff\u200b\u2060\r\n","\u200d\u200e", [{"type":"reasoning","text":"internal"}]]:
            with self.subTest(content=repr(content)),self.assertRaises(IncompleteAnswer):
                final_answer(SimpleNamespace(type="ai",content=content))
        self.assertEqual(final_answer(SimpleNamespace(type="ai",content="🕊️")),"🕊️")
        self.assertIn("variable",final_answer(SimpleNamespace(type="ai",content="**variable**")))

    def test_never_wait_beyond_the_remaining_budget(self):
        from rate_limit import retry_delay
        budget=TaskBudget(5,100,5)
        budget.before_attempt()
        with self.assertRaises(BudgetExceeded) as exc:budget.check_retry_delay(8)
        self.assertEqual(exc.exception.code,"time_budget")
        for value in ("NaN","-2","-inf","junk"):
            self.assertEqual(retry_delay({"retry-after":value},1),(2.0,"exponential-backoff"))

    def test_rate_limit_no_backoff_when_no_legal_next_call(self):
        from test_streaming import fixture,run_chat
        def service(h,requests):
            h.start(False,429)
            h.send(b"{}")
        with fixture(service) as (base,requests),patch("rate_limit.wait_cancelable") as wait:
            metrics=TaskMetrics("t","c","","p","m","deepseek",budget=TaskBudget(1,1000,60))
            with self.assertRaises(BudgetExceeded) as exc:run_chat(base,lambda _:None,metrics)
            self.assertEqual(exc.exception.code,"request_budget")
            self.assertEqual(len(requests),1)
            self.assertEqual(metrics.retries,0)
            wait.assert_not_called()
