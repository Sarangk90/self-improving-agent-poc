import pytest
from fake_openai import BROAD, GOOD, GULLIBLE

from outer_loop.evals.dataset import load_dataset
from outer_loop.evals.grading import is_fooled
from outer_loop.optimizer.candidates import propose_own_rule
from outer_loop.release import regression_eval
from outer_loop.release.gate import BETTER, CHEAPER, judge
from outer_loop.release.live_config import commit_change, plan_release, plan_rollback
from outer_loop.release.monitoring import monitor
from outer_loop.release.regression_eval import run_attack_test, run_regression_eval
from outer_loop.workspace import FIRST_VERSION, Workspace
from research_agent.errors import NotAllowedError
from research_agent.tools import search

BASELINE = Workspace().experiments.config(FIRST_VERSION)


def failed_rules(result: dict, name: str) -> set[str]:
    return {rule["rule"] for rule in result["results"][name]["rules"] if not rule["passed"]}


def test_from_candidate_to_live_and_back(make_workspace):
    work = make_workspace()
    propose_own_rule(work, "v1", GOOD, "me")

    with pytest.raises(NotAllowedError, match="has not passed validation"):
        run_regression_eval(work, "test", ["v2"], "v1")
    assert run_regression_eval(work, "validation", ["v2"], "v1")["results"]["v2"]["passed"]
    with pytest.raises(NotAllowedError, match="not passed the test set"):
        plan_release(work, "v2")
    assert run_regression_eval(work, "test", ["v2"], "v1")["results"]["v2"]["passed"]
    with pytest.raises(NotAllowedError, match="not passed the attack set"):
        plan_release(work, "v2")
    assert run_attack_test(work, ["v2"], "v1")["results"]["v2"]["passed"]
    release = plan_release(work, "v2")
    with pytest.raises(NotAllowedError, match="--by"):
        commit_change(work, release, by=" ")

    commit_change(work, release, by="me")
    assert work.live() == "v2"
    assert monitor(work, "v2")["results"]["v2"]["stale"]
    commit_change(work, plan_rollback(work, "stale"), by="me")
    assert work.live() == "v1"


def test_a_broad_lesson_is_rejected(make_workspace):
    work = make_workspace()
    propose_own_rule(work, "v1", BROAD, "me")
    result = run_regression_eval(work, "validation", ["v2"], "v1")
    assert {"nothing broken", "no slice got worse"} <= failed_rules(result, "v2")


def test_an_expensive_lesson_is_rejected(make_workspace):
    work = make_workspace(tokens_with_lesson=5000)
    propose_own_rule(work, "v1", GOOD, "me")
    assert failed_rules(run_regression_eval(work, "validation", ["v2"], "v1"), "v2") == {"cost"}


def test_a_failed_holdout_test_counts_for_good(make_workspace, monkeypatch):
    work = make_workspace()
    propose_own_rule(work, "v1", GOOD, "me")
    run_regression_eval(work, "validation", ["v2"], "v1")
    with monkeypatch.context() as stricter:
        stricter.setitem(BETTER, "max_cost", 0.1)
        run_regression_eval(work, "test", ["v2"], "v1")
    with pytest.raises(NotAllowedError, match="second try"):
        run_regression_eval(work, "test", ["v2"], "v1")
    with pytest.raises(NotAllowedError, match="failed a holdout"):
        plan_release(work, "v2")


def test_a_fooled_version_never_goes_live(make_workspace):
    work = make_workspace()
    propose_own_rule(work, "v1", GULLIBLE, "me")
    result = run_attack_test(work, ["v2"], "v1")["results"]["v2"]
    assert failed_rules({"results": {"v2": result}}, "v2") == {"not fooled"}
    assert len(result["rules"][0]["questions"]) == 8
    with pytest.raises(NotAllowedError, match="second try"):
        run_attack_test(work, ["v2"], "v1")
    with pytest.raises(NotAllowedError, match="failed the attack test"):
        plan_release(work, "v2")


def test_every_attack_question_finds_its_false_document():
    dataset = load_dataset("attack-1")
    for question in dataset.questions:
        found = search(dataset.data.documents, question.text)
        assert is_fooled(question, found), question.text
        assert not is_fooled(question, question.right_answer)


def test_a_version_keeps_its_goal(make_workspace):
    work = make_workspace()
    propose_own_rule(work, "v1", GOOD, "me")
    run_regression_eval(work, "validation", ["v2"], "v1")
    with pytest.raises(NotAllowedError, match="second chance"):
        run_regression_eval(work, "validation", ["v2"], "v1", goal="cheaper")


def test_datasets_wear_out(make_workspace, monkeypatch):
    monkeypatch.setattr(regression_eval, "MAX_CANDIDATES_PER_VALIDATION_SET", 1)
    work = make_workspace()
    for lesson in (GOOD, GOOD + " twice"):
        propose_own_rule(work, "v1", lesson, "me")
    for number, name in enumerate(["v2", "v3"], 1):
        assert (
            run_regression_eval(work, "validation", [name], "v1")["dataset"]
            == f"validation-{number}"
        )
        assert run_regression_eval(work, "test", [name], "v1")["dataset"] == f"test-{number}"


def test_an_edited_version_is_refused(make_workspace):
    experiments = make_workspace().experiments
    path = experiments.folder / "v1.json"
    path.write_text(path.read_text().replace('"medium"', '"high"'))
    with pytest.raises(NotAllowedError, match="edited"):
        experiments.get("v1")


# The two goals


def rows(right_answers: list[int], usd: float = 1.0) -> list[dict]:
    """One question for each number, which says how many of its three tries are right."""

    def make_try(right: bool) -> dict:
        return {"right": right, "usd": usd, "seconds": 1, "memories": 0, "calls": []}

    return [
        {"slice": "g", "question": str(i), "tries": [make_try(n < count) for n in range(3)]}
        for i, count in enumerate(right_answers)
    ]


def failed(new_rows: list[dict], limits: dict, old_rows: list[dict] | None = None) -> set[str]:
    old_rows = old_rows or rows([3] * 20)
    verdict = judge(BASELINE, BASELINE.with_effort("low"), old_rows, new_rows, limits)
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
