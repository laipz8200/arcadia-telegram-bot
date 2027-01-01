# Automatic updates on Linux

Install Arcadia once as a systemd user service. It starts at boot and checks
`origin/main` about once a minute. The server pulls from GitHub over HTTPS.
GitHub needs no access to the server.

## One-time setup

Use a regular account with systemd, Git, tar, Python 3.11+ and
[uv](https://docs.astral.sh/uv/getting-started/installation/). The installer
uses the existing clone at `~/arcadia-telegram-bot`. Anyone who can change
its `origin/main` can run code as this account, so restrict write access to
the branch.

From the repository on your computer, run this command with your SSH alias.
You can do this before merging the installer into `main`.

```bash
bash deploy/install.sh my-server
```

Enter the bot token at the hidden prompt. The installer saves it on the
server in `~/.config/arcadia-telegram-bot/bot.env` with mode `0600`.
If it detects `uv` running in the clone in tmux, it waits for you to press
**Ctrl+C** in the bot's pane and **Enter** in the installer. Stop any other
manually started poller before installing.

You can now disconnect. The installer enables [user lingering](https://www.freedesktop.org/software/systemd/man/latest/loginctl.html)
so the service runs after logout and starts at boot. If your server requires
administrator permission for this, run `sudo loginctl enable-linger "$USER"`
on the server and rerun the installer.

## After setup

Push or merge to `main` as usual. A new commit gets its own directory under
`~/.local/share/arcadia-telegram-bot/`. The launcher runs
[`uv sync --locked --no-dev`](https://docs.astral.sh/uv/concepts/projects/sync/)
while the old bot continues running. It skips the test suite and leaves the
checkout and its virtual environment untouched.

Once dependencies are ready, the launcher stops the old poller and starts
the new one. If it exits within 10 seconds, the previous release starts
again, when available. The launcher skips that failed commit until restart.
After a successful switch it removes the old release. Revert a change on
`main` to roll it back later.

Run these commands on the server as needed.

| Task | Command |
| --- | --- |
| Follow bot and update logs | `journalctl --user -u arcadia -f` |
| Show deployed commit | `readlink ~/.local/share/arcadia-telegram-bot/current` |
| Restart after editing the token file | `systemctl --user restart arcadia` |
| Stop the bot and disable startup | `systemctl --user disable --now arcadia` |

The launcher and unit file are installed separately from the bot. Rerun the
installer to upgrade them. It reuses the saved token.
