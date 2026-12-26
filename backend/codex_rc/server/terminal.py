"""Explicitly opened interactive PTYs, independent of Codex transports."""

import asyncio
import contextlib
import json
import secrets
from base64 import b64decode, b64encode
from pathlib import PureWindowsPath
from time import monotonic
from typing import Literal
from uuid import UUID

import asyncssh
from fastapi import HTTPException, WebSocket, WebSocketDisconnect
from pydantic import Field

from ..domain import Conflict
from ..rpc import RpcError
from .registry import SavedCredentialsUnavailable
from .browser_login import session_token
from .schemas import StrictBody
from .terminal_mux import Managed, Refused, discover, namespace
from .ssh_connector import open_pinned_ssh
from .vault import CredentialVault, read_vault_key, VaultUnavailable

PROTOCOL = "codex-rc-terminal-v1"
IDLE = 1800
STALL = 10


class Size(StrictBody):
    cols: int = Field(ge=2, le=500, strict=True)
    rows: int = Field(ge=1, le=300, strict=True)


class Open(Size):
    type: Literal["open"]
    targetId: str = Field(min_length=1, max_length=128)
    threadId: str = Field(min_length=1, max_length=128)
    epoch: str = Field(min_length=1, max_length=128)
    pageId: UUID
    # Absent on older clients, which can only open a transient shell.
    slot: int | None = Field(default=None, ge=0, le=4, strict=True)
    instance: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    defaultDirectory: bool = Field(default=False, strict=True)


class Resize(Size):
    type: Literal["resize"]


def startup(cwd, windows, launch=None):
    if (
        not isinstance(cwd, str)
        or (not windows and not cwd.startswith("/"))
        or len(cwd) > 4096
        or any(ord(c) < 32 for c in cwd)
    ):
        raise Refused("directory")
    # Only base64 and a server nonce cross the login shell parser. No terminal
    # keystrokes are injected. Confirm the directory before accepting input.
    encoded = b64encode(cwd.encode()).decode()
    if windows:
        path = PureWindowsPath(cwd)
        if not path.is_absolute() or path.drive.startswith(("\\\\?\\", "\\\\.\\")):
            raise Refused("directory")
    return directory_command(encoded, windows, launch=launch)


DIRECTORY_ISSUES = {
    "empty": "会话未提供工作目录",
    "invalid": "会话工作目录格式无效或路径过长",
    "missing": "会话工作目录不存在",
    "denied": "没有权限进入会话工作目录",
    "file": "会话路径不是目录",
    "drive": "工作目录所在的驱动器不可用",
    "unavailable": "系统无法切换到会话工作目录",
}


def directory_command(encoded, windows, issue="", launch=None):
    marker = "rc" + secrets.token_hex(16)
    if windows:
        script = (
            f"$reason='{issue}';"
            "if (!$reason) {try {"
            f"$d=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{encoded}'));"
            "$item=Get-Item -LiteralPath $d -Force -ErrorAction Stop;"
            "if (!$item.PSIsContainer) {$reason='file'} else {Set-Location -LiteralPath $d -ErrorAction Stop}"
            "} catch [System.Management.Automation.DriveNotFoundException] {$reason='drive'}"
            " catch { $reason=switch ($_.CategoryInfo.Category.ToString()) {"
            "'PermissionDenied' {'denied'} 'ObjectNotFound' {'missing'} default {'unavailable'} } }}"
            "if ($reason) {"
            "$path=[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($PWD.Path));"
            f"[Console]::WriteLine('{marker}:'+$reason+':'+$path)"
            f"}} else {{[Console]::WriteLine('{marker}')}}"
        )
        command = (
            "powershell.exe -NoLogo -NoProfile -NoExit -EncodedCommand "
            + b64encode(script.encode("utf-16le")).decode()
        )
        # Leave room for OpenSSH's shell wrapper within cmd.exe's line limit.
        if len(command) > 7600:
            raise Refused("directory")
        return command, marker.encode()
    create, attach = launch or ("", 'exec "$SHELL" -i')
    # Classify failed directory changes using C-locale diagnostics. Never echo remote error text into a PTY.
    command = f"""exec /bin/sh -c '
reason="{issue}"
if [ -z "$reason" ]; then
    d=$(printf %s {encoded} | base64 -d) || exit 1
    if cd "$d" 2>/dev/null; then
        {create}printf "%s\\n" {marker}
        {attach}
    fi
    if [ -d "$d" ] && [ ! -x "$d" ]; then reason=denied
    elif [ -e "$d" ] && [ ! -d "$d" ]; then reason=file
    else
        case "$(LC_ALL=C ls -Ld -- "$d" 2>&1 >/dev/null)" in
            *"Permission denied") reason=denied ;;
            *"No such file or directory") reason=missing ;;
            *"Not a directory") reason=file ;;
            *) reason=unavailable ;;
        esac
    fi
fi
path=$(printf %s "$PWD" | base64 | tr -d "\\n")
{create}printf "%s:%s:%s\\n" {marker} "$reason" "$path"
{attach}'"""
    return command, marker.encode()


