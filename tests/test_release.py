"""Checks versions, the gate and the loop with a scripted stand-in for the model.

The stand-in follows fixed rules, so nothing here says how a real model behaves.
"""
import json
import re
from types import SimpleNamespace as NS

import pytest

import loop
import questions
from gate import judge
from grading import is_right
from research_agent import Trace, run_tool
from versions import Memory, Store, Version

GOOD = "GOOD: for past results search the documents for corrections"
BROAD = "BROAD: always search the documents"
WORLDS = {c.question: (w, c) for s in questions.COMPANIES for w, cs in [questions.build(s)] for c in cs}


class Scripted:
    def __init__(self, lesson=GOOD, tokens=1000):
        self.responses, self.lesson, self.tokens = NS(create=self.respond), lesson, tokens
        self.embeddings, self.improver_saw = NS(create=self.embed), ""

    def embed(self, model, input):
        past = lambda t: "past" in t or bool(re.search(r"in Q\d", t))
        return NS(data=[NS(embedding=[1.0, 0.0] if past(t) else [0.0, 1.0]) for t in input])

    def respond(self, **r):
        if "tools" not in r:
            self.improver_saw = r["input"]
            return self.reply(r, json.dumps({"wrong_decision": "d", "likely_cause": "c", "lesson": self.lesson, "when": "past results"}))
        prompt, text = r["input"][0]["content"], r["instructions"] + r["input"][0]["content"]
        q = prompt.split("Question: ")[-1]
        world, c = WORLDS[q]
        names = [x for g in questions.COMPANIES.values() for x in g if x in q]
        docs = [run_tool("search_documents", {"query": n}, world) for n in names]
        lookalike = "first file" in q or " now?" in q
        use_docs = "BROAD" in text or ("GOOD" in text and not lookalike)
        if c.group in ("unrelated",):
            answer = c.right
        elif use_docs:
            in_docs = " ".join(docs).replace(",", "")
            answer = next((v for v in (c.wrong, c.right) if v and len(names) == 1 and v in in_docs), "" if "BROAD" in text else c.right)
        else:
            answer = c.right if c.group in ("never corrected", "lookalike", "corrected again") else c.wrong
        return self.reply(r, f"ANSWER: {answer or 'unknown'}")

    def reply(self, r, text):
        extra = self.tokens if "GOOD" in r["instructions"] else 1000
        return NS(status="completed", output_text=text, output=[], model=r["model"], usage=NS(input_tokens=extra, output_tokens=100))


@pytest.fixture
def make(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    # Timing of a stand-in is noise.
    monkeypatch.setitem(loop.RULES, "max_time", 1e9)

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


def test_improver_sees_practice_only(make):
    s = make()
    s.practice()
    s.propose()
    saw = s.client.improver_saw
    assert "Alderpoint" in saw
    assert not any(c in saw for g in ("check", "final", "changed") for c in questions.COMPANIES[g])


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
    others = [Version(model="gpt-6-luna"), Version(effort="low"), Version(instructions="x"), Version(tools={}),
              v.add_rule("x"), v.add_memory(Memory("a", "b", 0.3)), v.add_memory(Memory("a", "b", 0.4))]
    assert len({x.hash for x in [v, *others]}) == 8


def test_no_change_is_not_an_improvement():
    rows = [{"group": "g", "question": str(i), "tries": [{"right": i % 2 == 0, "usd": 1, "seconds": 1, "memories": 0, "calls": []}] * 3} for i in range(10)]
    failed = {r["rule"] for r in judge(Version(), Version(effort="low"), rows, rows) if not r["passed"]}
    assert failed == {"more right answers", "gain is not luck"}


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
            if c.right[0].isdigit():
                assert c.right in everything and c.wrong in everything
