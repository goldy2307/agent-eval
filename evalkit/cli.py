"""python -m evalkit <command>

  validate [--strict]            check the golden dataset (schema, review state, stale fingerprints)
  run [--model-version V]        run the golden suite without pytest and print the report
  investigate <case id>          full evidence for one case: expected vs actual, tool trace, label
  stats                          dataset size, review states and tag coverage
  add --id ID --title T --input JSON [--tags a,b] [--faults JSON]
                                 snapshot a live run into a PENDING entry for expert review
  refresh-fingerprints [--ids ..]  re-pin entries to the current data (only after review!)
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter

from .dataset import add_entry, load_all, refresh_fingerprints, save_dataset, validate
from .report import build_report, load_baseline, to_markdown, write_baseline, write_report
from .runner import load_factory, run_dataset, run_entry


def _datasets(a):
    ds = load_all(a.golden_dir)
    if not ds:
        sys.exit(f"no golden datasets found in {a.golden_dir}/")
    return ds


def cmd_validate(a) -> int:
    errors = warnings = 0
    for ds in _datasets(a):
        for i in validate(ds):
            print(f"{ds.path}: {i}")
            errors += i.severity == "error"
            warnings += i.severity == "warning"
    print(f"{errors} error(s), {warnings} warning(s)")
    return 1 if errors or (a.strict and warnings) else 0


def cmd_run(a) -> int:
    results, ver = [], set()
    for ds in _datasets(a):
        results += run_dataset(ds, a.model_version)
        ver.add(ds.version)
    versions = sorted({r.run.meta.get("model_version", "?") for r in results if r.run})
    rep = build_report(results, model_version=", ".join(versions) or (a.model_version or "unknown"),
                       dataset_version=", ".join(sorted(ver)), baseline=load_baseline(a.baseline))
    write_report(rep, a.report_dir)
    if a.update_baseline:
        write_baseline(rep, a.baseline)
    print(to_markdown(rep))
    return 1 if rep["summary"]["blocking_failed"] else 0


def cmd_investigate(a) -> int:
    for ds in _datasets(a):
        entry = next((e for e in ds.entries if e.id == a.case_id), None)
        if not entry:
            continue
        res = run_entry(entry, load_factory(ds.agent), ds.data_dir, a.model_version)
        print(f"{entry.id}: {entry.title}\nreview: {entry.review.status}   tags: {', '.join(entry.tags)}")
        print(f"input:  {json.dumps(entry.input)}\nfaults: {json.dumps(entry.faults)}")
        print(f"status: {res.status.upper()}")
        print("\nexpected:", json.dumps(entry.expect, indent=2))
        if res.run:
            print("\nactual output:", json.dumps(res.run.output, indent=2))
            print("\nphases:", " -> ".join(res.run.phases))
            print("tool calls:")
            for c in res.run.tool_calls:
                print(f"  {c['tool']:14} ok={c['ok']!s:5} attempts={c['attempts']} error={c['error_kind']} injected={c['injected']}")
        if res.status != "pass":
            print("\n" + res.failure_message())
        else:
            print("\nThis case passes with the current code, data and model version.")
        return 0
    sys.exit(f"no case with id {a.case_id!r}")


def cmd_stats(a) -> int:
    for ds in _datasets(a):
        print(f"{ds.path}: dataset {ds.version}, agent {ds.agent}, {len(ds.entries)} entries")
        print("  review:", dict(Counter(e.review.status for e in ds.entries)))
        tags = Counter(t for e in ds.entries for t in e.tags)
        print("  tags:  ", ", ".join(f"{t}={n}" for t, n in sorted(tags.items())))
    return 0


def cmd_add(a) -> int:
    ds = _datasets(a)[0]
    req = json.loads(a.input)
    faults = json.loads(a.faults) if a.faults else {}
    from .runner import load_factory as lf
    run = lf(ds.agent)(faults=faults, model_version=a.model_version, data_dir=ds.data_dir).run(req)
    e = add_entry(ds, a.id, a.title, req, run, [t for t in (a.tags or "").split(",") if t], faults)
    save_dataset(ds)
    print(f"added {e.id} as PENDING to {ds.path}; it does not block CI until a reviewer approves it.")
    print(json.dumps(e.expect, indent=2))
    return 0


def cmd_refresh(a) -> int:
    changed = []
    for ds in _datasets(a):
        c = refresh_fingerprints(ds, a.ids)
        if c:
            save_dataset(ds)
        changed += c
    print(f"updated fingerprints for: {', '.join(changed) or 'nothing (already current)'}")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="evalkit", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--golden-dir", default="golden")
    p.add_argument("--model-version", default=None)
    sub = p.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("validate"); v.add_argument("--strict", action="store_true"); v.set_defaults(fn=cmd_validate)
    r = sub.add_parser("run"); r.add_argument("--report-dir", default="reports")
    r.add_argument("--baseline", default="reports/baseline.json"); r.add_argument("--update-baseline", action="store_true")
    r.set_defaults(fn=cmd_run)
    i = sub.add_parser("investigate"); i.add_argument("case_id"); i.set_defaults(fn=cmd_investigate)
    sub.add_parser("stats").set_defaults(fn=cmd_stats)
    ad = sub.add_parser("add"); ad.add_argument("--id", required=True); ad.add_argument("--title", required=True)
    ad.add_argument("--input", required=True); ad.add_argument("--tags"); ad.add_argument("--faults"); ad.set_defaults(fn=cmd_add)
    rf = sub.add_parser("refresh-fingerprints"); rf.add_argument("--ids", nargs="*"); rf.set_defaults(fn=cmd_refresh)
    a = p.parse_args(argv)
    return a.fn(a)
