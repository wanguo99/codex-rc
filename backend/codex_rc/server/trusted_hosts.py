"""Deployment-owned exact SSH host pins for self-service enrollment."""

from pathlib import Path
import ipaddress
import re
import stat
import os
import sys

import asyncssh

from ..platform import host


def parse_endpoint(value):
    match = re.fullmatch(r"\[([^\]]+)\]:(\d+)", value)
    address, port = (match[1], int(match[2])) if match else (value, 22)
    ip = ipaddress.ip_address(address)
    if (
        str(ip) != address
        or ip.is_unspecified
        or ip.is_multicast
        or getattr(ip, "scope_id", None)
        or not 1 <= port <= 65535
    ):
        raise ValueError("Invalid trusted SSH endpoint.")
    return address, port


def canonical_host_key(value):
    try:
        key = asyncssh.import_public_key(value)
        if key.get_algorithm() != "ssh-ed25519":
            raise ValueError("Expected an Ed25519 SSH host key.")
        return " ".join(key.export_public_key().decode().split()[:2])
    except asyncssh.KeyImportError:
        raise ValueError("Invalid SSH host key.") from None


def read_host_file(path: Path, owner: int) -> str:
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != owner or info.st_mode & 0o022:
        raise ValueError(
            "SSH trusted hosts file must be owned by the service user and not writable by others."
        )
    if info.st_size > 256 * 1024:
        raise ValueError("SSH trusted hosts file exceeds the size limit.")
    return path.read_text(encoding="utf-8")


def read_configured_host_file(path: Path) -> str:
    if sys.platform != "win32":
        return read_host_file(path, os.geteuid())
    with host.open_private_read(path) as stream:
        raw = stream.read(256 * 1024 + 1)
    if len(raw) > 256 * 1024:
        raise ValueError("SSH trusted hosts file exceeds the size limit.")
    return raw.decode("utf-8")


def load_trusted_hosts(path: Path) -> dict[tuple[str, int], str]:
    result = {}
    for number, line in enumerate(read_configured_host_file(path).splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            endpoint, algorithm, encoded, *_ = line.split()
            address, port = parse_endpoint(endpoint)
            canonical = canonical_host_key(f"{algorithm} {encoded}")
            if (address, port) in result and result[address, port] != canonical:
                raise ValueError()
            result[address, port] = canonical
        except (ValueError, asyncssh.KeyImportError):
            raise ValueError(f"Invalid or conflicting trusted SSH host at line {number}.") from None
    return result


def load_system_loopback_key(path=Path("/etc/ssh/ssh_host_ed25519_key.pub")):
    if sys.platform == "win32":
        return None
    try:
        return canonical_host_key(read_host_file(path, 0))
    except FileNotFoundError:
        return None


def load_user_known_hosts(path: Path):
    """Only exact numeric endpoints or hashes can grant outbound SSH access."""
    known = asyncssh.SSHKnownHosts()
    try:
        data = read_configured_host_file(path)
    except (OSError, ValueError):
        return known
    for line in data.splitlines():
        fields = line.split()
        revoked = bool(fields and fields[0] == "@revoked")
        if revoked:
            fields = fields[1:]
        if len(fields) < 3 or fields[1] != "ssh-ed25519":
            continue
        for token in fields[0].split(","):
            try:
                if not revoked and not token.startswith("|1|"):
                    parse_endpoint(token)
                key = canonical_host_key(" ".join(fields[1:3]))
                known.load(("@revoked " if revoked else "") + token + " " + key)
            except ValueError:
                continue
    return known


class DirectSSHHosts:
    def __init__(self, pins, user_hosts=None, *, local_addresses=(), first_use=None):
        self.pins = {endpoint: canonical_host_key(key) for endpoint, key in pins.items()}
        self.user_hosts = user_hosts
        self.local_addresses = frozenset(local_addresses)
        self.first_use = first_use
        self.loopback_keys = {
            key for (address, _), key in self.pins.items() if ipaddress.ip_address(address).is_loopback
        }

    def is_local(self, binding):
        return (
            binding.address in self.local_addresses
            or ipaddress.ip_address(binding.address).is_loopback
            or canonical_host_key(binding.host_public_key) in self.loopback_keys
        )

    def allows_account(self, binding):
        if not self.is_local(binding):
            return True
        # The Windows host gate rejects all local targets before account checks.
        if sys.platform == "win32":
            return False
        import pwd

        try:
            return pwd.getpwnam(binding.username).pw_uid != os.geteuid()
        except KeyError:
            return False

    def get(self, endpoint):
        has_pin, key = self.configured_pin(endpoint)
        if has_pin or self.first_use is None:
            return key
        return self.first_use.get(endpoint)

    def configured_pin(self, endpoint):
        if key := self.pins.get(endpoint):
            return True, key
        if self.user_hosts is None:
            return False, None
        address, port = endpoint
        try:
            if ipaddress.ip_address(address).is_loopback:
                return True, None
            name = address if port == 22 else f"[{address}]:{port}"
            if parse_endpoint(name) != endpoint:
                return True, None
        except ValueError:
            return True, None
        # Matching the exact OpenSSH token avoids falling back from a custom port to 22.
        keys, _, revoked, *_ = self.user_hosts.match(name, "", None)
        candidates = {canonical_host_key(key.export_public_key()) for key in keys if key not in revoked}
        return bool(keys or revoked), next(iter(candidates)) if len(candidates) == 1 else None


class RemoteOnlySSHHosts:
    """Revalidate local addresses and local host identity at each use of a pinned target."""

    def __init__(self, linux_pins, windows_pins, *, local_addresses, local_public_key):
        self.linux_pins = dict(linux_pins)
        self.windows_pins = dict(windows_pins)
        self.local_addresses = local_addresses
        self.local_public_key = local_public_key

    def allows(self, binding):
        pins = self.windows_pins if binding.windows else self.linux_pins
        key = canonical_host_key(binding.host_public_key)
        if pins.get((binding.address, binding.port)) != key:
            return False
        ip = ipaddress.ip_address(binding.address)
        if isinstance(ip, ipaddress.IPv6Address):
            ip = ip.ipv4_mapped or ip
        if ip.is_loopback:
            return False
        try:
            addresses = self.local_addresses()
            if not addresses or str(ip) in addresses:
                return False
            local_key = self.local_public_key()
            return local_key is None or key != canonical_host_key(local_key)
        except (OSError, ValueError):
            return False
