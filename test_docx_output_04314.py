"""Regression for the observed provider output-cap interruption; loopback only."""
import json
import unittest
from benchmarks.docx_budget import respond, receipts
from test_desktop_v02 import chat_payload, json_http
import test_docx_budget_04313 as base

class OutputRecovery(unittest.TestCase):
    fixture=base.DocumentFlow.fixture
    run_doc=base.DocumentFlow.run_doc

    def test_direct_length_adapts_without_replaying_direct(self):
        def handler(method,path,body,n):
            text=body['messages'][-1]['content']
            if text.startswith('DOCUMENT_SELECTION'):
                return json_http(chat_payload('partial',finish='length',usage={'prompt_tokens':15816,'completion_tokens':4096,'total_tokens':19912}))
            return respond(method,path,body,n)
        self.fixture(handler,capacity=1048576)
        _,events=self.run_doc(20000)
        metrics=events['metrics']
        self.assertEqual(metrics['state'],'complete')
        self.assertEqual(metrics['document']['covered_chars'],metrics['document']['selected_chars'])
        self.assertEqual(receipts(events['reply']),set(range(100)))
        texts=[r['body']['messages'][-1]['content'] for r in self.server.requests]
        self.assertEqual(sum(s.startswith('DOCUMENT_SELECTION') for s in texts),1)
        self.assertGreaterEqual(sum(s.startswith('EVIDENCE_PART') for s in texts),2)
        self.assertEqual(metrics['api_calls'],len(texts))
        self.assertFalse(metrics['budget']['exceeded'])
        self.assertNotIn('partial',events['reply'])

    def test_map_length_splits_only_unverified_part(self):
        seen=[]
        def handler(method,path,body,n):
            text=body['messages'][-1]['content']
            if text.startswith('EVIDENCE_PART'):
                span=json.loads(text.splitlines()[-1])['source']
                seen.append(span)
                if len(seen)==2:return json_http(chat_payload('partial',finish='length'))
            return respond(method,path,body,n)
        self.fixture(handler,capacity=4096)
        _,events=self.run_doc(20000)
        self.assertEqual(events['metrics']['state'],'complete')
        self.assertEqual(receipts(events['reply']),set(range(100)))
        self.assertEqual(len(seen),len(set(seen)))
        self.assertEqual(events['metrics']['document']['covered_chars'],events['metrics']['document']['selected_chars'])

    def test_final_length_compacts_once_with_no_source_replay(self):
        seen=[]
        def handler(method,path,body,n):
            text=body['messages'][-1]['content']
            seen.append(text)
            if text.startswith('DOCUMENT_SYNTHESIS') and 'Output-cap recovery' not in text:
                return json_http(chat_payload('partial',finish='length'))
            return respond(method,path,body,n)
        self.fixture(handler,capacity=4096)
        _,events=self.run_doc(20000)
        self.assertEqual(events['metrics']['state'],'complete')
        self.assertEqual(receipts(events['reply']),set(range(100)))
        finals=[s for s in seen if s.startswith('DOCUMENT_SYNTHESIS')]
        self.assertEqual(len(finals),2)
        self.assertIn('Output-cap recovery',finals[1])
        for i in range(100):self.assertEqual(''.join(seen).count(f'END{i:05d}'),1)

    def test_permanent_length_failure_does_not_loop(self):
        def handler(method,path,body,n):
            return json_http(chat_payload('partial',finish='length'))
        self.fixture(handler,capacity=1048576)
        _,events=self.run_doc(20000)
        metrics=events['metrics']
        self.assertEqual(metrics['state'],'paused')
        self.assertEqual(metrics['document']['done'],0)
        self.assertEqual(metrics['document']['stop_reason'],'output_limit')
        calls=len(self.server.requests)
        self.assertLessEqual(calls,6)
        self.assertEqual(len({json.dumps(r['body'],sort_keys=True) for r in self.server.requests}),calls)
        info=self.b.recovery_info(self.cid,self.opts)
        self.assertFalse(info['can_resume'])
        self.assertEqual(info['reason'],'output_limit')
        self.assertIn('error',self.b.start_task('/resume',dict(self.opts,document_continue={'ticket':info['ticket'],'root':info['root']}),self.cid))
        self.assertEqual(len(self.server.requests),calls)

    def test_explicit_request_cap_still_stops_after_one(self):
        self.fixture(lambda *a:json_http(chat_payload('partial',finish='length')),capacity=1048576)
        self.assertTrue(self.b.save_preferences({'budgets':{'max_model_requests':1}})['ok'])
        _,events=self.run_doc(20000)
        self.assertEqual(events['metrics']['state'],'budget_exceeded')
        self.assertEqual(events['metrics']['document']['done'],0)
        self.assertEqual(len(self.server.requests),1)

    def test_old_incomplete_checkpoint_resumes_with_new_plan(self):
        from unittest.mock import patch
        from agent_engine import IncompleteAnswer
        from benchmarks.docx_budget import wait
        def handler(method,path,body,n):
            text=body['messages'][-1]['content']
            if text.startswith('DOCUMENT_SELECTION'):
                return json_http(chat_payload('partial',finish='length'))
            return respond(method,path,body,n)
        self.fixture(handler,capacity=1048576)
        with patch('agent_engine.final_answer',side_effect=IncompleteAnswer('legacy incomplete')):
            _,events=self.run_doc(20000)
        self.assertEqual(events['metrics']['document']['stop_reason'],'incomplete')
        info=self.b.recovery_info(self.cid,self.opts)
        self.assertTrue(info['can_resume'])
        self.assertTrue(self.b.start_task('/resume',dict(self.opts,document_continue={'ticket':info['ticket'],'root':info['root']}),self.cid)['ok'])
        result={e['kind']:e['value'] for e in wait(self.b)}
        self.assertEqual(result['metrics']['state'],'complete')
        self.assertEqual(receipts(result['reply']),set(range(100)))
        self.assertEqual(sum(r['body']['messages'][-1]['content'].startswith('DOCUMENT_SELECTION') for r in self.server.requests),1)

    def test_other_incomplete_reason_does_not_retry(self):
        self.fixture(lambda *a:json_http(chat_payload('partial',finish='content_filter')),capacity=1048576)
        _,events=self.run_doc(20000)
        self.assertEqual(events['metrics']['state'],'paused')
        self.assertEqual(len(self.server.requests),1)
        self.assertEqual(events['metrics']['document']['stop_reason'],'incomplete')

