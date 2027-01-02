"""W05-051/103/104/105. Real loopback API, synthetic SSH/App Server; no deployment.

PYTHONPATH=backend:scripts .venv/bin/python -B scripts/frontend_acceptance/enrollment_pair.py --gesture all
Pass --narrow for the phone view or --rust-binary PATH for a build embedding the same dist.
"""

import argparse
import asyncio
from contextlib import AsyncExitStack
import hashlib
import json
from pathlib import Path
import sys
import tempfile

from runtime_pair import verify_dist
from runtime_pair_targets import Target, server
from rust_fixture import login, success

HERE = Path(__file__).resolve().parent
GESTURES = {"ready": "W05-051", "button": "W05-103", "keyboard": "W05-104", "backdrop": "W05-105"}


async def browser(port, password, host, narrow, gesture):
    item = host.enrollment(remember=False)
    assert item["address"] == "127.0.0.1" and item["port"] == host.port
    # Only this stdin pipe carries synthetic passwords. No raw browser logs or request bodies.
    payload = {
        "port": port,
        "password": password,
        "narrow": narrow,
        "gesture": gesture,
        "case": GESTURES[gesture],
        "endpoint": {"address": item["address"], "port": host.port, "user": item["linuxUser"]},
        "secret": item["credential"]["password"],
    }
    process = await asyncio.create_subprocess_exec(
        "node",
        HERE / "enrollment_pair.mjs",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        output, _ = await asyncio.wait_for(process.communicate(json.dumps(payload).encode()), 100)
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    if not output:
        raise AssertionError("Enrollment browser report missing")
    report = json.loads(output)
    if process.returncode or not report.get("checks"):
        report.setdefault("failed", "browser")
    return report


async def read_target(reader, path):
    response = await reader.get(path)
    assert response.status_code == 200 and response.headers.get("x-rc-stub") != "true"
    return success(response)


async def run(home, binary, narrow, gesture):
    async with AsyncExitStack() as stack:
        host = await stack.enter_async_context(Target(home / "target", "paired").listen())
        pin = home / "known_hosts"
        pin.write_bytes((host.root / "known_hosts").read_bytes())
        pin.chmod(0o600)
        port, root, password = await stack.enter_async_context(server(home, pin, binary))
        origin = f"https://127.0.0.1:{port}"
        metadata = await verify_dist(origin, root / "tls.crt")
        if binary:
            with binary.open("rb") as stream:
                metadata["binarySha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
        # This authenticated device has its own cookies and never submits an enrollment.
        reader = await stack.enter_async_context(login(origin, root, password))
        assert (await read_target(reader, "targets"))["items"] == []
        report = await browser(port, password, host, narrow, gesture)
        rows = (await read_target(reader, "targets"))["items"]
        report.update(metadata, backend="rust" if binary else "python", targetCount=len(rows))
        if not report.get("failed"):
            ident = GESTURES[gesture]

            def check(suffix, condition, scope):
                if not condition:
                    report["failed"] = ident + suffix
                    return
                line = sys._getframe(1).f_lineno
                report["checks"].append(
                    {
                        "id": ident + suffix,
                        "scope": scope,
                        "check": f"scripts/frontend_acceptance/enrollment_pair.py:{line}",
                    }
                )

            check(".directory", len(rows) == 1, "第二台合成设备独立读取，登记前无目标，登记后仅一个目标。")
            if len(rows) == 1:
                row = rows[0]
                status = await read_target(reader, "targets/" + row["id"] + "/status")
                binding = status["binding"]
                check(
                    ".binding",
                    status["targetId"] == binding["targetId"] == row["id"]
                    and binding["address"] == "127.0.0.1"
                    and binding["port"] == host.port
                    and binding["linuxUser"] == host.login
                    and binding["hostFingerprint"] == host.key.get_fingerprint(),
                    "目标编号、回环端口、合成 SSH 用户和固定 Ed25519 指纹一致。",
                )
                check(
                    ".online",
                    status["state"] == "online" and bool(status.get("connectionEpoch")),
                    "独立状态查询显示服务端已完成连接，具有有效连接代次。",
                )
            check(
                ".ssh",
                (host.login, "password") in host.auth
                and bool(host.paths)
                and set(host.paths) == {host.expected_path},
                "合成 SSH 客户端经认证后仅访问夹具固定 Socket。",
            )
        print(json.dumps(report, ensure_ascii=False), flush=True)
        return not report.get("failed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-binary", type=Path)
    parser.add_argument("--gesture", choices=(*GESTURES, "all"), default="button")
    parser.add_argument("--narrow", action="store_true")
    args = parser.parse_args()
    if not __debug__ or not sys.platform.startswith("linux"):
        parser.error("Use Linux with assertions enabled")
    binary = args.rust_binary.resolve(strict=True) if args.rust_binary else None
    passed = True
    for gesture in GESTURES if args.gesture == "all" else [args.gesture]:
        try:
            with tempfile.TemporaryDirectory(prefix="fe3-enrollment-") as tmp:
                passed = asyncio.run(run(Path(tmp), binary, args.narrow, gesture)) and passed
        except Exception as exc:
            # Report the fixture stage, never traceback arguments, HTTP bodies, or paths.
            print(
                json.dumps({"case": GESTURES[gesture], "failed": "service", "error": type(exc).__name__}),
                flush=True,
            )
            passed = False
    if not passed:
        raise SystemExit(1)
