import pytest

from cortex.consolidation import decisions, resolve, review, synthesis, undo
from cortex.engine import Memory, StaleVersion


def test_no_false_conflicts_or_cross_owner_choices(tmp_path):
    m = Memory(tmp_path / "lab.sqlite")
    a = m.save("a", "I study Rust.")
    b = m.save("a", "I study Python.")
    m.save("a", "I study my password.")
    m.save("a", "I might study Python.")
    assert not review(m, "a")["pairs"]
    assert len(synthesis(m, "a")["groups"]) == 2
    with pytest.raises(ValueError):
        resolve(m, "a", a, b)
    alias = m.save("a", "I am learning Python.")
    with pytest.raises(StaleVersion):
        resolve(m, "b", b, alias)
    first = resolve(m, "a", b, alias)
    with pytest.raises(StaleVersion):
        undo(m, "b", first["token"])
    with pytest.raises(StaleVersion):
        resolve(m, "a", alias, b)
    m.delete("a", b["id"])
    assert not decisions(m, "a")
    assert alias["id"] in [r["id"] for r in m.list("a")]


def test_older_disagreement_blocks_current_summary(tmp_path):
    m = Memory(tmp_path / "history.sqlite")
    m.save("a", "I live in Rome.")
    for n in range(32):
        m.save("a", f"I enjoy puzzle {n}.")
    m.save("a", "I live in Tokyo.")
    summary = synthesis(m, "a")
    assert summary["unscanned"] == 2
    assert "Tokyo" not in summary["text"]
