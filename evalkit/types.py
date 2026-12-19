"""Shared data types. An *adapter* (the glue to your agent) returns an `AgentRun`."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class AgentRun:
    """What one agent execution produced.

    output      final result fields the golden entry's `expect` is checked against
    tool_calls  one dict per tool call: {tool, args, ok, attempts, error_kind, injected, reads}
                `injected` is True when the golden case deliberately broke that tool;
                `reads` is the "source:key" record the call looked up (optional)
    phases      workflow phases visited, in order (used to point investigators at a phase)
    meta        free-form facts about the run: `model_version` is shown in reports, and
                `field_phase` ({output field: phase}) lets the classifier name the phase to inspect
    data_reads  records the run read, as "source:key" (used to pin golden entries to data)
    """
    output: dict[str, Any]
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    phases: list[str] = field(default_factory=list)
    data_reads: list[str] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)       # e.g. {"model_version": "v1"}


class Agent(Protocol):
    def run(self, request: dict[str, Any]) -> AgentRun: ...


@dataclass
class Mismatch:
    field: str
    message: str


@dataclass
class Classification:
    label: str                      # "agent" | "tool" | "data"
    reason: str
    evidence: list[str] = field(default_factory=list)
    next_step: str = ""


LABELS = ("agent", "tool", "data")
