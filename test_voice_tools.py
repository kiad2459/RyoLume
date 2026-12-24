import io,json,queue,time,unittest
from unittest.mock import Mock,patch
from voice_tools import VoiceSession
class VoiceTests(unittest.TestCase):
    def await_state(self,s,state):
        end=time.monotonic()+2
        while time.monotonic()<end:
            if s.poll()["state"]==state:return s.poll()
            time.sleep(.01)
        self.fail(s.poll())
    @patch("voice_tools.sys.platform","win32")
    def test_only_local_opt_in_and_cancel(self):
        pending=queue.Queue();proc=Mock();proc.poll.return_value=None;proc.stdout.readline.side_effect=lambda:pending.get(timeout=2);spawn=Mock(return_value=proc)
        s=VoiceSession(spawn);self.assertEqual(s.poll()["state"],"idle")
        spawn.assert_not_called();self.assertEqual(s.start("zh-CN")["state"],"starting")
        self.assertEqual(spawn.call_args.kwargs["env"]["RYO_VOICE_CULTURE"],"zh-CN")
        pending.put(b'{"state":"recording","text":"","partial":"hello","level":41}\n');self.assertEqual(self.await_state(s,"recording")["level"],41)
        s.cancel();pending.put(b"");proc.terminate.assert_called_once();self.assertEqual(s.poll()["state"],"idle")
    @patch("voice_tools.sys.platform","win32")
    def test_finish_retains_literal_text_and_partial_is_not_sent(self):
        pending=queue.Queue();proc=Mock();proc.poll.return_value=None;proc.stdout.readline.side_effect=lambda:pending.get(timeout=2)
        s=VoiceSession(Mock(return_value=proc));s.start("en")
        pending.put(b'{"state":"recording","text":"one","partial":"tw","level":35}\n')
        self.assertEqual(self.await_state(s,"recording")["partial"],"tw")
        self.assertEqual(s.finish()["state"],"finishing");proc.stdin.write.assert_called_once_with(b"finish\n")
        s.finish();proc.stdin.write.assert_called_once()
        pending.put(b'{"state":"done","text":"one two"}\n');self.assertEqual(self.await_state(s,"done"),{"state":"done","text":"one two"})
        s.cancel()
    @patch("voice_tools.sys.platform","win32")
    def test_bad_protocol_becomes_error(self):
        proc=Mock();proc.poll.return_value=1;proc.stdout=io.BytesIO(b'not json\n');s=VoiceSession(Mock(return_value=proc));s.start("en")
        self.assertEqual(self.await_state(s,"error")["error"],"Local speech engine stopped before finalizing")
