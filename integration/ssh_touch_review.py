"""INT-073. Serial, private 018 B SSH form trace with two independent failure controls."""

import argparse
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
import restart_018
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from timing_review import change

KEY = ("B", "forms", "chromium", "both")
CASES = ("observe", "missing", "swallow")
FIXTURE = {
    **asset_origin.FIXTURE,
    "ssh_forms_pair.mjs": "0b03e97be18270bafad4eb6a1cd352cd7af13ed80c513ba41b120eb297dc8866",
    "ssh_detail.mjs": "1b5a4a8dbab9e21371a0bf24faa66ee31a05700307358e29b1540beccb9c4e35",
}
STAGE = """
import json,socket,sys
from pathlib import Path
assert {dev for _,dev in socket.if_nameindex()}=={"lo"}
sys.path.insert(0,"integration")
from restart_018 import stage
from batch import BE
temp,matrix,target=map(Path,sys.argv[1:4])
temp=temp/"stage"
temp.mkdir()
stage(temp,matrix,json.loads((matrix/"versions.json").read_text()),target,json.loads(sys.argv[4])[BE],"B",temp)
"""
BEFORE = """  const close = async () => {
    await activate(button(detail, '关闭连接详情'))
    await hidden(detail)
  }"""
PROLOGUE = """
import atexit
import socket
from pathlib import Path
assert {dev for _,dev in socket.if_nameindex()}=={"lo"}
events = Path("/r/close.jsonl")
assert not events.exists()
@atexit.register
def observations():
    if events.is_file():
        for row in events.read_text().splitlines():
            print("CLOSE",row,flush=True)
"""


def modified(detail, mode):
    require(mode in CASES, "Unknown intervention")
    hook = "import { observeClose } from './ssh_touch_review.mjs'\n"
    close = f"  const close = observeClose(page, detail, activate, button, hidden, list, () => targets[0], '{mode}')"
    return hook + change(detail, BEFORE, close)


def tools():
    sources = [Path(x.__file__) for x in (asset_origin, browser_shutdown, restart_018)]
    base = Path(__file__)
    return {
        p.name: digest(p)
        for p in (
            base,
            base.with_suffix(".mjs"),
            *sources,
            *(base.with_name(f) for f in restart_018.FIXTURES),
        )
    }


def install(temp, matrix, target, pins, proof):
    src = bound(browser_shutdown.stage, STAGE=STAGE)(temp, target, matrix, pins)
    (src / "rust-frontend").rename(src / "frontend")
    require(
        manifest(src / "frontend/dist")["sha256"] == proof["frontendSha256"], "Different static resources"
    )
    directory = src / "scripts/frontend_acceptance"
    require(all(digest(directory / k) == v for k, v in FIXTURE.items()), "Review new fixture")
    helper = directory / "ssh_touch_review.mjs"
    require(not helper.exists(), "Probe name collision")
    shutil.copyfile(Path(__file__).with_suffix(".mjs"), helper)
    probe = src / "restart_018_probe.py"
    probe.write_text(PROLOGUE + probe.read_text())
    return src, directory / "ssh_detail.mjs", probe


def run(matrix, output, browsers):
    os.umask(0o077)
    require(
        os.geteuid()
        and sys.prefix != sys.base_prefix
        and __debug__
        and output.resolve() == output
        and output.is_relative_to(ROOT / ".local")
        and not output.is_relative_to(matrix)
        and output.parent.stat().st_uid == os.geteuid()
        and not output.parent.stat().st_mode & 0o077,
        "Private venv and workspace required",
    )
    pins, groups = asset_origin.sources(matrix)
    target, proof = groups["B"]
    program = target / "backend/codex-rc"
    output.mkdir(mode=0o700)
    result = dict(
        attempt=uuid4().hex,
        pins=pins,
        batch=asset_origin.BATCH,
        tools=tools(),
        fixtures=FIXTURE,
        group={k: proof[k] for k in ("run", "frontendSha256", "binarySha256")},
        cases={k: dict(state="not-run") for k in CASES},
    )

    def save():
        tmp = output / "state.tmp"
        tmp.write_text(json.dumps(result) + "\n")
        tmp.replace(output / "state.json")

    save()
    with TemporaryDirectory(dir=output) as temp:
        src, detail, probe = install(Path(temp), matrix, target, pins, proof)
        original = detail.read_text()
        result.update(setup=digest(output / "prepare.log"), probe=digest(probe))
        for mode in CASES:
            folder = output / mode
            folder.mkdir()
            detail.write_text(modified(original, mode))
            row = result["cases"][mode]
            row.update(state="running", detail=digest(detail))
            save()
            require(digest(program) == proof["binarySha256"], "Program changed")
            code, out, err = restart_018.launch(src, folder, program, browsers, KEY)
            row.update(
                state="finished" if not code else "failed", exit=code, stdout=digest(out), stderr=digest(err)
            )
            save()
            print(mode, code, flush=True)
            require(digest(program) == proof["binarySha256"] and tools() == result["tools"], "Changed input")
    return int([row["exit"] for row in result["cases"].values()] != [0, 1, 1])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("matrix", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    a = p.parse_args()
    raise SystemExit(run(a.matrix.resolve(strict=True), a.output.absolute(), a.browsers.resolve(strict=True)))
