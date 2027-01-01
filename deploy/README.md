# Automatic updates on Linux

Install `arcadia-telegram-bot` as a systemd user service. It starts at boot and checks
`origin/main` about once a minute. The server pulls from GitHub over HTTPS.
GitHub needs no access to the server.

## One-time setup

Use a Linux server running systemd with SSH, file transfer over SCP and
outbound HTTPS access. Stop any manually started copy of the bot first.
From your local checkout, replace `my-server` with an SSH alias or `user@host`.

```bash
bash deploy/install.sh my-server
```

Enter the bot token at the hidden prompt. After setup you can disconnect.
If you already have a checkout on the server, you can run
`sh deploy/install.sh` there instead.

### What the installer sets up

- **System packages.** The installer uses APT, DNF, YUM, Zypper or pacman to
  install missing tools such as Git, tar, curl and CA certificates. A regular
  account may need `sudo` or `doas` for packages and [user lingering](https://www.freedesktop.org/software/systemd/man/latest/loginctl.html),
  which lets the service start at boot and stay up after logout.
- **Service account.** A regular SSH account runs its own user service. When
  you connect as root, the installer creates or reuses the unprivileged
  `arcadia-telegram-bot` account with home `/var/lib/arcadia-telegram-bot`.
- **Python.** The installer reuses uv or installs a pinned [uv release](https://github.com/astral-sh/uv/releases/tag/0.14.0)
  in the service account's `~/.local/bin`. uv provides Python 3.13 for the
  launcher and bot without replacing the system Python.
- **Repository and token.** The installer clones the public repository into
  `~/arcadia-telegram-bot` if missing. It preserves an existing checkout and
  its `origin`. Restrict write access to that remote's `main` branch because
  its code runs as the service account. The token stays in
  `~/.config/arcadia-telegram-bot/bot.env` with mode `0600`.

All `~` paths refer to the service account's home.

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

Run these commands as the service account. For a root installation, first
open a shell on the server with `runuser -u arcadia-telegram-bot -- env XDG_RUNTIME_DIR=/run/user/$(id -u arcadia-telegram-bot) sh`.

| Task | Command |
| --- | --- |
| Follow bot and update logs | `journalctl --user -u arcadia-telegram-bot -f` |
| Show deployed commit | `readlink ~/.local/share/arcadia-telegram-bot/current` |
| Restart after editing the token file | `systemctl --user restart arcadia-telegram-bot` |
| Stop the bot and disable startup | `systemctl --user disable --now arcadia-telegram-bot` |

For [bot diagnostics](../docs/logging.md), add `LOG_LEVEL=DEBUG` on its own line
in `~/.config/arcadia-telegram-bot/bot.env` and restart the service. Remove
that line and restart to restore the default `INFO` level. This setting affects
the bot, leaving the launcher's update logs unchanged.

To follow one update, replace `1042` with its ID from the journal.

```bash
journalctl --user -u arcadia-telegram-bot --since today -o cat | grep -w 'update_id=1042'
```

The launcher and unit file are installed separately from the bot. Rerun the
installer to upgrade them. It reuses the saved token.
