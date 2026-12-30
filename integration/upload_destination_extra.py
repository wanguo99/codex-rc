"""Same synthetic H101 conditions for the 010 supplements and the frozen 011 B/D spot check."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from batch import ROOT, read_pins, require
from evidence import checked_group, context
from rollup import tls_files
from scripts.build.common import digest, read
import upload_destination as base
from web_lab import run_browser

HERE = base.HERE
CASES = ("offer", "waiting", "confirmed", "cancel", "between")
DIRECT = ("stable", "visible", "late")
OPTIONS = {
    "010": {g: CASES if g in "BD" else ("offer", "waiting", "between") for g in "ABCD"},
    "011": {g: (*DIRECT, "waiting", "cancel", "between") for g in "BD"},
}
PINS = HERE / "batches/011.json"
FREEZE = {
    "batch": "884acbc03ce449da9955d3d41f55c882",
    "snapshot": "fee74790b3ff7a9344deb1815b321aa76a31a0e92f779e90f88eae2178770c90",
    "versions": "5faaa48a96bf2cd078dad0f640d46851945f807f959b2ccb3ca759aa99dbff52",
}
EVIDENCE = "increment"
MATRIX = "de318f98be9c67a8ff65b3a8d927c38ba3dbc5e791b61b979d579f105698821a"
SOURCES = {
    "upload_destination.py": "f1f6ccd4b174b0eea8328bda0d54931599b461e97c98bb5d1704a8805a820203",
    "upload_destination_pair.mjs": "836105f4831f14ad5e951f0d12fb1fe14d131fe17b3e31d18d976342f7a67f80",
    "upload_destination_probe.py": "bd4b69838f91faf15c0569f83583af12344611a156e5dfbf94371dbda192b91f",
    "upload_destination_extra.mjs": "e8db65dbdef7674ce91dc0ffbb68cb812063729bd75a68aa7913422cf92923e0",
}
PYTHON, SCRIPT = "upload_destination_extra_probe.py", "upload_destination_extra_pair.mjs"


def labels(number):
    return [f"{g}-chromium-desktop-{case}" for g, cases in OPTIONS[number].items() for case in cases]


def public(number):
    require(number in OPTIONS, "Unknown supplement")
    if number == "010":
        return base.public()
    folder = ROOT / "docs/acceptance/011"
    path = folder / (EVIDENCE + ".json")
    require(
        digest(PINS) == "0623adaea04c45b8ef36b8b9510327a338d30cec74e9a7c2e608374703ced77d"
        and read(folder / "freeze.json") == FREEZE
        and digest(folder / "versions.json") == FREEZE["versions"]
        and digest(path) == MATRIX,
        "Review the fixed 011 build first",
    )
    published = read(path)
    pins = read_pins(PINS)
    require(
        {k: published[k] for k in FREEZE} == FREEZE
        and pins == {k: r["commit"] for k, r in published["branches"].items()}
        and {"B", "D"} <= published["groups"].keys(),
        "Mixed 011 sources",
    )
    return pins, published


def replace(text, before, after):
    require(text.count(before) == 1, "Changed fixture")
    return text.replace(before, after)


def projected():
    """Construct separate scripts for the five other actions. Leave all original executions untouched."""
    require(
        all(digest(HERE / f) == v for f, v in SOURCES.items()),
        "Review the original fixture before projection",
    )
    py = (HERE / "upload_destination_probe.py").read_text()
    py = replace(py, 'CASES = ("stable", "visible", "late")', f"CASES = {CASES!r}")
    py = replace(
        py,
        'expected = FILES if case == "stable" else {"first.bin": FILES["first.bin"]}',
        """if case in ("offer","waiting","confirmed"):
        expected = {"large.txt": b"A" * 1048577}
    else:
        expected = FILES if case == "between" else {"first.bin": FILES["first.bin"]}""",
    )
    py = replace(py, 'if case == "stable"', 'if case in ("offer","cancel")')
    py = replace(py, 'if case == "visible":', 'if case in ("waiting","confirmed"):')
    py = replace(
        py,
        'if action != "finish":',
        """if case == "between" and action == "move":
                # Exactly the first file is stored before the directory moves.
                original = self.file_root / "workspace"
                assert (original / "first.bin").read_bytes() == FILES["first.bin"]
                assert storage(self.file_root, case) == dict(original=1, originalExact=1, changed=0, changedExact=0)
            elif action != "finish":""",
    )
    py = replace(py, "upload_destination_pair.mjs", SCRIPT)
    compile(py, PYTHON, "exec")

    js = (HERE / "upload_destination_pair.mjs").read_text()
    js = replace(
        js,
        "const stable = scenario === 'stable'",
        """const stable = scenario === 'between'
