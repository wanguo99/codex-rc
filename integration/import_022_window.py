"""Observe the ordinary attempt window after temporary_check times out. Do not change any limit."""

import argparse
from pathlib import Path

from batch import require
from candidate_controls import bound
from decision_service_results import load
import import_022 as probe
import import_022_diagnose as diagnosis
from scripts.build.common import digest
from timing_review import change

WAIT = '            second = await settled(fresh, base, "online")'
TRACE = f'''            try:
    {WAIT}
            except TimeoutError:
                # Match the regular attempt filter in rust/src/connections/attempts.rs.
                from time import time
                last = success(await fresh.get(base + "/status"))
                with StateRepository.inspect(cert.parent / DB) as db:
                    counts = db.execute("""SELECT count(*), count(verified_at)
                        FROM connection_attempts
                        WHERE target_id=? AND created_at>? AND error_code IS NOT 'manual_disconnect'
                          AND operation_id NOT GLOB 'recovery-*'""", (base.split("/")[-1], time()-300)).fetchone()
                    pending = db.execute("""SELECT count(*) FROM restore_connection_checks
                        JOIN approved_bindings USING(workspace_id,user_id,target_id)""").fetchone()[0]
                print("IMPORT window", *counts, pending, len(host.auth), len(host.paths), flush=True)
                print("IMPORT timeout", int(last["state"] == "failed"), int(last["state"] == "offline"),
                      int(last["errorCode"] == "codex_verification"), int(last["errorCode"] is None),
                      int(bool(last["connectionEpoch"])), flush=True)
                raise'''


def observe(original):
    return change(diagnosis.observe(original), WAIT, TRACE)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("matrix", "probes", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    args = parser.parse_args()
    case = "temporary_check"
    folder = args.probes / case
    record = load(folder / "022.json")
    require(
        record["batch"] == probe.BATCH
        and record["group"] == "D"
        and record["scenarios"] == [case]
        and record["entry"] == digest(Path(diagnosis.__file__))
        and record["manifest"] == digest(folder / "019.json")
        and record["exit"] == 1,
        "Expected an independent failed temporary check",
    )
    log = (folder / "captures/import_recovery.log").read_text()
    require(WAIT.strip() in log and log.rstrip().endswith("\nTimeoutError"), "Review new failure")
    args.pair, args.checks = "D", True
    run = bound(
        probe.run,
        CASES=(case,),
        checks=bound(diagnosis.invoke, observe=observe),
        attempt=bound(probe.attempt, __file__=__file__),
    )
    raise SystemExit(run(args))
