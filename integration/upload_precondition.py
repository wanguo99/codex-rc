"""017 replay of the 010 picker and the 015 pre-delivery and in-transit barriers."""

import argparse
import os
from pathlib import Path
import sys

from batch import ROOT, read_pins
from evidence import checked_group, context
from scripts.build.artifacts import manifest
from scripts.build.common import digest, require
from upload_destination import FIXTURES, HERE, stage
from upload_destination_extra import replace
from web_lab import run_browser

PINS = HERE / "batches/017.json"
SCRIPT = Path("scripts/frontend_acceptance")
PROBE = "upload_precondition_probe.py"
PAIR = "upload_precondition_pair.mjs"
BASE = {
    FIXTURES[0]: "bd4b69838f91faf15c0569f83583af12344611a156e5dfbf94371dbda192b91f",
    FIXTURES[1]: "836105f4831f14ad5e951f0d12fb1fe14d131fe17b3e31d18d976342f7a67f80",
    "upload_destination_extra.mjs": "e8db65dbdef7674ce91dc0ffbb68cb812063729bd75a68aa7913422cf92923e0",
    "upload_destination_reads.mjs": "28f5b3eb96a0508fccd31cc4dd51044899e37225bd8af7a9f9ab3fd1ff477cde",
}
# count in original, count in changed. Every directory entry counts, including .part.
CASES = {
    "stable": (2, 0),
    "visible": (0, 0),
    "late": (0, 0),
    "transit": (0, 0),
    "holdSame": (1, 0),
    "hold": (0, 0),
    "transitSame": (1, 0),
    "overflowTransit": (0, 0),
    "afterFirst": (1, 0),
    "visibleAfterFirst": (1, 0),
    "returned": (0, 0),
    "reselect": (0, 1),
    "paste": (1, 0),
    "cancel": (0, 0),
    "mobile": (1, 0),
    "mobileMove": (0, 0),
    "oldMissing": (0, 0),
    "oldNull": (0, 0),
    "oldMalformed": (0, 0),
    "badName": (1, 0),
    "holdVisible": (0, 0),
    "stop": (0, 0),
    "lost": (1, 0),
    "between": (1, 0),
    "badSize": (1, 0),
    "badVersion": (1, 0),
    "badMissing": (1, 0),
}
OVERFLOW = (
    "holdSame",
    "hold",
    "transitSame",
    "overflowTransit",
    "paste",
    "cancel",
    "mobile",
    "mobileMove",
    "holdVisible",
)


