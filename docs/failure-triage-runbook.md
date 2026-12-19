# Failure triage runbook

Every failing golden case is labelled with where to look first. The label comes from evidence in the
run, checked in this order (`evalkit/classify.py`):

| # | Label | Rule | Typical cause |
|---|---|---|---|
| 1 | **DATA** | A record the entry depends on changed since approval (fingerprint differs), or a lookup hit a record that should exist | Source data edited, record deleted, stale golden entry |
| 2 | **TOOL** | A tool failed or broke its contract and the case did **not** inject that fault | Backend outage, credential change, schema change, retry bug |
| 3 | **AGENT** | Tools healthy, data unchanged, output still differs from the approved expectation | Logic change, prompt or model-version change, unhandled injected fault |

DATA is checked first: if the data moved, the approved expectation cannot be trusted, so the agent
should not be blamed yet. A 404 is never a TOOL failure (the tool worked, the record is absent).
Faults a case injects on purpose are expected conditions; mishandling them is an AGENT problem.

## Steps
1. **Read the report.** In CI it is in the job summary and the `golden-report-*` artifact; locally
   `reports/latest.md`. Note the label, the first mismatch and the *suspect phase*.
2. **Reproduce one case:** `python -m evalkit investigate triage-004` prints expected vs actual output,
   the phase list, every tool call (attempts, error kind, injected or not) and the label.
   Add `--model-version v2` before the command to reproduce a candidate-model failure.
3. **Act on the label:**
   - **DATA:** diff the listed records. If the new data is correct, agree the new expectation with the
     domain expert, edit the entry, then `refresh-fingerprints`. If the data is wrong, fix the source.
   - **TOOL:** check the tool's contract in `docs/tool-contracts.md` and the evidence line
     (`crm_lookup -> transient_exhausted after 3 attempt(s)`). Fix the backend, credentials or wrapper, not the entry.
   - **AGENT:** open the suspect phase named in the report and compare with the approved expectation.
     If the new behaviour is intended, get the entry re-approved; otherwise fix the agent.
4. **Re-run** `pytest tests/ --golden` and confirm the regression list is empty.
5. **Record what you learned** in the case's `review.note` or the team playbook.

## Worked example: candidate model v2
`pytest tests/ --golden --model-version v2` fails 5 blocking cases, all labelled AGENT:
`triage-004`, `-006`, `-012` flip from `route_to_queue` to `escalate`; `-008` and `-013` change severity.
Cause: v2 weights each reopen twice as much and lowers the escalation threshold (`sut/models.py`).
Decision: not safe to ship without domain-expert sign-off on the new thresholds. Either keep v1, or approve
the new behaviour and update those five entries.
