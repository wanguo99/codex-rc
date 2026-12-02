"""SSH-only Web transport: private same-UID Unix socket, never a TCP listener."""

from __future__ import annotations

import os
import pwd
import socket
import stat
import struct
from contextlib import contextmanager
from pathlib import Path

from uvicorn.protocols.http.h11_impl import H11Protocol


def socket_identity(path: Path):
    info = path.lstat()
    if not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise ValueError("SSH Web socket must be a private same-user Unix socket (0600).")
    return info.st_dev, info.st_ino


class PrivateWebListener:
    def __init__(self, path: Path, sock: socket.socket):
        self.path, self.sock, self.uid = path, sock, os.geteuid()
        self.inode = socket_identity(path)

    def principal(self, codex_socket: Path) -> tuple[int, str] | None:
        try:
            if self.uid == 0 or os.geteuid() != self.uid or socket_identity(self.path) != self.inode:
                return None
            parent = self.path.parent.lstat()
            if not stat.S_ISDIR(parent.st_mode) or parent.st_uid != self.uid or parent.st_mode & 0o077:
                return None
            info = codex_socket.stat()
            if not stat.S_ISSOCK(info.st_mode) or info.st_uid != self.uid:
                return None
            return self.uid, pwd.getpwuid(self.uid).pw_name
        except (OSError, ValueError, KeyError):
            return None

    def matches(self, scope: dict) -> bool:
        # Uvicorn uses the actual kernel address, not Host/Forwarded headers.
        return (
            scope.get("client") is None
            and scope.get("server") == (str(self.path), None)
            and scope.get("scheme") in {"https", "wss"}
        )


@contextmanager
def private_web_listener(path: Path):
    uid = os.geteuid()
    if uid == 0 or not hasattr(socket, "SO_PEERCRED"):
        raise ValueError("SSH-only mode requires a non-root Linux user and SO_PEERCRED.")
    if not path.is_absolute():
        raise ValueError("SSH Web socket path must be absolute.")
    parent = path.parent.lstat()
    if not stat.S_ISDIR(parent.st_mode) or parent.st_uid != uid or parent.st_mode & 0o077:
        raise ValueError("SSH Web socket directory must be owned by the service user and private (0700).")
    if path.exists() or path.is_symlink():
        old = socket_identity(path)
        with socket.socket(socket.AF_UNIX) as probe:
            probe.settimeout(0.2)
            try:
                probe.connect(str(path))
            except ConnectionRefusedError:
                if socket_identity(path) != old:
                    raise ValueError("SSH Web socket changed.")
                path.unlink()
            else:
                raise ValueError("SSH Web socket is already listening.")
    sock = socket.socket(socket.AF_UNIX)
    inode = None
    try:
        sock.bind(str(path))
        info = path.lstat()
        inode = (info.st_dev, info.st_ino)
        os.chmod(path, 0o600)
        sock.listen(128)
        sock.setblocking(False)
        yield PrivateWebListener(path, sock)
    finally:
        sock.close()
        if inode is not None:
            try:
                info = path.lstat()
                if (info.st_dev, info.st_ino) == inode and stat.S_ISSOCK(info.st_mode):
                    path.unlink()
            except FileNotFoundError:
                pass


class SameUserHTTPProtocol(H11Protocol):
    """Check Linux peer credentials before parsing HTTP or upgrading WebSocket."""

    def connection_made(self, transport):
        super().connection_made(transport)
        self.peer_allowed = False
        sock = transport.get_extra_info("socket")
        try:
            if sock is not None and sock.family == socket.AF_UNIX:
                credentials = sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
                _, uid, _ = struct.unpack("3i", credentials)
                self.peer_allowed = os.geteuid() != 0 and uid == os.geteuid()
        except OSError:
            pass
        if not self.peer_allowed:
            transport.close()

    def data_received(self, data):
        if self.peer_allowed:
            super().data_received(data)
