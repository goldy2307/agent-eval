"""Meta-tests: break the system in a known way and check the failure gets the right label.

This is what makes the AGENT / TOOL / DATA labels trustworthy: each one is proven by an injected bug.
"""
import json
import shutil

import pytest

import sut.agent as agent_mod
from evalkit.dataset import load_dataset
from evalkit.runner import run_entry
from sut.agent import TriageAgent, build_agent
from sut.models import POLICIES, Policy
from sut.tools import Backends, TransientError


@pytest.fixture
def ds():
    return load_dataset("golden/triage_agent.json")


@pytest.fixture
def get(ds):
    return lambda i: next(e for e in ds.entries if e.id == i)


@pytest.fixture
def data_copy(tmp_path):
    shutil.copytree("data", tmp_path / "data")
    return tmp_path / "data"


def run(entry, factory=build_agent, data_dir="data"):
    return run_entry(entry, factory, data_dir)


def edit(data_dir, source, key, **changes):
    p = data_dir / f"{source}.json"
    raw = json.loads(p.read_text())
    if changes.get("_delete"):
        del raw["records"][key]
    else:
        raw["records"][key].update(changes)
    p.write_text(json.dumps(raw))


def test_all_shipped_cases_pass_on_the_current_code(ds):
    bad = [r.id for r in (run(e) for e in ds.entries if e.blocking) if r.status != "pass"]
    assert bad == []


# ---------------- AGENT ----------------
def test_agent_bug_is_labelled_agent(monkeypatch, get):
    monkeypatch.setitem(POLICIES, "v1", Policy("v1", escalate_at=99, queue_at=3, reopen_weight=1))
    r = run(get("triage-002"))
    assert r.status == "fail" and r.classification.label == "agent"
    assert "decision" in r.classification.evidence[0]
    assert r.classification.evidence[-1] == "suspect phase: decide"      # points at the phase that owns the field


def test_mishandling_an_injected_fault_is_an_agent_issue(get):
    """The case breaks the CRM on purpose; an agent that then auto-resolves is the one at fault."""
    def careless(faults=None, model_version=None, data_dir=None):
        real = build_agent(faults, model_version, data_dir)

        class Careless:
            def run(self, req):
                r = real.run(req)
                r.output.update(decision="auto_resolve", queue=None)
                return r
        return Careless()
    r = run(get("triage-015"), careless)
    assert r.classification.label == "agent"


def test_expected_absent_record_is_not_blamed_on_data(get):
    """triage-009 expects customer C-999 to be missing; if the agent mishandles it, that's the agent."""
    def broken(faults=None, model_version=None, data_dir=None):
        real = build_agent(faults, model_version, data_dir)

        class B:
            def run(self, req):
                r = real.run(req)
                r.output["degraded"] = []
                return r
        return B()
    assert run(get("triage-009"), broken).classification.label == "agent"


def test_agent_crash_is_labelled_agent(get):
    def crashing(**_):
        raise RuntimeError("boom")
    r = run(get("triage-001"), crashing)
    assert r.status == "error" and r.classification.label == "agent" and "boom" in r.classification.reason


# ---------------- TOOL ----------------
def test_unexpected_tool_outage_is_labelled_tool(monkeypatch, get):
    def down(self, customer_id):
        raise TransientError("crm down")
    monkeypatch.setattr(Backends, "crm_lookup", down)
    r = run(get("triage-001"))                       # case injects NO fault, so this is a real tool problem
    assert r.status == "fail" and r.classification.label == "tool"
    assert "crm_lookup" in r.classification.evidence[0]


def test_unexpected_contract_violation_is_labelled_tool(monkeypatch, get):
    monkeypatch.setattr(Backends, "kb_search", lambda self, query: {"hits": "not-a-list"})
    r = run(get("triage-001"))
    assert r.classification.label == "tool" and "contract_violation" in r.classification.evidence[0]


def test_tool_origin_exception_is_labelled_tool(get):
    def factory(**_):
        e = ConnectionError("socket closed")
        e.origin = "tool"
        raise e
    assert run(get("triage-001"), factory).classification.label == "tool"


# ---------------- DATA ----------------
def test_changed_record_is_labelled_data_not_agent(data_copy, get):
    edit(data_copy, "tickets", "T-2", priority="low", open_hours=1, reopen_count=0)
    r = run(get("triage-002"), data_dir=str(data_copy))
    assert r.status == "fail" and r.classification.label == "data"
    assert "tickets:T-2" in r.classification.reason and "refresh-fingerprints" in r.classification.next_step


def test_deleted_record_is_labelled_data(data_copy, get):
    edit(data_copy, "customers", "C-300", _delete=True)
    r = run(get("triage-001"), data_dir=str(data_copy))
    assert r.classification.label == "data"


def test_missing_record_without_fingerprint_is_still_data(data_copy, get):
    e = get("triage-001")
    e.fingerprint = {}                               # entry was never pinned
    edit(data_copy, "customers", "C-300", _delete=True)
    r = run(e, data_dir=str(data_copy))
    assert r.classification.label == "data" and "not found" in r.classification.reason


def test_data_is_checked_before_agent_when_both_changed(data_copy, monkeypatch, get):
    edit(data_copy, "tickets", "T-2", priority="low")
    monkeypatch.setitem(POLICIES, "v1", Policy("v1", 99, 3, 1))
    assert run(get("triage-002"), data_dir=str(data_copy)).classification.label == "data"


def test_passing_cases_have_no_classification(get):
    r = run(get("triage-001"))
    assert r.status == "pass" and r.classification is None


def test_expected_absent_record_failure_is_not_blamed_on_the_tool(get):
    """A 404 is the tool working correctly: it must never produce a TOOL label."""
    from sut.tools import ToolBox
    r = run(get("triage-009"))
    assert r.status == "pass"
    assert any(c["error_kind"] == "not_found" and not c["ok"] for c in r.run.tool_calls)
