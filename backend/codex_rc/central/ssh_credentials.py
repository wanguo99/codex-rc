"""Convert explicitly supplied SSH credentials without persistence."""

import base64
import struct

import asyncssh

from .schemas import PasswordConnect, PrivateKeyConnect
from .ssh_connector import PasswordAuth, KeyAuth


def check_key_format(value: str):
    """Bound key parsing work; allow standard OpenSSH Ed25519 keys only."""
    lines = value.strip().splitlines()
    if (
        len(lines) < 3
        or lines[0] != "-----BEGIN OPENSSH PRIVATE KEY-----"
        or lines[-1] != "-----END OPENSSH PRIVATE KEY-----"
    ):
        raise ValueError("Expected an OpenSSH Ed25519 private key.")
    data = base64.b64decode("".join(lines[1:-1]), validate=True)
    magic = b"openssh-key-v1\0"
    if not data.startswith(magic):
        raise ValueError("Invalid key format.")
    pos = len(magic)

    def field(buffer, offset):
        length = struct.unpack_from(">I", buffer, offset)[0]
        begin = offset + 4
        end = begin + length
        if end > len(buffer):
            raise ValueError("Invalid key field.")
        return buffer[begin:end], end

    cipher, pos = field(data, pos)
    kdf, pos = field(data, pos)
    options, pos = field(data, pos)
    count = struct.unpack_from(">I", data, pos)[0]
    public, _ = field(data, pos + 4)
    algorithm, _ = field(public, 0)
    if count != 1 or algorithm != b"ssh-ed25519":
        raise ValueError("Expected one Ed25519 key.")
    if cipher == b"none":
        if kdf != b"none" or options:
            raise ValueError("Invalid key format.")
    else:
        salt, end = field(options, 0)
        rounds = struct.unpack_from(">I", options, end)[0]
        if kdf != b"bcrypt" or not 1 <= len(salt) <= 64 or not 1 <= rounds <= 32 or end + 4 != len(options):
            raise ValueError("Unsupported key encryption parameters.")


def temporary_credential(body: PasswordConnect | PrivateKeyConnect):
    if isinstance(body, PasswordConnect):
        return PasswordAuth(body.password.get_secret_value())
    try:
        value = body.privateKey.get_secret_value()
        check_key_format(value)
        key = asyncssh.import_private_key(
            value,
            passphrase=body.passphrase.get_secret_value() if body.passphrase else None,
        )
        if key.get_algorithm() != "ssh-ed25519":
            raise ValueError("Expected an Ed25519 key.")
        return KeyAuth(key)
    except (ValueError, struct.error, asyncssh.KeyImportError, asyncssh.KeyEncryptionError):
        raise ValueError("请提供 OpenSSH Ed25519 私钥及正确解密口令。") from None
