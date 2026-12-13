"""No paid calls. Exercise the full text, report bindings and mock dispatch."""
import asyncio
from copy import deepcopy
import json
import re

import httpx
import pytest
from fastapi.testclient import TestClient

from dashboard.api import BASE, create_app
from dashboard.network_product import Product, ProductJournal
from dashboard.network_sender import consume
from reporting.grounded import encoded
from reporting.network_plan import build, publish
from reporting.network_report import LANGUAGES, VERSION
from reporting.provider import OutputRejection
from test_network_advice import CASES, draft
from test_network_product import History, MODEL, RUN, envelope, no_key

TEXT = {
    "en-US": "During this simulated test, the result was HTTP 504. Another request returned HTTP 200, "
             "so a complete outage is unproven. It may help to check the service or an intermediary. "
             "Compare HTTP status codes for the same service around that time. "
             "For now, internet access was not tested and the cause remains unknown.",
    "zh-CN": "本次模拟检测中，收到的响应为HTTP 504。不过，另一次请求返回了 HTTP 200，不能据此认定连接全面中断。"
             "目前，本次没有验证公网连接，根因仍无法确定。建议先核查返回响应的服务或中间节点。"
             "如果有相关记录，请对照同一服务在相近时间的 HTTP 状态码。",
    "ja-JP": "今回の模擬検査では、記録された応答はHTTP 504でした。一方で、別の要求には HTTP 200 の応答があり、"
             "全面的な切断とは断定できません。まずは応答したサービスや中継機器を確認するとよいでしょう。"
             "記録があれば、同じサービスの前後の HTTP ステータスを比較してください。"
             "今のところ、外部への接続は未確認で、原因はまだ特定できません。",
}


def answer(lang="en-US"):
    return dict(plan=["P1"], report=dict(finding="H1", supporting=["E1"], contrary=["E2"],
                knowledge=["K-HTTP@1#gateway", "K-HTTP@1#origin"], text=TEXT[lang]))


@pytest.mark.parametrize("lang", LANGUAGES)
def test_original_composed_paragraph_and_payload(lang):
    a = draft()[0]
    preview, p, options = build(RUN, a, MODEL, lang)
    body = preview["body"]
    assert preview["version"] == VERSION and preview["max_requests"] == 1
    assert body["store"] is False and body["text"]["format"]["strict"] is True
    assert preview["bytes"] == len(encoded(body)) and preview["estimated_max_usd"] > 0
    assert RUN not in str(body) and "://" not in str(body)
    assert len({build(RUN, a, MODEL, code)[0]["ticket"] for code in [*LANGUAGES, None]}) == 4
    wire = json.loads(body["input"])
    assert wire["language"] == lang and wire["summary"] == a["summary"]
    assert "K-NETLOCAL@1#history" in p["cards"] and "K-NETLOCAL@1#history" not in wire["knowledge"]
    plan = publish(encoded(answer(lang)), p, options)
    assert plan["state"] == "validated" and plan["report"]["text"] == TEXT[lang]
    assert plan["report"]["language"] == lang and plan["root_cause"] == "unknown"
    assert plan["accepted"][0]["finding"] == plan["report"]["finding"]


@pytest.mark.parametrize("key,bad", [
    ("text", TEXT["en-US"].replace("504", "503")), ("text", TEXT["en-US"].replace("200", "404")),
    ("text", TEXT["en-US"] + " The server is definitely at fault."),
    ("text", TEXT["en-US"].replace("unproven", "proven")),
    ("text", TEXT["en-US"].replace("unknown", "confirmed")),
    ("text", TEXT["en-US"].replace("HTTP status codes", "passwords")),
    ("text", TEXT["en-US"].replace("simulated ", "")), ("text", TEXT["ja-JP"]),
    ("text", TEXT["en-US"] + "\n"), ("text", None), ("finding", "H2"),
    ("knowledge", ["K-HOST@1#cpu"]), ("knowledge", ["K-NETLOCAL@1#history"]),
    ("knowledge", []), ("contrary", []), ("contrary", ["E1"]), ("supporting", ["E2"]),
    ("supporting", ["E3"]), ("supporting", ["E1", "E1"]), ("url", "untrusted"),
])
def test_rejects_unbound_or_invented_content(key, bad):
    _, p, options = build(RUN, draft()[0], MODEL, "en-US")
    data = answer()
    data["report"][key] = bad
    with pytest.raises(OutputRejection):
        publish(encoded(data), p, options)


