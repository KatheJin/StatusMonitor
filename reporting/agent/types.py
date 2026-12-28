"""Small offline decision boundary. Only View crosses to the decision provider."""
from dataclasses import asdict, dataclass, is_dataclass
import json
from typing import Callable, Protocol

from reporting.evidence_query import Authority, Evidence, Fact, Reader, Window


def wire(value):
    def encode(item):
        if is_dataclass(item):
            return asdict(item)
        raise TypeError

    return json.dumps(value, default=encode, sort_keys=True, ensure_ascii=False,
                      allow_nan=False, separators=(",", ":")).encode("utf-8")


@dataclass(frozen=True, slots=True)
class RunScope:
    authority: Authority
    rehearsal: bool = False
    local: bool = False


@dataclass(frozen=True, slots=True)
class RunBudget:
    rounds: int = 6
    calls: int = 5
    total_ms: int = 15000
    step_ms: int = 3000
    tokens: int = 6000
    observation_bytes: int = 4096
    view_bytes: int = 16384
    proposal_bytes: int = 3072

    def __post_init__(self):
        if any(type(v) is not int or v < 0 for v in asdict(self).values()):
            raise ValueError("invalid budget")


@dataclass(frozen=True, slots=True)
class ToolSpec:
    name: str
    parameters: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ToolCall:
    call_id: str
    name: str
    args: tuple[tuple[str, object], ...] = ()


@dataclass(frozen=True, slots=True)
class Reply:
    call_id: str
    name: str
    status: str


@dataclass(frozen=True, slots=True)
class Signal:
    ref: str
    alias: str
    start: int
    end: int
    role: str
    status: str
    unit: str = "status"


@dataclass(frozen=True, slots=True)
class Observation:
    call_id: str
    name: str
    source: str
    signal: Signal
    limits: tuple[str, ...]
    evidence: Evidence | None = None


@dataclass(frozen=True, slots=True)
class Claim:
    call_id: str
    fact: Fact | Signal


@dataclass(frozen=True, slots=True)
class Finish:
    claims: tuple[Claim, ...] = ()


@dataclass(frozen=True, slots=True)
class View:
    question: str
    tools: tuple[ToolSpec, ...]
    scope: Window
    observations: tuple[Observation, ...]
    remaining: RunBudget


class Clock(Protocol):
    def now(self) -> int: ...
    def wait(self, ms: int, cancelled: Callable[[], bool]) -> None: ...


Wait = Callable[[int], None]


class DecisionError(Exception):
    """A closed refusal code, without a provider response or transport details."""


class ModelProvider(Protocol):
    def decide(self, view: View, wait: Wait) -> ToolCall | Finish: ...


@dataclass(frozen=True)
class Registry:
    reader: Reader
    simulate: Callable[[ToolCall, Wait], Reply] | None = None
    read_delay_ms: int = 0


@dataclass(frozen=True, slots=True)
class TraceEvent:
    run_id: int
    sequence: int
    round: int
    action: str
    permission: str
    summary: str
    ref: str
    elapsed_ms: int
    delta_tokens: int
    delta_calls: int
    error: str
    terminal: str


@dataclass(frozen=True, slots=True)
class Report:
    facts: tuple[Claim, ...]
    finding: str
    candidates: tuple[str, ...]
    limits: tuple[str, ...]
    missing: tuple[str, ...]
    next_step: str


@dataclass(frozen=True, slots=True)
class RunResult:
    state: str
    reason: str
    report: Report
    observations: tuple[Observation, ...]
    trace: tuple[TraceEvent, ...]
    rounds: int
    calls: int
    simulated_tokens: int
    elapsed_ms: int
    proposed: int
    unsupported: int
    cost_usd: int = 0
