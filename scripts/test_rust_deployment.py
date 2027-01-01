"""P0-03A. Compare public v2 discovery, original Web startup and the live message budget."""

import argparse
import asyncio
from pathlib import Path
import secrets
import ssl
import tempfile
from uuid import uuid4

import httpx

from rust_cli import free_port
from rust_contract import async_response, finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, PIN_SETTING, SAVED, Fixture, login, success
from test_rust_accounts import rotate

LIMITS = dict(
    messageChars=12,
    imageCount=2,
    imageSourceBytes=250000,
    fileCount=3,
    textFileBytes=4096,
    projectFileBytes=65536,
)


async def browser(url):
    proc = await asyncio.create_subprocess_exec(
        "node",
        str(Path(__file__).with_name("rust_deployment_browser.mjs")),
        url,
    )
    try:
        check(await asyncio.wait_for(proc.wait(), timeout=75) == 0, "deployment discovery")
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()


async def check_message(actor, host):
    target = success(await actor.post(ENROLL, json=host.enrollment(remember=False)))
    base = f"targets/{target['targetId']}/threads/{SAVED}"
    epoch = target["connectionEpoch"]
    request = {"connectionEpoch": epoch, "operationId": str(uuid4())}
    check(success(await actor.post(base + "/resume", json=request))["state"] == "confirmed", "resume")
    message = "文📋" * 6
    body = dict(connectionEpoch=epoch, operationId=str(uuid4()), expectedTurnId=None)
    for text, code in (("x" * 64001, "INVALID_REQUEST"), (message + "x", "HTTP_422")):
        res = await actor.post(base + "/messages", json=body | {"text": text})
        check(
            res.status_code == 422 and res.json()["code"] == code,
            ("text limit", res.status_code, res.json().get("code")),
        )
    check(not host.calls("turn/start"), "over-budget dispatch")
    accepted = success(await actor.post(base + "/messages", json=body | {"text": " " + message + " "}))
    check(accepted["state"] == "confirmed", "accepted at advertised limit")
    calls = host.calls("turn/start")
    check(len(calls) == 1 and calls[0]["input"][0]["text"] == message, "trimmed Unicode payload")


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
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
                "max_message_chars=12\nmax_image_count=2\nmax_image_source_bytes=250000\n"
                "max_file_count=3\nmax_text_file_bytes=4096\nmax_project_file_bytes=65536\n"
            )
            profile.chmod(0o600)
            service = start_rust(root, port, binary)
        else:
            service = start_python(root, port, dist, message_limits=LIMITS)
        with service as (initial, cert, _):
            async with httpx.AsyncClient(
                verify=ssl.create_default_context(cafile=str(cert)),
                trust_env=False,
                event_hooks={"response": [async_response]},
            ) as anonymous:
                data = success(await anonymous.get(url + "/api/v2/deployment"))
                if binary:
                    check(data.pop("coreSessionsOnly") is True, "preview marker")
                check(
                    data == dict(apiVersion=2, sshTerminal=False, messageLimits=LIMITS), "deployment fields"
                )
                check(not anonymous.cookies, "anonymous marker cookie")
            await browser(url)
            async with login(url, cert.parent, initial) as actor:
                await rotate(actor, initial, secrets.token_urlsafe(24))
                await check_message(actor, host)
    print(
        "PASS", "Rust" if binary else "Python", "discovery, malformed markers and message budget", flush=True
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in (None, args.binary.resolve(strict=True)):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist))
    finish()
