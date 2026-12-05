"""Offline multilingual report projection. Locales never take part in inference or authorization."""
from reporting.grounded import ALTERNATIVES, MISSING, EVENT_ALTERNATIVES
from reporting.investigation import OUTPUT_CONTRACT
from reporting.locales import translator
from reporting.signals import OUTCOMES
from reporting import rag, rag_view

def source_key(run):
    if run.get("fallback"):
        return "fallback"
    if run.get("validation") == "passed" and run.get("real_llm_report") and run.get("external_requests", 0) > 0:
        return "live"
    return "mock" if run.get("mode") in {"mock", "legacy_mock", "openai"} else "offline"


def observation(row, tr):
    metric, value = row["metric"], row["value"]
    if metric.endswith("_probe_result"):
        return f"{metric} · {OUTCOMES[value]} ({row['scope']})"
    if metric=="unclean_boot":
        return tr("path.boot")
    if metric == "control_reachable":
        return tr("control_up" if value else "control_down")
    if metric in {"slow_success", "http_error", "gap", "incident", "shadow_anomaly", "suspend", "resume", "transport_error"}:
        return tr(metric, v=value, unit=row["unit"])
    return f"{metric} {value} {row['unit']}"


def project(report, lang, state=None):
    tr = translator(lang)
    run, scope = report.get("diagnostic_run", {}), report["scope"]
    corr, e = report["correlation"], report["supporting_evidence"]
    c, s, latency, shadow = (e[k] for k in ("checks", "sampling", "latency", "shadow"))
    src = source_key(run)
    diagnosis = report.get("grounded_diagnosis", {}) if src in {"live", "mock"} and run.get("validation") == "passed" else {}
    plan = diagnosis.get("plan", {})
    title = tr("synthetic", case=run["case"]) if run.get("origin") == "synthetic" else tr("monitor", **scope)
    intro = [tr(src, model=run.get("model"), reason=run.get("reason", tr("unknown"))), tr("period", **scope)]
    if run.get("prompt_version"):
        intro.append(run["prompt_version"])
    if run.get("prompt_version") and (run.get("output_contract_version") not in {"diagnostic-plan-v4", OUTPUT_CONTRACT, rag.OUTPUT_CONTRACT}
                                      or run["prompt_version"].startswith("grounded-zh-")):
        intro.append(tr("legacy"))
    if state == "evaluation_error":
        intro.append(tr("evaluation_error"))
    sections = []
    def section(key):
        lines = []
        sections.append(dict(key=key, title=tr(key), lines=lines))
        return lines

    lines = section("overall")
    lines.append(tr("counts", n=c["automatic"], up=c["up"], down=c["down"], rate=f"{c['availability']:.2%}")
                 if c["automatic"] else tr("empty"))
    lines.append(tr("coverage", expected=s["expected_slots"], occupied=s["occupied_slots"], **shadow))
    def distribution(counts):
        return ", ".join(f"{key}={v}" for key,v in sorted(counts.items())) or tr("none")
    lines.append(tr("distribution", status=distribution(c["http_status"]), errors=distribution(c["errors"])))
    if shadow["status_counts"]:
        lines.append(tr("shadow_status", counts=distribution(shadow["status_counts"]), n=shadow["anomaly_episodes"]))
    if latency["valid_successes"]:
        lines.append(tr("latency", n=latency["valid_successes"], v=f"{latency['p95_ms']:.2f}"))
    if latency["slow_successes"]:
        lines.append(tr("slow", n=latency["slow_successes"], ms=latency["slow_ms"]))
    refs = corr["evidence"]
    confirmed = {f["alias"]: f["reference"] for f in diagnosis.get("confirmed", [])}
    for alias in plan.get("highlights", []):
        ref = confirmed.get(alias)
        if ref in refs:
            lines.append(f"{observation(refs[ref], tr)} [{alias} → {ref}]")

    lines = section("timeline")
    if not corr["timeline"]:
        lines.append(tr("no_events"))
    for event in corr["timeline"]:
        ref = event["anchor"]
        lines.append(f"- {event['at']} · {observation(refs[ref], tr)} [{ref}]")
        if event.get("boundary"):
            lines.append(tr("gap.clipped"))
        for key, ids in (("related", event["related"]), ("excluded", [x["evidence"] for x in event["excluded"]])):
            if ids:
                lines.append(f"  {tr(key)} · " + ", ".join(ids))
    if corr["timeline_omitted"]:
        lines.append(tr("omitted", n=corr["timeline_omitted"]))
    if s["gaps_over_120s"]:
        lines.append(tr("long_gap", n=s["gaps_over_120s"], **s["longest_gap"]))
    lines.append(tr("incident_count", n=e["incidents"]["overlapping"]))
    for inc in e["incidents"]["first_20"]:
        lines.append(tr("incident_detail", id=inc["id"], at=inc["opened"], end=inc["closed_in_or_before_period_end"] or tr("unknown")))
    detector = e["runtime"]["detector"]
    if detector["state"] in {"stopped", "running"}:
        lines.append(tr("detector_"+detector["state"], at=detector["observed_at"]))
    prom = e["runtime"]["prometheus"]["samples"]
    for series, sample in sorted(prom.items()):
        lines.append(tr("prom_at", series=series, v=sample["value"], at=sample["observed_at"]))

    lines = section("causes")
    relations = [r for event in corr["timeline"] for r in event["candidates"]]
    indexed = {row["id"]: row for row in diagnosis.get("candidates", [])}
    for i, candidate in enumerate(relations, 1):
        lines.append(tr(candidate["code"]) + (f" [H{i}]" if f"H{i}" in indexed else ""))
        for role, label in (("supporting", "support"), ("contradictory", "against")):
            evidence = [f"{observation(refs[k], tr)} [{k}]" for k in candidate[role]]
            if evidence:
                lines.append(tr(label) + " · " + " / ".join(evidence))
            elif role == "contradictory":
                lines.append(tr("no_against"))
    if not relations:
        lines.append(tr("insufficient"))
    # Old saved reports have localized prose, not stable plan codes. Only match
    # exact, known catalog entries; never translate or publish rejected model prose.
    alternatives = {EVENT_ALTERNATIVES.get(event["kind"]) for event in corr["timeline"]}
    for key in ALTERNATIVES:
        if key in alternatives:
            lines.append(tr("alternative."+key))
    if confirmed:
        lines.append(tr("index") + " · " + ", ".join(f"{alias} → {ref}" for alias, ref in confirmed.items()))

    resources = corr["summary"]
    if resources["host"] or resources["network"]:
        lines = section("resources")
        for group in ("host", "network"):
            for series, measure in resources[group].items():
                lines.append("- " + tr("peak" if "maximum" in measure else "no_measure", series=series,
                    ref=measure.get("maximum_evidence", measure["last_evidence"]), v=measure.get("maximum"), unit=measure["unit"]))
    lines = section("checks")
    for path in corr.get("path_archives", []):
        if path["status"]!="loaded":
            lines.append(tr("path.unavailable"))
            continue
        for role, endpoint in path["endpoints"].items():
            last=endpoint["latest"]
            if last:
                lines.append(f"{path['vantage']} / {endpoint['zone']} / {role} · {last['ended']} · "
                             f"{last['outcome'] or tr('unknown')} [{last['evidence_id']}]")
                lines.append(tr("path.timing",status=last["status"] or tr("unknown"),
                                **{k:v if v is not None else tr("unknown") for k,v in last["timings"].items()}))
        lines.append(tr("path.limit"))
    for finding in corr.get("path_comparisons", []):
        lines.append(tr("path."+finding["code"])+" ["+", ".join(finding["evidence"])+"]")
    codes = list(dict.fromkeys(r["code"] for r in relations))
    lines += ["- "+tr("check."+code) for code in codes] or ["- "+tr("review")]
    suggestions = {"http":"review_http", "latency":"review_latency", "gaps":"review_gaps", "shadow":"extra_checks"}
    lines.extend("- "+tr(label) for k,label in suggestions.items() if k in report["recommended_diagnostic_checks"])
    for proposal in plan.get("investigations", []):
        def test_label(key):
            return tr("worker_writes_test" if key == "worker_writes" else key)
        other = proposal.get("compare_with", "none")
        lines.append(tr("conditional" if other == "none" else "contrast", id=proposal["relation"],
                        other=other, first=test_label(proposal["first"]), second=test_label(proposal["if_inconclusive"])))

    if "differential" in diagnosis:
        def describe(alias, packet):
            ref = packet.local_refs[alias]
            return f"{observation(refs[ref], tr)} [{alias}]" if ref in refs else f"[{alias}]"
        lines.extend(rag_view.lines(report, diagnosis["differential"], lang, describe))
    elif run.get("retrieval_status") in {"no_match", "unavailable"}:
        lines.append(tr("kb."+run["retrieval_status"]))

    lines = section("limits")
    lines.append(tr("logs"))
    if latency["missing_or_invalid"]:
        lines.append(tr("invalid_latency", n=latency["missing_or_invalid"]))
    if not shadow["authorization"]:
        lines.append(tr("no_authorization"))
    if detector["state"] == "unknown":
        lines.append(tr("detector_unknown"))
    if len(prom) < 5:
        lines.append(tr("prom_unknown"))
    if corr["route"] in {"local","isolated"}:
        lines.append(tr("route_local"))
    elif corr["route"] == "unknown" or not resources["network"].get("external-control/control_reachable", {}).get("quality_counts", {}).get("ok"):
        lines.append(tr("route_unknown"))
    for key, phrase in MISSING.items():
        if key != "target_logs" and (key in plan.get("missing", []) or (not plan and phrase in diagnosis.get("missing", []))):
            lines.append(tr("missing."+key))
    if resources["host"]:
        lines.append(tr("host.vantage"))
    if not resources["host"] or not resources["network"]:
        lines.append(tr("resources_missing"))
    archive = corr.get("host_archive", {})
    if "samples" in archive:
        lines.append(tr("archive", n=archive["samples"], g=archive["internal_gaps"]))
    if archive.get("status") == "archive_event_neighborhoods":
        lines.append(tr("neighborhood"))
    if corr.get("capture_status") in {"invalid_or_unavailable", "archive_absent", "archive_scope_too_large", "archive_empty_in_scope"}:
        lines.append(tr("archive_unavailable"))
    lines += [tr("limitation"), tr("denominator")]
    receipt = report.get("diagnostic_provider")
    if receipt:
        lines = section("receipt")
        usage = receipt["usage"]
        def known(k):
            return usage[k] if usage.get(k) is not None else tr("unknown")
        lines.append(tr("usage", n=run.get("external_requests", 0), i=known("input_tokens"),
                        o=known("output_tokens"), cost=known("known_cost_usd")))
        failure = receipt.get("validation_failure")
        if failure:
            lines.append(tr("receipt_error", **failure))
    return dict(lang=lang, title=title, origin=src, introduction=intro, sections=sections)


