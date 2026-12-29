"""Checks the trace page and the pull request step on the recorded runs, with a local git remote and no GitHub."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

import traces
from release import open_pull_request
from verify import verify
from versions import Store

ROOT = Path(__file__).parent.parent


def git(*args, cwd):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A clone where v6 is live and v7 has passed its tests against v1."""
    work = tmp_path / "work"
    for folder in ("versions", "evidence"):
        shutil.copytree(ROOT / folder, work / folder)
    log = json.loads((work / "versions/log.json").read_text())[:2]
    (work / "versions/log.json").write_text(json.dumps(log, indent=2) + "\n")
    git("init", "-q", "--bare", "remote.git", cwd=tmp_path)
    git("init", "-q", "-b", "main", cwd=work)
    for k, v in {"user.name": "t", "user.email": "t@example.com", "commit.gpgsign": "false"}.items():
        git("config", k, v, cwd=work)
    git("add", ".", cwd=work)
    git("commit", "-qm", "start", cwd=work)
    git("remote", "add", "origin", str(tmp_path / "remote.git"), cwd=work)
    git("push", "-q", "origin", "main", cwd=work)
    monkeypatch.chdir(work)
    return work


def release(name, base, sent=None, **more):
    evidence = [json.loads(p.read_text()) for p in sorted(Path("evidence").glob("*.json"))]
    return open_pull_request(Store(), name, base, evidence, Path("evidence"), send=lambda *a: sent.append(a) or "url", **more)


def test_pull_request_holds_only_the_decision(repo):
    sent = []
    assert release("v7", "v1", sent, note="hello") == "url"
    branch, target, title, body = sent[0]
    assert (branch, target) == ("release/v7", "main") and body.endswith("hello") and "v6, live now, got 95%" in body
    git("fetch", "-q", "origin", "release/v7", cwd=repo)
    assert git("diff", "--name-only", "main", "FETCH_HEAD", cwd=repo).split() == ["versions/log.json"]
    log = json.loads(git("show", "FETCH_HEAD:versions/log.json", cwd=repo))
    assert [(e["action"], e["live"]) for e in log[2:]] == [("rollback", "v1"), ("approve", "v7")]
    assert Store().live() == "v6" and not git("status", "--porcelain", cwd=repo)
    with pytest.raises(SystemExit, match="already exists"):
        release("v7", "v1", sent)


@pytest.mark.parametrize("name, base, why", [("v5", "v1", "failed a final"), ("v8", "v1", "not passed the check"), ("v7", "v6", "not passed the check")])
def test_pull_request_is_refused_without_passed_tests(repo, name, base, why):
    with pytest.raises(SystemExit, match=why):
        release(name, base, [])
    assert "release/" not in git("ls-remote", "origin", cwd=repo)


def test_pull_request_is_refused_when_main_has_moved_on(repo):
    Store().rollback("t", "t")
    with pytest.raises(SystemExit, match="differs"):
        release("v7", "v1", [])


def test_trace_page_has_every_run_and_right_answer():
    data = traces.collect(ROOT / "evidence", Store(ROOT / "versions"))
    assert len(data["runs"]) == len(list((ROOT / "evidence").glob("*.json")))
    for r in data["runs"]:
        assert all(q["question"] in r["right"] for rows in r["runs"].values() for q in rows)
    html = traces.page({**data, "live": "</script>"})
    assert html.count("</script>") == 1 and json.loads(re.search(r"const D=(.*),\$=i=>", html)[1])["live"] == "</script>"


def problems(since=None):
    return " ".join(verify(Store(), Path("evidence"), since))


def change(path, edit):
    data = json.loads(Path(path).read_text())
    edit(data)
    Path(path).write_text(json.dumps(data, indent=1) + "\n")


def commit(repo):
    git("add", ".", cwd=repo)
    git("commit", "-qm", "x", cwd=repo)


def test_recorded_history_follows_the_rules():
    assert verify(Store(ROOT / "versions"), ROOT / "evidence") == []


def test_release_pull_request_passes_the_check(repo):
    release("v7", "v1", [])
    git("fetch", "-q", "origin", "release/v7", cwd=repo)
    git("checkout", "-q", "FETCH_HEAD", cwd=repo)
    assert Store().live() == "v7" and problems("main") == ""


@pytest.mark.parametrize("name, why", [("v5", "failed a final"), ("v7", "not passed the check"), ("v8", "not passed the check")])
def test_hand_written_approval_is_found(repo, name, why):
    change("versions/log.json", lambda log: log.append({"action": "approve", "live": name, "by": "me", "reason": "", "at": "2027-01-01"}))
    assert why in problems()


def test_edited_results_are_found(repo):
    def flip_verdict(e):
        e["results"]["v5"]["passed"] = True

    def flip_answer(e):
        e["runs"]["v6"][0]["tries"][0]["right"] ^= True

    change("evidence/05-final.json", flip_verdict)
    assert "verdict on v5" in problems()
    commit(repo)
    assert "05-final.json was changed" in problems("HEAD~1")
    change("evidence/09-final.json", flip_answer)
    assert "scored wrongly" in problems()


def test_live_version_cannot_change_together_with_code(repo):
    release("v7", "v1", [])
    git("fetch", "-q", "origin", "release/v7", cwd=repo)
    git("checkout", "-q", "FETCH_HEAD", cwd=repo)
    Path("gate.py").write_text("RULES = {}")
    commit(repo)
    assert "must come alone" in problems("main")
