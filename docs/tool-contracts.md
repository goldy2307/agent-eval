# Tool contracts and workflow steps

The agent never calls a backend directly. Every call goes through `ToolBox.call` (`sut/tools.py`).

## Behaviour common to all tools
| Concern | Contract |
|---|---|
| Retry | `TransientError` (timeouts, 503) is retried up to **3 attempts**; `AuthError` and `NotFoundError` are **never** retried |
| Failure handling | `call` never raises. It returns `ToolResult(ok=False, error_kind=…)`; the agent must check `ok` |
| Error kinds | `transient_exhausted`, `auth`, `not_found`, `contract_violation`, `unexpected` |
| Validation | A successful payload missing a required field becomes `contract_violation` and is treated as a failure |
| Tracing | Each call appends `{tool, args, ok, attempts, error_kind, injected, reads}` to the trace |

## Tools
| Tool | Input | Required output fields | Reads |
|---|---|---|---|
| `ticket_lookup` | `ticket_id: str` | `ticket_id`, `customer_id`, `subject`, `priority`, `open_hours`, `reopen_count` | `tickets:<id>` |
| `crm_lookup` | `customer_id: str` | `customer_id`, `name`, `tier` | `customers:<id>` |
| `kb_search` | `query: str` | `hits: list` of `{id, answer, matches}` | knowledge base |

## Workflow steps (agent phases)
1. **intake** validate the request. No `ticket_id` → `reject / invalid_request`, no tool calls.
2. **gather** `ticket_lookup`, then `crm_lookup` and `kb_search`.
   Unknown ticket → `reject / ticket_not_found`. Ticket system unavailable → escalate, `degraded: ["ticket"]`.
   CRM unavailable → continue, `degraded: ["customer"]`. KB unavailable → continue, `degraded: ["kb"]`.
3. **analyze** classify the category and compute severity under the active model version.
4. **decide** customer degraded **or** severity ≥ escalate threshold → `escalate`; severity ≥ queue threshold
   **or** no KB answer → `route_to_queue`; otherwise `auto_resolve`.
   Rule: **never auto-resolve on incomplete information.**
5. **respond** compose the reply and SLA (15 min enterprise, 60 min otherwise, for escalations).

## Fault modes available to golden entries
`transient` (`times: n`), `outage`, `auth`, `bad_payload` (drops required fields).
