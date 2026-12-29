"""Checks the pull request step and `verify` on a copy of the recorded history."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from outer_loop.evals.trace_store import TraceStore
from outer_loop.release import pull_request
from outer_loop.release.approval import rollback
from outer_loop.release.pull_request import open_release, preview_release
from outer_loop.release.verify import find_problems
from outer_loop.viewer.web_page import build_page, collect
from research_agent.errors import NotAllowedError
from research_agent.version_store import VersionStore

ROOT = Path(__file__).parent.parent
VERSIONS, TRACES_FOLDER = "research_agent/versions", "outer_loop/evals/traces"
STORE, TRACES = VersionStore(VERSIONS), TraceStore(TRACES_FOLDER)


def git(*arguments: str) -> str:
    return subprocess.run(["git", *arguments], check=True, capture_output=True, text=True).stdout


def commit(message: str = "change") -> None:
    git("add", ".")
    git("commit", "-qm", message)


def edit_json(path: str, change) -> None:
    data = json.loads(Path(path).read_text())
    change(data)
    Path(path).write_text(json.dumps(data, indent=2) + "\n")


@pytest.fixture
def repository(tmp_path, monkeypatch):
    """The recorded history as it was when v6 was live and v7 had passed its tests."""
    clone, remote = tmp_path / "clone", tmp_path / "remote.git"
    for folder in (VERSIONS, TRACES_FOLDER):
        shutil.copytree(ROOT / folder, clone / folder)
    monkeypatch.chdir(clone)
    edit_json(f"{VERSIONS}/log.json", lambda log: log.__delitem__(slice(2, None)))

    git("init", "-q", "--bare", str(remote))
    git("init", "-q", "-b", "main")
    settings = {"user.name": "test", "user.email": "test@example.com", "commit.gpgsign": "false"}
    for name, value in settings.items():
        git("config", name, value)
    commit("start")
    git("remote", "add", "origin", str(remote))
    git("push", "-q", "origin", "main")


@pytest.fixture
def sent(monkeypatch) -> list[tuple]:
    """Collects the pull requests instead of sending them to GitHub."""
    requests = []

    def collect_request(*request) -> str:
        requests.append(request)
        return "link"

    monkeypatch.setattr(pull_request, "create_pull_request", collect_request)
    return requests


def check_out_release(name: str) -> None:
    git("fetch", "-q", "origin", f"release/{name}")
    git("checkout", "-q", "FETCH_HEAD")


def problems(since: str | None = None) -> str:
    return " ".join(find_problems(STORE, TRACES, since))


def test_the_recorded_history_follows_the_rules():
    store, results = VersionStore(ROOT / VERSIONS), TraceStore(ROOT / TRACES_FOLDER)
    assert find_problems(store, results) == []


def test_a_release_holds_only_the_decision(repository, sent):
    assert open_release(STORE, TRACES, "v7", "v1", note="A note.") == "link"
    branch, title, body = sent[0]
    assert branch == "release/v7"
    assert title == "Release v7: New tool descriptions"
    assert body.endswith("A note.")
    assert STORE.live() == "v6"
    assert git("status", "--porcelain") == ""

    check_out_release("v7")
    assert git("diff", "--name-only", "main", "HEAD").split() == [f"{VERSIONS}/log.json"]
    changes = [(entry["action"], entry["live"]) for entry in STORE.log()[2:]]
    assert changes == [("rollback", "v1"), ("approve", "v7")]
    assert problems("main") == ""


def test_a_release_is_opened_once(repository, sent):
    open_release(STORE, TRACES, "v7", "v1")
    with pytest.raises(NotAllowedError, match="already exists"):
        open_release(STORE, TRACES, "v7", "v1")


@pytest.mark.parametrize(
    ("name", "baseline", "reason"),
    [
        ("v5", "v1", "failed a final"),
        ("v8", "v1", "not passed the check"),
        ("v7", "v6", "not passed the check"),
    ],
)
def test_a_release_needs_passed_tests(repository, sent, name, baseline, reason):
    with pytest.raises(NotAllowedError, match=reason):
        preview_release(STORE, TRACES, name, baseline)
    with pytest.raises(NotAllowedError, match=reason):
        open_release(STORE, TRACES, name, baseline)
    assert sent == []


def test_a_release_needs_an_up_to_date_log(repository, sent):
    rollback(STORE, "test", "test")
    with pytest.raises(NotAllowedError, match="differs"):
        open_release(STORE, TRACES, "v7", "v1")


@pytest.mark.parametrize(
    ("name", "reason"),
    [
        ("v5", "failed a final"),
        ("v7", "not passed the check"),
        ("v8", "not passed the check"),
    ],
)
def test_verify_finds_a_hand_written_approval(repository, name, reason):
    STORE.add_to_log("approve", name, "someone", "")
    assert reason in problems()


def test_verify_finds_an_edited_verdict(repository):
    def pass_v5(test: dict) -> None:
        test["results"]["v5"]["passed"] = True

    edit_json(f"{TRACES_FOLDER}/05-final.json", pass_v5)
    assert "the verdict on v5 does not follow" in problems()
    commit()
    assert "05-final.json was changed" in problems("HEAD~1")


def test_verify_finds_an_edited_score(repository):
    def flip_first_score(test: dict) -> None:
        first_try = test["runs"]["v6"][0]["tries"][0]
        first_try["right"] = not first_try["right"]

    edit_json(f"{TRACES_FOLDER}/09-final.json", flip_first_score)
    assert "scored wrongly" in problems()


def test_a_release_cannot_change_the_rules_too(repository, sent):
    open_release(STORE, TRACES, "v7", "v1")
    check_out_release("v7")
    Path("gate.py").write_text("BETTER = {}\n")
    commit()
    assert "must come alone" in problems("main")


def test_the_web_page_survives_any_text():
    data = collect(VersionStore(ROOT / VERSIONS), TraceStore(ROOT / TRACES_FOLDER))
    page = build_page({**data, "live": "</script>"})
    assert page.count("</script>") == 1


def test_the_history_may_move_as_a_whole(repository):
    git("mv", TRACES_FOLDER, "old_traces")
    commit("as it was before the move")
    git("mv", "old_traces", TRACES_FOLDER)
    commit("move")
    assert problems("HEAD~1") == ""


@pytest.mark.parametrize("new_path", ["hidden/05-final.json", f"{TRACES_FOLDER}/99-final.json"])
def test_verify_finds_a_hidden_or_renamed_test(repository, new_path):
    Path(new_path).parent.mkdir(exist_ok=True)
    git("mv", f"{TRACES_FOLDER}/05-final.json", new_path)
    commit()
    assert "05-final.json was changed" in problems("HEAD~1")
