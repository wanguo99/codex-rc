"""Owner-scoped workspace selection and single-directory creation on an authenticated SSH target."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import re
from contextlib import aclosing, asynccontextmanager
from pathlib import PurePosixPath, PureWindowsPath
from unicodedata import category

import asyncssh
from pydantic import BaseModel, Field

from ..domain import Conflict
from .schemas import StrictBody
from .scoped_cursor import ScopedCursor
from .sftp_paths import BLOCKED_DIRECTORIES, RESERVED_NAME, normalize_sftp_path, same_directory


PAGE_SIZE = 80
MAX_ENTRIES = 8192
MAX_DEPTH = 64
DRIVE_ROOT = re.compile(r"/[A-Za-z]:/")


class DirectoryTreeBody(StrictBody):
    connectionEpoch: str = Field(min_length=1, max_length=128)
    directory: str | None = Field(default=None, min_length=1, max_length=4200)
    cursor: str | None = Field(default=None, min_length=1, max_length=128)


class CreateDirectoryBody(StrictBody):
    connectionEpoch: str = Field(min_length=1, max_length=128)
    parent: str = Field(min_length=1, max_length=4200)
    name: str = Field(min_length=1, max_length=255)


class DirectoryNode(BaseModel):
    name: str
    token: str


class DirectoryTreePage(BaseModel):
    targetId: str
    epoch: str
    cwd: str
    breadcrumbs: list[DirectoryNode]
    items: list[DirectoryNode]
    selectionToken: str | None
    nextCursor: str | None


class DirectoryTree:
    """Issue navigation and selection tokens with different purposes."""

    def __init__(self, key, owner, target, entry):
        self.entry = entry
        self.target = target
        self.epoch = entry.manager.epoch
        self.windows = entry.windows
        self.key = key
        self.scope = ("directory-tree", *owner.binding, target, self.epoch, self.windows)
        self.navigation = ScopedCursor(key, (*self.scope, "navigate"))
        self.selection = ScopedCursor(key, (*self.scope, "select"))

    def _safe_name(self, name: str) -> bool:
        return (
            name not in {"", ".", ".."}
            and name.casefold() not in BLOCKED_DIRECTORIES
            and not any(c in "/\\" or category(c).startswith("C") for c in name)
            and len(name.encode()) <= 255
            and not (
                self.windows
                and (name.endswith((".", " ")) or re.search(r'[:<>"|?*]', name) or RESERVED_NAME.match(name))
            )
        )

    def _validate(self, path: str):
        if path == "/":
            return
        if self.windows:
            if not DRIVE_ROOT.match(path):
                raise Conflict("只能浏览设备上的本地盘符目录。")
            if DRIVE_ROOT.fullmatch(path):
                return
        relative = path[4:] if self.windows else path[1:]
        parts = relative.split("/")
        if (
            not path.startswith("/")
            or len(parts) > MAX_DEPTH
            or len(path.encode()) > 4096
            or not all(self._safe_name(part) for part in parts)
        ):
            raise Conflict("无法使用此目录，请重新选择。")

    def _native(self, path: str) -> str:
        return str(PureWindowsPath(path[1:])) if self.windows and path != "/" else path

    def _node(self, path: str) -> DirectoryNode:
        if path == "/":
            name = "此电脑" if self.windows else "/"
        elif self.windows and DRIVE_ROOT.fullmatch(path):
            name = self._native(path)
        else:
            name = PurePosixPath(path).name
        return DirectoryNode(name=name, token=self.navigation.pack(path))

    def _breadcrumbs(self, path):
        nodes = [self._node("/")]
        current = "/"
        for part in PurePosixPath(path).parts[1:]:
            current = normalize_sftp_path(current.rstrip("/") + "/" + part, self.windows)
            nodes.append(self._node(current))
        return nodes

    @asynccontextmanager
    async def _client(self):
        if self.entry.manager.allowlist:
            raise Conflict("当前环境仅允许访问指定会话。")
        open_sftp = getattr(self.entry.rpc.transport, "open_project_sftp", None)
        if open_sftp is None:
            raise Conflict("此设备不支持 SFTP，请使用常用目录。")
        try:
            async with asyncio.timeout(12):
                async with await open_sftp() as client:
                    yield client
        except (asyncssh.SFTPPermissionDenied, asyncssh.SFTPNoSuchFile, asyncssh.SFTPNoSuchPath):
            raise Conflict("目录已不存在或当前 SSH 账号无权访问。") from None
        except (asyncssh.Error, OSError, UnicodeError):
            raise Conflict("无法读取设备目录，请检查 SFTP 服务或使用常用目录。") from None

    async def _children(self, client, path):
        # The virtual Windows root shows only drive letters advertised by SFTP.
        drives = self.windows and path == "/"
        children = set()
        parent_size = len(path.rstrip("/").encode()) + 1
        if drives:
            home = normalize_sftp_path(await client.realpath("."), True)
            if DRIVE_ROOT.match(home):
                children.add(home[1:4].upper())
        count = 0
        async with aclosing(client.scandir(path)) as entries:
            async for item in entries:
                count += 1
                if count > MAX_ENTRIES:
                    raise Conflict("此目录条目过多，请使用常用目录或选择其他目录。")
                if item.attrs.type != asyncssh.FILEXFER_TYPE_DIRECTORY:
                    continue
                name = item.filename
                if drives:
                    if re.fullmatch(r"[A-Za-z]:/?", name):
                        children.add(name[:2].upper() + "/")
                elif self._safe_name(name) and parent_size + len(name.encode()) <= 4096:
                    children.add(name)
        return sorted(children, key=lambda p: (p.casefold(), p))

    async def browse(self, body: DirectoryTreeBody) -> DirectoryTreePage:
        try:
            path = self.navigation.unpack(body.directory)
        except Conflict:
            raise Conflict("目录选择已失效，请从主目录重新浏览。") from None
        async with self._client() as client:
            if path is None:
                path = normalize_sftp_path(await client.realpath("."), self.windows)
            self._validate(path)
            if not (self.windows and path == "/") and not await same_directory(client, path, self.windows):
                raise Conflict("目录已变化或使用了链接，请重新选择。")
            children = await self._children(client, path)

        # Do not splice pages if the directory was modified while the dialog was open.
        digest = hashlib.sha256("\0".join(children).encode()).hexdigest()
        pages = ScopedCursor(self.key, (*self.scope, "page", path, digest, PAGE_SIZE))
        try:
            start = int(pages.unpack(body.cursor) or 0)
        except Conflict:
            raise Conflict("目录列表已变化，请点击当前目录名刷新。") from None
        end = start + PAGE_SIZE
        cwd = self._native(path)
        selectable = path != "/" and not (self.windows and DRIVE_ROOT.fullmatch(path))
        return DirectoryTreePage(
            targetId=self.target,
            epoch=self.epoch,
            cwd=cwd,
            breadcrumbs=self._breadcrumbs(path),
            items=[self._node(path.rstrip("/") + "/" + name) for name in children[start:end]],
            selectionToken=self.selection.sign(cwd) if selectable else None,
            nextCursor=pages.pack(str(end)) if end < len(children) else None,
        )

    async def create(self, body: CreateDirectoryBody, check) -> DirectoryTreePage:
        parent = self.navigation.unpack(body.parent)
        self._validate(parent)
        if parent == "/" or (self.windows and DRIVE_ROOT.fullmatch(parent)):
            raise Conflict("请先进入一个工作目录。")
        if not body.name.strip() or not self._safe_name(body.name):
            raise Conflict("请输入有效的单级目录名。")
        path = parent + "/" + body.name
        self._validate(path)
        async with self._client() as client:
            if not await same_directory(client, parent, self.windows):
                raise Conflict("上级目录已变化，请重新选择。")
            async with aclosing(client.scandir(parent)) as entries:
                await anext(entries, None)
            check()
            try:
                await client.mkdir(path, asyncssh.SFTPAttrs(permissions=0o700))
            except asyncssh.SFTPPermissionDenied:
                raise Conflict("当前 SSH 账号无权在此目录下新建目录。") from None
            except (asyncssh.Error, OSError):
                # OpenSSH SFTP v3 may report EEXIST as the generic FAILURE.
                raise Conflict("未能确认创建结果，请刷新目录检查是否重名或无写入权限。") from None
        check()
        try:
            return await self.browse(
                DirectoryTreeBody(connectionEpoch=self.epoch, directory=self.navigation.pack(path))
            )
        except Conflict:
            raise Conflict("目录已创建，但无法进入，请刷新上级目录核对。") from None

    async def verify(self, cwd: str, token: str):
        if not token.isascii() or not hmac.compare_digest(token, self.selection.sign(cwd)):
            raise Conflict("工作目录选择已失效，请重新选择。")
        path = normalize_sftp_path(cwd, self.windows)
        self._validate(path)
        async with self._client() as client:
            if not await same_directory(client, path, self.windows):
                raise Conflict("工作目录已变化，请重新选择。")
            # Recheck listing permission even for an empty directory.
            async with aclosing(client.scandir(path)) as entries:
                await anext(entries, None)
