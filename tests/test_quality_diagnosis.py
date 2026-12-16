"""Only synthetic measurements. No fixtures copied from operator networks."""
from datetime import datetime

import pytest

from desktop.quality import Baseline, ECHOES
from desktop.quality_stats import Totals, summarize
from desktop.quality_diagnosis import LANGUAGES, narrative


def analyze(pattern, cadence=1, duration=120):
    spec = dict(cadence=cadence, custom="", site="", hostStep=10)
    origin = datetime(2026, 2, 2, 18, 59).timestamp()
    rows = []
    for role in ECHOES[:3]:
        center = Baseline([20]*20)
        for slot in range(0,duration,1 if role=="gateway" else cadence):
            value = pattern(role,slot)
            if value is None:
                continue
            reply = isinstance(value,int)
            row = dict(role=role,slot=slot,status="reply" if reply else value,
                       at=origin+slot,rtt=value if reply else None)
            center.mark(row)
            rows.append(row)
    totals = Totals(spec)
    for start in range(0,duration,60):
        totals.add(summarize(rows,spec,origin,start,min(start+60,duration)), "test",origin+start)
    result = dict(totals.finish(),config=spec)
    for lang in LANGUAGES:
        assert len(narrative(result,lang))>=3
    return result


def test_short_intervals_are_not_outages_or_correlated_bucket_maxima():
    r=analyze(lambda role,i: 90 if i==59+ECHOES.index(role) else 20)
    assert r["incidents"]==r["shortIntervals"]==1
    assert r["findings"]["simultaneous"]==0
    assert r["findings"]["significant"]==3
    assert r["findings"]["sustained"] is None
    assert "不能把区间数" in "".join(narrative(r,"zh-CN"))


def test_linked_fluctuations_and_opposite_evidence():
    r=analyze(lambda role,i: 100 if i==58 or (i==80 and role!="gateway") else 20,2)
    assert r["findings"]["simultaneousStrong"]==1
    assert r["findings"]["syncPeak"][1]==[100]*3
    assert r["votes"]["shared"]==1
    assert any("共同上游" in s for s in narrative(r,"zh-CN"))


@pytest.mark.parametrize("count,steady",[(10,False),(11,True)])
def test_sustained_requires_elapsed_time_across_minutes(count,steady):
    r=analyze(lambda role,i: 60 if 55<=i<55+count else 20)
    assert bool(r["findings"]["sustained"])==steady
    assert r["findings"]["mild"]==count*3
    assert r["shortIntervals"]==0
    assert r["findings"]["peakHours"]["ref1"]==[20,20]


def test_peak_shift_missing_intervals_and_no_echo():
    r=analyze(lambda role,i: (60 if i>=60 else 20) if role!="gateway" else 20)
    assert r["findings"]["peakHours"]["ref1"]==[60,20]
    assert r["findings"]["sustained"][0]==59
    r=analyze(lambda role,i: None if i==60 else "timeout" if 58<=i<=62 else 20)
    assert r["roles"]["ref1"]["streak"]==2
    assert r["roles"]["gateway"]["missing"]==1
    assert r["roles"]["ref2"]["noReply"]==round(4/119,5)
    assert "漏采" in "".join(narrative(r,"zh-CN"))


def test_coverage_offline_silence_and_stable_control():
    for code in ("permission","offline","reconfirm",None):
        r=analyze(lambda _,i: code if i<20 else 20)
        assert r["roles"]["gateway"]["noReply"]==0
        assert ("无可用路由" if code=="offline" else "不足") in narrative(r,"zh-CN")[0]
    silent=analyze(lambda role,_: "timeout" if role=="ref1" else 20)
    assert "不适合" in "".join(narrative(silent,"zh-CN"))
    assert "未见明显" in narrative(analyze(lambda *_:20),"zh-CN")[0]
