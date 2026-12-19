"""Run golden entries against an agent and classify the failures."""
from __future__ import annotations

import importlib
import time
from dataclasses import dataclass, field
from typing import Callable

from .classify import classify
from .matchers import evaluate_expect, evaluate_trace
from .schema import Dataset, GoldenEntry
from .types import AgentRun, Classification, Mismatch


@dataclass
class CaseResult:
    id: str
    title: str
    status: str                                   # pass | fail | error
    blocking: bool
    review_status: str
    tags: list[str]
    mismatches: list[Mismatch] = field(default_factory=list)
    run: AgentRun | None = None
    classification: Classification | None = None
    error: str | None = None
    duration_ms: float = 0.0

    def failure_message(self) -> str:
        c = self.classification
        head = f"[{c.label.upper()}] {self.id}: {c.reason}" if c else f"{self.id}: failed"
        lines = [head] + [f"  - {m.field}: {m.message}" for m in self.mismatches[:6]]
        if self.error:
            lines.append(f"  - raised: {self.error}")
        if c:
            lines.append(f"  next: {c.next_step}")
        return "\n".join(lines)


def load_factory(path: str) -> Callable:
    module, _, attr = path.partition(":")
    if not module or not attr:
        raise ValueError(f"agent must look like 'package.module:function', got {path!r}")
    return getattr(importlib.import_module(module), attr)


def run_entry(entry: GoldenEntry, factory: Callable, data_dir: str,
              model_version: str | None = None) -> CaseResult:
    t0 = time.perf_counter()
    run, exc, mismatches = None, None, []
    try:
        run = factory(faults=entry.faults, model_version=model_version, data_dir=data_dir).run(entry.input)
        mismatches = evaluate_expect(run.output, entry.expect) + evaluate_trace(run.tool_calls, entry.expect_trace)
        status = "fail" if mismatches else "pass"
    except Exception as e:                                  # noqa: BLE001 - any agent crash is a finding
        exc, status = e, "error"
    cls = None if status == "pass" else classify(entry, run, exc, data_dir, mismatches)
    return CaseResult(entry.id, entry.title, status, entry.blocking, entry.review.status, entry.tags,
                      mismatches, run, cls, f"{type(exc).__name__}: {exc}" if exc else None,
                      (time.perf_counter() - t0) * 1000)


def run_dataset(ds: Dataset, model_version: str | None = None,
                only: list[str] | None = None) -> list[CaseResult]:
    factory = load_factory(ds.agent)
    return [run_entry(e, factory, ds.data_dir, model_version)
            for e in ds.entries if not only or e.id in only]
