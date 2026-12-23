import unittest,tempfile
from pathlib import Path
from extension_store import Extensions,skill_parse,plugin_parse,EXAMPLE_SKILL,EXAMPLE_PLUGIN,apply_operation
class ExtensionTests(unittest.TestCase):
 def test_skill_requires_frontmatter_and_enable(self):
  self.assertEqual(skill_parse(EXAMPLE_SKILL)["name"],"project-review")
  with self.assertRaises(ValueError):skill_parse("not a skill")
  with tempfile.TemporaryDirectory() as d:
   x=Extensions(Path(d)/"ext.json");r=x.manage("example_skill",{})["rows"][0]
   self.assertIsNone(x.selected(r["id"],[])[0])
   x.manage("enable",{"id":r["id"],"enabled":True});self.assertEqual(x.selected(r["id"],[])[0]["name"],"project-review")
   x.manage("remove",{"id":r["id"]});self.assertIsNone(x.selected(r["id"],[])[0])
 def test_plugin_is_pure(self):
  self.assertEqual(apply_operation("word_count","one two"),"2")
  with self.assertRaises(ValueError):plugin_parse(dict(EXAMPLE_PLUGIN,operation="run_command"))
  with tempfile.TemporaryDirectory() as d:
   x=Extensions(Path(d)/"ext.json");r=x.manage("example_plugin",{})["rows"][0]
   self.assertEqual(x.selected("",[r["id"]])[1],[])
   x.manage("enable",{"id":r["id"],"enabled":True});self.assertEqual(len(x.selected("",[r["id"]])[1]),1)

 def test_shipped_examples_import_enable_invoke_disable(self):
  from tool_plugins import ToolRegistry
  from core import Tools
  from hashlib import sha256
  from pathlib import Path
  base=Path(__file__).resolve().parent/"examples"
  cases={"json-format":('{"a":1}', '{\n  "a": 1\n}'),
         "text-sha256":("abc",sha256(b"abc").hexdigest()),"base-convert":("16:FF->10","255")}
  with tempfile.TemporaryDirectory() as d:
   store=Extensions(Path(d)/"ext.json")
   for name,(value,expected) in cases.items():
    row=store.manage("add_plugin",{"text":(base/"plugins"/(name+".json")).read_text("utf8")})["rows"][-1]
    self.assertEqual(store.selected("",[row["id"]])[1],[])
    store.manage("enable",{"id":row["id"],"enabled":True})
    plugin=store.selected("",[row["id"]])[1][0]
    registry=ToolRegistry(Tools(Path(d),lambda *a:False,lambda *a:None),lambda *a:None,lambda:False)
    plugin.register(registry)
    self.assertEqual(registry.plugins[row["tool"]].invoke({"text":value}),expected)
    store.manage("enable",{"id":row["id"],"enabled":False})
    self.assertEqual(store.selected("",[row["id"]])[1],[])
    store.manage("remove",{"id":row["id"]})
   row=store.manage("add_skill",{"text":(base/"skills/evidence-review/SKILL.md").read_text("utf8")})["rows"][0]
   self.assertFalse(row["enabled"])
   store.manage("enable",{"id":row["id"],"enabled":True})
   self.assertEqual(store.selected(row["id"],[])[0]["name"],"evidence-review")
  for value in ('{"a":1,"a":2}','{"n":NaN}','[1,]'):
   with self.assertRaises(ValueError):apply_operation("json_format",value)
  with self.assertRaises(ValueError):apply_operation("base_convert","2:12->10")

 def test_registered_plugin_executes(self):
  from tool_plugins import ToolRegistry
  from extension_store import DeclarativePlugin
  from core import Tools
  with tempfile.TemporaryDirectory() as d:
   registry=ToolRegistry(Tools(Path(d),lambda *a:False,lambda *a:None),lambda *a:None,lambda:False)
   DeclarativePlugin(EXAMPLE_PLUGIN).register(registry)
   self.assertEqual(registry.plugins["plume_word_count"].invoke({"text":"hello plume"}),"2")
