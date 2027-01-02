# Self-improving agent

A research agent keeps trusting the wrong source. This repo turns that mistake into a
better version of the agent, and tests it before it goes live. The company data is made up.

## Two circles

```
┌─ outer_loop/ ─ watches the application and improves it ───────────┐
│                                                                   │
│   evals/ ──────── traces ───────▶ optimizer/                      │
│     ▲                               │ a new config                │
│     │ asks questions                ▼                             │
│   ┌─ research_agent/ ─────────┐   experiments/                    │
│   │  the application          │     │                             │
│   │  config.toml              │◀── release/                       │
│   └───────────────────────────┘   tests it, a person merges it    │
└───────────────────────────────────────────────────────────────────┘
```

**[research_agent/](research_agent)** is the application. It runs on its own and imports
nothing from the outer loop.

```
config.toml       what is live: the model, prompt, tool descriptions and rules
agent.py          the loop: ask the model, run its tools, repeat
tools.py          the four tools
company_data.py   the connection to the data the tools search
```

**[outer_loop/](outer_loop)** looks at the application from outside.

```
evals/
  datasets/       questions with the right answers: dev, validation and test sets, and traffic
  runner.py       asks the questions
  grading.py      scores the answers
  traces/         every eval run: each tool call, answer and score
optimizer/
  analysis.py     finds what keeps failing in the traces
  agent.py        the second agent, which suggests one change
  candidates.py   saves the change as an experiment
experiments/
  versions/       every config that was tried, v1 to v9
release/
  gate.py         the release gate: limits a candidate must meet
  approval.py     the evals it must have passed
  live_config.py  changes config.toml, and changes it back
viewer/           shows traces in the terminal and as a web page
```

**[sample_data/](sample_data)** stands in for the company's databases and document stores.

The optimizer can't reach the release rules, so it never judges its own work.
[A test](tests/test_structure.py) keeps these parts from importing each other.

## Versions and releases

An experiment is only a file. To release one, `uv run loop.py release v9` opens a pull
request that changes `config.toml`. GitHub checks that the new config passed its evals
against the one that is live. Merging is the approval, Git is the history, and `rollback`
opens a pull request that restores the config from before.

## Run it

You need [uv](https://docs.astral.sh/uv/) and an OpenAI key.

Put your key in a `.env` file in this folder. Git ignores the file.

```
OPENAI_API_KEY=...
```

Then run:

```
uv run python -m research_agent "What was Alderpoint's revenue in Q2 2031?"
uv run learn.py
```

The first command is only the application. [learn.py](learn.py) is the whole loop in one short
script, for about $0.08.

[walkthrough.ipynb](walkthrough.ipynb) is the same loop as a notebook. It shows every prompt, tool
call and score, and it has saved outputs, so you can read it without running it. To run it:

```
uv run --group notebook jupyter lab walkthrough.ipynb
```

Three more notebooks each take one article and try its main idea on the same agent. They have saved
outputs too.

| Notebook | The question | Follows |
|---|---|---|
| [1. From feedback to evals](notebooks/1_feedback_to_evals.ipynb) | Where do the evals come from, and who tests them? | [OpenAI cookbook](https://developers.openai.com/cookbook/examples/agents_sdk/agent_improvement_loop) |
| [2. Does a memory change the decision?](notebooks/2_replay_a_decision.ipynb) | Does a lesson do anything, and is it the right thing? | [Locally Verified Memory](https://arxiv.org/abs/2611.10382) |
| [3. Many rounds of improvement](notebooks/3_many_rounds.ipynb) | What does the loop need to keep getting better? | [Lilian Weng](https://lilianweng.github.io/posts/2026-07-04-harness/) |

In practice you rarely have the right answers.
[4. When nobody knows the right answers](notebooks/4_unknown_answers.ipynb) finds the failures with a
decision model and a few human reviews, and uses them to fix the agent.

To run the loop one step at a time in the terminal, use [loop.py](loop.py). `--sandbox` starts
from version 1 in `sandbox/`, a small Git repository of your own. Delete the folder to start
again. All the steps together cost about $0.50.

| Step | Command |
|---|---|
| 1. Run the agent on one question, and see its trace | `uv run loop.py --sandbox run` |
| 2. Evaluate it on the dev set, and save the traces | `uv run loop.py --sandbox evaluate --dataset dev-wide` |
| 3. Let the optimizer turn the failures into candidates | `uv run loop.py --sandbox optimize` |
| 4. Validate the candidates against version 1 | `uv run loop.py --sandbox validate v2 v3` |
| 5. Test the best one on a holdout set | `uv run loop.py --sandbox test v3` |
| 6. Release it | `uv run loop.py --sandbox release v3 --by NAME` |
| 7. Monitor it for data drift | `uv run loop.py --sandbox monitor v3` |
| 8. Roll it back | `uv run loop.py --sandbox rollback --by NAME --reason stale` |

Results differ a little each time, because the model does. In step 5, use a candidate that
passed step 4.

`uv run loop.py traces` builds a page for browsing the recorded traces.
[docs/results.md](docs/results.md) says what we found and what the tests can't show.

## What changes in production

| Here | In production |
|---|---|
| `sample_data/` | Your databases and document stores |
| Traces are files in Git | A tracing system, since there are too many and they can hold private data |
| A merged config is live | The same, deployed as a tagged release and rolled out gradually |
| `monitor` is a command, on a change we wrote | It runs all the time on fresh questions, and sends alerts |
| Feedback is written into the dev set | It comes from the people who correct the agent's work |

To check a change to the code: `uv run --group notebook pytest` and `uv run ruff check .`. The tests use a
fake OpenAI, so they are free.
