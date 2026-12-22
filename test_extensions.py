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

 def test_registered_plugin_executes(self):
  from tool_plugins import ToolRegistry
  from extension_store import DeclarativePlugin
  from core import Tools
  with tempfile.TemporaryDirectory() as d:
   registry=ToolRegistry(Tools(Path(d),lambda *a:False,lambda *a:None),lambda *a:None,lambda:False)
   DeclarativePlugin(EXAMPLE_PLUGIN).register(registry)
   self.assertEqual(registry.plugins["plume_word_count"].invoke({"text":"hello plume"}),"2")
