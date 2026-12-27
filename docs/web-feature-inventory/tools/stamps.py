"""Bind each suite to the exact runner and fixture code that it executed."""

from hashlib import sha256
import sys

from snapshot import BASE, BOOK


def inputs(suite):
    paths = ["tools/regress.sh", "tools/observe.mjs", "tools/stamps.py"]
    if suite in {"fixtures", "routes"}:
        paths.append("tools/python_evidence.py")
        paths.append("tools/fixtures.txt" if suite == "fixtures" else "tests/route_checks.py")
    if suite == "extra" or suite.startswith("case-"):
        for file in sorted((BOOK / "tests").glob("*.mjs")):
            if (
                suite.startswith("case-")
                and file.name.endswith(".test.mjs")
                and file.name != suite[5:] + ".test.mjs"
            ):
                continue
            paths.append(file.relative_to(BOOK).as_posix())
    return {name: sha256((BOOK / name).read_bytes()).hexdigest() for name in paths}


def stamp(suite):
    digest = sha256((BASE + "\n" + suite + "\n").encode())
    for name, value in sorted(inputs(suite).items()):
        digest.update((name + " " + value + "\n").encode())
    return digest.hexdigest()


if __name__ == "__main__":
    print(stamp(sys.argv[1]))
