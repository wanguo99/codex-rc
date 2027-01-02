"""025 C/D BASE-12 update polling on loopback with disposable managed-update mailboxes."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from ab024_seen import PINS as REFERENCE_PINS, stage
from batch import BE, FE, ROOT, git, require, read_pins
from evidence import checked_group, context
from h108_025 import inputs
from scripts.build.artifacts import manifest
from scripts.build.common import digest, read

SCRIPTS = {
    "test_rust_update_polling.py": "6d87afc08c0d01fa1b49178a4d688b424b303fe6ea7dffd6023edb58d035ca4a",
    "rust_update_polling.mjs": "31a647878cd3573cdb85623bfedda6ee0bd070cfa381b4466959db7377948da6",
    "test_rust_update_flows.py": "9610228a7f49780bf726e79aa85213f1741791a64fcfc61ee6de1661433926f1",
    "test_rust_update_access.py": "54651ac07083776bc12c1c8fd950285febb0231a5bfcd36620eed02261124498",
    "test_rust_notice.py": "5c0889068e18520b59631639b6b5e7065c1534c404d712b60b24a433fb7dfd14",
}
COUNTS = {
    "cadence": (14, 1),
    "manual": (9, 2),
    "access": (5, 0),
    "network": (1, 0),
    "restart": (1, 0),
    "planned": (1, 0),
    "expired": (1, 0),
    "revoked": (1, 0),
}
MODES = {"default": tuple(COUNTS), "offline": tuple(COUNTS)[4:]}
PERIODS = {
    "cadence": [300000, 500, 500, 500, 1200, 1200, 3000, 3000, 1200, 1200, 1200, 1200, 300000],
    "manual": [300000, 300000, 500, 500, 500, 3000, 3000, 300000],
    "access": [300000, 30000, 300000],
}
NOTICES = {
    "network": ["network", None],
    "restart": ["restart", "restored", None],
    "planned": ["update", "restored", None],
    "expired": ["update", "network", None],
}
# Enter the original single-worker function directly. Its CLI otherwise launches Docker.
WORKER = """
from pathlib import Path
from types import SimpleNamespace
import os, sys
import test_rust_update_polling as suite
assert sys.argv[1] in ('default','offline')
reference=sys.argv[2]=='python-source'
assert not reference or sys.argv[1]=='offline'
assert not Path('/run/systemd').exists() and not os.access('/usr/bin/systemctl',os.X_OK)
offline=sys.argv[1]=='offline'
cases=[k for k in suite.CASES if k in suite.SWITCH] if offline else None
raise SystemExit(suite.run_cases(SimpleNamespace(binary=Path('/candidate'),dist=Path('frontend/dist'),
    python_only=reference,candidate_only=not reference,case=cases,offline_recheck=offline)))
