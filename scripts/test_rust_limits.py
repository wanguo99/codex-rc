"""P0-04A. Exercise message and project-upload budgets on disposable HTTPS services."""

import argparse
import asyncio
from base64 import b64encode
from pathlib import Path
import secrets
import tempfile
from uuid import UUID, uuid4

from codex_rc.message_limits import MessageLimits
from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, db_snapshot, private_environment, start_python, start_rust
from rust_fixture import ENROLL, PIN_SETTING, SAVED, Fixture, login, success
from test_rust_accounts import rotate

LIMITS = MessageLimits(
    message_chars=4,
    image_count=2,
    image_source_bytes=4,
    file_count=2,
    text_file_bytes=12,
    project_file_bytes=9,
)


def image(size):
    # Only exercise the encoded wire size. No raster decoder is invoked.
    return "data:image/png;base64," + b64encode(bytes(size)).decode()


def error(response, status, code, label, phase=None, action=None, detail=None):
    data = response.json()
    check(
        response.status_code == status and data.get("code") == code,
        (label, response.status_code, data.get("code")),
    )
    check(UUID(data["requestId"]).version == 4, (label, "request ID"))
    check(data.get("phase") == phase and data.get("nextAction") == action, (label, "phase"))
    if detail is not None:
        check(data.get("detail") == detail, (label, "detail"))
    check(
        (response.headers.get("x-rc-stub") == "true") == (code == "NOT_IMPLEMENTED"), (label, "placeholder")
    )


async def messages(client, base, epoch, rust):
    async def post(path=base, **fields):
        # A stale epoch lets a valid boundary request reach the journal
        # without granting it permission to submit a native write.
        body = dict(connectionEpoch=str(uuid4()), operationId=str(uuid4()), expectedTurnId=None, text="a")
        return await client.post(path + "/messages", json=body | fields)

    text = " 文🌏e\u0301\t"
    first = dict(name=" 名 ", content="🌍\t")
    second = dict(name="x", content="文")
    small = dict(name="x", content="a")
    equal = dict(text=text, images=[image(4)] * 2, files=[first, second])
    for label, fields in (
        ("all limits", equal),
        ("trimmed body", dict(text=text)),
        ("picture only", dict(text="  ", images=[image(4)])),
        ("file content preserved", dict(files=[first, second])),
        ("two separate pictures", dict(images=[image(4)] * 2)),
        ("versioned ordinary input", dict(followCurrent=True, inputVersion="0" * 64)),
    ):
        error(await post(**fields), 409, "STALE_SCOPE", label, "before_dispatch", "correct")

    for label, fields in (
        ("Unicode scalar", dict(text=text.strip() + "x")),
        ("image count", dict(images=[image(1)] * 3)),
        ("image bytes", dict(images=[image(1), image(5)])),
        ("file count", dict(files=[small] * 3)),
        ("filename bytes", dict(files=[first, dict(second, name="xy")])),
        ("content bytes", dict(files=[first, dict(second, content="文 ")])),
        ("encoded image length at ceiling", dict(images=["x," + "A" * 1_349_998])),
        ("total file size at ceiling", dict(files=[dict(name="x", content="a" * 1_048_575)])),
        ("ten images", dict(images=[image(1)] * 10)),
        ("ten files", dict(files=[small] * 10)),
        ("body at ceiling", dict(text="文" * 64_000)),
    ):
        error(
            await post(**fields),
            422,
            "HTTP_422",
            label,
            "unverified",
            "reconcile",
            "消息或附件超过当前服务限制。",
        )

    for label, fields in (
        ("body length", dict(text="文" * 64_001)),
        ("empty text with file", dict(text=" ", files=[small])),
        ("image count ceiling", dict(images=[image(1)] * 11)),
        ("encoded image length", dict(images=["x," + "A" * 1_349_999])),
        ("image type", dict(images=[False])),
        ("file count ceiling", dict(files=[small] * 11)),
        ("total file size", dict(files=[dict(name="xx", content="a" * 1_048_575)])),
        ("file type", dict(files=[{}])),
        ("filename separator", dict(files=[dict(small, name="a/b")])),
        ("filename length", dict(files=[dict(small, name="文" * 121)])),
        ("empty file", dict(files=[dict(small, content="\t\n")])),
        ("file control", dict(files=[dict(small, content="x\x7f")])),
        ("extra field", dict(files=[dict(small, extra=True)])),
        ("missing input version", dict(followCurrent=True)),
        ("invalid input version", dict(inputVersion="X" * 64)),
        ("turn ID length", dict(expectedTurnId="t" * 129)),
    ):
        error(
            await post(**fields),
            422,
            "INVALID_REQUEST",
            label,
            "before_dispatch",
            "correct",
            "请求格式不正确。",
        )
    unknown = f"targets/{uuid4()}/threads/{SAVED}"
    error(
        await post(unknown, text="abcde"), 422, "HTTP_422", "limit before lookup", "unverified", "reconcile"
    )
    error(
        await post(unknown, files=[{}]),
        422,
        "INVALID_REQUEST",
        "model before lookup",
        "before_dispatch",
        "correct",
    )
    for fields in (dict(files=[small]), dict(images=[image(4)])):
        response = await post(connectionEpoch=epoch, **fields)
        check("x-rc-stub" not in response.headers, "real attachment admission")
        check(success(response)["state"] == "rejected", "unattached session rejected")


