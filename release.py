"""Open a pull request that makes a tested version live.

The branch holds one decision: a new entry in versions/log.json. Merging it is the
approval, so git records who took it. Nothing here merges.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from versions import Store, passed_tests


def run(*args: str, cwd: Path | None = None, stdin: str | None = None) -> str:
    done = subprocess.run(args, cwd=cwd, input=stdin, capture_output=True, text=True)
    if done.returncode:
        raise SystemExit(f"`{' '.join(args[:3])}` failed: {(done.stderr or done.stdout).strip()}")
    return done.stdout.strip()


def describe(store: Store, name: str, base: str, old_live: str, evidence: list[dict]) -> str:
    """The pull request text. Every number comes from the saved test results."""
    record = store.record(name)
    lines = [f"Makes **{name}** (`{record['hash']}`) the live version. The live version now is {old_live}.", "",
             f"Written by {record['author']}, starting from {record['parent']}. {record['reason']}", "",
             f"## Test results, compared with {base}", ""]
    goal = passed_tests(evidence, "final", record["hash"], store.record(base)["hash"])[-1].get("goal", "better")
    lines += ["The goal was to be as good as before and cheaper." if goal == "cheaper" else "The goal was to get more answers right.", ""]
    for stage in ("check", "final"):
        e = passed_tests(evidence, stage, record["hash"], store.record(base)["hash"])[-1]
        old, new = e["baseline"]["summary"], e["results"][name]["summary"]
        live_now = {**e["results"], **e.get("references", {})}.get(old_live)
        also = f" {old_live}, live now, got {live_now['summary']['right']:.0%}." if live_now and old_live != base else ""
        lines += [f"**{stage.capitalize()}:** {new['right']:.0%} right. {base} got {old['right']:.0%}.{also}", "",
                  "| Rule | Found | Limit | |", "|---|---|---|---|",
                  *(f"| {r['rule']} | {r['found']} | {r['limit']} | {'passed' if r['passed'] else 'FAILED'} |" for r in e["results"][name]["rules"]), ""]
    if old_live != base:
        lines += [f"{name} was tested against {base} and not against {old_live}. So the log first rolls {old_live} back to {base}, then approves {name}.", ""]
    return "\n".join([*lines, "## What changes", "", "```diff", store.diff(base, name), "```", "",
                      "Merging this approves the version. To undo it later: `uv run loop.py rollback --by NAME --reason \"...\"`."])


def github(branch: str, target: str, title: str, body: str) -> str:
    data = json.dumps({"head": branch, "base": target, "title": title, "body": body})
    return run("gh", "api", "repos/{owner}/{repo}/pulls", "--input", "-", "--jq", ".html_url", stdin=data)


def open_pull_request(store: Store, name: str, base: str, evidence: list[dict], evidence_dir: Path, note: str = "", dry_run: bool = False,
                      target: str = "main", send=github) -> str:
    """Prepare the change in a separate checkout of `target`, so your own files stay as they are."""
    branch, old_live = f"release/{name}", store.live()
    run("git", "fetch", "-q", "origin", target)
    if json.loads(run("git", "show", f"FETCH_HEAD:./{store.root}/log.json")) != store.log():
        raise SystemExit(f"The log of live versions differs from the one in {target}. Bring them together first.")
    with tempfile.TemporaryDirectory() as folder:
        scratch = Store(Path(folder) / "versions")
        shutil.copytree(store.root, scratch.root)
        by = f"merge of {branch}"
        if old_live != base and scratch.rollback(by, f"Makes room for {name}, which was tested against {base}.") != base:
            raise SystemExit(f"{name} must be tested against {old_live}, which is live now, or against the version a rollback returns to.")
        scratch.approve(name, by, evidence)  # refuses unless the check and the final test passed
        title, body = f"Release {name}: {store.record(name)['reason'].split('. ')[0]}", describe(store, name, base, old_live, evidence)
        if dry_run:
            return f"{title}\n\n{body}"
        if run("git", "ls-remote", "origin", f"refs/heads/{branch}"):
            raise SystemExit(f"The branch {branch} already exists on GitHub, so there may already be a pull request.")
        tree = Path(folder) / "tree"
        inside = Path(run("git", "rev-parse", "--show-prefix") or ".")
        run("git", "worktree", "add", "-q", "--detach", str(tree), "FETCH_HEAD")
        try:
            shutil.copytree(scratch.root, tree / inside / store.root, dirs_exist_ok=True)
            shutil.copytree(evidence_dir, tree / inside / evidence_dir, dirs_exist_ok=True)
            run("git", "add", str(inside / store.root), str(inside / evidence_dir), cwd=tree)
            run("git", "commit", "-q", "-m", "\n\n".join(filter(None, [title, note])), cwd=tree)
            run("git", "push", "-q", "origin", f"HEAD:refs/heads/{branch}", cwd=tree)
        finally:
            run("git", "worktree", "remove", "--force", str(tree))
    return send(branch, target, title, "\n\n".join(filter(None, [body, note])))
