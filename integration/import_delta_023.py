"""Run three additional import checks from one reviewed test file against unchanged 023 D."""

from hashlib import sha256

from batch import BE, ROOT, git, require
from candidate_controls import bound
import import_023 as base

TEST_COMMIT = "2da325d38ffebfdb13003df4c1f85576db4ff28a"
FIXTURE = "0ab3d818376ebf597c4ed4f90b2d323d930925608dbea61747a9a702deb3baf6"
OTHER = (
    "scripts/rust_order_seen.mjs",
    "scripts/rust_update_polling.mjs",
    "scripts/test_rust_models.py",
    "scripts/test_rust_order.py",
    "scripts/test_rust_order_revocation.py",
    "scripts/test_rust_p0_routes.py",
)
WAIT = ("scripts/test_rust_manual_stop.py", "scripts/rust_fixture.py")
PRIOR = {"temporary_limit": "exhausted", "temporary_margin": "spare", "temporary_check": "temporary_check"}
REGISTER = bound(base.previous.register, CASES=tuple(PRIOR))


def extract(original):
    require(sha256(original).hexdigest() == base.VERIFY, "Wrong original import suite")
    script = git(ROOT, "show", TEST_COMMIT + ":" + base.FILE)
    require(sha256(script).hexdigest() == FIXTURE, "Unexpected new import suite")
    return script.decode()


def scope():
    pins, ids = base.reviewed()
    parent = pins[BE]
    require(git(ROOT, "show", "-s", "--format=%P", TEST_COMMIT).decode().strip() == parent, "Wrong parent")
    changed = git(ROOT, "diff", "--name-only", "--no-renames", parent, TEST_COMMIT).decode().splitlines()
    require(sorted(changed) == sorted((*OTHER, base.FILE)), "Review changes outside the seven test files")
    extract(git(ROOT, "show", parent + ":" + base.FILE))
    return pins, ids


def verify_lab(lab):
    base.checked(lab, FIXTURE)
    pins, _ = scope()
    for name in (*OTHER, *WAIT):
        original = git(ROOT, "show", pins[BE] + ":" + name)
        require((lab / name).read_bytes() == original, "Different supporting fixture")


JOBS = {case: (case, extract) for case in PRIOR}
CHECKED = bound(base.attempt, REGISTER=REGISTER)


def attempt(args, pins, case, adapt, entry):
    status = CHECKED(args, pins, case, adapt, entry)
    verify_lab(args.output / "lab")
    return status


RUN = bound(base.run, CASES=tuple(PRIOR), attempt=attempt)


if __name__ == "__main__":
    args = base.parse(__doc__)
    scope()
    raise SystemExit(RUN(args, JOBS, __file__))
