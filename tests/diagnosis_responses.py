"""Run with python -I -B tests/diagnosis_responses.py. SDK is an optional test dependency."""
import json
import os
from pathlib import Path
import subprocess
import sys

if __name__ == "__main__" and sys.argv[1:] != ["isolated"]:
    allowed = "SystemRoot TEMP TMP WINDIR PATH SYSTEMDRIVE".split()
    sys.exit(subprocess.call([sys.executable, "-I", "-B", __file__, "isolated"],
                             env={k:os.environ[k] for k in allowed if k in os.environ}))

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from contextlib import closing
import sqlite3
from tempfile import TemporaryDirectory
from unittest import TestCase, main

import httpx
import openai
from demo.offline.archive import add, create, key
from demo.offline.client_fixture import A, minute
from desktop.diagnosis import analyze
from reporting.agent.responses_fixture import MockResponses
from reporting.agent.types import DecisionError


def action(name="summary", ident="c_1", args="{}"):
    return dict(type="function_call", call_id=ident, name=name, status="completed", arguments=args)


def outputs(body):
    return [i for i in body["input"] if i.get("type")=="function_call_output"]


def finish(body):
    refs = [json.loads(i["output"])["ref"] for i in outputs(body)]
    return action("finish", "done", json.dumps(dict(refs=refs, advice="compare_audio")))


class Responses(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/"series.db"
        create(self.path)
        with closing(sqlite3.connect(self.path)) as db,db:
            add(db,1,A,60,lambda role,t: None if role=="gateway" and t==16 else minute(role,t))
        self.data = dict(question="when",key=key(1),start=A,end=A+60)

    def trial(self, *sequence, cancelled=lambda:False):
        requests = []
        def handle(request):
            body = json.loads(request.content)
            i = len(requests)
            requests.append(body)
            item = sequence[i]
            if item == "rate":
                return httpx.Response(429, json={"error":{"message":"fixture"}})
            if item == "timeout":
                raise httpx.ReadTimeout("fixture", request=request)
            item = item(body) if callable(item) else item
            return httpx.Response(200, json=dict(id="resp_test",object="response",created_at=0,
                status="completed",model="offline-fixture",error=None,
                output=item if isinstance(item,list) else [item],
                usage=dict(input_tokens=6,output_tokens=2,total_tokens=8) if i==0 else None))
        with MockResponses(httpx.MockTransport(handle)) as provider:
            result = analyze(self.path,self.data,provider=provider,cancelled=cancelled)
        self.assertFalse(provider.items or provider.ids or provider.awaiting)
        self.assertEqual(len(sequence),len(requests))
        self.assertNotIn(key(1),str(requests))
        self.assertNotIn("PRIVATE_LABEL",str(requests))
        self.assertNotIn("fixture-only",str(requests))
        return result, requests, provider.usage

    def test_sdk_exchange(self):
        result,requests,usage = self.trial(action(), action("events","c_2"),
                action("window","c_3",'{"start":6,"end":27}'), finish)
        self.assertEqual((result["state"],result["calls"]),("success",3))
        self.assertEqual(usage,[8,None,None,None])
        self.assertEqual(result["facts"][-1]["start"],A+6)
        self.assertEqual(result["facts"][-1]["end"],A+27)
        for n,body in enumerate(requests):
            self.assertIs(body["store"],False)
            self.assertIs(body["parallel_tool_calls"],False)
            self.assertEqual(body["tool_choice"],"required")
            for spec in body["tools"]:
                self.assertIs(spec["strict"],True)
                self.assertIs(spec["parameters"]["additionalProperties"],False)
                self.assertEqual(set(spec["parameters"]["required"]),set(spec["parameters"]["properties"]))
            self.assertEqual(len(outputs(body)),n)
            for i,out in enumerate(outputs(body)):
                call=body["input"][1+2*i]
                self.assertEqual((call["type"],call["call_id"]),("function_call",out["call_id"]))
                self.assertEqual(call["call_id"],"c_"+str(i+1))
                data=json.loads(out["output"])
                self.assertEqual(data["ref"],result["facts"][i]["id"])
                self.assertEqual(set(data),{"ref","limits","joint","unknown","gateway_losses","focus"})
        print("SDK",openai.__version__,"httpx",httpx.__version__,"in-memory only")
        print("summary -> events -> window -> finish, outputs 0/1/2/3, simulated units",
              result["units"],"mock usage",usage,"billing unmeasured")

    def test_denied(self):
        for item in (action("monitorStop"), action("start_monitoring"), action("sql"), action("gateway"),
                     action(ident=""), action(ident="x"*33), action(ident="a/b"),
                     [action(),action("events","two")], [], dict(type="message",content=[]),
                     action(args='{"role":"gateway"}'), action(args='{"key":"another"}'),
                     action(args='{"x":1,"x":2}'), action(args="{"), action(args=" "*1025), action(args="[]"),
                     action("window",args='{"start":0,"end":61}'), action("window",args='{"start":true,"end":4}')):
            with self.subTest(kind=type(item).__name__):
                result,_,_=self.trial(item)
                self.assertEqual(result["facts"],[])
                self.assertIn(result["state"],("rejected","model_error"))
        for item in (action("events","c_1"),action("finish","x",'{"refs":["other"],"advice":"compare_audio"}'),
                     action("finish","x",'{"refs":[],"cause":"carrier"}'),
                     action("finish","x",'{"refs":[],"advice":"carrier_fault"}'),finish):
            result,_,_=self.trial(action(),item)
            self.assertFalse(result["facts"])
        self.data["question"]="count"
        prior,_,_=self.trial(action(),finish)
        old=prior["facts"][0]["id"]
        self.assertFalse(self.trial(action(),action("finish","x",
            json.dumps(dict(refs=[old],advice="compare_audio"))))[0]["facts"])

    def test_no_retry_or_late_publication(self):
        for error,reason in (("rate","rate_limit"),("timeout","provider_timeout")):
            result,_,_=self.trial(error)
            self.assertEqual(result["reason"],reason)
            self.assertFalse(result["facts"])
        stopped=[]
        def cancel(body):
            stopped.append(True)
            return action()
        result,_,_=self.trial(cancel,cancelled=lambda:bool(stopped))
        self.assertEqual(result["state"],"cancelled")
        self.assertFalse(result["facts"])
        with self.assertRaises(DecisionError):
            MockResponses(None)


if __name__ == "__main__":
    attempted=[]
    def guard(event,args):
        if event in ("socket.connect","socket.getaddrinfo","socket.bind"):
            attempted.append(event)
            raise AssertionError("No network allowed")
    sys.addaudithook(guard)
    suite=main(argv=[sys.argv[0]], exit=False)
    if attempted or not suite.result.wasSuccessful():
        sys.exit(1)
