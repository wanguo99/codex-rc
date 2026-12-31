"""Verify project uploads and a mixed message against a private synthetic SFTP and App Server."""

import argparse
import asyncio
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from attachment_pair import AttachmentTarget
from single_target import run


async def uploads(home, binary, narrow):
    evidence = home / "upload.digest"
    output = StringIO()
    consumed = []

    class UploadTarget(AttachmentTarget):
        async def wait_for_cancel(self):
            marker = home / "upload.staged"
            marker.touch(exist_ok=False)
            try:
                await super().wait_for_cancel()
            finally:
                marker.unlink()

        def verify(self, mode):
            super().verify(mode, require_upload=True)
            (message,) = self.calls("turn/start")
            consumed.append(sha256(message["clientUserMessageId"].encode()).hexdigest())

    try:
        with patch.dict(os.environ, {"RC_FE11_NATIVE": str(evidence)}), redirect_stdout(output):
            await run(home, binary, narrow, UploadTarget, "fe11_uploads_pair.mjs")
        report = json.loads(output.getvalue())

        def check(ident, valid, scope):
            assert valid, ident
            ref = f"scripts/frontend_acceptance/fe11_uploads_pair.py:{sys._getframe(1).f_lineno}"
            report["serviceChecks"] = [{"id": ident, "check": ref, "scope": scope}]

        check(
            "FE11.uploads.native",
            consumed == [evidence.read_text()],
            "私有 SFTP 实查原始字节、同名保护、改名前目录漂移和取消。原生端仅一次同号消息，正文、两份文件和解码图片均匹配",
        )
    except Exception:
        if output.getvalue():
            partial = json.loads(output.getvalue())
            partial.setdefault("failed", "native")
            print(json.dumps(partial, ensure_ascii=False))
        raise
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--narrow", action="store_true")
    parser.add_argument("--rust-binary", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with assertions enabled")
    executable = args.rust_binary.resolve(strict=True) if args.rust_binary else None
    with TemporaryDirectory(prefix="fe11-") as directory:
        asyncio.run(uploads(Path(directory), executable, args.narrow))