"""


def sandbox(src, out, mode, reference=False):
    command = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid"]
    for path in ("/bin", "/usr", "/lib", "/lib64", "/etc", sys.prefix):
        command.extend(["--ro-bind", path, path])
    for name in ("/usr/bin/systemctl", "/bin/systemctl"):
        command.extend(["--ro-bind", src / "disabled", name])
    env = dict(
        PATH="/usr/bin:/bin",
        HOME="/r/home",
        TMPDIR="/r",
        LANG="C.UTF-8",
        CODEX_RC_UPDATE_CHECKS="0",
        PYTHONPATH="/src/backend:/src/tests:/src/scripts",
        PYTHONDONTWRITEBYTECODE="1",
        PLAYWRIGHT_BROWSERS_PATH="/browser",
    )
    with TemporaryDirectory(dir=out) as work:
        (Path(work) / "home").mkdir(mode=0o700)
        command.extend(
            [
                "--tmpfs",
                "/etc/ssh",
                "--tmpfs",
                "/tmp",
                "--dev",
                "/dev",
                "--proc",
                "/proc",
                "--ro-bind",
                src,
                "/src",
                "--ro-bind",
                src / ("disabled" if reference else "candidate"),
                "/candidate",
                "--ro-bind",
                src / "frontend/dist",
                "/dist",
                "--ro-bind",
                Path.home() / ".cache/ms-playwright",
                "/browser",
                "--bind",
                work,
                "/r",
            ]
        )
        engine = "python-source" if reference else "rust"
        command.extend(["--chdir", "/src", "--", sys.executable, "-B", "-c", WORKER, mode, engine])
        with (out / (mode + ".out")).open("xb") as stdout, (out / (mode + ".err")).open("xb") as stderr:
            return subprocess.run(
                command,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=stdout,
                stderr=stderr,
                timeout=120 * len(MODES[mode]) + 40,
            ).returncode


def verify(text, code, mode, web, binary):
    lines = text.splitlines()
    label = "Rust" if binary else "Python"
    header = f"{label} dist.sha256={web}" + (f" binary.sha256={binary}" if binary else "")
    require(lines and lines[0] == header, "Different worker inputs")
    rows = {}
    for line in lines[1:]:
        if line.startswith(f"PASS {label} "):
            _, _, name, feature, body = line.split(" ", 4)
            case = name.split("/")[0]
            require(
                name == case + ("/offline-recheck" if mode == "offline" else "")
                and case in MODES[mode]
                and case not in rows,
                "Wrong controls",
            )
            row = json.loads(body)
            expect = "F24-020" if case in PERIODS else "F24-021"
            if case in ("cadence", "manual"):
                expect += ",F24-132(browser-only)"
            require(
                feature == expect
                and (row["gets"], row["posts"]) == COUNTS[case]
                and row["jobs"] == int(case in ("cadence", "manual"))
                and row["periods"] == PERIODS.get(case, [])
                and row.get("states") == NOTICES.get(case)
                and row["eventStreams"][0] == 1
                and row["eventStreams"][-1] == int(case not in ("access", "revoked")),
                "Unexpected updates, notices or streams",
            )
            if case in MODES["offline"]:
                require(
                    row["observer"] == {"notices": int(case != "restart"), "code": 1012}
                    and row["closes"] == [1008 if case == "revoked" else 1012],
                    "Unexpected observer or browser close",
                )
            if mode == "offline":
                require(
                    dict(
                        stage="offline H027 on foreground check",
                        status="failed",
                        failure="net::ERR_CONNECTION_REFUSED",
                    )
                    in row["identity"][:-1]
                    and row["identity"][-1] == dict(stage="explicit H027 after private restart", status=200),
                    "Missing explicit login check",
                )
            rows[case] = row
    return code == 0 and tuple(rows) == MODES[mode] and len(lines) == 1 + len(rows)


def run(args):
    require(os.geteuid() and __debug__ and sys.prefix != sys.base_prefix, "Use private non-root Python")
    if not args.read:
        require(
            args.deps
            and args.output.is_relative_to(ROOT / ".local")
            and not args.output.is_relative_to(args.matrix),
            "Use fresh private scratch",
        )
        args.output.mkdir(mode=0o700)
    expected = {}
    groups = ("python-B",) if args.reference else ("C", "D")
    for i, group in enumerate(groups):
        pins, target, proof = inputs(args.matrix, "D" if args.reference else group)
        if args.reference:
            require(
                digest(REFERENCE_PINS) == "d63eec4600697ddbd452815a096af46e4384bf15d022c1137f3ec7d4d71cc977",
                "Wrong reference",
            )
            source = read_pins(REFERENCE_PINS)
            frame = context(args.reference, source)
            target, reference = checked_group(args.reference, frame, "B")
            require(
                pins["main"] == source["main"]
                and pins[FE] == source[FE]
                and reference == read(ROOT / "docs/acceptance/024/matrix.json")["groups"]["B"]
                and reference["frontendSha256"] == proof["frontendSha256"],
                "Python source or Web differs",
            )
        binary = None if args.reference else proof["binarySha256"]
        tree = pins["main"] + ":frontend" if group == "C" else pins[FE] + ":rust-frontend"
        src = args.output / group / "src"
        if not args.read:
            stage(src, target, args.deps[1 if args.reference else i], tree, pins["main"], pins[BE])
            if binary:
                shutil.copyfile(target / "backend/codex-rc", src / "candidate")
                (src / "candidate").chmod(0o500)
            (src / "disabled").touch(mode=0o400)
        require(
            manifest(src / "frontend/dist")["sha256"] == proof["frontendSha256"]
            and (digest(src / "candidate") == binary if binary else not (src / "candidate").exists()),
            "Wrong candidate",
        )
        for name, sha in SCRIPTS.items():
            script = src / "scripts" / name
            require(
                digest(script) == sha
                and script.read_bytes() == git(ROOT, "show", pins[BE] + ":scripts/" + name),
                "Changed BASE-12 fixture",
            )
        expected[group] = dict(backend=pins[BE], binary=binary, web=proof["frontendSha256"])
        if args.reference:
            expected[group] = dict(
                python=pins["main"], fixture=pins[BE], binary=None, web=proof["frontendSha256"]
            )

    def exercise(job):
        group, mode = job
        out = args.output / group
        result = out / (mode + ".json")
        log = out / (mode + ".out")
        errors = out / (mode + ".err")
        meta = dict(**expected[group], group=group, mode=mode)
        if not args.read:
            code = sandbox(out / "src", out, mode, bool(args.reference))
            with result.open("x") as stream:
                json.dump(dict(**meta, exit=code, log=digest(log), errors=digest(errors)), stream)
        row = read(result)
        require(
            row == dict(**meta, exit=row["exit"], log=digest(log), errors=digest(errors)),
            "Changed observation",
        )
        ok = (
            verify(log.read_text(), row["exit"], mode, meta["web"], meta["binary"])
            and not errors.stat().st_size
        )
        print(group, mode, row["exit"], "pass" if ok else "review", flush=True)
        return ok

    with ThreadPoolExecutor(max_workers=4) as pool:
        modes = ("offline",) if args.reference else MODES
        outcomes = list(pool.map(exercise, [(g, m) for g in groups for m in modes]))
    return int(not all(outcomes))


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--read", action="store_true")
    cli.add_argument("--reference", type=Path, help="024 pair for Python source + B dist control only")
    cli.add_argument("--deps", type=Path, nargs=2, metavar=("C", "D"))
    args = cli.parse_args()
    args.matrix = args.matrix.resolve(strict=True)
    if args.reference:
        args.reference = args.reference.resolve(strict=True)
    args.output = args.output.resolve()
    raise SystemExit(run(args))
