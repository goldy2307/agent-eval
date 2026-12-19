import pytest

from evalkit.matchers import check_value, evaluate_expect, evaluate_trace, token_f1, validate_spec, _MISSING


@pytest.mark.parametrize("actual,spec,ok", [
    ("escalate", "escalate", True), ("Escalate", "escalate", True), ("x", "escalate", False),
    (6, {"gte": 6}, True), (5, {"gte": 6}, False), (5, {"lte": 5}, True), (7, {"between": [6, 8]}, True),
    (9, {"between": [6, 8]}, False), ("a b c", {"contains": "B"}, True), (["x", "y"], {"contains": "y"}, True),
    ("a b", {"contains_all": ["a", "b"]}, True), ("a", {"contains_all": ["a", "b"]}, False),
    ("hello", {"not_contains": "bye"}, True), ("bye now", {"not_contains": "bye"}, False),
    (None, {"not_contains": "bye"}, True), ("T-12", {"regex": r"^T-\d+$"}, True), ("x", {"regex": r"^\d+$"}, False),
    ("a", {"one_of": ["a", "b"]}, True), ("c", {"one_of": ["a", "b"]}, False),
    (None, {"is_null": True}, True), ("x", {"is_null": True}, False), ([], {"length": 0}, True),
    ([], [], True), (["customer"], ["customer"], True), (["kb"], ["customer"], False),
    (6, {"gte": 1, "lte": 5}, False),                                   # ALL matchers must hold
    (True, {"gte": 0}, False),                                          # bool is not a number
])
def test_check_value(actual, spec, ok):
    assert (check_value(actual, spec) == []) is ok


def test_missing_field_is_a_failure():
    assert check_value(_MISSING, "x") == ["field is missing from the output"]


def test_similar_to_scores_word_overlap():
    ref = "use the forgot password link on the login page"
    assert token_f1(ref, ref) == 1.0 and token_f1("completely different words", ref) == 0.0
    assert check_value("Use the Forgot password link on login page.", {"similar_to": {"text": ref, "threshold": 0.8}}) == []
    assert check_value("Call support", {"similar_to": {"text": ref, "threshold": 0.5}})


def test_dotted_paths_and_dict_equality():
    out = {"result": {"queue": "billing"}, "meta": {"a": 1}}
    assert evaluate_expect(out, {"result.queue": "billing", "meta": {"a": 1}}) == []
    assert evaluate_expect(out, {"result.nope": "x"})[0].message == "field is missing from the output"


@pytest.mark.parametrize("spec,problems", [
    ({"gte": 1}, 0), ({"gte": 1, "color": "red"}, 1), ({"between": [1]}, 1), ({"similar_to": "text"}, 1),
    ({"regex": "("}, 1), ({"one_of": "a"}, 1), ("plain", 0), ({"a": 1}, 0),
])
def test_validate_spec(spec, problems):
    assert len(validate_spec(spec)) == problems


CALLS = [{"tool": "ticket_lookup", "attempts": 1}, {"tool": "crm_lookup", "attempts": 3}]


def test_trace_expectations():
    assert evaluate_trace(CALLS, {"must_call": ["crm_lookup"], "must_not_call": ["kb_search"],
                                  "attempts": {"crm_lookup": 3}, "max_tool_calls": 2}) == []
    assert len(evaluate_trace(CALLS, {"must_call": ["kb_search"]})) == 1
    assert len(evaluate_trace(CALLS, {"must_not_call": ["crm_lookup"]})) == 1
    assert len(evaluate_trace(CALLS, {"attempts": {"crm_lookup": 1}})) == 1
    assert len(evaluate_trace(CALLS, {"max_tool_calls": 1})) == 1
