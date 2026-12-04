"""Per-target credential encryption. Credentials are never persisted in plaintext."""

from __future__ import annotations

import json
import os
import secrets
from pathlib import Path
from dataclasses import dataclass
from time import time
from uuid import uuid4

import asyncssh
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .config import private_file, validate_private_dir
from .registry import TargetRegistry
from .repository import CentralIdentity
from .ssh_connector import KeyAuth, PasswordAuth


@dataclass(frozen=True)
class PreparedPassword:
    binding_id: str
    expected: str | None
    revision: str
    nonce: bytes
    ciphertext: bytes


def vault_available(directory: Path) -> bool:
    try:
        read_vault_key(directory)
        return True
    except VaultUnavailable:
        return False


class VaultUnavailable(ValueError):
    pass


def initialize_vault_key(registry: TargetRegistry, directory: Path) -> bytes:
    """Explicit local initialization; do not silently create a key for ciphertext."""
    validate_private_dir(directory)
    path = directory / "vault-key"
    if os.geteuid() == 0:
        raise VaultUnavailable("Vault requires an unprivileged service user")
    if not path.exists():
        with registry.repo.db(write=True) as conn:
            if (
                conn.execute("SELECT 1 FROM vault_metadata LIMIT 1").fetchone()
                or conn.execute(
                    "SELECT 1 FROM target_credentials WHERE ciphertext IS NOT NULL LIMIT 1"
                ).fetchone()
                or conn.execute("SELECT 1 FROM target_passwords LIMIT 1").fetchone()
            ):
                raise VaultUnavailable("Existing credential data requires its original vault key")
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "wb") as stream:
                stream.write(secrets.token_bytes(32))
    return read_vault_key(directory)


def read_vault_key(directory: Path) -> bytes:
    path = directory / "vault-key"
    try:
        validate_private_dir(directory)
        private_file(path)
        value = path.read_bytes()
    except (OSError, ValueError):
        raise VaultUnavailable("Vault master key is missing or not private") from None
    if len(value) != 32:
        raise VaultUnavailable("Invalid vault master key")
    return value


