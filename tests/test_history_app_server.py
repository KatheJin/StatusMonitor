"""No Codex executable, user profile or operating system integration required."""
import io
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from scripts.history_app_server import Client, Inbox, isolated


class ClientEnvironment(unittest.TestCase):
    def test_windows_profile_is_explicit_and_client_homes_stay_isolated(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {"SystemRoot": "system",
                                                                 "OPENAI_API_KEY": "fixture"}):
            root = Path(tmp)
            profile = root / "runner"
            plain, _ = isolated(root / "plain")
            self.assertEqual(plain["USERPROFILE"], plain["HOME"])
            env, cwd = isolated(root / "hosted", windows_profile=profile)
            self.assertEqual(env["USERPROFILE"], str(profile))
            self.assertNotIn("OPENAI_API_KEY", env)
            for folder in (cwd, Path(env["HOME"]), Path(env["CODEX_HOME"])):
                self.assertTrue(folder.is_relative_to(root / "hosted"))
                self.assertEqual(list(folder.iterdir()), [])


class ResponseOrder(unittest.TestCase):
    def test_early_notice_and_reordered_replies(self):
        box = Inbox()
        box.read(io.BytesIO(
            b'{"method":"thread/closed","params":{"threadId":"other"}}\n'
            b'{"id":8,"result":{}}\n'
            b'{"method":"thread/closed","params":{"threadId":"ours"}}\n'
            b'{"id":7,"result":{"status":"unsubscribed"}}\n'))
        self.assertEqual(box.get(box.replies, 7, 0)[0]["result"]["status"], "unsubscribed")
        self.assertLessEqual(box.get(box.closed, "ours", 0), box.get(box.replies, 7, 0)[1])
        self.assertIn(8, box.replies)
        self.assertEqual(box.notices["thread/closed"], 2)

    def test_wrong_thread_and_eof_are_not_closure(self):
        box = Inbox()
        box.accept(dict(method="thread/closed", params=dict(threadId="other")), 1)
        with self.assertRaises(TimeoutError):
            box.get(box.closed, "ours", 0)
        box.finish(2)
        with self.assertRaises(EOFError):
            box.get(box.closed, "ours", 0)
        self.assertNotIn("ours", box.closed)

    def test_drop_before_reply_and_unsolicited_request(self):
        box = Inbox()
        box.finish(1)
        with self.assertRaises(EOFError):
            box.get(box.replies, 1, 0)
        box = Inbox()
        box.accept(dict(method="unexpected", id=5), 1)
        with self.assertRaises(RuntimeError):
            box.get(box.replies, 5, 0)

    def test_unsubscribe_timeout_and_late_closure(self):
        client = Client.__new__(Client)
        client.times, client.tid, client.inbox = {}, "ours", Inbox()
        client.send = Mock(side_effect=TimeoutError)
        with self.assertRaises(TimeoutError):
            client.unsubscribe()
        self.assertIn("unsubscribe_sent", client.times)
        self.assertFalse(client.inbox.closed)
        client.inbox.accept(dict(method="thread/closed", params=dict(threadId="ours")), 22)
        self.assertEqual(client.wait_closed(0), 22)

    def test_malformed_output_is_terminal(self):
        box = Inbox()
        box.read(io.BytesIO(b'not-json\n'))
        with self.assertRaisesRegex(RuntimeError, "invalid_output"):
            box.get(box.replies, 1, 0)
