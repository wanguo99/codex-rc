"""Exercise portable Codex RC startup and upgrades in isolated ordinary-account state."""

import argparse
import asyncio
import gzip
import hashlib
import json
import os
import re
import shutil
import signal
import socket
import sqlite3
import ssl
import subprocess
import sys
import tempfile
import traceback
from contextlib import closing, contextmanager
from pathlib import Path
from threading import Event, Thread
from time import monotonic, sleep

import httpx
from websockets.exceptions import InvalidStatus
from websockets.asyncio.client import connect as connect_events

from codex_rc.platform import host


if sys.platform == "win32":
    import win32console

    process_options = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
else:
    import pty
    import select

    process_options = {"start_new_session": True}


def candidate_command(*args, **kwargs):
    """Only used for the new candidate, never for historical executables."""
    result = subprocess.run(*args, **kwargs)
    if result.stderr.strip():
        raise RuntimeError("Unexpected stderr from candidate maintenance command: " + str(args[0][1]))
    return result


def await_readiness(proc, client):
    deadline = monotonic() + 45
    status = None
    while proc.poll() is None and monotonic() < deadline:
        try:
            status = client.get("/api/v2/health/ready").status_code
            if status == 200:
                return
        except httpx.ConnectError:
            pass
        sleep(0.15)
    raise RuntimeError(
        f"The packaged Codex RC HTTPS listener did not become ready (exit={proc.poll()}, HTTP={status})."
    )


def screen_text(screen):
    state = screen.GetConsoleScreenBufferInfo()
    width = state["Size"].X
    count = width * (state["CursorPosition"].Y + 1)
    return screen.ReadConsoleOutputCharacter(count, win32console.PyCOORDType(0, 0))


@contextmanager
def native_console():
    if sys.platform != "win32":
        master, slave = pty.openpty()
        output = bytearray()
        os.set_blocking(master, False)

        stopped = Event()

        def collect():
            while not stopped.is_set():
                if select.select([master], [], [], 0.1)[0]:
                    try:
                        output.extend(os.read(master, 4096))
                    except BlockingIOError:
                        pass
                    del output[:-65536]

        with os.fdopen(master, "rb", buffering=0), os.fdopen(slave, "r+b", buffering=0) as terminal:
            reader = Thread(target=collect)
            reader.start()
            try:
                yield lambda: output.decode("utf-8", errors="replace"), terminal, terminal
            finally:
                stopped.set()
                reader.join(timeout=2)
        return
    # This process runs only as the disposable standard Windows test account.
    win32console.FreeConsole()
    win32console.AllocConsole()
    try:
        screen = win32console.CreateConsoleScreenBuffer()
        try:
            screen.SetConsoleActiveScreenBuffer()
            with open("CONIN$", "rb") as keyboard, open("CONOUT$", "wb") as display:
                yield lambda: screen_text(screen), keyboard, display
        finally:
            screen.Close()
    finally:
        win32console.FreeConsole()


def initial_password(proc, read):
    deadline = monotonic() + 45
    while proc.poll() is None and monotonic() < deadline:
        text = read()
        if "Codex RC is available at " in text:
            passwords = re.findall(r"Initial password for admin \(shown once\): ([\w-]+)", text, re.ASCII)
            if len(passwords) == 1 and len(passwords[0]) == 32:
                return passwords[0]
            raise RuntimeError("The packaged first run did not display a single valid initial password.")
        sleep(0.15)
    # Never emit the complete first-run console or credential in CI output.
    lines = read()
    for match in re.finditer(r"(?:[A-Za-z.]+Error:|codex-rc: error:)[^\r\n]+", lines):
        summary = match[0].split("  ", 1)[0]
        if "password" not in summary.lower() and len(summary) < 180:
            print(summary, flush=True)
    raise RuntimeError(f"The packaged interactive first run did not start (exit: {proc.poll()}).")


