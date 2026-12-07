"""Deployment-verified SSH aliases and private Socket ownership."""

from collections import Counter
from dataclasses import dataclass
from pathlib import Path
import json
import re
import tomllib
from uuid import UUID, uuid4

from .config import private_file
from .ssh_connector import ApprovedSSHBinding, SSHEndpoint
from .trusted_hosts import parse_endpoint, canonical_host_key


@dataclass(frozen=True)
class SocketOwner:
    socket_id: str
    host: str
    user: str
    workspace: str
    linux_user: str
    paths: tuple[str, ...]
    legacy_local_socket: str | None


def fields(row, required, optional=()):
    if not isinstance(row, dict) or not set(required) <= row.keys() <= set(required) | set(optional):
        raise ValueError("Invalid socket ownership inventory fields.")


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", value):
        raise ValueError("Invalid inventory identifier.")
    return value


def uuid_field(value):
    if not isinstance(value, str) or str(UUID(value)) != value:
        raise ValueError("Expected a canonical user or workspace UUID in the ownership inventory.")
    return value


def strings(value):
    if not isinstance(value, list) or not value or not all(isinstance(v, str) and v for v in value):
        raise ValueError("Expected a nonempty list of strings in the ownership inventory.")
    return value


class SocketInventory:
    def __init__(self, data, pins):
        fields(data, {"hosts", "sockets"})
        if not all(isinstance(data[k], list) for k in ("hosts", "sockets")):
            raise ValueError("Invalid ownership inventory.")
        self.data = data
        self.hosts = {}
        self.owners = {}
        self.paths = {}
        legacy_marker_seen = False
        host_ids = set()
        keys = {}
        for host in data["hosts"]:
            fields(host, {"id", "endpoints"})
            ident = identifier(host["id"])
            if ident in host_ids:
                raise ValueError("Duplicate inventory host.")
            host_ids.add(ident)
            for alias in strings(host["endpoints"]):
                endpoint = parse_endpoint(alias)
                pin = canonical_host_key(pins[endpoint]) if endpoint in pins else None
                if not pin or endpoint in self.hosts or keys.get(pin, ident) != ident:
                    raise ValueError("Unpinned, duplicate or ambiguous inventory host alias.")
                self.hosts[endpoint] = ident, pin
                keys[pin] = ident
        for socket in data["sockets"]:
            fields(socket, {"id", "host", "user_id", "workspace_id", "linux_user", "paths"}, {"local_socket"})
            owner = SocketOwner(
                identifier(socket["id"]),
                identifier(socket["host"]),
                uuid_field(socket["user_id"]),
                uuid_field(socket["workspace_id"]),
                socket["linux_user"],
                tuple(strings(socket["paths"])),
                socket.get("local_socket"),
            )
            if (
                owner.host not in host_ids
                or owner.socket_id in self.owners
                or not isinstance(owner.linux_user, str)
            ):
                raise ValueError("Duplicate or unrecognized inventory socket identity.")
            for path in owner.paths:
                SSHEndpoint("127.0.0.1", 22, owner.linux_user, path)
                if (owner.host, path) in self.paths:
                    raise ValueError("A host socket path has multiple inventory entries.")
                self.paths[owner.host, path] = owner
            # Historical signed inventories may include a retired direct marker.
            # Validate it for backup integrity, never use it to authorize a transport.
            if owner.legacy_local_socket is not None:
                if legacy_marker_seen or not isinstance(owner.legacy_local_socket, str):
                    raise ValueError("Invalid or ambiguous historical socket marker.")
                SSHEndpoint("127.0.0.1", 22, owner.linux_user, owner.legacy_local_socket)
                legacy_marker_seen = True
            self.owners[owner.socket_id] = owner

    @classmethod
    def read(cls, path: Path, pins):
        private_file(path)
        with path.open("rb") as stream:
            data = stream.read(256 * 1024 + 1)
        if len(data) > 256 * 1024:
            raise ValueError("Socket ownership inventory exceeds the size limit.")
        return cls(tomllib.loads(data.decode("utf-8")), pins)

    def assess(self, endpoint: SSHEndpoint, user, workspace):
        host = self.hosts.get((endpoint.address, endpoint.port))
        if not host:
            return "unverified", "unknown_host", None
        host_id, pin = host
        if isinstance(endpoint, ApprovedSSHBinding) and canonical_host_key(endpoint.host_public_key) != pin:
            return "conflict", "host_key_changed", None
        owner = self.paths.get((host_id, endpoint.socket_path))
        if not owner:
            return "unverified", "unknown_socket", None
        if (user, workspace, endpoint.username) != (owner.user, owner.workspace, owner.linux_user):
            return "conflict", "owner_mismatch", owner
        if not isinstance(endpoint, ApprovedSSHBinding):
            return "unverified", "pending_approval", owner
        return "confirmed", "matches_inventory", owner


