"""H031, F04-009 and F05-032. Two disposable Linux containers, no published ports."""

import argparse
import asyncio
from contextlib import AsyncExitStack, asynccontextmanager, closing
import ipaddress
import json
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import subprocess
import sysconfig
import tempfile
import time
from uuid import uuid4

import rust_matrix_container

ROOT = Path(__file__).resolve().parents[1]
WORK = Path("/work")
ENROLL = "enroll-windows-ssh"
DIAGNOSTIC_CASES = {
    "nocli": ("无法运行 cmd.exe", []),
    "badcli": ("代理不可用", []),
    "overflow": ("代理不可用", []),
    "running": ("代理握手失败", ["daemon"]),
    "unknown": ("代理不可用", ["daemon"]),
    "malformed": ("代理不可用", ["daemon"]),
    "uncertain": ("默认后台状态查询失败", ["daemon", "probe"]),
    "missing": ("后台未就绪", ["daemon", "probe", "start"]),
}
PROBES = {
    "empty": (b"", 0),
    "leading": (b" missing\n", 0),
    "trailing": (b"missing \r\n", 0),
    "repeated": (b"missing\nmissing\n", 0),
    "short": (b"missing", 0),
    "failed": (b"missing\n", 1),
    "linefeed": (b"missing\n", 0),
    "crlf": (b"missing\r\n", 0),
}
PROBE_MODE = os.getenv("RC_FIXTURE_PROBE") == "1"
START_MODE = os.getenv("RC_FIXTURE_START") == "1"
PROJECT_MODE = os.getenv("RC_FIXTURE_PROJECT") == "1"
REOPEN = ["daemon", "probe", "start", "proxy"]
if PROBE_MODE:
    DIAGNOSTIC_CASES = {
        name: ("后台未就绪", ["daemon", "probe", "start"])
        if name in ("linefeed", "crlf")
        else ("默认后台状态查询失败", ["daemon", "probe"])
        for name in PROBES
    }
elif START_MODE:
    DIAGNOSTIC_CASES = {
        "nostatus": ("后台未就绪", REOPEN[:-1]),
        "notready": ("后台未就绪", REOPEN),
        "badinit": ("初始化失败", [*REOPEN, "initialize"]),
        "badpage": ("未接受会话目录", [*REOPEN, "initialize", "catalog"]),
        "recovered": (None, [*REOPEN, "initialize", "catalog"]),
    }


async def diagnostic_channel(host, process):
    login = process.get_extra_info("username")
    command = process.command or ""
    action = {
        "cmd.exe /d /c codex --version": "cli",
        "cmd.exe /d /c codex app-server daemon version": "daemon",
    }.get(command, host.identify(command))
    if process.term_type is not None:
        action = "unexpected"
    host.record(login, action)
    if action == "cli":
        result = {"badcli": b"codex-similar 1\n", "overflow": b"codex-cli " + b"x" * 4096}.get(
            login, b"  codex-cli 0.180.1\r\n"
        )
        process.stdout.write(result)
        process.exit(int(login == "nocli"))
    elif action == "daemon":
        process.stdout.write(
            {"malformed": b"{", "running": b'{"status":"running"}'}.get(login, b'{"status":"pending"}')
        )
        process.exit(int(START_MODE or login in ("uncertain", "missing") or login in PROBES))
    elif action == "probe":
        output, code = PROBES.get(
            login, (b"missing\r\n" if START_MODE or login == "missing" else b"missing?\n", 0)
        )
        process.stdout.write(output)
        process.exit(code)
    elif START_MODE and action == "start":
        if login == "nostatus":
            process.close()
            return
        host.running.add(login)
        process.exit(0)
    elif START_MODE and action == "proxy" and login in host.running:
        from rust_fixture import proxy_channel

        host.running.remove(login)
        if login == "notready":
            process.exit(1)
            return
        await proxy_channel(process, host.users[login].path)
    else:
        # Refuse the initial proxy. Never run an SSH command.
        process.exit(1)


def stage_probe(host, login, fixture):
    rpc = fixture.rpc

    async def checked(ws, method, params):
        if method == "initialize":
            host.record(login, "initialize")
            if login == "badinit":
                return []
        if method == "thread/list" and params.get("useStateDbOnly"):
            scoped = params.get("currentAccountOnly") and not params["archived"] and params["limit"] == 1
            host.record(login, "catalog" if scoped else "unexpected")
            if login == "badpage":
                return {"data": False}
        return await rpc(ws, method, params)

    fixture.rpc = checked