async def start_pty(ssh, body, cwd, windows, managed=None):
    launch = managed.startup(body) if managed else None
    if managed and (body.defaultDirectory or managed.existing):
        create, attach = launch
        marker = ("rc" + secrets.token_hex(16)).encode()
        command = f"exec /bin/sh -c '{create}echo {marker.decode()}\n{attach}'"
        cwd = None
    elif body.defaultDirectory:
        command, marker = None, None
    else:
        try:
            command, marker = startup(cwd, windows, launch)
        except Refused:
            command, marker = directory_command("", windows, "invalid" if cwd else "empty", launch)
    process = await ssh.create_process(
        command,
        term_type="xterm-256color",
        term_size=(body.cols, body.rows),
        encoding=None,
        stderr=asyncssh.STDOUT,
    )
    if marker:
        for _ in range(16):
            line = await process.stdout.readline()
            if not line:
                break
            line = line.strip()
            if line == marker:
                return process, cwd, None
            if line.startswith(marker + b":"):
                try:
                    _, code, encoded = line.split(b":", 2)
                    reason = DIRECTORY_ISSUES[code.decode("ascii")]
                    actual = b64decode(encoded, validate=True).decode("utf-8")
                except (KeyError, ValueError):
                    raise Refused("directory") from None
                if not actual or len(actual) > 4096 or not actual.isprintable():
                    raise Refused("directory")
                return process, actual, reason
        raise Refused("probe" if managed else "directory")
    return process, None, None


