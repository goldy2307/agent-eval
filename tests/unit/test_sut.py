"""The agent under test and its tool layer behave as documented in docs/tool-contracts.md."""
import pytest

from sut.agent import build_agent
from sut.tools import Backends, ToolBox


@pytest.fixture
def backends():
    return Backends("data")


def run(tid, faults=None, version="v1"):
    return build_agent(faults, version).run({"ticket_id": tid})


def test_transient_failure_is_retried_until_success(backends):
    tb = ToolBox(backends, {"crm_lookup": {"mode": "transient", "times": 2}})
    r = tb.call("crm_lookup", customer_id="C-100")
    assert r.ok and r.attempts == 3 and tb.trace[0]["injected"]


def test_transient_failure_gives_up_after_three_attempts(backends):
    r = ToolBox(backends, {"crm_lookup": {"mode": "outage"}}).call("crm_lookup", customer_id="C-100")
    assert not r.ok and r.error_kind == "transient_exhausted" and r.attempts == 3


def test_auth_and_not_found_are_never_retried(backends):
    assert ToolBox(backends, {"crm_lookup": {"mode": "auth"}}).call("crm_lookup", customer_id="C-100").attempts == 1
    r = ToolBox(backends).call("crm_lookup", customer_id="C-NOPE")
    assert r.error_kind == "not_found" and r.attempts == 1


def test_contract_violation_is_reported_not_returned(backends):
    r = ToolBox(backends, {"crm_lookup": {"mode": "bad_payload"}}).call("crm_lookup", customer_id="C-100")
    assert not r.ok and r.error_kind == "contract_violation"


def test_trace_records_what_each_call_read(backends):
    tb = ToolBox(backends)
    tb.call("ticket_lookup", ticket_id="T-1")
    assert tb.trace[0]["reads"] == "tickets:T-1" and tb.trace[0]["injected"] is False


def test_model_versions_differ_on_borderline_tickets():
    assert run("T-4", version="v1").output["decision"] == "route_to_queue"
    assert run("T-4", version="v2").output["decision"] == "escalate"


def test_unknown_model_version_is_an_error():
    with pytest.raises(ValueError, match="unknown model version"):
        build_agent(model_version="v99")


def test_never_auto_resolves_when_customer_unavailable():
    out = run("T-1", {"crm_lookup": {"mode": "outage"}}).output
    assert out["decision"] == "escalate" and out["degraded"] == ["customer"]


def test_default_model_version_comes_from_agent_config():
    assert build_agent().run({"ticket_id": "T-1"}).meta["model_version"] == "v1"
