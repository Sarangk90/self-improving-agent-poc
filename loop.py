"""The improvement loop, one command per step.

Add --play to any command to start again from version 1 in your own playground/ folder.
Without it, a command works on the recorded history in versions/ and evidence/.

    uv run loop.py --play ask         see the prompt, the tools and one answer
    uv run loop.py --play practice    find out what the agent gets wrong
    uv run loop.py --play propose     let the improver turn the failures into new versions
    uv run loop.py --play check v2    test a new version against the live one
    uv run loop.py --play final v2    test it once more, on questions that open only once
    uv run loop.py --play approve v2 --by NAME

Use `uv run loop.py COMMAND --help` for the options of a command.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from agent.agent import Agent
from errors import NotAllowedError
from evals.grading import is_right
from evals.question_set import load_question_set
from evals.run_eval import summarize
from improve import candidates
from release.gate import GOALS
from release.monitoring import monitor
from release.pull_request import open_release, preview_release
from release.testing import run_test_stage
from release.verify import find_problems
from viewer import terminal
from viewer.web_page import write_page
from workspace import Workspace

PLAYGROUND = Path("playground")

# Steps of the loop


def ask(work: Workspace, args) -> None:
    """ask one question, and show the prompt, the tools and every call"""
    question_set = load_question_set(args.questions)
    question = question_set.questions[args.number - 1]
    name = args.version or work.store.live()
    version = work.store.get(name)
    agent = Agent(version, question_set.data, work.client, work.budget, work.memory)

    print(f"Version {name}, question {args.number} of questions/{question_set.name}.json")
    terminal.show_version(version)
    terminal.heading("Question")
    print(question.text)
    trace = agent.ask(question.text)
    terminal.show_trace(trace)
    print(f"Right answer: {question.right_answer}")
    print("The agent was right." if is_right(question, trace.answer) else "The agent was wrong.")


def practice(work: Workspace, args) -> None:
    """ask every practice question, and save what happened"""
    name = args.against or work.store.live()
    question_set = load_question_set(args.questions)
    runs = work.run_eval([name], question_set)
    path = work.results.save(
        {
            "set": "practice",
            "question_set": question_set.name,
            "questions": question_set.fingerprint,
            "baseline": {"version": name, "hash": work.store.entry(name).hash},
            "summary": summarize(runs[name]),
            "runs": runs,
            "usd": work.budget.spent_usd,
        }
    )
    terminal.heading(f"{name} on questions/{question_set.name}.json")
    terminal.show_scores(runs[name])
    print(f"\nEvery tool call is in {path}")


def propose(work: Workspace, args) -> None:
    """make new versions from the last practice run, or from your own idea"""
    parent = args.against or work.store.live()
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
        print(f"{work.store.entry(name).reason}\n\n{work.store.diff(parent, name)}")


def check(work: Workspace, args) -> None:
    """test new versions against the live one"""
    run_test(work, "check", args)


def final(work: Workspace, args) -> None:
    """test versions that passed the check, on questions that open only once"""
    run_test(work, "final", args)


def run_test(work: Workspace, stage: str, args) -> None:
    baseline = args.against or work.store.live()
    result = run_test_stage(work, stage, args.versions, baseline, args.goal, tuple(args.reference))
    terminal.show_test(result)
    print(f"\nEvery tool call is in {work.results.paths()[-1]}")


def approve(work: Workspace, args) -> None:
    """make a tested version live"""
    work.store.approve(args.version, args.by, work.results.all())
    print(f"{args.version} is live. To undo it, use rollback.")


def pr(work: Workspace, args) -> None:
    """open a pull request that makes a tested version live when it is merged"""
    baseline = args.against or work.store.live()
    if args.dry_run:
        print(preview_release(work.store, work.results, args.version, baseline))
    else:
        print(open_release(work.store, work.results, args.version, baseline, args.note))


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
    """go back to the version that was live before"""
    print(f"{work.store.rollback(args.by, args.reason)} is live again.")


# Looking around


def history(work: Workspace, args) -> None:
    """list every version, and every change of the live one"""
    terminal.show_history(work.store)


def diff(work: Workspace, args) -> None:
    """show exactly what changed between two versions"""
    print(work.store.diff(args.old, args.new))


def traces(work: Workspace, args) -> None:
    """write a web page with every saved tool call"""
    print(f"Open {write_page(work.store, work.results)} in a browser.")


def verify(work: Workspace, args) -> None:
    """check that every live version got there by the rules"""
    problems = find_problems(work.store, work.results, args.since)
    if problems:
        raise NotAllowedError("\n".join(problems))
    print(f"All good. {work.store.live()} is live, and every step to it follows the rules.")


def read_arguments(arguments: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--play", action="store_true", help="work in your own playground/ folder")
    parser.add_argument("--max-usd", type=float, default=3.0, help="stop at this cost (default 3)")
    commands = parser.add_subparsers(required=True, metavar="COMMAND")

    def command(function, name: str = "") -> argparse.ArgumentParser:
        subparser = commands.add_parser(name or function.__name__, help=function.__doc__)
        subparser.set_defaults(run=function)
        return subparser

    def add_against(subparser: argparse.ArgumentParser) -> None:
        subparser.add_argument(
            "--against", metavar="VERSION", help="use this version, not the live one"
        )

    p = command(ask)
    p.add_argument("--questions", default="practice", help="a file in questions/")
    p.add_argument("--number", type=int, default=1, help="which question in the file")
    p.add_argument("--version", help="which version answers (default: the live one)")

    p = command(practice)
    p.add_argument("--questions", default="practice", choices=["practice", "practice-wide"])
    add_against(p)

    p = command(propose)
    kind = p.add_mutually_exclusive_group()
    kind.add_argument("--tools", action="store_true", help="let the improver rewrite the tools")
    kind.add_argument("--rule", help="add your own rule")
    kind.add_argument("--workflow", action="store_true", help="let code look for corrections")
    kind.add_argument("--effort", choices=["low"], help="the same agent with less reasoning")
    p.add_argument("--by", default="unnamed", help="who had the idea")
    add_against(p)

    for function in (check, final):
        p = command(function)
        p.add_argument("versions", nargs="+")
        p.add_argument("--goal", choices=GOALS, default="better")
        p.add_argument("--reference", nargs="*", default=[], help="versions to measure only")
        add_against(p)

    p = command(approve)
    p.add_argument("version")
    p.add_argument("--by", required=True, help="your name")

    p = command(pr)
    p.add_argument("version")
    p.add_argument("--dry-run", action="store_true", help="only print the pull request")
    p.add_argument("--note", default="", help="text to add to the commit and the pull request")
    add_against(p)

    p = command(watch, "monitor")
    p.add_argument("version")

    p = command(rollback)
    p.add_argument("--by", required=True, help="your name")
    p.add_argument("--reason", required=True)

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
    work = Workspace(PLAYGROUND if args.play else ".", args.max_usd)
    args.run(work, args)
    if work.budget.spent_usd:
        print(f"Spent ${work.budget.spent_usd:.3f}.")


if __name__ == "__main__":
    try:
        main()
    except NotAllowedError as error:
        sys.exit(f"Stopped: {error}")
