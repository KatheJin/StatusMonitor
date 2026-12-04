"""Offline retrieval over a pinned, reviewed corpus. Nothing in a runbook is executable."""
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timezone
from hashlib import sha256
from math import log1p
from pathlib import Path
import json
import re
from urllib.parse import urlsplit

from reporting.locales import LANGUAGES
from reporting.provider import strict_object

LIBRARY = Path(__file__).resolve().parents[1] / "knowledge"
SCOPES = {"http", "path", "host", "network", "docker", "postgres", "worker", "windows", "prometheus", "grafana"}
SOURCES = {"www.rfc-editor.org", "www.python-httpx.org", "curl.se", "learn.microsoft.com",
           "docs.docker.com", "www.postgresql.org", "prometheus.io", "grafana.com"}
ID = re.compile(r"K-[A-Z]{2,16}")
CODE = re.compile(r"[a-z][a-z0-9_]{0,47}")
MAX_DOCS, MAX_SECTIONS, MAX_K = 48, 24, 5
INPUTS = frozenset("""
proxy_status origin_status gateway_wait origin_timing client_phase request_deadline dns_timing tcp_timing tls_timing
host_cpu process_cpu available_memory paging working_set disk_latency operation_count process_io interface_rate
discard_count queue_depth container_usage container_limit host_capacity database_wait commit_timing worker_cycle
power_event sample_boundary boot_event shutdown_event scrape_result http_result target_labels panel_query source_query query_range
""".split())
CAVEATS = frozenset("""
emitter_unknown upstream_or_path outage_unknown connection_reuse owner_unknown trend_required no_operations_unknown
traffic_owner_unknown historical_scope gap_ambiguous unobserved_unknown reboot_cause_unknown observer_path query_scope
""".split())


def read_local(path, limit):
    with path.open("rb") as handle:
        data = handle.read(limit+1)
    if len(data) > limit:
        raise ValueError("Corpus file exceeds its bound.")
    return data.replace(b"\r\n", b"\n")


def decode(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=strict_object)


def checked_strings(values, pattern, *, empty=False):
    if (type(values) is not list or len(values) > 32 or not (empty or values)
            or any(type(v) is not str or not pattern.fullmatch(v) for v in values)
            or len(values) != len(set(values))):
        raise ValueError("Invalid metadata list.")
    return values


def safe_source(url):
    if type(url) is not str or len(url) > 400 or any(c.isspace() or c in '<>[]()\\' for c in url):
        return False
    parts = urlsplit(url)
    return (parts.scheme == "https" and not parts.query and ".." not in parts.path.split("/") and
            (parts.netloc in SOURCES or (parts.netloc == "github.com" and
             re.fullmatch(r"/KatheJin/StatusMonitor/blob/[0-9a-f]{40}/[\w./-]+", parts.path) is not None)))


def localized(value):
    if (type(value) is not dict or set(value) != set(LANGUAGES) or
            any(not isinstance(t,str) or not 1 <= len(t) <= 600 or not t.isprintable()
                or any(c in t for c in "<>[]`") for t in value.values())):
        raise ValueError("Invalid reviewed paragraph.")
    return value


def words(text):
    return re.findall(r"[a-z0-9]+", text.lower())


@dataclass(frozen=True)
class Query:
    scope: str
    symptoms: tuple[str, ...]
    terms: tuple[str, ...] = ()

    def __post_init__(self):
        if self.scope not in SCOPES:
            raise ValueError("Unsupported scope.")
        for items in (self.symptoms, self.terms):
            if len(items) > 32 or any(not CODE.fullmatch(x) for x in items):
                raise ValueError("Invalid query vocabulary.")


@dataclass(frozen=True)
class Section:
    citation: str
    document: str
    digest: str
    scope: str
    triggers: frozenset
    tags: frozenset
    requires: frozenset
    conflicts: frozenset
    sources: tuple
    requirements: dict
    guidance: dict
    limitations: dict
    comparison: dict
    frequencies: Counter


def parse_book(raw, entry):
    book = decode(raw)
    doc, rev = entry["id"], entry["revision"]
    if (set(book) != {"id","revision","title","sources","sections"} or book["id"] != doc
            or type(book["revision"]) is not int or book["revision"] != rev):
        raise ValueError("Book identity mismatch.")
    sources = book["sources"]
    if not isinstance(sources,list) or not 1 <= len(sources) <= 16 or not all(map(safe_source,sources)):
        raise ValueError("Unapproved source.")
    rows = book["sections"]
    if type(rows) is not list or not 1 <= len(rows) <= MAX_SECTIONS:
        raise ValueError("Invalid section count.")
    for row in rows:
        if (set(row) != {"id","scope","triggers","requires","tags","requirements","guidance","limitations","source_indexes","comparison"}
                or not CODE.fullmatch(row["id"]) or row["scope"] not in SCOPES):
            raise ValueError("Invalid section metadata.")
        triggers = checked_strings(row["triggers"],CODE)
        required = checked_strings(row["requires"],CODE,empty=True)
        tags = checked_strings(row["tags"],re.compile(r"[a-z0-9_]{1,48}"))
        indexes = row["source_indexes"]
        if not isinstance(indexes,list) or not indexes or any(type(i) is not int or not 0<=i<len(sources) for i in indexes):
            raise ValueError("Invalid citation locator.")
        needs, steps, limits = (localized(row[k]) for k in ("requirements","guidance","limitations"))
        comparison = row["comparison"]
        if (set(comparison) != {"inputs","limitation"} or comparison["limitation"] not in CAVEATS
                or not 2 <= len(checked_strings(comparison["inputs"],CODE)) <= 4
                or not set(comparison["inputs"]) <= INPUTS):
            raise ValueError("Unsupported knowledge context.")
        tokens = words(" ".join([*triggers,*tags,*required]*2 + [steps["en-US"], needs["en-US"]]))
        yield Section(f"{doc}@{rev}#{row['id']}", doc, entry["sha256"], row["scope"], frozenset(triggers), frozenset(tags),
                      frozenset(required), frozenset(entry["conflicts"]), tuple(sources[i] for i in indexes),
                      needs, steps, limits, comparison, Counter(tokens))


