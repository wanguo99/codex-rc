"""Repeat the 018 resource controls on actual A/B single-file programs."""

import argparse
import asyncio
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import shutil
import socket
import sys
from tempfile import TemporaryDirectory


def inside(group):
    from codex_rc.config_file import configuration_environment
    from codex_rc.portable import _prepare_instance
    from reconcile_state import python_service
    import runtime_pair

    assert {n for _, n in socket.if_nameindex()} == {"lo"} and (Path("/rc") / group).is_file()
    with TemporaryDirectory() as home:
        root = Path(home)
        assert root.parent == Path("/r")
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
        assert port > 1024 and port not in (7002, 6202, 8001)
        profile = root / "config.toml"
        profile.write_text(f"port={port}\nconfig_dir='state'\nssh_direct_only=true\n")
        state = root / "state"
        state.mkdir(mode=0o700)
        with configuration_environment(profile), redirect_stdout(StringIO()):
            _prepare_instance(state, True, initial_password=lambda unused: None)
        rows = Path("/r/asset.jsonl")
        assert not rows.exists()
        try:
            with python_service(profile):
                asyncio.run(
                    runtime_pair.probe("python", port, state / "tls.crt", None, "asset_origin_pair.mjs")
                )
        finally:
            if rows.is_file():
                for line in rows.read_text().splitlines():
                    print("OBS", line, flush=True)


def tools():
    import asset_origin as driver
    from scripts.build.common import digest, require

    launcher = Path(__file__).with_name("reconcile_state.py")
    require(
        digest(launcher) == "868d4ed84a4f5bcf69209193f39e0b24112a75182c93ad6d5b079bd4acff7528",
        "Review changed startup",
    )
    return driver.tools() | {Path(__file__).name: digest(Path(__file__)), launcher.name: digest(launcher)}


def install(temp, matrix, target, pins, group, proof):
    import asset_origin as driver

    src = driver.install(temp, matrix, target, pins, group, proof)
    shutil.copyfile(Path(__file__), src / "restart_018_probe.py")
    launcher = Path(__file__).with_name("reconcile_state.py").read_text()
    with (src / "reconcile_state.py").open("x") as out:
        out.write(launcher.replace('["/rc/A", "-c", config]', f'["/rc/{group}", "-c", config]'))
    return src


if __name__ == "__main__":
    if (
        Path.cwd() == Path("/lab")
        and sys.argv[1:] in (["A", "origin", "both"], ["B", "origin", "both"])
        and __debug__
    ):
        inside(sys.argv[1])
    else:
        from candidate_controls import bound
        import asset_origin as driver

        p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
        p.add_argument("matrix", type=Path)
        p.add_argument("output", type=Path)
        p.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
        a = p.parse_args()
        run = bound(driver.run, install=install, tools=tools)
        raise SystemExit(
            run(a.matrix.resolve(strict=True), a.output.absolute(), a.browsers.resolve(strict=True))
        )
