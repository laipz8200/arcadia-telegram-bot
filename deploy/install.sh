#!/bin/sh
set -eu
umask 077
cd "$(dirname "$0")"
app=arcadia-telegram-bot
unit="$app.service"

# The remote machine may not have Bash, Git or tar yet.
if [ "$#" -gt 1 ]; then
    echo "Usage: bash deploy/install.sh [ssh-host]" >&2
    exit 2
fi
if [ "$#" -eq 1 ]; then
    ssh -- "$1" 'umask 077; mkdir -p "$HOME/.cache/arcadia-telegram-bot/installer"'
    scp -q -- install.sh "$unit" run.py "$1:.cache/arcadia-telegram-bot/installer/"
    exec ssh -t -- "$1" 'sh "$HOME/.cache/arcadia-telegram-bot/installer/install.sh"'
fi

fail() {
    echo "$*" >&2
    exit 1
}

have() { command -v "$1" >/dev/null 2>&1; }

admin() (
    umask 022
    if [ "$(id -u)" = 0 ]; then
        "$@"
    elif have sudo; then
        sudo -- "$@"
    elif have doas; then
        doas "$@"
    else
        fail "Administrator access is needed to run $*. Use an account with sudo or doas."
    fi
)

install_packages() {
    set --
    for tool in git tar; do
        have "$tool" || set -- "$@" "$tool"
    done
    if [ "$(id -u)" = 0 ]; then
        have runuser || set -- "$@" util-linux
        if ! have useradd; then
            if have apt-get; then
                set -- "$@" passwd
            elif have dnf || have yum; then
                set -- "$@" shadow-utils
            else
                set -- "$@" shadow
            fi
        fi
    fi
    if ! have uv; then
        have curl || set -- "$@" curl
        have gzip || set -- "$@" gzip
        have sha256sum || set -- "$@" coreutils
    fi
    if [ ! -s /etc/ssl/certs/ca-certificates.crt ] && [ ! -s /etc/pki/tls/certs/ca-bundle.crt ] &&
            [ ! -s /etc/ssl/ca-bundle.pem ] && [ ! -s /etc/ssl/cert.pem ]; then
        set -- "$@" ca-certificates
    fi
    if have apt-get && [ ! -e /usr/lib/systemd/user/dbus.socket ] && [ ! -e /lib/systemd/user/dbus.socket ]; then
        set -- "$@" dbus-user-session
    fi
    [ "$#" -gt 0 ] || return 0
    echo "Installing missing system packages: $*"
    if have apt-get; then
        admin apt-get update
        admin env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "$@"
    elif have dnf; then
        admin dnf install -y "$@"
    elif have yum; then
        admin yum install -y "$@"
    elif have zypper; then
        admin zypper --non-interactive install "$@"
    elif have pacman; then
        admin pacman -S --needed --noconfirm "$@"
    else
        fail "No supported package manager found. Missing packages: $*"
    fi
}

install_uv() (
    # Pin the official installer and verify it before executing it as the bot user.
    installer=$(mktemp)
    trap 'rm -f "$installer"' EXIT
    curl -fsSL --proto '=https' --retry 3 -o "$installer" \
        https://github.com/astral-sh/uv/releases/download/0.14.0/uv-installer.sh
    digest=1cf969be5fcc047c827961e3d01261692caa370a456a3c422cdb1e8baed247f3
    printf '%s  %s\n' "$digest" "$installer" | sha256sum -c -
    UV_UNMANAGED_INSTALL="$HOME/.local/bin" sh "$installer"
)

export PATH=/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin
# Tools in root's home are unavailable to the dedicated service account.
if [ "$(id -u)" != 0 ]; then
    PATH="$HOME/.local/bin:$PATH"
fi
[ -d /run/systemd/system ] && have systemctl && have loginctl ||
    fail "This installer needs a Linux server running systemd."
install_packages

# Never run an automatically updated Git checkout as root.
if [ "$(id -u)" = 0 ]; then
    home="/var/lib/$app"
    if ! id "$app" >/dev/null 2>&1; then
        [ ! -e "$home" ] && [ ! -L "$home" ] || fail "$home already exists. Use a regular SSH account."
        useradd --system --create-home --home-dir "$home" --shell "$(command -v nologin)" "$app"
    fi
    uid=$(id -u "$app")
    [ "$uid" != 0 ] && [ "$(getent passwd "$app" | cut -d: -f6)" = "$home" ] ||
        fail "The existing $app account uses a different home or UID. Use a regular SSH account."
    loginctl enable-linger "$app"
    systemctl start "user@$uid.service"
    tar -cf - install.sh "$unit" run.py | runuser -u "$app" -- sh -c '
        set -eu
        umask 077
        dir="$HOME/.cache/arcadia-telegram-bot/installer"
        mkdir -p "$dir"
        tar -xf - -C "$dir"'
    exec runuser -u "$app" -- env HOME="$home" sh "$home/.cache/$app/installer/install.sh"
fi

repo="$HOME/$app"
config="$HOME/.config/$app"
state="$HOME/.local/share/$app"
units="$HOME/.config/systemd/user"

if [ ! -e "$repo" ] && [ ! -L "$repo" ]; then
    git clone --origin origin --branch main --single-branch \
        https://github.com/laipz8200/arcadia-telegram-bot.git "$repo"
fi
if [ ! -e "$repo/.git" ] || [ ! -f "$repo/main.py" ] || [ ! -f "$repo/uv.lock" ]; then
    fail "$repo exists but isn't an arcadia-telegram-bot checkout. Move it aside or restore the clone first."
fi
if ! git -C "$repo" remote get-url origin >/dev/null 2>&1; then
    fail "Configure an origin remote for $repo before installing."
fi

mkdir -p "$config" "$state" "$units"
if ! have uv; then
    install_uv
fi
if [ ! -x "$state/launcher/bin/python" ]; then
    uv venv --python 3.13 "$state/launcher"
fi

uid=$(id -u)
export XDG_RUNTIME_DIR="/run/user/$uid"
unset DBUS_SESSION_BUS_ADDRESS
if [ "$(loginctl show-user "$uid" -p Linger --value 2>/dev/null || :)" != yes ]; then
    loginctl --no-ask-password enable-linger "$uid" || admin loginctl enable-linger "$uid"
fi
if ! systemctl --user show -p Version >/dev/null 2>&1; then
    admin systemctl start "user@$uid.service"
fi

if [ ! -s "$config/bot.env" ]; then
    [ -t 0 ] || fail "Run the installer from an interactive terminal to enter the bot token."
    printf 'Telegram bot token: '
    tty_settings=$(stty -g)
    trap 'stty "$tty_settings"' EXIT
    trap 'exit 1' HUP INT TERM
    stty -echo
    IFS= read -r token
    stty "$tty_settings"
    trap - EXIT HUP INT TERM
    echo
    [ -n "$token" ] || fail "A token is required."
    printf 'TELEGRAM_BOT_TOKEN=%s\n' "$token" > "$config/bot.env"
    unset token
fi
chmod 600 "$config/bot.env"

install -m 600 run.py "$state/run.py"
install -m 644 "$unit" "$units/$unit"
systemctl --user daemon-reload
systemctl --user enable "$unit"
systemctl --user restart "$unit"
echo "Started $unit as $(id -un)."
echo "Follow deployments as this user with journalctl --user -u $app -f"