async def endpoint():
    """Reuse the fixed-command recognizer. No process or shell runs on the target."""
    from rust_fixture import ACTIVE, SAVED
    from rust_proxy_host import Endpoint

    os.umask(0o077)
    (WORK / "secret").write_text(secrets.token_urlsafe(32))
    (WORK / "actions").touch()
    host = Endpoint("windows")
    diagnose = os.getenv("RC_FIXTURE_DIAGNOSE") == "1"
    if diagnose:
        host.channel = lambda process: diagnostic_channel(host, process)
    host.running.add("alpha")
    async with AsyncExitStack() as stack:
        info = await host.serve(stack)
        active = host.users["alpha"]
        if diagnose:
            host.users.update(dict.fromkeys(DIAGNOSTIC_CASES, active))
        # Give each service a fresh thread with the same empty turn history.
        active.saved = {str(uuid4()), SAVED} if PROJECT_MODE else {ACTIVE, SAVED}
        if PROJECT_MODE:
            info["projectThreads"] = sorted(active.saved)
        active.loaded.clear()
        active.pending = None
        active.running = False
        rpc = active.rpc

        async def catalog(ws, method, params):
            if PROJECT_MODE and method == "initialize" and len(active.clients) == 1:
                # Both services start with saved history only. Don't carry the
                # previous service's explicit resume into the next initial scan.
                active.loaded.clear()
            # Python verifies pins against both active and archived catalogs.
            if method == "thread/list" and params.get("archived") is True:
                if not (params["currentAccountOnly"] and params["useStateDbOnly"]):
                    raise AssertionError("Expected scoped archive metadata")
                return {"data": []}
            result = await rpc(ws, method, params)
            if PROJECT_MODE and method == "thread/list":
                # The next native review sees a move only after actual SFTP publication.
                home = active.file_root / active.home.lstrip("/")
                for row in result["data"]:
                    if (home / (row["id"] + ".bin")).is_file():
                        row["cwd"] = active.cwd + r"\work"
            return result

        active.rpc = catalog
        if START_MODE:
            for login, key in (("badinit", "bravo"), ("badpage", "charlie"), ("recovered", "alpha")):
                host.users[login] = host.users[key]
                stage_probe(host, login, host.users[key])
        (WORK / "ready").write_text(json.dumps(info))
        while not (WORK / "done").exists():
            await asyncio.sleep(0.1)


@asynccontextmanager
async def service(root, port, rust, *, first_use=None, automatic=(), restart=False):
    """The stock start_python harness accepts only Linux loopback pins."""
    from rust_diff import start_rust

    if rust:
        config = root / "test.toml"
        trust = (
            "windows_ssh_known_hosts='windows'"
            if first_use is None
            else f"ssh_first_use_networks=['{first_use}']"
        )
        if first_use and automatic:
            trust += f"\nssh_auto_first_use_networks={json.dumps(automatic)}"
        elif automatic:
            trust = f"ssh_auto_first_use_networks={json.dumps(automatic)}"
        config.write_text(f"port={port}\nconfig_dir='state'\nssh_direct_only=true\n{trust}\n")
        config.chmod(0o600)
        with start_rust(root, port, Path("/bin/codex-rc")) as started, rust_matrix_container.service(True):
            yield started
        return

    import uvicorn
    from codex_rc.__main__ import ServiceServer, server_options, tcp_listeners
    from codex_rc.instance import instance_locks
    from codex_rc.passwords import hash_password
    from codex_rc.server.config import ServerConfig, initialize_private_directory
    from codex_rc.server.trusted_hosts import load_trusted_hosts
    from codex_rc.server.vault import CredentialVault, initialize_vault_key
    from codex_rc.server.web import create_app
    from fixture_tls import certificate

    # The unprivileged container UID need not have a passwd entry. AsyncSSH
    # resolves a local display name independently of the explicit target login.
    os.environ["USER"] = "fixture"
    state = root / "reference"
    state.mkdir(mode=0o700, exist_ok=restart)
    db = state / "central.sqlite3"
    cert, key = (state / "tls.crt", state / "tls.key") if restart else certificate(state)
    password = secrets.token_urlsafe(24)
    config = ServerConfig(
        db,
        initialize_private_directory(state),
        frozenset({f"https://127.0.0.1:{port}"}),
        cert,
        key,
        Path("/dist"),
        port=port,
        ssh_direct_only=True,
        ssh_user_known_hosts=state / "home" / ".ssh" / "known_hosts",
        windows_ssh_hosts=load_trusted_hosts(root / "windows") if not (first_use or automatic) else {},
        ssh_first_use_networks=(first_use,) if first_use else (),
        ssh_auto_first_use_networks=automatic,
    )
    options = server_options(config)
    with instance_locks(db), tcp_listeners(("127.0.0.1",), port, options["backlog"]) as listeners:
        app = create_app(config)
        if not restart:
            app.state.repository.bootstrap_admin("admin", hash_password(password), must_change_password=True)
        registry = app.state.services.registry
        CredentialVault(registry, initialize_vault_key(registry, state))
        server = ServiceServer(uvicorn.Config(app, **options))
        running = asyncio.create_task(server.serve(sockets=listeners))
        try:
            async with asyncio.timeout(10):
                while not server.started:
                    if running.done():
                        raise RuntimeError("Reference service did not start")
                    await asyncio.sleep(0.02)
            with rust_matrix_container.service(False):
                yield password, cert, db
        finally:
            server.should_exit = True
            await running


