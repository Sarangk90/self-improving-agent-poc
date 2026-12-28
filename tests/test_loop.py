"""Checks the loop's own logic with a scripted stand-in for the model.

The stand-in follows fixed rules, so nothing here says how a real model behaves.
"""
import json
from types import SimpleNamespace as NS

import pytest

import learn
from research_agent import DOCUMENTS, RECORDS, Budget, Model, Trace, run_tool, tool_schemas

SCOPED = "SCOPED: for current figures use query_records"
BROAD = "BROAD: always use query_records for company figures"


class Scripted:
    """Uses documents for company figures until a lesson says otherwise."""

    def __init__(self, lesson=SCOPED, served=None):
        self.responses, self.lesson, self.served, self.requests = self, lesson, served, []

    def create(self, **r):
        self.requests.append(r)
        self.name = r["model"]
        done = lambda text: self.reply(text)
        if "tools" not in r:
            return done(json.dumps({"wrong_decision": "d", "likely_cause": "c", "lesson": self.lesson}))
        q, system = r["input"][0]["content"], r["instructions"]
        if len(r["input"]) > 1:
            out = r["input"][-1]["output"]
            check = next(c for c in learn.CHECKS if c.question == q)
            plain = out.replace(",", "")
            return done(f"ANSWER: {next((v for v in (check.right, check.wrong) if v and v in plain), 'unknown')}")
        if "hotel" in q:
            return self.call("search_handbook", query="hotel limit")
        if "payroll" in q:
            return self.call("search_directory", query="payroll")
        reported = "announce" in q or "report" in q
        if "BROAD" in system or ("SCOPED" in system and not reported):
            company = next(c for c, _, _ in RECORDS if c in q)
            _, f, p = next(k for k in RECORDS if k[0] == company)
            return self.call("query_records", company=company, field=f, period=p)
        return self.call("search_documents", query=q)

    def call(self, name, **args):
        return self.reply("", [NS(type="function_call", call_id="c1", name=name, arguments=json.dumps(args))])

    def reply(self, text, output=()):
        return NS(status="completed", output_text=text, output=list(output), model=self.served or self.name + "-2026-12-01",
                  usage=NS(input_tokens=1000, output_tokens=100))


@pytest.fixture(autouse=True)
def tmp_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)


def go(client, answer=True, own=None, max_usd=100):
    budget = Budget(max_usd)
    return learn.run(Model(client, "gpt-6.1-terra", budget), Model(client, "gpt-6.3-astra", budget), 3, own, lambda _: answer)


def test_scoped_lesson_is_saved_then_forgotten():
    assert go(Scripted())["outcome"] == "saved"
    assert json.loads(learn.LESSONS.read_text()) == [SCOPED]
    assert go(Scripted())["outcome"] == "no recurring failure"
    learn.forget()
    assert json.loads(learn.LESSONS.read_text()) == []


def test_broad_lesson_is_rejected_for_the_lookalikes():
    log = go(Scripted(), own=BROAD)
    assert log["outcome"] == "rejected" and len(log["problems"]) == 2
    assert not learn.LESSONS.exists()


def test_useless_lesson_is_rejected():
    assert "it did not fix the failure" in go(Scripted("be careful"))["problems"]


def test_nothing_is_saved_without_a_yes():
    assert go(Scripted(), answer=False)["outcome"] == "passed, not saved"
    assert not learn.LESSONS.exists()


def test_improver_never_sees_the_check_questions():
    client = Scripted()
    go(client)
    sent = json.dumps(next(r for r in client.requests if "tools" not in r))
    assert learn.FAILURE.question in sent
    assert not any(c.question in sent for c in learn.CHECKS[1:])


def test_spending_limit_and_model_check():
    with pytest.raises(SystemExit):
        go(Scripted(), max_usd=0.005)
    with pytest.raises(RuntimeError):
        go(Scripted(served="another-model"))


@pytest.mark.parametrize("text,right", [
    ("ANSWER: 41.2", True), ("**ANSWER:** $41.2 million", True), ("ANSWER: 41,200,000", True),
    ("ANSWER: 39.8", False), ("ANSWER: 39.8 or 41.2", False), ("41.2", False), ("", False),
])
def test_grader(text, right):
    assert learn.is_right(learn.FAILURE, Trace("q", reply=text, status="completed")) is right


def test_every_right_answer_is_reachable_and_sources_disagree():
    for c in learn.CHECKS:
        if c.wrong:
            docs = run_tool("search_documents", {"query": c.question}).replace(",", "")
            company = next(k for k in RECORDS if k[0] in c.question)
            rec = run_tool("query_records", dict(zip(("company", "field", "period"), company))).replace(",", "")
            assert {c.right, c.wrong} == {v for v in (c.right, c.wrong) if (v in docs) != (v in rec)}
    assert len(DOCUMENTS) == len(RECORDS)
    assert all(s["strict"] for s in tool_schemas())