def projected():
    """Keep the original service, owner, SSH path, allowed calls, byte check and timeouts."""
    require(all(digest(HERE / k) == v for k, v in BASE.items()), "Review original probe")
    py, js = ((HERE / f).read_text() for f in FIXTURES)
    py = replace(py, 'CASES = ("stable", "visible", "late")', f"CASES = {CASES!r}\nOVERFLOW = {OVERFLOW!r}")
    py = replace(
        py,
        'expected = FILES if case == "stable" else {"first.bin": FILES["first.bin"]}',
        """expected = {"large.txt": b"A" * 1048577} if case in OVERFLOW else (
        FILES if case == "stable" else {"first.bin": FILES["first.bin"]}
    )""",
    )
    py = replace(py, "self.steps = []", "self.steps = []\n            self.tags = {}")
    py = replace(
        py,
        'self.reads[int("move" in self.steps)] += 1',
        """tag = data["projectDirectoryVersion"]
                        assert len(tag) == 64 and not set(tag) - set("0123456789abcdef")
                        step = self.steps[-1]
                        if step in ("move", "back"):
                            assert tag not in self.tags.values()
                        if step == "finish":
                            assert tag == self.tags[self.steps[-2]]
                        self.tags[step] = tag
                        self.reads[int("move" in self.steps)] += 1""",
    )
    py = replace(
        py,
        'assert self.cwd == "/workspace/example" and thread["cwd"] == "/workspace"',
        'assert {self.cwd, thread["cwd"]} == {"/workspace/example", "/workspace"}',
    )
    py = replace(
        py,
        'sequence = ("original", "finish") if case == "stable" else ("original", "move", "finish")',
        """moves = case in ("visible","late","transit","hold","overflowTransit","afterFirst",
                                 "visibleAfterFirst","returned","reselect","cancel","mobileMove","holdVisible","between")
            sequence = ["original"] + (["move"] if moves else []) + (["back"] if case=="returned" else []) + ["finish"]""",
    )
    py = replace(
        py,
        'if action != "finish":\n                assert not any(storage(self.file_root, case).values())',
        """a, b = CASES[case] if action == "finish" else (int(action == "move" and case in ("afterFirst", "visibleAfterFirst", "between")),0)
            assert storage(self.file_root, case) == dict(original=a, originalExact=a, changed=b, changedExact=b)
            if action=="back":
                assert self.cwd == "/workspace/example"
                self.cwd = "/workspace"
                self.title = "returned"
                await self.emit("thread/started", thread=self.meta(ACTIVE))""",
    )
    py = replace(
        py,
        'if case == "visible":',
        'if case in ("visible","visibleAfterFirst","holdVisible","returned","reselect","cancel"):',
    )
    py = replace(
        py,
        'assert all(cmd == "/usr/bin/id -u" for cmd in self.commands)',
        'assert len(self.calls("thread/resume")) == 1\n            assert all(cmd == "/usr/bin/id -u" for cmd in self.commands)',
    )
    py = replace(py, FIXTURES[1], PAIR)
    compile(py, PROBE, "exec")

    # Keep request filtering, use the account-specific version observed by this browser.
    js = replace(
        js,
        "const current = ['B', 'D'].includes(group)",
        f"const overflow = {list(OVERFLOW)!r}.includes(scenario)",
    )
    js = replace(
        js,
        "const late = scenario === 'late'",
        """const transit = ['transit', 'overflowTransit', 'transitSame'].includes(scenario)
const mobile = ['mobile','mobileMove'].includes(scenario)
const late = transit || ['between','stop','mobileMove','late', 'holdSame', 'hold', 'afterFirst'].includes(scenario)
const batch = ['between','afterFirst','visibleAfterFirst'].includes(scenario)
const invalid = scenario.startsWith('bad')
const old = scenario.startsWith('old')""",
    )
    js = replace(
        js,
        "const files = (stable ? ['first', 'second'] : ['first']).map",
        """const files = overflow ?
      [{ name: 'large.txt', mimeType: 'application/octet-stream', buffer: Buffer.alloc(1048577,65) }] :
      (batch && scenario!=='between' ? ['first','second','third'] : (stable || invalid || ['lost','between'].includes(scenario) ? ['first', 'second'] : ['first'])).map""",
    )
    js = replace(
        js,
        "headers['x-rc-device'] !== expected.device ||",
        "headers['x-rc-project-directory-version'] !== expected.version ||\n    headers['x-rc-device'] !== expected.device ||",
    )
    js = replace(
        js,
        "function observe(late) {",
        "function observe({late, scenario}) {\n"
        + (HERE / "upload_destination_reads.mjs").read_text()
        + "\n  const tracking = watchReads()",
    )
    js = replace(
        js,
        "const response = await read(...args)",
        """const {row} = tracking.begin(args, !!scope, paused)
    const response = await read(...args)""",
    )
    js = replace(
        js,
        "if (arm && original) {",
        """if (arm && original && row && ['change','after'].includes(row.phase) &&
          !row.paired && stats.sentSizes.length === scope.index) {
        stats.heldPhase = row.phase
        stats.heldVersion = data.projectDirectoryVersion === scope.version""",
    )
    js = replace(
        js,
        "  const send = XMLHttpRequest.prototype.send",
        """  if (scenario.startsWith('bad')) {
    const proto = XMLHttpRequest.prototype
    const descriptor = Object.getOwnPropertyDescriptor(proto,'response')
    Object.defineProperty(proto,'response',{...descriptor,get() {
      const value = descriptor.get.call(this)
      if (this.status !== 201 || !this.responseURL.includes('/project-files?')) return value
      const copy = {...value}
      if (scenario === 'badName') copy.name += '.other'
      if (scenario === 'badSize') copy.size++
      if (scenario === 'badVersion') copy.projectDirectoryVersion = (copy.projectDirectoryVersion[0] === '0' ? '1' : '0') + copy.projectDirectoryVersion.slice(1)
      if (scenario === 'badMissing') delete copy.projectDirectoryVersion
      stats.tampered = true
      return copy
    }})
  }
  const send = XMLHttpRequest.prototype.send""",
    )
    js = replace(
        js, "['stable', 'visible', 'late'].includes(scenario)", f"{list(CASES)!r}.includes(scenario)"
    )
    js = replace(
        js,
        "await page.addInitScript(observe, late)",
        """await page.addInitScript(observe, {late, scenario})
  if (old) await page.route('**/threads/*/control', async route => {
    const response = await route.fetch({maxRedirects:0,maxRetries:0})
    const data = await response.json()
    if (scenario === 'oldMissing') delete data.projectDirectoryVersion
    else data.projectDirectoryVersion = scenario === 'oldNull' ? null : 'invalid'
    await route.fulfill({response,json:data})
  })""",
    )
    js = replace(
        js,
        "  await more.waitFor()\n  await editor.fill",
        "  if (!old) await more.waitFor()\n  await editor.fill",
    )
    held = (HERE / "upload_destination_extra.mjs").read_text().split("async function exercise(")[0]
    js = replace(
        js,
        "    if (paused) {",
        "    if (paused && !(gate.allowControl && response.url === scope.selected + '/control')) {",
    )
    js = held + js
    js = (
        js[: js.index("  await activate(more)\n")]
        + (HERE / "upload_precondition.mjs").read_text()
        + js[js.index("  await stage('finish')") :]
    )
    return {PROBE: py.encode(), PAIR: js.encode()}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("matrix", type=Path)
    p.add_argument("space", type=Path)
    p.add_argument("group", choices=tuple("ABCD"))
    p.add_argument("engine", choices=("chromium", "firefox", "webkit"))
    p.add_argument("view", choices=("desktop", "touch"))
    p.add_argument("cases", choices=tuple(CASES), nargs="+")
    args = p.parse_args()
    matrix, space, group = args.matrix, args.space, args.group
    require(
        __debug__
        and sys.platform == "linux"
        and os.geteuid()
        and sys.prefix != sys.base_prefix
        and len(set(args.cases)) == len(args.cases)
        and space == space.resolve()
        and space.is_dir()
        and not any(space.is_relative_to(p) for p in (ROOT, matrix.resolve(), sys.prefix))
        and space.stat().st_uid == os.geteuid()
        and not space.stat().st_mode & 0o077,
        "Use an unprivileged venv, unique cases and a private external directory",
    )
    os.umask(0o077)
    require(
        args.view == "touch" or not any(c.startswith("mobile") for c in args.cases),
        "Use touch for mobile return",
    )
    require(
        digest(PINS) == "5c72f5122816e1ce2a4be0b907ebed59ac949962c4138ee9c0d8042580e599c1",
        "Expected 017 inputs",
    )
    browsers = Path.home() / ".cache/ms-playwright"
    target, proof = checked_group(matrix, context(matrix, read_pins(PINS)), group)
    folder = space / ("web-" + group)
    require(not folder.is_symlink(), "Use a private staging directory")
    if not folder.exists():
        folder.mkdir(mode=0o700)
        stage(folder, target, matrix, browsers, group)
    src = folder / "src"
    require((src / SCRIPT).resolve() == src / SCRIPT, "Unexpected scripts location")
    content = projected()
    for name, body in content.items():
        path = src / SCRIPT / name
        require(not path.is_symlink(), "Unexpected fixture path")
        if not path.exists():
            with path.open("xb") as out:
                out.write(body)
        require(path.read_bytes() == body, "Use a fresh copy for changed fixtures")
    require(manifest(src / "frontend/dist")["sha256"] == proof["frontendSha256"], "Changed Web")
    if group in "CD":
        require(digest(src / "candidate") == proof["binarySha256"], "Changed Rust service")
    failures = 0
    for case in args.cases:
        label = "-".join((group, args.engine, args.view, case))
        cmd = [sys.executable, "-B", "-W", "error", str(SCRIPT / PROBE), group, case]
        if args.view == "touch":
            cmd.append("--narrow")
        code = run_browser(src, browsers, space, args.engine, label, cmd).returncode
        print(label, code, flush=True)
        failures += bool(code)
    return int(failures > 0)


if __name__ == "__main__":
    sys.exit(main())
