"""Exercise only network and restart from the 023 Rust browser polling suite."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from batch import ROOT, git, require
from candidate_controls import bound
from goal_flows import replace_once
import order_023_seen as original
from scripts.build.common import digest
import seen_delta_023 as delta
import service_018 as service

SUITES = ("update_polling",)
BROWSER = "rust_update_polling.mjs"
WORKER = "test_rust_update_polling.py"
HASHES = {
    WORKER: "238c397bfa20226ea11b438413decad28519d71dcc0f3be1506f85cb4dc3c5a1",
    BROWSER: "d8352da26c931679bee08b07d1e9082f10bdaa7d6e5b7cbaa3bccb2a49c0d252",
    "rust_regression.py": service.DRIVER,
}
REGISTER = """
import sys
sys.path.insert(0,"scripts")
import rust_regression as driver
# Use the ordinary per-suite bwrap namespace and its read-only fixture mounts.
driver.SELF_ISOLATED.remove("update_polling")
assert "update_polling" not in driver.OPTIONS
driver.OPTIONS["update_polling"] = ["--candidate-only","--case","network","--case","restart"]
driver.main()
"""
OBSERVE = """
const tracked = new Map()
page.on('request', request => {
  if (request.url() !== identity) return
  const serial = tracked.size + 1
  tracked.set(request, serial)
  console.error('RC_ID', name, serial, 'begin', stage)
})
page.on('response', reply => {
  if (tracked.has(reply.request()))
    console.error('RC_ID', name, tracked.get(reply.request()), reply.status(), stage)
})
page.on('requestfailed', request => {
  if (tracked.has(request)) console.error('RC_ID', name, tracked.get(request), 'failed', stage)
})
"""
CUT = """
  if (name === 'restart') {
    await page.route(identity, route => route.abort('connectionreset'))
  }
"""


def source(pins):
    delta.change(pins)
    data = git(ROOT, "show", delta.DELTA + ":scripts/" + BROWSER)
    require(sha256(data).hexdigest() == delta.POLLING, "Unreviewed polling script")
    return data.decode()


def instrument(raw, mode):
    if mode == "baseline":
        return raw
    require(mode == "cut", "Unknown polling input")
    raw = replace_once(raw, "let stage = 'login'", "let stage = 'login'\n" + OBSERVE)
    point = "  stage = 'same origin and database restart'"
    return replace_once(raw, point, point + "\n" + CUT)


def stage(output, matrix, target, proof, pair, pins, env, *, mode):
    lab = service.stage(output, matrix, target, proof, pair, pins, env)
    base = lab / "scripts"
    for name, value in HASHES.items():
        p = base / name
        require(
            p.resolve() == p and p.stat().st_nlink == 1 and digest(p) == value, "Unexpected private fixture"
        )
    # Invoke only the original single-worker path. run_cases checks lo-only networking.
    worker = base / WORKER
    text = replace_once(
        worker.read_text(),
        'if Path("/.dockerenv").exists():',
        'if args.candidate_only and args.case == ["network", "restart"] and not Path("/run/systemd").exists():',
    )
    text = replace_once(
        text,
        '    modes = [] if args.candidate_only else ["--python-only"]',
        '    raise RuntimeError("Only the private Rust worker is allowed")',
    )
    worker.write_text(text)
    (base / BROWSER).write_text(instrument(source(pins), mode))
    with (output / "polling.json").open("x") as f:
        json.dump(dict(mode=mode, files={name: digest(base / name) for name in HASHES}), f)
    return lab


def run(args):
    args.matrix = args.matrix.resolve(strict=True)
    pins, *_ = original.candidate(args.matrix)
    source(pins)
    args.pair, args.suite = "D", SUITES
    require(not args.output.absolute().parent.stat().st_mode & 0o077, "Use a private parent")

    def prepare(*params):
        return stage(*params, mode=args.mode)

    execute = bound(
        service.execute,
        stage=prepare,
        command=bound(service.command, REGISTER=REGISTER),
        INVENTORY=original.INVENTORY,
    )
    checked = bound(
        service.reviewed,
        SUITES=SUITES,
        PINS=original.CONFIG,
        PIN_SHA=original.LOCK,
        INVENTORY=original.INVENTORY,
    )
    return bound(
        service.run, reviewed=checked, execute=execute, INVENTORY=original.INVENTORY, __file__=__file__
    )(args)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("matrix", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("mode", choices=("baseline", "cut"))
    p.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    raise SystemExit(run(p.parse_args()))
