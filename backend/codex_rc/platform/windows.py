"""Windows host operations for local NTFS state and exclusive listeners."""

import ctypes
import ipaddress
import msvcrt
import os
import socket
from contextlib import ExitStack, closing, contextmanager
from ctypes import wintypes
from pathlib import Path

import ntsecuritycon
import pywintypes
import win32api
import win32con
import win32file
import win32security
import winerror
from win32com.shell import shell, shellcon


_SYSTEM = "S-1-5-18"
_ADMINISTRATORS = "S-1-5-32-544"
_OWNER_RIGHTS = "S-1-3-4"
_TRUSTED_INSTALLER = "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464"
_SHARE = win32con.FILE_SHARE_READ | win32con.FILE_SHARE_WRITE
_OPEN_FLAGS = win32file.FILE_FLAG_OPEN_REPARSE_POINT | win32file.FILE_FLAG_BACKUP_SEMANTICS
_SECURITY = win32security.OWNER_SECURITY_INFORMATION | win32security.DACL_SECURITY_INFORMATION
_REPLACE_RIGHTS = (
    ntsecuritycon.FILE_DELETE_CHILD
    | win32con.DELETE
    | win32con.WRITE_DAC
    | win32con.WRITE_OWNER
    | win32con.GENERIC_ALL
)
_WRITE_RIGHTS = ntsecuritycon.FILE_WRITE_DATA | ntsecuritycon.FILE_APPEND_DATA | win32con.GENERIC_WRITE


class _SocketAddress(ctypes.Structure):
    _fields_ = [("address", ctypes.c_void_p), ("size", ctypes.c_int)]


class _UnicastAddress(ctypes.Structure):
    pass


_UnicastAddress._fields_ = [
    ("alignment", ctypes.c_uint64),
    ("next", ctypes.POINTER(_UnicastAddress)),
    ("socket_address", _SocketAddress),
]


class _AdapterAddress(ctypes.Structure):
    pass


_AdapterAddress._fields_ = [
    ("alignment", ctypes.c_uint64),
    ("next", ctypes.POINTER(_AdapterAddress)),
    ("name", ctypes.c_char_p),
    ("unicast", ctypes.POINTER(_UnicastAddress)),
]


def local_addresses() -> frozenset[str]:
    """Read all IPv4 and IPv6 unicast addresses directly from Windows."""
    get_adapters = ctypes.WinDLL("iphlpapi").GetAdaptersAddresses
    get_adapters.argtypes = (
        wintypes.ULONG,
        wintypes.ULONG,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(wintypes.ULONG),
    )
    get_adapters.restype = wintypes.ULONG
    size = wintypes.ULONG(15 * 1024)
    for _ in range(3):
        buffer = ctypes.create_string_buffer(size.value)
        # Skip anycast, multicast and DNS. Leave unicast and all active address families enabled.
        status = get_adapters(socket.AF_UNSPEC, 0x0E, None, buffer, ctypes.byref(size))
        if status != winerror.ERROR_BUFFER_OVERFLOW:
            break
    if status:
        raise OSError(f"Cannot verify the Windows host network addresses ({status}).")
    addresses = set()
    adapter = ctypes.cast(buffer, ctypes.POINTER(_AdapterAddress))
    while adapter:
        entry = adapter.contents.unicast
        while entry:
            value = entry.contents.socket_address
            raw = ctypes.string_at(value.address, value.size)
            family = int.from_bytes(raw[:2], "little")
            if family == socket.AF_INET and len(raw) >= 8:
                addresses.add(str(ipaddress.IPv4Address(raw[4:8])))
            elif family == socket.AF_INET6 and len(raw) >= 24:
                ip = ipaddress.IPv6Address(raw[8:24])
                addresses.add(str(ip.ipv4_mapped or ip))
            entry = entry.contents.next
        adapter = adapter.contents.next
    if not addresses:
        raise ValueError("The Windows host returned no verified network addresses.")
    return frozenset(addresses)


