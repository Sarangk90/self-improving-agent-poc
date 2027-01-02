"""The improvement loop, one command per step.

Add --sandbox to any command to start again from version 1 in your own sandbox/ folder.
Without it, a command works on the recorded versions and traces.

    uv run loop.py --sandbox run          see the prompt, the tools and the trace of one question
    uv run loop.py --sandbox evaluate     score the live version on the dev set
    uv run loop.py --sandbox optimize     let the optimizer turn the failures into candidates
    uv run loop.py --sandbox validate v2  compare a candidate with the live version
    uv run loop.py --sandbox test v2      compare them again, on a holdout set that opens once
    uv run loop.py --sandbox attack v2    check that false documents don't change its answers
    uv run loop.py --sandbox release v2 --by NAME

Use `uv run loop.py COMMAND --help` for the options of a command.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from outer_loop.evals.dataset import load_dataset
from outer_loop.evals.dev_eval import run_dev_eval
from outer_loop.evals.grading import is_right
from outer_loop.optimizer import candidates
from outer_loop.release.gate import GOALS
from outer_loop.release.live_config import Change, commit_change, plan_release, plan_rollback
from outer_loop.release.monitoring import monitor
from outer_loop.release.pull_request import open_pull_request
from outer_loop.release.regression_eval import run_attack_test, run_regression_eval
from outer_loop.release.verify import find_problems
from outer_loop.viewer import terminal
from outer_loop.viewer.web_page import write_page
from outer_loop.workspace import Workspace, open_sandbox
from research_agent.agent import Agent
from research_agent.errors import NotAllowedError

SANDBOX = Path("sandbox")

# Steps of the loop


def run(work: Workspace, args) -> None:
    """run the agent on one question, and show the prompt, the tools and the trace"""
    dataset = load_dataset(args.dataset)
    question = dataset.questions[args.number - 1]
    name = args.version or work.live()
    config = work.experiments.config(name)
    agent = Agent(config, dataset.data, work.client, work.budget, work.memory)

    print(f"Version {name}, question {args.number} of {dataset.name}.json")
    terminal.show_config(config)
    terminal.heading("Question")
    print(question.text)
    trace = agent.run(question.text)
    terminal.show_trace(trace)
    print(f"Right answer: {question.right_answer}")
    print("The agent was right." if is_right(question, trace.answer) else "The agent was wrong.")


def evaluate(work: Workspace, args) -> None:
    """score a version on the dev set, and save the traces"""
    name = args.against or work.live()
    result = run_dev_eval(work, name, args.dataset)
    terminal.heading(f"{name} on {args.dataset}.json")
    terminal.show_scores(result["runs"][name])
    print(f"\nEvery tool call is in {work.traces.paths()[-1]}")


def optimize(work: Workspace, args) -> None:
    """make candidates from the failures on the dev set, or from your own idea"""
    parent = args.against or work.live()
    if args.rule:
        names = candidates.propose_own_rule(work, parent, args.rule, args.by)
    elif args.effort:
        names = candidates.propose_effort(work, parent, args.effort, args.by)
    elif args.workflow:
        names = candidates.propose_workflow(work, parent, args.by)
    elif args.tools:
        names = candidates.propose_tool_descriptions(work, parent)
    else:
        names = candidates.propose_lesson(work, parent)
    for name in names:
        terminal.heading(f"{name}, made from {parent}")
        print(f"{work.experiments.get(name).reason}\n\n{work.experiments.diff(parent, name)}")


def validate(work: Workspace, args) -> None:
    """compare candidates with the live version on a validation set"""
    compare(work, "validation", args)


def test(work: Workspace, args) -> None:
    """compare candidates that passed validation on a holdout set, which opens once"""
    compare(work, "test", args)


def compare(work: Workspace, stage: str, args) -> None:
    baseline = args.against or work.live()
    references = tuple(args.reference)
    result = run_regression_eval(work, stage, args.versions, baseline, args.goal, references)
    terminal.show_regression_eval(result)
    print(f"\nEvery tool call is in {work.traces.paths()[-1]}")


def attack(work: Workspace, args) -> None:
    """plant false documents, and check that they don't change a candidate's answers"""
    result = run_attack_test(work, args.versions, args.against or work.live())
    terminal.show_regression_eval(result)
    print(f"\nEvery tool call is in {work.traces.paths()[-1]}")


def release(work: Workspace, args) -> None:
    """make a tested version live, with a pull request that a person merges"""
    make_live(work, plan_release(work, args.version), args)


def make_live(work: Workspace, change: Change, args) -> None:
    if args.dry_run:
        print(f"{change.title}\n\n{change.body}")
    elif args.sandbox:
        commit_change(work, change, args.by)
        print(f"{work.live()} is live now. A sandbox needs no pull request.")
    else:
        print(open_pull_request(change, args.note))


# After the release


def watch(work: Workspace, args) -> None:
    """see whether the world has changed under a version"""
    result = monitor(work, args.version)
    parent = result["baseline"]
    tested = result["results"][args.version]
    print("New questions, after the records team began applying corrections:")
    print(f"  {parent['version']}: {parent['summary']['right']:.0%} right")
    print(f"  {args.version}: {tested['summary']['right']:.0%} right")
    if tested["stale"]:
        print(f"{args.version} now does worse than {parent['version']}. Roll it back.")
    else:
        print(f"{args.version} still holds up.")


def rollback(work: Workspace, args) -> None:
    """go back to the config that was live before, in the same way as a release"""
    make_live(work, plan_rollback(work, args.reason), args)


# Looking around


def history(work: Workspace, args) -> None:
    """list every version that was tried, and every change of the live config"""
    terminal.show_history(work)


def diff(work: Workspace, args) -> None:
    """show exactly what changed between two versions"""
    print(work.experiments.diff(args.old, args.new))


def traces(work: Workspace, args) -> None:
    """write a web page with every saved tool call"""
    print(f"Open {write_page(work)} in a browser.")


def verify(work: Workspace, args) -> None:
    """check that the live config got there by the rules"""
    problems = find_problems(work, args.since)
    if problems:
        raise NotAllowedError("\n".join(problems))
    print(f"All good. {work.live()} is live, and it got there by the rules.")


def read_arguments(arguments: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--sandbox", action="store_true", help="work in your own sandbox/ folder")
    parser.add_argument("--max-usd", type=float, default=3.0, help="stop at this cost (default 3)")
    commands = parser.add_subparsers(required=True, metavar="COMMAND")

    def command(function, name: str = "") -> argparse.ArgumentParser:
        subparser = commands.add_parser(name or function.__name__, help=function.__doc__)
        subparser.set_defaults(command=function)
        return subparser

    def add_against(subparser: argparse.ArgumentParser) -> None:
        subparser.add_argument(
            "--against", metavar="VERSION", help="use this version, not the live one"
        )

    p = command(run)
    p.add_argument("--dataset", default="dev", help="a file in outer_loop/evals/datasets/")
    p.add_argument("--number", type=int, default=1, help="which question in the file")
    p.add_argument("--version", help="which version answers (default: the live one)")

    p = command(evaluate)
    p.add_argument("--dataset", default="dev", choices=["dev", "dev-wide"])
    add_against(p)

    p = command(optimize)
    kind = p.add_mutually_exclusive_group()
    kind.add_argument("--tools", action="store_true", help="let the optimizer rewrite the tools")
    kind.add_argument("--rule", help="add your own rule")
    kind.add_argument("--workflow", action="store_true", help="let code look for corrections")
    kind.add_argument("--effort", choices=["low"], help="the same agent with less reasoning")
    p.add_argument("--by", default="unnamed", help="who had the idea")
    add_against(p)

    for function in (validate, test):
        p = command(function)
        p.add_argument("versions", nargs="+")
        p.add_argument("--goal", choices=GOALS, default="better")
        p.add_argument("--reference", nargs="*", default=[], help="versions to measure only")
        add_against(p)

    p = command(attack)
    p.add_argument("versions", nargs="+")
    add_against(p)

    def add_how(subparser: argparse.ArgumentParser) -> None:
        subparser.add_argument("--dry-run", action="store_true", help="only print the change")
        subparser.add_argument("--by", default="", help="your name (only with --sandbox)")
        subparser.add_argument("--note", default="", help="text to add to the pull request")

    p = command(release)
    p.add_argument("version")
    add_how(p)

    p = command(watch, "monitor")
    p.add_argument("version")

    p = command(rollback)
    p.add_argument("--reason", required=True)
    add_how(p)

    command(history)
    p = command(diff)
    p.add_argument("old")
    p.add_argument("new")
    command(traces)
    p = command(verify)
    p.add_argument("--since", help="also check what changed since this branch or commit")
    return parser.parse_args(arguments)


def main() -> None:
    args = read_arguments()
    work = open_sandbox(SANDBOX, args.max_usd) if args.sandbox else Workspace(max_usd=args.max_usd)
    args.command(work, args)
    if work.budget.spent_usd:
        print(f"Spent ${work.budget.spent_usd:.3f}.")


if __name__ == "__main__":
    try:
        main()
    except NotAllowedError as error:
        sys.exit(f"Stopped: {error}")
