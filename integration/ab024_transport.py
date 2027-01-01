"""INT-086: rerun the 022 loopback handoff and SFTP checks on the pinned 024 B program."""

import argparse
from functools import partial
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import ab024_services as services
from batch import INT, ROOT, git, read_pins, require
from candidate_controls import bound
from evidence import checked_group, context
from scripts.build.common import digest
from timing_review import change
import transport_022 as lab
import transport_022_results as results


ENGINES = dict(chromium="158.0.8127.18", firefox="159.0", webkit="27.2")


def source(matrix, group):
    require(group == "B" and digest(services.PINS) == services.LOCK, "Wrong 024 input")
    pins = read_pins(services.PINS)
    frame = context(matrix, pins)
    require(frame[0]["batch"] == services.BATCH, "Wrong freeze")
    target, proof = checked_group(matrix, frame, group)
    return target, dict(
        batch=services.BATCH,
        pins=pins,
        versions=digest(matrix / "versions.json"),
        groups={group: proof},
    )


def prepare(folder, pins, engine):
    files = services.stage(folder, pins, "B")
    adapter = folder / "decision_086_adapter.py"
    adapter.write_text(
        change((folder / "H101.py").read_text(), "project.CAP == 4096", "project.CAP == 131072")
    )
    files[adapter.name] = digest(adapter)
    for name, dest in lab.CLIENTS.items():
        path = folder / dest
        require(not path.exists(), "Probe collision")
        text = Path(__file__).with_name(name).read_text()
        if engine != "chromium" and name.endswith(".mjs"):
            text = change(text, "const { chromium }", "const { " + engine + " }")
            text = change(
                text,
                """await chromium.launch({
  args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'],
})""",
                f"await {engine}.launch()",
            )
        path.write_text(text)
        files[dest] = digest(path)
    for name in (*lab.CLIENTS, "transport_022.py", "transport_022_results.py", "restart_018.py"):
        sha = digest(Path(__file__).with_name(name))
        require(
            sha == sha256(git(ROOT, "show", pins[INT] + ":integration/" + name)).hexdigest(),
            "Changed 022 tool",
        )
        files["original/" + name] = sha
    for tool in (__file__, services.__file__):
        files[Path(tool).name] = digest(Path(tool))
    return files


def read(matrix, folder, engine, key):
    _, info = source(matrix, "B")
    meta = dict(
        batch=info["batch"], pins=info["pins"], versions=info["versions"], program=info["groups"]["B"]
    )
    with TemporaryDirectory(dir=folder.parent) as tmp:
        files = prepare(Path(tmp) / "lab", info["pins"], engine)

    verdict = results.verdict
    if engine != "chromium":
        # The old checker only accepts a four-component Chromium version.
        # Use the exact installed Playwright version for the other engines, leaving all observations intact.
        def version(pattern, value):
            require(pattern == r"[0-9]+(?:\.[0-9]+){3}", "Unexpected version check")
            return value == ENGINES[engine]

        verdict = bound(verdict, re=SimpleNamespace(fullmatch=version))
    collect = bound(results.collect, lab=SimpleNamespace(KEY=key), verdict=verdict)
    row = collect(folder, meta, files)
    require(row["observed"]["page"]["browser"] == ENGINES[engine], "Wrong browser revision")
    require(row["clientExit"] == row["probeExit"] == 0, "Failed run")
    print(engine, row["attempt"], row["source"], row["result"])
    print(json.dumps(row["observed"], sort_keys=True))
    return int(row["result"] == "repeat")


def run(matrix, folder, engine, review):
    require(
        folder == folder.resolve()
        and folder.is_relative_to(ROOT / ".local")
        and not folder.is_relative_to(matrix)
        and Path(os.environ["TMPDIR"]).resolve(strict=True) == folder.parent
        and folder.parent.stat().st_uid == os.geteuid()
        and not folder.parent.stat().st_mode & 0o077,
        "Private workspace required",
    )
    os.umask(0o077)
    key = ("B", "transport", engine, "desktop")
    if review:
        return read(matrix, folder, engine, key)
    start = bound(lab.run, source=source, prepare=partial(prepare, engine=engine), KEY=key)
    status = start(matrix, folder)
    require(status == read(matrix, folder, engine, key), "Driver and reader differ")
    return status


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("engine", choices=tuple(ENGINES))
    cli.add_argument("--read", action="store_true")
    args = cli.parse_args()
    raise SystemExit(run(args.matrix.resolve(strict=True), args.output.absolute(), args.engine, args.read))
