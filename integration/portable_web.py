"""Check retained assets and simulated live upgrade from a verified A to a verified B."""

import argparse
from itertools import product
import json
import os
from pathlib import Path
import re
import shutil
import sys
import subprocess

from batch import FE, ROOT, read_pins
from evidence import checked_group, context
from paired import ENGINES
from scripts.build.artifacts import manifest
from scripts.build.common import digest, require
from web_lab import setup_web, run_browser

ASSET = re.compile(
    r"assets/[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*-[A-Za-z0-9_-]{8,}\.(?:js|css|ttf|woff2?|png|svg|webp|ico)"
)
UPGRADE = "PASS immutable lazy asset, Service Worker, reconnect, scoped draft and new-version tab"
LIVE = "new-tab subscription, live text and no command writes"


def verify_switch(previous, source, staged, old_rev, new_rev):
    a, b, target = (manifest(p) for p in (previous, source, staged))
    prior, building, result = [info["files"] for info in (a, b, target)]
    stamp = json.loads((staged / "portable-release.json").read_bytes())
    require(
        stamp["format"] == 1
        and stamp["previousCommit"] == old_rev != new_rev == stamp["commit"]
        and stamp["previousIndexSha256"] == prior["index.html"]
        and stamp["currentIndexSha256"] == result["index.html"]
        and result["index.html"] != prior["index.html"],
        "Wrong staged revision",
    )
    html = (source / "index.html").read_text()
    marker = '<meta name="codex-rc-build" content="' + new_rev + '">'
    require(
        html.count("</head>") == 1
        and (staged / "index.html").read_text() == html.replace("</head>", marker + "\n</head>"),
        "Unexpected HTML change",
    )
    require(all(result.get(k) == v for k, v in building.items() if k != "index.html"), "Lost a new asset")
    old = {k for k in prior if ASSET.fullmatch(k)}
    added = old - building.keys()
    shared = old & building.keys()
    require(
        added and any(k.startswith("assets/SettingsDialog-") and k.endswith(".js") for k in old),
        "Missing old menu",
    )
    for part, required in (("retained", added), ("shared", shared)):
        entries = stamp[part]
        require(
            len(entries) == len(required) and {"assets/" + r["name"] for r in entries} == required,
            "Wrong " + part + " inventory",
        )
        for entry in entries:
            name = "assets/" + entry["name"]
            require(
                result[name] == entry["sha256"] == prior[name]
                and (staged / name).stat().st_size == entry["bytes"],
                "Different old asset",
            )
    extra = set(result) - set(building) - {"portable-release.json"}
    copies = {k + s for k in added for s in ("", ".br", ".gz") if k + s in prior}
    require(
        extra == copies and all(prior[k] == result[k] for k in extra), "Unexpected legacy files or encoding"
    )
    return dict(
        previous=a["sha256"],
        current=b["sha256"],
        staged=target["sha256"],
        retained=len(added),
        shared=len(shared),
        extraCompressed=len(extra) - len(added),
        totalFiles=len(result),
    )


def check_log(path, engine, mode, old_rev, new_rev):
    expected = UPGRADE if mode == "upgrade" else " ".join(["PASS", engine, mode, old_rev, new_rev, LIVE])
    lines = path.read_text(errors="replace").splitlines()
    return bool(lines and lines[-1] == expected and lines.count(expected) == 1)


def run(args):
    os.umask(0o077)
    require(os.geteuid() and __debug__, "Use a private non-root account")
    first, next_pins = map(read_pins, (args.previous_pins, args.pins))
    require(first["main"] == next_pins["main"], "Main changed, review fixtures")
    previous, matrix, browsers = (
        x.resolve(strict=True) for x in (args.previous_matrix, args.matrix, args.browsers)
    )
    output = args.workspace.absolute()
    require(
        output == output.resolve()
        and not any(output.is_relative_to(d) for d in (ROOT, previous, matrix, browsers)),
        "Use a new private workspace",
    )
    inputs = {}
    for group, path, pins in (("A", previous, first), ("B", matrix, next_pins)):
        src = context(path, pins)
        target, proof = checked_group(path, src, group)
        inputs[group] = dict(batch=src[0]["batch"], run=proof["run"], web=proof["frontendSha256"])
        if group == "A":
            old = target / "frontend/dist"
        else:
            source, dist = setup_web(output, matrix, next_pins, target, "B")
    before = source / "previous/dist"
    staged = source / "candidate/dist"
    shutil.copytree(old, before)
    shutil.copytree(dist, staged)
    a, b = first["main"], next_pins[FE]
    require(
        manifest(before)["sha256"] == inputs["A"]["web"] and manifest(dist)["sha256"] == inputs["B"]["web"],
        "Input changed",
    )
    # Only the scratch candidate is writable while the retained copy is made.
    with (output / "retain.log").open("xb") as log:
        subprocess.run(
            [
                "bwrap",
                "--die-with-parent",
                "--unshare-net",
                "--unshare-pid",
                *[x for p in ("/bin", "/lib", "/lib64", "/usr", "/etc", source) for x in ("--ro-bind", p, p)],
                "--bind",
                staged.parent,
                staged.parent,
                "--tmpfs",
                "/tmp",
                "--tmpfs",
                "/etc/ssh",
                "--proc",
                "/proc",
                "--dev",
                "/dev",
                "--chdir",
                source,
                "--",
                "node",
                "frontend/scripts/prepare-portable-release.mjs",
                before,
                staged,
                a,
                b,
            ],
            env=dict(HOME="/tmp", PATH="/usr/bin:/bin", LANG="C.UTF-8"),
            check=True,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    meta = verify_switch(before, dist, staged, a, b)
    checks = []
    for engine, mode in product(ENGINES, ("upgrade", "desktop", "touch")):
        name = "portable-" + ("upgrade" if mode == "upgrade" else "live") + ".mjs"
        cmd = ["node", "frontend/tests/" + name, before, staged]
        if mode != "upgrade":
            cmd.append(mode)
        label = engine + "-" + mode
        finished = run_browser(source, browsers, output, engine, label, cmd)
        log = output / (label + ".log")
        passed = finished.returncode == 0 and check_log(log, engine, mode, a, b)
        print(label, passed, flush=True)
        checks.append(
            dict(
                engine=engine,
                mode=mode,
                exit=finished.returncode,
                passed=passed,
                log=digest(log),
                script=digest(source / "frontend/tests" / name),
            )
        )
    require(meta == verify_switch(before, dist, staged, a, b), "Modified by test")
    report = dict(
        previous=a, commit=b, sources=inputs, assets=meta, tests=checks, scope="fixture-http-events"
    )
    with args.report.open("x") as f:
        print(json.dumps(report, sort_keys=True, indent=2), file=f)
    return int(not all(x["passed"] for x in checks))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("previous_pins", "previous_matrix", "pins", "matrix", "workspace", "report"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    sys.exit(run(parser.parse_args()))
