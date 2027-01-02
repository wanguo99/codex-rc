"""Run only the 019 isolated Linux single-file Python checks against synthetic SSH."""

import asyncio
from contextlib import contextmanager
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from codex_rc.config_file import configuration_environment
from codex_rc.portable import _prepare_instance
from reconcile_state import python_service
from rollback_probe import profile
from rust_cli import free_port
from rust_contract import finish
from rust_diff import private_environment
import test_rust_fleet_diagnostics as diagnostic
import test_rust_pending_revisions as held
import test_rust_project_boundary as project
import test_rust_workspace_frames as workspace


@contextmanager
def packaged(home, port, dist, *, message_limits=None):
    """Use the same fixture login, state, limits and SSH pins with a real single-file server."""
    assert port > 1024 and port not in (6202, 7002, 8001)
    assert dist is None and (home / "known_hosts").is_file()
    state = home / "state"
    state.mkdir(mode=0o700)
    config = profile(home, "state", port)
    if message_limits is not None:
        assert message_limits == {"project_file_bytes": project.CAP} and project.CAP == 4096
        with config.open("a") as stream:
            stream.write(f"max_project_file_bytes={project.CAP}\n")
    secret = []
    with configuration_environment(config):
        _prepare_instance(state, True, initial_password=secret.append)
    assert len(secret) == 1
    with python_service(config):
        yield secret.pop(), state / "tls.crt", state / "central.sqlite3"
    print("INT packaged", flush=True)


def run(case):
    if case in ("H091", "H101"):
        module = held if case == "H091" else project
        with (
            TemporaryDirectory() as name,
            private_environment(Path(name)),
            patch.object(module, "start_python", packaged),
        ):
            asyncio.run(module.run(Path(name), None, None))
    else:
        assert case == "H029"
        for mode in ("account", "anonymous", "api_key"):
            with (
                TemporaryDirectory() as name,
                private_environment(Path(name)),
                patch.object(workspace, "start_python", packaged),
            ):
                home = Path(name)
                (home / "known_hosts").touch(mode=0o600)
                asyncio.run(diagnostic.overlap(home, None, None, free_port(), mode=mode))
                print("INT H029", mode, flush=True)
    finish()


if __name__ == "__main__":
    if (
        not __debug__
        or sys.argv[1:] not in (["A"], ["B"])
        or Path.cwd() != Path("/lab")
        or not (Path("/rc") / sys.argv[1]).is_file()
    ):
        raise SystemExit("Use target_019_service_packages.py")
    run(Path(__file__).stem)
