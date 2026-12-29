"""Run reviewed short synthetic Rust suites with the selected C or D build."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

from batch import BE, FE, ROOT, read_pins
from evidence import checked_group, context
from prepare_matrix import extract, git
from legacy_markers import extend
from scripts.build.artifacts import manifest
from scripts.build.common import digest, require

REVIEWED = "dc3b2d55a05ae1e7d5e245beead5f465daf20618"
BASE07 = "c8e2930646b3843bef6442ae21f1761d38f58888"
# Review of the service suites does not approve any other lab that imports REVIEWED.
BASE08 = "cae2643a52434faa51f41bb3566dc2fc7e86dab3"
REFRESHED = (BASE07, BASE08)
SERVICE_REVISIONS = (REVIEWED, *REFRESHED)
REFRESH_MAIN = "315a1e8b986f4692015035fe19a591ed0c86f46a"
REFRESH_PROOF = "docs/progress/backend-baseline-refresh.json"
REFRESH_DIGEST = "2f8ce5f2d51e7f56ad3f259464b389eee131c9dd85673cbacf480127aaafef37"
REGRESSION = "a45d552ce64b836799eb2c02a8075a9f137e215203f7593381bbb3d85f9281e9"
FIRST = ("live_scope", "pending_revisions", "order", "plan_tool")
DOCKER = (
    "windows_fixture",
    "macos_fixture",
    "first_use",
    "push_delivery",
    "update_flows",
    "update_polling",
    "update_binding",
    "platform_package",
)
PRIVATE = (*DOCKER, "self_socket")
CHANNELS = {
    "terminal_browser": (
        "rust_terminal_browser.mjs",
        "5e965b8f15a3a65e186f6e843b38dcb06c1c6e8181f8361a2fa17a3ec36d72fb",
    ),
    "workspace_presence": (
        "rust_presence_browser.mjs",
        "3142ad7f61f83a2cb2c06c4b5ee1816fbd4af936e56399a63173776f59393148",
    ),
}


def select_engine(name, raw, engine, paste=False, observe_close=False):
    """Use the same local browser assertions in the regression runner's private network."""
    require(
        engine in ("firefox", "webkit") and sha256(raw).hexdigest() == CHANNELS[name][1],
        "Review WebSocket fixture",
    )
    text = raw.decode()
    flags = "args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'],"
    require(
        text.count("chromium") == 2 and text.count(flags) == 1 and text.count("chromium.launch(") == 1,
        "Unexpected launcher",
    )
    if paste:
        # Firefox drops the data passed to a synthetic ClipboardEvent constructor.
        # Match the reviewed frontend fixture and verify the synthetic input before dispatch.
        old = "el.dispatchEvent(new ClipboardEvent('paste', { clipboardData, bubbles: true, cancelable: true }))"
        require(
            name == "terminal_browser" and engine == "firefox" and text.count(old) == 1, "Wrong paste fixture"
        )
        new = """const ev = new ClipboardEvent('paste', { clipboardData, bubbles: true, cancelable: true })
    if (ev.clipboardData?.getData('text/plain') !== text)
      Object.defineProperty(ev, 'clipboardData', {value: clipboardData})
    if (ev.clipboardData?.getData('text/plain') !== text) throw Error('Missing synthetic input')
    el.dispatchEvent(ev)"""
        text = text.replace(old, new)
    if observe_close:
        # Keep the original Playwright result. Independently record whether the socket
        # closes after an error and the remaining UI and remote-side checks can finish.
        old = "const closed = sockets[0].waitForEvent('close')"
        require(
            name == "terminal_browser"
            and engine == "webkit"
            and text.count(old) == 1
            and text.count("await closed\n") == 1,
            "Wrong replacement fixture",
        )
        new = """let socketErrors = 0
      sockets[0].on('socketerror', () => ++socketErrors)
      const didClose = new Promise((resolve) => {
        const timer = setTimeout(() => resolve(false), 12000)
        sockets[0].once('close', () => { clearTimeout(timer); resolve(true) })
      })
      const closed = sockets[0].waitForEvent('close').then(() => true, () => false)"""
        check = """const clean = await closed
      const observed = await didClose
      console.error('INT replacement', Number(clean), socketErrors, Number(observed))
      assert.ok(observed && sockets[0].isClosed())
      assert.equal(clean, socketErrors === 0)
"""
        text = text.replace(old, new).replace("await closed\n", check)
    return text.replace("chromium", engine).replace(flags, "").encode()


