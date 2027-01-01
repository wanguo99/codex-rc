"""INT-078. 018 D page on a private Python source deployment. Hold its own concurrent H067 once."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

import asset_origin
from batch import ROOT, require
import browser_shutdown
from candidate_controls import bound
from evidence import context, checked_group
import input_023
import input_023_routes as routes
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from timing_review import change
from web_lab import run_browser

ORIGINAL = "5b7e49b208abd73666a34fb0bf89337f0a8e20ba82f462468984c07ef2d15162"
MODES = ("predicate", "exact")
MATCH = "(target) => target.origin === origin && target.pathname === base + '/control'"
MAIN = "(await import('./input_route_origin.mjs')).watch(context, origin, base, delayControl)"
STAGE = (
    asset_origin.STAGE.replace("GROUP", "'D'")
    + """
from batch import BE
from prepare_matrix import extract
src=temp/"src"
(src/"scripts").rename(src/"frontend-scripts")
extract(Path.cwd(),json.loads(sys.argv[4])[BE],src,("scripts",))
"""
)
EXECUTE = """
import asyncio,socket,sys,os
from pathlib import Path
from tempfile import TemporaryDirectory
assert {dev for _,dev in socket.if_nameindex()}=={"lo"}
os.umask(0o077)
sys.path[:0]=["scripts","backend"]
import test_rust_input_browser as suite
with TemporaryDirectory(dir="/r") as tmp,suite.private_environment(Path(tmp)):
    asyncio.run(suite.run(Path(tmp),None,Path("frontend/dist").resolve()))
"""


def script(raw, mode):
    require(mode in MODES and sha256(raw).hexdigest() == ORIGINAL, "Different input")
    text = change(raw.decode(), "const submissions = []", "const submissions = []; " + MAIN)
    if mode == "exact":
        text = change(text, MATCH, "origin + base + '/control'")
    require(text.splitlines()[56] == "        return route.continue()", "Expected line 57")
    return text.encode()


def candidate(matrix):
    pins = asset_origin.upload_018.fixed()
    source = context(matrix, pins)
    target, proof = checked_group(matrix, source, "D")
    public = json.loads((ROOT / "docs/acceptance/018/matrix.json").read_bytes())
    require(
        source[0]["batch"] == public["batch"] == asset_origin.BATCH and proof == public["groups"]["D"],
        "Changed 018 D",
    )
    return pins, target, proof


def tools():
    return {
        f.name: digest(f)
        for f in (
            Path(__file__),
            Path(__file__).with_suffix(".mjs"),
            Path(browser_shutdown.__file__),
            Path(asset_origin.__file__),
        )
    }


def run(matrix, folder):
    os.umask(0o077)
    require(
        os.geteuid()
        and sys.prefix != sys.base_prefix
        and __debug__
        and folder.resolve() == folder
        and folder.is_relative_to(ROOT / ".local")
        and not folder.is_relative_to(matrix)
        and folder.parent.stat().st_uid == os.geteuid()
        and not folder.parent.stat().st_mode & 0o077,
        "Private lab required",
    )
    pins, target, proof = candidate(matrix)
    folder.mkdir(mode=0o700)
    plan = dict(
        attempt=uuid4().hex,
        pins=pins,
        batch=asset_origin.BATCH,
        run=proof["run"],
        web=proof["frontendSha256"],
        tools=tools(),
        original=ORIGINAL,
        lock=routes.LOCK,
        core=routes.CORE,
        fixture=input_023.INPUTS["test_rust_input_browser.py"],
        cases={mode: {"state": "not-run"} for mode in MODES},
    )

    def save():
        tmp = folder / "state.tmp"
        tmp.write_text(json.dumps(plan) + "\n")
        tmp.replace(folder / "state.json")

    save()
    with TemporaryDirectory(dir=folder) as tmp:
        lab = bound(browser_shutdown.stage, STAGE=STAGE)(Path(tmp), target, matrix, pins)
        web = lab / "frontend"
        (lab / "rust-frontend").rename(web)
        require(
            manifest(web / "dist")["sha256"] == plan["web"]
            and digest(web / "package-lock.json") == routes.LOCK
            and digest(web / "node_modules/playwright-core/lib/coreBundle.js") == routes.CORE
            and digest(lab / "scripts/test_rust_input_browser.py") == plan["fixture"],
            "Wrong locked files",
        )
        helper = lab / "scripts/input_route_origin.mjs"
        require(not helper.exists(), "Name in use")
        shutil.copyfile(Path(__file__).with_suffix(".mjs"), helper)
        original = lab / "scripts/rust_input_browser.mjs"
        raw = original.read_bytes()
        for mode, row in plan["cases"].items():
            original.write_bytes(script(raw, mode))
            row.update(state="running", script=digest(original))
            save()
            cmd = ["timeout", "--kill-after=3", "140", sys.executable, "-EsB", "-c", EXECUTE]
            code = run_browser(
                lab,
                (Path.home() / ".cache/ms-playwright").resolve(strict=True),
                folder,
                "chromium",
                mode,
                cmd,
            ).returncode
            row.update(
                state="failed" if code else "finished", exit=code, log=digest(folder / (mode + ".log"))
            )
            save()
            print(mode, code, flush=True)
            require(plan["tools"] == tools() and digest(original) == row["script"], "Input changed")
    return int([x["exit"] for x in plan["cases"].values()] != [1, 0])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    raise SystemExit(run(args.matrix.resolve(strict=True), args.folder.absolute()))
