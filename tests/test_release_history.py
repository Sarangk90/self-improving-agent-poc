"""Checks releases, rollbacks and `verify` in a Git repository with the recorded history."""

import json
import shutil
from pathlib import Path

import pytest

from outer_loop.git import git
from outer_loop.release import pull_request
from outer_loop.release.live_config import plan_release, plan_rollback
from outer_loop.release.pull_request import open_pull_request
from outer_loop.release.verify import find_problems, only_moved
from outer_loop.viewer.web_page import build_page, collect
from outer_loop.workspace import CONFIG, EXPERIMENTS, TRACES, Workspace
from research_agent.errors import NotAllowedError

ROOT = Path(__file__).parent.parent


def commit(message: str = "change") -> None:
    git("add", "--all")
    git("commit", "-qm", message)


def make_live(name: str) -> None:
    """By hand, without any tests."""
    CONFIG.write_text(Workspace().experiments.config(name).to_toml())
    commit(f"{name} is live")


def problems(since: str = "HEAD~1") -> str:
    return " ".join(find_problems(Workspace(), since))


def edit_trace(name: str, change) -> None:
    path = TRACES / name
    data = json.loads(path.read_text())
    change(data)
    path.write_text(json.dumps(data))


@pytest.fixture
def repository(tmp_path, monkeypatch):
    """All recorded experiments and traces, with v1 live. So v6 and v7 are ready for release."""
    clone, remote = tmp_path / "clone", tmp_path / "remote.git"
    for folder in (EXPERIMENTS, TRACES):
        shutil.copytree(ROOT / folder, clone / folder)
    (clone / CONFIG).parent.mkdir()
    monkeypatch.chdir(clone)
    git("init", "-q", "--bare", str(remote))
    git("init", "-q", "-b", "main")
    settings = {"user.name": "test", "user.email": "test@example.com", "commit.gpgsign": "false"}
    for name, value in settings.items():
        git("config", name, value)
    make_live("v1")
    git("remote", "add", "origin", str(remote))
    git("push", "-q", "origin", "main")


@pytest.fixture
def sent(monkeypatch) -> list[tuple]:
    """Collects the pull requests instead of sending them to GitHub."""
    requests = []

    def collect_request(*request) -> str:
        requests.append(request)
        return "link"

    monkeypatch.setattr(pull_request, "send_to_github", collect_request)
    return requests


def test_the_recorded_history_follows_the_rules():
    assert find_problems(Workspace(ROOT)) == []


# Releases


def test_a_release_changes_only_the_live_config(repository, sent):
    change = plan_release(Workspace(), "v7")
    assert open_pull_request(change, note="A note.") == "link"
    branch, title, body = sent[0]
    assert branch == "release/v7"
    assert title == "Release v7: New tool descriptions"
    assert body.endswith("A note.")
    assert Workspace().live() == "v1"
    assert git("status", "--porcelain") == ""

    git("fetch", "-q", "origin", "release/v7")
    git("checkout", "-q", "FETCH_HEAD")
    assert git("diff", "--name-only", "main", "HEAD") == str(CONFIG)
    assert Workspace().live() == "v7"
    assert problems("main") == ""


def test_a_release_is_opened_once(repository, sent):
    change = plan_release(Workspace(), "v7")
    open_pull_request(change)
    with pytest.raises(NotAllowedError, match="already exists"):
        open_pull_request(change)


def test_a_release_starts_from_the_config_on_main(repository, sent):
    change = plan_release(Workspace(), "v7")
    make_live("v6")
    with pytest.raises(NotAllowedError, match="differs"):
        open_pull_request(change)


@pytest.mark.parametrize(
    ("live", "name", "reason"),
    [
        ("v1", "v5", "failed a holdout"),
        ("v1", "v8", "not passed the validation set"),
        ("v6", "v7", "not passed the validation set against v6"),
    ],
)
def test_a_release_needs_passed_tests(repository, live, name, reason):
    if live != "v1":
        make_live(live)
    with pytest.raises(NotAllowedError, match=reason):
        plan_release(Workspace(), name)
    make_live(name)
    assert reason in problems()


def test_a_rollback_needs_no_new_tests(repository, sent):
    with pytest.raises(NotAllowedError, match="nothing to roll back"):
        plan_rollback(Workspace(), "too early")
    make_live("v7")
    git("push", "-q", "origin", "main")
    open_pull_request(plan_rollback(Workspace(), "The records were fixed."))
    assert sent[0][1] == "Roll back from v7 to v1"

    git("fetch", "-q", "origin", "rollback/v7-to-v1")
    git("checkout", "-q", "FETCH_HEAD")
    assert Workspace().live() == "v1"
    assert problems("main") == ""


# What `verify` finds


def test_a_new_config_must_come_alone(repository):
    CONFIG.write_text(Workspace().experiments.config("v7").to_toml())
    Path("gate.py").write_text("BETTER = {}\n")
    commit()
    assert "must come alone, but gate.py changed too" in problems()


def test_a_config_edited_by_hand(repository):
    CONFIG.write_text(CONFIG.read_text().replace('"medium"', '"high"'))
    commit()
    assert "is not one of the versions" in problems()


def test_an_edited_verdict(repository):
    def pass_v5(test: dict) -> None:
        test["results"]["v5"]["passed"] = True

    edit_trace("05-final.json", pass_v5)
    commit()
    assert "the verdict on v5 does not follow" in problems()
    assert "05-final.json was changed" in problems()


def test_an_edited_score(repository):
    def flip_first_score(test: dict) -> None:
        first_try = test["runs"]["v6"][0]["tries"][0]
        first_try["right"] = not first_try["right"]

    edit_trace("09-final.json", flip_first_score)
    commit()
    assert "scored wrongly" in problems()


@pytest.mark.parametrize("new_path", ["hidden/05-final.json", f"{TRACES}/99-final.json"])
def test_a_hidden_or_renamed_trace(repository, new_path):
    Path(new_path).parent.mkdir(exist_ok=True)
    git("mv", f"{TRACES}/05-final.json", new_path)
    commit()
    assert "05-final.json was changed" in problems()


def test_the_records_may_move_as_a_whole(repository):
    git("mv", str(TRACES), "old_traces")
    commit("as it was before the move")
    git("mv", "old_traces", str(TRACES))
    commit("move")
    assert problems() == ""


def test_the_web_page_survives_any_text():
    page = build_page({**collect(Workspace(ROOT)), "live": "</script>"})
    assert page.count("</script>") == 1


@pytest.mark.parametrize(
    ("old", "new", "allowed"),
    [
        ("check-1", "validation-1", True),  # from before the project used the usual terms
        ("final-2", "test-2", True),
        ("final-2", "test-6", False),  # this would open a used holdout set again
        ("test-2", "test-6", False),
    ],
)
def test_datasets_keep_their_names(old, new, allowed):
    folder = "outer_loop/evals/datasets"
    assert only_moved([f"{folder}/{old}.json", f"{folder}/{new}.json"]) is allowed
