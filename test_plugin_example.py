import tempfile, unittest
from pathlib import Path
from langchain_core.messages import AIMessage
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from agent_engine import execute_graph
from core import Tools
from example_plugins.word_count import WordCountPlugin

class Scripted(FakeMessagesListChatModel):
    def bind_tools(self,tools,**kwargs):return self
def call(name,**args):
    return AIMessage(content="",tool_calls=[{"name":name,"args":args,"id":"plugin_call"}])
class PluginExampleTests(unittest.TestCase):
    def test_word_count_plugin_is_explicit_and_uses_workspace_reader(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/"note.txt").write_text("one two three\n",encoding="utf-8",newline="\n")
            logs=[];model=Scripted(responses=[call("count_words",path="note.txt"),AIMessage(content="Counted by plugin.")])
            tools=Tools(root,lambda *a:True,logs.append)
            result=execute_graph("count words",model,tools,logs.append,lambda:False,extra_plugins=[WordCountPlugin()])
            self.assertEqual(result,"Counted by plugin.")
            self.assertIn("3 words in note.txt",logs)
            self.assertTrue(any("count_words" in x for x in logs))
    def test_plugin_does_not_bypass_sensitive_file_rule(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/".env").write_text("SECRET=1",encoding="utf-8")
            logs=[];model=Scripted(responses=[call("count_words",path=".env"),AIMessage(content="Refused by boundary.")])
            tools=Tools(root,lambda *a:True,logs.append)
            result=execute_graph("try secret",model,tools,logs.append,lambda:False,extra_plugins=[WordCountPlugin()])
            self.assertEqual(result,"Refused by boundary.")
            self.assertIn("操作失败", "\n".join(logs));self.assertNotIn("SECRET=1","\n".join(logs))
if __name__=="__main__":unittest.main(verbosity=2)
