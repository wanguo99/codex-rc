"""F24-013..015. Run BINARY --dist frontend/dist [--case NAME] on disposable HTTPS services.

The fixtures supply discovery results, never an archive or a worker. Only the
Python wake_updater is mocked. Both POST handlers and their mailbox locks are real.
"""

import argparse
import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import AsyncExitStack, asynccontextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import tempfile
from time import time
from traceback import extract_tb
from unittest.mock import patch
from uuid import uuid4

from rust_build_source import digest
from rust_soak_container import ROOT, isolated, mount, node_modules, scratch_parent, worker
from rust_soak_evidence import tree_digest

# Each entry is the ordered set of offers independently observed over H006.
CASES = {
    "visibility": (
        "empty",
        "current",
        "unsigned",
        "local-unsigned",
        "error",
        "foreign",
        "withdrawn",
        "github",
        "local",
    ),
    "portable": ("portable",),
    "github": ("github", "github2", "unsigned", "github2"),
    "local": ("local", "local2", "withdrawn", "local2"),
    "github-race": ("local", "github"),
    "local-race": ("github", "local"),
}
RELEASE = "12.34.56-rc.10"
REPLACEMENT = "12.34.56-rc.11"
COMMIT = "1234abcd" + "a" * 32
NEXT_COMMIT = COMMIT[:-1] + "b"
CURRENT = "f" * 40
PUBLISHER = "fixture"
ENDPOINT = "/api/v2/admin/updates"


