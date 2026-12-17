"""No DNS, sockets or OS counters. Exercise the real scheduler with a virtual clock."""
from math import ceil
from queue import Queue
from threading import Event

import pytest

from desktop import monitor, quality
from desktop.quality_stats import Totals, summarize


def replay(monkeypatch, lifetime, startup=0., drain=0., pause=0., slow=0.):
    clock=[startup]
    monkeypatch.setattr(quality,"monotonic",lambda:clock[0])
    monkeypatch.setattr(quality,"time",lambda:clock[0]+1000)
    window=quality.SamplingWindow(0.,60)
    cutoff=lifetime-drain
    options=dict(https=False,seconds=60,cadence=1,hostStep=5,custom="",site="")
    rows=[]
    for role in quality.ECHOES[:3]:
        clock[0]=startup
        class Timer:
            def wait(self,seconds):
                clock[0]+=seconds
                if clock[0]==10:
                    clock[0]+=pause
                return clock[0]>=cutoff

        def answer(*args):
            if clock[0]==4:
                clock[0]+=slow
            return dict(status="reply",rtt=20)
        monkeypatch.setattr(quality,"measure",answer)
        guard=quality.Guard(None,Timer(),Event(),window.deadline)
        sink=Queue()
        quality.run_lane(role,1,options,window.origin,window.start,guard,sink)
        rows.extend(sink.queue)
    clock[0]=lifetime
    window.close(cutoff)
    totals=Totals(options)
    totals.add(summarize(rows,options,window.start,0,window.active),"fixture")
    return rows,totals.finish(),window


@pytest.mark.parametrize("lifetime,old_due,observed",[(27.16181755,84,81),(37.20878243,114,111)])
@pytest.mark.parametrize("startup,drain",[(.27,.01),(.01,.25)])
def test_setup_and_teardown_are_not_due_slots(monkeypatch,lifetime,old_due,observed,startup,drain):
    assert ceil(lifetime)*3==old_due
    rows,report,window=replay(monkeypatch,lifetime,startup,drain)
    assert window.deadline==60
    assert len(rows)==observed==ceil(window.active)*3
    for role in quality.ECHOES[:3]:
        metric=report["roles"][role]
        assert metric["coverage"]==1 and metric["missing"]==0 and metric["noReply"]==0
        assert metric["expected"]==metric["valid"]==observed//3


@pytest.mark.parametrize("pause,slow,gap,reason",[(.3,0,11,"spacing_skip"),(1,0,10,"late_from"),
                                                 (0,1.2,5,"overrun_until")])
def test_real_gap_reduces_coverage_without_inventing_loss(monkeypatch,pause,slow,gap,reason):
    rows,report,_=replay(monkeypatch,27.16181755,pause=pause,slow=slow)
    assert len(rows)==81 and report["incidents"]==0 and report["duration"]==0
    for role in quality.ECHOES[:3]:
        assert sum(reason in r for r in rows if r["role"]==role)==1
        stats=report["roles"][role]
        assert (stats["expected"],stats["valid"],stats["missing"])==(28,27,1)
        assert stats["gaps"][0]["start"]==gap and stats["noReply"]==0
        assert stats["streak"]==0 and not stats["events"] and stats["coverage"]<1


def test_first_stop_wins_and_does_not_extend_grant(monkeypatch):
    signal=monitor.StopSignal()
    monkeypatch.setattr(monitor,"monotonic",lambda:123.25)
    signal.set()
    monkeypatch.setattr(monitor,"monotonic",lambda:128.75)
    signal.set()
    assert signal.requested==123.25
    signal.clear()
    assert signal.requested is None and not signal.is_set()
    monkeypatch.setattr(quality,"monotonic",lambda:100.)
    w=quality.SamplingWindow(99.,60)
    w.close(170)
    assert w.active==59


def test_power_transition_blocks_rearmed_public_lanes(monkeypatch):
    pin=(3,"192.168.0.1","fixture")
    guard=quality.Guard(pin,Event(),Event(),float("inf"))
    monkeypatch.setattr(monitor,"path_identity",lambda *_:pin)
    guard.reset.set()
    with pytest.raises(monitor.End,match="reconfirm"):
        guard.reserve(monitor.RollingBudget(1))
    guard.reset.clear()
    with pytest.raises(monitor.End,match="reconfirm"):
        guard.reserve(monitor.RollingBudget(1))
    assert guard.spent==0


def test_missed_resume_notification_blocks_first_late_dispatch(monkeypatch):
    pin=(1,"192.168.0.1","fixture")
    clock=[0.]
    class Timer:
        def wait(self,delay):
            clock[0]+=delay
            if clock[0]==1:
                clock[0]+=60
            return clock[0]>=63
        def is_set(self):
            return False
    monkeypatch.setattr(quality,"monotonic",lambda:clock[0])
    monkeypatch.setattr(quality,"time",lambda:clock[0])
    monkeypatch.setattr(monitor,"path_identity",lambda *_:pin)
    calls=[]
    def echo(_):
        calls.append(clock[0])
        return dict(echo="reply",rtt=1)
    monkeypatch.setattr(monitor,"echo",echo)
    guard=quality.Guard(pin,Timer(),Event(),float("inf"))
    sink=Queue()
    quality.run_lane("gateway",1,dict(https=False,seconds=0),0,0,guard,sink)
    assert calls==[0.]
    assert [r["status"] for r in sink.queue]==["reply","reconfirm","reconfirm"]
