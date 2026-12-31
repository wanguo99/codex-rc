"""FE6.3. Real HTTPS, SSH and SFTP, synthetic identities, threads and App Server."""

import asyncio
import base64
from io import BytesIO
from uuid import uuid4

from PIL import Image
from runtime_pair_targets import Target
from rust_fixture import ACTIVE, SAVED
from single_target import run_single

DRIFT = b"synthetic directory change"
CANCEL = b"C" * 262144
RETRY = b"retry from zero"
PROJECT = {
    "原件 one.bin": bytes(range(256)) * 1024,
    "batch.bin": b"first",
    "large.txt": b"A" * 1048576,
    "second.txt": b"B" * 1048576,
}


class AttachmentTarget(Target):
    def __init__(self, home):
        super().__init__(home, "alpha")
        self.running = False
        self.staged = {}
        self.directory = self.file_root / "workspace"
        self.other = str(uuid4())
        self.root_thread = str(uuid4())
        self.saved.update({self.other, self.root_thread})
        self.loaded.update({self.other, self.root_thread})
        (self.directory / "protected.bin").write_bytes(b"protected")

    def meta(self, thread):
        row = {**super().meta(thread), "model": "paired-model"}
        if thread == self.other:
            row.update(name="alpha readonly", canAcceptDirectInput=False)
        elif thread == self.root_thread:
            row.update(name="alpha root", cwd="/", canAcceptDirectInput=False)
        return row

    async def rpc(self, ws, method, params):
        if method == "thread/list" and params.get("includedThreadIds") == [ACTIVE]:
            # At the final directory check the SFTP temp file has closed.
            # Keep the result pending while the browser cancels the XHR.
            for part in self.directory.glob(".codex-rc-upload-*.part"):
                if part not in self.staged:
                    data = self.staged[part] = part.read_bytes()
                    if data == DRIFT:
                        # Only the final check observes the synthetic cwd change.
                        result = await super().rpc(ws, method, params)
                        result["data"][0]["cwd"] = "/workspace/example"
                        return result
                    if data == CANCEL:
                        await self.wait_for_cancel()
        if method == "model/list":
            return {
                "data": [
                    {"model": "paired-model", "id": "paired-model", "inputModalities": ["text", "image"]}
                ]
            }
        return await super().rpc(ws, method, params)

    async def wait_for_cancel(self):
        await asyncio.sleep(3)

    def verify(self, mode, *, require_upload=False):
        # Handler exceptions may have been converted to service responses.
        # Check everything again here, after the complete browser flow.
        assert self.auth and set(self.paths) == {self.expected_path}
        assert not self.unexpected and not self.responses
        assert self.loaded == {ACTIVE, self.other, self.root_thread}
        assert self.saved == {ACTIVE, SAVED, self.other, self.root_thread}
        assert not self.calls("thread/start")
        assert all(p["threadId"] in self.loaded for p in self.calls("thread/resume"))
        assert {p.name for p in self.file_root.iterdir()} == {"workspace"}
        assert not any((self.directory / "example").iterdir())
        protected = self.directory / "protected.bin"
        assert protected.read_bytes() == b"protected" and not protected.is_symlink()
        methods = [x["method"] for x in self.frames if x.get("method", "").startswith("turn/")]
        names = {p.name for p in self.directory.iterdir()} - {"protected.bin", "example"}
        if mode == "rust" and not require_upload:
            assert not methods and not names and not self.staged
            return
        assert names == {*PROJECT, "cancel.bin"}
        for name, payload in PROJECT.items():
            path = self.directory / name
            assert not path.is_symlink() and path.read_bytes() == payload
        # Abort after 100% can race the final rename. A subsequent explicit
        # same-name attempt either gets 409 or starts over. No partial bytes.
        observed = (self.directory / "cancel.bin").read_bytes()
        assert observed in (CANCEL, RETRY)
        order = [*PROJECT.values(), DRIFT, CANCEL]
        if observed == RETRY:
            order.append(RETRY)
        assert list(self.staged.values()) == order
        assert methods == ["turn/start"]
        assert len(self.calls("model/list")) == 1
        (message,) = self.calls("turn/start")
        assert message["threadId"] == ACTIVE and message["clientUserMessageId"]
        text, first, second, image = message["input"]
        assert text == {"type": "text", "text": "仅合成附件"}
        assert first == {"type": "text", "text": "文件附件 资料.txt\n\t正文\n原样  "}
        assert second == {"type": "text", "text": "文件附件 extra.md\nsecond"}
        assert image["type"] == "image" and image["url"].startswith("data:image/jpeg;base64,")
        with Image.open(BytesIO(base64.b64decode(image["url"].split(",")[1], validate=True))) as decoded:
            assert decoded.format == "JPEG" and decoded.size == (1, 1)
            decoded.load()


if __name__ == "__main__":
    run_single(AttachmentTarget, "attachment_pair.mjs", __doc__)
