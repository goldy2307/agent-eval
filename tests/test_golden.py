"""One pytest case per golden entry. Opt in with:  pytest tests/ --golden

approved entries block CI when they fail; pending / quarantined ones are reported but marked xfail.
Every failure message starts with [AGENT], [TOOL] or [DATA] so you know where to look first.
"""
import pytest


@pytest.mark.golden
def test_golden_case(golden_case, run_golden):
    result = run_golden(golden_case)
    if result.status == "pass":
        return
    if not result.blocking:
        pytest.xfail(result.failure_message())
    pytest.fail(result.failure_message(), pytrace=False)