def batch_view(summary, lang):
    tr = translator(lang)
    counts = summary["quality"]["counts"]
    contracts = summary["contract_assessment"]
    intro = [f"{summary['mode']} · {summary['model']} · {summary['prompt_version'] or tr('unknown')}",
             tr("batch_count", n=summary["selected"], done=summary["completed"],
                ok=counts.get("published", 0), fallback=counts.get("fallback", 0))]
    metrics = [(key, counts.get(key, 0), counts.get(denom, 0)) for key, denom in
               (("valid","cases"), ("resolved","references"), ("consistent","published"), ("uncertain","published"),
                ("unsupported","claims"))]
    metrics += [("fallback_rate", counts.get("fallback",0), counts.get("cases",0)),
                ("fact_errors", summary["published_fact_errors"], counts.get("published",0)),
                ("raw_schema_pass", contracts.get("raw_schema_pass",0), contracts.get("assessed",0)),
                ("raw_pass", contracts.get("raw_pass",0), contracts.get("assessed",0)),
                ("normalized_pass", contracts.get("normalized_pass",0), contracts.get("assessed",0)),
                ("repaired_pass", contracts.get("repaired_pass",0), contracts.get("assessed",0)),
                ("conditional_count", contracts.get("with_conditional_investigation",0), contracts.get("published_plans",0)),
                ("contrast_count", contracts.get("with_same_event_contrast",0), contracts.get("published_plans",0))]
    lines = [f"- {tr(name)} · {n}/{d} ({n/d:.1%})" if d else f"- {tr(name)} · {tr('unknown')} (0/0)"
             for name, n, d in metrics]
    lines.append(tr("value_unknown"))
    usage = summary["usage"]
    def known(value):
        return tr("unknown") if value is None else value
    lines += [tr("usage", n=summary["confirmed_external_requests"], i=known(usage["input_tokens"]),
                 o=known(usage["output_tokens"]), cost=known(usage["known_cost_usd"])),
              f"{tr('billing')} · {summary['known_cost_subtotal_usd']:.8g} USD",
              f"API p50 / p95 · {known(summary['api_latency_ms']['p50'])} / {known(summary['api_latency_ms']['p95'])} ms"]
    cases = [f"- {row['case']} · " + tr("fallback_state" if row["state"] == "fallback" else row["state"])
             + (f" ({row['reason']})" if row.get("reason") else "") for row in summary["cases"]]
    return dict(lang=lang, title=tr("batch"), introduction=intro, sections=[
        dict(key="overall", title=tr("overall"), lines=lines), dict(key="batch_cases", title=tr("batch_cases"), lines=cases)])


def evaluation_view(results, lang):
    tr = translator(lang)
    sections = []
    for mode, result in results.items():
        lines = []
        if "counts" not in result:
            lines.append(tr("not_evaluated"))
        else:
            counts = result["counts"]
            for label, num, den in (("valid","valid","cases"), ("resolved","resolved","references"),
                                    ("consistent","consistent","published"), ("uncertain","uncertain","published"),
                                    ("unsupported","unsupported","claims"), ("fallback_rate","fallback","cases")):
                n,d = counts.get(num,0), counts.get(den,0)
                rate = f"{n/d:.1%}" if d else tr("unknown")
                lines.append(f"- {tr(label)} · {n}/{d} ({rate})")
        sections.append(dict(key=mode, title=tr("mode."+mode), lines=lines))
    return dict(lang=lang, title=tr("batch"), introduction=[tr("value_unknown")], sections=sections)
