"""Inspect 007 H101 transitions in new private copies. All original waits and assertions remain active."""

import argparse
from hashlib import sha256
import os
from pathlib import Path
import socket
import subprocess
import sys

from batch import ROOT, require
from offline_checks import reviewed
from scripts.build.common import digest, read
from transition_fixture import REGISTRY, PORT, replace
import transition_review as review

HERE = Path(__file__).resolve().parent
PUBLIC = ROOT / "docs/acceptance/007/transitions"
SUITE = "upload_switch"
TRACE = "upload_transport_trace.mjs"
BRIDGE = "upload_transport_bridge.mjs"
JS = SUITE + "_pair.mjs"
PY = SUITE + "_probe.py"
DISK = """
                    try:
                        yield self
                    finally:
                        base = self.file_root / "workspace"
                        second = base / "example"
                        saved = base / FIRST
                        assert not any(p.is_symlink() for p in (base, second, saved))
                        found = saved.is_file()
                        facts = dict(
                            originalFiles=len(list(base.iterdir())) - 1,
                            originalBytes=saved.stat().st_size if found else None,
                            exact=found and saved.read_bytes() == CONTENT,
                            secondFiles=len(list(second.iterdir())),
                            stages=len(self.steps),
                        )
                        print("STORAGE " + json.dumps(facts, sort_keys=True), flush=True)
"""
HEAD = "import { trace, measure, sample } from './upload_transport_trace.mjs'\n"


def project(files, relay):
    """Only the approved upload reaches dispatch. Keep the browser's send and abort intact."""
    code = {k: v.decode() for k, v in files.items()}
    code[TRACE] = (HERE / TRACE).read_text()
    code[REGISTRY] = HEAD + replace(
        code[REGISTRY],
        "  await run(page, writes, touch ? (el) => el.tap() : (el) => el.click())",
        "  try { await run(page, writes, touch ? (el) => el.tap() : (el) => el.click()) }\n"
        "  finally { report.transport = await sample(page) }",
    )
    pair = replace(code[JS], "  attempts++", "  attempts++; trace.attempted++")
    pair = replace(pair, "  expected = null", "  expected = null; trace.permitted++")
    pair = replace(pair, "name: file.name, events: []", "name: file.name, size: file.size, events: []")
    route = replace(code[PORT], "assert.equal(++posts, 1)", "assert.equal(++posts, 1); measure(req)")
    route = replace(
        route,
        "assert.equal(response.status(), 201)",
        "trace.status = response.status(); assert.equal(response.status(), 201)",
    )
    route = replace(route, "started.resolve(true)", "trace.responseVerified = true; started.resolve(true)")
    if relay:
        code[BRIDGE] = (HERE / BRIDGE).read_text()
        pair = replace(pair, "      records.push(row)", "      records.push(row); window.sentFile = file")
        route = "import { relayFile } from './upload_transport_bridge.mjs'\n" + replace(
            route,
            "route.fetch({ maxRetries:",
            "route.fetch({ postData: await relayFile(req), maxRetries:",
        )
    code[PORT] = HEAD + route
    code[JS] = HEAD + pair
    code[PY] = replace(code[PY], "                    yield self\n", DISK)
    compile(code[PY], PY, "exec")
    return {k: v.encode() for k, v in code.items()}


def selection(group, relay):
    profiles = [(None, "webkit", v) for v in review.VIEWS]
    if group == "A" and not relay:
        profiles.append((None, "chromium", "desktop"))
    return profiles


def source(matrix, group, relay):
    _, published = reviewed("007")
    version, target, files, base = review.binding(matrix, group, SUITE)
    original = {}
    for key, suffix in (("first", ""), ("repeat", "-repeat")):
        path = PUBLIC / f"upload-switch-{group}{suffix}.json"
        record = read(path)
        rows = record.pop("profiles")
        require(record == base and published["batch"] == base["batch"], "Changed transition source")
        profiles = [(r["engine"], r["view"]) for r in rows]
        expected = [(engine, view) for _, engine, view in review.all_inputs(SUITE)]
        require(profiles == [p for p in expected if key == "first" or p[0] == "webkit"], "Wrong profiles")
        for row in rows:
            if row["engine"] == "webkit":
                require(
                    not row["passed"]
                    and row["next"] == "INT.uploadSwitch.held"
                    and row["kind"] == "assertion"
                    and row["line"] == 133,
                    "Review the new WebKit baseline",
                )
            else:
                require(row["passed"], "Changed control")
        original[key] = digest(path)
    observed = project(files, relay)
    meta = dict(
        **base,
        baseline=original,
        observer=digest(Path(__file__)),
        relay=relay,
        observed={k: sha256(v).hexdigest() for k, v in observed.items()},
    )
    return version, target, observed, meta


def worker(args):
    require({dev for _, dev in socket.if_nameindex()} == {"lo"}, "Require isolated outer network")
    args.suite = SUITE
    failed = 0
    for group in "ABCD":
        args.group = group
        print("File relay" if args.relay else "Observation", group, flush=True)
        ver, target, files, meta = source(args.matrix, group, bool(args.relay))
        inputs = selection(group, bool(args.relay))
        folder = args.folder / group
        rows = review.execute(args, args.matrix, folder, ver, target, files, meta, inputs)
        require(rows == review.read_folder(folder, meta, inputs), "Changed receipts")
        failed += sum(not r["passed"] for r in rows)
    return int(failed != 0)


def run(args):
    os.umask(0o077)
    require(os.geteuid() and sys.prefix != sys.base_prefix and __debug__, "Use unprivileged venv")
    matrix = args.matrix.resolve(strict=True)
    browsers = args.browsers.resolve(strict=True)
    folder = args.folder.absolute()
    require(
        folder == folder.resolve()
        and not any(folder.is_relative_to(p) for p in (ROOT, matrix, browsers, Path(sys.prefix)))
        and folder.parent.stat().st_uid == os.geteuid()
        and not folder.parent.stat().st_mode & 0o077,
        "Use new private storage",
    )
    if args.relay:
        from upload_transport_results import require_missing_buffers

        require_missing_buffers(matrix, args.relay)
    folder.mkdir(mode=0o700)
    cmd = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid"]
    for path in ("/bin", "/usr", "/lib", "/lib64", "/etc", ROOT, matrix, browsers, Path(sys.prefix)):
        cmd.extend(["--ro-bind", path, path])
    cmd += ["--tmpfs", "/etc/ssh", "--tmpfs", "/tmp", "--proc", "/proc", "--dev", "/dev"]
    cmd += [
        "--bind",
        folder,
        folder,
        "--chdir",
        ROOT,
        "--",
        sys.executable,
        "-EsB",
        "-c",
        "import sys; sys.path.insert(0,'integration'); from upload_transport import main; main(True)",
        matrix,
        folder,
        "--browsers",
        browsers,
    ]
    if args.relay:
        cmd += ["--relay", folder]
    return subprocess.run(
        cmd,
        env=dict(PATH="/usr/bin:/bin", HOME="/tmp", TMPDIR="/tmp", LANG="C.UTF-8"),
        stdin=subprocess.DEVNULL,
    ).returncode


def main(isolated=False):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("matrix", type=Path)
    p.add_argument("folder", type=Path)
    p.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    p.add_argument("--relay", type=Path, help="Private observed logs verifying a missing request body")
    args = p.parse_args()
    sys.exit(worker(args) if isolated else run(args))


if __name__ == "__main__":
    main()
