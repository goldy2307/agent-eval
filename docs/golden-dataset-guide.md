# Golden dataset guide

A **golden entry** is one approved example of correct behaviour: an input, the output a domain
expert agreed is right, and the data it depends on. The dataset lives in `golden/<agent>.json`.

## Anatomy of an entry
```json
{
  "id": "triage-014",
  "title": "CRM fails twice then recovers: retry succeeds, nothing degraded",
  "tags": ["fault-tolerance", "retry"],
  "input": {"ticket_id": "T-2"},
  "faults": {"crm_lookup": {"mode": "transient", "times": 2}},
  "expect": {"decision": "escalate", "degraded": [], "reply": {"contains": "Acme Corp"}},
  "expect_trace": {"attempts": {"crm_lookup": 3}},
  "data_deps": ["tickets:T-2", "customers:C-100"],
  "fingerprint": {"tickets:T-2": "…", "customers:C-100": "…"},
  "review": {"status": "approved", "reviewer": "support-lead", "date": "2026-12-10", "note": ""}
}
```
| Field | Meaning |
|---|---|
| `faults` | Break a tool on purpose: `transient` (fails `times` times then recovers), `outage`, `auth`, `bad_payload` |
| `expect` | Checks on the final output. A plain value means "equals"; a dict combines matchers (all must hold) |
| `expect_trace` | Checks on how tools were used: `must_call`, `must_not_call`, `attempts`, `max_tool_calls` |
| `data_deps` + `fingerprint` | Records the entry relies on and a hash of each when it was approved (see below) |
| `review` | Who approved it and when |

## Matchers
`equals` (default), `one_of`, `contains`, `contains_all`, `not_contains`, `regex`, `gte`, `lte`, `between`,
`is_null`, `length`, `similar_to`. String checks ignore case. `similar_to` is an offline word-overlap F1
score for free-text replies: `{"similar_to": {"text": "reference reply", "threshold": 0.7}}`.
Use exact checks for structured fields and `contains` / `similar_to` for wording, so cosmetic rephrasing
does not break the suite but a missing fact does.

## Review lifecycle
| Status | Effect in CI |
|---|---|
| `approved` | **Blocks the build** when it fails. Needs `reviewer` and `date`. |
| `pending` | Runs and is reported; failures are `xfail`. New entries start here. |
| `quarantined` | Known problem (spec gap, flaky source). Needs a `note` with the reason and issue link. |

Never edit an approved entry's expectation to make a failure go away. Change it only when the
domain expert agrees the *behaviour* should change, and update `review.date`.

## Adding a case
1. Snapshot a live run: `python -m evalkit add --id triage-040 --title "…" --input '{"ticket_id": "T-5"}' --tags routing`
   (add `--faults '{"kb_search": {"mode": "outage"}}'` for fault cases). It is created as **pending**.
2. Open the entry, tighten `expect` (the snapshot is only a starting point) and add reply checks.
3. Have the domain expert review it, then set `review.status` to `approved` with reviewer and date.
4. `python -m evalkit validate --strict`, then `pytest tests/ --golden`.

## Data fingerprints
Every entry is pinned to the records it read. If a record changes after approval, the stored hash no
longer matches, and any failure is labelled **DATA** instead of blaming the agent, because the approved
expectation may now be stale. After the expert confirms the new data is right, refresh the pin:
`python -m evalkit refresh-fingerprints --ids triage-002`. `validate` warns about stale pins.

## Baseline
`reports/baseline.json` records which cases passed on the last known-good run. Every report lists
**regressions** (passed in the baseline, fails now). Update it deliberately, after review:
`pytest tests/ --golden --update-baseline`.
