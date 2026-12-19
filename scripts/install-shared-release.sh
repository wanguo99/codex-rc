#!/bin/sh
# One-time, explicit administrator action; it never deploys or runs app code.
set -eu
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
umask 077
[ "$(id -u)" = 0 ] || { echo 'Run this installer as administrator via sudo.' >&2; exit 1; }
[ "$#" = 3 ] || { echo 'Usage: install-shared-release.sh SERVICE_ACCOUNT DELEGATE_ACCOUNT[,ACCOUNT...] DEPLOYMENT_ROOT' >&2; exit 2; }
owner=$1
delegate=$2
root=$(realpath -e -- "$3")
case "$delegate" in ''|,*|*,|*,,*|*[!a-z0-9_,-]*) exit 2;; esac
case "$owner" in ''|*[!a-z0-9_-]*) exit 2;; esac
IFS=,
set -- $delegate
unset IFS
for account in "$owner" "$@"; do
  printf '%s\n' "$account" | grep -Eq '^[a-z_][a-z0-9_-]*$' || exit 2
  [ "$(id -u "$account")" != 0 ] || exit 2
done
for account do
  [ "$owner" != "$account" ] || exit 2
done
cases=$(printf '%s' "$delegate" | tr ',' '|')
case "$root" in /) exit 2;; *[!a-zA-Z0-9_./-]*) exit 2;; esac
[ "$(stat -c '%u:%a' "$root")" = "$(id -u "$owner"):700" ] || { echo 'Deployment root must remain private and owned by the service account.' >&2; exit 1; }
[ -d "$root/bin" ] && [ ! -L "$root/bin" ] && [ "$(stat -c '%u:%a' "$root/bin")" = "$(id -u "$owner"):700" ] || exit 1
publisher="$root/bin/publish-central.py"
[ -f "$publisher" ] && [ ! -L "$publisher" ] && [ "$(stat -c '%u:%a' "$publisher")" = "$(id -u "$owner"):700" ] || { echo 'Install the tested publisher as the service owner first.' >&2; exit 1; }
command=/usr/local/sbin/codex-rc-release
policy=/etc/sudoers.d/codex-rc-release
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT HUP INT TERM
cat > "$work/launcher" <<EOF
#!/bin/sh
set -eu
export PATH=/usr/local/bin:/usr/bin:/bin
case \$# in
  0) ;;
  1) [ "\$1" = --check ] || exit 2 ;;
  *) exit 2 ;;
esac
case \$(/usr/bin/id -un) in
  $owner) exec /usr/bin/python3 -I '$publisher' --root '$root' "\$@" ;;
  $cases) exec /usr/bin/sudo -n -H -u '$owner' -- '$command' "\$@" ;;
  *) echo 'Not an authorized release account.' >&2; exit 1 ;;
esac
EOF
printf '%s ALL=(%s) NOPASSWD: %s "", %s --check\n' "$delegate" "$owner" "$command" "$command" > "$work/policy"
chmod 0440 "$work/policy"
visudo -cf "$work/policy"
# Do not replace unrelated existing launcher or policy files silently.
for name in "$command" "$policy"; do
  if [ -e "$name" ] || [ -L "$name" ]; then
    [ -f "$name" ] && [ ! -L "$name" ] || exit 1
    case "$name" in "$command") cmp -s "$name" "$work/launcher";; *) cmp -s "$name" "$work/policy";; esac || { echo "Refusing to replace existing $name" >&2; exit 1; }
  fi
done
installed_command=0
installed_policy=0
if [ ! -e "$command" ]; then install -o root -g root -m 0755 "$work/launcher" "$command"; installed_command=1; fi
if [ ! -e "$policy" ]; then install -o root -g root -m 0440 "$work/policy" "$policy"; installed_policy=1; fi
if ! visudo -c; then
  [ "$installed_policy" = 0 ] || rm -f -- "$policy"
  [ "$installed_command" = 0 ] || rm -f -- "$command"
  exit 1
fi
printf 'Installed fixed publisher for %s and %s. No service was restarted.\n' "$owner" "$delegate"
