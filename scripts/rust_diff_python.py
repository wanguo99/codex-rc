"""Run the stock Python reference app on a private loopback TLS listener."""

import asyncio
from collections.abc import Iterator
from contextlib import contextmanager
import json
import os
from pathlib import Path
import secrets
import select
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
# Reuse a fixture on restart, never adopt a pre-existing service directory.
_STATE = "reference-" + secrets.token_hex(12)


def _serve():
    import uvicorn
    from codex_rc.__main__ import ServiceServer, server_options, tcp_listeners
    from codex_rc.instance import instance_locks
    from codex_rc.message_limits import MessageLimits
    from codex_rc.passwords import hash_password
    from codex_rc.server.config import ServerConfig, initialize_private_directory
    from codex_rc.server.trusted_hosts import load_trusted_hosts
    from codex_rc.server.vault import CredentialVault, initialize_vault_key
    from codex_rc.server.web import create_app
    from fixture_tls import certificate

    class ReferenceServer(ServiceServer):
        async def startup(self, sockets=None):
            await super().startup(sockets)
            if self.started:
                # The parent's pipe closes on normal exit or if the runner dies.
                asyncio.get_running_loop().add_reader(sys.stdin, self.stop)
                print("ready", flush=True)

        def stop(self):
            asyncio.get_running_loop().remove_reader(sys.stdin)
            self.should_exit = True

    port, initial, dist, initial_password_policy, message_limits, policy = json.loads(sys.stdin.readline())
    state = Path.cwd()
    database = state / "central.sqlite3"
    frontend = Path(dist)
    pins = state.parent / "known_hosts"
    hosts = load_trusted_hosts(pins) if pins.exists() else {}
    if any(ip != "127.0.0.1" or number < 1024 for ip, number in hosts):
        raise ValueError("Expected only ephemeral loopback SSH fixtures")
    with instance_locks(database):
        if initial:
            certificate(state)
        origins = {f"https://127.0.0.1:{port}"}
        if policy["external_origin"]:
            # Declared only. No listener or test client leaves loopback.
            origins.add("https://outside.example.invalid")
        config = ServerConfig(
            database,
            initialize_private_directory(state),
            frozenset(origins),
            state / "tls.crt",
            state / "tls.key",
            frontend,
            port=port,
            initial_password_policy=initial_password_policy,
            remember_days=policy["remember_days"],
            public_registration=policy["public_registration"],
            message_limits=MessageLimits(**message_limits),
            ssh_direct_only=policy.get("ssh_direct_only", True),
            ssh_terminal_enabled=policy.get("ssh_terminal_enabled", False),
            ssh_hosts=hosts,
            ssh_user_known_hosts=state / "home" / ".ssh" / "known_hosts",
        )
        options = server_options(config)
        with tcp_listeners((config.host,), port, options["backlog"]) as listeners:
            app = create_app(config, require_bootstrap=not initial)
            if initial:
                app.state.repository.bootstrap_admin(
                    "admin", hash_password(initial), must_change_password=True
                )
                registry = app.state.services.registry
                CredentialVault(registry, initialize_vault_key(registry, state))
            ReferenceServer(uvicorn.Config(app, **options)).run(sockets=listeners)


@contextmanager
def start_python(
    directory: Path,
    port: int,
    dist: Path,
    *,
    initial_password_policy: str = "manual",
    message_limits: dict[str, int] | None = None,
    remember_days: int = 30,
    external_origin: bool = False,
    public_registration: bool = False,
    ssh_direct_only: bool = True,
    ssh_terminal_enabled: bool = False,
) -> Iterator[tuple[str, Path, Path]]:
    """Start a new fixture or restart it, loading only the supplied synthetic SSH pins."""
    if not 1024 <= port <= 65535:
        raise ValueError("Expected an explicit unprivileged port")
    if not (dist / "index.html").is_file():
        raise ValueError("Build the stock workbench before running the comparison")
    state = directory.resolve(strict=True) / _STATE
    initial = ""
    if not state.exists():
        state.mkdir(mode=0o700)
        for part in ("home", "codex", "tmp"):
            (state / part).mkdir(mode=0o700)
        initial = secrets.token_urlsafe(24)
    elif state.is_symlink() or not (state / "central.sqlite3").is_file():
        raise ValueError("Invalid Python fixture state")
    env = {
        "HOME": str(state / "home"),
        "CODEX_HOME": str(state / "codex"),
        "TMPDIR": str(state / "tmp"),
        "PATH": os.defpath,
        "PYTHONPATH": os.pathsep.join(str(ROOT / part) for part in ("backend", "scripts")),
    }
    # The offline builder's relocated interpreter links its own libpython and SQLite.
    # Derive the fixed path without inheriting any host loader settings.
    if sys.platform == "linux" and sys.base_prefix == "/opt/python":
        env["LD_LIBRARY_PATH"] = "/opt/python/lib:/opt/sqlite"
    cmd = [sys.executable, "-B", "-s", "-P", "-c", "from rust_diff_python import _serve; _serve()"]
    with subprocess.Popen(
        cmd,
        cwd=state,
        env=env,
        umask=0o077,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as process:
        try:
            process.stdin.write(
                json.dumps(
                    [
                        port,
                        initial,
                        str(dist.resolve()),
                        initial_password_policy,
                        message_limits or {},
                        dict(
                            remember_days=remember_days,
                            external_origin=external_origin,
                            public_registration=public_registration,
                            ssh_direct_only=ssh_direct_only,
                            ssh_terminal_enabled=ssh_terminal_enabled,
                        ),
                    ]
                ).encode()
                + b"\n"
            )
            process.stdin.flush()
            if not select.select([process.stdout], [], [], 30)[0] or process.stdout.readline() != b"ready\n":
                raise RuntimeError("Isolated Python service failed to start")
            yield initial, state / "tls.crt", state / "central.sqlite3"
        finally:
            process.stdin.close()
            try:
                process.wait(timeout=12)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
                raise
        if process.returncode:
            raise RuntimeError("Isolated Python service did not stop gracefully")
