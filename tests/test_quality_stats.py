import pytest

from desktop.quality import Baseline, ECHOES
from desktop.quality_stats import Totals, summarize


def observations(which, length):
    rows = []
    for role in ECHOES:
        baseline = Baseline()
        for i in range(120):
            fault = 59 <= i < 59+length and role in which
            row = dict(slot=i,at=1000+i,role=role,status="timeout" if fault else "reply",rtt=None if fault else 20)
            baseline.mark(row)
            rows.append(row)
    for i in range(0,120,5):
        rows.append(dict(slot=i,at=1000+i,role="host",status="host",values=dict(cpu=99 if i==60 else 5),
                         interfaces=[dict(up=True)],interval=5))
    return rows


def combine(rows):
    spec = dict(cadence=1,hostStep=5,custom="x",site="")
    t = Totals(spec)
    for i in (0,60):
        t.add(summarize(rows,spec,1000,i,i+60),"key")
    return t.finish()


@pytest.mark.parametrize("length",[2,3,4,5])
@pytest.mark.parametrize("which,scope",[(ECHOES,"local"),(ECHOES[1:],"shared"),(["custom"],"target"),(["ref1"],"mixed")])
def test_short_faults(which,scope,length):
    report = combine(observations(which,length))
    assert report["votes"] == {"clear":120-length, scope:length}
    assert report["duration"] == length and report["incidents"] == 1
    assert report["host"]["during"]["cpu"]["high"] == 99
    for k in which:
        stats = report["roles"][k]
        assert stats["streak"] == length
        assert stats["noReply"] == pytest.approx(length/120,abs=0.00001)
        assert stats["events"] == [dict(session="key",start=59,end=58+length,first=1059,
                                      last=1058+length,previous=1058,recovery=1059+length)]


def test_muted_reference_gap_and_denominator():
    rows = observations([],0)
    for r in rows:
        if r["role"]=="ref1":
            r.update(status="timeout",rtt=None)
        if r["role"]=="custom" and r["slot"]==61:
            r["status"]="permission"
    report = combine([r for r in rows if r["role"]!="custom" or r["slot"]!=60])
    assert report["votes"]=={"uncertain":120}
    assert report["roles"]["ref1"]["unsuitable"]
    stats=report["roles"]["custom"]
    assert stats["valid"]==118 and stats["missing"]==1 and stats["noReply"]==0
    assert stats["gaps"][0]["first"]==1060


def test_sustained_change():
    rows = observations([],0)
    b = Baseline()
    for r in rows:
        if r["role"]=="custom":
            if r["slot"]>=60:
                r["rtt"]=60
            b.mark(r)
    stats=combine(rows)["roles"]["custom"]
    assert (stats["median"],stats["p95"],stats["maximum"],stats["jitter"]) == (40,60,60,0)
    assert stats["normalMean"]==20 and stats["spikeMean"]==60 and stats["spikes"]==60
    assert stats["events"][0]["recovery"] is None


def test_web_and_no_echo_are_independent():
    spec=dict(cadence=1,hostStep=10,custom="",site="https://example.org/")
    totals=Totals(spec)
    for i in range(3):
        rows=[dict(role="web",slot=i*60,at=i*60,status="https",dns="resolved",ok=i!=2)]
        rows+=[dict(role="ref1",slot=j,at=j,status="timeout") for j in range(i*60,i*60+60)]
        totals.add(summarize(rows,spec,0,i*60,i*60+60),"test")
    result=totals.finish()
    assert result["roles"]["web"]["https"]==pytest.approx(2/3)
    assert result["roles"]["ref1"]["unsuitable"]
    assert result["votes"]=={"uncertain":180}
