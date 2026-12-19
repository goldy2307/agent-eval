"""Scoring policies: stand-ins for 'model versions'. Switching version changes behaviour,
which is exactly what the golden suite is there to catch."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Policy:
    name: str
    escalate_at: int          # severity >= this -> escalate to on-call
    queue_at: int             # severity >= this -> route to a human queue
    reopen_weight: int        # severity points per time the ticket was reopened


POLICIES = {
    "v1": Policy("v1", escalate_at=6, queue_at=3, reopen_weight=1),
    "v2": Policy("v2", escalate_at=5, queue_at=3, reopen_weight=2),   # candidate: more aggressive
}


def severity(ticket: dict, customer: dict | None, category: str, policy: Policy) -> int:
    score = {"high": 3, "medium": 1}.get(ticket["priority"], 0)
    if customer and customer["tier"] == "enterprise":
        score += 2
    score += ticket["reopen_count"] * policy.reopen_weight
    if ticket["open_hours"] > 24:
        score += 2
    if category == "outage":
        score += 2
    return score
