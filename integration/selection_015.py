"""Replay the 015 catalog and Plan controls against both independent Web increments."""

from hashlib import sha256
import sys

from batch import FE, ROOT, git, read_pins, require
from candidate_controls import bound
from frontend_increment import reviewed
import paired
import rollup

PREFIX = "scripts/frontend_acceptance/"
FRONT = "22caed21818dabe485eef6dd1f0e448f5f05bad8"
CASES = {
    "clients": paired.CASES["clients"],
    "strip": "fe13_status_unavailable_pair",
    "refusal": "fe13_plan_refusal_pair",
}
HASHES = {
    "fe13_status_unavailable_pair.py": "b81f47f96325daf03c7e5420fd3fee0c7649cc5a10eb875fda9f59d49758aa3d",
    "fe13_status_unavailable_pair.mjs": "2d1b59ebc964cb8e5468baa8dcf04e2e884e10e806dade572848e6ad401681c0",
    "fe13_plan_refusal_pair.py": "710437900a36d0dc1c2c72b2672bf63ea23e83aa9b5a4c884bffbbed204a6095",
    "fe13_plan_refusal_pair.mjs": "32045a412a92fd5e97edb1165f2c8c7fac3410f44364082e0a1e688c2b553263",
    "status_unavailable_pair.py": "a0ccea22232c05896f3c5b663e16f273b0127ac7a816e3febffcd0ddda7555ba",
    "status_controls_pair.mjs": "5deba1c0262e70d29d21fd779fc6c8b3fad0270fdebddae3120242e8a479ea8e",
    "plan_fixture.mjs": "16411f9d7c2195d8c933a5a511344a4a5d84ee09975df203b78edd59453dd846",
    "plan_target.py": "8de483a055c5322c3aa92357aed37b3f710bd4752fdadbc059465c033d0f2f66",
    "registry_fixture.mjs": "b3a3df6de7a3ed8633bc6b8dd6f7600859a5ab073303bc2ec98c4529ab5e166c",
}
# 014 lacks the four new files. Always compare exactly the same browser programs.
NEW = {k for k in HASHES if k.startswith("fe13_")}


def source(name, data):
    require(name in HASHES and sha256(data).hexdigest() == HASHES[name], "Different fixture: " + name)
    return data.decode()


def change(text, old, new):
    require(text.count(old) == 1, "Ambiguous fixture change")
    return text.replace(old, new)


def instrument(name, data):
    """Only the target selection and obsolete negative expectations change on Rust."""
    text = source(name, data)
    if name == "fe13_plan_refusal_pair.py":
        text = change(text, 'assert mode == "python"', 'assert mode == "rust"')
        text = change(
            text,
            "args = parser.parse_args()",
            'parser.add_argument("--rust-binary",type=Path,required=True)\n    args = parser.parse_args()',
        )
        text = change(text, "run(Path(home), None,", "run(Path(home), args.rust_binary.resolve(strict=True),")
    elif name == "fe13_plan_refusal_pair.mjs":
        text = change(text, "mode === 'python' && prompt", "mode === 'rust' && prompt")
    elif name == "fe13_status_unavailable_pair.mjs":
        text = change(text, "assert.equal(mode, 'python')", "assert.equal(mode, 'rust')")
    elif name == "status_unavailable_pair.py":
        # This in-process Python logger does not observe a separately running Rust service.
        # The browser still needs TARGET_READ_UNAVAILABLE and the service must receive the search.
        text = change(
            text,
            'self.calls("account/rateLimits/read") == ([{}] if mode == "python" else [])',
            'mode == "rust" and self.calls("account/rateLimits/read") == [{}]',
        )
    elif name == "status_controls_pair.mjs":
        text = change(text, "if (python) await quota.waitFor()", "await quota.waitFor()")
        text = change(
            text,
            """(python
        ? usage.available && usage.items.length === 1
        : limits.headers()['x-rc-stub'] === 'true' &&
          !usage.available &&
          !usage.items.length &&
          !(await quota.count()))""",
            """(mode === 'rust' && !limits.headers()['x-rc-stub'] &&
         usage.available && usage.items.length === 1)""",
        )
        text = change(
            text,
            "python ? '固定合成会话与连接代次，原生额度快照可用' : '相同作用域，Rust 额度为占位响应，无虚构额度入口'",
            "'固定合成会话与连接代次，Rust 原生额度快照可用'",
        )
    return text


def prepare(folder, target, version, group, matrix, browsers):
    src, env = paired.prepare(folder, target, version, group, matrix, browsers)
    for name in HASHES:
        path = src / PREFIX / name
        if name in NEW and not path.exists():
            require(version["branches"][FE]["commit"] != FRONT, "Missing new file")
            path.write_bytes(git(ROOT, "show", FRONT + ":" + PREFIX + name))
        data = path.read_bytes()
        source(name, data)
        if group == "D":
            new = instrument(name, data)
            if new != data.decode():
                path.write_text(new)
    if group == "D":
        env["RC_FE13_PLAN"] = "current"
    return src, env


def run(args):
    require(args.pins.stem in ("014", "015") and not args.explain, "Use the reviewed controls")
    pins, matrix = reviewed(args.pins.stem)
    require(
        read_pins(args.pins) == pins
        and set(args.groups) <= set("BD")
        and (args.pins.stem == "014" or pins[FE] == FRONT),
        "Use 014 or 015 B/D",
    )
    require(paired.digest(args.matrix / "versions.json") == matrix["versions"], "Wrong build")
    probe = bound(paired.probe, CASES=CASES)
    return bound(paired.run, prepare=prepare, probe=probe)(args)


if __name__ == "__main__":
    if sys.argv[1:2] == ["publish"]:
        del sys.argv[1]
        bound(rollup.main, CASES=CASES)()
    else:
        sys.exit(bound(paired.cli, CASES=CASES, run=run)())
