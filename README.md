# Self-improving agent

A research agent keeps trusting the wrong source. This repo turns that mistake into a
better version of the agent, and tests it before it goes live. The company data is made up.

## Start here

You need [uv](https://docs.astral.sh/uv/) and an OpenAI key.

Put your key in a `.env` file in this folder. Git ignores the file.

```
OPENAI_API_KEY=...
```

Then run:

```
uv run learn.py
```

[learn.py](learn.py) is the whole idea in one short script. It costs about $0.08.

## Run the loop by hand

`--play` starts from version 1 in your own `playground/` folder. Delete the folder to start
again. All the steps together cost about $0.50.

| Step | Command | Code to read |
|---|---|---|
| 1. See the prompt, the tools and one wrong answer | `uv run loop.py --play ask` | [agent/](agent) |
| 2. Ask all practice questions | `uv run loop.py --play practice` | [questions/practice.json](questions/practice.json), [evals/](evals) |
| 3. Turn the failures into new versions | `uv run loop.py --play propose` | [improve/](improve) |
| 4. Test them against version 1 | `uv run loop.py --play check v2 v3` | [release/gate.py](release/gate.py) |
| 5. Test again on unseen questions | `uv run loop.py --play final v3` | [release/testing.py](release/testing.py) |
| 6. Make it live | `uv run loop.py --play approve v3 --by NAME` | [release/version_store.py](release/version_store.py) |

Version numbers and results differ a little each time, because the model does. If both new
versions are rejected in step 4, the lesson was too narrow. Go back to step 2 with
`practice --questions practice-wide`, which has more kinds of question.

## Where things are

```
learn.py        the whole idea in one script
loop.py         the commands, one function each
workspace.py    what every command works with

agent/          the agent: prompt.py, tools.py, and the loop in agent.py
questions/      the questions, their right answers, and the data the tools search
evals/          asks the questions, grades the answers, saves the results
improve/        the second model, which reads failures and suggests a change
release/        the tests a new version must pass, and how it goes live
viewer/         prints results, and builds the trace page

versions/       every recorded version, and the log of which one was live
evidence/       every recorded test, with each tool call and answer
```

`uv run loop.py traces` builds a page for browsing the recorded tool calls.
[docs/results.md](docs/results.md) says what we found and what the tests can't show.

To check a change to the code: `uv run pytest` and `uv run ruff check .`. The tests use a
fake OpenAI, so they are free.
