# Agent Eval: golden datasets and CI evaluation

![eval](https://github.com/goldy2307/agent-eval/actions/workflows/eval.yml/badge.svg)
![license](https://img.shields.io/badge/license-MIT-blue.svg)

Golden dataset entries and a CI evaluation suite for workflow agents. It runs on every code change and
every model-version change, writes a regression report, and **labels each failing case as an agent,
tool or data issue** so the right person starts looking in the right place.

**Stack:** Python · pytest · GitHub Actions (no other dependencies)
**Live:** CI runs and reports: <https://github.com/goldy2307/agent-eval/actions>

## Run locally
```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pytest tests/ --golden
```
Plain `pytest tests/` runs only the unit tests; golden evaluation is opt-in with `--golden`.
Expected: `110 passed, 1 xfailed` and a report in `reports/latest.md`.

Try the interesting part, a candidate model version:
```bash
pytest tests/ --golden --model-version v2      # fails 5 cases and lists them as regressions
python -m evalkit investigate triage-004       # (add --model-version v2 before the command) expected vs actual, tool trace, label
```

## What it demonstrates
- **Golden dataset maintenance:** 27 entries with tags, review states (approved / pending / quarantined),
  data fingerprints, an `add` command that snapshots a live run into a pending entry, and a validator
- **Automated evaluation on agent or model changes:** `pytest --golden`, a baseline, and regression reports
  (pass → fail) in JSON and Markdown, shown in the GitHub job summary
- **Failure classification (agent / tool / data):** evidence-based and proven by tests that inject a bug of each kind
- **CI for pull requests:** validate → unit tests → golden suite for the current model (blocking) and a
  candidate model (informational), with the report uploaded as an artifact
- **LLM-style output checks:** exact, bound, regex and `similar_to` matchers, plus tool-use checks
  (`must_call`, `must_not_call`, attempts)

## How a run works
```
golden/*.json ──> runner ──> agent under test ──> output + tool trace
                    │                                   │
                    │        expect / expect_trace ─────┤  matchers
                    ▼                                   ▼
              pass ─┴─ fail ──> classify: DATA? ─> TOOL? ─> AGENT? ──> report + baseline diff
```

### Failure labels
| Label | Meaning | First place to look |
|---|---|---|
| **DATA** | A record the entry depends on changed since approval (hash differs), or an expected record is missing | The data, and whether the golden entry is now stale |
| **TOOL** | A tool failed or broke its contract and the case did not inject that fault | The tool, its backend, credentials, retry handling |
| **AGENT** | Tools healthy, data unchanged, output still wrong | The agent logic, prompt or model version; the report names the suspect phase |

The runbook is in [docs/failure-triage-runbook.md](docs/failure-triage-runbook.md).

## The agent under test
`sut/` is a compact ticket-triage agent (intake → gather → analyze → decide → respond) with mock
CRM / ticketing / knowledge-base tools, JSON data in `data/`, and two **model versions** (`v1` current,
`v2` candidate, in `sut/models.py`) that deliberately behave differently on borderline tickets.
Switch the active version by editing `agent_config.json`. Tool contracts and workflow steps are in
[docs/tool-contracts.md](docs/tool-contracts.md).

## Commands
| Command | Purpose |
|---|---|
| `pytest tests/ --golden` | Run unit tests and every golden entry; write `reports/latest.{json,md}` |
| `pytest tests/ --golden --model-version v2` | Evaluate another model version |
| `pytest tests/ --golden --update-baseline` | Save this run as the baseline (do this after review) |
| `python -m evalkit validate --strict` | Check schema, review state and stale data fingerprints |
| `python -m evalkit run` | Same evaluation without pytest; exits 1 on blocking failures |
| `python -m evalkit investigate <id>` | Full evidence for one case |
| `python -m evalkit add --id … --title … --input '{…}'` | New **pending** entry from a live run |
| `python -m evalkit refresh-fingerprints --ids <id>` | Re-pin an entry to current data after review |
| `python -m evalkit stats` | Dataset size, review states, tag coverage |

## CI workflow
`.github/workflows/eval.yml` runs on every pull request, every push to `main`, and on demand:
1. **unit:** `evalkit validate --strict` and `pytest tests/`
2. **golden (current):** `pytest tests/ --golden`, **blocking**. Editing `agent_config.json` to bump the
   model version is therefore checked on the pull request itself
3. **golden (candidate-v2):** the same suite against the candidate model, **non-blocking**, so a pull
   request shows what a model upgrade would break before anyone commits to it

Each job writes the regression report to the job summary and uploads `reports/<job>/` as an artifact.
To make the current job a required check, enable branch protection on `main` and require `golden (current)`.

## Using it with your own agent
1. Write an adapter: a function `build_agent(faults, model_version, data_dir)` returning an object with
   `run(request) -> evalkit.types.AgentRun` (output dict, tool-call trace, phases, records read).
2. Point a golden file at it: `{"agent": "your_pkg.module:build_agent", "data_dir": "data", "entries": [...]}`.
3. Keep data as `<data_dir>/<source>.json` shaped `{"records": {"<key>": {...}}}` to get fingerprinting.
   Tag adapter exceptions with `.origin = "tool"` or `"data"` if they come from there.

## Layout
```
evalkit/    matchers, runner, classifier, fingerprints, dataset tools, reports, CLI, pytest plugin
sut/        agent under test: tools with retry and fault injection, model versions
data/       versioned source data (tickets, customers, knowledge base)
golden/     golden dataset (one JSON file per agent)
reports/    baseline.json (tracked); latest.* are generated
docs/       dataset guide, triage runbook, tool contracts
tests/      unit tests, meta-tests that inject faults, and the golden test (`--golden`)
```

## License
MIT. See [LICENSE](LICENSE).
