"""018 A Firefox workspace in the registered order. Keep single-test runs distinct."""

from batch import require
from candidate_controls import bound
from scripts.build.common import digest
import supplement_018_picker as picker

DRIVERS = picker.DRIVERS | {
    "supplement_018_picker.py": "2665ab66a842a1cc7f710881a10e702af2b6a40fc890094825e0ad70b399c16e",
}
INPUTS = {
    "package.json": "4395dc25c0edd2fbe10cf6a4ef7c23400f8c8225bab0273c14b8376d2c6d7f83",
    "tests/workspace-domains.mjs": "45107039dde1fd0a4eb46b454a72869e4651b8214f49ab0d5767409dd9a84032",
}


def command(test, name):
    for path, expected in INPUTS.items():
        require(digest(test.parents[2] / path) == expected, "Review workspace registration")
    require(name == "workspace", "Select the full Firefox workspace")
    return picker.original.command(test, name)


if __name__ == "__main__":
    execute = bound(picker.execute, DRIVERS=DRIVERS, command=command, __file__=__file__)
    raise SystemExit(bound(picker.main, TASKS={"A": ("workspace",)}, execute=execute)())
