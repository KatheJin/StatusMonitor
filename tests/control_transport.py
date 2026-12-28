"""Disposable Windows transport checks. No desktop, archive, sockets or sampler."""
from pathlib import Path
import sys
from threading import Event
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from desktop import control_pipe as pipe
from desktop.control_link import Endpoint


class Fixture:
    enabled = False
    pair = None

    def __init__(self):
        self.detached = Event()
        self.calls = []

    def attach(self, pid):
        self.detached.clear()
        self.pair = SimpleNamespace(label="0"*12)
        return self.pair

    def native(self, name, data):
        self.enabled = name == "controlEnable"
        return self.view()

    def current(self, p):
        return self.enabled and self.pair is p

    def view(self):
        return {"enabled": self.enabled}

    def detach(self, p):
        self.pair = None
        self.detached.set()

    def call(self, p, name, args):
        self.calls.append(name)
        return {"error": "approval_required"}


class Transport(TestCase):
    def test_bounds_and_instance(self):
        name, sid = pipe.endpoint()
        target = name + ".fixture." + uuid4().hex
        manager = Fixture()
        server = Endpoint(manager)
        with patch.object(pipe, "endpoint", return_value=(target, sid)):
            server.native("controlEnable", {})
            try:
                with self.assertRaises(OSError):
                    pipe.listener()
                with pipe.client() as (channel, peer):
                    hello = pipe.receive(channel, peer)
                    with self.assertRaises(OSError):
                        with pipe.client():
                            self.fail("Unexpected concurrent client")
                    with self.assertRaises(ConnectionError):
                        pipe.send(channel, {"args": "a"*pipe.LIMIT})
                    call = dict(name="start_monitoring", args={}, seq=1, nonce=hello["nonce"])
                    pipe.send(channel, call)
                    self.assertEqual(pipe.receive(channel, peer)["result"], {"error": "approval_required"})
                    pipe.send(channel, call)
                    self.assertTrue(manager.detached.wait(3))
                    with self.assertRaises(ConnectionError):
                        pipe.receive(channel, peer)
                with pipe.client() as (channel, peer):
                    self.assertNotEqual(pipe.receive(channel, peer)["nonce"], hello["nonce"])
                    pipe.send(channel, call)
                    self.assertTrue(manager.detached.wait(3))
                self.assertEqual(manager.calls, ["start_monitoring"])
            finally:
                server.native("controlDisable", {})
            with self.assertRaises(OSError):
                with pipe.client():
                    self.fail("Listener survived disable")
            with self.assertRaises(ValueError):
                pipe.unique([("seq", 1), ("seq", 2)])


if __name__ == "__main__":
    main()
