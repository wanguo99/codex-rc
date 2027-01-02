"""018 browser-only recheck of INT-011 A and INT-066 D. No candidate service starts."""

import argparse
from pathlib import Path

from batch import ROOT, require
from candidate_controls import bound
import catalog_recheck_web as original
from scripts.build.common import digest
from upload_018 import fixed

TASKS = {"A": ("attachments", "picker"), "D": ("old", "current", "media", "menu", "hold")}
FILES = original.FILES | {
    "A": (original.FILES["A"][0], "ba14cf9db7ddb157cc995c8d497003bde4aaa7ffac0b570425130dfa430e19b2"),
}
DRIVERS = {
    "catalog_recheck_web.py": "a54d32b2c91ff650aafae61a4fd2311afa1eba04be4b7af7924ce5dd6d27de4c",
    "theme.py": "2ef0559fd7e48a2000115866b1dd9d7d80f44da60d1fd912430b873f4acd8b57",
    "web_lab.py": "91d6c06280442dbf0e9a5dee1adaa2f03663eb402dacc13f26547cb2214646f9",
}
SCRIPTS = {
    "attachments": FILES["A"][1],
    "picker": "a7c6e30d0b5c8cb9ae1295b93fd311cbbded81a732049077090738b5f28f4269",
    "old": original.theme.SCRIPT,
    "current": FILES["D"][1],
    "media": "291aebc9a213ca1e2ed8c8ee522fc8ef2f0cb1deac019674abafd3a28df5fa39",
    "menu": "6af7d2f6fa7bf56301f900e4c34b1de4c263b14a9759b292950657543a44aaf4",
    "hold": "5d2fb3b3db8056e5a4a904c4dbb8597ffc515769274c2c2bb98c20ad8d25833f",
}


def candidate(path):
    # Only the 017 execution context is rebound. The unchanged old command
    # must continue extracting the original 015 tab fixture.
    require(path == ROOT / "integration/batches/017.json", "Review original context selection")
    return fixed()


def command(test, name):
    cmd, script = original.command(test, name)
    require(digest(script) == SCRIPTS[name], "Review generated browser input")
    return cmd, script


def execute(matrix, browsers, group, output, journal):
    for name, expected in DRIVERS.items():
        require(digest(Path(__file__).with_name(name)) == expected, "Review changed observer")
    journal.data.update(drivers=DRIVERS)
    run = bound(original.execute, FILES=FILES, read_pins=candidate, command=command, __file__=__file__)
    run(matrix, browsers, group, output, journal)


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("group", choices=TASKS)
    cli.add_argument("--jobs", nargs="+")
    cli.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    args = cli.parse_args()
    jobs = args.jobs or TASKS[args.group]
    require(set(jobs) <= set(TASKS[args.group]), "Select only focused inputs")
    return bound(original.run, execute=execute)(
        args.matrix.resolve(strict=True),
        args.browsers.resolve(strict=True),
        args.output.absolute(),
        args.group,
        jobs,
    )


if __name__ == "__main__":
    raise SystemExit(main())
