"""014. B mock-workspace upload order and separate 012-style B/D destination probes."""

import argparse
from hashlib import sha256
from pathlib import Path

from batch import FE, ROOT, git, require
from candidate_controls import bound
from evidence import checked_group, context
from frontend_increment import RECORDS, reviewed
from rollup import tls_files
import scope_012 as lab
from scripts.build.common import digest, read

HERE = Path(__file__).resolve().parent
PUBLIC = ROOT / "docs/acceptance/014"
PINS = "eb777029701154ca305226f955f154016a84426268f9057fec860e5f4158f13f"
MATRIX = "2844917ce807a534208809fc47944fe5af923332a231b84f896552d6f910dbef"
BRANCH = "c7f0c6467a8d7840a8f326a979396f692605a3a6"
BEFORE = "2a380d0d4dd50d10ca2ea0b78e104c8e25c71215"
FIX = "5cf8d78df9ce419ed3d6878bf400a328d1b95afc"
PRODUCT = "5d801c4dcd61e087e1987c88c1b2d8b8ac8c96ac"
PATH = Path("frontend/tests/fe13")
SUITE = "upload-catalog-race.test.mjs"
UNIT = "upload-sequence.test.mjs"
TRACE = "check-014-trace.test.mjs"
MOCK = {
    SUITE: "264f66e4692a212b3be6cf10b8fca4dbc05116a07d6b839d2586553debffd2c1",
    UNIT: "726a4d14fc5e3ccfaa10995bb004f2ba2164f0d1599591c031b8929fe60e5a9c",
    "upload-observer.mjs": "7b93802fd9ea9be3126400d9297825c847040952395da4da5b72153040594fb6",
}
TOOLS = {
    "scope_012.py": "1266bd0a30e7a65ba8eea450e5fcbe1316c6bddc1bd3b446c490675e621fdf2b",
    "candidate_controls.py": "84a7cde18b419ff84625ae752c958f9873a1b0273e2b85f95b694b0286b3a4e1",
}
CASES = ("before", "between", "other thread", "cancel", "stable", "refresh first")
LANES = ("mock", "directory")


def projection(original):
    """Observe the same snapshot as the suite. Emit only after all original assertions."""
    require(sha256(original).hexdigest() == MOCK[SUITE], "Not the reviewed fixture")
    source = original.decode()
    previous = "        checkDestination(await page.evaluate(() => window.destination.calls), sequence, expected[event])"
    last = (
        "        assert.deepEqual([ctx.commandWrites, ctx.interactionWrites, ctx.windowWrites], [[], [], []])"
    )
    require(source.count(previous) == source.count(last) == 1, "Recheck trace boundaries")
    source = source.replace(
        previous,
        """        const captured = await page.evaluate(() => window.destination.calls)
        checkDestination(captured, sequence, expected[event])""",
    )
    return source.replace(
        last,
        last
        + """
        console.log('CHECK014 ' + JSON.stringify({
          event,
          methods: captured.map(c => c.name),
          refresh: captured.filter(c => c.name === 'readCommandControl').map(c =>
            c.cwd === original ? 'old' : c.cwd === replacement ? 'new' : 'other'),
          order: captured.filter(c => c.name !== 'readCommandControl').map(c => [c.start, c.end]),
          directories: captured.filter(c => c.name === 'readProjectDirectory').map(c =>
            c.error ? 'error' : c.aborted ? 'aborted' : c.cwd === original ? 'old' : 'new'),
          receipts: captured.filter(c => c.name === 'uploadProjectFile').map(c => c.receipt[3]),
          wire: sequence.map(x => x === 'GET' ? 'GET' : 'POST'),
          sent: sent.length,
          missingWireBody: writes.filter(x => x[3] === null).length,
        }))""",
    ).encode()


