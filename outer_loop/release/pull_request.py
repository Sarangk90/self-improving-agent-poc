"""Opens a pull request that makes a tested version live.

The pull request holds one decision: a new entry in the log of live versions. Merging it is the
approval, so git records who took it. Nothing here merges.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from outer_loop.evals.trace_store import TraceStore
from outer_loop.release.approval import approve, passed_tests, rollback
from research_agent.errors import NotAllowedError
from research_agent.version_store import VersionStore

TARGET_BRANCH = "main"


def open_release(
    store: VersionStore, traces: TraceStore, name: str, baseline: str, note: str = ""
) -> str:
    """Put the release on its own branch and open the pull request. Returns its link."""
    branch = branch_for(name)
    title, body = describe_release(store, traces, name, baseline)
    refuse_if_out_of_date(store)
    if run("git", "ls-remote", "origin", f"refs/heads/{branch}"):
        raise NotAllowedError(
            f"The branch {branch} already exists, so there may be a pull request."
        )

    with tempfile.TemporaryDirectory() as folder:
        # A separate checkout, so that your own files stay as they are.
        checkout = Path(folder) / "checkout"
        run("git", "worktree", "add", "-q", "--detach", str(checkout), "FETCH_HEAD")
        try:
            shutil.copytree(store.folder, checkout / store.folder, dirs_exist_ok=True)
            shutil.copytree(traces.folder, checkout / traces.folder, dirs_exist_ok=True)
            released = VersionStore(checkout / store.folder)
            approve_in(released, traces, name, baseline)
            run("git", "add", str(store.folder), str(traces.folder), cwd=checkout)
            run("git", "commit", "-q", "-m", with_note(title, note), cwd=checkout)
            run("git", "push", "-q", "origin", f"HEAD:refs/heads/{branch}", cwd=checkout)
        finally:
            run("git", "worktree", "remove", "--force", str(checkout))
    return create_pull_request(branch, title, with_note(body, note))


def preview_release(store: VersionStore, traces: TraceStore, name: str, baseline: str) -> str:
    """The text of the pull request, without opening it."""
    title, body = describe_release(store, traces, name, baseline)
    return f"{title}\n\n{body}"


def describe_release(
    store: VersionStore, traces: TraceStore, name: str, baseline: str
) -> tuple[str, str]:
    """The title and text. Refuses, like an approval would, if the tests were not passed."""
    with tempfile.TemporaryDirectory() as folder:
        scratch = VersionStore(Path(folder) / "versions")
        shutil.copytree(store.folder, scratch.folder)
        approve_in(scratch, traces, name, baseline)

    entry, live = store.entry(name), store.live()
    title = f"Release {name}: {entry.reason.split('. ')[0]}"
    sections = [
        f"Makes **{name}** (`{entry.hash}`) the live version. The live version now is {live}.",
        f"Written by {entry.author}, starting from {entry.parent}. {entry.reason}",
        f"## Test traces, compared with {baseline}",
        *(describe_test(store, traces, name, baseline, stage) for stage in ("check", "final")),
    ]
    if live != baseline:
        sections.append(
            f"{name} was tested against {baseline} and not against {live}. So the log first "
            f"rolls {live} back to {baseline}, then approves {name}."
        )
    sections += [
        f"## What changes\n\n```diff\n{store.diff(baseline, name)}\n```",
        "Merging this approves the version. To undo it later: "
        '`uv run loop.py rollback --by NAME --reason "..."`.',
    ]
    return title, "\n\n".join(sections)


def describe_test(
    store: VersionStore, traces: TraceStore, name: str, baseline: str, stage: str
) -> str:
    candidate_hash, baseline_hash = store.entry(name).hash, store.entry(baseline).hash
    test = passed_tests(traces.all(), stage, candidate_hash, baseline_hash)[-1]
    result = test["results"][name]
    new, old = result["summary"]["right"], test["baseline"]["summary"]["right"]
    rows = [
        f"| {r['rule']} | {r['found']} | {r['limit']} | {'passed' if r['passed'] else 'FAILED'} |"
        for r in result["rules"]
    ]
    return "\n".join(
        [
            f"**{stage.capitalize()}, goal: {test['goal']}.** "
            f"{new:.0%} right. {baseline} got {old:.0%}.",
            "",
            "| Rule | Found | Limit | |",
            "|---|---|---|---|",
            *rows,
        ]
    )


def approve_in(store: VersionStore, traces: TraceStore, name: str, baseline: str) -> None:
    """Add the approval to the log, after a rollback if the baseline is not live."""
    by = f"merge of {branch_for(name)}"
    live = store.live()
    if live != baseline:
        reason = f"Makes room for {name}, which was tested against {baseline}."
        if rollback(store, by, reason) != baseline:
            raise NotAllowedError(
                f"{name} must be tested against {live}, which is live now, "
                "or against the version a rollback returns to."
            )
    approve(store, name, by, traces.all())


def refuse_if_out_of_date(store: VersionStore) -> None:
    run("git", "fetch", "-q", "origin", TARGET_BRANCH)
    log_on_target = run("git", "show", f"FETCH_HEAD:{store.log_path}")
    if json.loads(log_on_target) != store.log():
        raise NotAllowedError(
            f"Your log of live versions differs from the one in {TARGET_BRANCH}. "
            "Bring them together first."
        )


def create_pull_request(branch: str, title: str, body: str) -> str:
    request = {"head": branch, "base": TARGET_BRANCH, "title": title, "body": body}
    return run(
        *("gh", "api", "repos/{owner}/{repo}/pulls", "--input", "-", "--jq", ".html_url"),
        stdin=json.dumps(request),
    )


def branch_for(name: str) -> str:
    return f"release/{name}"


def with_note(text: str, note: str) -> str:
    return f"{text}\n\n{note}" if note else text


def run(*command: str, cwd: Path | None = None, stdin: str | None = None) -> str:
    done = subprocess.run(command, cwd=cwd, input=stdin, capture_output=True, text=True)
    if done.returncode != 0:
        error = (done.stderr or done.stdout).strip()
        raise NotAllowedError(f"`{' '.join(command[:3])}` failed: {error}")
    return done.stdout.strip()
