"""Recheck the first SIGINT after Rust advertises availability. Publish exit codes only."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from batch import BE, FE, INT, ROOT, read_pins
from evidence import checked_group, context
from prepare_matrix import extract
from scripts.build.common import digest, require

# Approval is specific to this exit probe, independent of the service suite selection.
MAIN = "315a1e8b986f4692015035fe19a591ed0c86f46a"
INPUTS = {
    "001": (
        MAIN,
        "dc3b2d55a05ae1e7d5e245beead5f465daf20618",
        "05ab68e4d84c279560b83102500e9aedc8f54a3a",
        "a14b173f17aa6afc86dbd262d41f6c1c9be13172",
    ),
    "007": (
        MAIN,
        "cae2643a52434faa51f41bb3566dc2fc7e86dab3",
        "b302558d2a668e7209625077e6f33e460dc6140b",
        "cae67a44a2238d12250091ce47b6742708e9ff64",
    ),
    "017": (
        "e1f4650e88d3329a648770afbcdfcc199861134f",
        "7802d126bc4c418950787b0ab89d5c56583c3d36",
        "622b30619b1193ba8b018ed0fb907b541629dc52",
        "5a19f17baa989e5dce0e5634b21aaaee551f1067",
    ),
}
FIXTURE = "4973d74f446cd16a4303816d8f36c72f348cff9de1247331dd2fae342a603936"
HELPERS = (
    "fixture_tls",
    "rust_cli",
    "rust_contract",
    "rust_diff",
    "rust_diff_python",
    "rust_fixture",
    "rust_stubs",
)
HELPERS_SHA = "07920f02370b4fe98e0cac4f25f6b537da2e23d15203c5514c14d7b3d42beb00"


def review(pins):
    require(
        (pins["main"], pins[BE], pins[FE], pins[INT]) in INPUTS.values(),
        "Review changed exit probe sources first",
    )


def setup(lab, pins):
    extract(ROOT, pins["main"], lab, ("backend", "tests"))
    extract(ROOT, pins[BE], lab, ("scripts",))
    script = lab / "scripts/test_rust_service_exit.py"
    require(digest(script) == FIXTURE, "Review shutdown script")
    helpers = "".join(name + " " + digest(script.with_name(name + ".py")) + "\n" for name in HELPERS)
    require(sha256(helpers.encode()).hexdigest() == HELPERS_SHA, "Review shutdown helpers")
    original = script.read_text()
    check = 'check(process.wait(timeout=5) == 0, "service did not exit cleanly")'
    require(original.count(check) == 1, "Unknown status check")
    script.write_text(
        original.replace(
            check,
            """status = process.wait(timeout=5)
        print("exit", int(stop), status, flush=True)
        check(status == 0, "service did not exit cleanly")""",
        )
    )


def trial(lab, program):
    cmd = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid"]
    for p in ("/bin", "/usr", "/lib", "/lib64", "/etc", sys.prefix):
        cmd.extend(["--ro-bind", p, p])
    cmd.extend(
        [
            "--ro-bind",
            lab,
            "/lab",
            "--ro-bind",
            program,
            "/binrc",
            "--tmpfs",
            "/etc/ssh",
            "--tmpfs",
            "/tmp",
            "--dev",
            "/dev",
            "--proc",
            "/proc",
            "--chdir",
            "/lab",
            "--",
            sys.executable,
            "-B",
            "scripts/test_rust_service_exit.py",
            "/binrc",
            "--dist",
            "/lab",
        ]
    )
    env = dict(
        PATH="/usr/bin:/bin", HOME="/tmp", TMPDIR="/tmp", LANG="C.UTF-8", PYTHONPATH="backend:tests:scripts"
    )
    proc = subprocess.run(cmd, env=env, capture_output=True, stdin=subprocess.DEVNULL, timeout=85)
    return parse(proc.returncode, proc.stdout)


def parse(returncode, output):
    exits = {}
    for line in output.decode().splitlines():
        if line.startswith("exit "):
            _, sig, code = line.split()
            require(sig in ("2", "15") and sig not in exits, "Unexpected signal")
            exits[sig] = int(code)
    require(tuple(exits) == (("2",) if exits.get("2") else ("2", "15")), "Unexpected shutdown sequence")
    require(bool(returncode) == any(exits.values()), "Different failure needs separate investigation")
    return dict(firstSigint=exits["2"], restartedSigterm=exits.get("15"), passed=returncode == 0)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("pins", type=Path)
    p.add_argument("matrix", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--count", type=int, choices=range(1, 41), default=20)
    a = p.parse_args()
    os.umask(0o077)
    require(
        __debug__ and sys.platform == "linux" and os.geteuid() and sys.prefix != sys.base_prefix,
        "Run unprivileged in an isolated venv",
    )
    pins = read_pins(a.pins)
    review(pins)
    matrix = a.matrix.absolute()
    src = context(matrix, pins)
    programs = {g: checked_group(matrix, src, g) for g in "CD"}
    failed = 0
    with TemporaryDirectory() as tmp, a.output.open("x") as file:
        lab = Path(tmp)
        setup(lab, pins)
        for i in range(1, a.count + 1):
            for g, (dest, record) in programs.items():
                binary = dest / "backend/codex-rc"
                require(digest(binary) == record["binarySha256"], "Candidate changed")
                row = trial(lab, binary)
                failed += int(not row["passed"])
                row.update(group=g, ordinal=i, run=record["run"], batch=src[0]["batch"], fixture=FIXTURE)
                print(json.dumps(row, sort_keys=True), file=file, flush=True)
    print("Attempts", a.count * 2, "failed", failed)
    return int(bool(failed))


if __name__ == "__main__":
    sys.exit(main())
