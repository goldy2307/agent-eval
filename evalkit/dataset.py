"""Load, validate and maintain golden datasets."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .fingerprint import fingerprints, stale_deps
from .matchers import validate_spec
from .schema import STATUSES, Dataset, GoldenEntry, Review


@dataclass
class Issue:
    severity: str            # error | warning
    entry_id: str
    message: str

    def __str__(self) -> str:
        return f"{self.severity.upper():7} {self.entry_id}: {self.message}"


def load_dataset(path: str | Path) -> Dataset:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return Dataset(raw["agent"], raw["data_dir"], raw.get("dataset_version", "0"),
                   [GoldenEntry.from_dict(e) for e in raw["entries"]], str(path))


def load_all(golden_dir: str | Path = "golden") -> list[Dataset]:
    return [load_dataset(p) for p in sorted(Path(golden_dir).glob("*.json"))]


def save_dataset(ds: Dataset) -> None:
    Path(ds.path).write_text(json.dumps(ds.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def validate(ds: Dataset) -> list[Issue]:
    issues: list[Issue] = []
    seen: set[str] = set()
    for e in ds.entries:
        add = lambda sev, msg: issues.append(Issue(sev, e.id or "(no id)", msg))  # noqa: E731
        if not e.id:
            add("error", "missing id")
        if e.id in seen:
            add("error", "duplicate id")
        seen.add(e.id)
        if not e.title:
            add("error", "missing title")
        if not isinstance(e.input, dict):
            add("error", "input must be an object")
        if not e.expect and not e.expect_trace:
            add("error", "entry checks nothing: add 'expect' or 'expect_trace'")
        if e.review.status not in STATUSES:
            add("error", f"review.status must be one of {STATUSES}")
        if e.review.status == "approved" and not (e.review.reviewer and e.review.date):
            add("error", "approved entries need review.reviewer and review.date")
        if e.review.status == "quarantined" and not e.review.note:
            add("error", "quarantined entries need review.note (why, and the issue link)")
        if not e.tags:
            add("warning", "no tags; tags drive the coverage report")
        for field_, spec in e.expect.items():
            for p in validate_spec(spec):
                add("error", f"expect.{field_}: {p}")
        for dep in e.data_deps:
            if ":" not in dep:
                add("error", f"data_dep {dep!r} must look like 'source:key'")
        stale = stale_deps(ds.data_dir, e.data_deps, e.fingerprint)
        if stale:
            add("warning", f"fingerprint out of date or missing for {stale}")
    return issues


def refresh_fingerprints(ds: Dataset, ids: list[str] | None = None) -> list[str]:
    changed = []
    for e in ds.entries:
        if ids and e.id not in ids:
            continue
        new = fingerprints(ds.data_dir, e.data_deps)
        if new != e.fingerprint:
            e.fingerprint = new
            changed.append(e.id)
    return changed


def add_entry(ds: Dataset, entry_id: str, title: str, request: dict, run, tags: list[str],
              faults: dict | None = None) -> GoldenEntry:
    """Snapshot a live run into a PENDING entry. A human must review it before it can block CI."""
    out = run.output
    expect = {k: v for k, v in out.items() if k in ("decision", "queue", "degraded", "error") and v not in (None, [])}
    if "degraded" in out:
        expect["degraded"] = out["degraded"]
    deps = sorted(set(run.data_reads))
    entry = GoldenEntry(entry_id, title, request, expect, tags, faults or {},
                        {"must_call": sorted({c["tool"] for c in run.tool_calls})}, deps,
                        fingerprints(ds.data_dir, deps), Review("pending"))
    ds.entries.append(entry)
    return entry