BACKEND_INPUTS = ("scripts", "rust", "examples", "packaging", "LICENSE", ".github")
ORIGINAL_INPUTS = (
    "backend",
    "frontend",
    "tests",
    "docs/product-inventory",
    "docs/api-v2.json",
    "docs/events-v2.json",
    "requirements.lock",
    "requirements-dev.txt",
    "requirements-test.txt",
    "requirements-package-probe.txt",
)
ADAPTERS = {
    "package_info": (
        "test_rust_package_info.py",
        "ac1e25dda34921b2b3d03e77d7d3d030e846f1a8c9fed996b696bb208e2a9acb",
    ),
    "appearance_browser": (
        "rust_appearance_browser.mjs",
        "b440b2ea3a2e800791f3b930bb0dbcc29f5e803d5216fc29c5d8e48aacad41bc",
    ),
    "order_seen": ("rust_order_seen.mjs", "ae3e25a63529186b3c8fe794d191ef2b4a0f73f0d5adc95bd4dd28b6eb7afa3d"),
    "http": ("test_rust_http.py", "044dc0cb7e036a8d179bfa473e2c34dfd9fec256e020a57c86119397da24d08b"),
    "platform_package": (
        "rust_build_source.py",
        "dc003e324c8cb323f1a8f35e081c9bdd5879077c43771f410a6f372594031d98",
    ),
}


def suite_names(pins):
    require(pins[BE] in SERVICE_REVISIONS, "Review changed Rust harness first")
    if pins[BE] in REFRESHED:
        require(pins.get("main") == REFRESH_MAIN, "Review changed Rust reference inventory")
    source = git(ROOT, "show", pins[BE] + ":scripts/rust_regression.py")
    require(sha256(source).hexdigest() == REGRESSION, "Unreviewed Rust runner")
    names = re.search(r'SUITES = """([a-z0-9_\s]+)"""', source.decode()).group(1).split()
    require(len(names) == len(set(names)) == 235 and "soak" in names, "Suite list changed")
    return tuple(item for item in names if item != "soak")


def selection(pins, group, suites, adapted):
    available = suite_names(pins)
    if group:
        require(not suites, "Select one group or individual tests")
        suites = {
            "first": FIRST,
            "remaining": tuple(n for n in available if n not in FIRST + PRIVATE),
            "containers": DOCKER,
            "socket": ("self_socket",),
        }[group]
    require(suites and len(suites) == len(set(suites)) and set(suites) <= set(available), "Invalid suite")
    require(not adapted or set(suites) <= ADAPTERS.keys(), "Only adapted scenarios in a separate lab")
    return suites


def adapter(name, raw, info):
    expected = ADAPTERS[name][1]
    if info.get("rustCommit") in REFRESHED:
        require(name in ("package_info", "platform_package"), "Use the updated native fixture")
        if name == "platform_package":
            expected = "448fa9dcf16689f476e70d2b475200882c474506baf9ac73bf1746388c5cef84"
    require(sha256(raw).hexdigest() == expected, "Recheck modified fixture")
    text = raw.decode()
    if name == "appearance_browser":
        # The current Web has nested disclosures for each step. Exercise the outer group.
        require(
            text.count(".plan-steps summary") == 2 and text.count(".plan-steps details") == 1,
            "Unexpected plan selectors",
        )
        return (
            text.replace(".plan-steps summary", ".plan-steps > details > summary")
            .replace(".plan-steps details", ".plan-steps > details")
            .encode()
        )
    if name == "order_seen":
        old, new = "/assets/SessionWorkspace-", "/assets/sessionPreferences-"
    elif name == "package_info":
        old, new = 'info["commit"] == info["rustCommit"] == info["webCommit"]', "info == " + repr(info)
    elif name == "http":
        # Complete the HTTP read before TLS shutdown, within the original deadline.
        old = "            return int((await reader.readline()).split()[1])"
        new = """            status = int((await reader.readline()).split()[1])
            await reader.readuntil(b"\\r\\n\\r\\n")
            await reader.read()
            return status"""
    else:
        # Both Rust builds use two commits. Require every field from this exact attestation.
        old, new = 'and info.get("webCommit") == commit', "and info == " + repr(info)
    require(text.count(old) == 1, "Unexpected fixture structure")
    return text.replace(old, new).encode()


def package_info(target, pins, proof, pair="C"):
    require(pair in ("C", "D"), "Rust service only")
    info = json.loads((target / "backend/package-info.json").read_bytes())
    require(
        info["rustCommit"] == info["commit"] == pins[BE]
        and info["webCommit"] == pins["main" if pair == "C" else FE]
        and info["frontendSha256"] == proof["frontendSha256"]
        and info["frontendFiles"] == proof["frontendFiles"]
        and info["buildProfile"] == "build",
        "Wrong package metadata",
    )
    return info


