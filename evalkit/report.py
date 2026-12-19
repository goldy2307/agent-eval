"""Regression reports: JSON for machines, Markdown for people (and the GitHub job summary)."""
from __future__ import annotations

import json
import os
from collections import Counter
from pathlib import Path

from .runner import CaseResult


def load_baseline(path: str | Path) -> dict | None:
    p = Path(path)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def compare(results: list[CaseResult], baseline: dict | None) -> dict[str, list[str]]:
    if not baseline:
        return {"regressions": [], "fixed": [], "new": [], "removed": []}
    before = baseline.get("cases", {})
    now = {r.id: r.status for r in results}
    return {
        "regressions": sorted(i for i, s in now.items() if before.get(i) == "pass" and s != "pass"),
        "fixed": sorted(i for i, s in now.items() if before.get(i) not in (None, "pass") and s == "pass"),
        "new": sorted(i for i in now if i not in before),
        "removed": sorted(i for i in before if i not in now),
    }


def build_report(results: list[CaseResult], *, model_version: str, dataset_version: str,
                 baseline: dict | None = None) -> dict:
    blocking = [r for r in results if r.blocking]
    failed = [r for r in results if r.status != "pass"]
    tags: dict[str, dict[str, int]] = {}
    for r in results:
        for t in r.tags:
            d = tags.setdefault(t, {"total": 0, "passed": 0})
            d["total"] += 1
            d["passed"] += r.status == "pass"
    return {
        "run": {"model_version": model_version, "dataset_version": dataset_version,
                "commit": os.environ.get("GITHUB_SHA", "")[:7] or "local"},
        "summary": {
            "total": len(results), "passed": len(results) - len(failed), "failed": len(failed),
            "blocking_total": len(blocking), "blocking_failed": sum(r.status != "pass" for r in blocking),
            "labels": dict(Counter(r.classification.label for r in failed if r.classification)),
        },
        "by_tag": tags,
        "cases": [{"id": r.id, "title": r.title, "status": r.status, "blocking": r.blocking,
                   "review_status": r.review_status, "tags": r.tags,
                   "label": r.classification.label if r.classification else None,
                   "reason": r.classification.reason if r.classification else None,
                   "next_step": r.classification.next_step if r.classification else None,
                   "mismatches": [f"{m.field}: {m.message}" for m in r.mismatches]} for r in results],
        "comparison": compare(results, baseline),
    }


def to_markdown(rep: dict) -> str:
    s, run, cmp_ = rep["summary"], rep["run"], rep["comparison"]
    verdict = "FAIL" if s["blocking_failed"] else "PASS"
    out = [f"# Golden evaluation report: {verdict}", "",
           f"Model version **{run['model_version']}** · dataset **{run['dataset_version']}** · commit `{run['commit']}`", "",
           "| | |", "|---|---|",
           f"| Cases passed | {s['passed']} / {s['total']} |",
           f"| Blocking cases failed | {s['blocking_failed']} / {s['blocking_total']} |",
           f"| Failure labels | {', '.join(f'{k}: {v}' for k, v in s['labels'].items()) or 'none'} |", ""]
    failures = [c for c in rep["cases"] if c["status"] != "pass"]
    if failures:
        out += ["## Failing cases", "", "| Case | Label | Blocks CI | Why | First mismatch |", "|---|---|---|---|---|"]
        for c in failures:
            out.append(f"| `{c['id']}` | **{c['label']}** | {'yes' if c['blocking'] else 'no (' + c['review_status'] + ')'} "
                       f"| {c['reason']} | {(c['mismatches'] or [''])[0]} |")
        out += ["", "Investigate with `python -m evalkit investigate <case id>`; see docs/failure-triage-runbook.md.", ""]
    if cmp_["regressions"] or cmp_["fixed"] or cmp_["new"]:
        out += ["## Changes vs baseline", ""]
        for key, title in (("regressions", "Regressions (passed before, fail now)"), ("fixed", "Fixed"), ("new", "New cases")):
            if cmp_[key]:
                out.append(f"- **{title}:** {', '.join(f'`{i}`' for i in cmp_[key])}")
        out.append("")
    out += ["## Coverage by tag", "", "| Tag | Passed | Total |", "|---|---|---|"]
    out += [f"| {t} | {d['passed']} | {d['total']} |" for t, d in sorted(rep["by_tag"].items())]
    return "\n".join(out) + "\n"


def write_report(rep: dict, out_dir: str | Path) -> tuple[Path, Path]:
    d = Path(out_dir)
    d.mkdir(parents=True, exist_ok=True)
    j, m = d / "latest.json", d / "latest.md"
    j.write_text(json.dumps(rep, indent=2) + "\n", encoding="utf-8")
    m.write_text(to_markdown(rep), encoding="utf-8")
    return j, m


def write_baseline(rep: dict, path: str | Path) -> None:
    Path(path).write_text(json.dumps({
        "model_version": rep["run"]["model_version"], "dataset_version": rep["run"]["dataset_version"],
        "cases": {c["id"]: c["status"] for c in rep["cases"]}}, indent=2, sort_keys=True) + "\n", encoding="utf-8")
