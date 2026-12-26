from pathlib import Path
import unittest

class NativeCaptureLifecycleSourceTests(unittest.TestCase):
    def test_pause_retires_pool_and_resume_recreates(self):
        source = (Path(__file__).parent / "native/glass/Program.cs").read_text(encoding="utf-8-sig")
        self.assertIn('if(!wanted&&pool!=null){captureStep="dispose session and pool";DisposeCapture();', source)
        self.assertIn("if(pool==null)CreatePool();", source)
        self.assertIn("captureGeneration.Invalidate()", source)
        self.assertIn("captureGeneration.IsCurrent(generation)", source)
        self.assertIn("VerifyRetainedCapture", source)
