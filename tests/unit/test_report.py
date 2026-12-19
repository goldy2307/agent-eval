from evalkit.report import build_report, compare, to_markdown, write_baseline, load_baseline, write_report
from evalkit.runner import CaseResult
from evalkit.types import Classification, Mismatch


def res(id, status, blocking=True, label=None, tags=("t",)):
    cls = Classification(label, "why", [], "do x") if label else None
    return CaseResult(id, id, status, blocking, "approved" if blocking else "pending", list(tags),
                      [Mismatch("decision", "expected a, got b")] if status != "pass" else [], None, cls)


BASE = {"cases": {"a": "pass", "b": "pass", "c": "fail", "gone": "pass"}}


def test_compare_finds_regressions_fixes_new_and_removed():
    c = compare([res("a", "pass"), res("b", "fail", label="agent"), res("c", "pass"), res("d", "pass")], BASE)
    assert c == {"regressions": ["b"], "fixed": ["c"], "new": ["d"], "removed": ["gone"]}


def test_compare_without_baseline_is_empty():
    assert compare([res("a", "pass")], None)["regressions"] == []


def test_summary_counts_and_labels():
    rep = build_report([res("a", "pass"), res("b", "fail", label="tool"), res("c", "fail", blocking=False, label="data")],
                       model_version="v1", dataset_version="1")
    s = rep["summary"]
    assert (s["total"], s["passed"], s["failed"], s["blocking_total"], s["blocking_failed"]) == (3, 1, 2, 2, 1)
    assert s["labels"] == {"tool": 1, "data": 1}
    assert rep["by_tag"]["t"] == {"total": 3, "passed": 1}


def test_markdown_verdict_follows_blocking_failures_only():
    ok = build_report([res("a", "pass"), res("b", "fail", blocking=False, label="agent")], model_version="v1", dataset_version="1")
    bad = build_report([res("a", "fail", label="agent")], model_version="v1", dataset_version="1")
    assert "report: PASS" in to_markdown(ok) and "no (pending)" in to_markdown(ok)
    assert "report: FAIL" in to_markdown(bad)


def test_baseline_round_trip(tmp_path):
    rep = build_report([res("a", "pass"), res("b", "fail", label="agent")], model_version="v1", dataset_version="1")
    write_baseline(rep, tmp_path / "b.json")
    assert load_baseline(tmp_path / "b.json")["cases"] == {"a": "pass", "b": "fail"}
    assert load_baseline(tmp_path / "missing.json") is None
    j, m = write_report(rep, tmp_path / "out")
    assert j.exists() and m.read_text().startswith("# Golden evaluation report")
