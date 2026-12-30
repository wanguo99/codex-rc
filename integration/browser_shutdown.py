"""010 B only. Keep the failed second Devtool run and two isolated Chromium controls separate."""

import argparse
from datetime import datetime, timezone
from functools import partial
from hashlib import sha256
from importlib.metadata import version
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from batch import FE, ROOT, git, require
from candidate_controls import assembly, bound, fixed
import engineering as eng
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from verify_matrix import checked, expect
from web_lab import run_browser

PUBLIC = ROOT / "docs/acceptance/010"
FIRST = PUBLIC / "engineering-B.json"
SECOND = PUBLIC / "engineering-B-repeat.json"
FIRST_SHA = "6c5276d038959b17d00e925fb84d30b05dde3b0cc457f58ffadf639a89e89c8a"
LOG_SHA = "87fec411b0ae72556d9bb936fdb7fd239e697adc7d7c7f3326a00556e99f0140"
RUN = "20261230T034400Z-8725904990b145e5b6e7ac32f6627613"
BATCH = "243826016686458f861bf55e6d694848"
SERVER = {"uvicorn": "0.55.0", "websockets": "15.0.1"}
TOOLS = {
    "engineering.py": "7606539ab88cda8a7e27043eb1598648d8d82bd4b752f7a43be958f982cc24fe",
    "web_lab.py": "91d6c06280442dbf0e9a5dee1adaa2f03663eb402dacc13f26547cb2214646f9",
    "candidate_controls.py": "84a7cde18b419ff84625ae752c958f9873a1b0273e2b85f95b694b0286b3a4e1",
}
PYTHON = (
    "scripts/test-shared-login.py",
    "scripts/build/web-tests.sh",
    "tests/terminal_browser.py",
    "tests/test_transport.py",
)
WEB = (
    "rust-frontend/package-lock.json",
    "rust-frontend/tests/fixture-browser.mjs",
    "rust-frontend/tests/shared-login-https.mjs",
    "rust-frontend/tests/terminal-https.mjs",
)
STAGE = """
import json, socket, sys
from pathlib import Path
assert {dev for _, dev in socket.if_nameindex()} == {"lo"}
sys.path.insert(0, "integration")
from web_lab import setup_web
temp, matrix, target = map(Path, sys.argv[1:4])
setup_web(temp / "stage", matrix, json.loads(sys.argv[4]), target, "B")
"""


def sources():
    pins, pub = fixed("010")
    require(digest(FIRST) == FIRST_SHA, "Review the original B failure")
    require(all(digest(Path(__file__).with_name(k)) == v for k, v in TOOLS.items()), "Changed drivers")
    files = {
        name: sha256(git(ROOT, "show", pins["main" if name in PYTHON else FE] + ":" + name)).hexdigest()
        for name in PYTHON + WEB
    }
    return pins, pub, files


def fixtures(root, files):
    for name, expected in files.items():
        path = root / name
        require(path == path.resolve() and digest(path) == expected, "Changed fixture")


