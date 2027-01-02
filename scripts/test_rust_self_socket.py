"""P1-04. Compare service-account SSH StreamLocal paths in a private Linux namespace.

The outer process only creates a synthetic passwd file. The inner process
gets loopback, a read-only runtime alias, masked system host keys and disposable state.
No shell or real account is used. Both SSH channels end at an in-memory RC
protocol fixture listening on its own temporary Unix socket.
"""

import argparse
import asyncio
from contextlib import asynccontextmanager, closing
from hashlib import sha256
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import subprocess
import sys
import tempfile


def isolate():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?")
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    if sys.platform != "linux" or not os.geteuid():
        raise RuntimeError("A non-root Linux user and bubblewrap are required")
    source = Path(__file__).resolve().parent.parent
    with tempfile.TemporaryDirectory() as private:
        scratch = Path(private) / "scratch"
        scratch.mkdir(mode=0o700)
        runtime = scratch / "runtime"
        runtime.mkdir(mode=0o700)
        passwd = Path(private) / "passwd"
        passwd.write_text(f"nobody:x:{os.geteuid()}:{os.getegid()}:synthetic-rc:/r:/bin/false\n")
        inputs = ["/bin", "/usr", "/lib", "/lib64", "/etc", source, args.dist.resolve(strict=True)]
        if args.binary:
            inputs.append(args.binary.resolve(strict=True))
        command = [
            "bwrap",
            "--die-with-parent",
            "--unshare-net",
            *(part for path in inputs for part in ("--ro-bind", str(path), str(path))),
            "--ro-bind",
            str(passwd),
            "/etc/passwd",
            "--tmpfs",
            "/etc/ssh",
            "--bind",
            str(scratch),
            "/r",
            "--ro-bind",
            str(runtime),
            "/tmp",
            "--dev",
            "/dev",
            "--proc",
            "/proc",
            "--chdir",
            str(source),
            "--",
            sys.executable,
            "-B",
            "-P",
            "-c",
            "import test_rust_self_socket as t; t.run()",
            str(args.dist.resolve(strict=True)),
        ]
        if args.binary:
            command.append(str(args.binary.resolve(strict=True)))
        subprocess.run(
            command,
            check=True,
            env=dict(
                PATH=os.defpath,
                HOME="/r",
                TMPDIR="/r",
                PYTHONPATH=os.pathsep.join(str(source / p) for p in ("backend", "tests", "scripts")),
            ),
        )


@asynccontextmanager
async def client(root, binary, dist, host, alias, owner, password):
    from codex_rc.server.config import SelfSSHConfig, ServerConfig, initialize_private_directory
    from codex_rc.server.web import create_app
    from rust_cli import free_port
    from rust_diff import start_rust
    from rust_fixture import login
    from test_rust_target_requests import ORIGIN, reference_login

    if binary:
        profile = root / "test.toml"
        port = free_port()
        profile.write_text(f"""port={port}
config_dir="state"
ssh_direct_only=true
ssh_known_hosts="known_hosts"
self_ssh_owner_user_id="{owner}"
self_ssh_endpoint="[127.0.0.1]:{host.port}"
self_ssh_socket="{alias}"
""")
        profile.chmod(0o600)
        with start_rust(root, port, binary) as (_, cert, _):
            async with login(f"https://127.0.0.1:{port}", cert.parent, password) as rc:
                yield rc
        return
    state = root / "state"
    endpoint = ("127.0.0.1", host.port)
    app = create_app(
        ServerConfig(
            state / "central.sqlite3",
            initialize_private_directory(state),
            frozenset({ORIGIN}),
            state / "tls.crt",
            state / "tls.key",
            dist,
            ssh_hosts={endpoint: host.key.export_public_key().decode().strip()},
            ssh_direct_only=True,
            self_ssh=SelfSSHConfig(owner, endpoint, alias),
        )
    )
    try:
        async with reference_login(app, password) as rc:
            yield rc
    finally:
        await app.state.connections.close()


