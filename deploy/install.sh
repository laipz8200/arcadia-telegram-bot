#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"

# With a host argument, send just the installer and service files over SSH.
if (( $# > 1 )); then
    echo "Usage: bash deploy/install.sh [ssh-host]" >&2
    exit 2
fi
if (( $# == 1 )); then
    COPYFILE_DISABLE=1 tar -cf - install.sh arcadia.service run.py |
        ssh -- "$1" 'set -eu
            umask 077
            dir="$HOME/.cache/arcadia-installer"
            mkdir -p "$dir"
            tar -xf - -C "$dir"'
    exec ssh -t -- "$1" 'bash ~/.cache/arcadia-installer/install.sh'
fi

repo="$HOME/arcadia-telegram-bot"
config="$HOME/.config/arcadia-telegram-bot"
state="$HOME/.local/share/arcadia-telegram-bot"
units="$HOME/.config/systemd/user"
export PATH="$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin"

if [[ ! -f "$repo/main.py" || ! -f "$repo/uv.lock" ]] || ! git -C "$repo" remote get-url origin >/dev/null; then
    echo "Clone Arcadia into $repo with an origin remote first." >&2
    exit 1
fi
if ! command -v uv >/dev/null; then
    echo "Install uv for this account first." >&2
    exit 1
fi

mkdir -p "$config" "$state" "$units"
if [[ ! -s "$config/bot.env" ]]; then
    read -rsp 'Telegram bot token: ' token
    echo
    [[ -n "$token" ]] || { echo "A token is required." >&2; exit 1; }
    printf 'TELEGRAM_BOT_TOKEN=%s\n' "$token" > "$config/bot.env"
    unset token
fi
chmod 600 "$config/bot.env"

if [[ $(loginctl show-user "$(id -un)" -p Linger --value) != yes ]]; then
    loginctl enable-linger "$(id -un)"
fi
install -m 600 run.py "$state/run.py"
install -m 644 arcadia.service "$units/arcadia.service"
systemctl --user daemon-reload

# Leave the existing pane alone. The operator can stop its poller at handoff.
while tmux list-panes -a -F '#{pane_current_command} #{pane_current_path}' 2>/dev/null |
        grep -Fxq "uv $repo"; do
    read -rp 'Stop the bot with Ctrl+C in its tmux pane, then press Enter here. '
done

systemctl --user enable arcadia.service
systemctl --user restart arcadia.service
echo 'Arcadia launcher started. Follow deployments with journalctl --user -u arcadia -f'
