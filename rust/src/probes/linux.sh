
owned_dir() {
    [ -d "$1" ] && [ ! -L "$1" ] && [ -O "$1" ] && [ -x "$1" ] && [ -w "$1" ] || return 1
    mode=$(stat -c %a "$1") || return 1
    [ "$((0$mode & 022))" -eq 0 ]
}
base="$HOME/.codex"
dir="$base/app-server-control"
sock="$dir/app-server-control.sock"
uid=$(id -u) || exit 1
case "$uid" in ''|*[!0-9]*|0) exit 1 ;; esac
[ -n "$HOME" ] && [ "${CODEX_HOME:-$base}" = "$base" ] || exit 1
owned_dir "$HOME" && owned_dir "$base" || exit 1
[ ! -L "$dir" ] || exit 1
if [ -e "$dir" ]; then
    owned_dir "$dir" || exit 1
fi
[ ! -e "$sock" ] || exit 1
if [ -L "$sock" ]; then
    runtime="/tmp/codex-daemon-$uid"
    link=$(readlink "$sock") || exit 1
    case "$link" in "$runtime/"*) ;; *) exit 1 ;; esac
    tail=${link#"$runtime/"}
    [ "${#tail}" -eq 64 ] || exit 1
    case "$tail" in *[!0-9a-f]*) exit 1 ;; esac
    [ ! -L "$runtime" ] || exit 1
    if [ -e "$runtime" ]; then
        owned_dir "$runtime" || exit 1
    fi
    [ ! -L "$link" ] && [ ! -e "$link" ] || exit 1
fi
