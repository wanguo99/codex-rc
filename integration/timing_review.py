"""Add fixed, value-free observations to two isolated D-side timing probes."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
from hashlib import sha256

from batch import ROOT, BE, git, require
from evidence import checked_group, context
from frontend_increment import reviewed
from scripts.build.artifacts import manifest
from scripts.build.common import digest
import service_lab

SCRIPTS = {
    "late": ("rust_late_browser.mjs", "238bfc10ab8b72a3aa0b8126341ede847bebd86f968f03498343b251f7573060"),
    "chat_controls": (
        "rust_chat_controls.mjs",
        "d5dcdf59145ef487bc25df8130ab37fdfb6baf315174bb456ad9dc48c25c986d",
    ),
}
LATE = """  const state = { response: 0, fulfilled: 0, failed: 0, timeout: 0 }
  page.on('requestfailed', (req) => {
    if (req === route.request()) state.failed++
  })
  const [delivered] = await Promise.all([
    issued().then((r) => { state.response++; return r }),
    route.fulfill({ response }).then(() => { state.fulfilled++ }),
  ]).catch((err) => {
    state.timeout = Number(err.name === 'TimeoutError')
    stage += ' timing ' + JSON.stringify(state)
    throw err
  })"""
TOUCH = """  if (mobile) await page.addInitScript(() => {
    const stats = { start: 0, move: 0, end: 0, cancel: 0, swipe: 0 }
    for (const kind of ['start','move','end','cancel']) {
      window.addEventListener('touch' + kind, (event) => {
        if (kind === 'start') {
          for (const k of Object.keys(stats)) stats[k] = 0
        }
        stats[kind]++
      }, { capture: true, passive: true })
    }
    new MutationObserver((items) => { stats.swipe += items.length }).observe(
      document, { attributes: true, subtree: true, attributeFilter: ['data-swipe'] })
    window.__gestureCounts = stats
  })"""
PANEL = """  await panel.waitFor({ state: 'detached' }).catch(async (err) => {
    const state = await page.evaluate(() => ({
      ...window.__gestureCounts,
      plans: document.querySelectorAll('.plan-window').length,
      menus: document.querySelectorAll('.session-menu-dialog').length,
    }))
    stage += ' timing ' + JSON.stringify(state)
    throw err
  })"""


def change(raw, old, new):
    require(raw.count(old) == 1, "Review fixture changed")
    return raw.replace(old, new)


HIT = """
          const target = event.target
          const hit = (selector) => Number(Boolean(target.closest(selector)))
          stats.header = hit('.plan-window .dialog-header')
          stats.body = hit('.plan-window .dialog-body')
          stats.heading = hit('h1,h2,h3,h4,h5,h6')
          stats.control = hit('input,textarea,select,button,label,a,summary,[contenteditable],[role=slider]')
          stats.selected = Number(window.getSelection()?.isCollapsed === false)
          stats.touches = event.touches.length
          stats.edge = Number(event.touches[0].clientX < 24 || event.touches[0].clientX > innerWidth - 24)
          stats.overflow = 0
          for (let el = target; el && !el.classList.contains('task-layer'); el = el.parentElement) {
            if (el.scrollWidth > el.clientWidth + 1 && /auto|scroll/.test(getComputedStyle(el).overflowX)) {
              stats.overflow++
            }
          }"""


BODY = """  const y = content ? await target.evaluate((_, x) => {
    const area = document.querySelector('.plan-window .dialog-body').getBoundingClientRect()
    for (let y = Math.ceil(area.top) + 10; y < Math.min(innerHeight, area.bottom) - 10; y += 8) {
      const el = document.elementFromPoint(x, y)
      if (!el?.closest('.plan-window .dialog-body')) continue
      if (el.closest('input,textarea,select,button,label,a,summary,[contenteditable],[role=slider]')) continue
      return y
    }
    throw new Error('No non-interactive plan content at original x')
  }, start) : box.y + Math.min(55, box.height / 2)"""
VERIFY_TOUCH = """
  const hit = await page.evaluate(() => window.__gestureCounts)
  assert.deepEqual(
    [hit.body, hit.header, hit.control, hit.edge, hit.selected, hit.touches, hit.start, hit.end, hit.cancel],
    [1, 0, 0, 0, 0, 1, 1, 1, 0],
  )
  assert.ok(hit.move > 0 && hit.swipe > 0)
"""


CLEARANCE = """    const controls = Array.from(document.querySelectorAll(
      '.plan-window :is(input,textarea,select,button,label,a,summary,[contenteditable],[role=slider])'
    )).flatMap(el => Array.from(el.getClientRects()))
    let best = 0
    let position