def stage(temp, target, matrix, pins):
    # Both the offline dependency installation and the browser run have their own network namespace.
    cmd = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid"]
    for path in ("/bin", "/usr", "/lib", "/lib64", "/etc", ROOT, matrix, Path(sys.prefix)):
        cmd.extend(["--ro-bind", path, path])
    cmd += ["--tmpfs", "/etc/ssh", "--tmpfs", "/tmp", "--proc", "/proc", "--dev", "/dev"]
    cmd += ["--bind", temp, temp, "--chdir", ROOT, "--", sys.executable, "-EsB", "-c", STAGE]
    with (temp.parent / "prepare.log").open("xb") as log:
        subprocess.run(
            [*cmd, temp, matrix, target, json.dumps(pins)],
            check=True,
            env=dict(PATH="/usr/bin:/bin", HOME="/tmp", TMPDIR="/tmp", LANG="C.UTF-8"),
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    src = temp / "stage/src"
    (src / "frontend").rename(src / "rust-frontend")
    return src


def run(matrix, output, browsers):
    os.umask(0o077)
    require(
        os.geteuid() and __debug__ and sys.prefix != sys.base_prefix, "Use the reviewed unprivileged venv"
    )
    matrix, browsers, output = matrix.absolute(), browsers.absolute(), output.absolute()
    require(
        all(p == p.resolve() for p in (matrix, browsers, output))
        and not any(output.is_relative_to(p) for p in (matrix, browsers, ROOT, Path(sys.prefix)))
        and browsers.is_dir()
        and output.parent.stat().st_mode & 0o077 == 0,
        "Use a private unlinked parent outside the inputs",
    )
    pins, pub, files = sources()
    actual, _, groups = assembly("010", matrix, ["B"])
    target, proof = groups["B"]
    require(actual == pins and proof == pub["groups"]["B"], "Different assembly")
    versions = {k: version(k) for k in ("uvicorn", "websockets")}
    require(versions == SERVER, "Use the reviewed server libraries")
    output.mkdir(mode=0o700)
    command = [
        "/usr/bin/env",
        "RC_TEST_FRONTEND=rust-frontend",
        "WEB_VARIANT=rust-frontend",
        "BACKEND_VARIANT=backend",
        "RC_TIMELINE_HEAP=1",
        "PYTHONPATH=backend",
        sys.executable,
        "-B",
        "-W",
        "error",
        "scripts/test-shared-login.py",
        "--terminal",
    ]
    failed = False
    for number in (1, 2):
        trial = output / f"trial-{number}"
        trial.mkdir(mode=0o700)
        with TemporaryDirectory(dir=trial) as tmp:
            src = stage(Path(tmp), target, matrix, pins)
            fixtures(src, files)
            web = manifest(src / "rust-frontend/dist")
            require(
                web["sha256"] == proof["frontendSha256"] and len(web["files"]) == proof["frontendFiles"],
                "Web mismatch",
            )
            started = datetime.now(timezone.utc).isoformat()
            result = run_browser(src, browsers, trial, "chromium", "shared", command)
            finished = datetime.now(timezone.utc).isoformat()
            fixtures(src, files)
            require(manifest(src / "rust-frontend/dist") == web, "Web changed")
            with (trial / "receipt.json").open("x") as out:
                json.dump(
                    dict(
                        trial=number,
                        started=started,
                        finished=finished,
                        exit=result.returncode,
                        sha256=digest(trial / "shared.log"),
                        matrix=pub["batch"],
                        run=proof["run"],
                        web=web["sha256"],
                        files=files,
                        packages=versions,
                    ),
                    out,
                    sort_keys=True,
                )
            print("trial", number, "exit", result.returncode, flush=True)
            failed |= result.returncode != 0
    require((pins, pub, files) == sources(), "Inputs changed")
    return int(failed)


NPM = (
    "format:check quality:types test:http test:recovery test:runtime quality:architecture test:matrix "
    "test:build-dependencies test:domain test:session-list test:interactions test:auth-coordinator "
    "test:auth-inventory test:assets test:fixture-assets quality:budget test:performance-limits "
    "quality:performance test:timeline test:interaction-performance test:interaction-latency test:accessibility "
    "test:breakpoints test:rail-focus test:settings-accessibility test:workspace-resources test:workspace-boundaries"
).split()
EARLY = {
    "test:http": 16,
    "test:recovery": 17,
    "test:runtime": 60,
    "quality:architecture": 11,
    "test:build-dependencies": 6,
    "test:domain": 67,
    "test:session-list": 289,
    "test:interactions": 131,
    "test:auth-coordinator": 11,
    "test:assets": 12,
    "test:fixture-assets": 3,
    "test:performance-limits": 8,
}
TAPS = {
    "operations": 110,
    "conversation": 60,
    "tasks": 68,
    "task-review": 28,
    "usage": 24,
    "delta": 16,
    "review": 34,
    "fe13": 375,
}
NOT_RUN = ["probe-browser-receipts", "pair_probe", "workspace-domains", "browser"]
CLOSING = "websockets.exceptions.InvalidState: connection is closing"


def passing(text, count):
    result = eng.tap(text)
    numbers = [int(n) for n in re.findall(r"^ok (\d+) - ", text, re.M)]
    require(
        result["pass"] == result["tests"] == count and numbers == list(range(1, count + 1)), "Incomplete TAP"
    )
    return result


def prefix(text):
    # Verify the prefix against web-tests.sh, including non-archived npm tests. No task text is exported.
    start = text.index("\nRan 5 tests in ")
    section = text[start:]
    units = [int(n) for n in re.findall(r"^Ran (\d+) tests? in [\d.]+s\n\nOK$", section, re.M)]
    require(units == [5, 9, 33, 152, 1], "Python prefix or pair_legacy changed")
    sections = re.split(r"^> codex-rc-web@0\.0\.5 ([a-z0-9:-]+)$", section, flags=re.M)
    require(sections[1::2] == NPM + ["test:" + k for k in TAPS], "Unexpected Web task sequence")
    for name, block in zip(sections[1::2], sections[2::2], strict=True):
        if name in EARLY:
            passing(block, EARLY[name])
        elif name in NPM:
            require("# tests " not in block, "Review new inline TAP")
    require(re.search(r"^Ran 1 test in [\d.]+s\n\nOK\nchromium PASS ", sections[-1], re.M), "pair_legacy")
    return dict(
        obs03=units[0],
        fe13LabAndAssets=units[1],
        npm=NPM,
        inlineTap=EARLY,
        matrixPython=units[2:4],
        pairLegacy=units[-1],
    )


def chromium(lines):
    require(len(lines) == 3, "Incomplete or extra browser output")
    login = re.fullmatch(
        r"chromium PASS HTTPS simultaneous login, reload and logout \[ (200|409), (409|200) \]", lines[0]
    )
    ready = re.fullmatch(r"chromium terminal click to ready \(ms\) (\d+)", lines[1])
    require(
        login
        and sorted(login.groups()) == ["200", "409"]
        and ready
        and lines[2] == "chromium PASS HTTPS WSS SSH PTY echo, reopen and server logout",
        "Chromium did not complete",
    )
    return dict(
        loginCodes=list(map(int, login.groups())), terminalReadyMs=int(ready[1]), terminalNodePass=True
    )


def failure(text):
    lines = text.splitlines()
    require(
        len(lines) == 9309 and lines[-2:] == ["Build command failed with status 1", "test-frontend: exit 1"],
        "Unexpected exit",
    )
    errors = [
        n
        for n, s in enumerate(lines, 1)
        if re.match(r"^((ERROR: +)?Traceback|ERROR|FAILED|not ok|FAIL[: ])", s)
    ]
    require(errors == [9196, 9229, 9246, 9274], "Unexpected first error")
    frames = {
        9206: ("terminal_browser", 52, "verify"),
        9211: ("test-shared-login", 61, "serve"),
        9217: ("server", 292, "shutdown"),
        9220: ("websockets_sansio_impl", 181, "shutdown"),
        9223: ("protocol", 380, "send_close"),
        9230: ("web", 99, "lifespan"),
        9252: ("web", 84, "lifespan"),
        9262: ("operation_recovery", 174, "reconcile"),
        9264: ("operation_recovery", 117, "candidates"),
        9269: ("repository", 437, "db"),
        9275: ("test-shared-login", 111, "<module>"),
        9304: ("protocol", 380, "send_close"),
    }
    for n, (name, line, fn) in frames.items():
        require(lines[n - 1].endswith(f'/{name}.py", line {line}, in {fn}'), "Unexpected cleanup stack")
    require(
        lines[9224] == lines[9305] == CLOSING
        and lines[9241] == "asyncio.exceptions.CancelledError"
        and lines[9271] == "sqlite3.OperationalError: unable to open database file",
        "Different failure chain",
    )
    return dict(
        **chromium(lines[9192:9195]),
        pythonAfterServe="not-run",
        firstTraceLine=errors[0],
        shutdownInvalidState=9225,
        lifespanCancelled=9242,
        sqliteOperationalError=9272,
        finalInvalidState=9306,
    )


def failed_web(archive, stamp, group, batch, *, log, expected):
    require(group == "B" and batch == expected and stamp["run"] == RUN, "Wrong B repeat")
    raw = log.read_bytes()
    require(log.resolve() == log and sha256(raw).hexdigest() == LOG_SHA, "Different engineering log")
    text = raw.decode()
    status = expect(
        checked(archive / "test-frontend.json"),
        **stamp,
        task="test-frontend",
        status="failed",
        error="CalledProcessError",
        exitCode=1,
    )
    require(not any(archive.glob("test-backend*")), "Backend not part of this run")
    folder = archive / "test-frontend"
    names = {"audit.json"} | {name + ".tap" for name in TAPS}
    require(
        {f.name for f in folder.iterdir()} == names
        and all((folder / n).resolve() == folder / n for n in names),
        "Wrong Web outputs",
    )
    expect(checked(folder / "audit.json"), attempts=1, status="verified", scanner="npm")
    taps = {}
    for name, count in TAPS.items():
        block = (folder / (name + ".tap")).read_text()
        require(text.count("\n" + block.strip() + "\n") == 1, "TAP transcript not in this run")
        taps[name] = passing(block, count)
    return dict(
        status="failed",
        seconds=status["seconds"],
        exit=1,
        reports={n: digest(folder / n) for n in names},
        tap=taps,
        prefix=prefix(text),
        sharedLogin=failure(text),
        notRun=NOT_RUN,
        logSha256=LOG_SHA,
    )


def controls(private, pub, files):
    require(
        {p.name for p in private.iterdir()} == {"trial-1", "trial-2"}, "Expected two independent controls"
    )
    result = []
    previous = None
    proof = pub["groups"]["B"]
    for n in (1, 2):
        folder = private / f"trial-{n}"
        log = folder / "shared.log"
        require(log.resolve() == log, "Linked output")
        row = expect(
            checked(folder / "receipt.json"),
            matrix=pub["batch"],
            run=proof["run"],
            web=proof["frontendSha256"],
            trial=n,
            files=files,
            packages=SERVER,
            exit=0,
            sha256=digest(log),
        )
        a, b = (datetime.fromisoformat(row[k]) for k in ("started", "finished"))
        require(
            a.tzinfo == b.tzinfo == timezone.utc and a < b and (not previous or previous < a),
            "Overlapping controls",
        )
        previous = b
        result.append(
            dict(
                trial=n,
                started=a.isoformat(),
                finished=b.isoformat(),
                exit=row["exit"],
                sha256=row["sha256"],
                **chromium(log.read_text().splitlines()),
                pythonAfterServe="passed",
            )
        )
    return dict(
        mode="isolated-python-source", matrixRun=proof["run"], packages=row["packages"], trials=result
    )


def collect(root, log, matrix, private):
    pins, pub, files = sources()
    actual, versions, _ = assembly("010", matrix, ["B"])
    require(actual == pins and checked(root / "versions.json")["batch"] == BATCH, "Unexpected repeat batch")
    fixtures(root, files)
    lock = root / "requirements.lock"
    require(
        digest(lock) == versions["locks"]["requirements.lock"]
        and all(f"{k}=={v}" in lock.read_text().splitlines() for k, v in SERVER.items()),
        "Server lock mismatch",
    )
    callback = partial(failed_web, log=log, expected=pub["batch"])
    record = bound(eng.result, failed_web=callback)(
        root, pins, "B", pub, versions, failed_frontend=True, failed_python_tests=False, incomplete=False
    )
    first = checked(FIRST)
    expect(first, group="B", matrix=pub["batch"])
    require(
        record["run"] == RUN != first["run"]
        and record["batch"] == BATCH != first["batch"]
        and record["sameBinary"]
        and first["suites"]["frontend"]["tap"]["fe13"]["failedTests"] == [319],
        "Keep the first FE13 failure and repeat independent",
    )
    for field in ("profile", "frontendFiles", "frontendSha256", "binarySha256", "image"):
        require(record[field] == first[field] == pub["groups"]["B"][field], "Build mismatch")
    return dict(
        **record,
        number="010",
        issue="INT-057",
        sources=pins,
        matrixSha256=digest(PUBLIC / "matrix.json"),
        fixtures=files,
        requirementsLock=digest(lock),
        first=dict(run=first["run"], sha256=FIRST_SHA, issue="INT-056"),
        controls=controls(private, pub, files),
        collector=digest(Path(__file__)),
        tools=TOOLS,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    subs = p.add_subparsers(dest="mode", required=True)
    for mode in ("run", "collect"):
        sub = subs.add_parser(mode, allow_abbrev=False)
        sub.add_argument("matrix", type=Path)
        sub.add_argument("controls", type=Path)
        if mode == "collect":
            sub.add_argument("repeat", type=Path)
            sub.add_argument("log", type=Path)
            sub.add_argument("--publish", action="store_true")
    a = p.parse_args()
    if a.mode == "run":
        return run(a.matrix, a.controls, Path.home() / ".cache/ms-playwright")
    result = collect(a.repeat.absolute(), a.log.absolute(), a.matrix.absolute(), a.controls.absolute())
    if a.publish:
        with SECOND.open("x") as output:
            print(json.dumps(result, sort_keys=True, indent=2), file=output)
    require(checked(SECOND) == result, "Changed evidence")
    print("010 B repeat failed at server shutdown; isolated controls passed 2/2")
    return 0


if __name__ == "__main__":
    sys.exit(main())
