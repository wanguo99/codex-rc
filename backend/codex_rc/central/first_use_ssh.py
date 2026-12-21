"""SSH host-key confirmation for explicitly enabled private network ranges."""

import asyncio
from dataclasses import dataclass
from errno import EADDRNOTAVAIL
from ipaddress import IPv4Address, IPv4Network
import os
import socket
from tempfile import NamedTemporaryFile
from time import monotonic
from uuid import uuid4

import asyncssh
from fastapi import HTTPException

from .trusted_hosts import canonical_host_key, load_trusted_hosts


PRIVATE_NETWORKS = tuple(map(IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
CONFIRMATION_SECONDS = 120


def parse_first_use_networks(values):
    networks = tuple(map(IPv4Network, values))
    if len(networks) > 16 or any(
        not any(network.subnet_of(private) for private in PRIVATE_NETWORKS) for network in networks
    ):
        raise ValueError("SSH first-use networks must be private IPv4 CIDRs.")
    return networks


@dataclass(frozen=True)
class HostConfirmation:
    owner: tuple[str, str, str]
    endpoint: tuple[str, int]
    username: str
    key: str
    expires: float
    platform: str


class HostProbe(asyncssh.SSHClient):
    """Read only the software identifier from this key exchange. Never authenticate."""

    connection = None

    def connection_made(self, conn):
        self.connection = conn

    def platform(self):
        version = self.connection.get_extra_info("server_version", "") if self.connection else ""
        if version.startswith("SSH-2.0-OpenSSH_for_Windows_"):
            return "windows"
        if version.startswith("SSH-2.0-OpenSSH_") and any(name in version for name in ("Ubuntu", "Debian")):
            return "linux"
        return "unknown"


class FirstUseSSH:
    def __init__(self, path, networks, auto_networks=()):
        self.path = path
        self.networks = parse_first_use_networks(networks + auto_networks)
        self.auto_networks = parse_first_use_networks(auto_networks)
        self.windows_path = path.with_name("windows-first-use-known-hosts")
        try:
            self.windows_pins = load_trusted_hosts(self.windows_path) if auto_networks else {}
        except FileNotFoundError:
            self.windows_pins = {}
        try:
            self.pins = load_trusted_hosts(path)
        except FileNotFoundError:
            self.pins = {}
        self.attempts: list[tuple[float, str]] = []
        self.probing: set[str] = set()
        self.confirmations = {}

    def permits(self, endpoint):
        address, port = endpoint
        if port != 22:
            return False
        try:
            ip = IPv4Address(address)
        except ValueError:
            return False
        if not any(
            ip in network
            and (network.prefixlen >= 31 or ip not in (network.network_address, network.broadcast_address))
            for network in self.networks
        ):
            return False
        # Never learn a new pin for an address assigned to the service machine.
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind((address, 0))
            except OSError as exc:
                return exc.errno == EADDRNOTAVAIL
        return False

    def automatic(self, endpoint):
        ip = IPv4Address(endpoint[0])
        return any(
            ip in net and (net.prefixlen >= 31 or ip not in (net.network_address, net.broadcast_address))
            for net in self.auto_networks
        )

    def windows_key(self, endpoint):
        key = self.windows_pins.get(endpoint)
        return key if key and self.permits(endpoint) and self.automatic(endpoint) else None

    def get(self, endpoint):
        key = self.pins.get(endpoint)
        return key if key and self.permits(endpoint) else None

    @staticmethod
    def owner_scope(owner):
        return owner.user_id, owner.workspace_id, owner.device_id

    async def discover(self, owner, endpoint, username, local_keys):
        now = monotonic()
        self.attempts = [entry for entry in self.attempts if entry[0] > now - 300]
        self.confirmations = {key: value for key, value in self.confirmations.items() if value.expires > now}
        if not self.permits(endpoint):
            raise HTTPException(403, "此地址不在允许首次连接的 SSH 网段内。")
        if (
            owner.user_id in self.probing
            or len(self.probing) >= 4
            or len(self.attempts) >= 32
            or sum(user == owner.user_id for _, user in self.attempts) >= 4
        ):
            raise HTTPException(429, "SSH 主机核验次数过多，请稍后重试。")
        self.attempts.append((now, owner.user_id))
        self.probing.add(owner.user_id)
        probe = HostProbe() if self.automatic(endpoint) else None
        try:
            async with asyncio.timeout(6):
                key = await asyncssh.get_server_host_key(
                    *endpoint,
                    config=None,
                    server_host_key_algs=["ssh-ed25519"],
                    options=asyncssh.SSHClientConnectionOptions(config=None, client_factory=lambda: probe)
                    if probe
                    else None,
                )
            if key is None:
                raise ValueError("No host key")
            canonical = canonical_host_key(key.export_public_key())
        except (asyncssh.Error, OSError, ValueError, TimeoutError):
            raise HTTPException(502, "无法获取 SSH 主机指纹，请核对设备地址和 SSH 服务。") from None
        finally:
            self.probing.remove(owner.user_id)
        if canonical in local_keys:
            raise HTTPException(403, "本机 SSH 主机使用已有的本机授权配置。")
        platform = probe.platform() if probe else "linux"
        identifier = uuid4()
        self.confirmations[identifier] = HostConfirmation(
            self.owner_scope(owner),
            endpoint,
            username,
            canonical,
            monotonic() + CONFIRMATION_SECONDS,
            platform,
        )
        return {"sshPlatform": platform, "confirmationId": identifier, "fingerprint": key.get_fingerprint()}

    def confirm(self, owner, endpoint, username, identifier, current_key, *, windows=False):
        pending = self.confirmations.get(identifier)
        if (
            not pending
            or pending.platform not in ("unknown", "windows" if windows else "linux")
            or pending.owner != self.owner_scope(owner)
            or pending.endpoint != endpoint
            or pending.username != username
            or pending.expires <= monotonic()
            or not self.permits(endpoint)
        ):
            raise HTTPException(409, "SSH 主机确认已失效，请重新验证。")
        del self.confirmations[identifier]
        if current_key is not None:
            if current_key == pending.key:
                return current_key
            raise HTTPException(409, "SSH 主机指纹已变化，请核对设备上的指纹。")
        # The private state directory is already held by one RC process.
        # No await between validating the pin, replacing the file and publishing it.
        path = self.windows_path if windows else self.path
        pins = {**(self.windows_pins if windows else self.pins), endpoint: pending.key}
        temporary = None
        try:
            with NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.path.parent, delete=False) as stream:
                temporary = stream.name
                for (address, port), key in pins.items():
                    name = address if port == 22 else f"[{address}]:{port}"
                    stream.write(f"{name} {key}\n")
                if stream.tell() > 256 * 1024:
                    raise ValueError("Too many host pins")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
            temporary = None
        except (OSError, ValueError):
            raise HTTPException(503, "无法保存 SSH 主机指纹，请联系部署者。") from None
        finally:
            if temporary:
                os.unlink(temporary)
        if windows:
            self.windows_pins = pins
        else:
            self.pins = pins
        return pending.key
