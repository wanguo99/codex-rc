"""Independent 022 D single-device restore and changed synthetic native account contrasts."""

import argparse
from pathlib import Path

from batch import require
from candidate_controls import bound
from decision_service_results import load
import import_022 as probe
import import_022_diagnose as diagnosis
from scripts.build.common import digest
from timing_review import change

OUTPUT = probe.ROOT / "docs/acceptance/022/import.json"
START = "async def exercise(root, binary, dist, host, case, listener):"
CALL = "            await legacy(root, port, binary, client, host, base, url, password)"
WINDOW = '''
def measure(state, base, host, stage):
    from time import time
    with StateRepository.inspect(state / DB) as db:
        counts = db.execute("""SELECT count(*), count(verified_at)
            FROM connection_attempts
            WHERE target_id=? AND created_at>? AND error_code IS NOT 'manual_disconnect'
              AND operation_id NOT GLOB 'recovery-*'""", (base.split("/")[-1], time()-300)).fetchone()
        pending = db.execute("""SELECT count(*) FROM restore_connection_checks
            JOIN approved_bindings USING(workspace_id,user_id,target_id)""").fetchone()[0]
    print("MARGIN", stage, *counts, pending, len(host.auth), len(host.paths), flush=True)
    return tuple(counts)


'''
SAME_DEVICE = """
        measure(cert.parent, base, host, "manual")
    await wait_disconnected(host)
    with start_rust(root, port, binary) as (_, cert, _):
        before = success(await client.get(base + "/status"))
        check(before["state"] == "offline" and before["errorCode"] is None, "offline before E00")
        await asyncio.sleep(0.4)
        check(len(host.auth) == len(host.paths) == 2, "no startup or GET dial")
        check(measure(cert.parent, base, host, "before") == (3,3), "one ordinary attempt available")
        await workspace(client, url, cert)
        second = await settled(client, base, "online")
        check(second["connectionEpoch"] and second["connectionEpoch"] != manual["connectionEpoch"]
              and second["operationId"] != manual["operationId"] and not second["errorCode"],
              "new epoch after explicit verification")
        check(success(await client.get("threads"))["items"][0]["available"], "verified directory")
        await workspace(client, url, cert)
        await asyncio.sleep(0.4)
        repeated = await settled(client, base, "online")
        check(repeated["connectionEpoch"] == second["connectionEpoch"]
              and repeated["operationId"] == second["operationId"]
              and len(host.auth) == len(host.paths) == 3, "deduplicated device")
        check(not host.responses and not host.calls("thread/resume") and not host.calls("turn/start"), "idle")
        check(measure(cert.parent, base, host, "after") == (4,4), "four verified attempts")
        print("MARGIN recovered", 1, 1, 1, flush=True)


"""


def margin(source):
    text = source.decode()
    begin = text.index("async def legacy(")
    end = text.index('            "H075 verifies once and preserves policy",', begin)
    first = text[begin : text.index("\n    await wait_disconnected(host)", end)]
    method = first.replace("async def legacy(", "async def same_device(", 1)
    method = "\n".join(line for line in method.splitlines() if not line.startswith("    #"))
    # Reuse the temporary password, idle restart and owner verification as-is.
    # The additional input uses the same device after a restart. No fresh H020.
    text = change(text, START, WINDOW + method + SAME_DEVICE + START)
    return change(text, CALL, CALL.replace("await legacy(", "await same_device("))


ORIGINAL = "                manual = await revalidate(client, host, base, url, cert, case)"
EXTRA = """                from rust_diff import CheckFailed
                first = None
                try:
                    manual = await revalidate(client, host, base, url, cert, case)
                except CheckFailed as err:
                    if (case != "changed_account" or
                        str(err) != "an incomplete operation or pending checkpoint blocks login, WSS and delayed recovery"):
                        raise
                    first = err
                    manual = await changed_after_failure(client, host, base, cert, case)"""
VERIFY = """async def changed_after_failure(client, host, base, cert, case):
    state = cert.parent
    status = success(await client.get(base + "/status"))
    check(status["state"] == "offline" and status["errorCode"] is None
          and not status["manuallyDisconnected"] and not status["connectionEpoch"]
          and not host.auth and not host.paths, "only the dedicated error is absent")
    print("MARGIN missing", 1, len(host.auth), len(host.paths), flush=True)
    check(extended_grant(state)[-1] is None, "missing original operation")
    previous = host.account
    reads = len(host.calls("account/read"))
"""
MANUAL = """    check(previous != host.account and len(host.calls("account/read")) > reads, "new native account read")
    check(manual["connectionEpoch"], "manual epoch")
    current = extended_grant(state)
    print("MARGIN changed", 1, len(host.auth), len(host.paths), int(current[:-1] == grant[:-1]),
          int(current[-1] is None), flush=True)
"""
PASSED = '    print("PASS import recovery", case, flush=True)'
RESTORE = """    if first is not None:
        print("MARGIN noTransfer", len(host.auth), len(host.paths), flush=True)
        raise first
"""


def account(source):
    text = source.decode()
    begin = text.index('    check(status["recoveryPolicy"] == "enabled", "preserve extended policy")')
    end = text.index("\n\n\nasync def restart_extended(", begin)
    grant = '    operation = None if case == "changed_account" else manual["operationId"]'
    suffix = change(text[begin:end], grant, MANUAL + grant)
    # Retain the first CheckFailed, run the independent manual branch only for
    # that exact failure, then re-raise it even if restart_extended succeeds.
    text = change(text, START, VERIFY + suffix + "\n\n\n" + START)
    text = change(text, ORIGINAL, EXTRA)
    return change(text, PASSED, RESTORE + PASSED)


INPUTS = {"temporary_check": margin, "changed_account": account}


def source_rows():
    public = load(OUTPUT)
    require(
        public["batch"] == probe.BATCH
        and public["pins"] == probe.reviewed(probe.original.IDENTITY)[0]
        and public["entry"] == digest(Path(probe.__file__))
        and public["diagnostic"] == digest(Path(diagnosis.__file__)),
        "Review input sources",
    )
    rows = {}
    for case in INPUTS:
        first, retry = [item for item in public["rows"] if item["case"] == case]
        require(
            first["group"] == retry["group"] == "D"
            and first["exit"] == retry["exit"] == 1
            and first["attempt"] == retry["first"]
            and first["service"]["fixture"] == probe.VERIFY,
            "Expected independently verified prior failure",
        )
        rows[case] = (first, retry)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("matrix", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    args = parser.parse_args()
    source_rows()

    def invoke(child):
        return bound(diagnosis.invoke, observe=INPUTS[child.case])(child)

    args.pair, args.checks = "D", True
    run = bound(
        probe.run,
        CASES=tuple(INPUTS),
        checks=invoke,
        attempt=bound(probe.attempt, __file__=__file__),
    )
    raise SystemExit(run(args))
