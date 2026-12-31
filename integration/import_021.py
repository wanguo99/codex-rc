"""Exercise INT-016 via actual 021 upgrades and a single user reconnect."""

import argparse
from pathlib import Path

from batch import ROOT, require
from candidate_controls import bound
from decision_services import PINS, fixed
from evidence import context
import target_019_service as original
from timing_review import change


def first_read():
    script = original.import_browser()
    start = script.index(" const prior=statusReads.length")
    end = script.index(" const state=await read.json()", start)
    return change(
        script,
        script[start:end],
        """ await row.getByText('导入后需验证此连接',{exact:true}).waitFor()
 assert.equal(statusReads.length,1)
 const initial=await statusReads[0].response()
 assert.ok(initial && initial.status()===200)
 assert.equal((await initial.json()).errorCode,'import_verification_required')
 const [first]=await Promise.all([
   page.waitForRequest(r=>r.method()==='GET' && r.url()===link+'/status'),
   button(row,'详情').click()
 ])
 assert.equal(first,statusReads[1])
 const read=await first.response()
 assert.ok(read && read.request()===first)
 assert.equal(statusReads.length,2)
""",
    )


def run(args):
    pins = fixed("021")
    require(context(args.matrix, pins)[0]["batch"] == PINS["021"][1], "Wrong 021 matrix")
    require(args.pair in ("B", "D"), "Only B/D are built")
    args.mode = "upgrade" if args.pair == "B" else "import"
    reviewed = bound(original.reviewed, PINS=ROOT / "integration/batches/021.json", PIN_SHA=PINS["021"][0])
    hooks = dict(reviewed=reviewed, import_browser=original.import_browser if args.original else first_read)
    invoke = bound(original.invoke, **hooks, python_upgrade=bound(original.python_upgrade, **hooks))
    # Keep the original manifest format and name. Its batch and commits identify the actual input.
    return bound(original.run, reviewed=reviewed, invoke=invoke)(args)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--pair", choices=("B", "D"), required=True)
    cli.add_argument("--original", action="store_true", help="Reproduce the earlier 019 detail selector")
    cli.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    raise SystemExit(run(cli.parse_args()))
