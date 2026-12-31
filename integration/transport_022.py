"""INT-086. One isolated Chromium B upload queue, using the actual 022 single-file program."""

import argparse
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

from batch import ROOT, require
from browser_shutdown import stage
import decision_086 as legacy
from pending_022 import source
import restart_018 as sandbox
from scripts.build.artifacts import manifest
from scripts.build.common import digest

KEY = ("B", "transport", "chromium", "desktop")
CLIENTS = {
    "transport_022_page.mjs": "transport_022_page.mjs",
    "transport_022_probe.py": "restart_018_probe.py",
}


def prepare(lab, pins):
    files = legacy.prepare(lab, "B", pins)
    for name, target in CLIENTS.items():
        src = Path(__file__).with_name(name)
        require(not (lab / target).exists(), "probe collision")
        shutil.copyfile(src, lab / target)
        files[name] = digest(lab / target)
    for tool in (__file__, legacy.__file__, sandbox.__file__):
        files[Path(tool).name] = digest(Path(tool))
    return files


def run(matrix, folder):
    require(
        sys.prefix != sys.base_prefix and __debug__ and os.geteuid() and sys.platform == "linux",
        "private Linux venv",
    )
    require(
        folder == folder.resolve()
        and folder.is_relative_to(ROOT / ".local")
        and not folder.is_relative_to(matrix)
        and Path(os.environ["TMPDIR"]).resolve(strict=True) == folder.parent
        and not folder.parent.stat().st_mode & 0o077,
        "private workspace required",
    )
    os.umask(0o077)
    target, meta = source(matrix, "B")
    program = target / "backend/codex-rc"
    proof = meta["groups"]["B"]
    browsers = (Path.home() / ".cache/ms-playwright").resolve(strict=True)
    folder.mkdir(mode=0o700)
    result = dict(
        batch=meta["batch"],
        pins=meta["pins"],
        versions=meta["versions"],
        program=proof,
        attempt=uuid4().hex,
        state="prepare",
    )

    def save():
        temp = folder / "run.tmp"
        temp.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
        temp.replace(folder / "run.json")

    save()
    with TemporaryDirectory(dir=folder) as tmp:
        installed = stage(Path(tmp), target, matrix, meta["pins"])
        lab = Path(tmp) / "combined"
        result["files"] = prepare(lab, meta["pins"])
        (installed / "rust-frontend").rename(lab / "frontend")
        require(manifest(lab / "frontend/dist")["sha256"] == proof["frontendSha256"], "Changed web")
        result.update(state="started", setup=digest(folder / "prepare.log"))
        save()
        code, stdout, stderr = sandbox.launch(lab, folder, program, browsers, KEY)
        require(digest(program) == proof["binarySha256"], "Program changed")
        lines = stdout.read_bytes().splitlines()
        obs = [json.loads(s[4:]) for s in lines if s.startswith(b"OBS ")]
        complete = (
            not code and len(obs) == 1 and b"CLIENT 0 0" in lines and obs[0]["page"]["step"] == "complete"
        )
        state = "failed" if not complete else "repeat" if len(obs[0]["page"]["posts"]) > 2 else "finished"
        result.update(
            exit=code,
            state=state,
            stdout=digest(stdout),
            stderr=digest(stderr),
        )
        save()
    print(result["attempt"], result["state"], result["exit"])
    return int(state != "finished")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    a = cli.parse_args()
    raise SystemExit(run(a.matrix.resolve(strict=True), a.output.absolute()))
