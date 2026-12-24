import tempfile, unittest
from pathlib import Path
from history_store import ConversationStore, empty_usage, utc_now

class HistoryStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve();self.w1=str(self.root/"one");self.w2=str(self.root/"two")
        Path(self.w1).mkdir();Path(self.w2).mkdir();self.store=ConversationStore(self.root/"conversations")
    def test_scoped_search_rename_delete(self):
        self.store.ensure("c-one",self.w1);self.store.ensure("c-two",self.w2)
        self.store.add_message("c-one","user","Build a calculator")
        self.store.add_message("c-one","agent","Finished the calculator")
        self.store.add_message("c-two","user","Unrelated workspace task")
        one=[x["id"] for x in self.store.list_summaries(self.w1)]
        two=[x["id"] for x in self.store.list_summaries(self.w2)]
        self.assertEqual(one,["c-one"]);self.assertEqual(two,["c-two"])
        self.assertEqual([x["id"] for x in self.store.list_summaries(self.w1,"CALCULATOR")],["c-one"])
        self.assertEqual(self.store.list_summaries(self.w1,"workspace task"),[])
        self.assertEqual(self.store.rename("c-one","我的新标题")["title"],"我的新标题")
        self.assertTrue(self.store.delete("c-two"));self.assertFalse(self.store.delete("c-two"))
    def test_context_usage_and_corrupt_file_skipped(self):
        self.store.ensure("c-one",self.w1)
        self.store.add_message("c-one","user","Hello")
        self.store.update_context("c-one",{"workspace":self.w1,"provider_id":"p1","base_url":"http://localhost/v1"},0)
        conv=self.store.merge_usage("c-one",{"known":True,"prompt_tokens":10,"completion_tokens":5,"total_tokens":15,"cache_read_tokens":4,"model_requests":1})
        self.assertEqual(conv["usage"]["total_tokens"],15);self.assertEqual(conv["usage"]["cache_read_tokens"],4)
        self.assertTrue(conv["usage"]["known"])
        self.assertEqual(conv["context_scope"]["provider_id"],"p1")
        (self.store.directory/"broken.json").write_text("{bad",encoding="utf-8")
        self.assertEqual([x["id"] for x in self.store.list_summaries(self.w1)],["c-one"])
    def test_invalid_id_cannot_escape(self):
        with self.assertRaises(ValueError):self.store.ensure("../escape",self.w1)
        with self.assertRaises(ValueError):self.store.load("a/b")

    def test_summary_index_does_not_reopen_every_transcript(self):
        from unittest.mock import patch
        self.store.ensure("s",self.w1)
        self.store.add_message("s","user","initial")
        self.store.ensure("other",self.w2)
        first=self.store.list_summaries(self.w1)
        first[0]["usage"]["api_calls"]=1000
        with patch.object(self.store,"load",wraps=self.store.load) as load:
            second=self.store.list_summaries(self.w1)
            self.assertEqual(second[0]["usage"]["api_calls"],0)
            load.assert_not_called()
            self.assertEqual(len(self.store.list_summaries(self.w1,"INITIAL")),1)
            load.assert_called_once_with("s")
        other=ConversationStore(self.root/"conversations")
        other.rename("s","changed")
        self.assertEqual(self.store.list_summaries(self.w1)[0]["title"],"changed")
        other.delete("s")
        self.assertEqual(self.store.list_summaries(self.w1),[])
        self.assertNotIn("s",self.store._summaries)

if __name__=="__main__":unittest.main(verbosity=2)
