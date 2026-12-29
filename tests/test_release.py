"""Checks versions, the gate and the loop with a scripted stand-in for the model.

The stand-in follows fixed rules, so nothing here says how a real model behaves.
"""
import json
import re
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

import gate
import loop
import questions
from gate import CHEAPER, CHECK_CORRECTIONS, add_workflow, judge
from grading import is_right
from research_agent import Trace
from versions import Memory, Store, Version

ROOT = Path(__file__).parent.parent
GOOD = "GOOD: for past results search the documents for corrections"
BROAD = "BROAD: always search the documents"
WORLDS = {c.question: (w, c) for s in questions.COMPANIES for seed in (2, 1) for w, cs in [questions.build(s, seed)] for c in cs}


class Scripted:
    def __init__(self, lesson=GOOD, tokens=1000):
        self.responses, self.lesson, self.tokens = NS(create=self.respond), lesson, tokens
        self.embeddings, self.improver_saw = NS(create=self.embed), ""

    def embed(self, model, input):
        past = lambda t: "past" in t or bool(re.search(r"Q\d|quarters", t))
        return NS(data=[NS(embedding=[1.0, 0.0] if past(t) else [0.0, 1.0]) for t in input])

    def respond(self, **r):
        if "tools" not in r:
            self.improver_saw = r["input"]
            idea = {"wrong_decision": "d", "likely_cause": "c", "lesson": self.lesson, "when": "past results",
                    "descriptions": [{"tool": "query_records", "description": "GOOD: figures as first filed"}]}
            return self.reply(r, json.dumps(idea))
        prompt = r["input"][0]["content"]
        text = r["instructions"] + prompt + json.dumps(r["tools"])
        q = prompt.split("Question: ")[-1]
        _, c = WORLDS[q]
        if "BROAD" in text:
            answer = c.right if c.group in ("corrected", "unrelated") else c.wrong
        elif "GOOD" in text:
            answer = c.wrong if c.group == "corrected again" else c.right
        else:
            answer = c.wrong if c.group == "corrected" else c.right
        return self.reply(r, f"ANSWER: {answer or 'unknown'}")

    def reply(self, r, text):
        extra = self.tokens if "GOOD" in r["instructions"] else 1000
        return NS(status="completed", output_text=text, output=[], model=r["model"], usage=NS(input_tokens=extra, output_tokens=100))


