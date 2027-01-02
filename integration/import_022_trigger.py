"""Contrast a public GET, a valid login without E00 and a prior owner stop on pending_check."""

import argparse
from pathlib import Path

from batch import require
from candidate_controls import bound
from decision_service_results import load
import import_022 as probe
import import_022_diagnose as diagnosis
from scripts.build.common import digest
from timing_review import change

LOGIN = '            client = await stack.enter_async_context(login(url, state, password, "worker"))'
PUBLIC = """            import httpx, ssl
            async with httpx.AsyncClient(verify=ssl.create_default_context(cafile=str(cert)), trust_env=False) as public:
                check((await public.get(url + "/api/v2/auth/session")).status_code == 200, "public session")
            await asyncio.sleep(3.4)
            print("IMPORT publicRead", len(host.auth), len(host.paths), flush=True)
            check(not host.auth and not host.paths, "no login or workspace yet")
"""
WORKSPACE = """    await workspace(client, url, cert)
    print("IMPORT workspace", len(host.auth), len(host.paths), flush=True)"""
WITHOUT = """    print("IMPORT loginOnly", len(host.auth), len(host.paths), flush=True)"""


def login(original):
    text = change(diagnosis.observe(original), LOGIN, PUBLIC + LOGIN)
    return change(text, WORKSPACE, WITHOUT)


def stop(original):
    text = change(
        diagnosis.observe(original),
        '        if case == "stop":\n            await disconnect(owner, base, host, ready)',
        '        if case in ("stop", "pending_check"):\n            await disconnect(owner, base, host, ready)',
    )
    # Preserve creation and validation of the pending row. Then apply the existing
    # "stop" expectations including login, E00 and the delayed restore window.
    anchor = '            checkpoint(state, case != "cleared_check")'
    text = change(text, anchor, anchor + '\n            case = "stop"')
    final = '        check(not host.auth and not host.paths, "no eligible proof or permission")'
    return change(
        text,
        final,
        final + '\n        print("IMPORT stopped", len(host.auth), len(host.paths), flush=True)',
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("matrix", "probes", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    args = parser.parse_args()
    case = "pending_check"
    folder = args.probes / case
    record = load(folder / "022.json")
    require(
        record["batch"] == probe.BATCH
        and record["group"] == "D"
        and record["scenarios"] == [case]
        and record["entry"] == digest(Path(diagnosis.__file__))
        and record["manifest"] == digest(folder / "019.json")
        and record["exit"] == 1,
        "Expected an independent failed pending check",
    )
    args.pair, args.checks = "D", True
    root = args.output.absolute()
    require(
        root.parent == root.parent.resolve(strict=True)
        and root.parent.is_relative_to(probe.ROOT / ".local")
        and (root.parent.stat().st_mode & 0o077) == 0
        and not root.is_relative_to(args.matrix.resolve()),
        "Private contrast directory required",
    )
    root.mkdir(mode=0o700)
    outcomes = []
    for observe in (login, stop):
        args.output = root / observe.__name__
        run = bound(
            probe.run,
            CASES=(case,),
            checks=bound(diagnosis.invoke, observe=observe),
            attempt=bound(probe.attempt, __file__=__file__),
        )
        outcomes.append(run(args))
    raise SystemExit(int(any(outcomes)))