def run(a):
    os.umask(0o077)
    require(
        sys.platform == "linux" and os.geteuid() and __debug__, "Unprivileged Linux with assertions required"
    )
    require(
        sys.version_info[:2] == (3, 13) and sys.prefix != sys.base_prefix,
        "Use the locked Python 3.13 lab venv",
    )
    root = a.matrix.absolute()
    output = a.folder.absolute()
    require(
        output.resolve() == output
        and not output.is_relative_to(root)
        and not output.is_relative_to(ROOT)
        and not output.is_relative_to(Path(sys.prefix))
        and not output.is_relative_to("/tmp"),
        "Use private scratch",
    )
    pins = read_pins(a.pins)
    names = selection(pins, a.group, a.suite, a.adapt)
    if a.synthetic_paste:
        require(a.engine == "firefox" and list(names) == ["terminal_browser"], "Firefox terminal only")
    if a.observe_close:
        require(a.engine == "webkit" and list(names) == ["terminal_browser"], "WebKit terminal only")
    if a.engine:
        require(
            not a.adapt and not a.legacy_markers and set(names) <= CHANNELS.keys(), "Separate WS browser run"
        )
    src = context(root, pins)
    target, proof = checked_group(root, src, a.pair)
    info = package_info(target, pins, proof, a.pair)
    binary = target / "backend/codex-rc"
    output.mkdir(mode=0o700)
    lab = output / "lab"
    inputs = BACKEND_INPUTS
    if pins[BE] in REFRESHED:
        inputs = (*inputs, REFRESH_PROOF)
    extract(ROOT, pins[BE], lab, inputs)
    if pins[BE] in REFRESHED:
        require(digest(lab / REFRESH_PROOF) == REFRESH_DIGEST, "Unexpected service inventory proof")
    if a.pair == "C":
        extract(ROOT, pins["main"], lab, ORIGINAL_INPUTS)
    else:
        extract(ROOT, pins["main"], lab, tuple(k for k in ORIGINAL_INPUTS if k != "frontend"))
        extract(ROOT, pins[FE] + ":rust-frontend", lab / "frontend")
    if a.legacy_markers:
        require(list(names) == ["target_requests"] and not a.adapt, "Use only target_requests")
        extend(lab / "scripts/test_rust_target_requests.py")
    for name in names if a.adapt else ():
        file = lab / "scripts" / ADAPTERS[name][0]
        file.write_bytes(adapter(name, file.read_bytes(), info))
    for name in names if a.engine else ():
        file = lab / "scripts" / CHANNELS[name][0]
        file.write_bytes(select_engine(name, file.read_bytes(), a.engine, a.synthetic_paste, a.observe_close))
    browsers = a.browsers.resolve(strict=True)
    for browser in ("chromium_headless_shell-1254", "ffmpeg-1013"):
        shutil.copytree(browsers / browser, lab / ".local/verify/browser" / browser)
    shutil.copytree(sys.prefix, lab / ".venv", symlinks=True)
    cache = output / "npm"
    shutil.copytree(root / ".local/builder/downloads/npm/_cacache", cache / "_cacache")
    env = dict(
        PATH="/usr/bin:/bin",
        HOME=str(output),
        TMPDIR=str(output),
        LANG="C.UTF-8",
        PYTHONDONTWRITEBYTECODE="1",
    )
    subprocess.run(
        ["npm", "ci", "--prefix", "frontend", "--offline", "--cache", cache, "--no-audit", "--no-fund"],
        cwd=lab,
        env=env,
        check=True,
        stdout=subprocess.DEVNULL,
    )
    web = lab / "frontend/dist"
    shutil.copytree(target / "frontend/dist", web)
    require(manifest(web)["sha256"] == proof["frontendSha256"], "Different Web")
    cmd = [
        lab / ".venv/bin/python",
        "-B",
        "scripts/rust_regression.py",
        binary,
        "--jobs",
        str(a.jobs),
        "--frontend",
        lab / "frontend",
        "--browsers",
        browsers,
        "--output",
        output / "captures",
    ]
    for name in names:
        cmd.extend(["--suite", name])
    if a.stage_only:
        print("Staged only", len(names), proof["run"])
        return 0
    with (output / "result.log").open("xb") as log:
        result = subprocess.run(
            cmd, cwd=lab, env=env, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL
        )
    require(
        digest(binary) == proof["binarySha256"] and manifest(web)["sha256"] == proof["frontendSha256"],
        "Input changed",
    )
    return result.returncode


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pins", type=Path)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--pair", choices=("C", "D"), default="C")
    parser.add_argument("--group", choices=("first", "remaining", "containers", "socket"))
    parser.add_argument("--suite", action="append", default=[])
    parser.add_argument("--adapt", action="store_true")
    parser.add_argument("--engine", choices=("firefox", "webkit"))
    parser.add_argument("--synthetic-paste", action="store_true")
    parser.add_argument("--observe-close", action="store_true")
    parser.add_argument("--stage-only", action="store_true")
    parser.add_argument("--legacy-markers", action="store_true")
    parser.add_argument("--jobs", type=int, choices=range(1, 5), default=2)
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    sys.exit(run(parser.parse_args()))
