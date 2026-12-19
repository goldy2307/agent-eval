"""Ticket-triage agent: the system under test.

Phases: intake -> gather -> analyze -> decide -> respond.

Contract (what the golden dataset pins down):
  * invalid or unknown tickets are rejected with an error code, no reply
  * if a required source (ticket, customer) is unavailable the agent ESCALATES and reports it in
    `degraded`; it never auto-resolves on incomplete information
  * if only the knowledge base is down, tickets are routed to a human queue instead of auto-resolved
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from evalkit.types import AgentRun

from .models import POLICIES, severity
from .tools import Backends, ToolBox

CATEGORIES = [("outage", ("outage", "error 500", "crash", "down")),
              ("billing", ("invoice", "billing", "refund", "charge")),
              ("account", ("password", "login", "sign in"))]
FIELD_PHASE = {"error": "intake", "degraded": "gather", "category": "analyze", "severity": "analyze",
               "decision": "decide", "queue": "decide", "sla_minutes": "respond", "reply": "respond"}
QUEUES = {"billing": "billing", "account": "support", "outage": "incidents", "general": "support"}


def categorize(subject: str) -> str:
    s = subject.lower()
    return next((name for name, words in CATEGORIES if any(w in s for w in words)), "general")


class TriageAgent:
    def __init__(self, toolbox: ToolBox, model_version: str):
        if model_version not in POLICIES:
            raise ValueError(f"unknown model version {model_version!r}; known: {sorted(POLICIES)}")
        self.tools, self.policy = toolbox, POLICIES[model_version]

    def run(self, request: dict[str, Any]) -> AgentRun:
        phases: list[str] = []
        out: dict[str, Any] = {"decision": None, "severity": None, "category": None, "queue": None,
                               "sla_minutes": None, "reply": None, "degraded": [], "error": None}

        def finish() -> AgentRun:
            reads = [c["reads"] for c in self.tools.trace if c["reads"]]
            return AgentRun(out, list(self.tools.trace), phases, reads, {"model_version": self.policy.name, "field_phase": FIELD_PHASE})

        phases.append("intake")
        tid = request.get("ticket_id")
        if not isinstance(tid, str) or not tid:
            out.update(decision="reject", error="invalid_request")
            return finish()

        phases.append("gather")
        t = self.tools.call("ticket_lookup", ticket_id=tid)
        if not t.ok and t.error_kind == "not_found":
            out.update(decision="reject", error="ticket_not_found")
            return finish()
        if not t.ok:
            out.update(decision="escalate", queue="oncall", degraded=["ticket"], sla_minutes=60,
                       reply="Hi there, we're having trouble reading your ticket and have escalated it to an "
                             "on-call engineer. Expect a first response within 60 minutes.")
            return finish()
        ticket = t.data
        c = self.tools.call("crm_lookup", customer_id=ticket["customer_id"])
        customer = c.data if c.ok else None
        if not c.ok:
            out["degraded"].append("customer")
        k = self.tools.call("kb_search", query=f"{ticket['subject']} {ticket.get('body', '')}")
        hits = k.data["hits"] if k.ok else []
        if not k.ok:
            out["degraded"].append("kb")

        phases.append("analyze")
        category = categorize(ticket["subject"])
        sev = severity(ticket, customer, category, self.policy)
        out.update(category=category, severity=sev)

        phases.append("decide")
        if "customer" in out["degraded"] or sev >= self.policy.escalate_at:
            decision, queue = "escalate", "oncall"
        elif sev >= self.policy.queue_at or not hits:
            decision, queue = "route_to_queue", QUEUES[category]
        else:
            decision, queue = "auto_resolve", None
        out.update(decision=decision, queue=queue)

        phases.append("respond")
        name = customer["name"] if customer else "there"
        if decision == "escalate":
            sla = 15 if customer and customer["tier"] == "enterprise" else 60
            out.update(sla_minutes=sla, reply=f"Hi {name}, we've escalated ticket {tid} to an on-call engineer. "
                                              f"Expect a first response within {sla} minutes.")
        elif decision == "route_to_queue":
            out["reply"] = (f"Hi {name}, thanks for contacting us. Ticket {tid} has been passed to our "
                            f"{queue} team and you'll hear back soon.")
        else:
            ans = hits[0]["answer"]
            out["reply"] = (f"Hi {name}, {ans[0].lower() + ans[1:]} If this doesn't solve it, just reply to this "
                            "message and we'll follow up.")
        return finish()


def build_agent(faults: dict | None = None, model_version: str | None = None,
                data_dir: str | None = None) -> TriageAgent:
    """Adapter entry point used by evalkit (see `agent` in golden/triage_agent.json)."""
    root = Path(__file__).resolve().parent.parent
    if model_version is None:
        model_version = json.loads((root / "agent_config.json").read_text())["model_version"]
    return TriageAgent(ToolBox(Backends(data_dir or str(root / "data")), faults), model_version)