def check_service_log(output):
    # The first-run console includes a one-time password. Never echo it.
    text = re.sub(r"\x1b\[[0-9;]*m", "", output)
    if re.search(
        r"(?im)\b(?:warning|error|critical|fatal)\b[:\] ]|\w+Warning:|Traceback \(most recent call last\)",
        text,
    ):
        raise RuntimeError("Unexpected service diagnostic during packaged smoke test.")
    if "Application shutdown complete." not in text:
        raise RuntimeError("Packaged service did not finish graceful shutdown.")


def stop_bundle(proc):
    if proc.poll() is not None:
        return
    try:
        if sys.platform == "win32":
            proc.send_signal(signal.CTRL_BREAK_EVENT)
        else:
            # The one-file parent forwards the signal to its worker.
            proc.terminate()
        proc.wait(timeout=12)
    except (OSError, subprocess.TimeoutExpired):
        if proc.poll() is None:
            if sys.platform == "win32":
                subprocess.run(
                    ["taskkill.exe", "/PID", str(proc.pid), "/T", "/F"], check=True, capture_output=True
                )
            else:
                os.killpg(proc.pid, signal.SIGKILL)
            proc.wait(timeout=10)


def clean_fixture(directory):
    deadline = monotonic() + 10
    while True:
        try:
            directory.cleanup()
            return
        except PermissionError:
            if monotonic() >= deadline:
                raise
            # Windows may release a mapped binary just after its process exits.
            sleep(0.2)


def fixture_protocol(client):
    # Exercise the original executable only during isolated upgrade/rollback.
    # Never select an old path for the new service.
    marker = client.get("/api/v2/auth/session?capabilities=browser-login").json()
    if marker.get("sharedLogin"):
        return "/api/v2", f"__Host-rc-login-{client.base_url.port}"
    assert marker.get("tabSessions")
    return "/api/v2/tabs/" + "e" * 32, "codex_rc_central_session_" + "e" * 32


def fixture_login(client, password):
    api, _ = fixture_protocol(client)
    state = client.get(api + "/auth/session").json()
    return client.post(
        api + "/auth/login",
        headers={"X-RC-Login": state.get("loginVersion", "")},
        json={"username": "admin", "password": password, "remember": False},
    )


def bind_device(client, api):
    state = client.get(api + "/auth/session").json()
    client.headers["X-RC-Device"] = state["deviceId"]
    return state


def verify_events(client, url, tls, *, stage_update=None):
    API, COOKIE = fixture_protocol(client)
    identity = client.get(API + "/auth/session").json()
    assert identity["authenticated"] and not identity["mustChangePassword"]
    cookie = client.cookies[COOKIE]
    options = {
        "ssl": tls,
        "origin": url,
        "additional_headers": {"Cookie": f"{COOKIE}={cookie}"},
        "open_timeout": 12,
        "close_timeout": 3,
        "proxy": None,
    }
    endpoint = url.replace("https:", "wss:", 1) + API + "/events"

    async def verify_handshakes():
        try:
            async with connect_events(
                endpoint, subprotocols=["codex-rc-v2", "device.fixture-foreign"], **options
            ):
                raise AssertionError("The packaged event stream accepted another device.")
        except InvalidStatus as exc:
            assert exc.response.status_code == 403
        async with connect_events(
            endpoint, subprotocols=["codex-rc-v2", f"device.{identity['deviceId']}"], **options
        ) as ws:
            event = await asyncio.wait_for(ws.recv(), 5)
            assert ws.subprotocol == "codex-rc-v2" and json.loads(event)["targets"] == {}
            if stage_update:
                stage_update()
                notice = await asyncio.wait_for(ws.recv(), 5)
                assert json.loads(notice) == {"type": "service.updating", "schemaVersion": 2}
                await asyncio.wait_for(ws.wait_closed(), 5)
                print("PASS packaged service update notification before shutdown")

    asyncio.run(verify_handshakes())


