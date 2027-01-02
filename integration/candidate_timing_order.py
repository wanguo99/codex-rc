"""Observe only HTTP operation classes during the existing keyboard edge checks."""

from hashlib import sha256
import json
import re

from batch import ROOT, git, require
from service_lab import REFRESH_MAIN
from timing_review import change

FILE = "scripts/rust_order_keys.mjs"
DRIVER = "671773db0199cad490c3e158fac109c201a78d7a488cf428fb2869be68face6c"
CONTRACT = "65ab3a7c46907479b0897bcb26eca672b448dcc00c46ade758955e0a3cfe497e"
STEPS = ("Python cross", "Rust cross", "Python single", "Rust single")
METHODS = ("GET", "PATCH", "POST", "PUT", "DELETE", "other")
PREFIX = "INT order edge "


def operations():
    raw = git(ROOT, "show", REFRESH_MAIN + ":docs/product-inventory/contracts/web.jsonl")
    require(sha256(raw).hexdigest() == CONTRACT, "Changed operation list")
    routes = {}
    for data in map(json.loads, raw.splitlines()):
        if not data["id"].startswith("H"):
            continue
        for signature in data["transport"]:
            method, path = signature.split(" ", 1)
            if method in ("GET", "PATCH"):
                parts = [None if k.startswith("{") else k for k in path.split("/")]
                routes[data["id"]] = [method, parts]
    require(routes["H114"] == ["PATCH", ["", "api", "v2", "session-order"]], "Different ordering operation")
    return routes


# Classification happens after the original assertions. Do not delay the key
# handler, intercept a response, touch request bodies, or serialize any URLs.
WATCH = """  const samples = []
  const startWrites = writes
  let keyIndex = 0
  let phase = 'press'
  let completed = 0
  const count = (request) => samples.push([keyIndex, phase, request])
  page.on('request', count)"""
REPORT = """    page.off('request', count)
    const codes = __CODES__
    const counters = samples.map(([index, step, req]) => {
      const method = ['GET', 'PATCH', 'POST', 'PUT', 'DELETE'].includes(req.method()) ? req.method() : 'other'
      const url = new URL(req.url())
      const fields = url.pathname.split('/')
      let code = 'other'
      if (url.origin === origin) {
        const match = Object.entries(codes).find(([, [m, parts]]) =>
          m === method && fields.length === parts.length &&
          parts.every((part, i) => part === null ? Boolean(fields[i]) : part === fields[i]))
        if (match) code = match[0]
        else if (method === 'GET' && fields[1] === 'assets') code = 'asset'
      }
      return [index, step, method, code]
    })
    console.error('INT order edge ' + JSON.stringify({
      mode, completed, writes: writes - startWrites, total: requests.length, counters,
    }))"""


def script(raw):
    require(sha256(raw).hexdigest() == DRIVER, "Different keyboard fixture")
    code = raw.decode()
    subscribe = "  page.on('request', observe)"
    press = "      await rows(page).nth(index).press(key)"
    assertion = "      assert.deepEqual(requests, [], key + ' past the edge must not issue a request')"
    release = "    page.off('request', observe)"
    code = change(code, subscribe, subscribe + "\n" + WATCH)
    code = change(
        code, press, "      keyIndex = index\n      phase = 'press'\n" + press + "\n      phase = 'visible'"
    )
    code = change(code, assertion, assertion + "\n      completed++")
    payload = REPORT.replace("__CODES__", json.dumps(operations(), sort_keys=True))
    return change(code, release, release + "\n" + payload).encode()


def check(row, mode):
    require(
        row.keys() == {"mode", "completed", "writes", "total", "counters"} and row["mode"] == mode,
        "Unexpected edge record",
    )
    require(
        all(type(row[k]) is int and row[k] >= 0 for k in ("completed", "total", "writes"))
        and row["completed"] <= 2
        and type(row["counters"]) is list
        and row["total"] == len(row["counters"]),
        "Wrong edge counters",
    )
    codes = operations()
    for index, phase, method, op in row["counters"]:
        require(
            type(index) is int
            and index == row["completed"] < 2
            and phase in ("press", "visible")
            and method in METHODS
            and (
                op == "other"
                or (op == "asset" and method == "GET")
                or (op in codes and codes[op][0] == method)
            ),
            "Unknown edge sample",
        )
    if row["completed"] == 2:
        require(not row["total"] and not row["writes"], "Passed edge with traffic")


def result(raw, code, measured=True):
    """A failed phase never earns a PASS or infers a missing method."""
    completed, current, boundaries = 0, None, []
    for line in raw.splitlines():
        if line in STEPS:
            require(
                current is None and completed < len(STEPS) and line == STEPS[completed],
                "Unexpected order case",
            )
            current = line
            boundaries.append([])
        elif line.startswith(PREFIX):
            require(measured and current and len(boundaries[-1]) < 2, "Unbound edge measurement")
            row = json.loads(line[len(PREFIX) :])
            check(row, ("recent", "manual")[len(boundaries[-1])])
            boundaries[-1].append(row)
        elif line.startswith("PASS "):
            require(current and line == "PASS " + current, "Wrong order result")
            if measured:
                require([b["completed"] for b in boundaries[-1]] == [2, 2], "Incomplete boundaries")
            completed += 1
            current = None
    require(
        code in (0, 1) and (code or (completed == len(STEPS) and not current)), "Incomplete keyboard fixture"
    )
    data = dict(exit=code, complete=completed, lastStarted=current)
    if measured:
        data["boundaries"] = boundaries
    if code:
        key = re.findall(r"(ArrowUp|ArrowDown) past the edge must not issue a request", raw)
        observed = re.findall(r"^\s*actual: \[ ([A-Z', ]+) \],?$", raw, re.MULTILINE)
        if len(key) == len(observed) == 1 and re.search(r"^\s*expected: \[\],?$", raw, re.MULTILINE):
            methods = re.findall(r"'([A-Z]+)'", observed[0])
            require(methods and all(m in METHODS for m in methods), "Wrong original methods")
            data.update(key=key[0], methods=methods)
            if measured:
                require(
                    current
                    and boundaries[-1]
                    and boundaries[-1][-1]["completed"] == int(key[0] == "ArrowDown")
                    and [x[2] for x in boundaries[-1][-1]["counters"]] == methods,
                    "Mismatch with the original assertion",
                )
        else:
            data["otherFailure"] = True
    return data
