# Self-improving agent, stage 1

A research agent picks the wrong tool. This follows that one mistake until the
agent picks the right one, and shows every step.

```
export OPENAI_API_KEY=...
uv run learn.py
```

It stops at $3 unless you change `--max-usd`.

## What happens

1. **Fail.** The agent gets a question with a known answer. It has four tools.
   Company figures are in two of them: documents hold the figure as first
   published, and the records database holds it after corrections. Nothing tells
   the agent that. If it gets the question right most of the time, the run ends,
   because there is nothing to fix.
2. **Diagnose.** A separate model, the improver, sees the failed run and feedback
   on the right answer. It writes one short lesson.
3. **Change.** The lesson becomes one new line in the agent's rules. The agent's
   model and tools stay the same.
4. **Test.** The agent answers seven questions with and without the lesson, three
   times each. The improver never sees six of them.
5. **Decide.** The lesson passes only if it fixes the failure, helps on similar
   questions and makes no question worse. You then choose whether to save it.

The four groups of test questions each catch a different problem:

| Group | Catches |
|---|---|
| the failure | a lesson that does not work |
| similar | a lesson that only fits the one example |
| lookalike | a lesson that is too broad: here the published figure is the right one |
| unrelated | damage to things that already worked |

## Try it yourself

Test your own lesson. This one sounds right but is too broad, so the lookalike
questions should catch it:

```
uv run learn.py --lesson "Always use query_records for company figures."
```

- `--forget` drops the newest saved lesson.
- `--model` changes the agent's model.
- `runs/` holds every tool call from each run.

## What this does not show

- The feedback in step 2 says which source was right. Finding that out without
  help is a harder problem.
- Seven questions tried three times are enough to see the idea. They are too few
  to measure how much the agent improved. `decide` also treats one extra miss as
  worse, so chance alone can get a good lesson rejected.
- If you change a lesson after seeing the test results, the test questions are no
  longer unseen. Stage 3 adds sealed questions for this reason.

## Next stages

2. Store the lesson as a memory the agent looks up, and compare it with the rule.
3. More questions, whole question types held back, a sealed final test, and limits
   on cost and time.
4. Versions, review and rollback for accepted changes.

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
  would work here too, and is worth comparing in stage 2.

Tests: `uv run pytest`. They use a scripted stand-in for the model, so they check
the loop and say nothing about how a real model behaves.