def default_state_directory() -> Path:
    rights = win32con.TOKEN_QUERY | win32con.TOKEN_IMPERSONATE | win32con.TOKEN_DUPLICATE
    with closing(win32security.OpenProcessToken(win32api.GetCurrentProcess(), rights)) as token:
        local = shell.SHGetKnownFolderPath(
            shellcon.FOLDERID_LocalAppData, shellcon.KF_FLAG_DONT_VERIFY, token
        )
    return Path(local) / "codex-rc" / "central"


def require_unprivileged():
    administrators = win32security.ConvertStringSidToSid(_ADMINISTRATORS)
    if win32security.CheckTokenMembership(None, administrators) or _service_sid() == _SYSTEM:
        raise ValueError("Codex RC must run under an ordinary Windows user token.")


def _service_sid() -> str:
    with closing(win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)) as token:
        sid, _ = win32security.GetTokenInformation(token, win32security.TokenUser)
    return win32security.ConvertSidToStringSid(sid)


def _local_path(path: Path) -> Path:
    path = path.absolute()
    if len(path.drive) != 2 or any(
        part in {"..", "."} or os.path.isreserved(part) for part in path.parts[1:]
    ):
        raise ValueError("Codex RC state requires a normal path on a local NTFS volume.")
    if win32file.GetDriveType(path.anchor) != win32con.DRIVE_FIXED:
        raise ValueError("Codex RC state requires a local fixed NTFS volume.")
    if win32api.GetVolumeInformation(path.anchor)[4].upper() != "NTFS":
        raise ValueError("Codex RC state requires an NTFS volume.")
    return path


def _security_attributes(user: str, *, directory: bool):
    inherit = "OICI" if directory else ""
    descriptor = win32security.ConvertStringSecurityDescriptorToSecurityDescriptor(
        f"O:{user}D:P(A;{inherit};FA;;;{user})(A;{inherit};FA;;;SY)",
        win32security.SDDL_REVISION_1,
    )
    attributes = pywintypes.SECURITY_ATTRIBUTES()
    attributes.SECURITY_DESCRIPTOR = descriptor
    return attributes


@contextmanager
def _open_handle(path, access=win32con.READ_CONTROL, *, creation=win32con.OPEN_EXISTING, attributes=None):
    try:
        handle = win32file.CreateFile(str(path), access, _SHARE, attributes, creation, _OPEN_FLAGS, None)
    except pywintypes.error as exc:
        if exc.winerror in (winerror.ERROR_FILE_NOT_FOUND, winerror.ERROR_PATH_NOT_FOUND):
            raise FileNotFoundError(str(path)) from exc
        if exc.winerror in (winerror.ERROR_FILE_EXISTS, winerror.ERROR_ALREADY_EXISTS):
            raise FileExistsError(str(path)) from exc
        raise OSError(f"Cannot open Codex RC state object ({exc.winerror}).") from exc
    with closing(handle):
        yield handle


def _validate_handle(handle, user: str, *, directory: bool, private: bool):
    if win32file.GetFileType(handle) != win32con.FILE_TYPE_DISK:
        raise ValueError("Codex RC state requires regular files and directories.")
    info = win32file.GetFileInformationByHandle(handle)
    flags, links = info[0], info[7]
    if (
        flags & win32con.FILE_ATTRIBUTE_REPARSE_POINT
        or bool(flags & win32con.FILE_ATTRIBUTE_DIRECTORY) != directory
    ):
        raise ValueError("Codex RC state must not use reparse points or unexpected file types.")
    if not directory and links != 1:
        raise ValueError("Codex RC state must not use hard links.")
    descriptor = win32security.GetSecurityInfo(handle, win32security.SE_FILE_OBJECT, _SECURITY)
    owner = descriptor.GetSecurityDescriptorOwner()
    dacl = descriptor.GetSecurityDescriptorDacl()
    trusted = {user, _SYSTEM} if private else {user, _SYSTEM, _ADMINISTRATORS, _TRUSTED_INSTALLER}
    owner_sid = win32security.ConvertSidToStringSid(owner)
    if dacl is None or (owner_sid != user if private else owner_sid not in trusted):
        raise ValueError("Codex RC state has an unexpected owner or unrestricted permissions.")
    # OWNER RIGHTS applies only to the verified owner, including Python's private temporary directories.
    trusted.add(_OWNER_RIGHTS)
    for index in range(dacl.GetAceCount()):
        ace = dacl.GetAce(index)
        kind, flags = ace[0]
        if kind == win32security.ACCESS_DENIED_ACE_TYPE:
            continue
        if not private and flags & win32security.INHERIT_ONLY_ACE:
            continue
        if kind == win32security.ACCESS_ALLOWED_ACE_TYPE:
            _, mask, sid = ace
            unsafe = _REPLACE_RIGHTS if directory else _REPLACE_RIGHTS | _WRITE_RIGHTS
            if win32security.ConvertSidToStringSid(sid) in trusted or (not private and not mask & unsafe):
                continue
        raise ValueError("Codex RC state permissions allow access or replacement by another user.")
    return info[4], info[8], info[9]


