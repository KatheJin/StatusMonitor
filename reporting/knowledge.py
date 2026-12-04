"""Read-only local runbook lookup. The external provider never receives this appendix."""
import argparse
import sys
from datetime import datetime, timezone

from reporting.grounded import encoded, packet
from reporting.locales import LANGUAGES, translator
from reporting.retrieval import Index, LIBRARY, Query, SCOPES
from reporting.signals import OUTCOMES

VERSION = "retrieved-knowledge-v1"
LOAD_ERRORS = (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError, OverflowError, RecursionError)


def relation_queries(relation, facts):
    """Route each event independently; opposing and missing observations never become positive signals."""
    event, candidate = relation["event"], relation["candidate"]
    support = [facts[a] for a in relation["supporting"]]
    if not support or support[0]["metric"] != event:
        raise ValueError("Event anchor not available.")
    anchor = support[0]
    metrics = {f["metric"] for f in support}
    context = (candidate, event)
    if event == "http_error" and 500 <= anchor["value"] < 600 and candidate == "target_failure":
        extra = ("gateway_status",) if anchor["value"] in (502,504) else ()
        yield Query("http", ("http_5xx",), context+extra)
    if event == "transport_error" and candidate in {"external_path","insufficient","target_failure"}:
        if anchor["category"] in {"timeout","connection"}:
            yield Query("path", (anchor["category"],), context)
    if event=="transport_error" and candidate=="target_path":
        phase=next((OUTCOMES[f["value"]] for f in support if f["metric"]=="target_probe_result"),None)
        terms={"dns_failure":("dns_error","dns"),"tcp_failure":("tcp_error","tcp"),"tls_failure":("tls_error","tls")}
        if phase in terms:
            symptom,focus=terms[phase]
            yield Query("path",(symptom,),context+(focus,))
        elif phase=="request_timeout":
            yield Query("path",("timeout",),context)
    if candidate == "host_contention":
        if "cpu" in metrics:
            yield Query("host", ("cpu_pressure",), context)
        if {"read_latency","write_latency"} & metrics:
            yield Query("host", ("disk_wait",), context)
    if candidate == "network_contention":
        yield Query("network", ("link_pressure",), context)
    if event == "gap" and candidate == "sampling_interruption":
        yield Query("worker", ("sampling_gap",), context)
        if {"suspend","resume"} & metrics:
            yield Query("windows", ("sleep_transition",), context)


def enrich(report, *, root=LIBRARY, today=None, k=3):
    day = today or datetime.now(timezone.utc).date()
    result = dict(version=VERSION, reviewed_as_of=day.isoformat(), status="no_match",
                  references={}, hypotheses=[], evidence_index={})
    try:
        index = Index.load(root,today=day)
        p = packet(report)
        for relation in p.data["relations"]:
            citations = citations_for(index, relation, p.data["facts"], k)
            if not citations:
                continue
            for cite in citations[:k]:
                s = index.sections[cite]
                result["references"][cite] = dict(sha256=s.digest, sources=s.sources, requirements=s.requirements,
                    guidance=s.guidance, limitations=s.limitations, comparison=s.comparison)
            result["hypotheses"].append({**{key:relation[key] for key in ("id","candidate","supporting","contradictory","certainty")},
                                         "knowledge":citations[:k]})
            for alias in relation["supporting"] + relation["contradictory"]:
                result["evidence_index"][alias] = p.local_refs[alias]
    except LOAD_ERRORS:
        # Never publish partial context, exception text, or fallback guesses.
        return {**result,"status":"unavailable","references":{},"hypotheses":[],"evidence_index":{}}
    if result["references"]:
        result["status"] = "matched"
    return result


def citations_for(index, relation, facts, k=3):
    return list(dict.fromkeys(cite for query in relation_queries(relation, facts)
                              for cite in index.search(query, k)))[:k]


def knowledge_section(result, lang):
    tr = translator(lang)
    lines = [tr("kb."+result["status"])]
    for h in result["hypotheses"]:
        lines.append(f"{h['id']} · {tr(h['candidate'])} · " + ", ".join(h["knowledge"]))
        for role,label in (("supporting","support"),("contradictory","against")):
            if h[role]:
                lines.append(tr(label)+" · "+", ".join(f"{a} → {result['evidence_index'][a]}" for a in h[role]))
    for cite,text in result["references"].items():
        lines += [f"[{cite}] " + text["guidance"][lang], tr("kb.requires")+" · "+text["requirements"][lang],
                  tr("kb.limit")+" · "+text["limitations"][lang], tr("kb.source")+" · "+", ".join(text["sources"])]
    return dict(key="knowledge",title=tr("kb.title"),lines=lines)


def prepare_context(report, *, root=LIBRARY, today=None):
    """Local draft of the 011C input boundary. No provider consumes this object."""
    appendix = enrich(report,root=root,today=today)
    context = dict(version="diagnostic-knowledge-context-v1", status=appendix["status"],
                   intended_use="propose_checks_only", hypotheses=appendix["hypotheses"],
                   reference_material={})
    for cite, card in appendix["references"].items():
        context["reference_material"][cite] = dict(sha256=card["sha256"], **card["comparison"])
    if len(encoded(context)) > 12288:
        context.update(status="unavailable",hypotheses=[],reference_material={})
    return context


def main(argv=None):
    parser = argparse.ArgumentParser(description="Look up reviewed technical guidance for an explicitly supplied scope.")
    parser.add_argument("--scope",choices=sorted(SCOPES),required=True)
    parser.add_argument("--symptom",action="append",required=True,help="Known symptom code (repeatable)")
    parser.add_argument("--term",action="append",default=[],help="Optional lowercase lexical term")
    parser.add_argument("--top-k",type=int,choices=range(1,6),default=3)
    parser.add_argument("--lang",choices=LANGUAGES,default="zh-CN")
    args=parser.parse_args(argv)
    try:
        index=Index.load()
        hits=index.search(Query(args.scope,tuple(args.symptom),tuple(args.term)),args.top_k)
        refs = {k:dict(sources=index.sections[k].sources, guidance=index.sections[k].guidance,
                       requirements=index.sections[k].requirements, limitations=index.sections[k].limitations) for k in hits}
        result=dict(status="matched" if hits else "no_match",hypotheses=[],references=refs)
        print("\n".join(knowledge_section(result,args.lang)["lines"]))
    except LOAD_ERRORS:
        parser.exit(2,"Local knowledge unavailable or query invalid.\n")
    return 0


if __name__=="__main__":
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
