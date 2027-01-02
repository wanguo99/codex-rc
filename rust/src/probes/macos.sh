owned_dir() {
    [ -d "$1" ] && [ ! -L "$1" ] && [ -O "$1" ] && [ -x "$1" ] && [ -w "$1" ] || return 1
    mode=$(stat -f %Lp "$1") || return 1
    [ "$((0$mode & 022))" -eq 0 ]
}
base="$HOME/.codex"
dir="$base/app-server-control"
socket="$dir/app-server-control.sock"
[ -n "$HOME" ] && [ "$(id -u)" -gt 0 ] && [ "${CODEX_HOME:-$base}" = "$base" ] || exit 1
owned_dir "$HOME" && owned_dir "$base" || exit 1
[ ! -L "$dir" ] || exit 1
if [ -e "$dir" ]; then
    owned_dir "$dir" || exit 1
fi
[ ! -e "$socket" ] && [ ! -L "$socket" ] || exit 1
