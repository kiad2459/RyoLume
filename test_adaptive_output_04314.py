"""No inherited 4096 output cap when the provider advertises a real limit."""
import unittest
from config_store import normalize_provider
from model_capabilities import capabilities_for,effective_controls
from benchmarks.docx_budget import respond,receipts
import test_docx_budget_04313 as base

META={'context_length':1048576,'max_output_tokens':393216}

class AdaptiveOutput(unittest.TestCase):
    fixture=base.DocumentFlow.fixture
    run_doc=base.DocumentFlow.run_doc
    def provider(self,**overrides):
        return normalize_provider(dict(id='test',kind='deepseek',base_url='https://api.deepseek.com/v1',selected_model='deepseek-flash',models=['deepseek-flash'],model_metadata={'deepseek-flash':META},max_output_tokens=4096,**overrides))
    def test_legacy_default_uses_advertised_cap(self):
        p=self.provider();caps=capabilities_for('deepseek','deepseek-flash',META,p['base_url'])
        self.assertEqual(p['max_output_policy'],'adaptive')
        self.assertEqual(effective_controls(p,caps)['max_output_tokens'],393216)
    def test_explicit_fixed_cap_is_preserved(self):
        p=self.provider(max_output_policy='fixed');caps=capabilities_for('deepseek','deepseek-flash',META,p['base_url'])
        self.assertEqual(effective_controls(p,caps)['max_output_tokens'],4096)
    def test_document_uses_real_cap_without_forcing_more_calls(self):
        self.fixture(capacity=1048576)
        provider=self.b._config['providers'][0]
        provider['model_metadata'][provider['selected_model']].update(META)
        self.assertEqual(provider['max_output_tokens'],4096)
        _,events=self.run_doc(20000)
        self.assertEqual(events['metrics']['state'],'complete')
        self.assertEqual(receipts(events['reply']),set(range(100)))
        self.assertEqual(len(self.server.requests),1)
        sent=self.server.requests[0]['body']
        self.assertEqual(sent['max_completion_tokens'],393216)
        self.assertFalse(events['metrics']['budget']['exceeded'])
    def test_explicit_hard_budget_reduces_wire_allowance_not_task_quality(self):
        self.fixture(capacity=1048576)
        provider=self.b._config['providers'][0];provider['model_metadata'][provider['selected_model']].update(META)
        self.assertTrue(self.b.save_preferences({'budgets':{'max_total_tokens':50000}})['ok'])
        _,events=self.run_doc(20000)
        self.assertEqual(events['metrics']['state'],'complete')
        from token_estimation import estimate_request
        req=self.server.requests[0]['body']
        self.assertLessEqual(estimate_request(req)[0]+req['max_completion_tokens'],50000)
        self.assertGreater(req['max_completion_tokens'],4096)

    def test_ordinary_chat_can_use_declared_cap(self):
        from benchmarks.docx_budget import wait
        self.fixture(capacity=1048576)
        p=self.b._config['providers'][0];p['model_metadata'][p['selected_model']].update(META)
        self.assertTrue(self.b.start_task('你好',self.opts,self.cid)['ok'])
        m={e['kind']:e['value'] for e in wait(self.b)}['metrics']
        self.assertEqual(m['state'],'complete')
        self.assertEqual(len(self.server.requests),1)
        self.assertEqual(self.server.requests[0]['body']['max_completion_tokens'],393216)

    def test_legacy_nondefault_and_explicit_fixed_default_stay_fixed(self):
        cfg=dict(id='test',kind='custom',base_url='https://example.com/v1',max_output_tokens=8192)
        p=normalize_provider(cfg)
        self.assertEqual(p['max_output_policy'],'fixed')
        self.assertEqual(effective_controls(p,capabilities_for('custom','test',META,p['base_url']))['max_output_tokens'],8192)
        cfg.update(max_output_tokens=4096,max_output_policy='fixed')
        self.assertEqual(normalize_provider(cfg)['max_output_policy'],'fixed')
        self.assertEqual(normalize_provider(cfg)['max_output_tokens'],4096)

    def test_old_limit_checkpoint_can_use_larger_declared_output_once(self):
        from unittest.mock import patch
        from agent_engine import IncompleteAnswer
        from benchmarks.docx_budget import wait
        from test_desktop_v02 import chat_payload,json_http
        def handler(method,path,body,n):
            if body.get('max_completion_tokens',0)<=4096:
                return json_http(chat_payload('partial',finish='length'))
            return respond(method,path,body,n)
        self.fixture(handler,capacity=1048576)
        with patch('agent_engine.final_answer',side_effect=IncompleteAnswer('old incomplete')):
            _,events=self.run_doc(20000)
        self.assertEqual(events['metrics']['document']['stop_reason'],'incomplete')
        p=self.b._config['providers'][0];p['model_metadata'][p['selected_model']].update(META)
        info=self.b.recovery_info(self.cid,self.opts)
        self.assertTrue(info['can_resume'])
        self.assertTrue(self.b.start_task('/resume',dict(self.opts,document_continue={'ticket':info['ticket'],'root':info['root']}),self.cid)['ok'])
        result={e['kind']:e['value'] for e in wait(self.b)}
        self.assertEqual(result['metrics']['state'],'complete')
        self.assertEqual(receipts(result['reply']),set(range(100)))
        self.assertEqual([r['body']['max_completion_tokens'] for r in self.server.requests],[4096,393216])

    def test_soft_batch_time_does_not_cut_inflight_request(self):
        from task_metrics import TaskBudget
        now=[0.0];b=TaskBudget(hard=(),clock=lambda:now[0]);a=b.reserve({'messages':[{'role':'user','content':'task'}],'max_tokens':393216});b.dispatch(a)
        now[0]=301
        self.assertFalse(b.should_stop())
        b.settle(a,{'prompt_tokens':10,'completion_tokens':20,'total_tokens':30});b.verified_progress()
        self.assertFalse(b.should_stop())
        b.ensure_next_request()
        now[0]=0;h=TaskBudget(max_seconds=10,hard={'max_seconds'},clock=lambda:now[0]);a=h.reserve({'messages':[],'max_tokens':4096});h.dispatch(a);now[0]=11
        self.assertTrue(h.should_stop())
        self.assertEqual(h.exceeded_code,'time_budget')
