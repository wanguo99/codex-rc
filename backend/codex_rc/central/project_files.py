"""Stream a manual upload into an authorized live thread's existing project directory."""

from __future__ import annotations

import asyncio
import re
from pathlib import PurePosixPath, PureWindowsPath
from time import monotonic
from unicodedata import category
from urllib.parse import unquote
from uuid import uuid4

import anyio
import asyncssh
from fastapi import Header, HTTPException, Query, Request
from pydantic import BaseModel
from starlette.requests import ClientDisconnect

from ..domain import Conflict, StaleScope
from ..http_contract import SessionRequired
from ..lifecycle import Lifecycle
from ..rpc import RpcError
from ..workspaces import windows_workspace

MAX_PROJECT_FILE_BYTES = 1024 * 1024 * 1024
PROJECT_FILE_PATTERN = re.compile(r"/api/v2/targets/[^/]+/threads/[^/]+/project-files")
BLOCKED_DIRECTORIES = frozenset({".git", ".ssh", ".codex", ".codex-rc"})
RESERVED_NAME = re.compile(
    r"(?:CON(?:IN\$|OUT\$)?|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³]) *(?:\.|$)", re.IGNORECASE
)
MISSING_FILE = (asyncssh.SFTPNoSuchFile, asyncssh.SFTPNoSuchPath)


class ProjectFileReceipt(BaseModel):
    name: str
    size: int


def filename(header: str) -> str:
    try:
        name = unquote(header, errors="strict")
    except UnicodeDecodeError:
        name = ""
    if (
        not name
        or not header.isascii()
        or re.search(r"%(?![0-9a-fA-F]{2})", header)
        or len(name.encode("utf-8")) > 255
        or name.startswith(".")
        or name.strip() != name
        or name.endswith(".")
        or any(char in '/\\:*?"<>|' or category(char).startswith("C") for char in name)
        or RESERVED_NAME.match(name)
    ):
        raise HTTPException(422, "文件名无效，不能包含路径、隐藏名称或系统保留名称。")
    return name


def project_directory(cwd, windows: bool) -> str:
    if not isinstance(cwd, str) or not cwd or any(category(c).startswith("C") for c in cwd):
        raise Conflict("无法核验会话工程目录。")
    if windows:
        if not windows_workspace(cwd):
            raise Conflict("无法核验会话工程目录。")
        cwd = "/" + PureWindowsPath(cwd).as_posix()
    parts = cwd.split("/")
    if (
        parts[0] != ""
        or len(parts) < 2
        or any(part in {"", ".", ".."} or part.casefold() in BLOCKED_DIRECTORIES for part in parts[1:])
    ):
        raise Conflict("此会话工作目录不支持上传。")
    return cwd


async def check_directory(client, path, windows):
    resolved = await client.realpath(path)
    if windows:
        resolved = resolved.replace("\\", "/")
        if re.match(r"^[A-Za-z]:/", resolved):
            resolved = "/" + resolved
        same_path = resolved.casefold() == path.casefold()
    else:
        same_path = resolved == path
    if not same_path or (await client.lstat(path)).type != asyncssh.FILEXFER_TYPE_DIRECTORY:
        raise Conflict("工程目录已变化或使用了链接，无法上传。")


async def ensure_new_file(client, path):
    try:
        await client.lstat(path)
    except MISSING_FILE:
        return
    raise Conflict("工程目录中已存在同名文件。")


async def transfer(client, request, path, name, size, windows, authorize, verify_directory):
    dest = str(PurePosixPath(path) / name)
    temporary = str(PurePosixPath(path) / f".codex-rc-upload-{uuid4().hex}.part")
    await check_directory(client, path, windows)
    await ensure_new_file(client, dest)
    authorize()
    await ensure_new_file(client, temporary)
    cleanup_temporary = True
    received = 0
    next_check = monotonic() + 2
    try:
        # A canceled response to OPEN can leave the exclusive temporary file on
        # the server. Keep the cleanup guard active before dispatching OPEN.
        try:
            with anyio.fail_after(10, shield=True):
                remote = await client.open(temporary, "xb", attrs=asyncssh.SFTPAttrs(permissions=0o600))
        except asyncssh.SFTPFileAlreadyExists:
            cleanup_temporary = False
            raise Conflict("工程目录中的临时文件冲突，请重试。") from None
        async with remote:
            await check_directory(client, path, windows)
            async for chunk in request.stream():
                if not chunk:
                    continue
                received += len(chunk)
                if received > size:
                    raise HTTPException(413, "实际上传大小超过声明值。")
                if monotonic() >= next_check:
                    authorize()
                    await check_directory(client, path, windows)
                    next_check = monotonic() + 2
                if await remote.write(chunk) != len(chunk):
                    raise OSError("Incomplete remote write")
        if received != size:
            raise HTTPException(400, "上传不完整。")
        await verify_directory()
        await check_directory(client, path, windows)
        authorize()
        if await request.is_disconnected():
            raise ClientDisconnect()
        try:
            # Standard SFTP rename must refuse an existing destination.
            await client.rename(temporary, dest)
        except asyncssh.SFTPFileAlreadyExists:
            raise Conflict("工程目录中已存在同名文件。") from None
        except asyncssh.SFTPFailure:
            await ensure_new_file(client, dest)
            raise
        cleanup_temporary = False
    finally:
        if cleanup_temporary:
            with anyio.move_on_after(3, shield=True):
                try:
                    await check_directory(client, path, windows)
                    await client.remove(temporary)
                except (Conflict, asyncssh.Error, OSError):
                    pass


