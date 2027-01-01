#!/usr/bin/env python3
"""Run arcadia-telegram-bot in the foreground and follow origin/main from the server."""

import argparse
import fcntl
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path

STATE = Path.home() / ".local/share/arcadia-telegram-bot"
POLL_SECONDS = 60
STARTUP_SECONDS = 10


def fetch_main() -> str:
    # Update only the remote-tracking ref. Leave the operator's checkout alone.
    subprocess.run(
        [
            "git",
            "fetch",
            "--quiet",
            "--no-tags",
            "--no-write-fetch-head",
            "origin",
            "+refs/heads/main:refs/remotes/origin/main",
        ],
        check=True,
        timeout=45,
    )
    return subprocess.check_output(
        ["git", "rev-parse", "--verify", "refs/remotes/origin/main^{commit}"],
        text=True,
    ).strip()


def prepare(revision: str, directory: Path) -> None:
    print(f"Preparing main at {revision}", flush=True)
    archive = subprocess.check_output(["git", "archive", revision])
    subprocess.run(["tar", "-x"], cwd=directory, input=archive, check=True)
    subprocess.run(
        ["uv", "sync", "--locked", "--no-dev"],
        cwd=directory,
        check=True,
        timeout=300,
    )


class Bot:
    def __init__(self, token: str):
        self.token = token
        self.process: subprocess.Popen | None = None

    def stop(self) -> None:
        if self.process is None:
            return
        self.process.terminate()
        try:
            self.process.wait(timeout=30)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
        self.process = None

    def start(self, release: Path) -> None:
        self.stop()
        print(f"Starting {release.name}", flush=True)
        self.process = subprocess.Popen(
            [".venv/bin/python", "-m", "main"],
            cwd=release,
            env={**os.environ, "TELEGRAM_BOT_TOKEN": self.token},
            start_new_session=True,
        )

    def running(self, seconds: int = 0) -> bool:
        if self.process is None:
            return False
        try:
            self.process.wait(timeout=seconds)
        except subprocess.TimeoutExpired:
            return True
        return False


def deploy(bot: Bot, release: Path) -> bool:
    # The venv must be built at its final path. Only move the symlink.
    if release.exists():
        shutil.rmtree(release)
    release.mkdir()
    pending = STATE / "next"
    published = False
    try:
        prepare(release.name, release)
        pending.unlink(missing_ok=True)
        pending.symlink_to(release.name)
        bot.start(release)
        try:
            if not bot.running(STARTUP_SECONDS):
                print(f"Startup failed for {release.name}", flush=True)
                return False
            pending.replace(STATE / "current")
            published = True
        except OSError:
            bot.stop()
            raise
        print(f"Deployed {release.name}", flush=True)
        return True
    finally:
        if not published:
            pending.unlink(missing_ok=True)
            shutil.rmtree(release, ignore_errors=True)


def supervise(bot: Bot) -> None:
    current = STATE / "current"
    active = rejected = None
    if current.is_symlink():
        target = os.readlink(current)
        if not re.fullmatch(r"[0-9a-f]{40}", target):
            raise SystemExit(f"Unexpected release link: {current}")
        active = STATE / target
        bot.start(active)
    while True:
        try:
            release = STATE / fetch_main()
            if release not in (active, rejected):
                if deploy(bot, release):
                    previous, active = active, release
                    if previous:
                        shutil.rmtree(previous)
                else:
                    # Don't interrupt a working bot repeatedly for the same bad commit.
                    rejected = release
        except (OSError, subprocess.SubprocessError) as error:
            print(f"Update failed: {error}", flush=True)

        if not bot.running():
            if not active:
                raise SystemExit("No working release. Fix the error above and retry.")
            bot.start(active)
        time.sleep(POLL_SECONDS)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="prepare main without starting a bot"
    )
    args = parser.parse_args()
    if not all(Path(name).exists() for name in (".git", "main.py", "uv.lock")):
        parser.error("Run this command from the arcadia-telegram-bot repository root.")

    # Only the polling process needs the token. Each release owns its environment.
    token = os.environ.pop("TELEGRAM_BOT_TOKEN", "")
    os.environ.pop("VIRTUAL_ENV", None)
    os.environ.pop("UV_PROJECT_ENVIRONMENT", None)
    os.environ.pop("PYTHONPATH", None)
    os.environ["GIT_TERMINAL_PROMPT"] = "0"
    if not shutil.which("uv"):
        os.environ["PATH"] = (
            f"{Path.home()}/.local/bin:{os.environ.get('PATH', os.defpath)}"
        )
    if args.check:
        with tempfile.TemporaryDirectory() as directory:
            prepare(fetch_main(), Path(directory))
        return
    if not token:
        raise SystemExit("Set TELEGRAM_BOT_TOKEN before starting arcadia-telegram-bot.")

    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (STATE / "lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("arcadia-telegram-bot is already running.") from None
        bot = Bot(token)
        signal.signal(signal.SIGTERM, signal.default_int_handler)
        signal.signal(signal.SIGHUP, signal.default_int_handler)
        try:
            supervise(bot)
        except KeyboardInterrupt:
            pass
        finally:
            bot.stop()


if __name__ == "__main__":
    main()
