# Automatic updates on Linux

Install `arcadia-telegram-bot` as a systemd user service. It starts at boot and checks
`origin/main` about once a minute. The server pulls from GitHub over HTTPS.
GitHub needs no access to the server.

## One-time setup

Use a regular account with systemd, Git, tar, Python 3.11+ and
[uv](https://docs.astral.sh/uv/getting-started/installation/). The SSH installer
clones the public repository over HTTPS if `~/arcadia-telegram-bot` is missing
on the server. It reuses an existing checkout and leaves its `origin` unchanged.
Anyone who can change that remote's `main` branch can run code as this account,
so restrict write access to the branch.

Stop any manually started copy of the bot before the first install. If you're
already on the server, run `bash deploy/install.sh` from `~/arcadia-telegram-bot`.
To install over SSH instead, run the following from your local checkout,
replacing `my-server` with your SSH alias.

```bash
bash deploy/install.sh my-server
```

Enter the bot token at the hidden prompt. The installer saves it on the
server in `~/.config/arcadia-telegram-bot/bot.env` with mode `0600`.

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
| Follow bot and update logs | `journalctl --user -u arcadia-telegram-bot -f` |
| Show deployed commit | `readlink ~/.local/share/arcadia-telegram-bot/current` |
| Restart after editing the token file | `systemctl --user restart arcadia-telegram-bot` |
| Stop the bot and disable startup | `systemctl --user disable --now arcadia-telegram-bot` |

The launcher and unit file are installed separately from the bot. Rerun the
installer to upgrade them. It reuses the saved token.
