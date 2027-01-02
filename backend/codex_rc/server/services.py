"""Codex RC composition root. Route handlers receive only the dependencies they use."""

import sys
from dataclasses import dataclass, fields

from ..platform import host
from .auth import WebAuth
from .budget import ReadBudget
from .config import ServerConfig
from .operation_execution import OperationExecutor
from .operation_journal import OperationJournal
from .preferences import PreferenceService
from .registry import TargetRegistry
from .repository import SCHEMA_VERSION, StateRepository
from .runtime import TargetConnections
from .trusted_hosts import DirectSSHHosts, RemoteOnlySSHHosts, load_user_known_hosts, load_system_loopback_key


@dataclass(frozen=True, slots=True)
class ServiceContainer:
    repository: StateRepository
    auth: WebAuth
    registry: TargetRegistry
    connections: TargetConnections
    preferences: PreferenceService
    read_budget: ReadBudget
    snapshot_budget: ReadBudget
    operation_journal: OperationJournal
    operation_executor: OperationExecutor

    def __post_init__(self):
        for field in fields(self):
            if getattr(self, field.name) is None:
                raise ValueError(f"Missing Codex RC service: {field.name}")
        if (
            self.auth.repo is not self.repository
            or self.registry.repo is not self.repository
            or self.connections.registry is not self.registry
            or self.preferences.connections is not self.connections
            or self.operation_journal.registry is not self.registry
            or self.operation_executor.connections is not self.connections
            or self.operation_executor.journal is not self.operation_journal
        ):
            raise ValueError("Inconsistent Codex RC service dependencies.")
        if self.read_budget is self.snapshot_budget:
            raise ValueError("Snapshot and regular reads need independent budgets.")


def build_services(config: ServerConfig, *, require_bootstrap: bool) -> ServiceContainer:
    from ..audit import configure as configure_audit
    from ..recovery import require_released

    require_released(config.database)
    repo = StateRepository(config.database, serving=True)
    with repo.db(write=True) as db:
        repo.upgrade(db, SCHEMA_VERSION)
        configure_audit(db, "created_at", config.audit_policy)
    if require_bootstrap and not repo.has_admin():
        raise ValueError("Initialize the administrator using codex-rc init-admin first.")
    auth = WebAuth(repo, config.session_key, remember_days=config.remember_days)

    direct_hosts = None
    local_addresses = (config.host, config.lan_host) if config.lan_host else (config.host,)
    if config.ssh_direct_only:
        from .first_use_ssh import FirstUseSSH

        user_hosts = (
            load_user_known_hosts(config.ssh_user_known_hosts) if config.ssh_user_known_hosts else None
        )
        first_use = (
            FirstUseSSH(
                config.database.parent / "ssh-first-use-known-hosts",
                config.ssh_first_use_networks,
                config.ssh_auto_first_use_networks,
            )
            if config.ssh_first_use_networks or config.ssh_auto_first_use_networks
            else None
        )
        direct_hosts = DirectSSHHosts(
            config.ssh_hosts, user_hosts, local_addresses=local_addresses, first_use=first_use
        )
    local_guard = direct_hosts
    if config.windows_ssh_hosts and local_guard is None:
        loopback = load_system_loopback_key()
        local_guard = DirectSSHHosts(
            {("127.0.0.1", 22): loopback} if loopback else {}, local_addresses=local_addresses
        )
    elif local_guard is None and sys.platform == "linux":
        local_guard = DirectSSHHosts(config.ssh_hosts, local_addresses=local_addresses)
    remote_guard = None
    if sys.platform == "win32":
        remote_guard = RemoteOnlySSHHosts(
            config.ssh_hosts,
            config.windows_ssh_hosts,
            local_addresses=host.local_addresses,
            local_public_key=host.local_ssh_public_key,
        )
    registry = TargetRegistry(
        repo,
        direct_hosts=direct_hosts,
        windows_hosts=config.windows_ssh_hosts,
        local_guard=local_guard,
        self_ssh=config.self_ssh,
        remote_guard=remote_guard,
    )
    connections = TargetConnections(registry)
    preferences = PreferenceService(connections, config.session_key)

    journal = OperationJournal(registry, config.session_key)
    connections.on_interaction_resolved = journal.confirmed_interaction
    connections.on_connection_lost = journal.connection_lost
    return ServiceContainer(
        repository=repo,
        auth=auth,
        registry=registry,
        connections=connections,
        preferences=preferences,
        read_budget=ReadBudget(),
        snapshot_budget=ReadBudget(),
        operation_journal=journal,
        operation_executor=OperationExecutor(connections, journal, config.session_key),
    )
