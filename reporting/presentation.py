"""Offline terminal, Markdown and JSON presentations of a saved observation."""
import json
from pathlib import Path

from reporting.locales import LANGUAGES, translator
from reporting.views import batch_view, evaluation_view, project


def format_options(parser):
    parser.add_argument("--lang", choices=LANGUAGES, default="zh-CN", help="Local presentation language")
    parser.add_argument("--format", choices=("text", "markdown", "json"), help="Local output format")
    parser.add_argument("--output", type=Path, help="Export UTF-8 Markdown to a new private .md file")


def selected_format(args, parser):
    if args.output:
        if args.format not in (None, "markdown") or args.output.suffix.lower() != ".md":
            parser.error("File export requires Markdown and a new .md file.")
        path = args.output.resolve()
        if path.is_relative_to(Path(__file__).resolve().parents[1]) or path.exists() or not path.parent.is_dir():
            parser.error("Choose a new .md file in an existing private directory outside the checkout.")
        return "markdown"
    return args.format or "text"

def format_view(view, markdown=False):
    lines = [("# " if markdown else "") + view["title"], "", *view["introduction"]]
    for section in view["sections"]:
        lines.extend(["", ("## " if markdown else "") + section["title"], ""])
        for line in section["lines"]:
            if lines[-1] and (markdown and not (line.startswith("- ") and lines[-1].startswith("- "))):
                lines.append("")
            lines.append(line)
    return "\n".join(lines)


def render(report, markdown=False, *, state=None, lang="zh-CN"):
    return format_view(project(report, lang, state), markdown)


def display(value, fmt, output=None, *, kind="report", lang="zh-CN", with_knowledge=False):
    if value.get("mode") == "transfer_preview":
        print(json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2))
        return
    if kind == "evaluation":
        view = evaluation_view(value, lang)
    elif kind == "batch":
        view = batch_view(value, lang)
    else:
        report = value["report"] if kind == "case" else value
        if report is None:
            view = dict(lang=lang, title=translator(lang)("unconfirmed_case", case=value["case"]),
                        introduction=[], sections=[])
        else:
            view = project(report, lang, value["state"] if kind=="case" else None)
            if with_knowledge:
                from reporting.knowledge import enrich, knowledge_section
                appendix = enrich(report)
                view["sections"].append(knowledge_section(appendix,lang))
                value = {**value, "knowledge":appendix}
    if fmt == "json":
        # Preserve the machine-readable source and receipts. Only presentation is localized.
        text = json.dumps({**value, "presentation": view}, ensure_ascii=False, allow_nan=False, indent=2)
    else:
        text = format_view(view, fmt == "markdown")
    if output:
        with output.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(text+"\n")
    else:
        print(text)
