# Self-improving agent

A research agent picks the wrong source. This repo turns that mistake into a
tested change to the agent, with versions, a release gate and rollback. The
agent's model never changes. All data is made up.

- **Stage 1**, `learn.py`: one mistake, one lesson, every step printed.
  Start here: [docs/stage-1.md](docs/stage-1.md).
- **Stage 2**, `loop.py`: the same idea run the way you would run it for real.

Setup: `export OPENAI_API_KEY=...`, then use [uv](https://docs.astral.sh/uv/).
Each step stops at $3 unless you change `--max-usd`.

## The loop

```
uv run loop.py practice         see what the live version gets wrong
uv run loop.py propose          turn the failures into candidate versions
uv run loop.py check v2 v3      test the candidates against the live version
uv run loop.py final v3         last test, on questions that open only once
uv run loop.py approve v3 --by NAME
uv run loop.py monitor v3       has the world changed under this version?
uv run loop.py rollback --by NAME --reason "..."
uv run loop.py history          also: diff v1 v3
```

The agent's records database keeps company results as first filed. Later
corrections appear only in press releases, and nothing tells the agent that. The
improver writes a lesson from the failures, and the lesson is stored two ways:

- as a **rule**, a line the agent always sees
- as a **memory**, added only when a question looks similar to the kind the lesson
  is for

## What happened

28 December 2026, agent on `gpt-6.1-terra`, improver on `gpt-6.3-astra`. Every
question was tried three times. All traces and scores are in [evidence/](evidence).

**Round 1: everything was rejected.** All the practice failures were about revenue,
so the improver wrote a lesson about "company revenue questions". The check
questions ask about gross margin and operating cost.

| Check, 17 questions | v1 live | v2 rule | v3 memory | v4 too broad, written by hand |
|---|---|---|---|---|
| corrected figures | 0/18 | 11/18 | 0/18 | 18/18 |
| figures never corrected | 12/12 | 12/12 | 12/12 | 4/12 |
| lookalikes | 12/12 | 10/12 | 12/12 | 0/12 |
| unrelated | 9/9 | 9/9 | 9/9 | 9/9 |
| cost, compared with v1 | | 1.58x | 0.93x | 1.93x |
| decision | | rejected | rejected | rejected |

The memory was never looked up, because no check question was similar enough to
"company's revenue". The rule was always visible, so it helped in part.

**Round 2: more varied practice.** We added practice questions about other kinds of
figure. The gate, the check questions and the improver's prompt stayed the same.

| | v1 live | v5 rule | v6 memory |
|---|---|---|---|
| Check, all questions | 65% | 100% | 100% |
| Final, corrected figures | 0/24 | 24/24 | 21/24 |
| Final, figures never corrected | 12/12 | 12/12 | 12/12 |
| Final, lookalikes | 12/12 | 11/12 | 12/12 |
| Final, unrelated | 6/6 | 6/6 | 6/6 |
| Final, cost compared with v1 | | 1.57x | 1.31x |
| Final decision | | **rejected: over the 1.5x cost limit** | **passed** |

The more accurate version lost on cost. Most of the extra cost is on the lookalikes,
where the rule is always visible and the agent does more searching. The memory stayed
out of those. But it was also not looked up for two of the six "order count" questions,
which fell below the similarity threshold, and one of them needed it. We left the
cost limit alone, because it was set before the first run.

**Later, the world changed.** `monitor` asks questions from a time when the records
team has started applying corrections itself. v1 gets 18/18, and v5 and v6 get 0/18.
A lesson that passed every test became harmful without any change to the agent.

Sarang approved v6 on 28 December 2026, so it is live. Nothing goes live by itself, and
`rollback` returns to v1.

## Practices, and where to find them

| Practice | How it works here |
|---|---|
| Version everything that changes behaviour | One file holds the model, effort, instructions, tool descriptions, rules, memories and lookup threshold. `versions.py` |
| Versions are never edited | A hash is stored with each version, and an edited file is refused |
| Tie evidence to the exact version | Approval needs a passed check and final test with the same hash, measured against what is live now |
| Keep the improver away from the tests | It sees practice questions only. `propose` in `loop.py` |
| Split by kind of question | Practice, check and final use different companies and different kinds of figure. `questions.py` |
| Open the final test once | A second try is refused. The check set also has a limit of six candidates |
| Set limits first | `RULES` in `gate.py` was committed before the first live run |
| Check more than accuracy | Regressions, cost, time and a rollback drill all have to pass |
| Keep case details out of lessons | A lesson that names a company or repeats a figure is refused |
| A person approves | `approve` needs a name, and `versions/log.json` keeps it |
| Keep testing after release | `monitor` compares the version with the one it came from |

## Limits

- The feedback tells the improver which source was right. In real work, someone has
  to provide that.
- The scenario was picked because the agent fails it. It says nothing about how often
  agents fail.
- The question sets are small. v5 missed the cost limit narrowly and had passed it on
  the check questions (1.42x), so another run could go the other way.
- We changed the practice questions after seeing round 1 fail on the check questions.
  The improver never saw those questions, but we had. The final questions are the
  cleaner evidence.
- `--seed` gives new companies' figures, not new kinds of question. A real project
  needs a steady supply of new questions.
- `monitor` runs on a change we wrote ourselves. In real work you need fresh questions
  with known answers to notice one.

## Where the design comes from

- [Agent improvement loop, OpenAI Cookbook](https://developers.openai.com/cookbook/examples/agents_sdk/agent_improvement_loop):
  go from traces to feedback to tests to a reviewed change.
- [Self-evolving agents, OpenAI Cookbook](https://developers.openai.com/cookbook/examples/partners/self_evolving_agents/autonomous_agent_retraining):
  a separate agent writes the change, and versions can be reverted.
- [When Should Agents Remember?](https://arxiv.org/html/2611.14326v1): test each
  lesson on cases it should help, cases that expose a too-broad lesson, and cases
  that already work. The question groups come from here.
- [Agentic Context Engineering](https://arxiv.org/html/2510.04618v3): add small
  separate lessons instead of rewriting the whole prompt.
- [Writing tools for agents, Anthropic](https://anthropic.com/engineering/writing-tools-for-agents):
  better tool descriptions are often the simplest fix for wrong tool choice. That
  would probably work here too. We have not compared it.
- [Self-Evolving Agents with Locally Verified Memory](https://arxiv.org/abs/2611.10382):
  test whether a memory really changes a decision before keeping it.

Tests: `uv run pytest`. They use a scripted stand-in for the model, so they check
the loop and say nothing about how a real model behaves.
