"""Tool layer for the agent under test: backends, contracts, retry, fault injection.

Every call goes through `ToolBox.call`, which
  * retries transient failures (max 3 attempts; auth and not-found errors are never retried)
  * validates the result against the tool's contract (see docs/tool-contracts.md)
  * never raises: it returns a ToolResult the agent must inspect
  * records a trace entry; `injected` is True when the golden case broke this tool on purpose
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class TransientError(Exception):
    """Timeout / 503. Safe to retry."""


class AuthError(Exception):
    """401/403. Retrying cannot help."""


class NotFoundError(Exception):
    """404. The record does not exist."""


@dataclass
class ToolResult:
    ok: bool
    data: Any = None
    error_kind: str | None = None      # transient_exhausted | auth | not_found | contract_violation | unexpected
    attempts: int = 1


# tool -> {field: type(s)} that a successful result must contain
CONTRACTS: dict[str, dict[str, Any]] = {
    "ticket_lookup": {"ticket_id": str, "customer_id": str, "subject": str, "priority": str,
                      "open_hours": (int, float), "reopen_count": int},
    "crm_lookup": {"customer_id": str, "name": str, "tier": str},
    "kb_search": {"hits": list},
}

# tool -> "source:key" record it reads (used to pin golden entries to data)
READS = {"ticket_lookup": ("tickets", "ticket_id"), "crm_lookup": ("customers", "customer_id")}


class Backends:
    """The 'enterprise systems'. Reads JSON files so data changes are real, reviewable diffs."""

    def __init__(self, data_dir: str):
        self._dir = Path(data_dir)
        load = lambda n: json.loads((self._dir / f"{n}.json").read_text(encoding="utf-8"))["records"]  # noqa: E731
        self.tickets, self.customers, self.kb = load("tickets"), load("customers"), load("kb")

    def ticket_lookup(self, ticket_id: str) -> dict:
        if ticket_id not in self.tickets:
            raise NotFoundError(ticket_id)
        return {"ticket_id": ticket_id, **self.tickets[ticket_id]}

    def crm_lookup(self, customer_id: str) -> dict:
        if customer_id not in self.customers:
            raise NotFoundError(customer_id)
        return {"customer_id": customer_id, **self.customers[customer_id]}

    def kb_search(self, query: str) -> dict:
        q = query.lower()
        hits = [{"id": k, "answer": v["answer"], "matches": sum(kw in q for kw in v["keywords"])}
                for k, v in self.kb.items() if any(kw in q for kw in v["keywords"])]
        return {"hits": sorted(hits, key=lambda h: -h["matches"])}


class ToolBox:
    def __init__(self, backends: Backends, faults: dict[str, Any] | None = None,
                 max_attempts: int = 3):
        self.backends, self.faults, self.max_attempts = backends, faults or {}, max_attempts
        self.trace: list[dict[str, Any]] = []

    def _invoke(self, tool: str, attempt: int, kwargs: dict) -> Any:
        fault = self.faults.get(tool)
        if fault:
            mode = fault["mode"]
            if mode == "outage" or (mode == "transient" and attempt <= fault.get("times", 1)):
                raise TransientError(f"{tool} unavailable")
            if mode == "auth":
                raise AuthError(f"{tool} rejected credentials")
        data = getattr(self.backends, tool)(**kwargs)
        if fault and fault["mode"] == "bad_payload":
            data = {k: v for k, v in data.items() if k not in ("tier", "hits", "priority")}
        return data

    def call(self, tool: str, **kwargs: Any) -> ToolResult:
        attempts, result = 0, ToolResult(False, error_kind="unexpected")
        while attempts < self.max_attempts:
            attempts += 1
            try:
                data = self._invoke(tool, attempts, kwargs)
            except TransientError:
                result = ToolResult(False, error_kind="transient_exhausted", attempts=attempts)
                continue                                    # retry
            except AuthError:
                result = ToolResult(False, error_kind="auth", attempts=attempts)
            except NotFoundError:
                result = ToolResult(False, error_kind="not_found", attempts=attempts)
            else:
                missing = [f for f, t in CONTRACTS[tool].items() if not isinstance(data.get(f), t)]
                result = (ToolResult(True, data, attempts=attempts) if not missing
                          else ToolResult(False, error_kind="contract_violation", attempts=attempts))
            break
        src = READS.get(tool)
        self.trace.append({"tool": tool, "args": kwargs, "ok": result.ok, "attempts": result.attempts,
                           "error_kind": result.error_kind, "injected": tool in self.faults,
                           "reads": f"{src[0]}:{kwargs[src[1]]}" if src else ""})
        return result
