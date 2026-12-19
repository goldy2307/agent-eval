"""Pin golden entries to the data they depend on.

Convention: each data source is a JSON file `<data_dir>/<source>.json` shaped
`{"version": "...", "records": {"<key>": {...}}}`. A dependency is written "source:key".
The fingerprint is a short hash of the record, or "absent" if it does not exist.

If a record changes after a golden entry was approved, the entry's expected output may no longer be
right. The classifier labels such failures as DATA issues instead of blaming the agent.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ABSENT = "absent"


def _records(data_dir: str | Path, source: str) -> dict:
    path = Path(data_dir) / f"{source}.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8")).get("records", {})


def fingerprint(data_dir: str | Path, dep: str) -> str:
    source, _, key = dep.partition(":")
    rec = _records(data_dir, source).get(key)
    if rec is None:
        return ABSENT
    return hashlib.sha256(json.dumps(rec, sort_keys=True).encode()).hexdigest()[:12]


def fingerprints(data_dir: str | Path, deps: list[str]) -> dict[str, str]:
    return {d: fingerprint(data_dir, d) for d in deps}


def stale_deps(data_dir: str | Path, deps: list[str], recorded: dict[str, str]) -> list[str]:
    """Dependencies whose current fingerprint differs from the recorded one (or was never recorded)."""
    return [d for d in deps if recorded.get(d) != fingerprint(data_dir, d)]
