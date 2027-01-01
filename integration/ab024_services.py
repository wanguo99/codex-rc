"""024 A/B: replay 019 interaction and upload decisions, and both 023 quota revocations."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

from batch import ROOT, read_pins, require
import batch_integrity as lab
from candidate_controls import bound
import decision_services as decisions
from evidence import checked_group, context
import quota_service_023 as quota
import quota_service_023_results as quotas
from scripts.build.common import digest
from timing_review import change


PINS = ROOT / "integration/batches/024.json"
LOCK = "d63eec4600697ddbd452815a096af46e4384bf15d022c1137f3ec7d4d71cc977"
BATCH = "607cbdfa3bd34190974181cecfcc5796"
P0 = "c1ac0cc4a697ac486d13884a956ba9eb4a1dc3b4af9564fc6ee6facf58c94767"
PENDING = "scripts/test_rust_pending_revisions.py"
PROJECT = "scripts/test_rust_project_boundary.py"
REVOKE = "quota_service_023_revoke.py"
SCRIPTS = {
    **quota.FILES,
    PENDING: "c06a6db97ce332dbc718c5b574b6642e4f80ed7207637d7b5057155f50afc656",
    PROJECT: "cd6323dd362409fad89d483162e9fb5302a1e1e4a51e62f0bcb3a665ddd82187",
    quota.PROBE: "1c1a8441c433868e1ef838b19f60c0c3592be5d1ddf855b3e03f3f848eacc696",
    REVOKE: "56441ddbe6daf8615b2e7b70a6da5e21d823f8387a7677a1cff455e9922f3962",
}
CASES = {"H091": "H091.py", "H064": quota.PROBE, "H101": "H101.py", "H064-cold": REVOKE}


def interaction(raw):
    """Keep the 024 assertions, including the second refusal before a fresh scan."""
    raw = change(
        raw,
        "    h.unreadable = True",
        """    print("RC absent", absent.status_code, absent.json()["code"], flush=True)
    h.unreadable = True""",
    )
    raw = change(
        raw,
        "    await unavailable()\n    attempt =",
        """        return response

    held = await unavailable()
    attempt =""",
    )
    raw = change(
        raw,
        "    h.unreadable = False",
        """    for body in (absent.text, str(index), rejected.text):
        check(old["contextVersion"] not in body and "private-question" not in body, "old content")
    print("RC uncertain", held.status_code, held.json()["code"], rejected.status_code,
          int(rejected.json()["state"] == "rejected"), len(h.responses)-count, flush=True)
    h.unreadable = False""",
    )
    raw = change(
        raw,
        "    await unavailable()\n    success(",
        """    again = await unavailable()
    print("Before scan", again.status_code, again.json()["code"], flush=True)
    success(""",
    )
    return change(
        raw,
        '    check(len(h.responses) == count, "replayed a rejected answer after recovery")',
        """    check(len(h.responses) == count, "replayed a rejected answer after recovery")
    print("RC restored", flush=True)""",
    )


def upload(raw):
    raw = change(
        raw,
        "    def change_grant(before, after):",
        """    print("RC disk", response.status_code, response.json()["code"],
          int(set(directory.iterdir()) == before), flush=True)
    def change_grant(before, after):""",
    )
    raw = change(
        raw,
        '    if rust:\n        await interrupted("short")',
        """        print("RC upload 0 0" if case == "device" else "Grant", response.status_code,
              response.json()["code"], int(offsets == [0]), int(set(directory.iterdir()) == before), flush=True)

    if rust:
        await interrupted("short")""",
    )
    return change(
        raw,
        "    for thread, cwd in host.restricted.items():",
        """    print("RC no-turn", flush=True)
    for thread, cwd in host.restricted.items():""",
    )


def stage(src, pins, group):
    # Replay the pinned 024 SSH scripts with the real product mounted under its own slot.
    bound(lab.prepare, FIXTURE=P0)(pins, src)
    for name in (quota.PROBE, REVOKE, "target_019_service_probe.py"):
        shutil.copyfile(Path(__file__).with_name(name), src / name)
    require(all(digest(src / k) == v for k, v in SCRIPTS.items()), "Review changed 024 probes")
    start = change(quota.startup().decode(), '["/rc/B", "-c", config]', f'["/rc/{group}", "-c", config]')
    (src / "reconcile_state.py").write_text(start)
    for case in ("H091", "H101"):
        shutil.copyfile(src / "target_019_service_probe.py", src / CASES[case])
    for name, adapt in ((PENDING, interaction), (PROJECT, upload)):
        path = src / name
        path.write_text(adapt(path.read_text()))
    for name in (quota.PROBE, REVOKE):
        path = src / name
        source = change(path.read_text(), '(["B"], ["D"])', '(["A"], ["B"])')
        if name == quota.PROBE:
            source = change(
                source, 'if group == "B" else start_rust', 'if group in ("A", "B") else start_rust'
            )
        path.write_text(source)
    return {k: digest(src / k) for k in sorted({*SCRIPTS, *CASES.values(), "reconcile_state.py"})}


def observe(group, case, raw):
    if case in decisions.CASES:
        result = decisions.observations(raw, group, case)
        require(decisions.conforms(case, group, result), "019 decision mismatch")
        if case == "H091":
            require(
                result["temporaryCode"] == "TARGET_READ_UNAVAILABLE"
                and result["missingCode"] == "HTTP_404"
                and raw.splitlines().count(b"Before scan 503 TARGET_READ_UNAVAILABLE") == 1,
                "Missing quarantine evidence",
            )
            return result | dict(beforeScan=503)
        require(raw.splitlines().count(b"Grant 403 HTTP_403 1 1") == 1, "Missing target-only denial")
        return result | dict(grant=403)
    # 023 labels its two wire formats B (packaged Python) and D (Rust).
    # Both 024 groups use the former. Never relabel the mounted program or its receipt.
    cold = case == "H064-cold"
    rows = quotas.evidence("B", raw.decode(), revoke=cold)
    status = rows[1]["status"] if cold else rows[10]["inFlight"]
    require(status == 401, "INT-100: in-flight disabled user must receive 401")
    return rows


def saved(folder, group, case):
    path = folder / case
    out, err = path / (group + ".out"), path / (group + ".err")
    require((path / "exit").read_text() == "0\n" and not err.read_bytes(), "Review failed case " + case)
    return dict(output=digest(out), errors=digest(err), observation=observe(group, case, out.read_bytes()))


def execute(folder, group, program, expected, case):
    path = folder / case
    path.mkdir(mode=0o700)
    call = bound(lab.sandbox, PROBE=CASES[case], parse=lambda g, c, raw: c)
    code = call(folder / "src", path, group, program)
    (path / "exit").write_text(f"{code}\n")
    require(digest(program) == expected, "Changed binary")
    saved(folder, group, case)
    print(group, case, "passed", flush=True)


def run(matrix, folder, group, read):
    os.umask(0o077)
    require(
        __debug__
        and os.geteuid()
        and sys.prefix != sys.base_prefix
        and folder == folder.resolve()
        and folder.is_relative_to(ROOT / ".local")
        and not folder.is_relative_to(matrix)
        and folder.parent.stat().st_uid == os.geteuid()
        and not folder.parent.stat().st_mode & 0o077,
        "Use a fresh private folder and lab venv",
    )
    require(digest(PINS) == LOCK, "Review 024 pins")
    pins = read_pins(PINS)
    source = context(matrix, pins)
    require(source[0]["batch"] == BATCH, "Wrong 024 freeze")
    target, proof = checked_group(matrix, source, group)
    binary = target / "backend/codex-rc"
    record = dict(
        batch=BATCH,
        freeze=source[2],
        pins=pins,
        group=group,
        proof=proof,
        tool=digest(Path(__file__)),
        runner=digest(Path(lab.__file__)),
        decisions=digest(Path(decisions.__file__)),
        quota=digest(Path(quotas.__file__)),
    )
    path = folder / "receipt.json"
    if read:
        with TemporaryDirectory(dir=folder.parent) as fresh:
            files = stage(Path(fresh), pins, group)
        require(all(digest(folder / "src" / name) == sha for name, sha in files.items()), "Changed fixture")
    else:
        folder.mkdir(mode=0o700)
        files = stage(folder / "src", pins, group)
        (folder / "attempt").write_text(uuid4().hex)
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(execute, folder, group, binary, proof["binarySha256"], case) for case in CASES
            ]
            for future in futures:
                future.result()
    record.update(
        attempt=(folder / "attempt").read_text(),
        files=files,
        cases={case: saved(folder, group, case) for case in CASES},
    )
    text = json.dumps(record, sort_keys=True, indent=2) + "\n"
    if read:
        require(path.read_text() == text, "Different receipt")
    else:
        with path.open("x") as handle:
            handle.write(text)
    print(group, proof["run"], proof["binarySha256"], digest(path))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("group", choices=("A", "B"))
    parser.add_argument("--read", action="store_true")
    args = parser.parse_args()
    run(args.matrix.resolve(strict=True), args.output.absolute(), args.group, args.read)
