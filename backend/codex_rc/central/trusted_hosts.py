"""Deployment-owned exact SSH host pins for self-service enrollment."""

from pathlib import Path
import ipaddress
import re
import stat
import os

import asyncssh


def load_trusted_hosts(path: Path) -> dict[tuple[str, int], str]:
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o022:
        raise ValueError(
            "SSH trusted hosts file must be owned by the service user and not writable by others."
        )
    if info.st_size > 256 * 1024:
        raise ValueError("SSH trusted hosts file exceeds the size limit.")
    result = {}
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            endpoint, algorithm, encoded, *_ = line.split()
            match = re.fullmatch(r"\[([^\]]+)\]:(\d+)", endpoint)
            address, port = (match[1], int(match[2])) if match else (endpoint, 22)
            ip = ipaddress.ip_address(address)
            if (
                str(ip) != address
                or ip.is_unspecified
                or ip.is_multicast
                or getattr(ip, "scope_id", None)
                or not 1 <= port <= 65535
                or algorithm != "ssh-ed25519"
            ):
                raise ValueError()
            key = asyncssh.import_public_key(f"{algorithm} {encoded}")
            if key.get_algorithm() != "ssh-ed25519":
                raise ValueError()
            canonical = " ".join(key.export_public_key().decode().split()[:2])
            if (address, port) in result and result[address, port] != canonical:
                raise ValueError()
            result[address, port] = canonical
        except (ValueError, asyncssh.KeyImportError):
            raise ValueError(f"Invalid or conflicting trusted SSH host at line {number}.") from None
    return result
