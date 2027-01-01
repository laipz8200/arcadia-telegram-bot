#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
unit=arcadia-telegram-bot.service

# With a host argument, send just the installer and service files over SSH.
if (( $# > 1 )); then
    echo "Usage: bash deploy/install.sh [ssh-host]" >&2
    exit 2
fi
if (( $# == 1 )); then
    COPYFILE_DISABLE=1 tar -cf - install.sh "$unit" run.py |
        ssh -- "$1" 'set -eu
            umask 077
            dir="$HOME/.cache/arcadia-telegram-bot/installer"
            mkdir -p "$dir"
            tar -xf - -C "$dir"'
    exec ssh -t -- "$1" 'bash ~/.cache/arcadia-telegram-bot/installer/install.sh'
fi

repo="$HOME/arcadia-telegram-bot"
config="$HOME/.config/arcadia-telegram-bot"
state="$HOME/.local/share/arcadia-telegram-bot"
units="$HOME/.config/systemd/user"
export PATH="$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin"

if ! command -v uv >/dev/null; then
    echo "Install uv for this account first." >&2
    exit 1
fi

if [[ ! -e "$repo" && ! -L "$repo" ]]; then
    git clone --origin origin --branch main --single-branch \
        https://github.com/laipz8200/arcadia-telegram-bot.git "$repo"
fi
if [[ ! -e "$repo/.git" || ! -f "$repo/main.py" || ! -f "$repo/uv.lock" ]]; then
    echo "$repo exists but isn't an arcadia-telegram-bot checkout. Move it aside or restore the clone first." >&2
    exit 1
fi
if ! git -C "$repo" remote get-url origin >/dev/null 2>&1; then
    echo "Configure an origin remote for $repo before installing." >&2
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
install -m 644 "$unit" "$units/$unit"
systemctl --user daemon-reload
systemctl --user enable "$unit"
systemctl --user restart "$unit"
echo 'arcadia-telegram-bot started. Follow deployments with journalctl --user -u arcadia-telegram-bot -f'
