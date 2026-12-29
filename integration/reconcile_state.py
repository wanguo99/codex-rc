"""Batch 001 F24-053. Disposable synthetic Python source, Rust release and same-directory restart."""

import argparse
from contextlib import contextmanager, redirect_stderr, redirect_stdout
import json
import os
from pathlib import Path
import secrets
import select
import shutil
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, time
from types import SimpleNamespace

BATCH = "82df2e9cf94b42e9a5402b0995879a91"
MAIN = "315a1e8b986f4692015035fe19a591ed0c86f46a"
RUST = "dc3b2d55a05ae1e7d5e245beead5f465daf20618"
PROGRAM = Path("/rc/candidate")
ROLES = ("active", "disabled", "departed")
PHASES = ("source", "released", "restart")
CHANGES = dict(disabledUsers=1, departedUsers=1, disabledTargets=1, revokedBindings=1, removedGrants=1)
DEPARTURE = 700.375  # Same fixture value as test_rust_python_import.authorities.


@contextmanager
def python_service(config):
    # Equivalent readiness and graceful exit checks to rollback_probe.service.
    proc = subprocess.Popen(
        ["/rc/A", "-c", config],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        deadline = monotonic() + 40
        output = b""
        while b"is available" not in output:
            if monotonic() >= deadline:
                raise TimeoutError
            if select.select([proc.stdout], [], [], 0.5)[0]:
                block = os.read(proc.stdout.fileno(), 4096)
                assert block and b"Initial password" not in output + block
                output += block
        yield
    finally:
        if proc.poll() is None:
            proc.terminate()
        try:
            _, log = proc.communicate(timeout=12)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
            raise
        assert b"Application shutdown complete." in log and b"Traceback" not in log and b"ERROR:" not in log


def fixture(root):
    from codex_rc.config_file import configuration_environment
    from codex_rc.portable import _prepare_instance
    from codex_rc.server.ssh_connector import SSHEndpoint
    from test_rust_python_import import (
        DB,
        StateRepository,
        TargetRegistry,
        approved,
        free_port,
        hash_password,
    )

    source = root / "source"
    source.mkdir(mode=0o700)
    port = free_port()
    assert port > 10000
    config = root / "source.toml"
    pins = root / "known_hosts"
    pins.touch()
    config.write_text(f"port={port}\nconfig_dir='source'\nssh_known_hosts='known_hosts'\n")
    with configuration_environment(config):
        _prepare_instance(source, True, initial_password=lambda _: None)
    repo = StateRepository(source / DB)
    accounts, requests = {}, {}
    # All three are new non-admin accounts. Only the fixture builder needs a local
    # identity to attach TEST-NET metadata. It makes no outbound connections.
    for index, role in enumerate(ROLES):
        password = secrets.token_urlsafe(24)
        encoded = hash_password(password)
        user = repo.create_user("fixture-" + role, encoded)
        marker = secrets.token_hex(32)
        repo.issue(user["id"], encoded, marker, time() + 3600)
        identity = repo.identity(marker)
        assert identity.user_id == user["id"] and not identity.must_change_password
        accounts[role] = (identity, password)
        endpoint = SSHEndpoint("192.0.2.84", 2300 + index, "importguest", f"/fixture/{role}.sock")
        pending = TargetRegistry(repo).request(identity, role, endpoint)
        assert pending["requestId"] and not pending["approvalId"]
        requests[identity.user_id] = pending["requestId"]
    owner = accounts["active"][0]
    retained, _, binding = approved(repo, owner, "retained", 2222)
    removed, approval, old = approved(repo, owner, "withdrawn", 2223)
    bindings = {retained: binding, removed: old}
    pins.write_text("".join(f"[{b.address}]:{b.port} {b.host_public_key}\n" for b in bindings.values()))
    return SimpleNamespace(
        source=source,
        config=config,
        port=port,
        accounts=accounts,
        retained=retained,
        removed=removed,
        approval=approval["id"],
        bindings=bindings,
        requests=requests,
        devices={identity.device_id for identity, _ in accounts.values()},
    )


def latest_authority(data):
    from test_rust_python_import import DB, StateRepository, TargetRegistry

    current = shutil.copytree(data.source, data.source.parent / "later-authority")
    later = StateRepository(current / DB)
    TargetRegistry(later).revoke(data.approval)
    later.set_enabled(data.accounts["disabled"][0].user_id, False)
    departed = data.accounts["departed"][0].user_id
    # Mirror the offline departure fixture in test_rust_python_import.authorities.
    with later.db(write=True) as db:
        db.execute("UPDATE users SET enabled=0,departed_at=? WHERE id=?", (DEPARTURE, departed))
        db.execute("INSERT INTO revocations VALUES('departure',?,?)", (departed, DEPARTURE))
    return current


def business(browser, role, data, source):
    identity, password = data.accounts[role]
    initial = browser.get("auth/session")
    assert initial.status_code == 200 and initial.json()["authenticated"] is False
    login = browser.post(
        "auth/login",
        headers={"X-RC-Login": initial.json()["loginVersion"]},
        json={"username": identity.username, "password": password},
    )
    permitted = source or role == "active"
    assert login.status_code == (200 if permitted else 401)
    reply = browser.get("auth/session")
    session = reply.json()
    assert reply.status_code == 200 and session["authenticated"] is permitted
    result = dict(login=login.status_code, authenticated=session["authenticated"])
    if permitted:
        assert session["mustChangePassword"] is False
        assert session["user"]["id"] == identity.user_id
        assert session["workspace"]["id"] == identity.workspace_id
        device = session["deviceId"]
        assert device and device not in data.devices
        data.devices.add(device)
        browser.headers["X-RC-Device"] = device
        result.update(sameUserAndWorkspace=True, freshDevice=True)
    targets = browser.get("targets")
    assert targets.status_code == (200 if permitted else 401)
    result["targets"] = targets.status_code
    if not permitted:
        return result
    items = targets.json()["items"]
    grants = {item["id"]: item["role"] for item in items}
    expected = {}
    if role == "active":
        expected[data.retained] = "owner"
        if source:
            expected[data.removed] = "owner"
        live = browser.get(f"targets/{data.retained}/status")
        removed = browser.get(f"targets/{data.removed}/status")
        assert live.status_code == 200 and live.json()["state"] == "offline"
        assert removed.status_code == (200 if source else 404)
        if source:
            assert removed.json()["state"] == "offline"
        result.update(retained=live.status_code, withdrawn=removed.status_code)
    assert grants == expected and len(items) == len(expected)
    return dict(result, exactGrants=len(items))


def snapshot(path, data, source=False):
    from test_rust_python_import import DB, StateRepository

    with StateRepository.inspect(path / DB) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        pending = {}
        for role, (identity, _) in data.accounts.items():
            uid = identity.user_id
            enabled = source or role == "active"
            departure = DEPARTURE if not source and role == "departed" else None
            user = db.execute("SELECT enabled,departed_at,platform_role FROM users WHERE id=?", (uid,))
            assert tuple(user.fetchone()) == (int(enabled), departure, "user")
            event = db.execute(
                "SELECT revoked FROM revocations WHERE kind='departure' AND object_id=?", (uid,)
            ).fetchone()
            assert (event[0] if event else None) == departure
            if enabled:
                pending[uid] = data.requests[uid]
            else:
                assert not db.execute("SELECT 1 FROM web_sessions WHERE user_id=?", (uid,)).fetchone()
        rows = db.execute("SELECT user_id,id FROM environment_requests").fetchall()
        assert len(rows) == len(pending) and dict(rows) == pending
        assert db.execute("SELECT count(*) FROM connection_attempts").fetchone()[0] == 0
        return dict(
            pendingRequests=len(rows),
            userStatesMatch=True,
            departureLedgerMatches=True,
            connectionAttempts=0,
            sqliteChecks=True,
        )


def release(dest, current):
    from test_rust_python_import import DB, ZERO, inspect_restore, reconcile, reconcile_cli, untouched

    expected = dict(authorization="isolated", conflicts=[], changes=CHANGES)
    with untouched(dest / DB):
        assert reconcile(dest, current / DB) == expected
        preview = reconcile_cli(PROGRAM, current, dest)
        assert preview == expected and inspect_restore(dest) == {"authorization": "isolated"}
    applied = reconcile_cli(PROGRAM, current, dest, apply=True)
    assert applied == expected | {"authorization": "released"}
    assert inspect_restore(dest) == {"authorization": "released"}
    assert reconcile(dest, current / DB) == dict(authorization="released", conflicts=[], changes=ZERO)
    return dict(preview=preview, apply=applied, residualChanges=ZERO)


def exercise(root, progress):
    from test_rust_python_import import (
        DB,
        ROLLBACK,
        ZERO,
        client,
        configuration,
        finish,
        inspect_restore,
        run_import,
        start,
        untouched,
    )

    def observe(phase, trust, port):
        results = {}
        for role in ROLES:
            progress["stage"] = f"{phase}.{role}"
            with client(trust, port) as browser:
                results[role] = business(browser, role, data, phase == "source")
        return results

    progress["stage"] = "fixture"
    data = fixture(root)
    progress["stage"] = "source.start"
    with python_service(data.config):
        results = dict(source=observe("source", data.source, data.port))
        progress["stage"] = "source.stop"
    progress["stage"] = "source.snapshot"
    results["source"]["database"] = snapshot(data.source, data, source=True)
    progress["stage"] = "authority"
    current = latest_authority(data)
    dest = root / "restored"
    with untouched(data.source), untouched(current):
        progress["stage"] = "import"
        report = run_import(PROGRAM, data.source, dest)
        assert report["sourceSchema"] == report["schema"] == 25
        assert (
            report["authorization"] == "isolated" and report["changes"] == ZERO and report["conflicts"] == []
        )
        assert inspect_restore(dest) == {"authorization": "isolated"}
        with untouched(dest / ROLLBACK):
            progress["stage"] = "release"
            results["reconcile"] = release(dest, current)
            config, port = configuration(root, dest, data)
            identity = ((dest / DB).stat().st_ino, dest.stat().st_ino)
            for phase in PHASES[1:]:
                progress["stage"] = phase + ".start"
                with start(PROGRAM, config) as initial:
                    assert initial is None
                    results[phase] = observe(phase, config.parent, port)
                    progress["stage"] = phase + ".stop"
                progress["stage"] = phase + ".snapshot"
                assert identity == ((dest / DB).stat().st_ino, dest.stat().st_ino)
                assert inspect_restore(dest) == {"authorization": "released"}
                results[phase]["database"] = snapshot(dest, data)
            progress["stage"] = "finish"
            finish()
    return dict(results, sameDirectory=True, sourceAuthorityRollbackUnchanged=True, schema=25)


def expected():
    active = dict(login=200, authenticated=True, sameUserAndWorkspace=True, freshDevice=True, targets=200)
    denied = dict(login=401, authenticated=False, targets=401)
    database = dict(
        userStatesMatch=True, departureLedgerMatches=True, connectionAttempts=0, sqliteChecks=True
    )
    released = dict(
        active=dict(active, exactGrants=1, retained=200, withdrawn=404),
        disabled=denied,
        departed=denied,
        database=dict(database, pendingRequests=1),
    )
    preview = dict(authorization="isolated", changes=CHANGES, conflicts=[])
    return dict(
        schema=25,
        sameDirectory=True,
        sourceAuthorityRollbackUnchanged=True,
        source=dict(
            active=dict(active, exactGrants=2, retained=200, withdrawn=200),
            disabled=dict(active, exactGrants=0),
            departed=dict(active, exactGrants=0),
            database=dict(database, pendingRequests=3),
        ),
        reconcile=dict(
            preview=preview,
            apply=dict(preview, authorization="released"),
            residualChanges=dict.fromkeys(CHANGES, 0),
        ),
        released=released,
        restart=released,
    )


STAGES = {"setup", "fixture", "authority", "import", "release", "finish", "runner"} | {
    f"{phase}.{action}" for phase in PHASES for action in (*ROLES, "start", "stop", "snapshot")
}
ERRORS = {
    "AssertionError",
    "ValueError",
    "RuntimeError",
    "KeyError",
    "TypeError",
    "AttributeError",
    "TimeoutError",
    "OperationalError",
    "FileNotFoundError",
    "ConnectError",
    "ModuleNotFoundError",
    "PermissionError",
    "TimeoutExpired",
    "Other",
    "UnexpectedOutput",
}


def probe():
    if not (
        __debug__
        and os.geteuid()
        and Path.cwd() == Path("/lab")
        and Path(__file__).resolve() == Path("/lab/reconcile_state.py")
        and os.environ.get("HOME") == os.environ.get("TMPDIR") == "/r"
        and {name for _, name in socket.if_nameindex()} == {"lo"}
    ):
        raise ValueError("Isolated runner required")
    sys.path[:0] = ["/lab/backend", "/lab/tests", "/lab/scripts"]
    progress = dict(stage="setup")
    with open(os.devnull, "w") as sink, redirect_stdout(sink), redirect_stderr(sink):
        try:
            from test_rust_key_status import isolated

            with isolated() as root:
                os.environ["CODEX_RC_UPDATE_CHECKS"] = "0"
                result = exercise(root, progress)
            status = 0
        except Exception as exc:
            # No messages, process output, local paths, arguments or response contents leave the namespace.
            name = type(exc).__name__
            trace = exc.__traceback__
            line = 0
            while trace:
                if trace.tb_frame.f_code.co_filename == __file__:
                    line = trace.tb_lineno
                trace = trace.tb_next
            result = dict(progress, error=name if name in ERRORS else "Other", line=line)
            status = 1
    print(json.dumps(result, sort_keys=True))
    return status


def observation(proc):
    if proc.returncode == 0 and not proc.stderr:
        ok = expected()
        if proc.stdout == (json.dumps(ok, sort_keys=True) + "\n").encode():
            return dict(passed=True, exit=0, observations=ok)
    if proc.returncode == 1 and not proc.stderr:
        try:
            failed = json.loads(proc.stdout)
            if (
                set(failed) == {"stage", "error", "line"}
                and failed["stage"] in STAGES
                and failed["error"] in ERRORS
                and type(failed["line"]) is int
                and 0 <= failed["line"] < 10000
            ):
                return dict(passed=False, exit=1, **failed)
        except (TypeError, ValueError):
            pass
    return dict(
        passed=False,
        exit=proc.returncode,
        stage="runner",
        line=0,
        error="TimeoutExpired" if proc.returncode == 124 else "UnexpectedOutput",
    )


def isolated_run(output, lab, original, candidate):
    args = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid"]
    for path in ("/usr", "/bin", "/lib", "/lib64", "/etc", sys.prefix):
        args.extend(("--ro-bind", path, path))
    args.extend(
        (
            "--tmpfs",
            "/etc/ssh",
            "--tmpfs",
            "/tmp",
            "--dev",
            "/dev",
            "--proc",
            "/proc",
            "--ro-bind",
            lab,
            "/lab",
            "--ro-bind",
            original,
            "/rc/A",
            "--ro-bind",
            candidate,
            PROGRAM,
        )
    )
    env = dict(PATH="/usr/bin:/bin", LANG="C.UTF-8", HOME="/r", TMPDIR="/r", CODEX_RC_UPDATE_CHECKS="0")
    with TemporaryDirectory(dir=output) as tmp:
        args.extend(
            (
                "--bind",
                tmp,
                "/r",
                "--chdir",
                "/lab",
                "--",
                sys.executable,
                "-EsB",
                "-W",
                "error",
                "reconcile_state.py",
                "--probe",
            )
        )
        try:
            proc = subprocess.run(args, capture_output=True, stdin=subprocess.DEVNULL, env=env, timeout=240)
        except subprocess.TimeoutExpired:
            proc = subprocess.CompletedProcess([], 124, b"", b"")
    return observation(proc)


def run(matrix, output):
    from batch import BE, ROOT, read_pins
    from evidence import checked_group, context
    from prepare_matrix import extract
    from scripts.build.common import digest, read, require

    require(
        os.geteuid() and __debug__ and sys.platform == "linux" and sys.prefix != sys.base_prefix,
        "Use an unprivileged private Linux venv",
    )
    require(
        output == output.resolve()
        and matrix == matrix.resolve(strict=True)
        and not any(output.is_relative_to(p) for p in (ROOT, matrix, sys.prefix)),
        "Use new private scratch outside of the matrix, venv and repository",
    )
    pins = read_pins(ROOT / "integration/batches/001.json")
    published = read(ROOT / "docs/acceptance/001/matrix.json")
    source = context(matrix, pins)
    require(
        source[0]["batch"] == published["batch"] == BATCH and pins["main"] == MAIN and pins[BE] == RUST,
        "Review fixtures and commands before another batch",
    )
    programs, proofs = {}, {}
    for group in "ACD":
        target, proof = checked_group(matrix, source, group)
        binary = target / "backend/codex-rc"
        proofs[group] = {key: proof[key] for key in ("run", "binarySha256")}
        require(
            all(published["groups"][group][k] == v for k, v in proofs[group].items())
            and digest(binary) == proof["binarySha256"],
            "Expected original 001 build",
        )
        programs[group] = binary

    output.mkdir(mode=0o700)
    lab = output / "lab"
    extract(ROOT, pins["main"], lab, ("backend", "tests", "docs/product-inventory"))
    extract(ROOT, pins[BE], lab, ("scripts",))
    tool = lab / "reconcile_state.py"
    shutil.copyfile(__file__, tool)
    report = dict(batch=BATCH, source=MAIN, rust=RUST, programs=proofs, driver=digest(tool), results={})
    for group in "CD":
        row = isolated_run(output, lab, programs["A"], programs[group])
        report["results"][group] = row
        print(group, "pass" if row["passed"] else json.dumps(row, sort_keys=True), flush=True)
        for key in ("A", group):
            require(digest(programs[key]) == proofs[key]["binarySha256"], "Program changed")
        require(digest(tool) == report["driver"], "Driver changed")
    with (output / "report.json").open("x") as stream:
        print(json.dumps(report, sort_keys=True, indent=2), file=stream)
    return int(not all(row["passed"] for row in report["results"].values()))


if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1:] == ["--probe"]:
        sys.exit(probe())
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    sys.exit(run(args.matrix.absolute(), args.output.absolute()))