@pytest.fixture
def make(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    # Timing of a stand-in is noise.
    monkeypatch.setitem(gate.RULES, "max_time", 1e9)

    def go(**kw):
        store = Store()
        store.start(store.add(Version(), None, "setup", "Baseline."))
        return loop.Session(Scripted(**kw), 100, store)
    return go


def test_whole_loop(make):
    s = make()
    s.practice()
    assert s.propose() == ["v2", "v3"]
    s.propose_own(BROAD, "me")
    check = s.test("check", ["v2", "v3", "v4"])["results"]
    assert check["v2"]["passed"] and not check["v4"]["passed"]
    broken = next(r for r in check["v4"]["rules"] if r["rule"] == "nothing broken")
    assert len(broken["questions"]) >= 4
    with pytest.raises(SystemExit, match="has not passed the check"):
        s.test("final", ["v4"])
    with pytest.raises(SystemExit, match="final"):
        s.store.approve("v2", "me", s.evidence())
    s.test("final", ["v2"])
    with pytest.raises(SystemExit, match="already opened"):
        s.test("final", ["v2"])
    with pytest.raises(SystemExit, match="--by"):
        s.store.approve("v2", " ", s.evidence())
    s.store.approve("v2", "me", s.evidence())
    assert s.store.live() == "v2"
    assert s.monitor("v2")["results"]["v2"]["stale"]
    assert s.store.rollback("me", "stale") == "v1" == s.store.live()
    # A version that was rolled back can be approved again, and undone again.
    s.store.approve("v2", "me", s.evidence())
    assert s.store.rollback("me", "again") == "v1"
    with pytest.raises(SystemExit, match="nothing to roll back"):
        s.store.rollback("me", "too far")


def test_a_failed_final_is_never_forgotten(make, monkeypatch):
    s = make()
    s.practice()
    s.propose()
    s.test("check", ["v2", "v3"])
    monkeypatch.setitem(gate.RULES, "max_cost", 0.1)
    s.test("final", ["v2"])
    monkeypatch.setitem(gate.RULES, "max_cost", 1.5)
    s.seed = 2
    with pytest.raises(SystemExit, match="second try"):
        s.test("final", ["v2"])
    s.test("final", ["v3"], references=["v2"])
    with pytest.raises(SystemExit, match="failed a final"):
        s.store.approve("v2", "me", s.evidence())
    s.store.approve("v3", "me", s.evidence())


def test_other_kinds_of_change(make):
    s = make()
    s.practice()
    assert s.propose_tools() == "v2" and s.propose_workflow("me") == "v3"
    assert s.store.get("v2").tools["query_records"].startswith("GOOD") and s.store.get("v2").rules == s.store.get("v1").rules
    assert s.test("check", ["v2", "v3"])["results"]["v2"]["passed"]
    s.base = "v2"
    assert s.propose_own("x", "me") == "v4" and s.store.record("v4")["parent"] == "v2"


def test_workflow_step_shows_the_correction():
    world, checks = questions.build("practice")
    (company, field, period), filed = next(iter(world.records.items()))
    args = {"company": company, "field": field, "period": period}
    plain = add_workflow(Version())("query_records", args, world)
    both = add_workflow(Version(workflow=(CHECK_CORRECTIONS,)))("query_records", args, world)
    assert checks[0].right not in plain and checks[0].right in both and filed in both


def test_versions_written_before_workflows_keep_their_hash():
    store = Store(ROOT / "versions")
    assert [store.record(n)["hash"] for n in ("v1", "v6")] == ["9de80c8594", "43d76cc3d0"]


def test_improver_sees_practice_only(make):
    s = make()
    s.practice()
    s.propose()
    saw = s.client.improver_saw
    assert "Alderpoint" in saw
    assert not any(c in saw for g in ("check", "final", "final2", "changed") for c in questions.COMPANIES[g])


def test_lesson_with_case_details_is_refused(make):
    s = make(lesson="Alderpoint figures are in press releases")
    s.practice()
    with pytest.raises(SystemExit, match="Alderpoint"):
        s.propose()
    assert s.store.names() == ["v1"]


def test_expensive_candidate_is_rejected(make):
    s = make(tokens=5000)
    s.practice()
    s.propose()
    rules = s.test("check", ["v2"])["results"]["v2"]["rules"]
    assert [r["rule"] for r in rules if not r["passed"]] == ["cost"]


def rows(rights, usd=1.0):
    """One row per question, with the number of right answers out of three."""
    return [{"group": "g", "question": str(i), "tries": [{"right": k < n, "usd": usd, "seconds": 1, "memories": 0, "calls": []} for k in range(3)]} for i, n in enumerate(rights)]


def failed(new, old=rows([3] * 20), rules=CHEAPER):
    return {r["rule"] for r in judge(Version(), Version(effort="low"), old, new, rules) if not r["passed"]}


def test_cheaper_goal_lets_a_good_agent_improve():
    assert "more right answers" in failed(rows([3] * 20, 0.5), rules=gate.RULES)
    assert not failed(rows([3] * 20, 0.5))
    assert failed(rows([3] * 20, 0.95)) == {"cost"}
    assert "saving is not luck" in failed(rows([3] * 20, 1.0))
    assert not failed(rows([2] + [3] * 19, 0.5))
    assert {"as many right answers", "no hidden loss", "nothing broken"} <= failed(rows([0] + [3] * 19, 0.5))


def test_a_version_keeps_its_goal(make):
    s = make()
    v = s.propose_effort("low", "me")
    assert s.store.get(v).effort == "low"
    s.test("check", [v])
    with pytest.raises(SystemExit, match="second chance"):
        s.test("check", [v], goal="cheaper")


def test_check_set_wears_out(make, monkeypatch):
    s = make()
    monkeypatch.setattr(loop, "MAX_CANDIDATES_PER_CHECK_SET", 1)
    s.propose_own("one", "me")
    s.propose_own("two", "me")
    s.test("check", ["v2"])
    with pytest.raises(SystemExit, match="too many"):
        s.test("check", ["v3"])


def test_edited_version_is_refused(tmp_path):
    store = Store(tmp_path)
    store.start(store.add(Version(), None, "setup", "x"))
    path = tmp_path / "v1.json"
    path.write_text(path.read_text().replace('"medium"', '"high"'))
    with pytest.raises(SystemExit, match="edited"):
        store.get("v1")


def test_every_part_of_a_version_changes_its_hash():
    v = Version()
    others = [Version(model="gpt-6-luna"), Version(effort="low"), Version(instructions="x"), Version(tools={}), Version(workflow=("x",)),
              v.add_rule("x"), v.add_memory(Memory("a", "b", 0.3)), v.add_memory(Memory("a", "b", 0.4))]
    assert len({x.hash for x in [v, *others]}) == 9


def test_no_change_is_not_an_improvement():
    rows = [{"group": "g", "question": str(i), "tries": [{"right": i % 2 == 0, "usd": 1, "seconds": 1, "memories": 0, "calls": []}] * 3} for i in range(10)]
    failed = {r["rule"] for r in judge(Version(), Version(effort="low"), rows, rows) if not r["passed"]}
    assert failed == {"more right answers", "gain is not luck"}


def test_no_correction_is_lost():
    expected = {"practice": 6, "wide": 7, "check": 6, "final": 8, "final2": 12, "changed": 6}
    for name, n in expected.items():
        assert sum("restated" in t for t in questions.build(name)[0].documents.values()) == n
    # The first four sets must stay exactly as they were when the recorded runs used them.
    for path in sorted((ROOT / "evidence").glob("*.json")):
        e = json.loads(path.read_text())
        assert questions.fingerprint(questions.build(e.get("source", e["set"]), e.get("seed", 1))[1]) == e["questions"]


def test_question_sets_do_not_overlap_and_answers_are_reachable():
    names = [c for g in questions.COMPANIES.values() for c in g]
    assert len(names) == len(set(names))
    for name in questions.COMPANIES:
        world, checks = questions.build(name)
        assert questions.fingerprint(checks) == questions.fingerprint(questions.build(name)[1])
        everything = " ".join([*world.documents.values(), *world.records.values(), *world.handbook.values(), *world.directory.values(), *world.directory])
        for c in checks:
            assert c.right != c.wrong
            assert is_right(c, Trace(c.question, reply=f"ANSWER: {c.right}", status="completed"))
            if c.right[0].isdigit() and "Add up" not in c.question:
                assert c.right in everything and c.wrong in everything
