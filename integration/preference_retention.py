"""007 F21-138, W24-788. Compare two devices, one old settings request and two restarts."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

import batch_integrity as lab
from preference_retention_probe import END, EXPECT, LAYOUT, PREFIX, STARTS, submission
from scripts.build.common import digest, require

PROBE = "preference_retention_probe.py"
STAGES = tuple(name for names in STARTS for name in names)


def integer(value, lower, upper):
    return type(value) is int and lower <= value <= upper


def check(group, name, item):
    """Allow only counts, status codes, controlled labels and checks. Preserve observed failures."""
    writer, revision, status = EXPECT[name]
    request = submission(name)
    fixed = dict(
        group=group,
        stage=name,
        writer=writer,
        submitted=request["revision"] if request else None,
        omitted=sorted(LAYOUT - request["settings"].keys()) if request else None,
    )
    fields = {"h016", "h015", "ackExact", "viewsExact", "storageExact", "revisions"}
    require(
        type(item) is dict
        and set(item) == fixed.keys() | fields
        and json.dumps([item[k] for k in fixed]) == json.dumps(list(fixed.values())),
        "Wrong preference stage or request",
    )
    for field in ("h015", "viewsExact", "revisions"):
        require(type(item[field]) is list and len(item[field]) == 2, "Need two independent reads")
    require(
        all(integer(k, 100, 599) for k in item["h015"])
        and all(type(v) is bool for v in item["viewsExact"])
        and all(v is None or integer(v, 0, 2**53 - 1) for v in item["revisions"])
        and (integer(item["h016"], 100, 599) if writer else item["h016"] is None)
        and (type(item["ackExact"]) is bool if item["h016"] == 200 else item["ackExact"] is None)
        and (type(item["storageExact"]) is bool if revision else item["storageExact"] is None),
        "Invalid preference counters",
    )
    return (
        item["h016"] == status
        and item["h015"] == [200, 200]
        and item["revisions"] == [revision, revision]
        and all(item["viewsExact"])
        and (status != 200 or item["ackExact"])
        and (revision == 0 or item["storageExact"])
    )


def parse(group, code, output):
    require(group in tuple("ABCD") and type(code) is int, "Wrong retention attempt")
    rows, done, correct = [], False, True
    for line in output.splitlines():
        if line == END.encode():
            require(not done and correct and len(rows) == len(STAGES), "Premature or duplicate completion")
            done = True
        elif line.startswith(PREFIX.encode()):
            require(not done and correct and len(rows) < len(STAGES), "Unexpected extra step")
            data = json.loads(line[len(PREFIX) :], object_pairs_hook=lab.fields)
            correct = check(group, STAGES[len(rows)], data)
            rows.append(dict(**data, matches=correct))
    require(code != 0 or done, "Incomplete successful flow")
    return dict(exit=code, log=sha256(output).hexdigest(), passed=done and code == 0, steps=rows)


def run_group(src, folder, name, binary):
    command = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid"]
    for path in ("/bin", "/usr", "/lib", "/lib64", "/etc", sys.prefix):
        command.extend(["--ro-bind", path, path])
    env = dict(
        PATH="/usr/bin:/bin",
        HOME="/r/home",
        TMPDIR="/r",
        LANG="C.UTF-8",
        CODEX_RC_UPDATE_CHECKS="0",
        PYTHONPATH="/lab/backend:/lab/tests:/lab/scripts:/lab/fe/scripts:/lab/fe/scripts/frontend_acceptance",
        PYTHONDONTWRITEBYTECODE="1",
    )
    out = folder / (name + ".out")
    with TemporaryDirectory(dir=folder) as work:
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
                "/lab",
                "--ro-bind",
                binary,
                f"/rc/{name}",
                "--bind",
                work,
                "/r",
                "--chdir",
                "/lab",
                "--",
                sys.executable,
                "-B",
                PROBE,
                name,
            ]
        )
        with out.open("xb") as stdout, (folder / (name + ".err")).open("xb") as stderr:
            try:
                code = subprocess.run(
                    command, env=env, stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr, timeout=240
                ).returncode
            except subprocess.TimeoutExpired:
                code = 124
    return parse(name, code, out.read_bytes())


def run(args):
    os.umask(0o077)
    require(
        sys.platform == "linux" and os.geteuid() and __debug__ and sys.prefix != sys.base_prefix,
        "Use an unprivileged Linux lab venv",
    )
    matrix, folder = args.matrix.absolute(), args.private.absolute()
    require(
        folder == folder.resolve()
        and not any(folder.is_relative_to(p) for p in (lab.ROOT, matrix, sys.prefix)),
        "Use fresh private scratch",
    )
    pins, public, programs = lab.inputs(matrix, args.groups)
    folder.mkdir(mode=0o700)
    src = folder / "source"
    # Share the frozen 007 assembly, fixture extraction and single-file startup.
    # The batch probe supplies only the private port selector.
    lab.prepare(pins, src)
    shutil.copyfile(Path(__file__).with_name(PROBE), src / PROBE)
    report = dict(
        number="007",
        batch=public["batch"],
        pins=pins,
        matrix=lab.MATRIX,
        tools={
            **lab.HELPERS,
            lab.PROBE: digest(src / lab.PROBE),
            PROBE: digest(src / PROBE),
            "batch_integrity.py": digest(Path(lab.__file__)),
            "preference_retention.py": digest(Path(__file__)),
        },
        groups={},
    )
    for name, binary in programs.items():
        proof = public["groups"][name]
        row = run_group(src, folder, name, binary)
        require(digest(binary) == proof["binarySha256"], "Single-file program changed")
        row.update({key: proof[key] for key in ("run", "binarySha256", "frontendSha256")})
        report["groups"][name] = row
        print(name, row["exit"], len(row["steps"]), row["passed"], flush=True)
        (folder / "results.json").write_text(json.dumps(report, sort_keys=True, indent=2) + "\n")
    return int(any(not row["passed"] for row in report["groups"].values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("private", type=Path)
    parser.add_argument("--groups", nargs="+", choices=tuple("ABCD"), default=list("ABCD"))
    sys.exit(run(parser.parse_args()))
