import unittest,tempfile,httpx
from pathlib import Path
from core import Endpoint
from config_store import normalize_provider,default_config
from model_capabilities import capabilities_for,effective_controls
from model_provider import make_model
from history_store import ConversationStore
from permission_policy import SessionConsent
from langchain_core.messages import AIMessage,HumanMessage,ToolMessage
class NextTest(unittest.TestCase):
 def test_deepseek_effort(self):
  caps=capabilities_for('deepseek','deepseek-flash',{},'https://api.deepseek.com')
  self.assertEqual(caps['reasoning']['values'],['none','low','high','max'])
  self.assertEqual(effective_controls({'reasoning_effort':'max'},caps)['reasoning_effort'],'max')
  self.assertFalse(capabilities_for('custom','deepseek-flash',{},'https://example.com')['reasoning']['adjustable'])
  with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(500))) as c:
   ep=Endpoint('https://api.deepseek.com','deepseek-flash','dummy',True,kind='deepseek')
   m=make_model(ep,c,{'kind':'deepseek','reasoning_effort':'max'})
   ai=AIMessage(content='',additional_kwargs={'reasoning_content':'fixture'},tool_calls=[{'name':'foo','args':{},'id':'call1'}])
   payload=m._get_request_payload([HumanMessage(content='hi'),ai,ToolMessage(content='ok',tool_call_id='call1')],tools=[{'type':'function','function':{'name':'foo','description':'fixture','parameters':{'type':'object'}}}])
   self.assertEqual(payload['reasoning_effort'],'max');self.assertEqual(payload['messages'][1]['reasoning_content'],'fixture')
 def test_known_context_capacity(self):
  self.assertEqual(capabilities_for('deepseek','deepseek-flash',{},'https://api.deepseek.com')['context_length'],1000000)
  self.assertEqual(capabilities_for('deepseek','deepseek-v4-pro',{'context_length':12345},'https://api.deepseek.com')['context_length'],12345)
  self.assertIsNone(capabilities_for('custom','deepseek-flash',{},'https://example.com')['context_length'])
 def test_archive(self):
  with tempfile.TemporaryDirectory() as d:
   s=ConversationStore(d);s.ensure('abc',d);s.add_message('abc','user','test')
   s.set_archived('abc',True);self.assertEqual(s.list_summaries(d),[]);self.assertEqual(s.list_summaries(d,archived=True)[0]['id'],'abc')
   self.assertEqual(s.load('abc')['messages'][0]['value'],'test')
   s.set_archived('abc',False);self.assertEqual(len(s.list_summaries(d)),1)
 def test_persistent_remote(self):
  with tempfile.TemporaryDirectory() as d:
   f=Path(d)/'grants.json';s=SessionConsent(f);s.grant_remote('https://api.deepseek.com','workspace',True)
   s2=SessionConsent(f);self.assertTrue(s2.remote_allowed('https://api.deepseek.com','workspace',True));self.assertFalse(s2.remote_allowed('https://api.deepseek.com','other',True));s2.revoke_all();self.assertFalse(SessionConsent(f).remote_allowed('https://api.deepseek.com','workspace',True))
if __name__=='__main__':unittest.main()

