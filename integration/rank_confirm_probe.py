"""Temporary counters for the final rank gesture. Keep both CDP input and timeouts intact."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from batch import ROOT, git, require
from current_order import install_order
from paired import probe

CASE = "ranks-confirm"
SNAPSHOT = "63d8c612cc7a55634d9a74c7ee97e7e2c3e78a42"
PINS = "7b73c57cfefd52cd07a0a1e485b2f6ae6a04360f"
JS = "session_order_pair.mjs"
PY = "session_order_pair.py"
BASE = "registry_fixture.mjs"
RUNTIME = "runtime_pair.py"
PREFIX = Path("scripts/frontend_acceptance")
PROJECTED = "9a1e99c0f6eefc53dbbf2d47271654af0e0ff06f35686c56a832f49b2c7a44dc"
SOURCES = (PY, JS, BASE, RUNTIME, "runtime_pair_targets.py")
OBSERVE = """  const trace = globalThis.rankTrace = {
    routed: false, allowed: false, fetchedStatus: null, released: false, aborted: false,
    requests: 0, requestFailed: 0, pointers: null,
  }
  const pointerCounts = await page.evaluateHandle(() => {
    const eventCounts = {pointerdown:0, pointermove:0, pointerup:0, pointercancel:0, lostpointercapture:0}
    for (const name of Object.keys(eventCounts)) {
      document.addEventListener(name, e => {
        if (e.pointerType === 'touch') eventCounts[name]++
      }, {passive: true, capture: true})
    }
    return eventCounts
  })
  page.on('request', req => {
    if (req.url() === orderUrl) trace.requests++
  })
  page.on('requestfailed', req => {
    if (req.url() === orderUrl) trace.requestFailed++
  })
  try {
"""
END = """
  } finally {
    trace.pointers = await pointerCounts.jsonValue().catch(() => null)
  }"""
NATIVE = """        finally:
            import json
            import sys
            def counts(host):
                methods = ["turn/start","turn/steer","turn/interrupt","thread/start","thread/delete"]
                return dict(
                    scopedLists=sum(set(p.get("includedThreadIds",[])) == {ACTIVE,SAVED} for p in host.calls("thread/list")),
                    writes=sum(len(host.calls(method)) for method in methods),
                )
            print("INT.rank.native " + json.dumps([counts(host) for host in hosts]), file=sys.stderr, flush=True)
"""
CHILD = """        output, errors = await asyncio.wait_for(process.communicate(payload), 120)
        import sys
        print("INT.rank.child " + json.dumps(dict(
            exit=process.returncode, empty=not output, hasStderr=bool(errors),
        )), file=sys.stderr, flush=True)
"""


def replace(data, old, new):
    require(data.count(old) == 1, "Review changed rank fixture")
    return data.replace(old, new)


def projected():
    raw = {name: git(ROOT, "show", PINS + ":" + str(PREFIX / name)) for name in SOURCES}
    with TemporaryDirectory() as folder:
        root = Path(folder)
        scripts = root / PREFIX
        scripts.mkdir(parents=True)
        for name in (PY, JS):
            (scripts / name).write_bytes(raw[name])
        install_order(root, ["clients", CASE], "B")
        data = (scripts / JS).read_bytes()
        require(
            sha256(data).hexdigest() == PROJECTED and (scripts / PY).read_bytes() == raw[PY],
            "Different 010 geometry or Python",
        )
        return raw | {JS: data}


def traced(original):
    # Do not install new routes, change a response, or delay a gesture once started.
    js = original[JS].decode()
    start = "  const held = Promise.withResolvers(),"
    js = replace(js, start, OBSERVE + start)
    line = """      if (!primary.allow(route.request())) return route.fallback()
      const r = await route.fetch({ maxRedirects: 0 })"""
    js = replace(
        js,
        line,
        """      trace.routed = true
      trace.allowed = primary.allow(route.request())
      if (!trace.allowed) return route.fallback()
      const r = await route.fetch({ maxRedirects: 0 })
      trace.fetchedStatus = r.status()""",
    )
    abort = "      await route.abort('failed')"
    js = replace(js, abort, "      trace.released = true\n" + abort + "\n      trace.aborted = true")
    end = "\n}\nawait pair(() => device("
    js = replace(js, end, END + end)
    base = original[BASE].decode()
    emit = "    console.log(JSON.stringify(report))"
    base = replace(
        base, emit, "    if (globalThis.rankTrace) report.rankTrace = globalThis.rankTrace\n" + emit
    )
    py = original[PY].decode()
    a, b = py.index("        await probe("), py.index("        for host in hosts:")
    py = py[:a] + "        try:\n" + "".join("    " + s for s in py[a:b].splitlines(True)) + NATIVE + py[b:]
    runtime = replace(
        original[RUNTIME].decode(),
        "        output, _ = await asyncio.wait_for(process.communicate(payload), 120)\n",
        CHILD,
    )
    return {JS: js.encode(), BASE: base.encode(), PY: py.encode(), RUNTIME: runtime.encode()}


def observed(src, env, binary, folder, group, scenario, engine, view, count):
    require((group, engine, view) == ("B", "chromium", "touch"), "Unexpected rank run")
    if scenario != "clients":
        require(
            scenario == CASE and src.resolve() == src and not src.is_relative_to(ROOT), "Use temporary source"
        )
        original = projected()
        for name, body in original.items():
            path = src / PREFIX / name
            require(
                path.resolve() == path and path.stat().st_nlink == 1 and path.read_bytes() == body,
                "Different driver",
            )
        for name, body in traced(original).items():
            (src / PREFIX / name).write_bytes(body)
    return probe(src, env, binary, folder, group, scenario, engine, view, count)
