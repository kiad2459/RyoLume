import unittest
from persistent_mode import persistent_limits
class PersistentTests(unittest.TestCase):
    def test_explicit_long_task_budget_only(self):
        p={"max_model_requests":30,"max_total_tokens":120000,"max_seconds":900,"max_tool_calls":24}
        self.assertEqual(persistent_limits(p,"tools","deepseek"),p)
        self.assertIsNone(persistent_limits(p,"chat","deepseek"))
        self.assertIsNone(persistent_limits(p,"document","deepseek"))
        self.assertIsNone(persistent_limits(None,"tools","deepseek"))
        with self.assertRaises(ValueError):persistent_limits(p,"tools","chatgpt_plan")
        for bad in ({**p,"max_model_requests":101},{**p,"max_tool_calls":True},{**p,"max_seconds":0},{**p,"max_total_tokens":float("inf")},{**p,"unexpected":1}):
            with self.assertRaises(ValueError):persistent_limits(bad,"tools","deepseek")