class Index:
    def __init__(self, sections):
        self.sections = {}
        self.by_scope = {}
        self.df = Counter()
        total = 0
        for row in sections:
            if row.citation in self.sections:
                raise ValueError("Duplicate paragraph.")
            self.sections[row.citation] = row
            self.by_scope.setdefault(row.scope, []).append(row)
            self.df.update(row.frequencies.keys())
            total += row.frequencies.total()
        self.mean_length = total/max(1,len(self.sections))

    @classmethod
    def load(cls, root=LIBRARY, *, today=None):
        """Only manifest entries are eligible. No directory discovery or network resolution."""
        today = today or datetime.now(timezone.utc).date()
        manifest_path = root/"manifest.json"
        if manifest_path.resolve().parent != root.resolve():
            raise ValueError("Manifest outside corpus.")
        manifest = decode(read_local(manifest_path, 32768))
        entries = manifest["documents"]
        if (set(manifest) != {"version","documents"} or manifest["version"] != "runbook-index-v1" or
                type(entries) is not list or not 1 <= len(entries) <= MAX_DOCS):
            raise ValueError("Unsupported manifest.")
        known = set()
        sections = []
        for entry in entries:
            if set(entry) != {"id","revision","state","reviewed","valid_through","conflicts","sha256"}:
                raise ValueError("Invalid review entry.")
            doc, rev = entry["id"], entry["revision"]
            if (not ID.fullmatch(doc) or doc in known or type(rev) is not int or not 1<=rev<=9999 or
                    entry["state"] not in {"approved","revoked"} or not re.fullmatch("[0-9a-f]{64}",entry["sha256"])):
                raise ValueError("Invalid manifest identity.")
            known.add(doc)
            conflicts = checked_strings(entry["conflicts"],ID,empty=True)
            reviewed, expires = (date.fromisoformat(entry[k]) for k in ("reviewed","valid_through"))
            if doc in conflicts or reviewed > expires:
                raise ValueError("Invalid review policy.")
            if entry["state"] == "revoked" or not reviewed <= today <= expires:
                continue
            path = root/f"{doc}.v{rev}.json"
            if path.resolve().parent != root.resolve():
                raise ValueError("Book outside corpus.")
            raw = read_local(path,65536)
            if sha256(raw).hexdigest() != entry["sha256"]:
                raise ValueError("Unreviewed book content.")
            sections.extend(parse_book(raw,entry))
        if any(set(entry["conflicts"])-known for entry in entries):
            raise ValueError("Unresolved conflict declaration.")
        return cls(sections)

    def search(self, query, k=3):
        if type(k) is not int or not 1<=k<=MAX_K:
            raise ValueError("Invalid result bound.")
        terms = set(query.terms) | set(query.symptoms)
        eligible = [s for s in self.by_scope.get(query.scope, ()) if s.triggers.intersection(query.symptoms)
                    and s.requires <= terms]
        present = {s.document for s in eligible}
        excluded = set()
        for s in eligible:
            if s.conflicts & present:
                excluded.update({s.document, *(s.conflicts & present)})
        tokens = set(words(" ".join(sorted(terms))))
        # An explicit client/connection phase narrows an otherwise ambiguous
        # timeout. Generic timeout and mixed-phase queries retain both procedures.
        phase_terms = {"pool", "read", "write", "dns", "tcp", "tls", "handshake", "lookup"}
        focus = phase_terms.intersection(query.terms) if query.scope == "path" else set()
        ranked = []
        for s in eligible:
            if s.document in excluded:
                continue
            if focus and not focus.intersection(s.tags):
                continue
            length = s.frequencies.total() / self.mean_length
            score = 0.0
            for t in sorted(tokens):
                tf = s.frequencies[t]
                if tf:
                    idf = log1p((len(self.sections)-self.df[t]+0.5)/(self.df[t]+0.5))
                    score += idf * tf * 2.2 / (tf + 1.2*(0.25+0.75*length))
            if score > 0:
                ranked.append((score,s.citation))
        return [cite for _,cite in sorted(ranked,key=lambda x:(-x[0],x[1]))[:k]]
