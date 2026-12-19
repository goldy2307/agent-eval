"""Failure classification: was it the AGENT, a TOOL, or the DATA?

A failing golden case is explained by the first rule that applies:

 1. DATA   a record the entry depends on changed since approval (fingerprint differs), or a lookup
           hit a record that is missing although the entry did not expect it to be.
           Checked first because if the data moved, the approved expectation can't be trusted.
 2. TOOL   a tool failed or broke its contract and the case did NOT inject that fault
           (so the tool layer, not the agent, misbehaved), or the adapter raised a tool-origin error.
 3. AGENT  tools healthy and data unchanged, yet the output differs from the approved expectation.

Faults a case injects on purpose are expected conditions: if the output is then wrong, the agent
failed to handle them, so that is an AGENT issue.
"""
from __future__ import annotations

from .fingerprint import ABSENT, fingerprint
from .types import AgentRun, Classification, Mismatch


def classify(entry, run: AgentRun | None, exc: Exception | None, data_dir: str,
             mismatches: list[Mismatch]) -> Classification:
    calls = run.tool_calls if run else []

    changed = [d for d in entry.data_deps
               if d in entry.fingerprint and entry.fingerprint[d] != fingerprint(data_dir, d)]
    if changed:
        return Classification(
            "data", f"data this entry depends on changed since approval: {', '.join(changed)}",
            [f"{d}: approved {entry.fingerprint[d]} -> now {fingerprint(data_dir, d)}" for d in changed],
            "Check the changed records with the domain expert. If the new behaviour is right, update "
            f"the expectation, then run: python -m evalkit refresh-fingerprints --ids {entry.id}")

    unexpected_missing = [c for c in calls
                          if not c["ok"] and not c.get("injected") and c.get("error_kind") == "not_found"
                          and entry.fingerprint.get(c.get("reads", "")) != ABSENT]
    if unexpected_missing or (exc is not None and getattr(exc, "origin", "") == "data"):
        ev = [f"{c['tool']}({c['args']}) -> not_found" for c in unexpected_missing] or [repr(exc)]
        return Classification("data", "a record the case expects to exist was not found", ev,
                              "Restore the missing record, or correct the entry's input / data_deps.")

    # a 404 means the tool worked and the record is absent, so it is never a tool failure
    broken = [c for c in calls if not c["ok"] and not c.get("injected") and c.get("error_kind") != "not_found"]
    if broken or (exc is not None and getattr(exc, "origin", "") == "tool"):
        ev = [f"{c['tool']} -> {c.get('error_kind')} after {c.get('attempts')} attempt(s)" for c in broken] or [repr(exc)]
        return Classification("tool", "a tool failed or broke its contract and the case did not inject a fault",
                              ev, "Check the tool's contract (docs/tool-contracts.md), its retry/auth handling "
                                  "and the backend it calls; then re-run this case.")

    if exc is not None:
        return Classification("agent", f"agent raised {type(exc).__name__}: {exc}",
                              [repr(exc)], "Reproduce with `python -m evalkit investigate " + entry.id + "` and read the traceback.")
    first = mismatches[0] if mismatches else None
    field_phase = (run.meta.get("field_phase", {}) if run else {})
    phase = (field_phase.get(first.field.split(".")[0]) if first else None) or (
        run.phases[-1] if run and run.phases else "unknown")
    return Classification(
        "agent", "tools healthy and data unchanged, but the output differs from the approved expectation",
        [f"{m.field}: {m.message}" for m in mismatches[:5]] + [f"suspect phase: {phase}"],
        f"Inspect the '{phase}' phase and the logic behind '{first.field if first else 'output'}'. If the new "
        "behaviour is intended, get the entry re-approved before changing it.")