def verify_retained_assets(client, manifest):
    index = client.get("/").raise_for_status()
    if not manifest:
        return hashlib.sha256(index.content).hexdigest()
    assert hashlib.sha256(index.content).hexdigest() == manifest["currentIndexSha256"]
    for suffix, mime in ((".js", "javascript"), (".css", "text/css")):
        chunk = next(
            (
                item
                for item in manifest["retained"] + manifest.get("shared", [])
                if item["name"].endswith(suffix) and item["bytes"] >= 1024
            ),
            None,
        )
        assert chunk is not None, f"Expected a previous-build {suffix} asset with compressed variants"
        path = "/assets/" + chunk["name"]
        response = client.get(path, headers={"Accept-Encoding": "identity"}).raise_for_status()
        assert mime in response.headers["Content-Type"]
        assert hashlib.sha256(response.content).hexdigest() == chunk["sha256"]
        assert "immutable" in response.headers["Cache-Control"]
        assert response.headers["Vary"] == "Accept-Encoding"
        with client.stream("GET", path, headers={"Accept-Encoding": "gzip"}) as encoded:
            assert encoded.headers["Content-Encoding"] == "gzip"
            assert gzip.decompress(b"".join(encoded.iter_raw())) == response.content
        with client.stream("GET", path, headers={"Accept-Encoding": "br"}) as encoded:
            assert encoded.headers["Content-Encoding"] == "br"
            assert encoded.status_code == 200 and b"".join(encoded.iter_raw())
    return manifest["currentIndexSha256"]


def verify_packaged_predecessor(html, previous, manifest):
    """The baseline is built before the portable packager stamps its own build ID."""
    commit = manifest["previousCommit"]
    assert re.fullmatch("[0-9a-f]{40}", commit) and previous["commit"] == commit
    assert hashlib.sha256(html).hexdigest() == previous["currentIndexSha256"]
    marker = f'<meta name="codex-rc-build" content="{commit}">\n</head>'.encode()
    assert html.count(b'<meta name="codex-rc-build"') == 1 and marker in html
    baseline = html.replace(marker, b"</head>")
    assert hashlib.sha256(baseline).hexdigest() == manifest["previousIndexSha256"]


def staged_upgrade(executable, replacement, root, state, env):
    """Rehearse a forward-only schema change on a verified copy of synthetic state."""
    control = env | {"CODEX_RC_CENTRAL_DIR": str(state)}

    def invoke(program, *args):
        return subprocess.run(
            [program, *args], cwd=root, env=control, check=True, capture_output=True, text=True, timeout=90
        ).stdout.strip()

    def schema(directory):
        path = (directory / "central.sqlite3").as_uri() + "?mode=ro"
        with closing(sqlite3.connect(path, uri=True)) as db:
            return db.execute("PRAGMA user_version").fetchone()[0]

    previous = schema(state)
    current = json.loads(invoke(replacement, "--package-info"))["schemaVersion"]
    if previous == current:
        return None
    assert previous < current
    backup = re.fullmatch(r"Private backup verified: (central-[A-Za-z0-9_.-]+)", invoke(executable, "backup"))
    assert backup
    snapshot = state / "backups" / backup[1]
    staged = root / "upgraded"
    source = state / "central.sqlite3"
    before = hashlib.sha256(source.read_bytes()).digest()
    assert (
        invoke(replacement, "verify-backup", "--backup-dir", snapshot)
        == f"Isolated restoration verified; source schema {previous}"
    )
    options = ("stage-restore", "--upgrade-schema", "--backup-dir", snapshot, "--restore-dir", staged)
    invoke(replacement, *options, "--dry-run")
    assert not staged.exists()
    if previous == 24:
        prepared = json.loads(
            invoke(replacement, "prepare-upgrade", "--data-dir", state, "--restore-dir", staged)
        )
        assert prepared["sourceSchema"] == previous and prepared["schema"] == current
        assert prepared["authorization"] == "isolated" and not prepared["conflicts"]
        assert (state / "backups" / prepared["backup"] / "manifest.json").is_file()
    else:
        invoke(replacement, *options)
    assert schema(staged) == current
    reconcile = ("reconcile-restore", "--restore-dir", staged)
    preview = json.loads(invoke(replacement, *reconcile))
    assert preview["authorization"] == "isolated" and not preview["conflicts"]
    final = json.loads(invoke(replacement, *reconcile, "--apply"))
    assert final["authorization"] == "released" and not final["conflicts"]
    assert schema(state) == previous and hashlib.sha256(source.read_bytes()).digest() == before
    # Keep the same fixture origin without reading or writing a user's TLS configuration.
    for name in ("tls.crt", "tls.key"):
        with host.create_private_exclusive(staged / name) as output:
            output.write((state / name).read_bytes())
    print(f"PASS isolated schema {previous} -> {current} upgrade, authorized release and unchanged original")
    return staged


