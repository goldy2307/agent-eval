"""End-to-end: the real CLI and the real `pytest --golden` run, in subprocesses."""
import json
import subprocess
import sys

import pytest


def sh(*args, cwd="."):
    return subprocess.run([sys.executable, *args], capture_output=True, text=True, cwd=cwd)


def test_cli_validate_passes_on_shipped_dataset():
    r = sh("-m", "evalkit", "validate", "--strict")
    assert r.returncode == 0 and "0 error(s), 0 warning(s)" in r.stdout


def test_cli_run_current_model_passes_and_writes_report(tmp_path):
    r = sh("-m", "evalkit", "run", "--report-dir", str(tmp_path))
    assert r.returncode == 0 and "report: PASS" in r.stdout
    rep = json.loads((tmp_path / "latest.json").read_text())
    assert rep["summary"]["blocking_failed"] == 0 and rep["comparison"]["regressions"] == []


def test_cli_run_candidate_model_fails_with_regressions(tmp_path):
    r = sh("-m", "evalkit", "--model-version", "v2", "run", "--report-dir", str(tmp_path))
    assert r.returncode == 1 and "report: FAIL" in r.stdout
    rep = json.loads((tmp_path / "latest.json").read_text())
    assert set(rep["comparison"]["regressions"]) >= {"triage-004", "triage-006", "triage-012"}
    assert rep["run"]["model_version"] == "v2"


def test_cli_investigate_shows_expected_actual_and_trace():
    r = sh("-m", "evalkit", "--model-version", "v2", "investigate", "triage-004")
    assert "FAIL" in r.stdout and "expected" in r.stdout and "[AGENT]" in r.stdout and "ticket_lookup" in r.stdout
    assert "passes" in sh("-m", "evalkit", "investigate", "triage-004").stdout
    assert sh("-m", "evalkit", "investigate", "nope").returncode != 0


def test_cli_stats_lists_review_states():
    assert "approved" in sh("-m", "evalkit", "stats").stdout


def test_golden_tests_are_skipped_without_the_flag():
    r = sh("-m", "pytest", "tests/test_golden.py", "-q", "-p", "no:cacheprovider")
    assert "skipped" in r.stdout and "opt-in" in r.stdout and r.returncode == 0


def test_pytest_golden_passes_and_writes_reports(tmp_path):
    r = sh("-m", "pytest", "tests/test_golden.py", "--golden", "-q", "--report-dir", str(tmp_path), "-p", "no:cacheprovider")
    assert r.returncode == 0, r.stdout
    assert "golden evaluation report" in r.stdout and "26 passed, 1 xfailed" in r.stdout
    assert (tmp_path / "latest.md").exists()


def test_pytest_golden_fails_on_candidate_model_and_names_the_label(tmp_path):
    r = sh("-m", "pytest", "tests/test_golden.py", "--golden", "-q", "--model-version", "v2",
           "--report-dir", str(tmp_path), "-p", "no:cacheprovider")
    assert r.returncode == 1
    assert "[AGENT] triage-004" in r.stdout and "REGRESSIONS vs baseline" in r.stdout


def test_cli_add_creates_pending_entry_without_touching_the_original(tmp_path):
    import shutil
    shutil.copytree("golden", tmp_path / "golden")
    r = sh("-m", "evalkit", "--golden-dir", str(tmp_path / "golden"), "add", "--id", "triage-090",
           "--title", "new", "--input", '{"ticket_id": "T-11"}', "--tags", "routing")
    assert r.returncode == 0 and "PENDING" in r.stdout
    added = json.loads((tmp_path / "golden" / "triage_agent.json").read_text())["entries"][-1]
    assert added["id"] == "triage-090" and added["review"]["status"] == "pending"
    assert "triage-090" not in open("golden/triage_agent.json").read()
