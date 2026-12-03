"""Trusted, offline environment provisioning for the central service operator."""

import argparse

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
    if action == "approve-target":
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
    elif action == "revoke-target":
        parser.add_argument("approval_id")
    args = parser.parse_args(argv[1:])
    directory = central_directory()
    database = directory / "central.sqlite3"
    private_file(database)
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
