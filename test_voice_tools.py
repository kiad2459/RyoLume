import json,unittest
from unittest.mock import Mock,patch
from voice_tools import VoiceSession
class VoiceTests(unittest.TestCase):
    @patch("voice_tools.sys.platform","win32")
    def test_only_local_opt_in_and_cancel(self):
        proc=Mock();proc.poll.return_value=None;spawn=Mock(return_value=proc)
        s=VoiceSession(spawn);self.assertEqual(s.poll()["state"],"idle")
        spawn.assert_not_called();self.assertEqual(s.start("zh-CN")["state"],"recording")
        self.assertEqual(spawn.call_args.kwargs["env"]["RYO_VOICE_CULTURE"],"zh-CN")
        self.assertEqual(s.poll()["state"],"recording");s.cancel();proc.terminate.assert_called_once()
        self.assertEqual(s.poll()["state"],"idle")
    @patch("voice_tools.sys.platform","win32")
    def test_transcription_is_literal_text(self):
        proc=Mock();proc.poll.return_value=0;proc.communicate.return_value=(json.dumps({"text":"测试"}).encode(),b"")
        s=VoiceSession(Mock(return_value=proc));s.start("en")
        self.assertEqual(s.poll(),{"state":"done","text":"测试"})