def verify(
    executable,
    root,
    read,
    keyboard,
    display,
    replacement=None,
    manifest=None,
    config_template=None,
    frontend_report=None,
):
    with closing(socket.socket()) as port_reservation:
        port_reservation.bind(("127.0.0.1", 0))
        port = port_reservation.getsockname()[1]
    state = root / "state"
    url = f"https://127.0.0.1:{port}"
    env = {key: value for key, value in os.environ.items() if not key.startswith("CODEX_RC_")}
    for name in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV"):
        env.pop(name, None)
    env.update(
        TEMP=str(root),
        TMP=str(root),
        TMPDIR=str(root),
        CODEX_RC_UPDATE_CHECKS="0",
        CODEX_RC_CENTRAL_DIR=str(state),
        CODEX_RC_PORT=str(port),
    )
    # The package must boot without a system Python, Node.js or shell helpers.
    env["PATH"] = str(Path(env["SYSTEMROOT"]) / "System32") if sys.platform == "win32" else str(root)
    startup_args = []
    if config_template is not None:
        profile = root / "central.toml"
        profile.write_text(
            config_template + f"\nport = {port}\nconfig_dir = {json.dumps(str(state), ensure_ascii=False)}\n",
            encoding="utf-8",
        )
        profile.chmod(0o600)
        env.pop("CODEX_RC_CENTRAL_DIR")
        env.pop("CODEX_RC_PORT")
        startup_args = ["-c", profile]
    command = [executable, *startup_args]
    assert not state.exists()
    proc = subprocess.Popen(
        command,
        cwd=root,
        env=env,
        stdin=keyboard,
        stdout=display,
        stderr=display,
        **process_options,
    )
    try:
        password = initial_password(proc, read)
        tls = ssl.create_default_context(cafile=str(state / "tls.crt"))
        new_password = "synthetic-account-password-rotated"
        with httpx.Client(base_url=url, verify=tls, headers={"Origin": url}, trust_env=False) as client:
            await_readiness(proc, client)
            API, COOKIE = fixture_protocol(client)
            if config_template is not None:
                assert API == "/api/v2"
                declaration = client.get(API + "/deployment").json()
                assert declaration["apiVersion"] == 2
                assert set(declaration) == {"apiVersion", "messageLimits", "sshTerminal"}
                assert client.get(API + "/health/live").json() == {"status": "ok"}
                assert client.get(API + "/health/ready").json() == {"status": "ready"}
            assert client.get(API + "/targets").status_code == 401
            page = client.get("/")
            assert page.is_success and "Codex RC" in page.text
            if frontend_report:
                from frontend_artifacts import verify_served

                verify_served(client, frontend_report)
            script = re.search(r'/assets/[^" ]+\.js', page.text)
            assert script and client.get(script[0]).is_success
            login = fixture_login(client, password)
            assert login.is_success
            assert bind_device(client, API)["mustChangePassword"]
            change = client.post(
                API + "/auth/password",
                json={
                    "currentPassword": password,
                    "newPassword": new_password,
                    "remember": False,
                },
            )
            assert change.is_success
            del client.headers["X-RC-Device"]
            bind_device(client, API)
            assert client.get(API + "/targets").is_success
            verify_events(client, url, tls)
            if startup_args:
                diagnostics = client.get(API + "/diagnostics")
                assert diagnostics.is_success and "mode" not in diagnostics.json()
                assert client.get("/login").content == page.content
                worker = client.get("/sw.js")
                assert worker.is_success and client.get("/central/sw.js").content == worker.content
                candidate_command(
                    [executable, *startup_args, "--probe-service"],
                    cwd=root,
                    env=env,
                    check=True,
                    capture_output=True,
                    timeout=180,
                )
                candidate_command(
                    [executable, "--export-public-assets", root / "public-assets"],
                    cwd=root,
                    env=env,
                    check=True,
                    capture_output=True,
                    timeout=70,
                )
                assert (root / "public-assets/index.html").read_bytes() == page.content
            old_index = verify_retained_assets(client, None)
            device_cookie = client.cookies[COOKIE]
    except Exception as error:
        output = re.sub(r"\x1b\[[0-9;]*m", "", read())
        safe_lines = [line for line in output.splitlines() if "password" not in line.lower()]
        if safe_lines:
            error.add_note("Synthetic service startup log:\n" + "\n".join(safe_lines[-22:]))
        raise
    finally:
        stop_bundle(proc)
    if sys.platform == "linux" and not replacement:
        check_service_log(read())

    if startup_args:
        obsolete = subprocess.run(
            [executable, *startup_args, "--mode", "central", "--check"],
            cwd=root,
            env=env,
            capture_output=True,
            timeout=70,
        )
        assert obsolete.returncode == 2 and b"--mode" in obsolete.stderr
        candidate_command(
            [executable, *startup_args, "--check"],
            cwd=root,
            env=env,
            check=True,
            capture_output=True,
            timeout=70,
        )
        backup = candidate_command(
            [executable, "backup", *startup_args],
            cwd=root,
            env=env,
            check=True,
            capture_output=True,
            text=True,
            timeout=70,
        )
        snapshot = re.fullmatch(r"Private backup verified: (central-[A-Za-z0-9_.-]+)", backup.stdout.strip())
        assert snapshot
        candidate_command(
            [executable, "verify-backup", *startup_args, "--backup-dir", state / "backups" / snapshot[1]],
            cwd=root,
            env=env,
            check=True,
            capture_output=True,
            timeout=70,
        )
    if manifest and old_index != manifest["previousIndexSha256"]:
        assert hashlib.sha256(page.content).hexdigest() == old_index
        previous = subprocess.check_output([executable, "--package-info"], cwd=root, env=env, timeout=70)
        verify_packaged_predecessor(page.content, json.loads(previous), manifest)
    upgraded = staged_upgrade(executable, replacement, root, state, env) if replacement else None
    checks = [(replacement, manifest), (executable, None)] if replacement else [(executable, None)]
    for number, (program, assets) in enumerate(checks):
        diagnostic = root / f"fixture-restart-{number}.log"
        using_copy = upgraded is not None and program == replacement
        check_update = sys.platform == "linux" and config_template is not None and not replacement
        if check_update:
            # Only the private fixture gets a transaction and a process-group
            # signal. Never put publisher state alongside the supplied binary.
            program = shutil.copy2(program, root / "codex-rc")
        launch = [program, *startup_args]
        environment = env
        if using_copy:
            launch = [program]
            environment = env | {"CODEX_RC_CENTRAL_DIR": str(upgraded), "CODEX_RC_PORT": str(port)}
        with diagnostic.open("wb") as log:
            proc = subprocess.Popen(
                launch,
                cwd=root,
                env=environment,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                **process_options,
            )
        try:
            with httpx.Client(
                base_url=url,
                verify=tls,
                headers={"Origin": url},
                cookies={COOKIE: device_cookie},
                trust_env=False,
            ) as client:
                await_readiness(proc, client)
                endpoint, current_cookie = fixture_protocol(client)
                if using_copy:
                    client.cookies.set(current_cookie, device_cookie)
                    assert not client.get(endpoint + "/auth/session").json()["authenticated"]
                    assert client.get(endpoint + "/targets").status_code == 401
                else:
                    verify_events(client, url, tls)
                index = verify_retained_assets(client, assets)
                assert index == (assets["currentIndexSha256"] if assets else old_index)
            with httpx.Client(base_url=url, verify=tls, headers={"Origin": url}, trust_env=False) as client:
                endpoint, _ = fixture_protocol(client)
                login = fixture_login(client, new_password)
                assert login.is_success
                bind_device(client, endpoint)
                assert client.get(endpoint + "/targets").is_success
                if using_copy:
                    verify_events(client, url, tls)
                if check_update:

                    def stage_update():
                        (root / "codex-rc.old").hardlink_to(program)
                        (root / "publish-transaction.json").write_text('{"phase":"prepared"}')
                        proc.terminate()

                    # Leave an incomplete TLS handshake and the HTTP keep-alive
                    # open while the authenticated update stream shuts down.
                    with socket.create_connection(("127.0.0.1", port), timeout=3) as idle:
                        idle.sendall(b"\x16\x03")
                        verify_events(client, url, tls, stage_update=stage_update)
                        proc.wait(timeout=12)
                        assert idle.recv(1) == b""
            assert "Initial password for admin" not in diagnostic.read_text(
                encoding="utf-8", errors="replace"
            )
        finally:
            stop_bundle(proc)
        if sys.platform == "linux" and (not replacement or program == replacement):
            check_service_log(diagnostic.read_text(encoding="utf-8", errors="replace"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--replacement", type=Path)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--frontend-report", type=Path, help="Check public files from frontend-embedded.json")
    parser.add_argument(
        "--config-template", type=Path, help="Exercise -c and --check with the public template."
    )
    args = parser.parse_args()
    host.require_unprivileged()
    if bool(args.replacement) != bool(args.manifest):
        parser.error("--replacement and --manifest must be used together.")
    scratch = None
    if sys.platform == "win32":
        scratch = host.default_state_directory().parent.parent / "codex-rc-tests"
        host.ensure_private_directory(scratch, parents=True, exist_ok=True)
    directory = tempfile.TemporaryDirectory(prefix="bundle-", dir=scratch)
    try:
        root = Path(directory.name)
        replacement = args.replacement.resolve(strict=True) if args.replacement else None
        with native_console() as console:
            verify(
                args.executable.resolve(strict=True),
                root,
                *console,
                replacement=replacement,
                manifest=json.loads(args.manifest.read_text(encoding="utf-8")) if args.manifest else None,
                frontend_report=args.frontend_report,
                config_template=args.config_template.read_text(encoding="utf-8")
                if args.config_template
                else None,
            )
        if replacement:
            fresh = root / "fresh-candidate"
            host.ensure_private_directory(fresh)
            with native_console() as console:
                verify(replacement, fresh, *console)
        summary = ", upgrade and rollback" if args.replacement else " and restart"
        print(f"PASS portable interactive first run, HTTPS/WSS and password change{summary}")
    finally:
        clean_fixture(directory)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        if os.environ.get("GITHUB_ACTIONS") == "true" and sys.platform != "win32":
            # Public CI annotations expose a bounded synthetic traceback even
            # when the full runner logs are only accessible after signing in.
            report = traceback.format_exc().replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
            print("::error::" + report, file=sys.stderr)
        raise