async def bridge(ws, process, check, managed=None, ssh=None):
    last = monotonic()
    warned = False

    async def incoming():
        nonlocal last, warned
        while True:
            msg = await ws.receive()
            if msg["type"] == "websocket.disconnect":
                return
            check()
            data = msg.get("bytes")
            if data is not None:
                if not 0 < len(data) <= 65536:
                    raise Refused("frame")
                process.stdin.write(data)
                await asyncio.wait_for(process.stdin.drain(), STALL)
                last = monotonic()
                warned = False
            else:
                raw = msg["text"]
                if len(raw.encode()) > 4096:
                    raise Refused("frame")
                control = json.loads(raw)
                if managed and control == {"type": "end", "instance": managed.instance}:
                    return True
                if control == {"type": "close"}:
                    return
                size = Resize.model_validate_json(raw)
                process.change_terminal_size(size.cols, size.rows)

    async def outgoing():
        while data := await process.stdout.read(32768):
            check()
            await asyncio.wait_for(ws.send_bytes(data), STALL)

    async def monitor():
        nonlocal warned
        while True:
            await asyncio.sleep(1)
            check()
            elapsed = monotonic() - last
            if elapsed >= IDLE:
                raise Refused("idle")
            if not warned and elapsed >= IDLE - 60:
                warned = True
                await asyncio.wait_for(ws.send_json({"type": "idle"}), STALL)

    async def observe():
        last_status = None
        while True:
            check()
            try:
                status = await managed.status(ssh)
            except (asyncssh.Error, TimeoutError, OSError, Refused, ValueError):
                status = "unknown"
            check()
            if last_status != status:
                await asyncio.wait_for(ws.send_json({"type": "status", "state": status}), STALL)
                last_status = status
            await asyncio.sleep(8 if status == "unknown" else 4)

    tasks = [asyncio.create_task(fn()) for fn in (incoming, outgoing, monitor)]
    if managed:
        tasks.append(asyncio.create_task(observe()))
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
        return tasks[0] in done and tasks[0].result() is True
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def install_terminal(app, config, auth, connections):
    pages = set()
    opening = set()
    registry = connections.registry

    @app.websocket("/api/v2/terminal")
    async def terminal(ws: WebSocket):
        if not config.ssh_terminal_enabled or ws.headers.get("origin") not in config.origins:
            await ws.close(code=1008)
            return
        token = session_token(ws)
        owner = auth.identity(token)
        if (
            not owner
            or auth.requires_password_change(owner)
            or ws.scope.get("subprotocols") != [PROTOCOL, "device." + owner.device_id]
        ):
            await ws.close(code=1008)
            return
        await ws.accept(subprotocol=PROTOCOL)
        key = target = ssh = None
        result = "invalid"
        try:
            auth.limit(owner)
            async with asyncio.timeout(15):
                initial = await ws.receive()
                if initial["type"] == "websocket.disconnect":
                    return
                raw = initial.get("text") or ""
                if len(raw.encode()) > 4096:
                    raise Refused("frame")
                body = Open.model_validate_json(raw)
                if body.instance and not body.slot:
                    raise Refused("frame")
                page = (owner.user_id, owner.device_id, body.pageId)
                if page in pages or len(pages) >= 32 or sum(p[0] == owner.user_id for p in pages) >= 4:
                    raise Refused("capacity")
                pages.add(page)
                key = page
                entry = connections.reader(owner, body.targetId)
                target = body.targetId
                manager = entry.manager
                if manager.epoch != body.epoch:
                    raise Refused("changed")
                binding = registry.resolve(owner, target, saved_restore="explicit")
                if registry.terminal_restricted(binding, owner):
                    raise Refused("restricted")
                scope = await manager.read_scope(body.threadId)

                async def native_identity():
                    return await entry.usage.account_identity(fresh=True, allow_accountless=True)

                account = await native_identity()
                cwd = scope.state.metadata.get("cwd")

                def revisions():
                    with registry.repo.db() as db:
                        return connections.saved_restore_revisions(db, owner, target, mode="explicit")

                password, private_key = revisions()
                if not (password or private_key):
                    raise Refused("credentials")

                def check():
                    if (
                        connections.closing
                        or connections.reader(owner, target) is not entry
                        or manager.epoch != body.epoch
                    ):
                        raise Refused("changed")
                    manager.validate_read(scope)
                    if (
                        revisions() != (password, private_key)
                        or registry.resolve(owner, target, saved_restore="explicit") != binding
                    ):
                        raise Refused("changed")

                check()
                vault_key = read_vault_key(config.database.parent)
                vault = CredentialVault(registry, vault_key)
                credential = (
                    vault.load_password(owner, target, password, saved_restore="explicit")
                    if password
                    else vault.load_for_connection(owner, target, private_key, saved_restore="explicit")
                )
                ssh = await open_pinned_ssh(binding, credential)
                del credential
                check()
                managed = None
                details = {}
                if body.slot is not None:
                    slots = None
                    if not binding.windows:
                        space = namespace(vault_key, owner, binding, body, account)
                        if space in opening:
                            raise Refused("slot")
                        opening.add(space)
                        try:
                            slots = await discover(ssh, space)
                            check()
                            if slots is not None:
                                managed = Managed.select(space, slots, body)
                                slots[managed.slot] = managed.instance
                                process, actual, issue = await start_pty(ssh, body, cwd, False, managed)
                                details.update(slot=managed.slot, instances=slots, resumed=managed.existing)
                        finally:
                            opening.discard(space)
                    details["persistent"] = managed is not None
                if not managed:
                    if body.instance:
                        raise Refused("slot")
                    process, actual, issue = await start_pty(ssh, body, cwd, binding.windows)
                check()
                registry.repo.audit(owner, "terminal.open", "success", target)
                await ws.send_json(
                    dict(
                        type="ready",
                        user=binding.username,
                        windows=binding.windows,
                        host=binding.address,
                        port=binding.port,
                        cwd=actual,
                        **details,
                        **({"directoryIssue": issue} if issue else {}),
                    )
                )
            if await bridge(ws, process, check, managed, ssh):
                check()
                if not managed or await native_identity() != account:
                    raise Refused("changed")
                check()
                await managed.end(ssh)
                registry.repo.audit(owner, "terminal.end", "success", target)
                await ws.send_json({"type": "ended"})
            result = "closed"
        except HTTPException:
            result = "capacity"
        except Refused as exc:
            result = exc.args[0]
        except WebSocketDisconnect:
            result = "closed"
        except asyncssh.HostKeyNotVerifiable:
            result = "host"
        except (asyncssh.PermissionDenied, VaultUnavailable, SavedCredentialsUnavailable):
            result = "credentials"
        except (KeyError, PermissionError, Conflict):
            result = "changed"
        except (asyncssh.Error, OSError, TimeoutError, RpcError):
            result = "connection"
        except (ValueError, TypeError, RecursionError):
            result = "frame"
        finally:
            if ssh:
                ssh.close()
                with contextlib.suppress(TimeoutError, asyncssh.Error, OSError):
                    await asyncio.wait_for(ssh.wait_closed(), 2)
            if key:
                pages.discard(key)
            if target:
                registry.repo.audit(owner, "terminal.close", result, target)
            with contextlib.suppress(WebSocketDisconnect, RuntimeError, OSError, TimeoutError):
                async with asyncio.timeout(2):
                    if result != "closed":
                        await ws.send_json({"type": "error", "code": result})
                    await ws.close()
