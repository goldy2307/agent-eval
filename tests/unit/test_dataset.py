import copy
import json
import shutil

import pytest

from evalkit.dataset import add_entry, load_dataset, refresh_fingerprints, save_dataset, validate
from evalkit.fingerprint import ABSENT, fingerprint, stale_deps
from evalkit.schema import GoldenEntry, Review
from sut.agent import build_agent


@pytest.fixture
def ds(tmp_path):
    shutil.copytree("data", tmp_path / "data")
    shutil.copy("golden/triage_agent.json", tmp_path / "triage.json")
    d = load_dataset(tmp_path / "triage.json")
    d.data_dir = str(tmp_path / "data")
    return d


def entry(**kw):
    base = dict(id="x-1", title="t", input={"ticket_id": "T-1"}, expect={"decision": "escalate"}, tags=["a"],
                review=Review("approved", "me", "2026-01-01"))
    return GoldenEntry(**{**base, **kw})


def messages(ds_, sev=None):
    return [str(i) for i in validate(ds_) if sev is None or i.severity == sev]


def test_shipped_dataset_is_valid_and_current(ds):
    assert validate(ds) == []


def test_duplicate_ids_and_missing_fields_are_errors(ds):
    ds.entries.append(copy.deepcopy(ds.entries[0]))
    ds.entries.append(entry(id="", title=""))
    text = " ".join(messages(ds, "error"))
    assert "duplicate id" in text and "missing id" in text and "missing title" in text


def test_entry_must_check_something(ds):
    ds.entries = [entry(expect={})]
    assert any("checks nothing" in m for m in messages(ds, "error"))


def test_review_rules(ds):
    ds.entries = [entry(id="a", review=Review("approved")), entry(id="b", review=Review("quarantined", "me", "d")),
                  entry(id="c", review=Review("maybe"))]
    text = " ".join(messages(ds, "error"))
    assert "need review.reviewer" in text and "need review.note" in text and "must be one of" in text


def test_bad_matcher_and_bad_dep_are_errors(ds):
    ds.entries = [entry(expect={"severity": {"gte": 1, "wat": 2}}, data_deps=["nocolon"])]
    text = " ".join(messages(ds, "error"))
    assert "expect.severity" in text and "source:key" in text


def test_fingerprint_changes_when_record_changes_and_flags_stale(ds):
    e = next(x for x in ds.entries if x.id == "triage-002")
    assert stale_deps(ds.data_dir, e.data_deps, e.fingerprint) == []
    p = f"{ds.data_dir}/tickets.json"
    raw = json.load(open(p))
    raw["records"]["T-2"]["priority"] = "low"
    json.dump(raw, open(p, "w"))
    assert stale_deps(ds.data_dir, e.data_deps, e.fingerprint) == ["tickets:T-2"]
    assert any("fingerprint out of date" in m for m in messages(ds, "warning"))
    assert refresh_fingerprints(ds, ["triage-002"]) == ["triage-002"]
    assert stale_deps(ds.data_dir, e.data_deps, e.fingerprint) == []


def test_absent_record_has_a_stable_fingerprint(ds):
    assert fingerprint(ds.data_dir, "customers:C-999") == ABSENT


def test_add_entry_creates_a_pending_non_blocking_case(ds, tmp_path):
    run = build_agent(data_dir=ds.data_dir).run({"ticket_id": "T-11"})
    e = add_entry(ds, "triage-099", "new case", {"ticket_id": "T-11"}, run, ["routing"])
    assert e.review.status == "pending" and not e.blocking
    assert e.expect["decision"] == "route_to_queue" and "tickets:T-11" in e.data_deps
    assert e.fingerprint["tickets:T-11"] != ABSENT
    save_dataset(ds)
    assert any(x.id == "triage-099" for x in load_dataset(ds.path).entries)
    assert validate(ds) == []