def assess_existing(db, inventory):
    """Read one transaction snapshot; report IDs and categories only."""
    records = []
    matched = Counter()
    for kind, table in (("binding", "approved_bindings"), ("request", "environment_requests")):
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
            continue
        condition = " WHERE enabled=1" if kind == "binding" else ""
        for row in db.execute(f"SELECT * FROM {table}{condition} ORDER BY id"):
            status, reason, owner = "unverified", "no_inventory", None
            if inventory:
                endpoint = (row["address"], row["port"], row["linux_user"], row["socket_path"])
                try:
                    binding = (
                        ApprovedSSHBinding(*endpoint, row["host_key"])
                        if kind == "binding"
                        else SSHEndpoint(*endpoint)
                    )
                    status, reason, owner = inventory.assess(binding, row["user_id"], row["workspace_id"])
                except (TypeError, ValueError):
                    status, reason = "unverified", "invalid_legacy_endpoint"
            socket_id = owner.socket_id if owner else None
            if kind == "binding" and socket_id:
                matched[socket_id] += 1
            records.append((kind, row["id"], status, reason, socket_id))
    report = []
    for kind, ident, status, reason, socket_id in records:
        if kind == "binding" and matched[socket_id] > 1:
            status, reason = "conflict", "multiple_bindings"
        report.append({"type": kind, "id": ident, "status": status, "reason": reason})
    return report


def has_policy(db):
    return (
        db.execute("PRAGMA user_version").fetchone()[0] >= 12
        and db.execute("SELECT 1 FROM socket_policy WHERE id=1").fetchone() is not None
    )


def active_inventory(db):
    if not has_policy(db):
        return None
    row = db.execute("SELECT inventory,pins FROM socket_policy WHERE id=1").fetchone()
    pins = {(address, port): key for address, port, key in json.loads(row["pins"])}
    return SocketInventory(json.loads(row["inventory"]), pins)


def activate_inventory(repo, inventory):
    """Replace policy and classify legacy grants in one offline write transaction."""
    with repo.db(write=True) as db:
        for owner in inventory.owners.values():
            if not db.execute(
                "SELECT 1 FROM workspaces WHERE id=? AND owner_id=?", (owner.workspace, owner.user)
            ).fetchone():
                raise ValueError("Inventory references an unknown owner or workspace.")
        report = assess_existing(db, inventory)
        repo.upgrade(db, 12)
        previous = {r["binding_id"]: r["socket_id"] for r in db.execute("SELECT * FROM socket_claims")}
        db.execute("DELETE FROM socket_claims")
        pins = [[addr, port, pin] for (addr, port), (_, pin) in inventory.hosts.items()]
        db.execute(
            """INSERT INTO socket_policy VALUES (1,?,?,?) ON CONFLICT(id) DO UPDATE SET
                      revision=excluded.revision, inventory=excluded.inventory, pins=excluded.pins""",
            (str(uuid4()), json.dumps(inventory.data), json.dumps(pins)),
        )
        for item in report:
            if item["type"] != "binding":
                continue
            bid = item["id"]
            row = db.execute("SELECT * FROM approved_bindings WHERE id=?", (bid,)).fetchone()
            if item["status"] == "confirmed":
                host, _ = inventory.hosts[row["address"], row["port"]]
                socket_id = inventory.paths[host, row["socket_path"]].socket_id
                if previous.get(bid, socket_id) == socket_id:
                    db.execute("INSERT INTO socket_claims VALUES (?,?)", (socket_id, bid))
                    continue
            if item["status"] == "conflict" or bid in previous:
                db.execute("UPDATE approved_bindings SET enabled=0 WHERE id=?", (bid,))
                db.execute("UPDATE targets SET status='disabled' WHERE id=?", (row["target_id"],))
                db.execute(
                    "INSERT INTO audit (action,object_id,outcome,created_at) VALUES ('binding.revoke',?,'ownership_changed',unixepoch())",
                    (bid,),
                )
        db.execute(
            "INSERT INTO audit (action,outcome,created_at) VALUES ('socket_policy.activate','success',unixepoch())"
        )
