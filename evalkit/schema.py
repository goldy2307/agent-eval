"""Golden dataset schema. One JSON file per agent:

{"agent": "pkg.module:build_agent", "data_dir": "data", "dataset_version": "1.0.0", "entries": [ ... ]}
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

STATUSES = ("approved", "pending", "quarantined")


@dataclass
class Review:
    status: str = "pending"          # approved = blocks CI; pending / quarantined = reported only
    reviewer: str = ""
    date: str = ""
    note: str = ""                   # e.g. issue link for a quarantined entry


@dataclass
class GoldenEntry:
    id: str
    title: str
    input: dict[str, Any]
    expect: dict[str, Any]
    tags: list[str] = field(default_factory=list)
    faults: dict[str, Any] = field(default_factory=dict)         # tool -> fault to inject
    expect_trace: dict[str, Any] = field(default_factory=dict)
    data_deps: list[str] = field(default_factory=list)           # "source:key"
    fingerprint: dict[str, str] = field(default_factory=dict)    # dep -> hash when approved
    review: Review = field(default_factory=Review)

    @property
    def blocking(self) -> bool:
        return self.review.status == "approved"

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "GoldenEntry":
        d = dict(d)
        d["review"] = Review(**d.get("review", {}))
        return cls(**d)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Dataset:
    agent: str
    data_dir: str
    version: str
    entries: list[GoldenEntry]
    path: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"agent": self.agent, "data_dir": self.data_dir, "dataset_version": self.version,
                "entries": [e.to_dict() for e in self.entries]}
