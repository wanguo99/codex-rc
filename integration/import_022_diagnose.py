"""Show the first failing checkpoint on new Rust import cases. Never bypass an assertion."""

import argparse
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

from batch import BE, ROOT, git, require
from candidate_controls import bound
from decision_service_results import load
import import_022 as probe
from scripts.build.common import digest
from timing_review import change

# Fixed enums and counters only. No values for accounts, operations, endpoints or revisions.
STATUS = """
    print("IMPORT status", int(status["state"]=="offline"), int(status["state"]=="online"),
          int(status["errorCode"]==VERIFY_IMPORT), int(status["errorCode"] is None),
          int(bool(status["connectionEpoch"])), int(status["manuallyDisconnected"]),
          len(host.auth),len(host.paths),flush=True)"""
TRACES = (
    (
        "                manual = await revalidate(client, host, base, url, cert, case)",
        '                print("IMPORT login", len(host.auth), len(host.paths), flush=True)\n',
    ),
    (
        '    await asyncio.sleep(3.4)\n    status = success(await client.get(base + "/status"))',
        '    print("IMPORT workspace", len(host.auth), len(host.paths), flush=True)\n',
    ),
    (
        '        check(rows == int(pending), "owner and binding checkpoint")',
        '        print("IMPORT checkpoint", int(pending), rows, flush=True)\n',
    ),
    (
        '            check(host.channels.opened == before, "no attempt before new authentication")',
        '            print("IMPORT startup", host.channels.opened-before, flush=True)\n',
    ),
    (
        '        check(len(host.auth) == 1, "one temporary authentication")',
        '        print("IMPORT temporary", len(host.auth), len(host.paths), flush=True)\n',
    ),
    (
        '            first = await settled(fresh, base, "online")',
        '            print("IMPORT legacyLogin", len(host.auth), len(host.paths), flush=True)\n',
    ),
    (
        '            second = await settled(fresh, base, "online")',
        '            print("IMPORT legacyWorkspace", len(host.auth), len(host.paths), flush=True)\n',
    ),
    (
        '            check(len(host.auth) == 3, "GET after restart")',
        "            with StateRepository.inspect(cert.parent / DB) as db:\n"
        '                rows = db.execute("""SELECT count(*) FROM restore_connection_checks\n'
        '                    JOIN approved_bindings USING(workspace_id,user_id,target_id)""").fetchone()[0]\n'
        '                print("IMPORT afterSaved", rows, len(host.auth), len(host.paths), flush=True)\n',
    ),
    (
        "            await legacy(root, port, binary, client, host, base, url, password)",
        '            print("IMPORT beforeLegacy", len(host.auth), len(host.paths), flush=True)\n',
    ),
    (
        '            if case == "temporary_check":\n                checkpoint(state, False)',
        '            print("IMPORT afterLegacy", len(host.auth), len(host.paths), flush=True)\n',
    ),
)


def observe(original):
    text = original.decode()
    anchor = '    status = success(await client.get(base + "/status"))\n    check(\n        status["state"] == "offline"'
    text = change(text, anchor, anchor.replace("\n    check(", STATUS + "\n    check("))
    for marker, extra in TRACES:
        text = change(text, marker, extra + marker)
    return text


def invoke(args):
    pins, _ = probe.reviewed(["import_recovery"])
    expected = sha256(observe(git(ROOT, "show", pins[BE] + ":" + probe.FILE)).encode()).hexdigest()

    def stage(*a):
        lab = probe.original.stage(*a)
        script = lab / probe.FILE
        require(digest(script) == probe.VERIFY, "Changed Rust suite")
        script.write_text(observe(script.read_bytes()))
        return lab

    return bound(probe.checks, original=SimpleNamespace(stage=stage), VERIFY=expected)(args)


def failed(folder):
    record = load(folder / "022.json")
    require(
        record["batch"] == probe.BATCH
        and record["group"] == "D"
        and record["scenarios"] == [folder.name]
        and record["entry"] == digest(Path(probe.__file__))
        and record["manifest"] == digest(folder / "019.json"),
        "Wrong first attempt",
    )
    return record["exit"] == 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("matrix", "checks_dir", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    args = parser.parse_args()
    failures = tuple(k for k in probe.NEW if failed(args.checks_dir / k))
    require(failures, "No failed checkpoint to diagnose")
    args.pair, args.checks = "D", True
    run = bound(probe.run, CASES=failures, checks=invoke, attempt=bound(probe.attempt, __file__=__file__))
    raise SystemExit(run(args))
