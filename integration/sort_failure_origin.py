"""Exercise 010's projected Node entry point with a synthetic first-navigation refusal."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess

from batch import ROOT, git, require
from candidate_controls import bound
from order_023 import launch
import rank_confirm_probe as fixture
from scripts.build.common import digest


CASE = "refused"
SOURCE = "      const initial = page.waitForResponse(api + 'targets')"
HANDLED = SOURCE + "; initial.catch(() => undefined)"


def verify(frontend):
    lock = git(ROOT, "show", fixture.PINS + ":rust-frontend/package-lock.json")
    require((frontend / "package-lock.json").read_bytes() == lock, "Different Playwright lock")
    versions = {}
    for name in ("playwright", "playwright-core"):
        key = "node_modules/" + name
        package = json.loads((frontend / key / "package.json").read_bytes())
        require(
            package["name"] == name and package["version"] == json.loads(lock)["packages"][key]["version"],
            "Wrong Playwright dependency",
        )
        versions[name] = package["version"]
    return dict(lock=sha256(lock).hexdigest(), versions=versions)


def guard(js):
    # Observe a rejection during browser.close without changing the later await or its failure.
    return fixture.replace(js, SOURCE.encode(), HANDLED.encode())


def outcome(process):
    stderr, stdout = process.stderr, process.stdout
    fields = dict(
        exit=process.returncode,
        bytes=len(stdout),
        uncaught=b"triggerUncaughtException" in stderr,
        initial=b"session_order_pair.mjs:42:" in stderr,
        waitResponse=b"page.waitForResponse" in stderr,
        pageClosed=b"has been closed" in stderr,
        stderrPresent=bool(stderr),
    )
    if stdout:
        try:
            body = json.loads(stdout)
        except (ValueError, UnicodeError):
            return fields | dict(malformed=True)
        if not isinstance(body, dict):
            return fields | dict(malformed=True)
        version = body.get("browserVersion")
        fields["report"] = dict(
            chromium=body.get("engine") == "chromium",
            beforeLogin=body.get("failed") == "start" and body.get("checks") == [],
            atNavigation=body.get("line") == 43 and body.get("kind") == "exception",
            browser=version if isinstance(version, str) and re.fullmatch(r"\d+(\.\d+){3}", version) else None,
        )
    return fields


def contrast(result):
    old, guarded = result["original"], result["guard"]
    return (
        old["exit"] == guarded["exit"] == 1
        and old["bytes"] == 0 < guarded["bytes"]
        and all(old[k] for k in ("uncaught", "initial", "waitResponse", "pageClosed"))
        and not guarded["stderrPresent"]
        and all(
            guarded.get("report", {}).get(k) for k in ("chromium", "beforeLogin", "atNavigation", "browser")
        )
    )


def isolated(frontend, root, browsers):
    require(
        {name for _, name in socket.if_nameindex()} == {"lo"} and root == Path("/r"), "Use isolated launcher"
    )
    result = verify(frontend)
    rendered = fixture.projected()
    root /= CASE
    root.mkdir()
    scripts = root / fixture.PREFIX
    scripts.mkdir(parents=True)
    (scripts / fixture.BASE).write_bytes(rendered[fixture.BASE])
    tests = root / "frontend/tests"
    tests.mkdir(parents=True)
    (tests.parent / "node_modules").symlink_to(frontend / "node_modules")
    for name in ("fixture-browser.mjs", "session-filter.mjs"):
        (tests / name).write_bytes(git(ROOT, "show", fixture.PINS + ":rust-frontend/tests/" + name))
    env = dict(os.environ, PLAYWRIGHT_BROWSERS_PATH=str(browsers), PLAYWRIGHT_BROWSER="chromium")
    result.update(
        source=fixture.PINS,
        node=subprocess.check_output(["node", "--version"], text=True).strip(),
        tool=digest(Path(__file__)),
    )
    js = rendered[fixture.JS]
    with socket.socket() as port:
        # Keep a private unlistened endpoint bound across both runs. Never start a service.
        port.bind(("127.0.0.1", 0))
        payload = dict(
            port=port.getsockname()[1], mode="python", narrow=True, password=secrets.token_urlsafe()
        )
        for name, data in (("original", js), ("guard", guard(js))):
            entry = scripts / fixture.JS
            entry.write_bytes(data)
            process = subprocess.run(
                ["node", entry], input=json.dumps(payload).encode(), capture_output=True, timeout=120, env=env
            )
            result[name] = dict(script=digest(entry), **outcome(process))
    with (root / "run.json").open("x") as stream:
        json.dump(result, stream, indent=2)
        stream.write("\n")
    return int(not contrast(result))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("frontend", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    parser.add_argument("--case", choices=[CASE], help=argparse.SUPPRESS)
    args = parser.parse_args()
    runner = isolated if args.case else bound(launch, __file__=__file__, source=verify, JOBS={CASE: True})
    raise SystemExit(
        runner(args.frontend.resolve(strict=True), args.output.absolute(), args.browsers.resolve(strict=True))
    )
