"""F01-040…045. Stock Chromium composer against two isolated HTTPS deployments."""

import argparse
import asyncio
import json
import os
from pathlib import Path
import secrets
import tempfile
from uuid import uuid4

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, PIN_SETTING, SAVED, Fixture, login, success
from test_rust_accounts import rotate

LIMITS = dict(
    messageChars=12,
    imageCount=1,
    imageSourceBytes=510,
    fileCount=2,
    textFileBytes=20,
    projectFileBytes=4096,
)


class ComposerFixture(Fixture):
    def __init__(self, root):
        super().__init__(root)
        self.move_marker = root / "move-native-directory"
        self.moved_reviews = 0
        (self.file_root / "other").mkdir()

    async def rpc(self, ws, method, params):
        if method == "initialize" and "requiredHumanApproval" not in params["capabilities"]:
            return {"userAgent": "synthetic/history"}
        if method == "thread/items/list":
            return {"data": []}
        result = await super().rpc(ws, method, params)
        if (
            method == "thread/list"
            and params.get("includedThreadIds") == [SAVED]
            and self.move_marker.exists()
        ):
            for row in result["data"]:
                row["cwd"] = "/other"
                self.moved_reviews += 1
        return result


async def browser(dist, **params):
    proc = await asyncio.create_subprocess_exec(
        "node",
        str(Path(__file__).with_name("rust_input_browser.mjs")),
        stdin=asyncio.subprocess.PIPE,
        env=dict(os.environ, NODE_PATH=str(dist.parent / "node_modules")),
    )
    try:
        await asyncio.wait_for(proc.communicate(json.dumps(params).encode()), timeout=90)
        check(proc.returncode == 0, "Chromium input limits")
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()


async def run(root, binary, dist, *, last_control=False):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    host = ComposerFixture(root)
    host.running = False
    host.pending = None
    host.loaded.clear()
    host.saved = {SAVED}
    async with host.listen():
        if binary:
            profile = root / "test.toml"
            profile.write_text(
                f"port={port}\nconfig_dir='state'\n{PIN_SETTING}='known_hosts'\nssh_direct_only=true\n"
                "max_message_chars=12\nmax_image_count=1\nmax_image_source_bytes=510\n"
                "max_file_count=2\nmax_text_file_bytes=20\nmax_project_file_bytes=4096\n"
            )
            profile.chmod(0o600)
            service = start_rust(root, port, binary)
        else:
            service = start_python(root, port, dist, message_limits=LIMITS)
        with service as (initial, cert, _):
            async with login(url, cert.parent, initial) as actor:
                page = await actor.get(url + "/login")
                check(
                    page.status_code == 200 and page.content == (dist / "index.html").read_bytes(),
                    "embedded frontend does not match the selected dist",
                )
                password = secrets.token_urlsafe(24)
                await rotate(actor, initial, password)
                target = success(await actor.post(ENROLL, json=host.enrollment(remember=False)))
                base = f"targets/{target['targetId']}/threads/{SAVED}"
                epoch = target["connectionEpoch"]
                request = dict(connectionEpoch=epoch, operationId=str(uuid4()))
                check(
                    success(await actor.post(base + "/resume", json=request))["state"] == "confirmed",
                    "resume",
                )
                for delay_control in (True,) if last_control else (False, True):
                    before = host.moved_reviews
                    await browser(
                        dist,
                        url=url,
                        password=password,
                        base="/api/v2/" + base,
                        epoch=epoch,
                        limits=LIMITS,
                        moveMarker=str(host.move_marker),
                        delayControl=delay_control,
                        lastControl=last_control,
                    )
                    check(
                        host.moved_reviews > before and not host.move_marker.exists(), "missing native move"
                    )
                check(not list((host.file_root / "other").iterdir()), "delayed upload changed destination")
                check(not host.calls("turn/start") and not host.calls("turn/steer"), "unexpected dispatch")
                expected = {}
                if not last_control:
                    expected["工程.txt"] = b"a" * 4096
                    for name in ("转存.txt", "bad-size.txt", "bad-version.txt", "lost.txt"):
                        expected[name] = b"b" * 4096
                directory = host.file_root / "workspace"
                check(
                    {p.name: p.read_bytes() for p in directory.iterdir() if p.is_file()} == expected,
                    "SFTP content",
                )
                check(
                    {p.relative_to(host.file_root) for p in host.file_root.rglob("*") if p.is_file()}
                    == {Path("workspace") / name for name in expected},
                    "files outside displayed project",
                )
    print(
        "PASS",
        "Rust" if binary else "Python",
        "Chromium delayed final H086 after overflow confirmation"
        if last_control
        else "Chromium input limits, upload receipts, delayed H086 and H101",
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    parser.add_argument("--last-control", action="store_true", help="Only check the per-file H086 reread")
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(
                run(Path(tmp), binary, args.dist.resolve(strict=True), last_control=args.last_control)
            )
    finish()