async def exercise(root, binary, dist, late):
    from rust_diff import check
    from rust_fixture import ACTIVE, success
    from test_rust_accounts import rotate
    from test_rust_connection_capacity import authorize, connect
    from test_rust_shared_reads import Host, blocked
    from test_rust_target_requests import service

    password = secrets.token_urlsafe(24)
    async with service(root, binary, dist) as (initial, path, login), login(initial) as admin:
        view = await rotate(admin, initial, password)
    alias = root / "app-server-control" / "app-server-control.sock" if late else root / "alias"
    host = Host(root)
    if late:
        # Both products resolve the platform's fixed name. The test endpoint
        # creates its socket via the writable backing directory only.
        directory = Path("/r/runtime") / f"codex-daemon-{os.geteuid()}"
        directory.mkdir(mode=0o700, exist_ok=True)
        host.path = directory / sha256(os.fsencode(alias)).hexdigest()
    canonical = Path("/tmp") / host.path.relative_to("/r/runtime") if late else host.path
    async with host.listen():
        host.path.chmod(0o600)
        if not late:
            alias.symlink_to(host.path)
        with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db:
            host.expected_path = str(alias)
            with db:
                db.execute("PRAGMA foreign_keys=ON")
                base = authorize(db, view, host)
            host.expected_path = str(canonical)
            async with client(root, binary, dist, host, alias, view["user"]["id"], password) as owner:

                async def denied():
                    before = len(host.auth)
                    reply = await owner.post(base + "/connect", json=host.enrollment(False)["credential"])
                    check(
                        reply.status_code == 409 and len(host.auth) == before, "unverified alias reached SSH"
                    )

                if late:
                    await denied()
                    alias.parent.mkdir(mode=0o700)
                    alias.symlink_to(canonical)
                    host.path.chmod(0o640)
                    await denied()
                    host.path.chmod(0o600)
                epoch = await connect(owner, base, host)
                check(host.paths == [str(canonical)], "primary did not use the canonical physical socket")
                async with blocked(host, "thread/items/list", 1) as read:
                    task = read(owner, f"{base}/threads/{ACTIVE}/transcript")
                    await host.wait(1)
                    check(
                        host.paths == [str(canonical)] * 2 and len(host.auth) == 1, "history SSH stream scope"
                    )
                    await host.release()
                    page = success(await asyncio.wait_for(task, 5))
                    check(page["turns"][0]["items"][0]["text"] == host.private + ACTIVE, "wrong transcript")
                success(await owner.post(base + "/disconnect", json=dict(connectionEpoch=epoch)))
                async with asyncio.timeout(5):
                    while host.channels or host.clients:
                        await asyncio.sleep(0.01)
                check(
                    db.execute("SELECT socket_path FROM approved_bindings").fetchall() == [(str(alias),)],
                    "transport must not overwrite the approved alias",
                )
                with socket.socket(socket.AF_UNIX) as alternate:
                    other = root / "other.sock"
                    alternate.bind(str(other))
                    other.chmod(0o600)
                    alias.unlink()
                    alias.symlink_to(other)
                    await denied()
                check(not host.responses and not host.calls("thread/resume"), "native side effect")
    print(
        "PASS",
        "Rust" if binary else "Python",
        "late" if late else "existing",
        "self alias and two private SSH channels",
        flush=True,
    )


def run():
    import pwd
    from rust_contract import finish
    from rust_diff import check, private_environment

    entry = pwd.getpwuid(os.geteuid())
    check(entry.pw_name == "nobody" and entry.pw_gecos == "synthetic-rc", "namespace")
    dist = Path(sys.argv[1])
    for binary in [None, Path(sys.argv[2])] if len(sys.argv) > 2 else [None]:
        for late in (False, True):
            with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
                asyncio.run(exercise(Path(tmp), binary, dist, late))
    finish()


if __name__ == "__main__":
    isolate()
