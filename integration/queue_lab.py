"""Replay the Rust plan writer and memory algorithms in a standalone Cargo test target."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

from batch import BE, ROOT, git, read_pins, require
from evidence import context, checked_group
from prepare_matrix import extract
from scripts.build.artifacts import manifest
from scripts.build.common import digest

IMAGE = "sha256:9972c2f76f80ba852e2500af519e2095a92c3c384acb5606a237b852cc31fff4"
RUNNER = "scripts/verify-rust-container.sh"
RUNNERS = {
    "dc3b2d55a05ae1e7d5e245beead5f465daf20618": "3d6e226ee21e8c3a79cfbaa0c3196647c240d40416df9c9d41677dc080cd0792",
    "cae2643a52434faa51f41bb3566dc2fc7e86dab3": "0ca0e26cb89312a0ac2265e82b2ccf9dd497e5b7fffb0aa8f3a70a2a36e65a45",
}
SOURCE = "rust/src/sessions/checklist/history.rs"
SOURCE_SHA = "5685e8bfbef9e86e2df96d6c409629c6b14825e5de48503849c7b35b42e38a9d"
REGIONS = (
    ("type Record =", "impl Key {"),
    ("#[derive(Default)]\nstruct Queue {", "async fn save("),
    ("#[derive(Default)]\npub(crate) struct Memory {", "pub(crate) fn subscribe("),
)
TEST_NAMES = {"memory", "overflow", "retry", "newer", "scope"}


def fragments(source):
    require(sha256(source).hexdigest() == SOURCE_SHA, "Review plan queue source")
    pieces = []
    for start, stop in REGIONS:
        require(source.count(start.encode()) == source.count(stop.encode()) == 1, "Ambiguous queue code")
        first = source.index(start.encode())
        end = source.index(stop.encode())
        require(first < end, "Invalid queue fragment")
        pieces.append(source[first:end])
    return b"\n".join(pieces)


def results(text):
    rows = re.findall(r"^test rc_integration_queue_([a-z]+) \.\.\. ok$", text, re.M)
    complete = re.findall(
        r"^test result: ok\. 5 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out;", text, re.M
    )
    require(
        set(rows) == TEST_NAMES and len(rows) == len(TEST_NAMES) and len(complete) == 1,
        "Incomplete queue checks",
    )
    return sorted(rows)


def identity():
    return (
        subprocess.check_output(
            ["docker", "image", "inspect", "--format", "{{.Id}}", "codex-rc-rust-builder:1.101.0"]
        )
        .decode()
        .strip()
    )


def run(a):
    os.umask(0o077)
    require(__debug__ and os.geteuid() != 0 and identity() == IMAGE, "Review offline test image")
    private = a.private.absolute()
    matrix = a.matrix.resolve(strict=True)
    require(
        private.resolve() == private
        and not private.is_relative_to(ROOT)
        and not private.is_relative_to(matrix),
        "Choose private scratch",
    )
    pins = read_pins(a.pins)
    info = context(matrix, pins)
    target, proof = checked_group(matrix, info, "C")
    private.mkdir(mode=0o700)
    lab = private / "lab"
    extract(ROOT, pins[BE], lab, ["rust", "scripts", "examples"])
    extract(ROOT, pins["main"], lab, ["frontend/package.json", "frontend/package-lock.json"])
    shutil.copytree(target / "frontend/dist", lab / "frontend/dist")
    require(manifest(lab / "frontend/dist")["sha256"] == proof["frontendSha256"], "Wrong test Web")
    raw = git(ROOT, "show", pins[BE] + ":" + SOURCE)
    require((lab / SOURCE).read_bytes() == raw, "Queue source differs from pin")
    folder = lab / "rust/tests"
    folder.mkdir()
    (folder / "source").mkdir()
    source = folder / "source/history.rs"
    source.write_bytes(fragments(raw))
    probe = folder / "queue_capacity.rs"
    shutil.copyfile(Path(__file__).with_name(probe.name), probe)
    require(
        digest(lab / RUNNER) == RUNNERS.get(pins[BE])
        and digest(lab / "scripts/rust_scratch.sh")
        == "ded6ec1783f557d85731f23b0160e2e812c794407b785db623d09351936e4950",
        "Wrong isolated runner",
    )
    log = private / "cargo.log"
    env = dict(PATH="/usr/bin:/bin", LANG="C.UTF-8", HOME=str(private), RUST_TMPDIR=str(private))
    with log.open("xb") as f:
        job = subprocess.run(
            ["bash", RUNNER, "cargo", "rc_integration_queue_"],
            cwd=lab,
            env=env,
            stdout=f,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
        )
    require(not job.returncode and identity() == IMAGE, "Inspect private Cargo log")
    require(
        source.read_bytes() == fragments(raw)
        and (lab / SOURCE).read_bytes() == raw
        and digest(probe) == digest(Path(__file__).with_name(probe.name)),
        "Input changed",
    )
    data = dict(
        batch=info[0]["batch"],
        feature="F18-017",
        mode="isolated-excerpts",
        rust=pins[BE],
        image=IMAGE,
        source=SOURCE_SHA,
        regions=REGIONS,
        excerpts=digest(source),
        fixture=digest(probe),
        runner=digest(lab / RUNNER),
        log=digest(log),
        tests=results(log.read_text()),
    )
    with a.output.open("x") as stream:
        print(json.dumps(data, indent=2, sort_keys=True), file=stream)
    print(data["mode"], data["tests"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for item in ("pins", "matrix", "private", "output"):
        parser.add_argument(item, type=Path)
    sys.exit(run(parser.parse_args()))
