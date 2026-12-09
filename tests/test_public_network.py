"""Public historical measurements and offline synthetic edge cases. No remote transport."""
import asyncio
import copy
import json
from decimal import Decimal

import pytest

from demo.public_network import acquire, benchmark as bench, ooni
from reporting.grounded import encoded


@pytest.fixture(scope="module")
def corpus():
    return bench.frozen()[0]


def case(rows):
    return {"id":"edge", "source":ooni.SOURCE, "observations":rows}


def test_frozen_download_totals_and_denominators(corpus):
    q = bench.stats(corpus)
    assert (q["measurements"], q["report_groups"], q["raw_bytes"], q["page_bytes"]) == (20, 8, 1078059, 16048)
    assert q["measurements_without_probe_stage"] == {"dns":0, "tcp":0, "tls":6, "http":0}
    assert q["attempts"]["probe/http/completed"] == 17 and q["attempts"]["probe/http/failed"] == 10
    assert q["attempts"]["helper/tls/failed"] == 1
    assert all(c["ground_truth"] is None and c["injected_condition"] is None for c in corpus["cases"])


def test_reference_review_of_source_stage_signatures(corpus):
    # Reviewed directly against raw stage arrays before running advice; no censorship label as oracle.
    tcp, tls, deadline, http = "tcp_issue","tls_issue","timeout_issue","http_issue"
    expected = [[tcp],[],[tcp],[],[],[deadline,tls],[tcp],[tcp],[tcp],[tcp],
                [tcp,deadline,tls],[deadline,tls],[deadline,tls],[tcp,tls],[deadline,tls],[http],[],[],[],[]]
    for c, wanted in zip(corpus["cases"], expected, strict=True):
        a = bench.assessment(c)
        assert {f["rule"] for f in a["findings"]} == set(wanted)
        assert a["root_cause"] == "unknown" and a["baselines"] == []


def test_sentinel_status_missing_method_and_redaction():
    keys = dict(requests=[dict(failure="connection_refused", request={"method":"GET","url":"PRIVATE"},
                               response={"code":0, "body":"PRIVATE"}),
                          dict(failure=None, request={}, response={"code":403})],
                control={"http_request":{"status_code":-1,"failure":"PRIVATE"}})
    rows = ooni.observations(keys)
    assert [(r["status"],r["method"],r["error"]) for r in rows] == [
        (None,"GET","connection_refused"),(403,None,None),(None,None,"other")]
    b = bench.prepare(case(rows),False)["bundle"]
    assert list(b["findings"].values())[0]["rule"] == "http_issue"
    assert "PRIVATE" not in encoded(b).decode() and "HEAD" not in encoded(b).decode()


def test_empty_arrays_partial_and_conflicting_evidence():
    assert ooni.observations({"tls_handshakes":None}) == []
    keys = dict(tcp_connect=[{"status":{"success":True,"failure":"connection_reset"}},
                             {"status":{"success":False}}], tls_handshakes=[{}],
                queries=[{"failure":None,"answers":[]}],
                control_failure="unknown_failure",control={"http_request":{"failure":None,"status_code":200}})
    rows=ooni.observations(keys)
    assert {r["state"] for r in rows} == {"unknown","conflicting"}
    assert all(r["observer"] == "probe" for r in rows)
    assert not bench.assessment(case(rows))["findings"]


def test_dns_failure_is_observed_only_with_probe_failure():
    rows=ooni.observations({"queries":[{"failure":"dns_nxdomain_error","query_type":"A"}],
                            "control":{"dns":{"failure":None,"addrs":["private"]}}})
    b=bench.prepare(case(rows),False)["bundle"]
    h=b["findings"]["H1"]
    assert h["rule"] == "dns_issue"
    assert b["facts"][h["supporting"][0]]["source"] == "ooni_probe"
    assert b["facts"][h["contrary"][0]]["source"] == "ooni_helper"


def test_dns_set_relation_respects_name_family_and_missing_helper():
    raw = {"input":"https://service.invalid/", "test_keys":{
        "queries":[{"hostname":name, "query_type":"A", "failure":None,
                    "answers":[{"answer_type":"A","ipv4":addr}]} for name,addr in
                   (("SERVICE.INVALID.","192.0.2.1"), ("redirect.invalid","192.0.2.2"))],
        "control":{"dns":{"failure":None,"addrs":["192.0.2.2","2001:db8::1"]}}}}
    assert ooni.dns_comparison(raw) == {"A":"disjoint", "AAAA":"unknown"}
    raw["test_keys"]["control_failure"] = "generic_timeout_error"
    assert ooni.dns_comparison(raw) == {"A":"unknown", "AAAA":"unknown"}


