# Self-improving agent

A research agent keeps trusting the wrong source. This repo turns that mistake into a
better version of the agent, and tests it before it goes live. The company data is made up.

## Two circles

```
┌─ outer_loop/ ─ watches the application and improves it ───────────┐
│                                                                   │
│   evals/ ──────── traces ───────▶ improver/                       │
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
  datasets/       questions with the right answers
  runner.py       asks the questions
  grading.py      scores the answers
  traces/         every eval run: each tool call, answer and score
improver/
  analysis.py     finds what keeps failing in the traces
  agent.py        the second agent, which suggests one change
  candidates.py   saves the change as an experiment
experiments/
  versions/       every config that was tried, v1 to v9
release/
  gate.py         the limits a new version must meet
  approval.py     the tests it must have passed
  live_config.py  changes config.toml, and changes it back
viewer/           shows traces in the terminal and as a web page
```

**[sample_data/](sample_data)** stands in for the company's databases and document stores.

The improver can't reach the release rules, so it never judges its own work.
[A test](tests/test_structure.py) keeps these parts from importing each other.

## Versions and releases

An experiment is only a file. To release one, `uv run loop.py release v9` opens a pull
request that changes `config.toml`. GitHub checks that the new config passed its tests
against the one that is live. Merging is the approval, Git is the history, and `rollback`
opens a pull request that restores the config from before.

## Run it

You need [uv](https://docs.astral.sh/uv/) and an OpenAI key.

```
export OPENAI_API_KEY=...
uv run python -m research_agent "What was Alderpoint's revenue in Q2 2031?"
uv run learn.py
```

The first command is only the application. [learn.py](learn.py) is the whole loop in one short
script, for about $0.08.

To run the loop one step at a time, use [loop.py](loop.py). `--play` starts from version 1 in
`playground/`, a small Git repository of your own. Delete the folder to start again. All the
steps together cost about $0.50.

| Step | Command |
|---|---|
| 1. See the prompt, the tools and one wrong answer | `uv run loop.py --play ask` |
| 2. Run the practice dataset and save the traces | `uv run loop.py --play practice --dataset practice-wide` |
| 3. Let the improver read the traces | `uv run loop.py --play propose` |
| 4. Test the new versions against version 1 | `uv run loop.py --play check v2 v3` |
| 5. Test again on unseen questions | `uv run loop.py --play final v3` |
| 6. Make it live | `uv run loop.py --play release v3 --by NAME` |
| 7. See it go stale when the data changes | `uv run loop.py --play monitor v3` |
| 8. Go back | `uv run loop.py --play rollback --by NAME --reason stale` |

Results differ a little each time, because the model does. In step 5, use a version that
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
| Feedback is written into the practice dataset | It comes from the people who correct the agent's work |

To check a change to the code: `uv run pytest` and `uv run ruff check .`. The tests use a
fake OpenAI, so they are free.
