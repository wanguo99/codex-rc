"""Run the delivered FE13 transition on the two verified Web directories and one Python tree."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from batch import FE, ROOT, read_pins, require
from evidence import checked_group, context
from paired import prepare
from scripts.build.artifacts import manifest
from scripts.build.common import read


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    os.umask(0o077)
    root = args.matrix.resolve(strict=True)
    output = args.output.absolute()
    require(
        output == output.resolve()
        and output.is_relative_to(ROOT / ".local")
        and not output.is_relative_to(root),
        "Use a fresh private directory",
    )
    pins = read_pins(ROOT / "integration/batches/024.json")
    src = context(root, pins)
    verified = read(ROOT / "docs/acceptance/024/matrix.json")
    require(src[0]["batch"] == verified["batch"], "Not the accepted A/B build")
    dest = {}
    for group in "AB":
        folder = output / group
        folder.mkdir(parents=True)
        target, proof = checked_group(root, src, group)
        require(proof == verified["groups"][group], "Changed build")
        work, env = prepare(folder, target, src[0], group, root, Path.home() / ".cache/ms-playwright")
        dest[group] = work
        dist = work / "frontend/dist"
        require(manifest(dist)["sha256"] == proof["frontendSha256"], "Changed Web")
        result = subprocess.check_output(
            [
                sys.executable,
                "-B",
                "-c",
                'import json; from pathlib import Path; from pair_evidence import resources; print(json.dumps(resources(Path("frontend/dist"))))',
            ],
            cwd=work,
            env=env,
        )
        inputs = dict(
            group=group,
            backend=pins["main"],
            backendTree=src[0]["sources"]["backend"]["tree"],
            frontend=pins["main" if group == "A" else FE],
        )
        (work / "fe13-source.json").write_text(json.dumps(inputs | json.loads(result)))
    command = [sys.executable, "-B", "scripts/frontend_acceptance/fe13_web_switch.py", dest["A"], dest["B"]]
    with (output / "switch.jsonl").open("xb") as f:
        subprocess.run(command, env=env, cwd=dest["B"], stdout=f, check=True)
    rows = [json.loads(line) for line in (output / "switch.jsonl").read_bytes().splitlines()]
    require(
        [r["group"] for r in rows] == list("ABA") and [r["revision"] for r in rows] == [0, 1, 2],
        "Incomplete transition",
    )
    print([(r["group"], r["revision"], r["writes"], r["streams"]) for r in rows])


if __name__ == "__main__":
    main()
