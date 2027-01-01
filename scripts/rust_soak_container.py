"""Private offline Linux runner shared by the Rust load and package checks."""

from contextlib import contextmanager, nullcontext
import json
import os
from pathlib import Path
import secrets
import subprocess
import tempfile
from time import monotonic

from rust_soak_evidence import input_digests, require, verify

ROOT = Path(__file__).resolve().parents[1]
IMAGE = "codex-rc-rust-builder:1.101.0"


def node_modules():
    for directory in (ROOT / ".local/verify/src/frontend/node_modules", ROOT / "frontend/node_modules"):
        if (directory / "playwright/package.json").is_file():
            return directory
    raise RuntimeError("Missing isolated frontend dependencies")


def scratch_parent():
    parent = Path(os.environ["TMPDIR"]).resolve(strict=True)
    require(
        parent.is_dir() and not parent.is_relative_to("/tmp") and os.getuid() != 0 and __debug__,
        "Use a non-root account, assertions and private TMPDIR outside /tmp",
    )
    return parent


def mount(source, target, *, writable=False):
    mode = "" if writable else ",readonly"
    return ["--mount", f"type=bind,src={source.resolve(strict=True)},dst={target}{mode}"]


def worker(cmd, flags, *, timeout):
    name = "rc-probe-" + secrets.token_hex(12)
    try:
        return subprocess.run([*cmd, "--rm", "--name", name, *flags], stdout=subprocess.PIPE, timeout=timeout)
    except BaseException:
        # Killing the Docker client alone doesn't guarantee that its worker exited.
        subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=20)
        raise


@contextmanager
def isolated(args):
    with tempfile.TemporaryDirectory(dir=scratch_parent()) as tmp:
        root = Path(tmp)
        for name in ("home", "cache", "temp"):
            (root / name).mkdir(mode=0o700)
        uid, gid = os.getuid(), os.getgid()
        passwd = root / "passwd"
        passwd.write_text(
            f"fixture:x:{uid}:{gid}:fixture:/r/home:/bin/false\nnobody:x:65534:65534::/:/bin/false\n"
        )
        image = subprocess.check_output(
            ["docker", "image", "inspect", "--format", "{{.Id}}", IMAGE], text=True, timeout=15
        ).strip()
        cmd = [
            "docker",
            "run",
            "--pull=never",
            "--read-only",
            "--log-driver=none",
            "--user",
            f"{uid}:{gid}",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "-e",
            "TMPDIR=/r/temp",
            "-e",
            "TEMP=/r/temp",
            "-e",
            "TMP=/r/temp",
            "-e",
            "HOME=/r/home",
            "-e",
            "XDG_CACHE_HOME=/r/cache",
            "-e",
            "PYTHONPATH=/src/backend:/src/scripts:/deps",
            "-w",
            "/src",
            *mount(ROOT / ".venv/lib/python3.13/site-packages", "/deps"),
            *mount(ROOT / "scripts", "/src/scripts"),
            *mount(passwd, "/etc/passwd"),
        ]
        inputs = [
            *mount(args.binary, "/candidate"),
            *mount(args.dist, "/src/frontend/dist"),
            *mount(ROOT / "backend", "/src/backend"),
            *mount(root, "/r", writable=True),
        ]
        yield root, cmd, inputs, image


def launch(args, settings):
    os.umask(0o077)
    if Path("/.dockerenv").exists():
        from rust_soak import execute

        return execute(args, settings)
    with isolated(args) as (root, cmd, inputs, image):
        flags = []
        for name in (
            "seconds",
            "users",
            "threads",
            "interval",
            "slow_target_ms",
            "fault_interval",
            "restart_every",
        ):
            flags.extend(["--" + name.replace("_", "-"), str(getattr(args, name))])
        if args.after_baseline:
            inputs.extend(mount(args.after_baseline, "/baseline.json"))
            flags.extend(["--after-baseline", "/baseline.json"])
        output = root / "report.json"
        with args.result.open("xb") if args.result else nullcontext() as report:
            started = monotonic()
            child = worker(
                cmd,
                [
                    "--network",
                    "none",
                    *inputs,
                    image,
                    "python",
                    "-B",
                    "scripts/test_rust_soak.py",
                    "/candidate",
                    "--dist",
                    "frontend/dist",
                    "--result",
                    "/r/report.json",
                    *flags,
                ],
                timeout=args.seconds + 180,
            )
            if not output.is_file() or output.is_symlink():
                if report:
                    report.write(b'{"complete":false,"errors":["worker failed before measurement"]}\n')
                raise RuntimeError("No isolated run report")
            data = json.loads(output.read_bytes())
            if child.returncode:
                data["complete"] = False
            else:
                require(monotonic() - started >= data["elapsedSeconds"], "Impossible worker duration")
                build = data["observations"]["build"]
                expected = input_digests(args.binary, args.dist)
                require(all(build[k] == v for k, v in expected.items()), "Mounted inputs changed")
                verify(
                    data,
                    settings=settings,
                    build=build,
                    seconds=args.seconds,
                    baseline=json.loads(args.after_baseline.read_bytes()) if args.after_baseline else None,
                )
            if report:
                report.write(json.dumps(data, allow_nan=False, separators=(",", ":")).encode() + b"\n")
            require(child.returncode == 0, "Isolated Rust load failed")
            print(child.stdout.decode().strip())
