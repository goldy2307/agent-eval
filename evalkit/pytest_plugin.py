"""pytest plugin: `pytest tests/ --golden` runs every golden entry as a test and writes a report.

Options
  --golden               run golden cases (skipped otherwise, so plain `pytest` stays fast)
  --model-version V      evaluate a specific model version instead of the agent's configured one
  --golden-dir DIR       where the golden dataset files live (default: golden)
  --report-dir DIR       where latest.json / latest.md are written (default: reports)
  --baseline FILE        known-good results to compare against (default: reports/baseline.json)
  --update-baseline      overwrite the baseline with this run (do this deliberately, after review)
"""
from __future__ import annotations

from pathlib import Path

import pytest

from .dataset import load_all
from .report import build_report, load_baseline, write_baseline, write_report
from .runner import load_factory, run_entry


def pytest_addoption(parser):
    g = parser.getgroup("golden", "golden dataset evaluation")
    g.addoption("--golden", action="store_true", help="run the golden dataset evaluation")
    g.addoption("--model-version", default=None, help="model version to evaluate")
    g.addoption("--golden-dir", default="golden", help="directory with golden dataset JSON files")
    g.addoption("--report-dir", default="reports", help="where to write the regression report")
    g.addoption("--baseline", default="reports/baseline.json", help="baseline results to compare with")
    g.addoption("--update-baseline", action="store_true", help="overwrite the baseline with this run")


def pytest_configure(config):
    config.addinivalue_line("markers", "golden: golden dataset case (runs only with --golden)")
    config._golden_results = []


def pytest_generate_tests(metafunc):
    if "golden_case" in metafunc.fixturenames:
        cases = [pytest.param((ds, e), id=f"{Path(ds.path).stem}::{e.id}")
                 for ds in load_all(metafunc.config.getoption("--golden-dir")) for e in ds.entries]
        metafunc.parametrize("golden_case", cases)


def pytest_collection_modifyitems(config, items):
    if config.getoption("--golden"):
        return
    skip = pytest.mark.skip(reason="golden evaluation is opt-in: run with --golden")
    for item in items:
        if "golden" in item.keywords:
            item.add_marker(skip)


@pytest.fixture
def run_golden(request):
    """Run one (dataset, entry) pair, record the result for the report, return it."""
    cfg = request.config

    def _run(golden_case):
        ds, entry = golden_case
        result = run_entry(entry, load_factory(ds.agent), ds.data_dir, cfg.getoption("--model-version"))
        cfg._golden_results.append((ds, result))
        return result
    return _run


def pytest_terminal_summary(terminalreporter, config):
    pairs = getattr(config, "_golden_results", [])
    if not pairs:
        return
    results = [r for _, r in pairs]
    versions = sorted({r.run.meta.get("model_version", "?") for r in results if r.run}) or [
        config.getoption("--model-version") or "unknown"]
    rep = build_report(results, model_version=", ".join(versions),
                       dataset_version=", ".join(sorted({d.version for d, _ in pairs})),
                       baseline=load_baseline(config.getoption("--baseline")))
    json_path, md_path = write_report(rep, config.getoption("--report-dir"))
    if config.getoption("--update-baseline"):
        write_baseline(rep, config.getoption("--baseline"))
    tr, s, cmp_ = terminalreporter, rep["summary"], rep["comparison"]
    tr.section("golden evaluation report")
    tr.write_line(f"model {rep['run']['model_version']} | dataset {rep['run']['dataset_version']} | "
                  f"{s['passed']}/{s['total']} passed | blocking failed: {s['blocking_failed']}/{s['blocking_total']}")
    if s["labels"]:
        tr.write_line("failure labels: " + ", ".join(f"{k}={v}" for k, v in s["labels"].items()))
    if cmp_["regressions"]:
        tr.write_line("REGRESSIONS vs baseline: " + ", ".join(cmp_["regressions"]), red=True, bold=True)
    if cmp_["fixed"]:
        tr.write_line("fixed vs baseline: " + ", ".join(cmp_["fixed"]), green=True)
    tr.write_line(f"report: {md_path}  ({json_path.name})")
