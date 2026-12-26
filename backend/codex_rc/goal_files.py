"""Native goal attachments on the App Server host. No client-provided file paths."""

from __future__ import annotations

import base64
import re
from pathlib import PurePath, PurePosixPath, PureWindowsPath

from websockets.exceptions import ConnectionClosed

from .rpc import RpcError

DIRECT_LIMIT = 4_000
FILE_LIMIT = 30_000

# Codex rust-v0.180.0, tui/src/{goal_files,attachment_files}.rs.
_PREFIX = "Read the Codex goal objective file at "
_SUFFIX = " before continuing."
_NAME = "goal-objective.md"
_KEY = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
_DEVICE = re.compile(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]")


class GoalFileError(Exception):
    """The native file could not be verified. Never expose remote paths or contents."""


def _reference(path: PurePath) -> str:
    return f"{_PREFIX}{path}{_SUFFIX}"


def _home(rpc) -> PurePath | None:
    raw = getattr(rpc, "codex_home", None)
    if (
        not isinstance(raw, str)
        or not 0 < len(raw) < DIRECT_LIMIT
        or not raw.isprintable()
        or raw != raw.strip()
    ):
        return None
    if raw.startswith("/") and not raw.startswith("//") and "\\" not in raw:
        home = PurePosixPath(raw)
    elif re.match(r"^[A-Za-z]:\\", raw):
        home = PureWindowsPath(raw)
        for part in home.parts[1:]:
            stem = part.split(".", 1)[0].rstrip(" ").upper()
            if part.endswith((" ", ".")) or re.search(r'[:<>"|?*]', part) or _DEVICE.fullmatch(stem):
                return None
    else:
        return None
    if len(home.parts) < 2 or str(home) != raw or ".." in home.parts:
        return None
    sample = home / "attachments" / ("0" * 36) / _NAME
    if len(_reference(sample)) > DIRECT_LIMIT or len(str(sample).encode()) >= 4096:
        return None
    return home


def supports_attachments(rpc) -> bool:
    """Only the address is known at initialization. Each FS call can still be refused."""
    return _home(rpc) is not None


def is_reference(objective: str) -> bool:
    """Identify the TUI wrapper even when the enclosed path must not be disclosed."""
    return isinstance(objective, str) and objective.startswith(_PREFIX) and objective.endswith(_SUFFIX)


def parse_reference(rpc, objective: str) -> str | None:
    """Extract an identifier only. Callers must separately authorize it for this thread."""
    home = _home(rpc)
    if home is None or not is_reference(objective) or len(objective) > DIRECT_LIMIT:
        return None
    path = type(home)(objective.removeprefix(_PREFIX).removesuffix(_SUFFIX))
    key = path.parent.name
    if _KEY.fullmatch(key) and objective == _reference(home / "attachments" / key / _NAME):
        return key
    return None


class _Attachment:
    def __init__(self, rpc, key, before_send):
        home = _home(rpc)
        if home is None or not isinstance(key, str) or not _KEY.fullmatch(key) or not callable(before_send):
            raise GoalFileError
        self.rpc = rpc
        self.home = home
        self.path = home / "attachments" / key / _NAME
        self.before_send = before_send

    async def call(self, method: str, path: PurePath, **params) -> dict:
        # A refused authorization check must propagate even if it raises a
        # timeout or another exception also used by the native transport.
        checking = False

        def check():
            nonlocal checking
            checking = True
            self.before_send()
            if getattr(self.rpc, "codex_home", None) != str(self.home):
                raise GoalFileError
            checking = False

        try:
            result = await self.rpc.call(method, {"path": str(path), **params}, before_send=check)
        except (RpcError, ConnectionClosed, OSError):
            if checking:
                raise
            raise GoalFileError from None
        if not isinstance(result, dict):
            raise GoalFileError
        return result

    async def verify(self, path: PurePath, *, directory: bool) -> dict:
        info = await self.call("fs/getMetadata", path)
        expected = {"isSymlink": False, "isDirectory": directory, "isFile": not directory}
        if any(info.get(key) is not flag for key, flag in expected.items()):
            raise GoalFileError
        return info

    async def verify_parents(self) -> None:
        # getMetadata reports a link on the inspected component, not its ancestors.
        for parent in reversed(self.path.parents[:-1]):
            await self.verify(parent, directory=True)

    async def read(self) -> str:
        await self.verify_parents()
        size = (await self.verify(self.path, directory=False)).get("sizeBytes")
        # 0.180.0 fs/readFile only accepts a path. Require a bounded size before
        # requesting the file and reject any mismatch before returning its text.
        if type(size) is not int or not 0 < size <= FILE_LIMIT * 4:
            raise GoalFileError
        data = (await self.call("fs/readFile", self.path)).get("dataBase64")
        if not isinstance(data, str) or len(data) != 4 * ((size + 2) // 3):
            raise GoalFileError
        try:
            raw = base64.b64decode(data, validate=True)
            text = raw.decode("utf-8")
        except ValueError:
            raise GoalFileError from None
        if (
            len(raw) != size
            or base64.b64encode(raw).decode("ascii") != data
            or len(text) > FILE_LIMIT
            or not text.strip()
            or "\0" in text
        ):
            raise GoalFileError
        return text


async def read_goal_file(rpc, key: str, *, before_send) -> str:
    return await _Attachment(rpc, key, before_send).read()


async def write_goal_file(rpc, key: str, text: str, *, before_send) -> str:
    file = _Attachment(rpc, key, before_send)
    if (
        not isinstance(text, str)
        or not DIRECT_LIMIT < len(text) <= FILE_LIMIT
        or not text.strip()
        or "\0" in text
    ):
        raise GoalFileError
    try:
        data = base64.b64encode(text.encode("utf-8")).decode("ascii")
    except UnicodeError:
        raise GoalFileError from None
    # No resolveSymlinksThrough: the server creates missing parents without
    # following links, then claims the last component exclusively. A suffix
    # means the name collided. Never adopt, retry, or clean up a different path.
    directory = file.path.parent
    claim = await file.call("fs/createUniqueDirectory", directory)
    if claim.get("path") != str(directory) or claim.get("subdirectoriesCreated") is not True:
        raise GoalFileError
    await file.verify_parents()
    if (await file.call("fs/readDirectory", directory)).get("entries") != []:
        raise GoalFileError
    if await file.call("fs/writeFile", file.path, dataBase64=data) != {}:
        raise GoalFileError
    if await file.read() != text:
        raise GoalFileError
    return _reference(file.path)
