"""Render only currently resolvable, validated differential plans in the reader's language."""
from reporting import grounded, rag
from reporting.knowledge import LOAD_ERRORS
from reporting.locales import translator


def lines(report, plan, lang, describe):
    tr = translator(lang)
    try:
        p = grounded.packet(report)
        context = rag.retrieve(p.data)
        validated, _ = rag.validate(p, {"differentials": plan["selections"]}, context)
        if validated["differential"] != plan:
            raise ValueError("Saved plan differs from reviewed evidence.")
    except LOAD_ERRORS:
        return [tr("rag.stale")]
    if not plan["rows"]:
        return [tr("rag.abstain")]
    out = []
    for row in plan["rows"]:
        for slot in ("first", "next"):
            step = row[slot]
            if step is None:
                continue
            cite = step["knowledge"]
            card = context.cards[cite]
            if slot == "next":
                out.append(tr("rag."+row["condition"]))
            out.append(tr("rag.propose", h=step["hypothesis"], mechanism=tr("rag."+step["mechanism"])))
            for role, label in (("supporting", "rag.basis"), ("contradictory", "rag.opposition")):
                if step[role]:
                    refs = [describe(a, p) for a in step[role]]
                    out.append(tr(label)+" · "+", ".join(refs))
            out.append(f"{card.guidance[lang]} [{cite}]")
            out.append(tr("rag.signature", test=tr("signature."+step["expected_signature"])))
            out.append(tr("kb.requires")+" · "+card.requirements[lang])
            out.append(card.limitations[lang])
            out.append(tr("kb.source")+" · "+", ".join(card.sources))
    return out
