"""Private execution and FE13 audit. Keep the accessibility projections separate from history and replay."""

from dataclasses import dataclass
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from batch import ROOT, require
from candidate_accessibility_evidence import driver, reviewed
from history_delta import TOOLS
from history_lab import entries, input_data
from paired import ENGINES
from scripts.build.common import digest
from verify_matrix import checked

RUN = re.compile("fe-accessibility-[a-z0-9_-]{6,24}")
POPULATE = """\
import sys, json
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from archive_lab import populate
lab, checkout, cfg, dist, cache = map(Path, sys.argv[2:])
populate(lab, checkout, json.loads(cfg.read_bytes()), dist, cache)
"""


@dataclass(frozen=True)
class Lab:
    checkout: Path
    target: Path
    cache: Path
    root: Path
    binding: dict

    @property
    def work(self):
        return self.root.parent

    @property
    def local(self):
        return self.root / ".local"


def locate(pins, matrix, checkout, group):
    reviewed(pins)
    require(group in ("A", "B"), "Unknown Web group")
    target, history, binding = input_data(pins, matrix, checkout, group)
    require(re.fullmatch("[0-9a-f]{32}", binding["batch"]), "Malformed batch")
    root = history.parent / f"accessibility-{group}-{binding['batch']}" / "projection"
    require(root.resolve() == root, "Linked accessibility projection")
    return Lab(checkout, target / "frontend/dist", matrix / ".local/builder/downloads/npm", root, binding)


def sandbox(cwd, command, scratch, reads, log, *, engine=None, browsers=None, local=None):
    cmd = ["bwrap", "--die-with-parent", "--new-session", "--unshare-net", "--unshare-pid"]
    for path in ("/bin", "/usr", "/lib", "/lib64", "/etc"):
        cmd.extend(["--ro-bind", path, path])
    cmd.extend(["--tmpfs", "/etc/ssh", "--tmpfs", "/tmp", "--proc", "/proc", "--dev", "/dev"])
    for path in (Path(sys.prefix), *reads):
        require(path.is_dir() and path.resolve() == path, "Use absolute, independent read-only inputs")
        cmd.extend(["--ro-bind", path, path])
    # Keep the browser's temporary profile path short regardless of the private checkout name.
    cmd.extend(["--bind", scratch, "/r"])
    if not engine:
        cmd.extend(["--bind", scratch, scratch])
    env = dict(
        PATH="/usr/bin:/bin",
        LANG="C.UTF-8",
        HOME="/r",
        TMPDIR="/r",
        GIT_NO_LAZY_FETCH="1",
        GIT_TERMINAL_PROMPT="0",
        GIT_OPTIONAL_LOCKS="0",
        PYTHONDONTWRITEBYTECODE="1",
        npm_config_offline="true",
        npm_config_update_notifier="false",
    )
    if engine:
        require(engine in ENGINES and browsers in reads and local.is_dir(), "Select a reviewed browser")
        cmd.extend(["--bind", scratch / "receipts", local])
        env.update(PLAYWRIGHT_BROWSER=engine, PLAYWRIGHT_BROWSERS_PATH=str(browsers))
    cmd.extend(["--chdir", cwd, "--", sys.executable, "-EsB", "-W", "error", *command])
    with log.open("xb") as stream:
        result = subprocess.run(
            cmd, env=env, stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT
        )
    return result.returncode


def prepare(lab):
    lab.work.mkdir(mode=0o700, parents=True)
    # Keep the clone, dist and npm cache read-only even during the offline projection.
    with TemporaryDirectory(dir=lab.work) as temp:
        scratch = Path(temp)
        cfg = scratch / "binding.json"
        cfg.write_text(json.dumps(lab.binding))
        projected = scratch / "projection"
        code = sandbox(
            lab.checkout,
            ["-c", POPULATE, ROOT / "integration", projected, lab.checkout, cfg, lab.target, lab.cache],
            scratch,
            [
                lab.checkout,
                lab.target,
                lab.cache,
                ROOT / "integration",
                ROOT / "scripts/build",
                ROOT / "tests/build",
            ],
            lab.work / "prepare.log",
        )
        require(code == 0, "Review private prepare.log before proceeding")
        projected.rename(lab.root)
    entries(lab.root, lab.binding)