def test_relations_verified_locally_even_after_a_structurally_valid_reply():
    _, p, options = build(RUN, draft()[0], MODEL, "en-US")
    data = answer()
    other = next(key for key, v in options.items() if v[0] == "H2")
    for wrong in [dict(plan=["P1"]), dict(plan=[], report=data["report"]),
                  dict(plan=[other], report=data["report"]), dict(plan=["P1", "P1"], report=data["report"]),
                  dict(plan=["P1"], report=None)]:
        with pytest.raises(OutputRejection):
            publish(encoded(wrong), p, options)
    assert publish(encoded(dict(plan=[], report=None)), p, options)["state"] == "abstained"
    stale = deepcopy(p)
    stale["cards"]["K-HTTP@1#origin"]["digest"] = "changed"
    with pytest.raises(OutputRejection, match="report_knowledge"):
        publish(encoded(data), stale, options)
    del p["local_refs"]["E1"]
    with pytest.raises(OutputRejection, match="report_evidence"):
        publish(encoded(data), p, options)


def test_normal_report_and_missing_evidence():
    _, p, options = build(RUN, draft("ok")[0], MODEL, "en-US")
    text = ("In this simulated test, both endpoints returned HTTP 200. "
            "For now, internet access was not tested and the cause remains unknown. "
            "To investigate the connection when symptoms occur, compare this result "
            "with a saved test on the same path during the symptom.")
    data = dict(plan=[], report=dict(finding="normal", supporting=["E1", "E2"], contrary=[], knowledge=[], text=text))
    assert publish(encoded(data), p, options)["report"]["text"] == text
    for case in ("contradiction", "no-transfer"):
        b, _, _ = build(RUN, draft(case)[0], MODEL, "en-US")
        assert b["max_requests"] == 0 and b["body"] is None
    with pytest.raises(ValueError):
        build(RUN, draft()[0], MODEL, "invalid")


def test_all_fixture_grammars_are_bounded():
    for case in CASES:
        a = draft(case["id"])[0]
        for language in LANGUAGES:
            preview, p, options = build(RUN, a, MODEL, language)
            if not preview["body"]:
                assert not options and not p["report"]["relations"]
                continue
            assert preview["bytes"] <= 16384
            schema = preview["body"]["text"]["format"]["schema"]
            for item in schema["properties"]["report"]["anyOf"][:-1]:
                pattern = item["properties"]["text"]["pattern"]
                assert not re.fullmatch(pattern, "Everything is broken.")


@pytest.mark.parametrize("corrupt", [False, True])
def test_one_approval_one_transport_and_no_unverified_text(tmp_path, corrupt):
    history = History()
    journal = ProductJournal(tmp_path / "disposable", create=True)
    calls = []

    def handler(request):
        calls.append(request.content)
        data = answer()
        if corrupt:
            data["report"]["text"] += " private-marker"
        return httpx.Response(200, json=envelope(data))

    def launch(ticket):
        asyncio.run(consume(journal, history, ticket, no_key, transport=httpx.MockTransport(handler)))

    product = Product(journal.root, lambda: True, launch)
    origin = "http://127.0.0.1:18770"
    app = create_app(object(), port=18770, network=history, network_product=product)
    with TestClient(app, base_url=origin, client=("127.0.0.1", 5555)) as client:
        headers = {"X-Dashboard-Client": "dashboard-v1"}
        params = dict(id=RUN, model=MODEL, language="en-US")
        preview = client.get(BASE + "/network-ai-preview", params=params, headers=headers).json()
        assert not calls and "K-NETLOCAL@1#history" not in preview["sources"]["included"]
        params["ticket"] = preview["preview"]["ticket"]
        headers.update({"Origin": origin, "X-Network-Action": "approve-one"})
        url = BASE + "/network-ai-approve"
        assert client.post(url, params=dict(params, language="ja-JP"), headers=headers).status_code == 409
        for _ in range(2):
            saved = client.post(url, params=params, headers=headers).json()
        assert calls == [preview["wire"].encode()]
        assert saved["result"]["estimated_usd"] > 0 and saved["result"]["input_tokens"] == 150
        if corrupt:
            assert saved["status"] == "fallback" and "private-marker" not in str(journal.get(params["ticket"]))
            assert "plan" not in saved["result"]
        else:
            assert saved["status"] == "validated" and saved["result"]["plan"]["report"]["text"] == TEXT["en-US"]