def test_different_answers_and_whole_test_runtime_are_not_issue_labels(corpus):
    c = copy.deepcopy(corpus["cases"][1])
    c.update(test_runtime_seconds=9999, dns_address_sets={"A":"disjoint", "AAAA":"unknown"})
    p = bench.prepare(c, False)["bundle"]
    assert p["dns_address_sets"]["A"] == "disjoint" and not p["findings"]
    assert "9999" not in encoded(p).decode()


def test_ooni_inference_never_enters_request(corpus):
    c = copy.deepcopy(corpus["cases"][6])
    assert c["dataset_inference"]["blocking"] == "dns"
    before=bench.request(c,"D")
    for k in ("start_utc","group","raw","dataset_inference","ground_truth","injected_condition"):
        c[k]="SECRET-CANARY"
    after=bench.request(c,"D")
    assert before["body"] == after["body"]
    assert "SECRET-CANARY" not in encoded(after).decode()
    b=json.loads(after["body"]["input"])
    assert b["observation"]=="archived_public_measurement" and b["evidence_origin"]=="public_measurement"
    assert {r["rule"] for r in b["findings"].values()}=={"tcp_issue"}
    assert all(f["source"] in {"ooni_probe","ooni_helper"} for f in b["facts"].values())


def test_redirects_and_different_observers_do_not_share_a_baseline(corpus):
    c=corpus["cases"][2]
    rows=[r for r in c["observations"] if r["stage"]=="http" and r["observer"]=="probe"]
    assert {r["status"]:r["count"] for r in rows} == {301:2,302:3,200:1}
    a=bench.assessment(c)
    assert a["baselines"] == []
    h=a["findings"][0]
    assert h["rule"]=="tcp_issue"
    limits=[a["evidence"][k] for k in h["contrary"]]
    assert {r["source"] for r in limits} == {"ooni_probe","ooni_helper"}


@pytest.mark.parametrize("field,value",[("stage","private_name"),("method","private_url"),("error","raw exception"),
                                       ("observer","windows"),("status",True),("count",-1),("added","raw")])
def test_model_preview_rejects_unreviewed_fields(corpus,field,value):
    c=copy.deepcopy(corpus["cases"][0])
    c["observations"][0][field]=value
    with pytest.raises(ValueError, match="observation"):
        bench.request(c,"C")


def test_change_to_freeze_and_requests_detected(corpus):
    fixed=json.loads((bench.DATA/"protocol.json").read_bytes())
    assert bench.freeze(corpus)==fixed
    assert fixed["authorized_calls"]==0
    assert sum(Decimal(s["estimated_cap_usd"]) for s in fixed["slots"].values()) <= Decimal(fixed["proposed_budget_usd"])
    for key in bench.PILOT:
        assert fixed["slots"][key+"/C"]["body_sha256"] != fixed["slots"][key+"/D"]["body_sha256"]
    altered=copy.deepcopy(corpus)
    altered["cases"][0]["raw"]["bytes"]+=1
    assert bench.freeze(altered)["corpus_sha256"]!=fixed["corpus_sha256"]


def test_four_arms_offline_and_no_extra_checks(corpus):
    rows=asyncio.run(bench.evaluate_all(corpus["cases"]))
    summary=bench.summarize(rows)
    assert summary["measurements_with_rule"]==13
    assert summary["measurements_with_added_local_knowledge_check"]==12
    assert summary["root_cause_accuracy"] is None
    for arm in ("C","D"):
        assert summary["mock"][arm]["dispositions"]=={"validated":13,"abstained":7}
        assert summary["mock"][arm]["beyond_local_library"]==0
        for row in rows:
            decision=row["arms"][arm]
            assert decision["external_requests"]==0
            if decision["status"]=="validated":
                assert decision["raw_mock"] is not None and not decision["rejected"]
                assert all(v["certainty"]=="possible" for v in decision["accepted"])
            else:
                assert decision["raw_mock"] is None


def test_capture_refuses_repository_and_overwrite(tmp_path):
    with pytest.raises(ValueError,match="outside"):
        acquire.capture(acquire.ROOT/"private-test")
    with pytest.raises(FileExistsError):
        acquire.capture(tmp_path)
    assert acquire.NoRedirect().redirect_request(None, None, 302, None, {}, "https://example.invalid") is None


def test_unknown_format_and_mismatched_identity_rejected():
    with pytest.raises(ValueError,match="identity or version"):
        ooni.adapt({"test_name":"web_connectivity","data_format_version":"unknown"}, {}, "M","G")
    with pytest.raises(ValueError,match="identity or version"):
        ooni.adapt(dict(test_name="web_connectivity",data_format_version="0.2.0",test_version="0.4.3",
                        report_id="r",input="local"),dict(test_name="web_connectivity",report_id="r",input="other"),"M","G")
