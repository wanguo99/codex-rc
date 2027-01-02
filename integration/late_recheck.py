"""INT-038. Match the held POST by object and verify issuance even if the browser fails."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

from batch import BE, ROOT, git, read_pins, require
from candidate_controls import bound
import candidate_timing as timing
from evidence import checked_group, context
from scripts.build.common import digest
from timing_review import SCRIPTS, change

ADAPTER = "81e71b8e51247b84e9bafa1309ed6352cd61526defebe8a90f69a804f3111d40"
WRAPPER = "6ff4bab7e22c1ac500daf1e6713fb38faa13230b228f950cad875b3e8334d46e"
JS = "scripts/rust_late_browser.mjs"
PY = "scripts/test_rust_late.py"
PINS = ROOT / "integration/batches/017.json"

MONITOR = """  const first = performance.now()
  const seen = { switch: Number(switching) }
  const mark = key => { seen[key] ??= Math.floor(performance.now() - first) }
  let request
  page.on('request', req => {
    if (req.url() === issue && req.method() === 'POST') {
      if (request) return mark('duplicate')
      request = req
      mark('post')
    }
  })
  page.on('requestfailed', req => {
    if (req !== request) return
    mark('failed')
    seen.aborted = Number(req.failure()?.errorText === 'net::ERR_ABORTED')
  })
  page.on('requestfinished', req => { if (req === request) mark('finished') })
  page.on('response', r => {
    if (r.request() === request) {
      mark('response')
      seen.status = r.status()
    }
  })
  page.on('framenavigated', frame => { if (frame === page.mainFrame()) mark('navigated') })
  page.on('crash', () => mark('crash'))
  page.on('close', () => mark('closed'))
  onFrame = () => mark('frame')
  await page.evaluate(issue => {
    const browser = window.lateCheck = {}
    const fetch = window.fetch
    window.fetch = function (...args) {
      const result = fetch.apply(this, args)
      if (args[1]?.method === 'POST' && new URL(args[0], location.href).href === issue) {
        browser.started = 1
        args[1].signal?.addEventListener('abort', () => { browser.abort = 1 }, {once: true})
        result.then(response => {
          browser.received = response.status
          const read = response.json
          response.json = function (...params) {
            const task = read.apply(this, params)
            task.then(() => { browser.parsed = 1 }, () => { browser.parseFailed = 1 })
            return task
          }
        }, () => { browser.rejected = 1 })
      }
      return result
    }
  }, issue)
  const snapshot = async suffix => {
    if (page.isClosed()) return mark('closed')
    const fields = await page.evaluate(() => ({
      ...window.lateCheck,
      rendered: Number(window.secretRendered === true),
      watched: Number(typeof window.secretRendered === 'boolean'),
      visible: document.querySelectorAll('input[readonly]').length,
    }))
    for (const [key,value] of Object.entries(fields)) seen[key+suffix] = value
  }
  try {
  const [route] = await Promise.all([pending, create.click()])
  assert.equal(route.request(), request)
  mark('captured')"""

LATE = """  mark('delivery')
  let released = false
  const unlock = async () => {
    released = true
    mark('unlock')
    const identity = await releaseIdentity()
    seen.alternate = Number(identity.user?.username === 'alternate')
    assert.equal(seen.alternate, 1)
    mark('identity')
  }
  const [delivered] = await Promise.all([
    page.waitForResponse(r => r.request() === request),
    (switching && rust && __CANCEL__ ? route.abort('aborted') : route.fulfill({ response })).then(async () => {
      mark(switching && rust && __CANCEL__ ? 'injected' : 'fulfilled')
      if (switching && __EARLY__) await unlock()
    }),
  ]).catch(async error => {
    if (error.name === 'TimeoutError') mark('timeout')
    await snapshot('AtError')
    if (switching && !released) {
      try { await unlock() } catch { mark('unlockError') }
    }
    throw error
  })"""

END = """  assert.equal(blocked, false)
  mark('completed')
  } finally {
    try { await snapshot('') } finally { console.log('INT late ' + JSON.stringify(seen)) }
  }
  await context.close()"""

POST = """                try:
                    await browser(url, password, alternate, bool(binary))
                finally:
                    tickets = success(await actor.get(TICKETS))["items"]
                    own = sorted(t["username"] for t in tickets)
                    other = success(await peer.get(TICKETS))["items"]
                    post = dict(rust=int(bool(binary)), count=len(own), switched=own.count("late-switch"),
                                exposed=sum("code" in t for t in tickets), peer=len(other))
                    print("INT post " + json.dumps(post), flush=True)
                    check(own == ["close", "early", "late-logout", "late-switch", "timeout"],
                          "one issuance per submission")
                    check(not post["exposed"], "private readback")
                    check(other == [], "other administrator")"""


def browser(raw, early, cancel):
    require(sha256(raw).hexdigest() == SCRIPTS["late"][1], "Review late browser fixture")
    code = raw.decode()
    for old, new in (
        ("{ url, password, alternate }, switching", "{ url, password, alternate, rust }, switching"),
        (
            "  page.setDefaultTimeout(12000)",
            """  page.setDefaultTimeout(12000)
  let onFrame = () => {}
  page.on('websocket', socket => socket.on('framereceived', () => onFrame()))""",
        ),
        ("  const [route] = await Promise.all([pending, create.click()])", MONITOR),
        ("  assert.ok(late.username === name", "  mark('service')\n  assert.ok(late.username === name"),
        ("  if (switching) await holdIdentity()", "  if (switching) { await holdIdentity(); mark('held') }"),
        (
            "  const [delivered] = await Promise.all([issued(), route.fulfill({ response })])",
            LATE.replace("__EARLY__", json.dumps(early)).replace("__CANCEL__", json.dumps(cancel)),
        ),
        ("    stage = 'reenter'", "    await snapshot('BeforeReenter')\n    stage = 'reenter'"),
        (
            "  if (switching) assert.equal((await releaseIdentity()).user.username, 'alternate')",
            "  if (switching && !released) await unlock()",
        ),
        ("  assert.equal(blocked, false)\n  await context.close()", END),
    ):
        code = change(code, old, new)
    return code.encode()


def driver(raw):
    require(sha256(raw).hexdigest() == WRAPPER, "Review ticket verification fixture")
    code = raw.decode()
    code = change(
        code, "def browser(url, password, alternate):", "def browser(url, password, alternate, rust):"
    )
    code = change(code, '"alternate": alternate}', '"alternate": alternate, "rust": rust}')
    code = change(
        code,
        '    check(process.returncode == 0, "browser probe " + stage.decode().strip())',
        """    for line in stage.decode().splitlines():
        if line.startswith("INT late "):
            print(line, flush=True)
    check(process.returncode == 0, "browser probe failed")""",
    )
    return change(
        code,
        code[
            code.index("                await browser(url, password, alternate)") : code.index("\n    print(")
        ],
        POST,
    ).encode()


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("adapter", type=Path)
    parser.add_argument("output", type=Path)
    variants = parser.add_mutually_exclusive_group()
    variants.add_argument(
        "--early", action="store_true", help="Release the identity lock after route.fulfill"
    )
    variants.add_argument(
        "--cancel", action="store_true", help="Negative control only. Abort the held Rust POST after 201"
    )
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    args = parser.parse_args()
    matrix = args.matrix.resolve(strict=True)
    adapter = args.adapter.resolve(strict=True)
    require(digest(adapter) == ADAPTER, "Use the reviewed service_lab.py with the 017 patch")
    output = args.output.absolute()
    require(
        not output.exists() and output.resolve() == output and output.is_relative_to(ROOT / ".local"),
        "New private local output required",
    )
    pins = read_pins(PINS)
    target, proof = checked_group(matrix, context(matrix, pins), "D")
    published = json.loads((ROOT / "docs/acceptance/017/matrix.json").read_bytes())
    require(proof == published["groups"]["D"], "Wrong D artifact")
    raw = git(ROOT, "show", pins[BE] + ":" + JS)
    wrapper = git(ROOT, "show", pins[BE] + ":" + PY)
    js = browser(raw, args.early, args.cancel)
    py = driver(wrapper)

    def prepare(ns):
        subprocess.run(
            [
                sys.executable,
                "-EsB",
                adapter,
                PINS,
                matrix,
                output,
                "--pair",
                "D",
                "--suite",
                "late",
                "--jobs",
                "1",
                "--stage-only",
                "--browsers",
                ns.browsers,
            ],
            check=True,
        )
        path = output / "lab" / PY
        require(path.read_bytes() == wrapper, "Wrong staged verification fixture")
        path.write_bytes(py)
        return 0

    run = bound(timing.execute, service_lab=SimpleNamespace(run=prepare))
    status = run(matrix, PINS, "D", target, output, "late", (JS, raw, js), args.browsers.resolve(strict=True))
    require(digest(target / "backend/codex-rc") == proof["binarySha256"], "Changed binary")
    log = output / "captures/late.log"
    report = dict(
        batch=published["batch"],
        run=proof["run"],
        adapter=ADAPTER,
        early=args.early,
        cancel=args.cancel,
        exit=status,
        browser=sha256(js).hexdigest(),
        driver=sha256(py).hexdigest(),
        log=digest(log),
    )
    report["events"] = facts(log.read_text())
    with (output / "late.json").open("x") as stream:
        print(json.dumps(report, separators=(",", ":")), file=stream)
    print(json.dumps(report["events"]))
    if not status:
        require(not args.cancel, "Dropped response was accepted")
        validate(report["events"])
    return status


def facts(log):
    rows = []
    labels = set(
        "switch post duplicate failed aborted injected finished response status navigated crash closed frame captured service held delivery unlock alternate identity fulfilled timeout unlockError completed".split()
    )
    labels.update(
        k + suffix
        for suffix in ("", "AtError", "BeforeReenter")
        for k in (
            "started",
            "abort",
            "received",
            "parsed",
            "parseFailed",
            "rejected",
            "rendered",
            "watched",
            "visible",
        )
    )
    for line in log.splitlines():
        if not line.startswith(("INT late ", "INT post ")):
            continue
        _, kind, text = line.split(" ", 2)
        item = json.loads(text)
        if kind == "late":
            require(item.keys() <= labels, "Unexpected event")
        else:
            require(item.keys() == {"rust", "count", "switched", "exposed", "peer"}, "Unexpected post")
        require(all(type(n) is int and 0 <= n <= 120000 for n in item.values()), "Unexpected value")
        rows.append(dict(kind=kind, **item))
    return rows


def validate(rows):
    """A zero exit alone cannot bind the right response, account and postconditions."""
    require(len(rows) == 6, "Incomplete observations")
    for rust in (0, 1):
        logout, switch, post = rows[3 * rust : 3 * rust + 3]
        require(
            post == dict(kind="post", rust=rust, count=5, switched=1, exposed=0, peer=0),
            "Incomplete or unsafe readback",
        )
        for action, row in enumerate((logout, switch)):
            require(row.get("kind") == "late" and row.get("switch") == action, "Wrong observation")
            bad = {"timeout", "crash", "closed", "duplicate", "failed", "injected", "unlockError"}
            require(not bad.intersection(row), "Unexpected transport failure")
            keys = ["post", "captured", "service", "delivery", "response", "completed"]
            require(set(keys) | {"fulfilled", "finished"} <= row.keys(), "Missing transport observations")
            times = [row[k] for k in keys]
            require(sorted(times) == times and row.get("status") == 201, "Wrong POST response")
            require(row.get("visible") == row.get("rendered") == 0, "Unexpected ticket exposure")
            suffix = "BeforeReenter" if action else ""
            for field, expected in dict(
                started=1, received=201, parsed=1, watched=1, visible=0, rendered=0
            ).items():
                require(row.get(field + suffix) == expected, "Missing browser proof")
            if action:
                require(
                    {"held", "unlock", "identity"} <= row.keys()
                    and row["held"] <= row["delivery"] <= row["unlock"] <= row["identity"]
                    and row.get("alternate") == 1,
                    "Missing identity proof",
                )


if __name__ == "__main__":
    raise SystemExit(main())
