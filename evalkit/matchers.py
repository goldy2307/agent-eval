"""Matchers: how a golden entry says what a correct output looks like.

A spec is either a plain value (must be equal) or a dict of matchers that must ALL hold:

    "decision": "escalate"                              # equals
    "severity": {"gte": 6}                              # numeric bound
    "reply":    {"contains_all": ["escalated", "15 minutes"], "similar_to": {"text": "...", "threshold": 0.6}}

String comparisons are case-insensitive. `similar_to` is an offline token-overlap F1 score, a cheap,
deterministic stand-in for semantic similarity when you evaluate free-text (LLM-style) output.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Any, Callable

from .types import Mismatch

_MISSING = object()


def get_path(obj: Any, path: str) -> Any:
    cur = obj
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return _MISSING
    return cur


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower())


def token_f1(a: str, b: str) -> float:
    ta, tb = Counter(_tokens(a)), Counter(_tokens(b))
    overlap = sum((ta & tb).values())
    if not overlap:
        return 0.0
    p, r = overlap / sum(ta.values()), overlap / sum(tb.values())
    return 2 * p * r / (p + r)


def _fold(x: Any) -> Any:
    return x.lower() if isinstance(x, str) else x


def _equals(a, arg):
    return None if _fold(a) == _fold(arg) else f"expected {arg!r}, got {a!r}"


def _one_of(a, arg):
    return None if _fold(a) in [_fold(x) for x in arg] else f"expected one of {arg!r}, got {a!r}"


def _contains(a, arg):
    if isinstance(a, str):
        return None if str(arg).lower() in a.lower() else f"{a!r} does not contain {arg!r}"
    if isinstance(a, list):
        return None if arg in a else f"{a!r} does not contain {arg!r}"
    return f"cannot check 'contains' on {a!r}"


def _contains_all(a, arg):
    bad = [x for x in arg if _contains(a, x) is not None]
    return None if not bad else f"missing {bad!r} in {a!r}"


def _not_contains(a, arg):
    if a is None:
        return None
    return None if _contains(a, arg) is not None else f"{a!r} must not contain {arg!r}"


def _regex(a, arg):
    return None if isinstance(a, str) and re.search(arg, a) else f"{a!r} does not match /{arg}/"


def _num(a):
    return isinstance(a, (int, float)) and not isinstance(a, bool)


def _gte(a, arg):
    return None if _num(a) and a >= arg else f"expected >= {arg}, got {a!r}"


def _lte(a, arg):
    return None if _num(a) and a <= arg else f"expected <= {arg}, got {a!r}"


def _between(a, arg):
    return None if _num(a) and arg[0] <= a <= arg[1] else f"expected between {arg[0]} and {arg[1]}, got {a!r}"


def _similar_to(a, arg):
    if not isinstance(a, str):
        return f"cannot compare similarity of {a!r}"
    score = token_f1(a, arg["text"])
    need = arg.get("threshold", 0.6)
    return None if score >= need else f"similarity {score:.2f} below threshold {need} for {a!r}"


def _is_null(a, arg):
    return None if (a is None) == bool(arg) else f"expected {'null' if arg else 'not null'}, got {a!r}"


def _length(a, arg):
    return None if hasattr(a, "__len__") and len(a) == arg else f"expected length {arg}, got {a!r}"


MATCHERS: dict[str, Callable[[Any, Any], str | None]] = {
    "equals": _equals, "one_of": _one_of, "contains": _contains, "contains_all": _contains_all,
    "not_contains": _not_contains, "regex": _regex, "gte": _gte, "lte": _lte, "between": _between,
    "similar_to": _similar_to, "is_null": _is_null, "length": _length,
}


def is_matcher_spec(spec: Any) -> bool:
    return isinstance(spec, dict) and bool(spec) and all(k in MATCHERS for k in spec)


def validate_spec(spec: Any) -> list[str]:
    """Problems with a spec, found without running anything (used by `evalkit validate`)."""
    if not isinstance(spec, dict):
        return []
    known = [k for k in spec if k in MATCHERS]
    if known and len(known) != len(spec):
        return [f"mixes matcher keys {known} with plain keys {[k for k in spec if k not in MATCHERS]}"]
    problems = []
    for k, arg in spec.items():
        if k not in MATCHERS:
            continue
        if k == "similar_to" and not (isinstance(arg, dict) and isinstance(arg.get("text"), str)):
            problems.append("similar_to needs {'text': str, 'threshold': float}")
        if k == "between" and not (isinstance(arg, list) and len(arg) == 2):
            problems.append("between needs [low, high]")
        if k in ("one_of", "contains_all") and not isinstance(arg, list):
            problems.append(f"{k} needs a list")
        if k == "regex":
            try:
                re.compile(arg)
            except (re.error, TypeError):
                problems.append(f"invalid regex {arg!r}")
    return problems


def check_value(actual: Any, spec: Any) -> list[str]:
    if actual is _MISSING:
        return ["field is missing from the output"]
    if not is_matcher_spec(spec):
        msg = _equals(actual, spec)
        return [msg] if msg else []
    return [m for key, arg in spec.items() if (m := MATCHERS[key](actual, arg))]


def evaluate_expect(output: dict[str, Any], expect: dict[str, Any]) -> list[Mismatch]:
    out = []
    for path, spec in expect.items():
        out += [Mismatch(path, m) for m in check_value(get_path(output, path), spec)]
    return out


def evaluate_trace(tool_calls: list[dict[str, Any]], spec: dict[str, Any]) -> list[Mismatch]:
    """Expectations about HOW the agent used tools: must_call, must_not_call, attempts, max_tool_calls."""
    out: list[Mismatch] = []
    called = [c["tool"] for c in tool_calls]
    for t in spec.get("must_call", []):
        if t not in called:
            out.append(Mismatch("trace.must_call", f"expected a call to {t}, calls were {called}"))
    for t in spec.get("must_not_call", []):
        if t in called:
            out.append(Mismatch("trace.must_not_call", f"{t} must not be called, calls were {called}"))
    for t, n in spec.get("attempts", {}).items():
        got = [c["attempts"] for c in tool_calls if c["tool"] == t]
        if not got or got[0] != n:
            out.append(Mismatch(f"trace.attempts.{t}", f"expected {n} attempt(s), got {got[0] if got else 'no call'}"))
    if "max_tool_calls" in spec and len(called) > spec["max_tool_calls"]:
        out.append(Mismatch("trace.max_tool_calls", f"{len(called)} calls exceeds limit {spec['max_tool_calls']}"))
    return out
