"""022 INT-089 and INT-090. Record stored state around each independent receipt read."""

import argparse
from pathlib import Path

from batch import require
from candidate_controls import bound
import integrity_022 as base
from scripts.build.common import digest
from timing_review import change

CASES = {"integrity_022_trace_probe": "INT-089/090"}
JOBS = ("fresh", "expired", "retry-first", "unknown", "blank-batch", "blank-operation", "blank-all")
TESTS = """
    fresh = "state='awaiting_confirmation'"
    expired = fresh + ",updated_at=1"
    tests = (
        ("fresh", [(receipt, fresh)]),
        ("expired", [(receipt, expired)]),
        ("retry-first", [(receipt, expired)]),
        ("unknown", [(receipt, "state='unknown',updated_at=1")]),
        ("blank-batch", [(batch,blank)]),
        ("blank-operation", [(receipt,blank)]),
        ("blank-all", [(batch,blank),(receipt,blank),((*receipt[:2],first),blank)]),
    )

    def state():
        value, updated, action = t.db.execute(
            "SELECT state,updated_at,action FROM central_operations WHERE operation_id=?", (op,)
        ).fetchone()
        check(action=="archive" and value in ("confirmed","unknown","awaiting_confirmation"), "operation")
        return [value, updated==1]

    def result(reply):
        payload=reply.json()
        items=payload.get("items",[])
        check(not items or [v["operationId"] for v in items]==[first,op],"wrong operation")
        states=[v["state"] for v in items]
        check(set(states)<={"confirmed","unknown","awaiting_confirmation"},"unexpected state")
        check("x-rc-stub" not in reply.headers, "stub")
        return [reply.status_code,visible(reply),states,payload.get("phase")=="unverified"]
"""
WATCH = """            samples=[state()]
            control=success(await peer.get("auth/session"))
            check(control["authenticated"] and control["deviceId"]==reader,"wrong reader")
            samples.append(state())
            order=["H053","H054"] if name=="retry-first" else ["H054","H053"]
            replies=[]
            for request in order:
                reply=await peer.get(url) if request=="H054" else await t.client.post(t.base+"/batch",json=body)
                replies.append(result(reply))
                samples.append(state())
            unchanged=before==snapshot(t.db)
"""


def prepare(src, group, pins):
    fields = base.prepare(src, group, pins)
    require(
        fields[base.ACTIVE + ".py"] == "748786c61d9652639e4430b3da09b1e4bcebaafdfdd1d79d96dcf201880dbb1d",
        "Review baseline probe",
    )
    code = (src / (base.ACTIVE + ".py")).read_text()
    for start, stop, new in (
        ("    tests = (", "    for name, changes in tests:", TESTS),
        ("            read = await peer.get(url)", "        restored = await peer.get(url)", WATCH),
        (
            "            read=read.status_code,",
            "            restored=restored.status_code",
            "            samples=samples,order=order,replies=replies,unchanged=unchanged,\n",
        ),
    ):
        code = change(code, code[code.index(start) : code.index(stop)], new)
    path = src / (next(iter(CASES)) + ".py")
    compile(code, path.name, "exec")
    path.write_text(code)
    return fields | {path.name: digest(path), Path(base.__file__).name: digest(Path(base.__file__))}


def expected(kind):
    require(kind in JOBS, "Unexpected control")
    blank = kind.startswith("blank-")
    valid = kind == "unknown"
    value = "confirmed" if blank else "unknown" if valid else "awaiting_confirmation"
    sample = [value, kind not in ("fresh",) and not blank]
    order = ["H053", "H054"] if kind == "retry-first" else ["H054", "H053"]
    replies = [
        [200, True, ["confirmed", "unknown"], False] if valid else [404, False, [], op == "H053"]
        for op in order
    ]
    return dict(
        case=kind,
        samples=[sample] * 4,
        order=order,
        replies=replies,
        unchanged=True,
        restored=True,
        archive=2,
        unarchive=1,
    )


observations = bound(base.observations, ACTIVE=next(iter(CASES)), JOBS=JOBS)
conforms = bound(base.conforms, ACTIVE=next(iter(CASES)), JOBS=JOBS, expected=expected)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--groups", nargs="+", choices=tuple("ABCD"), required=True)
    args = cli.parse_args()
    invoke = bound(
        base.run,
        CASES=CASES,
        prepare=prepare,
        observations=observations,
        conforms=conforms,
        __file__=__file__,
    )
    raise SystemExit(invoke(args.matrix, args.output, args.groups, CASES))
