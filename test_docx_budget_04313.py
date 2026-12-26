"""Real Bridge -> attachment selection -> HTTP transport -> local receipt oracle."""
import base64
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from attachments import parse_attachment
from benchmarks.docx_budget import GOAL, attach, case, receipts, respond, sample, setup, wait
from document_workflow import DocumentJob, select_sources
from test_desktop_v02 import HttpFixture, chat_payload, json_http
from token_estimation import estimate_request


class DocumentFlow(unittest.TestCase):
    def fixture(self,handler=respond,capacity=128000):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.server=HttpFixture(handler)
        self.addCleanup(self.server.close)
        self.b,self.cid,self.opts=setup(self.root,self.server.url,capacity)

    def run_doc(self,size,first=1,last=None):
        data,expected=sample(size)
        opts=attach(self.b,self.cid,self.opts,data,first,last)
        result=self.b.start_task(GOAL,opts,self.cid)
        self.assertTrue(result.get("ok"),result)
        events=wait(self.b)
        self.assertFalse(any(e["kind"] in ("approval","tool") for e in events))
        self.assertFalse(self.b._running)
        self.assertEqual(self.b.poll(),[])
        return expected, {e["kind"]:e["value"] for e in events}

    def test_t04_short_and_mixed_single_call(self):
        for size,lang in ((1000,"zh"),(20000,"zh"),(20000,"en"),(20000,"mixed")):
            with self.subTest(lang=lang,size=size):
                row=case(size,128000,lang)
                self.assertTrue(row["success"],row)
                self.assertEqual(row["calls"],1)
                self.assertEqual(row["repeated_rows"],0)
                self.assertIsNone(row["actual_tokens"])
                self.assertGreater(row["estimated_tokens"],0)

    def test_t05_selected_ranges_no_body_in_history_or_metrics(self):
        self.fixture(capacity=4096)
        expected,events=self.run_doc(20000,11,40)
        packed=json.dumps(self.server.requests,ensure_ascii=False)
        self.assertEqual(receipts(events["reply"]),set(range(10,40)))
        self.assertNotIn("LGH00040",packed)
        self.assertNotIn("LGT00009",packed)
        self.assertNotIn("tools",self.server.requests[0]["body"])
        metric=events["metrics"]
        self.assertEqual(metric["document"]["headings"],3)
        self.assertEqual(metric["document"]["table_rows"],3)
        self.assertEqual(metric["document"]["covered_chars"],len("\n".join(expected[10:40])))
        self.assertEqual(metric["document"]["stage"],"complete")
        self.assertNotIn("LGH00010",str(self.b._history.load(self.cid)))
        self.assertNotIn("LGH00010",str(metric))
        self.assertNotIn(events["reply"],str(metric))

    def test_t05_long_single_paragraph_hidden_runs_and_omissions(self):
        xml=('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
             '<w:body><w:p><w:r><w:t>START'+'甲'*24000+'END</w:t></w:r>'
             '<w:r><w:rPr><w:vanish/></w:rPr><w:t>DO_NOT_SEND</w:t></w:r>'
             '<w:r><w:drawing><w:t>HIDDEN</w:t></w:drawing></w:r></w:p></w:body></w:document>')
        buf=io.BytesIO()
        with ZipFile(buf,"w") as z:
            z.writestr("word/document.xml",xml.encode())
            z.writestr("word/header1.xml",b"HIDDEN_HEADER")
        self.fixture(capacity=4096)
        opts=attach(self.b,self.cid,self.opts,buf.getvalue())
        self.assertTrue(self.b.start_task(GOAL,opts,self.cid).get("ok"))
        ev={e["kind"]:e["value"] for e in wait(self.b)}
        self.assertEqual(ev["metrics"]["state"],"complete")
        self.assertIn("页眉",ev["reply"])
        self.assertIn("嵌入",ev["reply"])
        pieces=[]
        for req in self.server.requests:
            body=req["body"]
            text=body["messages"][-1]["content"]
            if text.startswith("EVIDENCE_PART"):
                pieces.append(json.loads(text.splitlines()[-1])["text"])
            self.assertNotIn("HIDDEN",text)
            self.assertNotIn("DO_NOT_SEND",text)
            self.assertLessEqual(estimate_request(body)[0]+body["max_completion_tokens"],4096)
        self.assertEqual("".join(pieces),"START"+"甲"*24000+"END")
        self.assertGreater(len(pieces),1)

    def test_t06_resource_policy_changes_schedule_not_coverage(self):
        rows=[]
        for cap,profile in ((128000,"normal"),(128000,"low"),(4096,"low")):
            with patch("document_workflow.resource_profile",return_value=profile):
                row=case(80000,cap)
                self.assertTrue(row["success"],row)
                self.assertEqual(row["doc"]["profile"],profile)
                self.assertEqual(row["doc"]["parallelism"],1)
                self.assertEqual(row["doc"]["table_rows"],40)
                self.assertEqual(row["doc"]["headings"],40)
                self.assertEqual(row["covered"],400)
                self.assertEqual(row["repeated_rows"],0)
                self.assertEqual(row["doc"]["covered_chars"],row["doc"]["selected_chars"])
                self.assertEqual(row["calls"],row["doc"]["parts"]+row["doc"]["merges"]+1)
                rows.append(row)
        self.assertEqual(len({r["sha256"] for r in rows}),1)
        self.assertGreater(rows[1]["calls"],rows[0]["calls"])
        self.assertGreater(rows[2]["calls"],12)
        self.assertGreater(rows[2]["doc"]["merges"],0)

    def test_t07_provider_rejects_window_then_smaller_batches(self):
        def narrower(method,path,body,n):
            if estimate_request(body)[0]+body.get("max_completion_tokens",0)>17000:
                return json_http({"error":{"code":"context_length_exceeded"}},400)
            return respond(method,path,body,n)
        self.fixture(narrower,capacity=64000)
        _,events=self.run_doc(20000)
        metric=events["metrics"]
        self.assertEqual(metric["state"],"complete")
        self.assertIn(metric["document"]["replans"],(1,2,3))
        self.assertEqual(receipts(events["reply"]),set(range(100)))
        self.assertEqual(metric["api_calls"],len(self.server.requests))
        self.assertEqual(metric["budget"]["reserved_input"],0)
        self.assertLessEqual(metric["errors"],3)

    def test_t07_incomplete_map_is_not_success(self):
        def invalid(method,path,body,n):
            if n==2:return json_http(chat_payload("unstructured"))
            return respond(method,path,body,n)
        self.fixture(invalid,capacity=4096)
        _,events=self.run_doc(20000)
        metric=events["metrics"]
        self.assertEqual(metric["state"],"paused")
        self.assertEqual(metric["api_calls"],2)
        self.assertEqual(metric["document"]["done"],1)
        self.assertEqual(metric["document"]["stop_reason"],"invalid_evidence")
        self.assertNotIn("unstructured",events["reply"])

    def test_t07_gap_in_partition_fails_even_with_valid_model_output(self):
        raw,_=sample(1000)
        a=parse_attachment("fixture.docx",base64.b64encode(raw).decode(),complete=True)
        job=DocumentJob(select_sources([a]),GOAL)
        job.state["spans"]=[[0,1,len(a["text"]),1,a["count"]]]
        with self.assertRaises(ValueError):job.verify()