async def uploads(client, base, epoch):
    stale = str(uuid4())

    async def upload(size, *, connection_epoch=stale, **extra):
        headers = {"Content-Type": "application/octet-stream", "X-RC-File-Name": "fixture.bin"}
        return await client.post(
            base + "/project-files",
            params={"connectionEpoch": connection_epoch},
            headers=headers | extra,
            content=bytes(size),
        )

    cap = LIMITS.project_file_bytes
    error(await upload(cap + 1), 413, "HTTP_413", "project bytes", detail="Request body is too large")
    wrong = {"X-RC-Device": str(uuid4())}
    error(await upload(cap + 1, **wrong), 413, "HTTP_413", "length before auth")
    error(await upload(cap, **wrong), 401, "HTTP_401", "auth at limit")
    error(await upload(cap), 422, "PROJECT_DIRECTORY_VERSION_REQUIRED", "version before epoch")

    # History grants no upload authority. A well-formed placeholder only clears the header check.
    view = success(await client.get(base + "/control"))
    check(
        view["epoch"] == epoch
        and not view["thread"]["attached"]
        and view.get("projectDirectoryVersion") is None,
        "unexpected historical upload authority",
    )
    version = {"X-RC-Project-Directory-Version": "0" * 64}
    error(await upload(cap, **version), 409, "STALE_SCOPE", "project boundary")
    error(
        await upload(cap, connection_epoch=epoch, **version),
        409,
        "PROJECT_DIRECTORY_CHANGED",
        "unattached project",
    )


async def run(root, binary, dist):
    port = free_port()
    host = Fixture(root)
    host.running = False
    host.pending = None
    host.loaded.clear()
    host.saved = {SAVED}
    async with host.listen():
        if binary:
            profile = root / "test.toml"
            profile.write_text(
                f"port={port}\nconfig_dir='state'\n{PIN_SETTING}='known_hosts'\nssh_direct_only=true\n"
                + "".join(f"max_{name}={value}\n" for name, value in LIMITS.model_dump().items())
            )
            profile.chmod(0o600)
            service = start_rust(root, port, binary)
        else:
            service = start_python(root, port, dist, message_limits=LIMITS.model_dump())
        with service as (initial, cert, path):
            async with login(f"https://127.0.0.1:{port}", cert.parent, initial) as actor:
                await rotate(actor, initial, secrets.token_urlsafe(24))
                deployment = success(await actor.get("deployment"))
                check(deployment["messageLimits"] == LIMITS.model_dump(by_alias=True), "advertised budgets")
                target = success(await actor.post(ENROLL, json=host.enrollment(remember=False)))
                base = f"targets/{target['targetId']}/threads/{SAVED}"
                await messages(actor, base, target["connectionEpoch"], binary is not None)
                await uploads(actor, base, target["connectionEpoch"])
                check(db_snapshot(path)["operations"] == 2, "only two admitted rejections")
                check(
                    not any(
                        host.calls(method)
                        for method in ("thread/resume", "thread/start", "turn/start", "turn/steer")
                    ),
                    "unexpected dispatch",
                )
                check(not (host.file_root / "workspace" / "fixture.bin").exists(), "unexpected upload")
    print("PASS", "Rust" if binary else "Python", "six budgets, model limits, no dispatch", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist))
    finish()
