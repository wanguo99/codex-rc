"""Bind H020/E00 measurements to verified 001, 006 or 007 programs. No manual H075."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from batch import BE, FE, INT, ROOT, read_pins
from evidence import checked_group, context
from prepare_matrix import extract
from scripts.build.artifacts import manifest
from scripts.build.common import digest, read, require

MAIN = "315a1e8b986f4692015035fe19a591ed0c86f46a"
INPUTS = {
    "001": ("matrix", "82df2e9cf94b42e9a5402b0995879a91", "dc3b2d55a05ae1e7d5e245beead5f465daf20618"),
    "006": ("increment", "1cf36f52bf2f440c9a70d48c02799bd7", "c8e2930646b3843bef6442ae21f1761d38f58888"),
    "007": ("matrix", "0758f07e88b04e8ab9c79280b0d73ac0", "cae2643a52434faa51f41bb3566dc2fc7e86dab3"),
}
PINS_007 = {
    "main": MAIN,
    BE: INPUTS["007"][2],
    FE: "b302558d2a668e7209625077e6f33e460dc6140b",
    INT: "cae67a44a2238d12250091ce47b6742708e9ff64",
}
FREEZE_007 = {
    "batch": INPUTS["007"][1],
    "snapshot": "a421974bb5f37304f836661b8d7a49ba94544394fbeb73d06e7d1e6a3cdda887",
    "versions": "7602e70a7dd2149618a197e5f8a2790a9405abb5701885386b9ea8c0ec209e10",
}
REFRESH = "docs/progress/backend-baseline-refresh.json"
REFRESH_SHA = "2f8ce5f2d51e7f56ad3f259464b389eee131c9dd85673cbacf480127aaafef37"
# All three commits have byte-identical helpers. Keep this approval local to these cases.
SCRIPTS = (
    "fixture_tls",
    "rust_cli",
    "rust_contract",
    "rust_diff",
    "rust_diff_python",
    "rust_fixture",
    "test_rust_credential_setup",
    "test_rust_intent",
    "test_rust_lifecycle",
    "test_rust_python_import",
    "test_rust_registration",
    "test_rust_restore_reconciliation",
    "test_rust_restore_triggers",
)
REVIEWED = "7cec469e34f47ca20e814d712b128c1e9dc721f2f4db5ac21596c1235612f7bb"
CASES = ("python", "native", "imported")
PROBE = "restore_triggers_probe.py"
PROBE_SHA = "c211897b826e72d9ace89880890f1a5b618907917715e8d98adaccadf443ef1f"
TABLES = {"connection_attempts", "target_recovery", "target_passwords", "target_grants", "web_sessions"}


def parse(case, code, raw):
    rows = [line[9:] for line in raw.splitlines() if line.startswith(b"OBSERVED ")]
    require(len(rows) == 1 and code in (0, 1), "Missing observation")
    data = json.loads(rows[0])
    require(
        type(data) is dict
        and json.dumps(data, sort_keys=True).encode() == rows[0]
        and set(data) == {"case", "passed", "original", "initial", "middle", "final", "stages"}
        and case in CASES
        and data["case"] == case
        and data["passed"] is (code == 0),
        "Mixed cases or invalid exit",
    )
    for name in ("original", "initial", "middle", "final"):
        count = data[name]
        require(
            type(count) is dict
            and set(count) == TABLES
            and all(type(v) is int and 0 <= v <= 100 for v in count.values())
            and count["target_grants"] == count["target_passwords"] == 1,
            "Unverified target ownership",
        )
    original = data["original"]
    expected = original | {"web_sessions": 0} if case == "imported" else original
    require(
        original["connection_attempts"] == 1
        and original["web_sessions"] == 1
        and data["initial"] == expected,
        "Unexpected handoff state",
    )
    steps = data["stages"]
    normal = {"H020", "extraE00", "restartE00"}
    require(
        type(steps) is dict and set(steps) in (normal, {"H020", "extraE00", "reauthH020", "reauthE00"}),
        "Incomplete trigger set",
    )
    flags = {"ok", "error", "timedOut"}
    numbers = {"attempts", "dials", "initialized", "statusReads", "waitMs"}
    for name, item in steps.items():
        extra = {"pong"} if name.endswith("E00") else set()
        require(
            type(item) is dict
            and set(item) == flags | numbers | extra | {"state", "epoch"}
            and all(type(item[k]) is bool for k in flags)
            and all(type(item[k]) is int and 0 <= item[k] <= 120_000 for k in numbers)
            and item["statusReads"] > 0
            and item.get("pong", True) is True
            and item["state"] in ("offline", "online", "connecting", "failed")
            and item["epoch"] in ("new", "same", "none"),
            "Unknown trigger measurements",
        )
        prior = {"extraE00": "H020", "reauthE00": "reauthH020"}.get(name)
        preserved = prior and steps[prior]["state"] == "online"
        ok = (
            item["state"] == "online"
            and not item["error"]
            and not item["timedOut"]
            and (
                item["epoch"] == "same" and item["attempts"] == item["dials"] == 0
                if preserved
                else item["epoch"] == "new"
                and item["attempts"] == item["dials"] == 1
                and item["initialized"] > 0
            )
        )
        require(item["ok"] is ok, "Unexpected trigger outcome")
    require(
        data["passed"] is (set(steps) == normal and all(s["ok"] for s in steps.values())),
        "Inconsistent result",
    )
    return data


def check_007(pins, source, public):
    """Require the fixed full batch, even though 006 and 007 use the same Rust source tree."""
    version, selected, freeze = source
    require(
        pins == PINS_007
        and freeze == FREEZE_007
        and version["batch"] == freeze["batch"]
        and {name: branch["commit"] for name, branch in version["branches"].items()} == pins
        and version["framework"] == version["branches"][INT],
        "Review changed 007 freeze or sources",
    )
    require(
        type(public.get("groups")) is dict
        and set(public["groups"]) == set("ABCD")
        and public
        == dict(
            **freeze,
            branches=version["branches"],
            framework=version["framework"],
            sources=selected,
            groups=public["groups"],
        ),
        "Expected the matching full 007 matrix",
    )


def prepare(batch, matrix, output):
    record, ident, reviewed = INPUTS[batch]
    pins = read_pins(ROOT / f"integration/batches/{batch}.json")
    public = read(ROOT / f"docs/acceptance/{batch}/{record}.json")
    require(pins["main"] == MAIN and pins[BE] == reviewed, "Review changed sources")
    src = context(matrix, pins)
    require(src[0]["batch"] == public["batch"] == ident, "Unexpected batch")
    if batch == "007":
        check_007(pins, src, public)
    output.mkdir(mode=0o700)
    lab = output / "lab"
    extract(ROOT, MAIN, lab, ("backend", "tests", "docs/product-inventory"))
    refreshed = batch in ("006", "007")
    extract(ROOT, reviewed, lab, ("scripts", REFRESH) if refreshed else ("scripts",))
    if refreshed:
        require(digest(lab / REFRESH) == REFRESH_SHA, "Check refreshed inventory")
    helpers = "".join(k + " " + digest(lab / "scripts" / (k + ".py")) + "\n" for k in SCRIPTS)
    require(sha256(helpers.encode()).hexdigest() == REVIEWED, "Trigger fixture changed")
    shutil.copyfile(Path(__file__).with_name(PROBE), lab / PROBE)
    require(digest(lab / PROBE) == PROBE_SHA, "Trigger probe changed")
    programs = {}
    builds = {}
    for group in "CD":
        target, proof = checked_group(matrix, src, group)
        program, assets = target / "backend/codex-rc", target / "frontend/dist"
        builds[group] = {k: proof[k] for k in ("run", "binarySha256", "frontendSha256")}
        require(
            all(public["groups"][group][k] == v for k, v in builds[group].items())
            and digest(program) == proof["binarySha256"]
            and manifest(assets)["sha256"] == proof["frontendSha256"],
            "Wrong program or Web assets",
        )
        programs[group] = (program, assets)
    return programs, dict(
        batch=ident,
        programs=builds,
        rust=reviewed,
        main=MAIN,
        helpers=REVIEWED,
        probe=digest(lab / PROBE),
        limitsMs=dict(settle=5000, quiet=400, pong=6000),
        results=[],
    )


def trial(output, group, case, program, web):
    env = dict(
        PATH="/usr/bin:/bin",
        HOME="/r/home",
        TMPDIR="/r",
        LANG="C.UTF-8",
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONPATH="/lab/backend:/lab/tests:/lab/scripts",
        CODEX_RC_UPDATE_CHECKS="0",
    )
    cmd = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid"]
    for path in ("/bin", "/usr", "/lib", "/lib64", "/etc", sys.prefix):
        cmd.extend(("--ro-bind", path, path))
    cmd.extend(
        (
            "--ro-bind",
            output / "lab",
            "/lab",
            "--ro-bind",
            program,
            "/rc/service",
            "--ro-bind",
            web,
            "/web/dist",
            "--tmpfs",
            "/etc/ssh",
            "--tmpfs",
            "/tmp",
            "--dev",
            "/dev",
            "--proc",
            "/proc",
        )
    )
    with TemporaryDirectory(dir=output) as scratch:
        (Path(scratch) / "home").mkdir(mode=0o700)
        cmd.extend(("--bind", scratch, "/r", "--chdir", "/lab", "--", sys.executable, "-B", PROBE, case))
        try:
            result = subprocess.run(cmd, env=env, capture_output=True, stdin=subprocess.DEVNULL, timeout=160)
        except subprocess.TimeoutExpired as exc:
            result = subprocess.CompletedProcess(cmd, 124, exc.stdout or b"", exc.stderr or b"")
    log = output / f"{group}-{case}.private"
    with log.open("xb") as stream:
        stream.write(result.stderr + result.stdout)
    metadata = dict(group=group, case=case, exit=result.returncode, log=digest(log))
    try:
        return metadata | parse(case, result.returncode, result.stdout)
    except (ValueError, TypeError, KeyError):
        return dict(metadata, passed=False, incomplete=True)


def run(args):
    root, matrix = args.output.absolute(), args.matrix.absolute()
    require(
        os.geteuid()
        and __debug__
        and sys.platform == "linux"
        and sys.prefix != sys.base_prefix
        and root.resolve() == root
        and not any(root.is_relative_to(p) for p in (ROOT, matrix, sys.prefix)),
        "Use a private unprivileged Linux venv and a fresh external directory",
    )
    programs, report = prepare(args.batch, matrix, root)
    for group, (program, web) in programs.items():
        for case in CASES:
            row = trial(root, group, case, program, web)
            report["results"].append(row)
            print(group, case, row["exit"], "incomplete" if row.get("incomplete") else "observed", flush=True)
            if row.get("incomplete"):
                break
        require(
            digest(program) == report["programs"][group]["binarySha256"]
            and manifest(web)["sha256"] == report["programs"][group]["frontendSha256"],
            "Changed program or Web assets",
        )
        if row.get("incomplete"):
            break
    with (root / "report.json").open("x") as stream:
        print(json.dumps(report, indent=2, sort_keys=True), file=stream)
    return 2 if row.get("incomplete") else int(not all(r["passed"] for r in report["results"]))


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", choices=INPUTS)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    sys.exit(run(parser.parse_args()))
