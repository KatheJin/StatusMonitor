"""One clean child with a disposable home, virtual operator, offline clock and no socket access."""
import os
from pathlib import Path
import subprocess
import sys


def test_isolated_pilot_review():
    keys = ("SystemRoot", "TEMP", "TMP", "WINDIR", "PATH", "SYSTEMDRIVE")
    subprocess.run([sys.executable, "-I", "-B", "-S", str(Path(__file__).resolve())],
                   env={k: os.environ[k] for k in keys if k in os.environ}, check=True, timeout=90)


if __name__ == "__main__":
    import datetime
    import json
    import tempfile
    import unittest
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from types import SimpleNamespace
    from unittest.mock import Mock, patch

    def offline(event, args):
        if event.startswith(("socket.", "subprocess.", "os.system")):
            raise AssertionError("external I/O")

    sys.addaudithook(offline)
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from demo.model_eval import cost, fixtures, host, pilot, sdk
    from demo.model_eval.evaluate import Attempt
    from demo.model_eval.scripts import Account, Locate

    OLD = "e31d940cd0cfdbb0c185d3070c16f480172e26ed006ae064add582a0b9e94ba3"
    ORDER = ("complete-count", "gap-compound", "negative-compound", "minute-compound")
    DATE = datetime.datetime(2026, 12, 29, tzinfo=datetime.timezone.utc)
    STAMP = int(DATE.timestamp())
    PAYLOAD = dict(model=cost.MODEL, max_output_tokens=cost.MAX_OUTPUT, service_tier="default", input=[], tools=[])
    RESPONSE = dict(model=cost.MODEL, service_tier="default",
                    usage=dict(input_tokens=900, output_tokens=100, total_tokens=1000))

    class Clock:
        ms = 0

        def now(self):
            return self.ms

        def wait(self, delay, cancelled):
            self.ms += delay

    class Review(unittest.TestCase):
        def setUp(self):
            self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
            self.enterContext(patch.object(Path, "home", return_value=self.home))
            self.env = {pilot.SOURCE: "fixture"}
            self.system = SimpleNamespace(stdin=Mock(), platform="win32", version_info=(3, 12))
            self.system.stdin.isatty.return_value = True
            self.enterContext(patch.object(pilot, "sys", self.system))
            self.enterContext(patch.object(pilot, "os", SimpleNamespace(environ=self.env)))
            self.now = self.enterContext(patch.object(pilot, "time", return_value=STAMP))
            self.date = self.enterContext(patch.object(pilot, "datetime"))
            self.date.now.return_value = DATE
            self.check = self.enterContext(patch.object(sdk, "check_runtime"))
            self.attempt = self.enterContext(patch.object(pilot, "_attempt", side_effect=AssertionError))
            self.digest = pilot.fingerprint()
            self.args = dict(current=lambda: True, cancelled=lambda: False,
                             confirm=lambda plan, token: plan == pilot.plan() and token == self.digest)

        def batch(self, **changes):
            approval = pilot.Approval("Authorize one paid H5 batch " + self.digest, STAMP)
            return pilot.run_batch(approval, **{**self.args, **changes})

        def journal(self):
            path, = self.home.iterdir()
            return [json.loads(line) for line in path.read_bytes().splitlines()]

        def test_rejected_before_credential(self):
            class Forbidden(dict):
                def get(self, name):
                    raise AssertionError("credential access")

            env = pilot.os.environ = Forbidden()
            original = self.digest
            self.digest = OLD
            self.assertRaisesRegex(cost.Closed, "not_authorized", self.batch)
            self.digest = original
            for t in (STAMP-1, STAMP+900):
                self.now.return_value = t
                self.assertRaisesRegex(cost.Closed, "not_authorized", self.batch)
            self.now.return_value = STAMP
            self.date.now.return_value = DATE + datetime.timedelta(days=7)
            self.assertRaisesRegex(cost.Closed, "recheck_price", self.batch)
            self.date.now.return_value = DATE
            env["CI"] = "1"
            self.assertRaisesRegex(cost.Closed, "environment", self.batch)
            env.clear()
            self.system.stdin.isatty.return_value = False
            self.assertRaisesRegex(cost.Closed, "environment", self.batch)
            self.system.stdin.isatty.return_value = True
            self.assertRaisesRegex(cost.Closed, "revoked", self.batch, current=lambda: False)
            self.assertRaisesRegex(cost.Closed, "revoked", self.batch, cancelled=lambda: True)
            self.assertRaisesRegex(cost.Closed, "not_confirmed", self.batch, confirm=None)
            self.assertRaisesRegex(cost.Closed, "not_confirmed", self.batch, confirm=lambda *_: False)
            self.check.assert_not_called()
            self.check.side_effect = cost.Closed("version")
            self.assertRaisesRegex(cost.Closed, "version", self.batch)
            self.check.side_effect = lambda _: setattr(self.now, "return_value", STAMP+900)
            self.assertRaisesRegex(cost.Closed, "revoked", self.batch)
            self.assertFalse(list(self.home.iterdir()))
            self.attempt.assert_not_called()

        def test_missing_twice_no_marker(self):
            self.env.clear()
            for _ in range(2):
                self.assertRaisesRegex(cost.Closed, "credential_unavailable", self.batch)
                self.assertFalse(list(self.home.iterdir()))
            for value in (" ", "bad\r\n", "x"*4097):
                self.env[pilot.SOURCE] = value
                self.assertRaisesRegex(cost.Closed, "credential_unavailable", self.batch)
            self.assertFalse(list(self.home.iterdir()))
            self.attempt.assert_not_called()

        def test_concurrent_and_sequential(self):
            barrier = Barrier(2, timeout=10)
            # Both pass the advisory existence check. Only exclusive creation can decide.
            self.check.side_effect = lambda _: barrier.wait()

            def interrupt(name, token, secret, ledger, *args):
                ledger.reserve(PAYLOAD)
                self.assertEqual(self.journal()[0]["reserve"], cost.UPPER)
                raise KeyboardInterrupt

            def start():
                try:
                    self.batch()
                except FileExistsError:
                    return "denied"
                except KeyboardInterrupt:
                    return "interrupted"

            self.attempt.side_effect = interrupt
            with ThreadPoolExecutor(2) as pool:
                self.assertEqual(sorted(pool.map(lambda _: start(), range(2))), ["denied", "interrupted"])
            self.assertRaises(FileExistsError, self.batch)
            self.attempt.assert_called_once()
            self.assertEqual([e["status"] for e in self.journal()], ["pending"])

        def test_real_journal_limits(self):
            self.assertEqual(cost.UPPER, 309_216_000)
            self.assertEqual(pilot.plan()["prices"]["caps"], dict(
                request=310_000_000, question=400_000_000, batch=600_000_000, per_question=6, total=24))
            with (self.home / "counts").open("xb") as file:
                ledger = cost.Ledger(journal=file)
                for _ in ORDER:
                    ledger.start_question()
                    for _ in range(6):
                        ledger.reserve(PAYLOAD)
                        ledger.settle(RESPONSE)
                    self.assertRaisesRegex(cost.Closed, "budget", ledger.reserve, PAYLOAD)
                ledger.start_question()
                self.assertRaisesRegex(cost.Closed, "budget", ledger.reserve, PAYLOAD)
                self.assertEqual(ledger.spent, 24*1_125_000)
            self.assertEqual([e["request"] for e in self.journal()], [i for i in range(1, 25) for _ in range(2)])
            self.assertRaisesRegex(cost.Closed, "invalid_cap", cost.Ledger, cost.Caps(total=25))
            ledger = cost.Ledger()
            for _ in range(2):
                ledger.start_question()
                ledger.reserve(PAYLOAD)
                ledger.settle(dict(RESPONSE, usage=dict(input_tokens=200000, output_tokens=0, total_tokens=200000)))
                self.assertRaisesRegex(cost.Closed, "budget", ledger.reserve, PAYLOAD)
            ledger.start_question()
            self.assertRaisesRegex(cost.Closed, "budget", ledger.reserve, PAYLOAD)

        def test_paths_and_early_finish(self):
            self.assertEqual(pilot.PILOT, ORDER)
            self.assertEqual(pilot.plan()["questions"][1], pilot.plan()["questions"][2])
            for strategy, opportunities in ((Account, [0, 1, 1, 0]), (Locate, [0, 2, 1, 0])):
                rows = [host.run(name, strategy()) for name in ORDER]
                self.assertEqual([len(r["steps"]) for r in rows], [2, 5, 4, 2])
                self.assertEqual([r["choice_opportunities"] for r in rows], opportunities)
                for row in rows:
                    self.assertEqual([s["can_finish"] for s in row["steps"]], [False]*len(row["executed"])+[True])
                    self.assertEqual(row["steps"][-1]["refs"], row["verified_refs"])
                self.assertEqual(rows[1]["steps"][1]["investigations"], ["events", "coverage"])
                self.assertNotIn("window", rows[2]["executed"])
                self.assertEqual(rows[3]["state"], "insufficient")
            failed = host.run(ORDER[1], Attempt("premature"))["steps"][-1]
            self.assertIn("finish", failed["offered"])
            self.assertFalse(failed["can_finish"])
            self.assertEqual((failed["proposal"], failed["executed"], failed["refusal"]),
                             ("finish", None, "missing_detail"))

        def simulate(self, mode):
            clock = Clock()
            stopped = False
            delay = {"total": 2850, "single": 3001}.get(mode, 20)

            def start(provider, boot, guard, approval):
                self.assertEqual(boot, {"mode": "ok"})
                clock.ms += 1050
                guard()

            def receive(provider, guard):
                nonlocal stopped
                payload = json.loads(provider.outbox.get_nowait())
                guard()
                provider.posts += 1
                second = len(provider.ledger.entries) > 2
                clock.ms += delay if second else 20
                stopped = second and mode == "cancelled"
                guard()
                reply = dict(RESPONSE, status="completed", output=[fixtures.call(payload, "ok", provider.posts)])
                if second and mode == "usage_unknown":
                    reply.pop("usage")
                return dict(response=reply)

            def attempt(name, token, secret, ledger, valid, cancelled, approval):
                return sdk.injected(name, ledger=ledger, current=valid, cancelled=cancelled)

            self.attempt.side_effect = attempt
            with patch.object(host, "WallClock", return_value=clock), \
                    patch.object(sdk, "monotonic", lambda: clock.ms / 1000), \
                    patch.object(sdk._Provider, "open", start), patch.object(sdk._Provider, "receive", receive):
                return self.batch(cancelled=lambda: stopped)

        def test_four_injected_not_live(self):
            result = self.simulate("ok")
            self.assertEqual(result["requests"], 13)
            self.assertEqual(result["reservations"], 13)
            self.assertEqual(result["not_attempted"], [])
            self.assertEqual(result["metrics"]["success"], [4, 4])
            for row in result["records"]:
                self.assertFalse(row["protocol_verified"])
                self.assertEqual(row["verified_choices"], [0, 0])
            self.assertIsNone(result["bill"])
            self.assertRaises(FileExistsError, self.batch)

        def failure(self, mode, reason, waits):
            result = self.simulate(mode)
            self.assertEqual(result["attempted"], 2)
            self.assertEqual(result["not_attempted"], list(ORDER[2:]))
            self.assertEqual(result["stopped"], reason)
            self.assertEqual(result["metrics"]["success"], [1, 2])
            row = result["records"][-1]
            self.assertEqual(row["steps"][-1]["refusal"], reason)
            self.assertIsNone(row["answer"])
            self.assertEqual(row["timing_ms"]["startup"], 1050)
            self.assertEqual(row["timing_ms"]["response_wait"], sum(waits))
            self.assertEqual([s["wait_ms"] for s in row["steps"]], waits)
            self.assertEqual(row["posts"], len(waits))
            self.assertEqual(result["reservations"], 2+len(waits))
            self.assertEqual(result["pending"], cost.UPPER)
            self.assertEqual(self.journal()[-1]["status"], "pending")
            self.assertRaises(FileExistsError, self.batch)

        def test_slow_fifth_turn(self):
            self.failure("total", "total_timeout", [2850]*5)

        def test_single_timeout(self):
            self.failure("single", "step_timeout", [3001])

        def test_cancel(self):
            self.failure("cancelled", "cancelled", [20])

        def test_usage_unknown(self):
            self.failure("usage_unknown", "usage_unknown", [20])

    unittest.main(verbosity=2)
