"""D and Python/B offline H027 CDP logpoints. Optional one-frame diagnostic."""

import argparse
import os
from pathlib import Path
import shutil
import sys

from batch import BE, ROOT, require
from h108_025 import inputs
from poll_025 import SCRIPTS, sandbox
from scripts.build.artifacts import manifest
from prepare_matrix import extract
from scripts.build.common import digest, read
from timing_review import change

# Exact 025 D bundle only. Never log URLs, cookies, identity fields or response data.
TRACE = r"""
  const client = await context.newCDPSession(page)
  const ids = []
  client.on('Debugger.scriptParsed', ({scriptId, url}) => {
    if (url.endsWith('/RcApp-Cuz6bR8r.js')) ids.push(scriptId)
  })
  page.on('console', event => {
    if (/^POLL:(join|frame|identity|lock|click|backoff):[0-9]+$/.test(event.text()))
      console.error(name, event.text())
  })
  await client.send('Debugger.enable')
  assert.equal(ids.length, 1)
  const scriptId = ids[0]
  const {scriptSource} = await client.send('Debugger.getScriptSource', {scriptId})
  for (const [kind, anchor] of [
    ['identity', 'pt?.resume;if(!(t&&ot&&ct&&ft()))return'],
    ['join', 't.add(a),r[u]("abort",a,{once:!0})'],
    ['lock', 'navigator.locks.request("codex-rc.browser"'],
    ['frame', 'window.requestAnimationFrame(a);e[u]("abort",a,{once:!0})'],
    ['backoff', 'ut(e?Math.min(S,n):S,r)'],
  ]) {
    const parts = scriptSource.split(anchor)
    assert.equal(parts.length, 2)
    const lines = parts[0].split('\n')
    const location = { scriptId, lineNumber: lines.length-1, columnNumber: lines.at(-1).length }
    const condition = '(console.debug("POLL:'+kind+':"+Date.now()),false)'
    const {actualLocation: r} = await client.send('Debugger.setBreakpoint', {location, condition})
    assert.ok(r.lineNumber === location.lineNumber && r.columnNumber < location.columnNumber + anchor.length)
  }
"""
CHECK = """
  const control = button(offlineShell, '重新连接')
  assert.equal(await control.count(), 1)
  const info = await control.evaluate(el => {
    el.addEventListener('click', e => {
      if (e.isTrusted) console.debug('POLL:click:'+Date.now())
    }, {capture:true,once:true})
    const {x,y,width,height} = el.getBoundingClientRect()
    return {
      directShell: el.matches('body > .login-shell > button'),
      enabled: !el.disabled && !el.closest('[inert]'),
      center: document.elementFromPoint(x+width/2,y+height/2) === el,
      time: Date.now(),
    }
  })
  console.error(name, 'control', JSON.stringify(info))
"""


def projection(script, frame=False):
    if frame:
        click = "button(offlineShell, '重新连接').click()"
        script = change(script, click, click + ".then(() => page.clock.runFor(16))")
    script = change(script, "  await watchClose()", TRACE + "\n  await watchClose()")
    stage = "  stage = 'explicit H027 after private restart'"
    script = change(script, stage, stage + "\n" + CHECK)
    return change(
        script,
        "  const line = error.stack",
        """  console.error(name, 'failure time', await page.evaluate(() => Date.now()))
  const line = error.stack""",
    )


def check_reference(row, pins, web):
    require(
        row["group"] == "python-B"
        and row["mode"] == "offline"
        and row["python"] == pins["main"]
        and row["fixture"] == pins[BE]
        and row["binary"] is None
        and row["web"] == web,
        "Expected Python source and 024 B dist",
    )


def python_sources(root):
    result = {}
    for path in root.rglob("*"):
        require(not path.is_symlink(), "Linked Python source")
        if path.is_file():
            result[path.relative_to(root)] = digest(path)
    require(result, "Missing Python source")
    return result


def run(args):
    out = args.output.resolve()
    source = args.source.resolve(strict=True) / ("python-B/src" if args.python_b else "D/src")
    require(
        __debug__ and os.geteuid() and sys.prefix != sys.base_prefix and out.is_relative_to(ROOT / ".local"),
        "Use private non-root Python and fresh output",
    )
    pins, _, proof = inputs(args.matrix.resolve(strict=True), "D")
    if args.python_b:
        web = read(ROOT / "docs/acceptance/024/matrix.json")["groups"]["B"]["frontendSha256"]
        check_reference(read(source.parent / "offline.json"), pins, web)
        require(web == proof["frontendSha256"] and not (source / "candidate").exists(), "Wrong B dist")
    else:
        require(digest(source / "candidate") == proof["binarySha256"], "Wrong D candidate")
    require(
        manifest(source / "frontend/dist")["sha256"] == proof["frontendSha256"],
        "Wrong input",
    )
    for script, sha in SCRIPTS.items():
        require(digest(source / "scripts" / script) == sha, "Wrong fixture")
    out.mkdir(mode=0o700)
    if args.python_b:
        extract(ROOT, pins["main"], out / "python-proof", ("backend",))
        require(
            python_sources(out / "python-proof/backend") == python_sources(source / "backend"),
            "Python control differs from main",
        )
    src = out / "src"
    shutil.copytree(source, src, symlinks=True)
    browser = src / "scripts/rust_update_polling.mjs"
    browser.write_text(projection(browser.read_text(), args.frame))
    code = sandbox(src, out, "offline", args.python_b)
    (out / "exit").write_text(str(code) + "\n")
    return code


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("source", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--frame", action="store_true", help="Diagnostic only, never an original result")
    cli.add_argument(
        "--python-b", action="store_true", help="Use the existing Python source + B page control"
    )
    raise SystemExit(run(cli.parse_args()))
