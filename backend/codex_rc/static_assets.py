"""Negotiated compression and immutable caching for public, fingerprinted assets only."""

from __future__ import annotations

import hashlib
import mimetypes
import re
from pathlib import Path

from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.staticfiles import StaticFiles


FINGERPRINTED = re.compile(r"^[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*-[A-Za-z0-9_-]{8,}\.(?:js|css)$")


def asset_tree_digest(assets: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(assets.rglob("*"), key=lambda item: item.relative_to(assets).as_posix()):
        if path.is_file():
            with path.open("rb") as stream:
                content = hashlib.file_digest(stream, "sha256").digest()
            digest.update(path.relative_to(assets).as_posix().encode("utf-8") + b"\0" + content)
    return digest.hexdigest()


def accepted_encodings(value: str) -> list[str]:
    quality = {}
    for entry in value.lower().split(","):
        name, *params = entry.strip().split(";")
        q = 1.0
        for param in params:
            key, _, raw = param.strip().partition("=")
            if key == "q":
                try:
                    q = float(raw)
                except ValueError:
                    q = 0.0
        quality[name] = q if 0 < q <= 1 else 0.0
    return sorted(
        (name for name in ("br", "gzip") if quality.get(name, quality.get("*", 0)) > 0),
        key=lambda name: quality.get(name, quality.get("*", 0)),
        reverse=True,
    )


class PublicAssets(StaticFiles):
    async def get_response(self, path, scope):
        if not FINGERPRINTED.fullmatch(path):
            return await super().get_response(path, scope)
        response = None
        request = Request(scope)
        for encoding in accepted_encodings(request.headers.get("accept-encoding", "")):
            suffix = ".br" if encoding == "br" else ".gz"
            try:
                response = await super().get_response(path + suffix, scope)
            except HTTPException as exc:
                if exc.status_code != 404:
                    raise
                continue
            response.headers["Content-Encoding"] = encoding
            response.headers["Content-Type"] = mimetypes.guess_type(path)[0] or "application/octet-stream"
            break
        if response is None:
            response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        response.headers["Vary"] = "Accept-Encoding"
        return response
