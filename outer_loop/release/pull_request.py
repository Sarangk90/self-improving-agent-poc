"""Opens a pull request that changes the live config.

Merging it is the approval, so Git records who took the decision. Nothing here merges.
"""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

from outer_loop.git import file_at, git, run
from outer_loop.release.live_config import Change
from outer_loop.workspace import CONFIG, EXPERIMENTS, TRACES
from research_agent.errors import NotAllowedError

TARGET_BRANCH = "main"


def open_pull_request(change: Change, note: str = "") -> str:
    """Put the change on its own branch and open the pull request. Returns its link."""
    git("fetch", "-q", "origin", TARGET_BRANCH)
    if file_at("FETCH_HEAD", CONFIG) != CONFIG.read_text():
        raise NotAllowedError(f"Your {CONFIG} differs from the one in {TARGET_BRANCH}.")
    if git("ls-remote", "origin", f"refs/heads/{change.branch}"):
        raise NotAllowedError(f"The branch {change.branch} already exists.")

    with tempfile.TemporaryDirectory() as folder:
        # A separate checkout, so that your own files stay as they are.
        checkout = Path(folder) / "checkout"
        git("worktree", "add", "-q", "--detach", str(checkout), "FETCH_HEAD")
        try:
            (checkout / CONFIG).write_text(change.config.to_toml())
            for evidence in (EXPERIMENTS, TRACES):
                shutil.copytree(evidence, checkout / evidence, dirs_exist_ok=True)
            git("add", str(CONFIG), str(EXPERIMENTS), str(TRACES), cwd=checkout)
            git("commit", "-q", "-m", with_note(change.title, note), cwd=checkout)
            git("push", "-q", "origin", f"HEAD:refs/heads/{change.branch}", cwd=checkout)
        finally:
            git("worktree", "remove", "--force", str(checkout))
    return send_to_github(change.branch, change.title, with_note(change.body, note))


def send_to_github(branch: str, title: str, body: str) -> str:
    request = {"head": branch, "base": TARGET_BRANCH, "title": title, "body": body}
    return run(
        *("gh", "api", "repos/{owner}/{repo}/pulls", "--input", "-", "--jq", ".html_url"),
        stdin=json.dumps(request),
    )


def with_note(text: str, note: str) -> str:
    return f"{text}\n\n{note}" if note else text
