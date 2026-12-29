"""Bind a complete standalone FE13 Python module run to the exact clean frontend checkout."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import FE, git, read_pins
from scripts.build.common import digest, require


def module_run(log):
    lines = log.splitlines()
    require(
        len(lines) >= 5
        and lines[-1] == "OK"
        and not lines[-2]
        and not lines[-5]
        and re.fullmatch("-{60,80}", lines[-4]),
        "Incomplete Python footer",
    )
    counts = re.fullmatch(r"Ran (\d+) tests in ([0-9.]+)s", lines[-3])
    require(counts and int(counts[1]) == len(lines) - 5 and len(lines) > 5, "Test count")
    cases = []
    for line in lines[:-5]:
        m = re.fullmatch(
            r"(test_[a-zA-Z0-9_]+) [(](test_fe13[a-z0-9_]*[.][A-Za-z0-9_]+[.]\1)[)] [.]{3} ok", line
        )
        require(m is not None, "Unexpected Python case")
        cases.append(m[2])
    require(len(set(cases)) == len(cases), "Repeated test")
    return dict(
        tests=len(cases),
        modules=len({name.split(".")[0] for name in cases}),
        seconds=float(counts[2]),
        idsSha256=sha256("\n".join(sorted(cases)).encode()).hexdigest(),
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("pins", "source", "log", "output"):
        p.add_argument(name, type=Path)
    a = p.parse_args()
    commit = read_pins(a.pins)[FE]
    src = a.source.resolve(strict=True)
    require(
        git(src, "rev-parse", "HEAD").decode().strip() == commit
        and not git(src, "branch", "--show-current")
        and not git(src, "status", "--porcelain", "--untracked-files=all"),
        "Expected a clean detached clone",
    )
    result = module_run(a.log.read_text())
    result.update(log=digest(a.log), commit=commit)
    with a.output.open("x") as stream:
        print(json.dumps(result, sort_keys=True, indent=2), file=stream)
    print("Validated FE13", commit[:8], result["tests"])


if __name__ == "__main__":
    main()
