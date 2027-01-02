"""Stage 09 candidate binding. Inspection is offline, execution requires a separately reviewed full freeze."""

from hashlib import sha256
import json
from pathlib import Path
import re
from types import SimpleNamespace

from batch import BE, FE, INT, ROOT, git, read_pins, require, validate
from evidence import checked_group, context
import batch_integrity
import migration_review_lab as extra
import offline_checks
import restore_triggers_lab as triggers
import rollback_lab as rollback
from scripts.build.common import digest
from verify_matrix import checked

# Populate only after independent review of "inspect" for the final four-program candidate.
# There is no command line or environment override. Old matrices are offline references only.
APPROVED = {"010": "32f073fa4bc9511d36a7bc7c69a5f47f2a843b72ce77aa01ad1e7b57f67f4d08"}
TOOLS = Path(__file__).resolve().parent
DRIVERS = (
    "rollback_lab rollback_results rollback_probe batch_integrity batch_integrity_probe "
    "preference_retention preference_retention_probe models_probe personal_lab personal_probe "
    "inheritance_lab inheritance_probe restore_triggers_lab restore_triggers_probe offline_checks "
    "reconcile_state migration_review_lab migration_review_probe batch evidence paired service_lab"
).split()
REVIEWED = "f5dde2f612b4695e931d2224aa5b53aceeddaf99ba1c424ccfaac577c696a3c4"
PAIRS = {f"{pair}-{mode}": (pair, mode) for pair in ("AC", "BD") for mode in ("auto", "manual", "restart")}
TASKS = (
    "settings",
    "integrity",
    "offline",
    "extra",
    "personal",
    "authority",
    "inheritance",
    "triggers",
    *PAIRS,
)


def checksum(value):
    return sha256(
        json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()
    ).hexdigest()


def bundle(names, get):
    rows = "".join(k + " " + get(k) + "\n" for k in names)
    return sha256(rows.encode()).hexdigest()


def check_drivers():
    paths = {name: TOOLS / (name + ".py") for name in DRIVERS}
    require(all(p.resolve() == p and p.is_file() for p in paths.values()), "Unexpected migration tools")
    require(bundle(sorted(paths), lambda name: digest(paths[name])) == REVIEWED, "Review migration tools")
    extra.drivers(TOOLS)


def fixtures(pins):
    """Check the real Git objects used for both Web inputs before accepting a new freeze."""

    def source(branch, path):
        return sha256(git(ROOT, "show", pins[branch] + ":" + path)).hexdigest()

    def item(key, web):
        if key == "probe.py":
            return digest(TOOLS / "rollback_probe.py")
        if key.startswith("fe/frontend/"):
            return source(
                "main" if web == "AC" else FE, ("frontend" if web == "AC" else "rust-frontend") + key[11:]
            )
        if key.startswith("fe/"):
            return source(FE, key[3:])
        return source(BE if key.startswith("scripts/") else "main", key)

    for web in ("AC", "BD"):
        require(
            bundle(sorted(rollback.FIXTURES), lambda k: item(k, web)) == rollback.FIXTURE_SHA,
            "Review changed browser fixtures",
        )
    require(
        bundle(sorted(offline_checks.FIXTURES), lambda k: item(k, "AC")) == offline_checks.FIXTURE_SHA
        and bundle(triggers.SCRIPTS, lambda k: source(BE, "scripts/" + k + ".py")) == triggers.REVIEWED
        and source(BE, triggers.REFRESH) == triggers.REFRESH_SHA
        and source(BE, "scripts/test_rust_p0_routes.py") == batch_integrity.FIXTURE,
        "Review service fixture sources",
    )


def inspect(number):
    """Return the exact lock material for review, with no writes or product invocation."""
    require(re.fullmatch("[0-9]{3}", number), "Use a numeric batch")
    folder = ROOT / "docs/acceptance" / number
    paths = {
        "pins": TOOLS / f"batches/{number}.json",
        **{key: folder / (key + ".json") for key in ("versions", "matrix", "freeze")},
    }
    require(all(p.resolve() == p and p.is_file() for p in paths.values()), "Need the complete frozen matrix")
    pins = read_pins(paths["pins"])
    validate(pins)
    version, public, lock = (checked(paths[k]) for k in ("versions", "matrix", "freeze"))
    require(
        lock == {k: public[k] for k in ("batch", "snapshot", "versions")}
        and digest(paths["versions"]) == lock["versions"]
        and version["batch"] == lock["batch"]
        and version["branches"] == public["branches"]
        and version["framework"] == public["framework"] == public["branches"][INT]
        and pins == {k: row["commit"] for k, row in public["branches"].items()}
        and set(public["groups"]) == set("ABCD")
        and len({r["run"] for r in public["groups"].values()}) == 4,
        "Mixed or incomplete candidate",
    )
    check_drivers()
    fixtures(pins)
    return dict(number=number, pins=pins, freeze=lock, matrix=digest(paths["matrix"]), drivers=REVIEWED)


