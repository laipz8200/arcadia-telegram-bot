import os
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("fcntl")
from deploy import run


def test_fetch_only_tracks_main(tmp_path, monkeypatch):
    def git(*args):
        return subprocess.check_output(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@example.org", *args],
            text=True,
        ).strip()

    monkeypatch.chdir(tmp_path)
    git("init", "-q", "-b", "main")
    Path("local").write_text("initial")
    git("add", "local")
    git("commit", "-qm", "main")
    git("checkout", "-qb", "feature")
    git("commit", "--allow-empty", "-qm", "feature")
    git("clone", "-q", ".", "server")
    git("checkout", "-q", "main")
    git("commit", "--allow-empty", "-qm", "update")
    main = git("rev-parse", "HEAD")
    monkeypatch.chdir("server")
    Path("local").write_text("keep")

    assert run.fetch_main() == main
    assert git("branch", "--show-current") == "feature"
    assert Path("local").read_text() == "keep"


def test_check_does_not_start_bot_or_pass_token(tmp_path, monkeypatch):
    for name in (".git", "main.py", "uv.lock"):
        (tmp_path / name).touch()

    def prepare(revision, directory):
        assert revision == "abc"
        assert directory != tmp_path
        assert "TELEGRAM_BOT_TOKEN" not in os.environ
        assert "UV_PROJECT_ENVIRONMENT" not in os.environ

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["run.py", "--check"])
    monkeypatch.setattr(run, "fetch_main", lambda: "abc")
    monkeypatch.setattr(run, "prepare", prepare)
    monkeypatch.setattr(
        os,
        "environ",
        {"TELEGRAM_BOT_TOKEN": "dummy", "UV_PROJECT_ENVIRONMENT": "shared"},
    )
    monkeypatch.setattr(run.Bot, "start", lambda *_: pytest.fail("started bot"))
    run.main()


def test_updates_keep_the_last_working_release(tmp_path, monkeypatch):
    first, broken, crash, fixed = (c * 40 for c in "abcd")
    revisions = iter([first, first, broken, crash, crash, fixed])
    attempts = []
    starts = []

    class FakeBot:
        def start(self, release):
            starts.append(release.name)

        def running(self, seconds=0):
            return bool(starts) and starts[-1] != crash

    def prepare(revision, directory):
        assert directory.is_dir()
        attempts.append(revision)
        if revision == broken:
            raise subprocess.CalledProcessError(1, "uv sync")

    state = tmp_path / "data"
    state.mkdir()
    home_link = tmp_path / "link"
    home_link.symlink_to(state)
    monkeypatch.setattr(run, "STATE", home_link)
    monkeypatch.setattr(run, "fetch_main", lambda: next(revisions))
    monkeypatch.setattr(run, "prepare", prepare)
    monkeypatch.setattr(run.time, "sleep", lambda _: None)
    with pytest.raises(StopIteration):
        run.supervise(FakeBot())

    # No restart for unchanged main or a failed sync. A startup crash rolls back once.
    assert attempts == [first, broken, crash, fixed]
    assert starts == [first, crash, first, fixed]
    assert (home_link / "current").resolve(strict=True) == state / fixed
    assert {path.name for path in state.iterdir()} == {"current", fixed}
