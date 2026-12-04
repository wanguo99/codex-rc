"""Trusted, offline environment provisioning for the central service operator."""

import argparse
import json

from .auth import normalize_username
from .config import central_directory, private_file
from .registry import TargetRegistry
from .repository import CentralRepository
from .ssh_connector import ApprovedSSHBinding
from .vault import CredentialVault, initialize_vault_key
from pathlib import Path


def provision(argv):
    parser = argparse.ArgumentParser(prog="codex-rc " + argv[0])
    action = argv[0]
    if action == "transfer-platform-admin":
        parser.add_argument("--from-user", required=True)
        parser.add_argument("--to-user", required=True)
    elif action == "recover-platform-admin":
        parser.add_argument("--new-user", required=True)
    elif action == "approve-target":
        parser.add_argument("--user", required=True, help="RC account owning the environment")
        parser.add_argument("--label", help="Defaults to Linux user@SSH address")
        parser.add_argument("--address", required=True, help="Verified numeric SSH address")
        parser.add_argument("--port", type=int, default=22)
        parser.add_argument("--linux-user", required=True)
        parser.add_argument(
            "--socket-path", help="Defaults to the standard Codex socket under /home/<Linux user>"
        )
        parser.add_argument(
            "--host-key-file", required=True, type=Path, help="Independently verified Ed25519 public host key"
        )
    elif action in {"check-socket-owners", "activate-socket-owners"}:
        parser.add_argument("--inventory", type=Path, help="Deployment-owned socket inventory TOML.")
        parser.add_argument(
            "--known-hosts", type=Path, help="Verified SSH host pins for inventory endpoints."
        )
    elif action == "revoke-target":
        parser.add_argument("approval_id")
    args = parser.parse_args(argv[1:])
    directory = central_directory()
    database = directory / "central.sqlite3"
    private_file(database)
    if action in {"recover-platform-admin", "transfer-platform-admin"}:
        from ..instance import instance_locks
        from .offboarding import transfer_platform_admin, emergency_admin

        with instance_locks(database):
            repo = CentralRepository(database)
            if action == "transfer-platform-admin":
                transfer_platform_admin(
                    repo, normalize_username(args.from_user), normalize_username(args.to_user)
                )
                print("Platform role transferred. Both accounts must sign in again.")
            else:
                emergency_admin(repo, normalize_username(args.new_user))
        return 0
    if action in {"check-socket-owners", "activate-socket-owners"}:
        from .ownership import SocketInventory, activate_inventory, active_inventory, assess_existing
        from .trusted_hosts import load_trusted_hosts

        if bool(args.inventory) != bool(args.known_hosts):
            raise ValueError("Supply both --inventory and --known-hosts or omit both.")
        inventory = (
            SocketInventory.read(args.inventory, load_trusted_hosts(args.known_hosts))
            if args.inventory
            else None
        )
        if action == "activate-socket-owners":
            from ..instance import instance_locks

            if inventory is None:
                raise ValueError("Activation requires the verified inventory and host pins.")
            with instance_locks(database):
                activate_inventory(CentralRepository(database), inventory)
            print("Socket ownership policy activated.")
            return 0
        with CentralRepository.inspect(database) as db:
            report = assess_existing(db, inventory or active_inventory(db))
        print(json.dumps({"items": report}, separators=(",", ":")))
        return 0
    registry = TargetRegistry(CentralRepository(database))
    if action == "init-vault":
        CredentialVault(registry, initialize_vault_key(registry, directory))
        print("Central credential vault initialized.")
        return 0
    if action == "revoke-target":
        try:
            registry.revoke(args.approval_id)
        except KeyError:
            raise ValueError("Approval unavailable") from None
        registry.repo.audit(None, "binding.revoke", "success", args.approval_id)
        print("Binding revoked.")
        return 0
    user = registry.repo.login_record(normalize_username(args.user))
    if not user or not user["enabled"]:
        raise ValueError("RC account unavailable")
    with args.host_key_file.open("rb") as stream:
        data = stream.read(4097)
    if (
        len(data) > 4096
        or not data.strip().startswith(b"ssh-ed25519 ")
        or len(data.strip().splitlines()) != 1
    ):
        raise ValueError("Expected one OpenSSH Ed25519 public host key")
    socket_path = (
        args.socket_path
        if args.socket_path is not None
        else f"/home/{args.linux_user}/.codex/app-server-control/app-server-control.sock"
    )
    label = args.label if args.label is not None else f"{args.linux_user}@{args.address}"
    binding = ApprovedSSHBinding(args.address, args.port, args.linux_user, socket_path, data.decode("utf-8"))
    ident = registry.approve(user["id"], label, binding)
    registry.repo.audit(None, "binding.approve", "success", ident)
    print(ident)
    return 0