def test_memory_signal_keeps_both_counterexamples_and_unit_conversion():
    a = draft("healthy-under-load")[0]
    reading = a["evidence"][a["findings"][0]["supporting"][0]]
    reading.update(metric="available_memory", unit="B", value=256 * 1048576)
    _, p, options = build(RUN, a, MODEL, "zh-CN")
    text = ("本次模拟检测中，可用内存为256 MiB。不过，另一次请求返回了 HTTP 200，不能据此认定连接全面中断。"
            "要进一步了解本机内存压力，请对照可用内存和同一时段的分页活动。目前，本次没有验证公网连接，根因仍无法确定。")
    report = dict(finding="H1", supporting=["E1"], contrary=["E2", "E3"],
                  knowledge=["K-HOST@1#memory"], text=text)
    pick = next(k for k, v in options.items() if v[1] == "paging_trend" and not v[2])
    result = publish(encoded(dict(plan=[pick], report=report)), p, options)
    assert result["report"]["text"] == text
    for wrong in [dict(report, contrary=["E2"]), dict(report, text=text.replace("MiB", "MB")),
                  dict(report, text=text.replace("256", "128")), dict(report, knowledge=["K-HOST@1#cpu"])]:
        with pytest.raises(OutputRejection):
            publish(encoded(dict(plan=[pick], report=wrong)), p, options)


@pytest.mark.parametrize("lang", LANGUAGES)
def test_v3_model_written_clauses_and_exact_bindings(lang):
    preview, p, options = build(RUN, draft()[0], MODEL, lang)
    schema = preview["body"]["text"]["format"]["schema"]
    assert list(schema["properties"]) == ["report"]
    fields = schema["properties"]["report"]["anyOf"][0]["properties"]
    assert all(options[pick][0] == "H1" for pick in fields["option"]["enum"])
    chunks = TEXT[lang].split(". " if lang == "en-US" else "。")
    if lang == "en-US":
        lead, check, limit = ". ".join(chunks[:2]) + ".", ". ".join(chunks[2:4]) + ".", chunks[4]
    else:
        lead = "。".join(chunks[:2]) + "。"
        check, limit = (("。".join(chunks[3:5])+"。", chunks[2]+"。") if lang == "zh-CN"
                        else ("。".join(chunks[2:4])+"。", chunks[4]+"。"))
    entry = dict(finding="H1", option="P1", text=lead, advice=check, limit=limit,
                 order="limit_first" if lang == "zh-CN" else "advice_first", supporting="E1", contrary="E2",
                 knowledge="K-HTTP@1#gateway|K-HTTP@1#origin")
    for key, value in entry.items():
        assert value in fields[key]["enum"] if "enum" in fields[key] else re.fullmatch(fields[key]["pattern"], value)
    answer = publish(encoded(dict(report=entry)), p, options)
    assert answer["report"]["text"] == TEXT[lang] and answer["state"] == "validated"
    for key, bad in (("text", lead.replace("504","503")), ("advice", check+"!"), ("limit", ""),
                     ("knowledge","-"), ("contrary","E1"), ("supporting","E1|E1"),
                     ("option", next(k for k,v in options.items() if v[0]=="H2"))):
        with pytest.raises(OutputRejection, match="report_" + ("plan" if key == "option" else key)):
            publish(encoded(dict(report={**entry, key:bad})), p, options)
    assert publish(encoded({"report":None}), p, options)["state"] == "abstained"
