import pytest

from benchmarks.hallucinations import CASES, check_span, evaluate, generate, grade
from benchmarks.load import run


def test_generator_and_closed_answers():
    report = evaluate()
    for result in report.values():
        assert (
            sum(result["scores"].values())
            == sum(result["span_checked_scores"].values())
            == len(CASES)
        )
        assert result["verified_scores"].get("unsupported", 0) == 0
        assert result["verified_scores"]["abstained"] == result["unknown_cases"]
        assert result["verified_scores"].get("grounded", 0) >= result[
            "span_checked_scores"
        ].get("grounded", 0)
        assert 0 <= result["unsupported_on_unknown"] <= 1
        assert all(
            "I live in Rome." not in row["context"] for row in result["examples"]
        )
    assert grade("UNKNOWN", None, None, None, "") == "abstained"
    assert grade("Rome", "Lima", "I live in Lima.", "Rome", "") == "stale"
    assert (
        grade("Lima", "Lima", "I live in Lima.", None, "") == "correct_without_evidence"
    )
    assert grade("Rome", None, None, None, "I live in Rome.") == "unsupported"
    assert check_span("Li", "I live in Lima.") == "UNKNOWN"
    assert check_span("Milo", "My dog's name is Milo.") == "Milo"
    assert check_span("York City", "New York\nCity hall") == "UNKNOWN"
    with pytest.raises(ValueError):
        generate("test", 0)
    with pytest.raises(ValueError):
        generate("test " * 600)


def test_mixed_loopback_load():
    result = run(10, 25, 3)
    assert result["responses"] == {"200": 25}
    assert result["write_requests"] == 2
    assert 0 < result["p50_ms"] <= result["p95_ms"] <= result["p99_ms"]
    with pytest.raises(ValueError):
        run(10, 0, 1)