def install_project_file_routes(app, connections, require):
    uploading: set[str] = set()

    @app.post(
        "/api/v2/targets/{target_id}/threads/{thread_id}/project-files",
        response_model=ProjectFileReceipt,
        status_code=201,
        openapi_extra={
            "requestBody": {
                "required": True,
                "content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}},
            }
        },
    )
    async def upload_project_file(
        target_id: str,
        thread_id: str,
        request: Request,
        connectionEpoch: str = Query(min_length=1, max_length=128),
        file_name: str = Header(alias="X-RC-File-Name", min_length=1, max_length=3096),
        size: int = Header(alias="Content-Length", gt=0, le=MAX_PROJECT_FILE_BYTES),
        device: str = Header(alias="X-RC-Device", min_length=1, max_length=128),
    ):
        owner = require(request)
        if device != owner.device_id:
            raise SessionRequired("登录身份已变化，请刷新。")
        if not 1 <= len(thread_id) <= 128:
            raise HTTPException(422, "会话 ID 无效。")
        if request.headers.get("content-type", "").lower() != "application/octet-stream":
            raise HTTPException(400, "工程文件上传需要二进制请求。")
        name = filename(file_name)
        entry = connections.reader(owner, target_id)
        manager = entry.manager
        open_sftp = getattr(entry.rpc.transport, "open_project_sftp", None)
        if open_sftp is None:
            raise Conflict("当前连接不支持工程文件上传。")
        if target_id in uploading or len(uploading) >= 4:
            raise HTTPException(429, "工程文件上传繁忙，请稍后重试。")

        def authorize():
            if connections.reader(owner, target_id) is not entry or manager.epoch != connectionEpoch:
                raise StaleScope("运行环境连接已变化。")
            manager.validate_read(scope)
            if scope.state.metadata.get("cwd") != cwd or scope.state.metadata.get("status", {}).get(
                "type"
            ) not in {"idle", "active"}:
                raise Conflict("会话工作目录或接入状态已变化。")

        async def verify_directory():
            meta = await Lifecycle(manager).find(thread_id, False)
            if meta.get("cwd") != cwd:
                raise Conflict("会话工作目录已变化。")
            authorize()

        uploading.add(target_id)
        try:
            if manager.epoch != connectionEpoch:
                raise StaleScope("运行环境连接已变化。")
            async with asyncio.timeout(30 * 60):
                async with asyncio.timeout(15):
                    scope = await manager.read_scope(thread_id)
                    if not scope.live:
                        raise Conflict("请先接入此会话。")
                    cwd = scope.state.metadata.get("cwd")
                    path = project_directory(cwd, entry.windows)
                    await verify_directory()
                    client = await open_sftp()
                async with client:
                    await transfer(
                        client, request, path, name, size, entry.windows, authorize, verify_directory
                    )
            return ProjectFileReceipt(name=name, size=size)
        except ClientDisconnect:
            raise HTTPException(400, "上传连接已关闭。") from None
        except asyncssh.SFTPPermissionDenied:
            raise HTTPException(403, "SSH 用户无权写入此工程目录。") from None
        except MISSING_FILE:
            raise Conflict("工程目录已不存在。") from None
        except (asyncssh.ChannelOpenError, asyncssh.SFTPOpUnsupported):
            raise Conflict("目标 SSH 服务不支持 SFTP 工程上传。") from None
        except (asyncssh.Error, OSError, RpcError, TimeoutError):
            raise HTTPException(503, "工程文件上传未确认，请核对目标目录后重试。") from None
        finally:
            uploading.discard(target_id)