def authorized(number):
    require(
        number in APPROVED and re.fullmatch("[0-9]{3}", number) and int(number) >= 10,
        "Candidate has not been frozen for migration",
    )
    stamp = inspect(number)
    require(checksum(stamp) == APPROVED[number], "Candidate changed after review")
    return stamp


def verify(matrix, stamp):
    path = ROOT / "docs/acceptance" / stamp["number"] / "matrix.json"
    require(digest(path) == stamp["matrix"], "Changed published candidate")
    public = checked(path)
    version, sources, lock = raw = context(matrix, stamp["pins"])
    require(
        lock == stamp["freeze"]
        and public
        == dict(
            **lock,
            branches=version["branches"],
            framework=version["framework"],
            sources=sources,
            groups=public["groups"],
        ),
        "Unexpected candidate assembly",
    )
    for group in "ABCD":
        target, proof = checked_group(matrix, raw, group)
        require(
            proof == public["groups"][group] and digest(target / "backend/codex-rc") == proof["binarySha256"],
            "Candidate program or Web changed",
        )


def _copy(module, edits=(), **values):
    """Isolate the reviewed driver's namespace. Only fixed batch-binding sites can differ."""
    check_drivers()
    require(module in DRIVERS, "Unknown driver")
    path = TOOLS / (module + ".py")
    text = path.read_text()
    for old, new in edits:
        require(text.count(old) == 1, "Changed binding site")
        text = text.replace(old, new)
    scope = dict(__file__=str(path), __name__="candidate_" + module)
    exec(compile(text, str(path), "exec"), scope)
    scope.update(values)
    return SimpleNamespace(**scope)


def adapter(stamp, task):
    """Keep the original probes, input checks, assertions and time limits in the new namespace."""
    n, pins, freeze = stamp["number"], stamp["pins"], stamp["freeze"]
    require(
        task in TASKS and re.fullmatch("[0-9]{3}", n) and re.fullmatch("[0-9a-f]{32}", freeze["batch"]),
        "Invalid fixture choice",
    )
    if task in ("settings", "integrity"):
        lab = _copy(
            "batch_integrity",
            (
                ("integration/batches/007.json", f"integration/batches/{n}.json"),
                ("docs/acceptance/007/matrix.json", f"docs/acceptance/{n}/matrix.json"),
                ('number="007"', f'number="{n}"'),
            ),
            MATRIX=stamp["matrix"],
        )
        return (
            lab
            if task == "integrity"
            else _copy("preference_retention", [('number="007"', f'number="{n}"')], lab=lab)
        )
    if task == "triggers":
        return _copy(
            "restore_triggers_lab",
            (
                ('if batch == "007":', f'if batch == "{n}":'),
                ('refreshed = batch in ("006", "007")', f'refreshed = batch == "{n}"'),
            ),
            INPUTS={n: ("matrix", freeze["batch"], pins[BE])},
            PINS_007=pins,
            FREEZE_007=freeze,
        )
    if task in ("authority", "offline", "extra"):
        lab = _copy("offline_checks", MATRICES={n: stamp["matrix"]})
        if task == "offline":
            return lab
        if task == "authority":
            return _copy(
                "reconcile_state",
                [("from offline_checks import prepare", "prepare = candidate_prepare")],
                candidate_prepare=lab.prepare,
            )
        return _copy(
            "migration_review_lab", [('output, "007", HELPER', f'output, "{n}", HELPER')], offline_checks=lab
        )
    lab = _copy("rollback_lab", VERSIONS={pins[BE]: freeze["versions"]})
    if task == "personal":
        return _copy("personal_lab", review=lab.review)
    if task == "inheritance":
        return _copy(
            "inheritance_lab",
            [
                (
                    'in ("82df2e9cf94b42e9a5402b0995879a91", "0758f07e88b04e8ab9c79280b0d73ac0")',
                    "== candidate_id",
                ),
            ],
            review=lab.review,
            candidate_id=freeze["batch"],
        )
    return lab