def local_ssh_public_key() -> str | None:
    try:
        data = shell.SHGetKnownFolderPath(shellcon.FOLDERID_ProgramData, shellcon.KF_FLAG_DONT_VERIFY)
        path, user = _local_path(Path(data) / "ssh" / "ssh_host_ed25519_key.pub"), _service_sid()
        with _parent_handles(path, user), _open_handle(path, win32con.GENERIC_READ) as handle:
            _validate_handle(handle, user, directory=False, private=False)
            _, raw = win32file.ReadFile(handle, 4097)
    except FileNotFoundError:
        return None
    except (pywintypes.error, pywintypes.com_error) as exc:
        raise OSError("Cannot verify the Windows local SSH host identity.") from exc
    if len(raw) > 4096:
        raise ValueError("The Windows local SSH host key file is too large.")
    return raw.decode("ascii")


@contextmanager
def _parent_handles(path: Path, user: str, *, create=False, private_parent=False):
    with ExitStack() as stack:
        for level, directory in enumerate(reversed(path.parents), 1):
            if create and not directory.exists():
                _create_directory(directory, user)
            try:
                handle = stack.enter_context(_open_handle(directory))
                _validate_handle(
                    handle, user, directory=True, private=private_parent and directory == path.parent
                )
            except FileNotFoundError:
                raise
            except OSError as exc:
                raise OSError(f"Cannot inspect Codex RC state ancestor at depth {level}: {exc}") from exc
            except ValueError as exc:
                raise ValueError(
                    f"Codex RC state ancestor at depth {level} failed validation: {exc}"
                ) from exc
        yield


def _create_directory(path: Path, user: str, *, exist_ok=True) -> None:
    try:
        win32file.CreateDirectory(str(path), _security_attributes(user, directory=True))
    except pywintypes.error as exc:
        if exc.winerror != winerror.ERROR_ALREADY_EXISTS:
            raise OSError(f"Cannot create private Codex RC directory ({exc.winerror}).") from exc
        if not exist_ok:
            raise FileExistsError(str(path)) from exc


def ensure_private_directory(path: Path, *, parents=False, exist_ok=False) -> None:
    path, user = _local_path(path), _service_sid()
    with _parent_handles(path, user, create=parents):
        _create_directory(path, user, exist_ok=exist_ok)
        with _open_handle(path) as handle:
            _validate_handle(handle, user, directory=True, private=True)


def validate_private_dir(path: Path) -> None:
    path, user = _local_path(path), _service_sid()
    with _parent_handles(path, user), _open_handle(path) as handle:
        _validate_handle(handle, user, directory=True, private=True)


def private_file(path: Path) -> None:
    path, user = _local_path(path), _service_sid()
    with _parent_handles(path, user), _open_handle(path) as handle:
        _validate_handle(handle, user, directory=False, private=True)


