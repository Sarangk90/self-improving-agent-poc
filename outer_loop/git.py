"""Runs git and gh commands."""

from __future__ import annotations

import subprocess
from pathlib import Path

from research_agent.errors import NotAllowedError


def run(*command: str, cwd: Path | None = None, stdin: str | None = None) -> str:
    done = subprocess.run(command, cwd=cwd, input=stdin, capture_output=True, text=True)
    if done.returncode != 0:
        error = (done.stderr or done.stdout).strip()
        raise NotAllowedError(f"`{' '.join(command[:3])}` failed: {error}")
    return done.stdout.strip()


def git(*arguments: str, cwd: Path | None = None) -> str:
    return run("git", *arguments, cwd=cwd)


def file_at(commit: str, path: Path | str, cwd: Path | None = None) -> str | None:
    """The text of a file as it was in a commit, or None if it wasn't there yet."""
    if not git("ls-tree", "--name-only", commit, "--", str(path), cwd=cwd):
        return None
    return git("show", f"{commit}:./{path}", cwd=cwd) + "\n"


def commits_that_changed(path: Path | str, until: str = "HEAD", cwd: Path | None = None):
    """Newest first."""
    return git("log", "--format=%H", until, "--", str(path), cwd=cwd).splitlines()
