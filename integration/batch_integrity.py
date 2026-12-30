"""Compare H054 on 007's single-file programs. Agreement with the fixture is not product sign-off."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from batch import BE, FE, ROOT, read_pins
from batch_integrity_probe import CASES, FINISHED, PREFIX
from evidence import checked_group, context
from prepare_matrix import extract
from scripts.build.common import digest, read, require

MATRIX = "59ca50adfe042d10b999dbb90702586a1a637bbe538f25843c8865e282e9c448"
FIXTURE = "31ce89cebad25ac9e2d612b42c2e3a2132a1817b4aa38d94375e9f3f657a3032"
HELPERS = {
    "models_probe.py": "70a4c4991852d6e25e3a6ddc46b478fd220830a8a4b6a7c74e50c350367587cc",
    "rollback_probe.py": "f71aad1626cf9f26ada189c3999b0dd579fae6cf6e7248697cb99cca23265c5e",
}
PROBE = "batch_integrity_probe.py"
FIELDS = {
    "case",
    "group",
    "h054",
    "h068",
    "hasItems",
    "members",
    "exactView",
    "rows",
    "tablesUnchanged",
    "newEpoch",
    "authentications",
    "nativeArchive",
    "nativeResponses",
}


def inputs(matrix, groups):
    require(
        groups and len(groups) == len(set(groups)) and set(groups) <= set("ABCD"), "Check selected groups"
    )
    pins = read_pins(ROOT / "integration/batches/007.json")
    reference = ROOT / "docs/acceptance/007/matrix.json"
    require(digest(reference) == MATRIX, "Review updated assembly")
    public = read(reference)
    require(pins == {k: item["commit"] for k, item in public["branches"].items()}, "Wrong source pins")
    version, sources, freeze = assembly = context(matrix, pins)
    require(
        version["batch"] == public["batch"]
        and version["branches"] == public["branches"]
        and version["framework"] == public["framework"]
        and sources == public["sources"]
        and freeze == {k: public[k] for k in ("batch", "snapshot", "versions")},
        "Expected frozen 007 matrix",
    )
    programs = {}
    for name in groups:
        target, proof = checked_group(matrix, assembly, name)
        binary = target / "backend/codex-rc"
        require(
            proof == public["groups"][name] and digest(binary) == proof["binarySha256"],
            "Different H054 composition",
        )
        programs[name] = binary
    return pins, public, programs


def prepare(pins, src):
    extract(ROOT, pins["main"], src, ("backend", "tests", "docs/product-inventory"))
    extract(ROOT, pins[BE], src, ("scripts",))
    extract(ROOT, pins[FE], src / "fe", ("scripts",))
    require(digest(src / "scripts/test_rust_p0_routes.py") == FIXTURE, "Review changed skipped-batch fixture")
    for name in (*HELPERS, PROBE):
        shutil.copyfile(Path(__file__).with_name(name), src / name)
    for name, expected in HELPERS.items():
        require(digest(src / name) == expected, "Review changed single-file helper")


def fields(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "Repeated H054 field")
    return obj


def validate(group, case, item):
    require(
        type(item) is dict and set(item) == FIELDS and item["group"] == group and item["case"] == case,
        "Unexpected batch observation",
    )
    for key in ("h054", "h068", "authentications", "nativeArchive", "nativeResponses"):
        require(type(item[key]) is int and 0 <= item[key] < 2**31, "Bad count")
    require(
        item["h068"] == 200
        and 100 <= item["h054"] < 600
        and item["authentications"] > 0
        and item["newEpoch"] is True
        and item["tablesUnchanged"] is True
        and type(item["exactView"]) is bool
        and type(item["hasItems"]) is bool,
        "Unconfirmed read conditions",
    )
    rows = item["rows"]
    expected = [1, int(case != "missing"), int(case not in ("missing", "short"))]
    require(rows == expected and all(type(v) is int for v in rows), "Wrong operation or batch counts")
    members = item["members"]
    require(
        members is None or (item["hasItems"] and type(members) is int and 0 <= members <= 20),
        "Wrong member count",
    )
    require(not item["exactView"] or members == 1, "Missing expected member")
    if item["nativeArchive"] or item["nativeResponses"]:
        return False
    # This comparison deliberately preserves the old Python/Rust difference.
    if case in ("normal", "restored") or (case == "damaged" and group in "AB"):
        return item["h054"] == 200 and item["exactView"]
    return item["h054"] == 404 and not item["hasItems"]


def parse(group, code, output):
    """Keep failed prefixes and return only whitelisted measurements."""
    require(group in tuple("ABCD") and type(code) is int, "Unknown program or exit")
    rows, completed = [], False
    for line in output.splitlines():
        if line == FINISHED.encode():
            require(not completed and len(rows) == len(CASES), "Early or duplicate end")
            completed = True
        elif line.startswith(PREFIX.encode()):
            require(not completed and len(rows) < len(CASES), "Duplicate case")
            item = json.loads(line[len(PREFIX) :], object_pairs_hook=fields)
            agrees = validate(group, CASES[len(rows)], item)
            rows.append(dict(**item, matchesExpectedRead=agrees))
    require(code != 0 or completed, "Missing 007 batch checks")
    return dict(
        exit=code,
        log=sha256(output).hexdigest(),
        cases=rows,
        checkedBackup=completed,
        matchesExpectedReads=completed and code == 0 and all(row["matchesExpectedRead"] for row in rows),
    )


def sandbox(src, folder, name, program):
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
                program,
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
        out = folder / (name + ".out")
        with out.open("xb") as stdout, (folder / (name + ".err")).open("xb") as stderr:
            try:
                code = subprocess.run(
                    command, env=env, stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr, timeout=300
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
        folder == folder.resolve() and not any(folder.is_relative_to(p) for p in (ROOT, matrix, sys.prefix)),
        "Use new private scratch",
    )
    pins, public, programs = inputs(matrix, args.groups)
    folder.mkdir(mode=0o700)
    src = folder / "source"
    prepare(pins, src)
    results = dict(
        number="007",
        batch=public["batch"],
        pins=pins,
        matrix=MATRIX,
        skippedFixture=FIXTURE,
        tools={**HELPERS, PROBE: digest(src / PROBE), "batch_integrity.py": digest(Path(__file__))},
        groups={},
    )
    for name, program in programs.items():
        proof = public["groups"][name]
        row = sandbox(src, folder, name, program)
        require(digest(program) == proof["binarySha256"], "Single-file program changed")
        row.update({key: proof[key] for key in ("run", "binarySha256", "frontendSha256")})
        results["groups"][name] = row
        print(name, row["exit"], [r["h054"] for r in row["cases"]], row["matchesExpectedReads"], flush=True)
        (folder / "results.json").write_text(json.dumps(results, indent=2, sort_keys=True) + "\n")
    return int(any(not row["matchesExpectedReads"] for row in results["groups"].values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("private", type=Path)
    parser.add_argument("--groups", nargs="+", choices=tuple("ABCD"), default=list("ABCD"))
    sys.exit(run(parser.parse_args()))