const overflow = ['offer', 'waiting', 'confirmed'].includes(scenario)""",
    )
    js = replace(js, "const late = scenario === 'late'", "const late = scenario === 'between'")
    js = replace(
        js,
        "const files = (stable ?",
        """const files = overflow
  ? [{name:'large.txt',mimeType:'application/octet-stream',buffer:Buffer.alloc(1048577,65)}]
  : (stable ?""",
    )
    js = replace(
        js, "['stable', 'visible', 'late'].includes(scenario)", json.dumps(CASES) + ".includes(scenario)"
    )
    js = replace(
        js,
        "    if (paused) {",
        "    if (paused && !(gate.allowControl && response.url === scope.selected + '/control')) {",
    )
    js = replace(
        js,
        "async function run(page, writes, activate) {",
        (HERE / "upload_destination_extra.mjs").read_text()
        + "\nasync function run(page, writes, activate) {",
    )
    start = js.index("  await activate(more)\n")
    end = js.index("  await paint()\n  await stage('finish')", start)
    js = (
        js[:start]
        + """  await exercise({page,activate,more,editor,paint,snapshot,heading,selected,epoch,
                  identity:{deviceId:identity.deviceId,target,thread}})
"""
        + js[end:]
    )
    return {PYTHON: py.encode(), SCRIPT: js.encode()}


def bind(number, matrix):
    pins, published = public(number)
    src = context(matrix, pins)
    freeze = base.FREEZE if number == "010" else FREEZE
    require(
        src[0]["branches"] == published["branches"] and src[1] == published["sources"] and src[2] == freeze,
        "Unverified source assembly",
    )
    targets, groups = {}, {}
    for g in OPTIONS[number]:
        target, proof = checked_group(matrix, src, g)
        require(proof == published["groups"][g], "Unpublished profile")
        targets[g] = target
        served = tls_files(target / "frontend/dist")
        require(
            served["publicFiles"] + sum(served["compressedFiles"].values()) == proof["frontendFiles"],
            "Missing web assets",
        )
        groups[g] = dict(
            run=proof["run"],
            web=proof["frontendSha256"],
            served=served,
            service=pins["main"] if g in "AB" else proof["binarySha256"],
        )
    return targets, dict(
        number=number,
        freeze=freeze,
        pins=pins,
        matrix=base.MATRIX if number == "010" else MATRIX,
        tools=base.tools() | {Path(__file__).name: digest(Path(__file__)), **SOURCES},
        extra={k: sha256(v).hexdigest() for k, v in projected().items()},
        groups=groups,
    )


def run(args):
    os.umask(0o077)
    require(os.geteuid() and sys.prefix != sys.base_prefix and __debug__, "Use the unprivileged venv")
    matrix, browsers = args.matrix.resolve(strict=True), args.browsers.resolve(strict=True)
    folder = args.folder.absolute()
    require(
        folder == folder.resolve()
        and not any(folder.is_relative_to(p) for p in (ROOT, matrix, browsers, Path(sys.prefix)))
        and folder.parent.stat().st_uid == os.geteuid()
        and not folder.parent.stat().st_mode & 0o077,
        "Use exclusively private, new storage",
    )
    profiles = args.profiles or labels(args.number)
    require(
        len(profiles) == len(set(profiles)) and set(profiles) <= set(labels(args.number)), "Unknown input"
    )
    targets, common = bind(args.number, matrix)
    folder.mkdir(mode=0o700)
    with (folder / "source.json").open("x") as file:
        print(json.dumps(common, sort_keys=True), file=file)
    failed = False
    with (folder / "outcomes.jsonl").open("x") as out:
        for g, target in targets.items():
            subset = [k for k in labels(args.number) if k[0] == g and k in profiles]
            if not subset:
                continue
            with TemporaryDirectory(dir=folder) as temp:
                src = base.stage(Path(temp), target, matrix, browsers, g)
                scripts = src / "scripts/frontend_acceptance"
                for key, body in projected().items():
                    with (scripts / key).open("xb") as f:
                        f.write(body)
                for label in subset:
                    case = label.split("-")[-1]
                    engine, cmd = base.invocation(
                        src, common, label if case in DIRECT else g + "-chromium-desktop-stable"
                    )
                    if case in CASES:
                        require(
                            all(digest(scripts / k) == v for k, v in common["extra"].items()),
                            "Changed test source",
                        )
                        cmd[-3:] = ["scripts/frontend_acceptance/" + PYTHON, g, case]
                    code = run_browser(src, browsers, folder, engine, label, cmd).returncode
                    record = dict(label=label, exit=code, log=digest(folder / (label + ".log")))
                    print(json.dumps(record, sort_keys=True), file=out, flush=True)
                    print(label, "observation exit", code, flush=True)
                    failed |= code != 0
    return int(failed)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("number", choices=OPTIONS)
    p.add_argument("matrix", type=Path)
    p.add_argument("folder", type=Path)
    p.add_argument("--profiles", nargs="+")
    p.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    raise SystemExit(run(p.parse_args()))
