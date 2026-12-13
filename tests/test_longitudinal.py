import pytest

from benchmarks.longitudinal import baseline, evaluate


def test_baseline_and_denominators():
    assert baseline([], "Where do I live?") is None
    report = evaluate(2, 2, 1)
    assert report["answerable"] == 6
    assert report["scores"]["append_only"]["stale"] == 2
    for mode, row in report["scores"].items():
        assert row["false_answers"] + row["abstained"] == 2
        if mode not in ("append_only", "last_three"):
            assert row["stale"] == 0
    metrics = report["minilm_input_estimate"]
    assert (
        metrics["estimated_savings"]
        == (metrics["full_history_tokens"] - metrics["hybrid_tokens"]) / 1e6
    )
    assert report["hybrid_load"]["requests"] == 100


@pytest.mark.parametrize(
    "args", [(0, 2, 0), (2, 0, 0), (1, 1, -1), (1, 1, float("nan"))]
)
def test_invalid_controls(args):
    with pytest.raises(ValueError):
        evaluate(*args)