def launch(lab, engine, browsers, lane):
    scratch = lab.work / f"{lane}-{engine}"
    scratch.mkdir(mode=0o700)
    local = scratch / "receipts"
    local.mkdir(mode=0o700)
    shutil.copyfile(lab.local / "fe13-history.jsonl", local / "fe13-history.jsonl")
    command = [f"{TOOLS}/run_browser.py", "--fe13", "--suite", "accessibility", "--jobs", "1"]
    code = sandbox(
        lab.root,
        command,
        scratch,
        [lab.root, browsers],
        scratch / "launcher.log",
        engine=engine,
        browsers=browsers,
        local=lab.local,
    )
    runs = list(local.glob("fe-*"))
    require(len(runs) == 1 and RUN.fullmatch(runs[0].name), "Review private browser launch")
    source = runs[0]
    dest = lab.local / source.name
    require(source.resolve() == source and source.is_dir() and not dest.exists(), "Unexpected browser output")
    source.rename(dest)
    path = dest / "run.json"
    meta = checked(path)
    require(
        code in (0, 1)
        and meta["exitCode"] == code
        and meta["engine"] == engine
        and meta["suite"] == "accessibility",
        "Missing or incomplete accessibility receipt",
    )
    return dict(name=dest.name, lane=lane, engine=engine, code=code, receipt=digest(path))


def execute(lab, browsers):
    prepare(lab)
    red = []
    with (lab.work / "attempts.jsonl").open("x") as journal:
        for lane, engines in (("first", ENGINES), ("repeat", red)):
            for engine in engines:
                row = launch(lab, engine, browsers, lane)
                print(json.dumps(row, sort_keys=True), file=journal, flush=True)
                print(lab.binding["group"], lane, engine, row["code"], flush=True)
                if lane == "first" and row["code"]:
                    red.append(engine)
    entries(lab.root, lab.binding)
    return bool(red)


def attempts(lab):
    path = lab.work / "attempts.jsonl"
    require(path.resolve() == path and path.is_file(), "Missing or linked journal")
    rows = list(map(json.loads, path.read_bytes().splitlines()))
    first = rows[: len(ENGINES)]
    expected = [("first", engine) for engine in ENGINES]
    expected.extend(("repeat", row["engine"]) for row in first if row["code"])
    names = {row["name"] for row in rows}
    require(
        [(row["lane"], row["engine"]) for row in rows] == expected
        and len(names) == len(rows) == len({row["receipt"] for row in rows})
        and names == {entry.name for entry in lab.local.glob("fe-*")},
        "Missing, repeated or reordered trials",
    )
    for row in rows:
        name = row["name"]
        require(RUN.fullmatch(name), "Unexpected private run")
        run = lab.local / name
        path = run / "run.json"
        meta = checked(path)
        require(
            row["receipt"] == digest(path)
            and type(row["code"]) is int
            and row["code"] in (0, 1)
            and meta["exitCode"] == row["code"]
            and meta["engine"] == row["engine"]
            and meta["assets"] == lab.binding["sha256"]
            and meta["suite"] == "accessibility"
            and meta["jobs"] == 1
            and not any(
                meta[k] for k in ("files", "probes", "cases", "match", "owner", "priority", "engineOverride")
            ),
            "Different Web, selection or launch",
        )
        for file, expected_sha in driver(lab.binding["group"])["files"].items():
            target = run / "run/frontend" / file
            require(
                target.resolve() == target and digest(target) == expected_sha,
                "Different accessibility driver",
            )
    return rows


def audit(lab, rows):
    """Reconstruct every selected run and replay with the candidate's own offline FE13 auditor."""
    entries(lab.root, lab.binding)
    with TemporaryDirectory(dir=lab.work) as temp:
        scratch = Path(temp)
        target = scratch / "result"
        command = [f"{TOOLS}/fe13_coverage.py", "--lab", lab.root, "--out", target]
        first = {}
        for row in rows:
            command.extend(["--run", row["name"]])
            if row["lane"] == "first":
                first[row["engine"]] = row["name"]
            else:
                command.extend(["--replay", first[row["engine"]], row["name"]])
        code = sandbox(lab.checkout, command, scratch, [lab.checkout], scratch / "audit.log")
        if code:
            shutil.copyfile(scratch / "audit.log", lab.work / ("failed-" + scratch.name + ".log"))
            raise ValueError("Review private FE13 audit failure")
        report = checked(target / "summary.json")
        for scope in (*ENGINES, "node"):
            require(digest(target / (scope + ".jsonl")) == report["sha256"][scope], "Broken FE13 index")
    require(attempts(lab) == rows, "Private trials changed during audit")
    return report
