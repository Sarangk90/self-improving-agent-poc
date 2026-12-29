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
uv run loop.py pr v3            or open a pull request, and merging it approves v3
uv run loop.py monitor v3       has the world changed under this version?
uv run loop.py rollback --by NAME --reason "..."
uv run loop.py history          also: diff v1 v3
uv run verify.py                replay every approval from the saved results
uv run traces.py                write traces.html, a page of every recorded tool call
```

The agent's records database keeps company results as first filed. Later
corrections appear only in press releases, and nothing tells the agent that. The
improver writes a lesson from the failures, and the lesson is stored two ways:

- as a **rule**, a line the agent always sees
- as a **memory**, added only when a question looks similar to the kind the lesson
  is for

Two other kinds of change can be candidates too: `propose --tools` lets the improver
rewrite the tool descriptions, and `propose --workflow` makes code do the extra lookup
every time. `propose`, `check` and `final` compare with the live version unless you
name another with `--against`.

Every step runs only when you start it. The improver can write a new version file, and
that is all it can do. It has no tool to test, approve, commit or merge.

`pr` opens a pull request that changes the live version. It refuses a version that has
not passed the check and the final test. The change is made on a separate branch, so
your own files stay as they are. It needs the GitHub command line tool, signed in. Try
it with `--dry-run` first. `approve` does the same without GitHub.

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

v5 went over the cost limit on this test. We left the limit alone, because it was set
before the first run. Compared with v1, v5's extra cost was spread evenly over
corrected figures, uncorrected figures and lookalikes. Compared with v6, most of the
gap (83%) was on lookalikes, where v6 did not look the lesson up. But v6's lookup also
missed two of the seven "order count" questions, and one of them needed the lesson.

A person approved v6, so it went live.

**Round 3: a harder final test and two other kinds of change.** A review found that most
final questions reused the practice wording with another metric. No question after
practice asked for an originally filed figure, although the lesson covers that. So we
wrote a second final set with new wording and new tasks: adding up quarters, yes or no
questions, ranking three companies, and requests without a direct question. It was
committed before the run. We also added v7, where the improver rewrote two tool
descriptions, and v8, where code always looks for corrections.

| Second final, 22 questions | v1 | v5 rule | v6 memory | v7 tool descriptions | v8 workflow |
|---|---|---|---|---|---|
| corrected figures | 0/24 | 24/24 | 21/24 | 24/24 | 24/24 |
| figures never corrected | 12/12 | 12/12 | 12/12 | 12/12 | 12/12 |
| originally filed figures | 10/12 | 12/12 | 12/12 | 12/12 | 11/12 |
| lookalikes | 9/9 | 9/9 | 9/9 | 9/9 | 9/9 |
| unrelated | 9/9 | 9/9 | 9/9 | 9/9 | 9/9 |
| all questions | 61% | 100% | 95% | 100% | 98% |
| decision | | for comparison only | passed | **passed** | for comparison only |

v5 had already failed a final test. v8 had failed the check on time, by 1.51x against
a limit of 1.5x. Both were measured only to compare.

**The simplest fix did as well as any.** Telling the agent what each tool really holds
was enough. The `pr` step opened [a pull request](https://github.com/Sarangk90/self-improving-agent-poc/pull/2)
to release v7, GitHub replayed the tests, and a person merged it. **v7 is live now.**

**Cost moved a lot from test to test.** No ranking of rule and memory on cost is safe
from these tests alone:

| Cost compared with v1 | v5 rule | v6 memory | v7 tool descriptions | v8 workflow |
|---|---|---|---|---|
| Check | 1.42x | 1.41x | | |
| First final | **1.57x** | 1.31x | | |
| Check, new figures | 1.37x | 1.23x | 1.33x | 1.45x |
| Second final | 1.13x | 0.92x | 1.04x | 1.40x |

**What if the world changes?** `monitor` asks questions from a simulated future in which
the records team applies corrections itself. v1 gets 18/18. v5, v6, v7 and v8 all get
0/18. A change that passed every test becomes harmful without anyone touching the
agent. [docs/rollback-demo.txt](docs/rollback-demo.txt) shows the rollback, run in a
copy of this repo.

**Round 4: a good agent that can still improve.** The first goal asks for 10 points more
right answers, so nothing can pass once the live version is over 90%. We added a second
goal, `--goal cheaper`: right answers may fall by at most 2 points, and the cost must
fall by at least 10%. The limits were committed before the first run that used them. A
version keeps the goal of its first test, so it can't try both.

v9 is v7 with low reasoning effort instead of medium.

| v9 compared with v7 | Right answers | Cost | Time | Decision |
|---|---|---|---|---|
| Check, new figures | 100%, v7 100% | 0.899x | 0.86x | passed |
| Second final questions, new figures | 100%, v7 100% | 0.898x | 0.85x | passed |

The cost limit is 0.9x, so v9 only just passed and might fail on another run. The final
used new figures, but the same kinds of question as round 3. v9 was tested against v7,
which is live now, so it can be released next if a person decides to.

## Which kind of change?

| What went wrong | Change | In this project |
|---|---|---|
| It happened once, or the agent already gets it right | None | On our first scenario the agent was right 3 times out of 3. `propose` refuses if fewer than two questions fail |
| The agent doesn't know what a tool holds | Tool description | v7: 100% on the second final |
| It needs the same guidance on most questions | Rule | v5: 98% and 100%, and it is paid for on every question |
| It needs guidance only for some questions | Memory | v6: 94% and 95%. Each time, the lookup missed a question that needed it |
| A step must never be skipped | Workflow, in code | v8: every corrected figure right, but the slowest |

Keep the agent static when you can't check its answers, when the facts behind a lesson
change faster than you can retest, or when the gain doesn't pay for the testing. After
the simulated change, the static agent was the only one that got anything right.

## Practices, and where to find them

| Practice | How it works here |
|---|---|
| Version everything that changes behaviour | One file holds the model, effort, instructions, tool descriptions, rules, memories, lookup threshold and workflow steps. `versions.py` |
| Versions are never edited | A hash is stored with each version, and an edited file is refused |
| Tie evidence to the exact version | Approval needs a passed check and final test with the same hash, measured against what is live now |
| Keep the improver away from the tests | It sees practice questions only. `propose` in `loop.py` |
| Split by kind of question | Practice, check and final use different companies and different kinds of figure. `questions.py` |
| Open the final test once | A second try is refused, and a version that fails a final test can never be approved, even on new questions. The check set has a limit of six candidates |
| Set limits first | Both sets of limits in `gate.py` were committed before the first run that used them |
| Check more than accuracy | Regressions, cost, time and a rollback drill all have to pass |
| Keep case details out of lessons | A lesson that names a company or repeats a figure is refused |
| A person approves | `approve` needs a name, and `versions/log.json` keeps it. With `pr`, the person who merges approves. `release.py` |
| Check the rules again before a merge | GitHub scores every saved answer again, applies the limits again and replays the log. A change of the live version must come alone, so it can't loosen the rules it needs. `verify.py` |
| Make every decision visible | `traces.py` shows each tool call, two versions side by side |
| Keep testing after release | `monitor` compares the version with the one it came from |

## Limits

- The feedback tells the improver which source was right. In real work, someone has
  to provide that.
- The scenario was picked because the agent fails it. It says nothing about how often
  agents fail.
- The question sets are small, and several decisions were narrow: v5 failed on cost by
  0.07x and v8 on time by 0.01x. On another run either could pass.
- We changed the practice questions after seeing round 1 fail, and wrote the second final
  set after seeing the first. The improver never saw either, but we had.
- v7's tool descriptions also say which source to prefer, so they carry part of the
  lesson and not only facts about the tools.
- The agent stops after five steps. v1 ran out of steps on one question twice and v8 once,
  and those count as wrong. The step limit is the same for every version, but it is not
  stored in the version file yet.
- The cheaper goal allows a small loss each time. Many such steps in a row could add up,
  and nothing measures that yet.
- GitHub runs `verify.py` on every pull request. It can only stop a merge if the check
  `release-rules` is made required in the repository's settings. It can't tell whether
  recorded answers really came from the model.
- The traces hold tool calls, answers, cost and time per question. They leave out the full
  prompt, token counts and time per call. Only test runs are recorded, since there is no
  real traffic.
- The improver reads tool output. In real work a document could carry text that tries to
  steer its lesson. Here the tests and the person approving are the only protection.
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
  better tool descriptions are often the simplest fix for wrong tool choice. v7 tests that.
- [Self-Evolving Agents with Locally Verified Memory](https://arxiv.org/abs/2611.10382):
  test whether a memory really changes a decision before keeping it.

Tests: `uv run pytest`. They use a scripted stand-in for the model, so they check
the loop and say nothing about how a real model behaves.