def binding(root):
    """Create a synthetic publisher with an empty private inbox and only a public key."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    inbox = root / "inbox"
    inbox.mkdir(mode=0o700)
    directory = root / "config/binary-publishers"
    directory.mkdir(mode=0o700, parents=True)
    key = Ed25519PrivateKey.generate().public_key()
    pem = key.public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    (directory / "fixture.pem").write_bytes(pem)
    (directory / "fixture.source").write_text(str(inbox))
    # Same public tuple as Local::stamp. No private signing key is persisted.
    raw = key.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    data = json.dumps([PUBLISHER, str(inbox), list(raw)], separators=(",", ":"))
    return sha256(data.encode()).hexdigest()


@asynccontextmanager
async def portable_python(root, dist, port):
    """Exercise the stock portable provider with a preloaded, offline notice."""
    import uvicorn
    from codex_rc.__main__ import ServiceServer, server_options, tcp_listeners
    from codex_rc.instance import instance_locks
    from codex_rc.passwords import hash_password
    from codex_rc.server.config import ServerConfig, initialize_private_directory
    from codex_rc.server.release_notices import ReleaseNotices
    from codex_rc.server.vault import CredentialVault, initialize_vault_key
    from codex_rc.server.web import create_app
    from fixture_tls import certificate
    from rust_diff import check
    from test_rust_update_access import write_private_json

    state = root / "reference"
    key = initialize_private_directory(state)
    cert, tls = certificate(state)
    db = state / "central.sqlite3"
    cfg = ServerConfig(
        db,
        key,
        frozenset({f"https://127.0.0.1:{port}"}),
        cert,
        tls,
        dist,
        port=port,
        ssh_direct_only=True,
        ssh_user_known_hosts=state / "known_hosts",
    )
    write_private_json(
        state / "updates/notice-settings.json",
        dict(period="off", strategy="notify", channel="preview", revision=str(uuid4())),
    )
    notices = ReleaseNotices(state / "updates", "preview", CURRENT)
    check(notices.settings["period"] == "off", "Offline portable preferences")
    notices.latest, notices.checked = RELEASE, time()
    options = server_options(cfg)
    initial = secrets.token_urlsafe(24)
    with instance_locks(db), tcp_listeners(("127.0.0.1",), port, options["backlog"]) as listeners:
        app = create_app(cfg, notices=notices)
        app.state.repository.bootstrap_admin("admin", hash_password(initial), must_change_password=True)
        registry = app.state.services.registry
        CredentialVault(registry, initialize_vault_key(registry, state))
        server = ServiceServer(uvicorn.Config(app, **options))
        running = asyncio.create_task(server.serve(sockets=listeners))
        try:
            async with asyncio.timeout(15):
                while not server.started:
                    if running.done():
                        raise RuntimeError("Portable reference startup failed")
                    await asyncio.sleep(0.02)
            yield initial, cert, db
        finally:
            server.should_exit = True
            await running


def snapshot(path):
    from rust_diff import check

    if not path.exists() and not path.is_symlink():
        return None
    info = path.lstat()
    check(
        path.is_file()
        and not path.is_symlink()
        and info.st_mode & 0o777 == 0o600
        and info.st_uid == os.geteuid()
        and info.st_nlink == 1,
        "Private mailbox",
    )
    return info.st_ino, info.st_mtime_ns, path.read_bytes()


class Offers:
    def __init__(self, case, root, state, rust, accounts, wake, version):
        self.case, self.state, self.rust, self.accounts = case, state, rust, accounts
        self.wake, self.version = wake, version
        self.steps = list(CASES[case])
        self.publisher = binding(root)
        self.enrollment = str(uuid4())
        self.cache = state / ("update-cache.json" if rust else "updates/cache.json")
        self.job = state / ("update-job.json" if rust else "updates/job.json")
        self.history = []
        self.operation_ids = set()
        self.replayed = 0
        self.queued = None
        self.observed = None

    def verify_files(self):
        from rust_diff import check

        check(snapshot(self.job) == self.queued, "Unexpected task or rewritten receipt")
        if self.observed is not None:
            check(snapshot(self.cache) == self.observed, "Discovery cache changed")
        if self.wake is not None:
            check(self.wake.call_count == int(self.queued is not None), "Unexpected wake count")

    async def read(self):
        from rust_diff import check
        from rust_fixture import success
        from test_rust_update_access import UPDATES

        views = []
        for client, _, _ in self.accounts:
            reply = await client.get(UPDATES)
            check(reply.status_code == 200 and "x-rc-stub" not in reply.headers, "Real H006")
            view = success(reply)
            check(
                not (
                    view.keys() & {"admins", "publisherBinding", "localPublisher", "manifestHash", "identity"}
                ),
                "Private source metadata exposed",
            )
            views.append(view)
        check(all(view == views[0] for view in views), "Administrators saw different offers")
        return views[0]

    async def select(self):
        from rust_diff import check
        from test_rust_update_access import policy, write_private_json
        from test_rust_update_jobs import post, request

        self.verify_files()
        check(self.steps and not self.queued, "Unexpected discovery transition")
        key = self.steps.pop(0)
        portable = key == "portable"
        local = key in {"local", "local2", "local-unsigned", "withdrawn"}
        checked = key not in {"empty", "foreign", "withdrawn"} and not (portable and self.rust)
        visible = checked and key != "current"
        matched = key not in {"unsigned", "local-unsigned", "current"}
        available = not portable and key != "withdrawn"
        settings = dict(
            managed=not portable,
            policyVersion=2,
            timerEnabled=False,
            channel="preview",
            enrollment=self.enrollment,
        )
        if portable:
            settings.update(portable=True, period="off")
        elif available:
            settings.update(localPublisher=PUBLISHER, publisherBinding=self.publisher)
        if not portable or self.rust:
            policy(self.state, self.rust, [owner for _, owner, _ in self.accounts], **settings)
        version = self.version if local else REPLACEMENT if key in {"github2", "unsigned"} else RELEASE
        commit = NEXT_COMMIT if key in {"local2", "withdrawn"} else COMMIT
        candidate = dict(
            channel="stable" if key == "foreign" else "preview",
            checkedAt=time(),
            latest=version,
            source="local" if local else "github",
            currentCommit=CURRENT,
            installable=matched,
            manifestHash=secrets.token_hex(32),
        )
        if local:
            candidate.update(localCommit=commit, localPublisher=PUBLISHER, publisherBinding=self.publisher)
        if key == "error":
            candidate.update(error="合成候选核对失败")
        if key == "empty":
            candidate = {}
        if key == "current":
            candidate["latest"] = None
        # Rust portable notices are memory-only. A leftover managed cache must
        # never authorize an install or become a public discovery result.
        write_private_json(self.cache, candidate)
        self.observed = snapshot(self.cache)
        view = await self.read()
        expected = dict(
            managed=not portable,
            configurable=True,
            localAvailable=available,
            channel="preview",
            latest=version if visible else None,
            source="local" if local and visible else "github",
            localCommit=commit if local and visible else None,
            installable=visible and not portable and matched,
            state="idle",
            operationId=None,
            installPhase=None,
            error=candidate.get("error"),
        )
        check(expected.items() <= view.items() and bool(view["checkedAt"]) == checked, ("H006", key))
        if checked:
            check(view["currentCommit"] == CURRENT, "Current commit")
        client = self.accounts[0][0]
        if portable:
            await post(client, request("install", target=RELEASE), 403)
        elif key != "error":
            wrong = [version, commit[:8]] if local else ["12.34.56", COMMIT]
            if not view["installable"]:
                wrong.append(commit if local else version)
            for target in wrong:
                await post(client, request("install", target=target), 409)
        check(await self.read() == view, "Rejected request changed H006")
        self.verify_files()
        self.offer = candidate
        return view

    async def receipts(self, replies):
        import httpx
        import rust_contract
        from codex_rc.server.updates import UpdateRequest
        from rust_diff import check
        from test_rust_update_jobs import post, request

        race = self.case.endswith("-race")
        concurrent = race and bool(self.history)
        check(not self.queued and len(replies) == (2 if concurrent else 1), "One click per browser")
        codes = sorted(reply["status"] for reply in replies)
        expected = [202, 409] if concurrent else [409] if race or self.steps else [202]
        check(codes == expected, ("H007 results", codes, expected))
        self.history.append(codes)
        status = await self.read()
        for index, reply in enumerate(replies):
            body = reply["request"]
            UpdateRequest.model_validate_json(json.dumps(body), strict=True)
            operation = body["operationId"]
            check(operation not in self.operation_ids, "Duplicate operation generated by browser")
            self.operation_ids.add(operation)
            check(
                body["action"] == "install" and set(body) == {"action", "operationId", "target"},
                "Unexpected install fields",
            )
            if reply["status"] == 409:
                continue
            client, owner, workspace = self.accounts[index]
            response = httpx.Response(
                202, request=httpx.Request("POST", client.base_url.join(ENDPOINT)), content=reply["text"]
            )
            rust_contract.validate(response)
            check(
                response.json() == status
                and status["operationId"] == operation
                and status["state"] == status["installPhase"] == "queued",
                "H006/H007 disagree",
            )
            target = status["localCommit"] if status["source"] == "local" else status["latest"]
            check(body["target"] == target, "Queued wrong target")
            self.queued = snapshot(self.job)
            check(self.queued is not None, "Missing installation request")
            row = json.loads(self.queued[2])
            check(
                row["action"] == "install"
                and row["id"] == operation
                and row["target"] == target
                and row["state"] == "queued",
                "Private task binding",
            )
            actor = row["identity"]
            check(
                actor["user_id"] == owner
                and actor["workspace_id"] == workspace
                and sha256(actor["device_id"].encode()).hexdigest() == reply["device"],
                "Wrong actor or device",
            )
            if self.rust:
                check(
                    row["source"] == status["source"]
                    and row["channel"] == status["channel"]
                    and row["enrollment"] == self.enrollment
                    and row["offer"]
                    == {
                        key: self.offer.get(key)
                        for key in (
                            "manifestHash",
                            "currentCommit",
                            "publisherBinding",
                            "latest",
                            "localCommit",
                        )
                    },
                    "Rust offer snapshot",
                )
            check(await post(client, body, 202) == status, "Idempotent receipt changed")
            self.replayed += 1
            await post(client, body | {"target": CURRENT}, 409)
            await post(client, request("install", target=target), 409)
            if race:
                await post(self.accounts[1 - index][0], body, 409)
                self.verify_files()
                status = await self.republish(client, body)
        check(status == await self.read(), "Replay replaced task")
        self.verify_files()
        return status

    async def republish(self, client, body):
        """A later discovery must not retarget or rewrite an active browser receipt."""
        from rust_diff import check
        from test_rust_update_access import write_private_json
        from test_rust_update_jobs import post, request

        field, replacement = (
            ("localCommit", NEXT_COMMIT) if self.offer["source"] == "local" else ("latest", REPLACEMENT)
        )
        check(body["target"] != replacement, "Replacement target unchanged")
        write_private_json(
            self.cache, self.offer | {field: replacement, "manifestHash": secrets.token_hex(32)}
        )
        self.observed = snapshot(self.cache)
        current = await self.read()
        check(
            current[field] == replacement
            and current["operationId"] == body["operationId"]
            and current["installPhase"] == "queued",
            "Changed active operation",
        )
        replies = await asyncio.gather(post(client, body, 202), post(client, body, 202))
        check(replies == [current, current], "Concurrent replay")
        self.replayed += len(replies)
        await post(client, body | {"target": replacement}, 409)
        await post(client, request("install", target=replacement), 409)
        return current


async def browser(node, options, offers):
    from rust_diff import check

    proc = await asyncio.create_subprocess_exec(
        node,
        Path(__file__).with_name("rust_update_binding.mjs"),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
    )

    async def send(value):
        proc.stdin.write(json.dumps(value).encode() + b"\n")
        await proc.stdin.drain()

    try:
        async with asyncio.timeout(95):
            await send(options)
            result = None
            while line := await proc.stdout.readline():
                event = json.loads(line)
                if event == {"step": "next"}:
                    await send(await offers.select())
                elif "replies" in event:
                    await send(await offers.receipts(event["replies"]))
                else:
                    result = event["summary"]
                    break
            check(await proc.wait() == 0 and result is not None, "Chromium case")
            return result
    finally:
        proc.stdin.close()
        if proc.returncode is None:
            try:
                await asyncio.wait_for(proc.wait(), 4)
            except TimeoutError:
                proc.kill()
                await proc.wait()


async def exercise(root, binary, dist, node, case):
    import rust_contract
    from codex_rc.server import updates
    from rust_cli import free_port, start
    from rust_diff import check
    from rust_fixture import login, success
    from test_rust_accounts import USERS, rotate
    from test_rust_installed import profile
    from test_rust_roles import create
    from test_rust_windows_fixture import service

    port = free_port()
    check(port > 1023 and port not in (7002, 8001), "Expected ephemeral port")
    url = f"https://127.0.0.1:{port}"
    async with AsyncExitStack() as stack:
        wake = None
        if binary:
            state = root / "state/central"
            state.parent.mkdir(mode=0o700)
            cfg = profile(root / "service.toml", port, state)
            initial = stack.enter_context(start(binary, cfg))
        else:
            wake = stack.enter_context(patch.object(updates, "wake_updater", return_value=None))
            (root / "windows").touch(mode=0o600)
            check(dist.samefile("/dist"), "Reference dist")
            ref = portable_python(root, dist, port) if case == "portable" else service(root, port, False)
            initial, cert, _ = await stack.enter_async_context(ref)
            state = cert.parent
        check((state / "central.sqlite3").resolve(strict=True).is_relative_to(root), "Private database")
        admin = await stack.enter_async_context(login(url, state, initial))
        password = secrets.token_urlsafe(24)
        first = await rotate(admin, initial, password)
        logins = [["admin", password]]
        accounts = [(admin, first["user"]["id"], first["workspace"]["id"])]
        if case.endswith("-race"):
            owner, second = await create(admin, url, state, "peer")
            success(await admin.patch(f"{USERS}/{owner}/role", json={"platformRole": "admin"}))
            peer = await stack.enter_async_context(login(url, state, second, "peer"))
            identity = success(await peer.get("auth/session"))
            check(
                identity["user"]["platformRole"] == "admin" and owner != first["user"]["id"], "Second admin"
            )
            accounts.append((peer, owner, identity["workspace"]["id"]))
            logins.append(["peer", second])
        version = json.loads((dist.parent / "package.json").read_bytes())["version"]
        offers = Offers(case, root, state, bool(binary), accounts, wake, version)
        options = dict(
            url=url,
            logins=logins,
            name=case,
            version=version,
            offers=len(CASES[case]),
            label="Rust" if binary else "Python",
            first=await offers.select(),
        )
        result = await browser(node, options, offers)
        offers.verify_files()
        if case in {"visibility", "portable"}:
            expected = []
        elif case.endswith("-race"):
            expected = [[409], [202, 409]]
        else:
            expected = [[409], [409], [202]]
        check(
            not offers.steps and offers.history == expected and bool(offers.queued) == bool(expected),
            "Incomplete candidate transitions",
        )
        check(
            ("GET", ENDPOINT) in rust_contract.checked
            and not rust_contract.issues
            and not rust_contract.placeholders,
            "H006 contract",
        )
        if expected:
            check(("POST", ENDPOINT) in rust_contract.checked, "H007 contract")
        result.update(receipts=offers.history, jobs=int(bool(offers.queued)), apiReplays=offers.replayed)
        if wake is not None:
            result["mockWakes"] = wake.call_count
        return result


def run_cases(args):
    import rust_contract
    from rust_diff import CheckFailed, check, private_environment

    check(
        {name for _, name in socket.if_nameindex()} == {"lo"} and args.candidate_only != args.python_only,
        "Expected a single offline worker",
    )
    node = shutil.which("node")
    check(node and not os.access("/usr/bin/systemctl", os.X_OK), "Isolated tools")
    dist = args.dist.resolve(strict=True)
    binary = args.binary.resolve(strict=True) if args.candidate_only else None
    label = "Rust" if binary else "Python"

    def fingerprint():
        web = tree_digest(dist, [path for path in dist.rglob("*") if not path.is_dir() or path.is_symlink()])
        return f"dist.sha256={web}" + (f" binary.sha256={digest(binary)}" if binary else "")

    hashes = fingerprint()
    print(label, hashes, flush=True)
    failed = False
    for case in args.case or CASES:
        rust_contract.checked.clear()
        rust_contract.issues.clear()
        rust_contract.placeholders.clear()
        try:
            with tempfile.TemporaryDirectory(dir=scratch_parent()) as tmp, private_environment(Path(tmp)):
                scratch = os.environ["TMPDIR"]
                os.environ.update(TMP=scratch, TEMP=scratch, SQLITE_TMPDIR=scratch)
                result = asyncio.run(exercise(Path(tmp), binary, dist, node, case))
            print("PASS", label, case, json.dumps(result, separators=(",", ":")), flush=True)
        except Exception as exc:
            failed = True
            frame = extract_tb(exc.__traceback__)[-1]
            reason = str(exc) if isinstance(exc, CheckFailed) else type(exc).__name__
            print("FAIL", label, case, reason, Path(frame.filename).name, frame.lineno, flush=True)
    check(fingerprint() == hashes, "Mounted inputs changed")
    return failed


def launch(args, mode):
    with isolated(args) as (root, cmd, inputs, image):
        disabled = root / "disabled"
        disabled.touch(mode=0o400)
        result = worker(
            cmd,
            [
                "--network",
                "none",
                *inputs,
                *mount(disabled, "/usr/bin/systemctl"),
                *mount(args.dist, "/dist"),
                *mount(ROOT / "frontend/package.json", "/src/frontend/package.json"),
                *mount(ROOT / ".local/verify/browser", "/browser"),
                *mount(node_modules(), "/src/frontend/node_modules"),
                "-e",
                "PLAYWRIGHT_BROWSERS_PATH=/browser",
                image,
                "python",
                "-B",
                "scripts/test_rust_update_binding.py",
                "/candidate",
                "--dist",
                "frontend/dist",
                mode,
                *(flag for name in args.case or [] for flag in ("--case", name)),
            ],
            timeout=125 * len(args.case or CASES) + 45,
        )
        print(result.stdout.decode(), end="", flush=True)
        return result.returncode != 0


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", required=True, type=Path)
    parser.add_argument("--case", choices=CASES, action="append")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--candidate-only", action="store_true")
    group.add_argument("--python-only", action="store_true")
    args = parser.parse_args()
    if Path("/.dockerenv").exists():
        return run_cases(args)
    modes = [] if args.candidate_only else ["--python-only"]
    if not args.python_only:
        modes.append("--candidate-only")
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda mode: launch(args, mode), modes))
    return any(results)


if __name__ == "__main__":
    raise SystemExit(main())
