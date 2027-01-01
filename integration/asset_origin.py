"""INT-072. Compare signed-out Chromium resource loading from the pinned 018 Python pairs."""

import argparse
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

from batch import ROOT, require
import browser_shutdown
from candidate_controls import bound
from evidence import checked_group, context
import paired
import replay_trace
import restart_018
from scripts.build.artifacts import manifest
from scripts.build.common import digest
import upload_018
from upload_018_console import CATEGORIES

BATCH = "6a8307a74bd44900a0c20c5c0cc4cd73"
MODE = ("origin", "chromium", "both")
STAGE = """
import json,socket,sys
from pathlib import Path
assert {dev for _,dev in socket.if_nameindex()}=={"lo"}
sys.path.insert(0,"integration")
from paired import prepare
temp,matrix,target=map(Path,sys.argv[1:4])
temp=temp/"stage"
temp.mkdir()
prepare(temp,target,json.loads((matrix/"versions.json").read_text()),GROUP,matrix,temp)
"""
FIXTURE = {
    "registry_fixture.mjs": replay_trace.REGISTRY,
    "runtime_pair.py": "edc0df5314638dfe35a6ea716ec518ca48f69d3b1694712ddf3b1352795ff39e",
    "obs03_page.py": "f8f46cb3158c0339b53c4a623563a9cc1106a991a594c812abc202b2635c176e",
}


def sources(matrix):
    pins = upload_018.fixed()
    public = json.loads((ROOT / "docs/acceptance/018/matrix.json").read_bytes())
    src = context(matrix, pins)
    require(src[0]["batch"] == public["batch"] == BATCH, "Wrong assembly")
    groups = {g: checked_group(matrix, src, g) for g in "AB"}
    require(all(proof == public["groups"][g] for g, (_, proof) in groups.items()), "Wrong pair")
    return pins, groups


def tools():
    items = [Path(x.__file__) for x in (browser_shutdown, restart_018, paired)]
    items.extend(
        Path(__file__).with_name(f)
        for f in (
            "asset_origin.py",
            "asset_origin_probe.py",
            "asset_origin_pair.mjs",
            "upload_018_console.py",
        )
    )
    return {f.name: digest(f) for f in items}


def install(temp, matrix, target, pins, group, proof):
    src = bound(browser_shutdown.stage, STAGE=STAGE.replace("GROUP", repr(group)))(temp, target, matrix, pins)
    (src / "rust-frontend").rename(src / "frontend")
    require(
        manifest(src / "frontend/dist")["sha256"] == proof["frontendSha256"], "Different static resources"
    )
    directory = src / "scripts/frontend_acceptance"
    require(all(digest(directory / k) == v for k, v in FIXTURE.items()), "Review new fixture")
    for dest, name in (
        (directory / "asset_origin_pair.mjs", "asset_origin_pair.mjs"),
        (src / "restart_018_probe.py", "asset_origin_probe.py"),
    ):
        require(not dest.exists(), "Probe collision")
        shutil.copyfile(Path(__file__).with_name(name), dest)
    with (directory / "asset_origin_classify.mjs").open("x") as f:
        f.write("export " + CATEGORIES[CATEGORIES.index("function classify(") :])
    return src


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
    pins, groups = sources(matrix)
    output.mkdir(mode=0o700)
    result = dict(
        attempt=uuid4().hex,
        pins=pins,
        batch=BATCH,
        tools=tools(),
        fixtures=FIXTURE,
        groups={g: dict(state="not-run") for g in groups},
    )

    def save():
        tmp = output / "state.tmp"
        tmp.write_text(json.dumps(result) + "\n")
        tmp.replace(output / "state.json")

    save()
    for group, (target, proof) in groups.items():
        folder = output / group
        folder.mkdir()
        row = result["groups"][group]
        row.update(state="preparing", run=proof["run"], web=proof["frontendSha256"])
        save()
        with TemporaryDirectory(dir=folder) as temp:
            src = install(Path(temp), matrix, target, pins, group, proof)
            row.update(state="running", setup=digest(folder / "prepare.log"))
            save()
            code, out, err = restart_018.launch(
                src, folder, target / "backend/codex-rc", browsers, (group, *MODE)
            )
            row.update(
                state="finished" if not code else "failed", exit=code, stdout=digest(out), stderr=digest(err)
            )
            save()
            print(group, code, flush=True)
    return int(any(r["exit"] for r in result["groups"].values()))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("matrix", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    a = p.parse_args()
    raise SystemExit(run(a.matrix.resolve(strict=True), a.output.absolute(), a.browsers.resolve(strict=True)))
