import pytest
from fake_openai import BROAD, GOOD

from outer_loop.improver.candidates import propose_own_rule
from outer_loop.release import testing
from outer_loop.release.approval import approve, rollback
from outer_loop.release.gate import BETTER, CHEAPER, judge
from outer_loop.release.monitoring import monitor
from outer_loop.release.testing import run_test_stage
from research_agent.errors import NotAllowedError
from research_agent.version import Version


def failed_rules(result: dict, name: str) -> set[str]:
    return {rule["rule"] for rule in result["results"][name]["rules"] if not rule["passed"]}


def test_from_candidate_to_live_and_back(make_workspace):
    work = make_workspace()
    propose_own_rule(work, "v1", GOOD, "me")

    with pytest.raises(NotAllowedError, match="has not passed the check"):
        run_test_stage(work, "final", ["v2"], "v1")
    assert run_test_stage(work, "check", ["v2"], "v1")["results"]["v2"]["passed"]
    with pytest.raises(NotAllowedError, match="not passed the final"):
        approve(work.store, "v2", "me", work.traces.all())
    assert run_test_stage(work, "final", ["v2"], "v1")["results"]["v2"]["passed"]
    with pytest.raises(NotAllowedError, match="--by"):
        approve(work.store, "v2", " ", work.traces.all())

    approve(work.store, "v2", "me", work.traces.all())
    assert work.store.live() == "v2"
    assert monitor(work, "v2")["results"]["v2"]["stale"]
    assert rollback(work.store, "me", "stale") == "v1" == work.store.live()
    with pytest.raises(NotAllowedError, match="nothing to roll back"):
        rollback(work.store, "me", "too far")


def test_a_broad_lesson_is_rejected(make_workspace):
    work = make_workspace()
    propose_own_rule(work, "v1", BROAD, "me")
    result = run_test_stage(work, "check", ["v2"], "v1")
    assert {"nothing broken", "no group got worse"} <= failed_rules(result, "v2")


def test_an_expensive_lesson_is_rejected(make_workspace):
    work = make_workspace(tokens_with_lesson=5000)
    propose_own_rule(work, "v1", GOOD, "me")
    assert failed_rules(run_test_stage(work, "check", ["v2"], "v1"), "v2") == {"cost"}


def test_a_failed_final_counts_for_good(make_workspace, monkeypatch):
    work = make_workspace()
    propose_own_rule(work, "v1", GOOD, "me")
    run_test_stage(work, "check", ["v2"], "v1")
    with monkeypatch.context() as stricter:
        stricter.setitem(BETTER, "max_cost", 0.1)
        run_test_stage(work, "final", ["v2"], "v1")
    with pytest.raises(NotAllowedError, match="second try"):
        run_test_stage(work, "final", ["v2"], "v1")
    with pytest.raises(NotAllowedError, match="failed a final"):
        approve(work.store, "v2", "me", work.traces.all())


def test_a_version_keeps_its_goal(make_workspace):
    work = make_workspace()
    propose_own_rule(work, "v1", GOOD, "me")
    run_test_stage(work, "check", ["v2"], "v1")
    with pytest.raises(NotAllowedError, match="second chance"):
        run_test_stage(work, "check", ["v2"], "v1", goal="cheaper")


def test_datasets_wear_out(make_workspace, monkeypatch):
    monkeypatch.setattr(testing, "MAX_CANDIDATES_PER_CHECK_SET", 1)
    work = make_workspace()
    for lesson in (GOOD, GOOD + " twice"):
        propose_own_rule(work, "v1", lesson, "me")
    for number, name in enumerate(["v2", "v3"], 1):
        assert run_test_stage(work, "check", [name], "v1")["dataset"] == f"check-{number}"
        assert run_test_stage(work, "final", [name], "v1")["dataset"] == f"final-{number}"


def test_an_edited_version_is_refused(make_workspace):
    store = make_workspace().store
    path = store.folder / "v1.json"
    path.write_text(path.read_text().replace('"medium"', '"high"'))
    with pytest.raises(NotAllowedError, match="edited"):
        store.get("v1")


# The two goals


def rows(right_answers: list[int], usd: float = 1.0) -> list[dict]:
    """One question for each number, which says how many of its three tries are right."""

    def make_try(right: bool) -> dict:
        return {"right": right, "usd": usd, "seconds": 1, "memories": 0, "calls": []}

    return [
        {"group": "g", "question": str(i), "tries": [make_try(n < count) for n in range(3)]}
        for i, count in enumerate(right_answers)
    ]


def failed(new_rows: list[dict], limits: dict, old_rows: list[dict] | None = None) -> set[str]:
    old_rows = old_rows or rows([3] * 20)
    verdict = judge(Version(), Version(effort="low"), old_rows, new_rows, limits)
    return {rule["rule"] for rule in verdict if not rule["passed"]}


def test_no_change_is_not_an_improvement():
    same = rows([3, 0] * 5)
    assert failed(same, BETTER, old_rows=same) == {"more right answers", "gain is not luck"}


def test_a_good_agent_can_improve_by_getting_cheaper():
    half_price = rows([3] * 20, usd=0.5)
    assert "more right answers" in failed(half_price, BETTER)
    assert failed(half_price, CHEAPER) == set()


def test_cheaper_has_limits():
    assert failed(rows([3] * 20, usd=0.95), CHEAPER) == {"cost"}
    assert "saving is not luck" in failed(rows([3] * 20), CHEAPER)
    assert failed(rows([2] + [3] * 19, usd=0.5), CHEAPER) == set()
    lost_a_question = failed(rows([0] + [3] * 19, usd=0.5), CHEAPER)
    assert {"as many right answers", "no hidden loss", "nothing broken"} <= lost_a_question
