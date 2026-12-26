"""Fixed tmux operations on the independent, explicitly opened terminal SSH connection."""

import asyncio
import hmac
import json
import re
import secrets
from dataclasses import astuple, dataclass
from shlex import quote

import asyncssh


class Refused(Exception):
    pass


def namespace(key, owner, binding, body, account):
    if not account:
        raise Refused("changed")
    # The native account is unverifiable outside this connection for API-key/accountless use.
    principal = account if isinstance(account, tuple) else (account, body.epoch)
    context = (owner.user_id, owner.workspace_id, body.targetId, astuple(binding), body.threadId, principal)
    payload = b"codex-rc/terminal/v1\0" + json.dumps(context).encode()
    return "rc-" + hmac.digest(key, payload, "sha256").hex()[:40]


async def control(ssh, script):
    # No login script output or SSH diagnostics are exposed in the browser. Bound reads even
    # if a remote shell profile writes unexpected data.
    async with asyncio.timeout(4):
        async with ssh.create_process(
            "exec /bin/sh -c " + quote(script),
            encoding=None,
            stderr=asyncssh.DEVNULL,
            stdin=asyncssh.DEVNULL,
        ) as proc:
            try:
                await proc.stdout.readexactly(2049)
            except asyncio.IncompleteReadError as exc:
                output = exc.partial
            else:
                raise Refused("probe")
            await proc.wait_closed()
            if proc.exit_status != 0:
                raise Refused("probe")
            return output.decode("ascii").splitlines()


async def discover(ssh, namespace):
    script = f"""export LC_ALL=C
if ! command -v tmux >/dev/null; then echo unsupported; exit 0; fi
for slot in 1 2 3 4; do
    sessions=$(tmux -L "{namespace}-$slot" list-sessions -F '#{{session_name}}' 2>&1)
    if [ "$?" -ne 0 ]; then
        case "$sessions" in
          "no server running on "*|"error connecting to "*" (No such file or directory)") continue ;;
          *) exit 1 ;;
        esac
    fi
    printf '%s:%s\\n' "$slot" "$sessions"
done
"""
    rows = await control(ssh, script)
    if rows == ["unsupported"]:
        return None
    slots = {}
    for name in rows:
        match = re.fullmatch(r"([1-4]):rc\1-([a-f0-9]{32})", name)
        if not match or int(match[1]) in slots:
            raise Refused("probe")
        slots[int(match[1])] = match[2]
    return slots


@dataclass(frozen=True)
class Managed:
    namespace: str
    slot: int
    instance: str
    existing: bool

    @classmethod
    def select(cls, namespace, slots, body):
        slot = body.slot or min(slots, default=1)
        instance = slots.get(slot)
        if body.slot and body.instance != instance:
            raise Refused("slot")
        # A separate server per slot also prevents tmux keyboard shortcuts from silently
        # switching the attached client to a sibling whose close target would differ.
        return cls(f"{namespace}-{slot}", slot, instance or secrets.token_hex(16), bool(instance))

    @property
    def name(self):
        return f"rc{self.slot}-{self.instance}"

    def startup(self, body):
        command = f"tmux -L {self.namespace} -f /dev/null"
        create = (
            ""
            if self.existing
            else (
                f'{command} new-session -d -s {self.name} -x {body.cols} -y {body.rows} -c "$PWD" || exit 1\n'
            )
        )
        return create, f"exec {command} attach-session -t ={self.name}"

    async def end(self, ssh):
        # Never interpolate a browser-provided session name. Exact non-reused names ensure
        # a late close cannot terminate a replacement in the same slot.
        try:
            result = await control(ssh, f"exec tmux -L {self.namespace} kill-session -t ={self.name}")
        except (asyncssh.Error, OSError, TimeoutError, Refused, ValueError):
            raise Refused("unknown") from None
        if result:
            raise Refused("unknown")

    async def status(self, ssh):
        # Report foreground activity only. A shell can also own background jobs, so neither
        # an idle prompt nor a disconnected browser proves the task exited successfully.
        rows = await control(
            ssh,
            f"exec tmux -L {self.namespace} list-panes -s -t ={self.name} "
            "'-F' '#{pane_dead}:#{pane_pid}:#{pane_current_command}'",
        )
        if not rows:
            return "unknown"
        for row in rows:
            match = re.fullmatch(r"([01]):[0-9]+:([^:]+)", row)
            if not match:
                return "unknown"
            if match[1] == "0" and match[2] not in {"bash", "sh", "dash", "zsh", "ksh", "fish"}:
                return "active"
        return "idle"
