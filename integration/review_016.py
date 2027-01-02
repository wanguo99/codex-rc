"""Run the identical recovery exercise on 015 and 016. Do not modify either build."""

from hashlib import sha256
import sys

from batch import FE, ROOT, git, read_pins, require
from candidate_controls import bound
from frontend_increment import reviewed
import paired
import rollup
from selection_015 import FRONT as PREVIOUS, PREFIX, change

FRONT = "24d20c187683c3bf1a014106081e0c8889416ef8"
ENTRY = "fe13_receipt_guard_pair"
CASES = {"clients": paired.CASES["clients"], "reconcile": ENTRY}
HASHES = {
    "fe13_receipt_guard_pair.py": "0f6b6b5cbdcbd07a40c0b85a4d631c5de7415c2f4dc2e6eefd3cb02fa4e5b99a",
    "fe13_receipt_guard_pair.mjs": "7097c580f713c6401b36b71486d774d7b045db1553ac49dbd1e27eb324f46213",
    "receipt_publication_pair.py": "db439859ccfd61926793436f68e828bd52ea4cd3388bb92b647a447fe5bbc0d9",
    "receipt_targets_pair.py": "4e8308668b21344eeb910766288bc8e5aac59038532cfcc3ec46ffadad1cc2aa",
    "receipt_targets_pair.mjs": "3b15068f99dc35da11cc58eaa6509b070399f01df2b4812c71d6df2ac2b7d979",
    "registry_fixture.mjs": "b3a3df6de7a3ed8633bc6b8dd6f7600859a5ab073303bc2ec98c4529ab5e166c",
    "interaction_pair.mjs": "8d3af1986ac4219b13f91007e2ddee2d88417735bb1b420dfe6ea4f7e791f409",
}
CHECKS = [
    "FE13.guard." + key for key in "catalog unknown W17-086 retry held restored W21-007 switch native".split()
]


def fixture(name, data, group):
    require(
        group in ("B", "D") and name in HASHES and sha256(data).hexdigest() == HASHES[name],
        "Unknown receipt fixture",
    )
    text = data.decode()
    if group == "D":
        if name == ENTRY + ".py":
            text = change(
                text,
                "args = parser.parse_args()",
                'parser.add_argument("--rust-binary", type=Path, required=True)\n    args = parser.parse_args()',
            )
            text = change(
                text, "run(Path(home), None,", "run(Path(home), args.rust_binary.resolve(strict=True),"
            )
        if name == ENTRY + ".mjs":
            # Require an attached idle thread, raw H086 serial capability and followCurrent.
            text = change(text, "await send(page, activate, a)", "await send(page, activate, a, true)")
            text = change(text, "Python 独立核对", "Rust 合成目标独立核对")
    return text.encode()


def prepare(folder, target, version, group, matrix, browsers):
    src, env = paired.prepare(folder, target, version, group, matrix, browsers)
    for name in HASHES:
        path = src / PREFIX / name
        if name.startswith(ENTRY + ".") and version["branches"][FE]["commit"] == PREVIOUS:
            require(not path.exists(), "Unexpected prior fixture")
            path.write_bytes(git(ROOT, "show", FRONT + ":" + PREFIX + name))
        original = path.read_bytes()
        current = fixture(name, original, group)
        if current != original:
            path.write_bytes(current)
    return src, env


def verify_result(result):
    if result["case"] == "reconcile":
        found = [k for k in result["checks"] if k.startswith("FE13.guard.")]
        require(found == (CHECKS if result["passed"] else CHECKS[: len(found)]), "Incomplete guard trace")
    return result


def probe(*args):
    return verify_result(bound(paired.probe, CASES=CASES)(*args))


def run(args):
    number = args.pins.stem
    require(number in ("015", "016") and not args.explain, "Wrong iteration")
    pins, matrix = reviewed(number)
    require(
        read_pins(args.pins) == pins
        and set(args.groups) <= set("BD")
        and pins[FE] == (PREVIOUS if number == "015" else FRONT),
        "Use the reviewed FE and B/D",
    )
    require(paired.digest(args.matrix / "versions.json") == matrix["versions"], "Wrong batch")
    return bound(paired.run, prepare=prepare, probe=probe)(args)


if __name__ == "__main__":
    if sys.argv[1:2] == ["publish"]:
        del sys.argv[1]
        bound(rollup.main, CASES=CASES)()
    else:
        sys.exit(bound(paired.cli, CASES=CASES, run=run)())