async def compare_upload(admin, target, thread):
    from rust_diff import check
    from rust_fixture import success

    scope = f"targets/{target['targetId']}/threads/{thread}"
    epoch = dict(connectionEpoch=target["connectionEpoch"])
    receipt = success(await admin.post(scope + "/resume", json=dict(epoch, operationId=str(uuid4()))))
    check(receipt["state"] == "confirmed", "Windows attachment")
    view = success(await admin.get(scope + "/control"))
    selected = view["projectDirectoryVersion"]
    check(view["thread"]["cwd"] == r"C:\Users\alpha" and len(selected) == 64, "Windows selection")

    async def send(name):
        return await admin.post(
            scope + "/project-files",
            params=epoch,
            headers={
                "Content-Type": "application/octet-stream",
                "X-RC-File-Name": name,
                "X-RC-Project-Directory-Version": selected,
            },
            content=b"first",
        )

    name = thread + ".bin"
    saved = await send(name)
    check(
        saved.status_code == 201
        and success(saved) == dict(name=name, size=5, projectDirectoryVersion=selected),
        "Windows upload receipt",
    )
    stale = await send("next.bin")
    check(stale.status_code == 409 and stale.json()["code"] == "PROJECT_DIRECTORY_CHANGED", "Windows move")


async def compare_owners(admin, member, db, address, port, rust):
    from rust_diff import check
    from rust_fixture import success

    secret = (WORK / "secret").read_text()
    server = dict(address=address, port=port)

    def form():
        credential = dict(operationId=str(uuid4()), method="password", password=secret, remember=True)
        return dict(server, windowsUser="AlPhA", label="Windows fixture", credential=credential)

    async def enroll(actor):
        reply = await actor.post(ENROLL, json=form())
        check(reply.status_code == 201 and "x-rc-stub" not in reply.headers, ("H031", reply.status_code))
        result = success(reply)
        binding = result["binding"]
        check(result["state"] == "online" and result["catalogEmpty"] is False, "online catalog")
        check(binding["sshPlatform"] == "windows" and binding["socketPath"] == "windows-default", "platform")
        check(binding["linuxUser"] == "alpha" and secret not in reply.text, "normalized account")
        return result

    probe = success(await admin.post("ssh-host-check", json=dict(server, linuxUser="alpha")))
    check(probe["sshPlatform"] == "windows", "platform pin")
    before = (WORK / "actions").read_text()
    for extra in (dict(socketPath="custom"), dict(command="unexpected"), dict(linuxUser="alpha")):
        rejected = await admin.post(ENROLL, json=form() | extra)
        check(rejected.status_code == 422, ("unexpected fields", rejected.status_code))
    for login in (r"DOMAIN\Alpha", "alpha@example", "Root"):
        rejected = await admin.post(ENROLL, json=dict(form(), windowsUser=login))
        check(
            rejected.status_code == 422
            and "Windows 本地账户名" in rejected.json()["detail"]
            and secret not in rejected.text,
            ("local account", rejected.status_code),
        )
    linux = form()
    linux.pop("windowsUser")
    wrong = await admin.post("enroll-ssh", json=dict(linux, linuxUser="alpha"))
    check(wrong.status_code == 403, ("Linux with Windows pin", wrong.status_code))
    check((WORK / "actions").read_text() == before, "invalid Windows enrollment reached SSH")

    first, second = await enroll(admin), await enroll(member)
    left, right = first["targetId"], second["targetId"]
    check(left != right and first["binding"]["id"] != second["binding"]["id"], "owner bindings")
    check(first["connectionEpoch"] != second["connectionEpoch"], "private epochs")
    duplicate = await member.post(ENROLL, json=form())
    check(duplicate.status_code == 409, ("duplicate", duplicate.status_code))
    before = (WORK / "actions").read_text()
    other_login = await member.post(ENROLL, json=dict(form(), windowsUser="Bravo"))
    check(
        other_login.status_code == 409
        and other_login.json()["code"] == "HTTP_409"
        and "已登记" in other_login.json()["detail"]
        and secret not in other_login.text,
        "one Windows endpoint cannot implicitly become a second account",
    )
    check((WORK / "actions").read_text() == before, "conflicting Windows login reached SSH")
    scopes = set()
    catalogs = []
    owners = [(admin, left, right), (member, right, left)]
    for index, (actor, own, other) in enumerate(owners):
        for suffix in ("status", "credentials"):
            check((await actor.get(f"targets/{other}/{suffix}")).status_code == 404, "foreign target")
        path = f"targets/{own}"
        credentials = await actor.get(path + "/credentials")
        check(success(credentials)["savedPassword"] and secret not in credentials.text, "private password")
        catalogs.append({row["id"] for row in success(await actor.get(path + "/threads"))["threads"]})
        prefs = success(await actor.get(path + "/preferences"))
        check(prefs["data"]["pins"] == [], "unexpected inherited preferences")
        scopes.add(prefs["scope"])
        update = dict(
            connectionEpoch=prefs["epoch"],
            revision=prefs["revision"],
            scope=prefs["scope"],
            data=dict(pins=[sorted(catalogs[index])[index]]),
        )
        success(await actor.patch(path + "/preferences", json=update))
    check(
        len(scopes) == 2 and len(catalogs[0]) == 2 and catalogs[0] == catalogs[1],
        "private scope/shared catalog",
    )
    for index, (actor, own, _) in enumerate(owners):
        readback = success(await actor.get(f"targets/{own}/preferences"))
        check(readback["data"]["pins"] == [sorted(catalogs[0])[index]], "independent preference readback")
    check(
        db.execute("""SELECT count(DISTINCT user_id), count(DISTINCT workspace_id),
                      count(DISTINCT binding_id), count(DISTINCT ciphertext) FROM target_passwords""").fetchone()
        == (2, 2, 2, 2),
        "owner-bound credentials",
    )
    if PROJECT_MODE:
        await compare_upload(admin, first, sorted(catalogs[0])[int(rust)])
    success(
        await admin.post(f"targets/{left}/disconnect", json=dict(connectionEpoch=first["connectionEpoch"]))
    )
    check(success(await member.get(f"targets/{right}/status"))["state"] == "online", "independent disconnect")
    check(not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign keys")
    print(
        "H031 201 x2, duplicate and second account 409, invalid fields/account 422, Linux with Windows pin",
        wrong.status_code,
        flush=True,
    )


async def compare_diagnostics(admin, member, db, address, port, expected):
    from rust_diff import check
    from rust_fixture import success

    secret = (WORK / "secret").read_text()
    for index, (login, (detail, extra)) in enumerate(DIAGNOSTIC_CASES.items()):
        client = admin if index < 4 else member
        body = dict(
            address=address,
            port=port,
            windowsUser=login,
            label="Windows fixture",
            credential=dict(operationId=str(uuid4()), method="password", password=secret, remember=True),
        )
        response = await client.post(ENROLL, json=body)
        expected.extend(f"windows {login} {action}" for action in ["auth", "proxy", "cli", *extra])
        check((WORK / "actions").read_text().splitlines() == expected, ("diagnostic order", login))
        if detail is None:
            target = success(response)
            check(
                response.status_code == 201
                and target["state"] == "online"
                and target["catalogEmpty"] is False,
                "reverified native proxy",
            )
            success(
                await client.post(
                    f"targets/{target['targetId']}/disconnect",
                    json={"connectionEpoch": target["connectionEpoch"]},
                )
            )
            continue
        check(
            response.status_code == 409 and response.json()["code"] == "HTTP_409",
            ("diagnostic refusal", login),
        )
        check(detail in response.json()["detail"] and secret not in response.text, ("safe diagnostic", login))
        for table in ("targets", "target_passwords", "approved_bindings"):
            check(not db.execute(f"SELECT 1 FROM {table}").fetchone(), "unexpected binding")


async def compare():
    from rust_cli import free_port
    from rust_contract import checked, finish
    from rust_diff import check, private_environment
    from rust_fixture import login, success
    from test_rust_accounts import USERS, rotate

    address = (WORK / "address").read_text()
    info = json.loads((WORK / "ready").read_text())
    expected = []
    diagnose = os.getenv("RC_FIXTURE_DIAGNOSE") == "1"
    for rust in (False, True):
        checked.clear()
        print("Rust" if rust else "Python", flush=True)
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            root = Path(tmp)
            pin = root / "windows"
            pin.write_text(f"[{address}]:{info['port']} {info['pin']}\n")
            pin.chmod(0o600)
            port = free_port()
            url = f"https://127.0.0.1:{port}"
            async with service(root, port, rust) as (initial, cert, path):
                async with login(url, cert.parent, initial) as admin:
                    await rotate(admin, initial, secrets.token_urlsafe(24))
                    password = secrets.token_urlsafe(24)
                    success(await admin.post(USERS, json=dict(username="worker", password=password)))
                    async with login(url, cert.parent, password, "worker") as member:
                        await rotate(member, password, secrets.token_urlsafe(24))
                        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
                            if diagnose:
                                await compare_diagnostics(admin, member, db, address, info["port"], expected)
                            else:
                                await compare_owners(admin, member, db, address, info["port"], rust)
                                expected.extend(["windows alpha auth", "windows alpha proxy"] * 2)
            check((WORK / "actions").read_text().splitlines() == expected, "unexpected SSH operation")
            if not diagnose:
                check(("POST", "/api/v2/enroll-windows-ssh") in checked, "missing enrollment contract")
            finish()
            if START_MODE:
                print("PASS single Windows startup, unknown result, proxy, initialization and catalog")
            elif PROBE_MODE:
                print("PASS only a successful single missing marker with LF or CRLF permits fixed startup")
            elif diagnose:
                print("PASS eight synthetic Windows diagnostic branches, exact commands and no publication")
            else:
                print("PASS two owner sessions, private credentials, two fixed proxies, no daemon action")


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True, timeout=30).strip()