class CredentialVault:
    def __init__(self, registry: TargetRegistry, master_key: bytes):
        if len(master_key) != 32:
            raise VaultUnavailable("Invalid vault master key")
        self.registry = registry
        self.cipher = AESGCM(master_key)
        # Fail closed even for rotation: a wrong key must never overwrite
        # still-recoverable credentials with unrelated ciphertext.
        with registry.repo.db(write=True) as conn:
            row = conn.execute("SELECT nonce,key_check FROM vault_metadata WHERE id=1").fetchone()
            marker = b"codex-rc:vault-key:v1"
            context = b"codex-rc:vault-check"
            if row is None:
                if (
                    conn.execute(
                        "SELECT 1 FROM target_credentials WHERE ciphertext IS NOT NULL LIMIT 1"
                    ).fetchone()
                    or conn.execute("SELECT 1 FROM target_passwords LIMIT 1").fetchone()
                ):
                    raise VaultUnavailable("Existing credential data requires its original vault key")
                nonce = secrets.token_bytes(12)
                conn.execute(
                    "INSERT INTO vault_metadata VALUES (1,?,?)",
                    (nonce, self.cipher.encrypt(nonce, marker, context)),
                )
            else:
                try:
                    if self.cipher.decrypt(row["nonce"], row["key_check"], context) != marker:
                        raise ValueError("Key marker mismatch")
                except (InvalidTag, ValueError, TypeError):
                    raise VaultUnavailable("Vault master key authentication failed") from None

    @staticmethod
    def aad(binding, target_id, revision, public_key):
        return json.dumps(
            [
                "codex-rc:credential:v1",
                binding["id"],
                binding["workspace_id"],
                binding["user_id"],
                binding["address"],
                binding["port"],
                binding["linux_user"],
                binding["socket_path"],
                binding["host_key"],
                target_id,
                revision,
                public_key,
            ],
            separators=(",", ":"),
        ).encode()

    @staticmethod
    def password_info(db, target):
        row = db.execute(
            "SELECT revision,updated_at FROM target_passwords WHERE target_id=?", (target,)
        ).fetchone()
        return {"revision": row["revision"], "updatedAt": row["updated_at"]} if row else None

    @staticmethod
    def password_aad(binding, target, revision):
        return b"codex-rc:ssh-password:v1:" + CredentialVault.aad(binding, target, revision, "")

    def prepare_password(self, db, owner, target, secret):
        self.registry.require_active(db, owner, recent=True)
        binding = self.registry.owned(db, owner, target)
        old = self.password_info(db, target)
        revision = str(uuid4())
        nonce = secrets.token_bytes(12)
        cipher = self.cipher.encrypt(nonce, secret.encode(), self.password_aad(binding, target, revision))
        return PreparedPassword(binding["id"], old["revision"] if old else None, revision, nonce, cipher)

    @staticmethod
    def commit_password(db, owner, target, prepared):
        binding = TargetRegistry.owned(db, owner, target)
        old = CredentialVault.password_info(db, target)
        if binding["id"] != prepared.binding_id or (old["revision"] if old else None) != prepared.expected:
            raise PermissionError("Saved SSH credential changed")
        db.execute(
            """INSERT INTO target_passwords VALUES (?,?,?,?,?,?,?,?)
            ON CONFLICT(target_id) DO UPDATE SET revision=excluded.revision,nonce=excluded.nonce,
            ciphertext=excluded.ciphertext,updated_at=excluded.updated_at""",
            (
                target,
                binding["id"],
                owner.workspace_id,
                owner.user_id,
                prepared.revision,
                prepared.nonce,
                prepared.ciphertext,
                time(),
            ),
        )

    def load_password(self, owner, target, revision):
        with self.registry.repo.db() as db:
            self.registry.require_active(db, owner, recent=True)
            binding = self.registry.owned(db, owner, target)
            row = db.execute(
                "SELECT * FROM target_passwords WHERE target_id=? AND revision=?", (target, revision)
            ).fetchone()
            if not row:
                raise VaultUnavailable("Saved SSH password unavailable or changed")
            try:
                return PasswordAuth(
                    self.cipher.decrypt(
                        row["nonce"], row["ciphertext"], self.password_aad(binding, target, revision)
                    ).decode()
                )
            except (InvalidTag, ValueError, TypeError):
                raise VaultUnavailable("Saved SSH password cannot be authenticated") from None

    @staticmethod
    def view(row):
        key = asyncssh.import_public_key(row["public_key"])
        return {
            "kind": row["kind"],
            "revision": row["revision"],
            "publicKey": row["public_key"],
            "fingerprint": key.get_fingerprint(),
            "hasPrivateKey": row["kind"] == "dedicated",
        }

    @staticmethod
    def canonical_public(public: str):
        if (
            not isinstance(public, str)
            or len(public) > 8192
            or "\n" in public.strip()
            or "PRIVATE KEY" in public
        ):
            raise ValueError("Expected one public key")
        fields = public.strip().split(maxsplit=2)
        if len(fields) < 2 or fields[0] != "ssh-ed25519":
            raise ValueError("Only Ed25519 public keys are supported by the M3 preview")
        try:
            key = asyncssh.import_public_key(" ".join(fields[:2]))
        except (ValueError, asyncssh.KeyImportError):
            raise ValueError("Invalid public key") from None
        if key.get_algorithm() != "ssh-ed25519":
            raise ValueError("Invalid public key")
        # Discard user-supplied comments; imported public data cannot sign.
        return " ".join(key.export_public_key().decode().split()[:2])

    def metadata(self, identity: CentralIdentity, target_id: str):
        with self.registry.repo.db() as conn:
            self.registry.require_active(conn, identity)
            self.registry.owned(conn, identity, target_id)
            row = conn.execute("SELECT * FROM target_credentials WHERE target_id=?", (target_id,)).fetchone()
            return self.view(row) if row else None

    def generate(self, identity: CentralIdentity, target_id: str, expected_revision: int):
        key = asyncssh.generate_private_key("ssh-ed25519")
        public = self.canonical_public(key.export_public_key().decode())
        return self._replace(identity, target_id, expected_revision, public, key.export_private_key())

    def import_public(self, identity: CentralIdentity, target_id: str, expected_revision: int, public: str):
        return self._replace(identity, target_id, expected_revision, self.canonical_public(public), None)

    def _replace(self, identity, target_id, expected_revision, public, private):
        with self.registry.repo.db(write=True) as conn:
            self.registry.require_active(conn, identity, recent=True)
            binding = self.registry.owned(conn, identity, target_id)
            old = conn.execute(
                "SELECT revision FROM target_credentials WHERE target_id=?", (target_id,)
            ).fetchone()
            actual = old["revision"] if old else 0
            if actual != expected_revision:
                raise ValueError("Credential revision changed")
            revision = actual + 1
            nonce = secrets.token_bytes(12) if private is not None else None
            encrypted = (
                self.cipher.encrypt(nonce, private, self.aad(binding, target_id, revision, public))
                if nonce
                else None
            )
            kind = "dedicated" if private is not None else "public_only"
            conn.execute(
                """INSERT INTO target_credentials VALUES (?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(target_id) DO UPDATE SET revision=excluded.revision,kind=excluded.kind,
                public_key=excluded.public_key,nonce=excluded.nonce,ciphertext=excluded.ciphertext,updated_at=excluded.updated_at""",
                (
                    target_id,
                    binding["id"],
                    identity.workspace_id,
                    identity.user_id,
                    revision,
                    kind,
                    public,
                    nonce,
                    encrypted,
                    time(),
                ),
            )
            return self.view(
                conn.execute("SELECT * FROM target_credentials WHERE target_id=?", (target_id,)).fetchone()
            )

    @staticmethod
    def pending_info(db, target):
        row = db.execute(
            """SELECT id,revision,public_key,'dedicated' AS kind FROM candidate_credentials
            WHERE target_id=?""",
            (target,),
        ).fetchone()
        return dict(id=row["id"], **CredentialVault.view(row)) if row else None

    def prepare_rotation(self, owner, target, expected_revision):
        with self.registry.repo.db(write=True) as db:
            self.registry.require_active(db, owner, recent=True)
            binding = self.registry.owned(db, owner, target)
            current = db.execute(
                "SELECT revision FROM target_credentials WHERE target_id=?", (target,)
            ).fetchone()
            if not current or current["revision"] != expected_revision:
                raise ValueError("Credential revision changed")
            existing = self.pending_info(db, target)
            if existing:
                return existing
            key = asyncssh.generate_private_key("ssh-ed25519")
            public = self.canonical_public(key.export_public_key().decode())
            nonce = secrets.token_bytes(12)
            revision = expected_revision + 1
            encrypted = self.cipher.encrypt(
                nonce, key.export_private_key(), self.aad(binding, target, revision, public)
            )
            db.execute(
                "INSERT INTO candidate_credentials VALUES (?,?,?,?,?,?)",
                (target, str(uuid4()), revision, public, nonce, encrypted),
            )
            return self.pending_info(db, target)

    @staticmethod
    def promote(db, target, candidate_id, revision):
        row = db.execute(
            "SELECT * FROM candidate_credentials WHERE target_id=? AND id=? AND revision=?",
            (target, candidate_id, revision),
        ).fetchone()
        if (
            not row
            or not db.execute(
                """UPDATE target_credentials SET revision=?,kind='dedicated',
             public_key=?,nonce=?,ciphertext=?,updated_at=? WHERE target_id=? AND revision=?""",
                (revision, row["public_key"], row["nonce"], row["ciphertext"], time(), target, revision - 1),
            ).rowcount
        ):
            raise PermissionError("Candidate changed")
        db.execute("DELETE FROM candidate_credentials WHERE target_id=? AND id=?", (target, candidate_id))

    def load_for_connection(
        self,
        identity: CentralIdentity,
        target_id: str,
        expected_revision: int,
        candidate_id: str | None = None,
    ) -> KeyAuth:
        """Internal authorized transport construction only; never serialized to HTTP."""
        with self.registry.repo.db() as conn:
            self.registry.require_active(conn, identity, recent=True)
            binding = self.registry.owned(conn, identity, target_id)
            if candidate_id:
                row = conn.execute(
                    """SELECT c.*, 'dedicated' AS kind FROM candidate_credentials c
                    JOIN target_credentials a ON a.target_id=c.target_id AND a.revision=c.revision-1
                    WHERE c.target_id=? AND c.id=?""",
                    (target_id, candidate_id),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM target_credentials WHERE target_id=?", (target_id,)
                ).fetchone()
            if not row or row["kind"] != "dedicated" or row["revision"] != expected_revision:
                raise VaultUnavailable("Dedicated credential unavailable or changed")
            try:
                private = self.cipher.decrypt(
                    row["nonce"],
                    row["ciphertext"],
                    self.aad(binding, target_id, expected_revision, row["public_key"]),
                )
                key = asyncssh.import_private_key(private)
                if self.canonical_public(key.export_public_key().decode()) != row["public_key"]:
                    raise ValueError("Credential public key mismatch")
                return KeyAuth(key)
            except (InvalidTag, ValueError, TypeError, asyncssh.KeyImportError):
                raise VaultUnavailable("Stored credential cannot be authenticated") from None
