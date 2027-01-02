"""Single private synthetic SSH host. Only fixed labels and counts leave this process."""

from contextlib import asynccontextmanager, redirect_stdout
from hashlib import sha256
from io import StringIO
import json

from delivery_pair import FIRST, Delivery
from task_fixture_pair import run_cases
from upload_receipt_pair import BODY

CASES = (
    "live-button",
    "live-enter",
    "denied-button",
    "denied-enter",
    "expired-control",
    "expired-upload",
    "scoped-control",
    "scoped-upload",
    "ready-control",
    "ready-upload",
    "settled-control",
    "settled-upload",
)
observed = {}


class Upload(Delivery):
    def __init__(self, home, case):
        super().__init__(home)
        self.sending = case.startswith("live-")
        self.stored = case.startswith(("live-", "denied-"))

    @asynccontextmanager
    async def listen(self):
        async with super().listen() as host:
            try:
                yield host
            finally:
                starts = self.calls("turn/start")
                if len(starts) == 1 and isinstance(starts[0].get("clientUserMessageId"), str):
                    observed["operation"] = sha256(starts[0]["clientUserMessageId"].encode()).hexdigest()
                observed.update(
                    starts=len(starts),
                    steers=len(self.calls("turn/steer")),
                    interrupts=len(self.calls("turn/interrupt")),
                    files=sum(p.is_file() for p in self.file_root.rglob("*")),
                )

    def verify(self, mode):
        self.verify_delivery([("turn/start", FIRST)] if self.sending else [], running=self.sending)
        workspace = self.file_root / "workspace"
        expected = {workspace, workspace / "example"}
        if self.stored:
            path = workspace / "single.bin"
            expected.add(path)
            assert path.is_file() and path.read_bytes() == BODY
        assert set(self.file_root.rglob("*")) == expected and all(not p.is_symlink() for p in expected)
        observed["verified"] = True


if __name__ == "__main__":
    stream = StringIO()
    try:
        with redirect_stdout(stream):
            run_cases(Upload, "upload_recheck_pair.mjs", __doc__, CASES)
    finally:
        if stream.getvalue():
            data = json.loads(stream.getvalue())
            sent = [item.pop("scope") for item in data["checks"] if item["id"] == "INT.upload.H096"]
            expected = observed.pop("operation", None)
            observed["sameOperation"] = len(sent) == observed.get("starts") and sent == (
                [expected] if expected else []
            )
            print(json.dumps(dict(data, upload=observed)), flush=True)