def fingerprints():
    base = lab.fingerprints()
    require(
        digest(HERE / "batches/014.json") == PINS
        and all((HERE / f).resolve() == HERE / f and digest(HERE / f) == h for f, h in TOOLS.items()),
        "Changed input or driver",
    )
    for name, expected in lab.FIXTURES.items():
        current = git(ROOT, "show", f"{BRANCH}:{lab.SCRIPTS}/{name}")
        require(sha256(current).hexdigest() == expected, "Different 012 fixture")
    for ref in (BEFORE, BRANCH):
        tree = git(ROOT, "rev-parse", ref + ":rust-frontend/src").decode().strip()
        require(tree == PRODUCT, "Different product tree")
    require(git(ROOT, "rev-parse", FIX + "^").decode().strip() == BEFORE, "Wrong parent")
    mock = {}
    for ref in (FIX, BRANCH):
        for name, expected in MOCK.items():
            mock[name] = git(ROOT, "show", f"{ref}:rust-{PATH}/{name}")
            require(sha256(mock[name]).hexdigest() == expected, "Changed upload suite")
    base["tools"].update(TOOLS | {Path(__file__).name: digest(Path(__file__))})
    return dict(
        **base, tests=MOCK, trace=sha256(projection(mock[SUITE])).hexdigest(), fix=FIX, product=PRODUCT
    )


def public():
    pins, pub = reviewed("014")
    old, prior = reviewed("013")
    require(
        RECORDS["014"] == MATRIX
        and pins[FE] == BRANCH
        and old[FE] == BEFORE
        and all(prior["groups"][g]["frontendSha256"] == pub["groups"][g]["frontendSha256"] for g in "BD"),
        "Not this Web increment",
    )
    return pins, pub


def binding(matrix):
    pins, pub = public()
    frozen = read(PUBLIC / "freeze.json")
    src = context(matrix, pins)
    require(
        src[0]["branches"] == pub["branches"]
        and src[1] == pub["sources"]
        and src[2] == frozen == {k: pub[k] for k in ("batch", "versions", "snapshot")},
        "Wrong private assembly",
    )
    targets, groups = {}, {}
    for group in "BD":
        target, proof = checked_group(matrix, src, group)
        require(proof == pub["groups"][group], "Unknown combination")
        served = tls_files(target / "frontend/dist")
        require(
            served["publicFiles"] + sum(served["compressedFiles"].values()) == proof["frontendFiles"],
            "Incomplete Web evidence",
        )
        targets[group] = target
        groups[group] = dict(
            run=proof["run"],
            web=proof["frontendSha256"],
            served=served,
            service=pins["main"] if group == "B" else proof["binarySha256"],
        )
    require(all(groups["B"][k] == groups["D"][k] for k in ("served", "web")), "B/D Web mismatch")
    return targets, dict(
        number="014", matrix=MATRIX, pins=pins, freeze=frozen, groups=groups, **fingerprints()
    )


def profiles(lane):
    require(lane in LANES, "Unknown suite")
    if lane == "directory":
        return lab.profiles(lane)
    return (
        ["B-node-order"]
        + [f"B-{e}-{n}" for e in lab.ENGINES for n in (1, 2, 3)]
        + [f"B-{e}-trace" for e in lab.ENGINES]
    )


def arguments(lane, label):
    require(label in profiles(lane), "Unexpected profile")
    if lane == "directory":
        return lab.arguments(lane, label)
    _, engine, case = label.split("-")
    args = ["node", "--test", "--test-reporter=tap", "--test-concurrency=1"]
    name = {"order": UNIT, "trace": TRACE}.get(case, SUITE)
    if case == "trace":
        args.append("--test-name-pattern=^W16-(?:162/179/186/191 verify|160/162 refresh)")
    return "chromium" if engine == "node" else engine, [*args, str(PATH / name)]


def verify_mock(src, meta, group):
    require(group == "B", "Workspace only uses B")
    lab.verify(src, meta, group)
    folder = src / PATH
    require(
        all((folder / k).resolve() == folder / k and digest(folder / k) == v for k, v in MOCK.items()),
        "Changed mock",
    )
    trace = folder / TRACE
    require(trace.resolve() == trace, "Linked trace")
    if not trace.exists():
        with trace.open("xb") as out:
            out.write(projection((folder / SUITE).read_bytes()))
    require(digest(trace) == meta["trace"], "Wrong trace")


def run(args):
    # Reuse the isolated, serial 012 launcher. Never modify its selectors or module globals.
    return bound(
        lab.run,
        binding=binding,
        fingerprints=fingerprints,
        profiles=profiles,
        arguments=arguments,
        verify=verify_mock if args.lane == "mock" else lab.verify,
    )(args)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("lane", choices=LANES)
    p.add_argument("matrix", type=Path)
    p.add_argument("folder", type=Path)
    p.add_argument("--retry", nargs="+")
    raise SystemExit(run(p.parse_args()))