"""


STABLE = """    let stable = 0
    let previous = ''
    for (let n = 0; n < 30 && stable < 3; n++) {
      await new Promise(requestAnimationFrame)
      const items = document.querySelectorAll('.plan-window :is(.dialog-body,button,summary,h2)')
      const boxes = Array.from(items, el => {
        const box = el.getBoundingClientRect()
        return [box.x, box.y, box.width, box.height, el.scrollTop]
      })
      const now = JSON.stringify(boxes)
      stable = now === previous && !document.querySelector('[data-swipe]') ? stable + 1 : 0
      previous = now
    }
    if (stable < 3) throw new Error('Unstable plan content')
"""


def body_source(code, clearance, settled):
    code = change(
        code,
        "async function drag({ cdp }, target, start, distance) {",
        "async function drag({ cdp }, target, start, distance, content = false) {",
    )
    sample = BODY
    if settled:
        sample = change(
            sample, "target.evaluate((_, x) => {\n", "target.evaluate(async (_, x) => {\n" + STABLE
        )
    if clearance:
        sample = change(sample, "    for (let y =", CLEARANCE + "    for (let y =")
        sample = change(
            sample,
            "      return y\n    }",
            """      const margin = Math.min(y-area.top,area.bottom-y,...controls.map(r =>
        Math.hypot(Math.max(0, r.left-x, x-r.right), Math.max(0, r.top-y, y-r.bottom))))
      if (margin > best) { best = margin; position = y }
    }
    if (best >= 24) return position""",
        )
    code = change(code, "  const y = box.y + Math.min(55, box.height / 2)", sample)
    code = change(code, "await drag(phone, title, 75, 170)", "await drag(phone, title, 75, 170, true)")
    return change(code, PANEL, PANEL + VERIFY_TOUCH)


def observe(case, raw, locate=False, body=False, clearance=False, settled=False):
    require(sha256(raw).hexdigest() == SCRIPTS[case][1], "Unreviewed source")
    require(not locate or case == "chat_controls", "Unexpected touch measurement")
    require(not body or locate, "Body trial needs touch measurement")
    require(not clearance or body, "Clearance trial needs body mode")
    require(not settled or clearance, "Stable trial needs clearance")
    code = raw.decode()
    if case == "late":
        return change(
            code, "  const [delivered] = await Promise.all([issued(), route.fulfill({ response })])", LATE
        )
    anchor = "  page.setDefaultTimeout(10000)"
    start = "for (const k of Object.keys(stats)) stats[k] = 0"
    touch = change(TOUCH, start, start + HIT) if locate else TOUCH
    code = change(code, anchor, anchor + "\n" + touch)
    code = change(
        code,
        "  await release(phone)\n  await panel.waitFor({ state: 'detached' })\n}\n\nasync function backFromMenu",
        "  await release(phone)\n" + PANEL + "\n}\n\nasync function backFromMenu",
    )
    return body_source(code, clearance, settled) if body else code


def evidence(case, text, code, locate=False):
    require(not locate or case == "chat_controls", "Unexpected touch measurement")
    require(code in (0, 1), "Unexpected process status")
    rows = re.findall(r" timing (\{[^\n{}]*\})", text)
    phases = {
        "late": ["PASS Python Chromium delivery", "PASS Rust Chromium delivery"],
        "chat_controls": [
            "PASS Python controls",
            "PASS Rust controls",
            "PASS Python disabled",
            "PASS Rust disabled",
        ],
    }[case]
    complete = [i for i, k in enumerate(phases) if k in text]
    require(complete == list(range(len(complete))), "Unknown order")
    result = dict(exit=code, complete=len(complete))
    if code == 0:
        require(not rows and len(complete) == len(phases), "Incomplete phases")
        return result
    if not rows:
        return dict(**result, otherFailure=True)
    require(len(rows) == 1, "Ambiguous result")
    state = json.loads(rows[0])
    fields = (
        "response fulfilled failed timeout" if case == "late" else "start move end cancel swipe plans menus"
    )
    if locate:
        fields += " header body heading control selected touches edge overflow"
    require(
        set(state) == set(fields.split()) and all(type(v) is int and 0 <= v <= 1000 for v in state.values()),
        "Unexpected fields",
    )
    steps = (
        ["late switch", "late logout"]
        if case == "late"
        else ["default swipe to plan and back", "menu to plan and back to the same menu"]
    )
    (label,) = [k for k in steps if (k + " timing ") in text]
    return dict(**result, step=label, counts=state)


MODES = {
    "timing": (False, False, False, False),
    "hit": (True, False, False, False),
    "body": (True, True, False, False),
    "clear": (True, True, True, False),
    "stable": (True, True, True, True),
}


def verify_trace(number, case, mode, out):
    """Recompute a published measurement from its original private directory."""
    pins, report = reviewed(number)
    runs = report["groups"]["D"]
    file = "scripts/" + SCRIPTS[case][0]
    raw = git(ROOT, "show", pins[BE] + ":" + file)
    probe = observe(case, raw, *MODES[mode])
    require(
        (out / "lab" / file).read_text() == probe
        and manifest(out / "lab/frontend/dist")["sha256"] == runs["frontendSha256"],
        "Wrong instrumented script or resources",
    )
    log = out / "captures" / (case + ".log")
    lines = (out / "result.log").read_text().splitlines()
    require(lines[0] == "Candidate " + runs["binarySha256"], "Wrong service")
    match = re.fullmatch(rf"1/1 {case} exit=([01]) seconds=\d+\.\d+", lines[1])
    require(match, "Wrong timing probe")
    code = int(match[1])
    require(lines[2:] == (["Failed suites: " + case] if code else []), "Wrong attempt footer")
    saved = json.loads((out / "observation.json").read_bytes())
    expected = dict(
        batch=report["batch"],
        group="D",
        run=runs["run"],
        case=case,
        original=SCRIPTS[case][1],
        probe=sha256(probe.encode()).hexdigest(),
        log=digest(log),
        **evidence(case, log.read_text(), code, MODES[mode][0]),
    )
    require(
        json.dumps(saved, sort_keys=True) == json.dumps(expected, sort_keys=True),
        "Different diagnostic counts",
    )
    return dict(mode=mode, sequence=digest(out / "result.log"), **expected)


def execute(args):
    os.umask(0o077)
    root = args.matrix.resolve(strict=True)
    out = args.folder.absolute()
    case = args.case
    pins, report = reviewed(args.number)
    target, proof = checked_group(root, context(root, pins), "D")
    require(proof == report["groups"]["D"], "Unknown service")
    ns = argparse.Namespace(
        matrix=root,
        folder=out,
        pins=ROOT / f"integration/batches/{args.number}.json",
        suite=[case],
        group=None,
        engine=None,
        legacy_markers=False,
        pair="D",
        browsers=args.browsers,
        synthetic_paste=False,
        observe_close=False,
        stage_only=True,
        adapt=False,
        jobs=1,
    )
    require(service_lab.run(ns) == 0, "Fixture staging failed")
    lab = out / "lab"
    path = "scripts/" + SCRIPTS[case][0]
    file = lab / path
    raw = git(ROOT, "show", pins[BE] + ":" + path)
    require(file.read_bytes() == raw, "Wrong test")
    trial = (args.locate, args.body, args.clearance, args.settled)
    file.write_text(observe(case, raw, *trial))
    binary = target / "backend/codex-rc"
    web = lab / "frontend"
    args0 = [
        lab / ".venv/bin/python",
        "-B",
        "scripts/rust_regression.py",
        binary,
        "--jobs",
        "1",
        "--frontend",
        web,
        "--browsers",
        args.browsers.resolve(strict=True),
        "--output",
        out / "captures",
        "--suite",
        case,
    ]
    env = dict(
        PATH="/usr/bin:/bin", LANG="C.UTF-8", HOME=str(out), TMPDIR=str(out), PYTHONDONTWRITEBYTECODE="1"
    )
    with (out / "result.log").open("xb") as log:
        proc = subprocess.run(
            args0, cwd=lab, env=env, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL
        )
    require(
        digest(binary) == proof["binarySha256"]
        and manifest(web / "dist")["sha256"] == proof["frontendSha256"]
        and file.read_text() == observe(case, raw, *trial),
        "Changed diagnostic inputs",
    )
    log = out / "captures" / (case + ".log")
    lines = (out / "result.log").read_text().splitlines()
    require(
        lines[0] == "Candidate " + proof["binarySha256"]
        and lines[1].startswith(f"1/1 {case} exit={proc.returncode} ")
        and lines[2:] == (["Failed suites: " + case] if proc.returncode else []),
        "Incomplete attempt",
    )
    record = dict(
        batch=report["batch"],
        group="D",
        run=proof["run"],
        case=case,
        original=SCRIPTS[case][1],
        probe=digest(file),
        log=digest(log),
        **evidence(case, log.read_text(), proc.returncode, args.locate),
    )
    with (out / "observation.json").open("x") as f:
        print(json.dumps(record, sort_keys=True, indent=2), file=f)
    print(case, record["exit"], record["complete"], record.get("counts"))
    return proc.returncode


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("number", choices=["008", "009"])
    p.add_argument("matrix", type=Path)
    p.add_argument("folder", type=Path)
    p.add_argument("case", choices=SCRIPTS)
    p.add_argument("--locate", action="store_true")
    p.add_argument("--body", action="store_true")
    p.add_argument("--clearance", action="store_true")
    p.add_argument("--settled", action="store_true")
    p.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    raise SystemExit(execute(p.parse_args()))