def run(
    binary,
    dist,
    *,
    diagnose=False,
    probe=False,
    startup=False,
    project=False,
    first_use=False,
    macos=False,
    confirm=False,
    reload_pins=False,
):
    module_name = "test_rust_first_use" if first_use else "test_rust_windows_fixture"
    if macos:
        module_name = "test_rust_macos_fixture"
    if (
        not binary.is_file()
        or not (dist / "index.html").is_file()
        or sysconfig.get_python_version() != "3.13"
    ):
        raise ValueError("Expected a Linux Rust binary, stock dist and the repository Python 3.13 venv")
    deps = Path(sysconfig.get_paths()["purelib"])
    name = "rc-windows-fixture-" + secrets.token_hex(8)
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        work, scripts = base / "work", base / "scripts"
        work.mkdir(mode=0o700)
        scripts.mkdir(mode=0o700)
        for module in (
            "test_rust_windows_fixture",
            "test_rust_first_use",
            "test_rust_macos_fixture",
            "rust_proxy_host",
            "rust_fixture",
            "rust_diff",
            "rust_diff_python",
            "rust_cli",
            "rust_contract",
            "rust_matrix_container",
            "fixture_tls",
            "test_rust_accounts",
        ):
            shutil.copy(ROOT / "scripts" / f"{module}.py", scripts)
        shutil.copy(ROOT / "rust/src/probes/windows.ps1", work)

        def scratch(label):
            directory = base / f"scratch-{label}"
            directory.mkdir(mode=0o700)
            return ["--mount", f"type=bind,src={directory},dst=/r"]

        common = [
            "--pull=never",
            "--network",
            name,
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--user",
            f"{os.getuid()}:{os.getgid()}",
            "-e",
            "TMPDIR=/r",
            "--log-driver=none",
            "-v",
            f"{deps}:/deps:ro",
            "-v",
            f"{scripts}:/app/scripts:ro",
            "-e",
            "PYTHONPATH=/app/scripts:/app/backend:/deps",
            "-e",
            "HOME=/r",
            "-e",
            f"RC_FIXTURE_DIAGNOSE={int(diagnose or probe or startup)}",
            "-e",
            f"RC_FIXTURE_PROBE={int(probe)}",
            "-e",
            f"RC_FIXTURE_START={int(startup)}",
            "-e",
            f"RC_FIXTURE_PROJECT={int(project)}",
            "-e",
            f"RC_FIXTURE_CONFIRM={int(confirm)}",
            "-e",
            f"RC_FIXTURE_RELOAD={int(reload_pins)}",
        ]
        python = ["codex-rc-builder:local", "python", "-B", "-s", "-P", "-c"]
        docker("network", "create", "--internal", name)
        targets = []
        try:
            metadata = []
            for index in range(2 if confirm else 1):
                folder, mount = (base / "peer", WORK / "peer") if index else (work, WORK)
                if index:
                    folder.mkdir(mode=0o700)
                target = docker(
                    "run",
                    "-d",
                    *common,
                    *scratch(index),
                    "-v",
                    f"{folder}:/work",
                    *python,
                    f"import asyncio; from {module_name} import endpoint; asyncio.run(endpoint())",
                )
                targets.append((target, folder))
                networks = json.loads(
                    docker("inspect", "--format", "{{json .NetworkSettings.Networks}}", target)
                )
                address = ipaddress.IPv4Address(networks[name]["IPAddress"])
                if len(networks) != 1 or not address.is_private or address.is_loopback:
                    raise ValueError("Expected a private, non-loopback, single-network fixture")
                (folder / "address").write_text(str(address))
                deadline = time.monotonic() + 12
                while not (folder / "ready").is_file():
                    if time.monotonic() > deadline:
                        raise TimeoutError("Synthetic target did not start")
                    time.sleep(0.05)
                # Keep the simulated daemon's Unix socket outside the RC container.
                for item in ("address", "ready", "secret", "actions"):
                    metadata.extend(["-v", f"{folder / item}:{mount / item}:ro"])
                if confirm or reload_pins:
                    metadata.extend(["-v", f"{folder / 'phase'}:{mount / 'phase'}:rw"])
            with rust_matrix_container.mount(base, metadata):
                runner = docker(
                    "create",
                    *common,
                    *scratch("runner"),
                    *metadata,
                    "-v",
                    f"{binary}:/bin/codex-rc:ro",
                    "-v",
                    f"{ROOT}/backend/codex_rc:/app/backend/codex_rc:ro",
                    "-v",
                    f"{dist}:/dist:ro",
                    *python,
                    f"import asyncio; from {module_name} import compare; asyncio.run(compare())",
                )
                try:
                    subprocess.run(["docker", "start", "-a", runner], timeout=100, check=True)
                    if docker("wait", runner) != "0":
                        raise RuntimeError("Isolated SSH comparison failed")
                    if project:
                        files = work / "windows-alpha" / "sftp"
                        home = files / "C:" / "Users" / "alpha"
                        threads = json.loads((work / "ready").read_text())["projectThreads"]
                        published = {home / (thread + ".bin") for thread in threads}
                        if (
                            len(published) != 2
                            or any(p.is_symlink() or p.read_bytes() != b"first" for p in published)
                            or {p for p in files.rglob("*") if p.is_file()} != published
                        ):
                            raise AssertionError("Windows SFTP wrong destination, missing file or residue")
                        print("PASS Windows path fixture, both first files intact and no stale uploads")
                finally:
                    docker("rm", "-f", runner)
        finally:
            try:
                if targets:
                    ids = [target for target, _ in targets]
                    try:
                        for _, folder in targets:
                            (folder / "done").touch()
                        docker("wait", *ids)
                    finally:
                        docker("rm", "-f", *ids)
            finally:
                docker("network", "rm", name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--diagnose", action="store_true")
    mode.add_argument("--probe", action="store_true")
    mode.add_argument("--startup", action="store_true")
    mode.add_argument("--project", action="store_true")
    args = parser.parse_args()
    run(
        args.binary.resolve(strict=True),
        args.dist.resolve(strict=True),
        diagnose=args.diagnose,
        probe=args.probe,
        startup=args.startup,
        project=args.project,
    )