@contextmanager
def _private_stream(path: Path, *, create: bool):
    path, user = _local_path(path), _service_sid()
    access = win32con.GENERIC_WRITE if create else win32con.GENERIC_READ
    creation = win32con.CREATE_NEW if create else win32con.OPEN_EXISTING
    attributes = _security_attributes(user, directory=False) if create else None
    with (
        _parent_handles(path, user, private_parent=create),
        _open_handle(
            path, access | win32con.READ_CONTROL, creation=creation, attributes=attributes
        ) as handle,
    ):
        _validate_handle(handle, user, directory=False, private=True)
        duplicate = win32api.DuplicateHandle(
            win32api.GetCurrentProcess(),
            handle,
            win32api.GetCurrentProcess(),
            0,
            False,
            win32con.DUPLICATE_SAME_ACCESS,
        )
        with closing(duplicate):
            fd = msvcrt.open_osfhandle(int(duplicate), os.O_BINARY | (os.O_WRONLY if create else os.O_RDONLY))
            duplicate.Detach()  # CRT owns the duplicate from this point.
        with os.fdopen(fd, "wb" if create else "rb") as stream:
            yield stream


def open_private_read(path: Path):
    return _private_stream(path, create=False)


def create_private_exclusive(path: Path):
    return _private_stream(path, create=True)


def _publish(staged: Path, destination: Path, flags=0) -> None:
    try:
        win32file.MoveFileEx(str(staged), str(destination), flags | win32file.MOVEFILE_WRITE_THROUGH)
    except pywintypes.error as exc:
        if exc.winerror in (winerror.ERROR_ALREADY_EXISTS, winerror.ERROR_FILE_EXISTS):
            raise FileExistsError(str(destination)) from exc
        raise OSError(f"Cannot publish Codex RC state ({exc.winerror}).") from exc


def publish_new_private_file(staged: Path, destination: Path) -> None:
    _publish(staged, destination)


def replace_private_file(staged: Path, destination: Path) -> None:
    private_file(staged)
    private_file(destination)
    _publish(staged, destination, win32file.MOVEFILE_REPLACE_EXISTING)


def publish_private_directory(staged: Path, destination: Path) -> None:
    validate_private_dir(staged)
    if destination.exists():
        raise FileExistsError(str(destination))
    _publish(staged, destination)


@contextmanager
def lock_state_directories(*directories: Path):
    user = _service_sid()
    with ExitStack() as stack:
        identities = set()
        for directory in sorted({_local_path(path) for path in directories}):
            stack.enter_context(_parent_handles(directory, user))
            directory_handle = stack.enter_context(_open_handle(directory))
            identity = _validate_handle(directory_handle, user, directory=True, private=True)
            if identity in identities:
                continue
            identities.add(identity)
            handle = stack.enter_context(
                _open_handle(
                    directory / ".instance.lock",
                    win32con.GENERIC_READ | win32con.GENERIC_WRITE,
                    creation=win32con.OPEN_ALWAYS,
                    attributes=_security_attributes(user, directory=False),
                )
            )
            _validate_handle(handle, user, directory=False, private=True)
            try:
                flags = win32con.LOCKFILE_EXCLUSIVE_LOCK | win32con.LOCKFILE_FAIL_IMMEDIATELY
                win32file.LockFileEx(handle, flags, 1, 0, pywintypes.OVERLAPPED())
            except pywintypes.error as exc:
                if exc.winerror == winerror.ERROR_LOCK_VIOLATION:
                    raise ValueError(
                        "Another Codex RC instance is using this private state directory."
                    ) from None
                raise OSError(f"Cannot lock the Codex RC directory ({exc.winerror}).") from exc
        yield


@contextmanager
def bind_listeners(hosts: tuple[str, ...], port: int, backlog: int):
    with ExitStack() as stack:
        listeners = []
        for host in hosts:
            listener = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_STREAM))
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            try:
                listener.bind((host, port))
                listener.listen(backlog)
            except OSError as exc:
                raise OSError(f"Cannot listen on {host}:{port}: {exc.strerror}") from exc
            listener.setblocking(False)
            listeners.append(listener)
        yield listeners