class PlanOutputRecovery(unittest.TestCase):
    def test_responses_explicit_length_recovers_and_charges_once(self):
        import httpx
        from test_plan_docx_04313 import PlanDocument
        from benchmarks.docx_budget import GOAL,wait
        # Use the same authenticated mock account and attachment entry point,
        # but supply a terminal incomplete response with actual usage.
        helper=PlanDocument('test_plan_long_docx_coverage_and_metering')
        self.addCleanup(helper.doCleanups)
        b,cid,opts,args=helper.setup_job(20000)
        original=b._plan.factory
        sent=[]
        def factory():
            def handle(req):
                payload=json.loads(req.content)
                text=payload['input'][-1]['content']
                sent.append(text)
                self.assertNotIn('max_output_tokens',payload)
                if text.startswith('DOCUMENT_SELECTION'):
                    usage={'input_tokens':15816,'output_tokens':4096,'total_tokens':19912}
                    e={'type':'response.incomplete','response':{'status':'incomplete','incomplete_details':{'reason':'max_output_tokens'},'usage':usage}}
                    return httpx.Response(200,text='data: '+json.dumps(e)+'\n\n')
                with original() as c:return c.send(req)
            return httpx.Client(transport=httpx.MockTransport(handle),follow_redirects=False)
        b._plan.factory=factory
        self.assertTrue(b.start_task(GOAL,args,cid)['ok'])
        events={e['kind']:e['value'] for e in wait(b)}
        m=events['metrics']
        self.assertEqual(m['state'],'complete')
        self.assertEqual(receipts(events['reply']),set(range(100)))
        self.assertEqual(m['document']['covered_chars'],m['document']['selected_chars'])
        self.assertEqual(sum(t.startswith('DOCUMENT_SELECTION') for t in sent),1)
        self.assertEqual(m['api_calls'],len(sent))
        self.assertEqual(m['budget']['observed_total_tokens'],19912)

    def test_deepseek_stream_length_and_usage_then_complete(self):
        from test_streaming import fixture
        from agent_engine import agent_run
        from core import Endpoint
        from task_metrics import TaskMetrics
        from document_workflow import DocumentJob,select_sources
        from attachments import parse_attachment
        from benchmarks.docx_budget import sample,GOAL
        from types import SimpleNamespace
        import base64
        raw,_=sample(20000)
        selected=parse_attachment('fixture.docx',base64.b64encode(raw).decode(),complete=True)
        job=DocumentJob(select_sources([selected]),GOAL)
        chunks=[]
        def service(h,requests):
            req=requests[-1]
            text=req['messages'][-1]['content']
            h.start()
            if text.startswith('DOCUMENT_SELECTION'):
                h.emit({'content':'UNVERIFIED_PARTIAL'})
                h.emit(finish='length')
                h.emit(usage={'prompt_tokens':15816,'completion_tokens':4096,'total_tokens':19912})
            else:
                _,_,raw=respond('POST','/chat/completions',req,len(requests))
                h.emit({'content':json.loads(raw)['choices'][0]['message']['content']})
                h.emit(finish='stop')
                h.emit(usage={'prompt_tokens':100,'completion_tokens':50,'total_tokens':150})
            h.send(b'data: [DONE]\r\n\r\n')
        with fixture(service) as (url,requests):
            ep=Endpoint(url,'deepseek-flash',kind='deepseek',model_metadata={'context_length':1048576})
            meter=TaskMetrics('synthetic-output',model='deepseek-flash')
            result=agent_run(GOAL,ep,SimpleNamespace(chat_only=True,document_job=job,stream_sink=chunks.append),lambda *_:None,
                provider={'kind':'deepseek','max_output_tokens':4096,'rate_limit_retries':0},task_metrics=meter)
            self.assertEqual(receipts(result),set(range(100)))
            self.assertEqual(job.metrics()['covered_chars'],job.metrics()['selected_chars'])
            self.assertEqual(meter.api_calls,len(requests))
            self.assertEqual(meter.budget.observed_total_tokens,19912+150*(len(requests)-1))
            self.assertNotIn('UNVERIFIED_PARTIAL',''.join(chunks)+result)
