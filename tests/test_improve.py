import pytest
from fake_openai import BROAD, GOOD

from errors import NotAllowedError
from evals.question_set import load_question_set, question_set_names
from evals.run_eval import summarize
from improve import candidates


def practise(work, question_set: str = "practice") -> None:
    questions = load_question_set(question_set)
    live = work.store.live()
    runs = work.run_eval([live], questions)
    work.results.save(
        {
            "set": "practice",
            "question_set": questions.name,
            "questions": questions.fingerprint,
            "baseline": {"version": live, "hash": work.store.entry(live).hash},
            "summary": summarize(runs[live]),
            "runs": runs,
        }
    )


def test_a_lesson_becomes_a_rule_and_a_memory(make_workspace):
    work = make_workspace()
    practise(work)
    assert candidates.propose_lesson(work, "v1") == ["v2", "v3"]
    assert work.store.get("v2").rules[-1] == GOOD
    assert work.store.get("v3").memories[0].lesson == GOOD
    assert work.store.live() == "v1"


def test_new_tool_descriptions_change_nothing_else(make_workspace):
    work = make_workspace()
    practise(work)
    candidates.propose_tool_descriptions(work, "v1")
    old, new = work.store.get("v1"), work.store.get("v2")
    assert new.tools["query_records"] == GOOD
    assert new == old.with_tool_descriptions({"query_records": GOOD})


def test_the_improver_gets_feedback_and_sees_practice_only(make_workspace):
    work = make_workspace()
    practise(work)
    candidates.propose_lesson(work, "v1")
    seen = work.client.improver_input
    assert "The company restated the figure" in seen
    for name in question_set_names("check") + question_set_names("final"):
        for record in load_question_set(name).data.records:
            assert record.company not in seen


def test_a_lesson_with_case_details_is_refused(make_workspace):
    work = make_workspace(lesson="Alderpoint figures are in press releases")
    practise(work)
    with pytest.raises(NotAllowedError, match="Alderpoint"):
        candidates.propose_lesson(work, "v1")
    assert work.store.names() == ["v1"]


def test_nothing_is_proposed_without_a_pattern(make_workspace):
    work = make_workspace()
    with pytest.raises(NotAllowedError, match="Run `practice`"):
        candidates.propose_lesson(work, "v1")
    candidates.propose_own_rule(work, "v1", GOOD, "me")
    work.store.add_to_log("approve", "v2", "test", "test")
    practise(work)
    with pytest.raises(NotAllowedError, match="not a pattern"):
        candidates.propose_lesson(work, "v2")


def test_own_ideas(make_workspace):
    work = make_workspace()
    assert candidates.propose_own_rule(work, "v1", BROAD, "me") == ["v2"]
    assert candidates.propose_workflow(work, "v2", "me") == ["v3"]
    assert candidates.propose_effort(work, "v3", "low", "me") == ["v4"]
    assert work.store.entry("v4").parent == "v3"
    assert work.store.get("v4").effort == "low"
