"""Signed, scope-bound catalog cursors shared by Codex RC read routes."""

import hashlib
import hmac
import json
from base64 import urlsafe_b64encode

from ..domain import Conflict


class ScopedCursor:
    def __init__(self, key, context):
        self.key = key
        self.context = context

    def sign(self, value):
        encoded = json.dumps(["catalog-v2", *self.context, value], separators=(",", ":")).encode()
        return urlsafe_b64encode(hmac.digest(self.key, encoded, hashlib.sha256)).decode().rstrip("=")

    def unpack(self, token):
        if token is None:
            return None
        signature, _, upstream = token.partition(".")
        if (
            not upstream
            or len(upstream) > 4096
            or not signature.isascii()
            or not hmac.compare_digest(signature, self.sign(upstream))
        ):
            raise Conflict("分页已失效，请重新打开当前环境。")
        return upstream

    def pack(self, value):
        if value is None:
            return None
        if not isinstance(value, str) or not 0 < len(value) <= 4096:
            raise Conflict("Codex 返回了无效的分页游标。")
        return self.sign(value) + "." + value
