"""Shared SFTP directory identity checks for authorized SSH targets."""

import re

import asyncssh


BLOCKED_DIRECTORIES = frozenset({".git", ".ssh", ".codex", ".codex-rc"})
RESERVED_NAME = re.compile(
    r"(?:CON(?:IN\$|OUT\$)?|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³]) *(?:\.|$)", re.IGNORECASE
)


def normalize_sftp_path(path: str, windows: bool) -> str:
    if windows:
        path = path.replace("\\", "/")
        if re.match(r"^[A-Za-z]:($|/)", path):
            path = "/" + path
        if re.fullmatch(r"/[A-Za-z]:", path):
            path += "/"
    return path


async def same_directory(client, path: str, windows: bool) -> bool:
    resolved = normalize_sftp_path(await client.realpath(path), windows)
    same = resolved.casefold() == path.casefold() if windows else resolved == path
    return same and (await client.lstat(path)).type == asyncssh.FILEXFER_TYPE_DIRECTORY
