"""Bind each FE13 checkout to one reviewed main baseline and recover the frozen FE11 tables.

The inventory directory can be an exported source tree without Git. Source provenance
for a named candidate always requires its Git objects and never falls back to HEAD.
"""

from functools import cache
import json
from pathlib import Path
import re
import subprocess

from fe11_baseline import require
import fe11_snapshot as frozen


ROOT = Path(__file__).resolve().parents[2]
ORIGIN = frozen.CURRENT
BUILD16 = "5bfac26db9f1c9834ce4deb49451468372cf7fe8"
BUILD16_LIVE = "abfa8ef38269f61cee1da00fc4ee071bd465a5050e6735045e1efe1ae997310a"
BUILD16_TABLES = "1d8a47bb6b7ba134b1b8974ab577a4ab4fa730d9aab4536073c587adc3f686ba"
MATRIX = "e31dde2249a107a20e47bc8c76e585458bb7c596"
MATRIX_PRODUCT = "a7006493c49558bb54a8fc8c74545192607ac4b3"
MATRIX_LIVE = "0548fdfbdc0d05b8c9e29dea5e1df5678d586b0149830ce3caf949b86f28e992"
MATRIX_TABLES = "3cf7bda41adf3790d9b85b64f1618a003b169010680d23508289e128073f07eb"
DEVTOOL = "315a1e8b986f4692015035fe19a591ed0c86f46a"
DEVTOOL_PRODUCT = "d8721926060150c428c76cb769e4542869a39e96"
DEVTOOL_LIVE = "4732f4321cbc41676ae2e4feca103466fb850250dbc2bd3c77866cfd3f62cb36"
DEVTOOL_TABLES = "38ddbbaf100ee64306faea8d7790bc4f644b4f08a8f664d7a9fbc64b2cd49c11"
RULES = "8e1e7347c34440738a87baf6ce4a6781f71cebd7"
RULES_LIVE = "dbeb81208aa5ef90586f51d8bbf0cdcaa33ad3e9b8818e8d264e37aa12cd59f7"
RULES_TABLES = "018cb465ea2a1a5bdc5d554f1e63b40e2727ab43cd56eec420a78a2deef4ea99"
FIXES = "100b6b2e1348b8da89b2a4f709374295dc417a88"
FIXES_LIVE = "72bbd0743ea22d4833204c69a51e7d98d4d6841d69a702c11b3adfee76fa16c3"
FIXES_TABLES = "1446963cacf58febc904bdf2c2ac1eab424176bae3ab20be84ba23500f065bc8"
BOUNDARIES = "7b8d54e680c9b65c299e453ea5bee283e8e23cc3"
BOUNDARIES_PRODUCT = "ddd774271ebac335926438639dd352907bd177a5"
BOUNDARIES_LIVE = "b7b632c1e0ca208776b845adb36263a908f142fa52ae0c6e27b4daf00529d9da"
BOUNDARIES_TABLES = "758c861b98574f15183c400b1831a35a55b3a1f1f4dba06c939ed2bf72756734"
WORKSPACE = "1784dd76e55b3e0e998d3cd45ada329e4940777f"
WORKSPACE_PRODUCT = "53cfda7dd5369fd3bb5b3d6826224322796b6f40"
WORKSPACE_LIVE = "77ba52eec807ea388e6d9c2c8f17ac304f9b2d3b79c0ec932ba507541679f3c5"
WORKSPACE_TABLES = "446461586748f711d0c94abc7d42651af48908b21da24fc6782d17f385f95fa2"
# 5ca40de0 and its handoff share all five main inputs.
TOUCH = "2ab9702431b708f46ea636a9225fc4d8af698f6a"
TOUCH_TEST = "2063b7278777118794edb872a0d446fd7ee8e60d"
TOUCH_LIVE = "cc76f603dd8263d430eec73149eed51beeb86c7b51fa9d1e0c99ca85e0210bbf"
TOUCH_TABLES = "c4ddb70e31da37c7f99d9720a0e72572ac394a98f6840df420968704045d619d"
PROMPTS = "ebbdf2bd0a940bc5446591e80f333989b71ecc99"
PROMPTS_PRODUCT = "de152650a7a494051f7402db4a1ae064936cfb6c"
PROMPTS_LIVE = "9509bce9663125f67e35b484e1c27529e65c4338e5afaa84191579fa67f4aa7b"
PROMPTS_TABLES = "f4e22d14ef489d644c70a3b7f133a4bfee1a6c23e6547cb0e31754a0cfc776b0"
FOUR_BUILDS = "06e07d03a92afd3c046d839433787ac8477e6d1b"
FOUR_BUILDS_PRODUCT = "177e85d835bdefab3df28cd0af99ccb2a3f4e84f"
FOUR_BUILDS_LIVE = "8e0dff9af5ef73abe4e8c90854405693727f6842e81024b13bed08e6dd5b5f4d"
FOUR_BUILDS_TABLES = "747fc991c58a78aefbcb071a216db4b96eff1b879884a0f36af816effdebe421"
# The control recovery review updated the Web and its evidence only.
CONTROL_RECOVERY = "f37aca3749a90d34ba66da80fdd4b59cf2a4fa12"
CONTROL_RECOVERY_LIVE = "5e1263fbb939c426c5e59487667578ee65137ad1162501c5e0fc9c22092ade34"
FOUR_BUILD_REVIEWS = (FOUR_BUILDS, CONTROL_RECOVERY)
DEPENDENCIES = "38fcda6114f5a0b2b9efbd85d6d0028d3b5ebcd2"
DEPENDENCIES_PRODUCT = "55bbad921d58606b6a58341b29a0e116357cbc70"
DEPENDENCIES_LIVE = "d7aa6a103232a32c78155b66a6255760a6ccdc160c7044833be8d1c45ca39331"
DEPENDENCIES_TABLES = "d769a333d77fbb1c4a5b6cbdfe54f7b1812826ec37c02b78e83793dfa997d1a0"
# Main's managed updater and the four-profile integration share a single reviewed checkout.
PATCH_UPDATE = "e0e7dad65b6e3d494697446896446bcba91a7d0d"
PATCH_UPDATE_PRODUCT = "e7feaffba5ae6c9b5ce5a24826ba0431129b9ffe"
PATCH_UPDATE_LIVE = "e891df345e2a01ef8c7a0702acc278f6baff18f05ddcafc9acdd113f4462d29b"
PATCH_UPDATE_TABLES = "54daba38b0237adf2a9de9ee665ef38b65c96a9e4c2108529c92d03de371e512"
SSH_ROLES = "746f0c57cab7ec2c6ebf05fd344b7dfe91b3badf"
SSH_ROLES_PRODUCT = "66bf1e64858ff16da0b22137688a9b785e907b58"
SSH_ROLES_LIVE = "ab602be7f9fae3c13ba551f5c5576e22503ebcccdc4c8110cef0c4eaddbdd9c4"
SSH_ROLES_TABLES = "3bd9125bbf8baca2f0122b779602113904d0866a893618ffc8fcec6b4dcfdde0"
BASELINES = {
    "8469df569f625b76d1c7f0d51bc64f41259b4524": SSH_ROLES,
    "b974a7f4660f96acfdaf1fcd54b7feacf4f18b97": PATCH_UPDATE,
    "33f307de5caff2f8b3743e05a943522f4b3a6f28": DEPENDENCIES,
    "b3b60d6d0839f00c30d7bc8e0a05e2c676a1a090": CONTROL_RECOVERY,
    "164307425a9ddaed1b4f5447f4af1a769a8e4bab": FOUR_BUILDS,
    "c3fb1c3f8577e66386e2f548815f7e65cd6243ff": PROMPTS,
    "4ffcdaf7484d8aa9ee93cc6ab76238d7251610a9": TOUCH,
    "ac30cdd47904f4e9ce6e0f062a174b383bd242ee": WORKSPACE,
    "af594b6f8b4baf7e209bdb2494dd168fdfdf4a05": BOUNDARIES,
    "59fbe6f872bb91d90a2722de43f8069dd914775b": FIXES,
    "268bc8db2a1a0fb4d52acd67df9a0789a8d354f6": RULES,
    "d73e40869623939a7471bf6794d63bc7ce0b801a": ORIGIN,
    "1378274c79be16a20d3456afa83244b7e8a544a0": BUILD16,
    "d50dab5d1868baece4c38c791106b32256c03dd8": MATRIX,
    "fb2be9e61fe90ee7ecae5caa1908bdd90560d9e4": DEVTOOL,
}
INVENTORIES = {
    frozen.LIVE: ORIGIN,
    BUILD16_LIVE: BUILD16,
    MATRIX_LIVE: MATRIX,
    DEVTOOL_LIVE: DEVTOOL,
    RULES_LIVE: RULES,
    FIXES_LIVE: FIXES,
    BOUNDARIES_LIVE: BOUNDARIES,
    WORKSPACE_LIVE: WORKSPACE,
    TOUCH_LIVE: TOUCH,
    PROMPTS_LIVE: PROMPTS,
    FOUR_BUILDS_LIVE: FOUR_BUILDS,
    CONTROL_RECOVERY_LIVE: CONTROL_RECOVERY,
    DEPENDENCIES_LIVE: DEPENDENCIES,
    PATCH_UPDATE_LIVE: PATCH_UPDATE,
    SSH_ROLES_LIVE: SSH_ROLES,
}
DEFINITION_COUNT = 310
MAIN_INPUTS = ("docs/product-inventory", "frontend", "backend", "docs/api-v2.json", "docs/events-v2.json")


@cache
def _trees(commit):
    require(re.fullmatch(r"[0-9a-f]{40}", commit), "Expected full commit ID")
    data = subprocess.check_output(
        ["git", "ls-tree", "-z", "--full-tree", f"{commit}^{{commit}}", "--", *MAIN_INPUTS], cwd=ROOT
    )
    result = {}
    for line in data.rstrip(b"\0").decode().split("\0"):
        info, path = line.split("\t", 1)
        result[path] = info
    require(result.keys() == set(MAIN_INPUTS), "Incomplete main projection")
    return result


def checkout_inventory(commit):
    trees = _trees(commit)
    baseline = BASELINES.get(trees["docs/product-inventory"].split()[-1])
    require(baseline and trees == _trees(baseline), "Review main source changes")
    return baseline


def inventory_commit(book):
    baseline = INVENTORIES.get(frozen.inventory_digest(book))
    require(baseline, "Review inventory changes")
    return baseline


def build16_definitions(data, commit):
    records = list(map(json.loads, data.splitlines()[DEFINITION_COUNT:]))
    expected = {
        BUILD16: (25, 23),
        MATRIX: (26, 23),
        DEVTOOL: (27, 23),
        RULES: (149, 119),
        FIXES: (150, 120),
        BOUNDARIES: (174, 140),
        WORKSPACE: (340, 275),
        TOUCH: (340, 275),
        PROMPTS: (343, 277),
        DEPENDENCIES: (348, 277),
        PATCH_UPDATE: (370, 294),
        SSH_ROLES: (390, 313),
        CONTROL_RECOVERY: (346, 277),
        FOUR_BUILDS: (346, 277),
    }
    require(
        (len(records), len({r["id"] for r in records})) == expected.get(commit),
        "Unexpected BUILD-16 changes",
    )
    return records


def _matrix_inverse(inputs, commit=MATRIX):
    """Undo one reviewed F24-094 change, including the prior product revision."""
    tables, product, prior_tables, prior = {
        MATRIX: (MATRIX_TABLES, MATRIX_PRODUCT, BUILD16_TABLES, BUILD16),
        DEVTOOL: (DEVTOOL_TABLES, DEVTOOL_PRODUCT, MATRIX_TABLES, MATRIX),
    }[commit]
    require(frozen.digest(inputs.items()) == tables, "Different matrix tables")
    change = build16_definitions(inputs["changes/definitions.jsonl"], commit)[-1]
    require(change["id"] == "F24-094" and change["commit"] == product, "Review matrix change")
    changes = [
        {"table": name, "keep": len(inputs[name].splitlines()) - 1}
        for name in ("changes/definitions.jsonl", "changes/main-commits.jsonl", "changes/verification.jsonl")
    ]
    changes.append(
        {"table": "features/F24.jsonl", "line": 94, "id": change["id"], "previous": change["prior"]}
    )
    return frozen.previous_inputs(inputs, changes, prior_tables, prior[:8])


def _build16_inverse(inputs):
    """Reverse both rounds, including the second updates to F24-102 and F24-103."""
    require(frozen.digest(inputs.items()) == BUILD16_TABLES, "Different BUILD-16 tables")
    result = inputs.copy()
    baseline = json.loads(inputs["baseline.json"])
    del baseline["revieweeeaea9b"]
    result["baseline.json"] = (json.dumps(baseline, ensure_ascii=False, indent=2) + "\n").encode()
    definitions = build16_definitions(inputs["changes/definitions.jsonl"], BUILD16)
    for name, count in (("definitions", DEFINITION_COUNT), ("main-commits", 21), ("verification", 9)):
        path = f"changes/{name}.jsonl"
        lines = inputs[path].splitlines(keepends=True)
        result[path] = b"".join(lines[:count])
    changed = {}
    for change in reversed(definitions):
        key = change["id"]
        folder = "features" if key.startswith("F") else "interactions"
        path = f"{folder}/{key[:3]}.jsonl"
        if path not in changed:
            changed[path] = result[path].splitlines(keepends=True)
        lines = changed[path]
        n = int(key[4:]) - 1
        row = json.loads(lines[n])
        require(row["id"] == key and row["revision"] == change["commit"], f"Wrong prior version {key}")
        del row["revision"]
        lines[n] = frozen.encoded(row | change["prior"])
    for path, lines in changed.items():
        result[path] = b"".join(lines)
    _restore_scope(result)
    require(frozen.digest(result.items()) == frozen.LIVE_TABLES, "Different 9b68fa97 tables")
    return result


def _restore_scope(result):
    """Five feature reviews kept their prior records. Nine scopes use the original F24 wording."""
    features = {r["id"]: r for r in map(json.loads, result["features/F24.jsonl"].splitlines())}
    for path in ("acceptance/feature.jsonl", "mappings/independent.jsonl"):
        lines = result[path].splitlines(keepends=True)
        for i, line in enumerate(lines):
            row = json.loads(line)
            key = row["id"]
            if key not in features:
                continue
            if path.startswith("acceptance") and key in {
                "F24-094",
                "F24-102",
                "F24-154",
                "F24-155",
                "F24-156",
            }:
                previous = row["previous"]
                del previous["origin"]
                lines[i] = frozen.encoded(previous)
            if path.startswith("mappings") and key in {
                "F24-074",
                "F24-076",
                "F24-094",
                "F24-097",
                "F24-102",
                "F24-103",
                "F24-107",
                "F24-154",
                "F24-156",
            }:
                feature = features[key]
                row["scope"] = f"独立核对{feature['name']}。{feature['when']}。"
                lines[i] = frozen.encoded(row)
        result[path] = b"".join(lines)


def _fixes_inverse(inputs):
    """Recover the original 017 rules from the recorded H079 change and review metadata."""
    require(frozen.digest(inputs.items()) == FIXES_TABLES, "Different 017 fix tables")
    change = build16_definitions(inputs["changes/definitions.jsonl"], FIXES)[-1]
    require(change["id"] == "H079", "Review import verification change")
    baseline = json.loads(inputs["baseline.json"])
    for key in ("review017", "review017Tree", "review017Files"):
        del baseline[key]
    prior = (json.dumps(baseline, ensure_ascii=False, indent=2) + "\n").encode()
    changes = [
        {"table": "changes/definitions.jsonl", "keep": DEFINITION_COUNT + 149},
        {"table": "changes/main-commits.jsonl", "keep": 71},
        {"table": "changes/verification.jsonl", "keep": 59},
        {"table": "contracts/web.jsonl", "line": 79, "id": "H079", "previous": change["prior"]},
    ]
    return frozen.previous_inputs(inputs | {"baseline.json": prior}, changes, RULES_TABLES, "017 rules")


def _restore_definitions(inputs, records):
    """Revert recorded fields and their F/W verdicts without changing unrelated rows."""
    prior = {}
    for entry in reversed(records):
        prior.setdefault(entry["id"], {}).update(entry["prior"])
    result = inputs.copy()
    for name, data in inputs.items():
        if (
            not name.startswith(("features/", "interactions/", "acceptance/"))
            and name != "contracts/web.jsonl"
        ):
            continue
        lines = data.splitlines(keepends=True)
        for i, line in enumerate(lines):
            row = json.loads(line)
            if name.startswith("acceptance/"):
                if row["id"] in prior and "previous" in row:
                    lines[i] = frozen.encoded(row["previous"])
            elif row["id"] in prior:
                row.update(prior[row["id"]])
                if row.get("revision") is None:
                    row.pop("revision", None)
                lines[i] = frozen.encoded(row)
        result[name] = b"".join(lines)
    return result


def _touch_inverse(inputs):
    """INT-077 added test evidence only, without changing a product definition or verdict."""
    require(frozen.digest(inputs.items()) == TOUCH_TABLES, "Different INT-077 tables")
    changes = []
    for path, keep in (("changes/main-commits.jsonl", 77), ("changes/verification.jsonl", 111)):
        lines = inputs[path].splitlines()
        require(
            len(lines) == keep + 1 and json.loads(lines[-1])["commit"] == TOUCH_TEST,
            "Review INT-077 evidence",
        )
        changes.append({"table": path, "keep": keep})
    return frozen.previous_inputs(inputs, changes, WORKSPACE_TABLES, WORKSPACE[:8])


def _boundaries_inverse(inputs, commit=BOUNDARIES):
    """Undo one reviewed definition batch at a time to preserve nested F/W verdicts."""
    tables, product, prior_tables, prior, counts = {
        BOUNDARIES: (BOUNDARIES_TABLES, BOUNDARIES_PRODUCT, FIXES_TABLES, FIXES, (150, 75, 93)),
        WORKSPACE: (WORKSPACE_TABLES, WORKSPACE_PRODUCT, BOUNDARIES_TABLES, BOUNDARIES, (174, 76, 98)),
        PROMPTS: (PROMPTS_TABLES, PROMPTS_PRODUCT, TOUCH_TABLES, TOUCH, (340, 78, 112)),
        FOUR_BUILDS: (FOUR_BUILDS_TABLES, FOUR_BUILDS_PRODUCT, PROMPTS_TABLES, PROMPTS, (343, 79, 113)),
        DEPENDENCIES: (
            DEPENDENCIES_TABLES,
            DEPENDENCIES_PRODUCT,
            FOUR_BUILDS_TABLES,
            CONTROL_RECOVERY,
            (346, 85, 119),
        ),
        PATCH_UPDATE: (
            PATCH_UPDATE_TABLES,
            PATCH_UPDATE_PRODUCT,
            DEPENDENCIES_TABLES,
            DEPENDENCIES,
            (348, 86, 120),
        ),
        SSH_ROLES: (SSH_ROLES_TABLES, SSH_ROLES_PRODUCT, PATCH_UPDATE_TABLES, PATCH_UPDATE, (370, 90, 124)),
    }[commit]
    label = {
        PROMPTS: "INT-006",
        FOUR_BUILDS: "four builds",
        DEPENDENCIES: "dependencies",
        PATCH_UPDATE: "managed patch update",
        SSH_ROLES: "SSH roles",
    }.get(commit, "019/023")
    require(frozen.digest(inputs.items()) == tables, f"Different {label} tables")
    definitions, commits, checks = counts
    records = build16_definitions(inputs["changes/definitions.jsonl"], commit)[definitions:]
    require(
        all(r["commit"] == product and r["prior"] for r in records),
        f"Review {label} changes",
    )
    result = _restore_definitions(inputs, records)
    changes = [
        {"table": "changes/definitions.jsonl", "keep": DEFINITION_COUNT + definitions},
        {"table": "changes/main-commits.jsonl", "keep": commits},
        {"table": "changes/verification.jsonl", "keep": checks},
    ]
    if commit in (FOUR_BUILDS, SSH_ROLES):
        # Independent scopes are derived from the feature name and conditions.
        # Only restore affected scopes, preserving all other historical text.
        path = "mappings/independent.jsonl"
        keys = {
            r["id"] for r in records if r["id"].startswith("F") and {"name", "when"}.intersection(r["prior"])
        }
        prior_features = {
            r["id"]: r
            for domain in {key[:3] for key in keys}
            for r in map(json.loads, result[f"features/{domain}.jsonl"].splitlines())
        }
        for i, row in enumerate(map(json.loads, inputs[path].splitlines()), 1):
            key = row["id"]
            if key in keys:
                feature = prior_features[key]
                scope = f"独立核对{feature['name']}。{feature['when']}。"
                changes.append({"table": path, "line": i, "id": key, "previous": {"scope": scope}})
    return frozen.previous_inputs(result, changes, prior_tables, prior[:8])


def _rules_inverse(inputs):
    """Restore the signed-off FE13 input without Git or a second product inventory."""
    require(frozen.digest(inputs.items()) == RULES_TABLES, "Different 017 tables")
    records = build16_definitions(inputs["changes/definitions.jsonl"], RULES)
    result = _restore_definitions(inputs, records[27:])
    # These contract and association rows are not in the definition log.
    changes = Path(__file__).with_name("fe13_prior_017.jsonl")
    for change in map(json.loads, changes.read_bytes().splitlines()):
        name = change["table"]
        lines = result[name].splitlines(keepends=True)
        if "keep" in change:
            lines = lines[: change["keep"]]
        else:
            i = change["line"] - 1
            row = json.loads(lines[i])
            for field in change.get("remove", []):
                del row[field]
            lines[i] = frozen.encoded(row | change["previous"])
        result[name] = b"".join(lines)
    require(frozen.digest(result.items()) == DEVTOOL_TABLES, "Different pre-017 tables")
    return result


@cache
def previous_tables(book):
    commit = inventory_commit(book)
    if commit == ORIGIN:
        return frozen.live_tables(book)
    inputs = {name: (book / name).read_bytes() for name in frozen.names(book)}
    if commit == SSH_ROLES:
        inputs = _boundaries_inverse(inputs, SSH_ROLES)
        commit = PATCH_UPDATE
    if commit == PATCH_UPDATE:
        inputs = _boundaries_inverse(inputs, PATCH_UPDATE)
        commit = DEPENDENCIES
    if commit == DEPENDENCIES:
        inputs = _boundaries_inverse(inputs, DEPENDENCIES)
        commit = CONTROL_RECOVERY
    if commit in FOUR_BUILD_REVIEWS:
        inputs = _boundaries_inverse(inputs, FOUR_BUILDS)
        commit = PROMPTS
    if commit == PROMPTS:
        inputs = _boundaries_inverse(inputs, PROMPTS)
        commit = TOUCH
    if commit == TOUCH:
        inputs = _touch_inverse(inputs)
        commit = WORKSPACE
    if commit == WORKSPACE:
        inputs = _boundaries_inverse(inputs, WORKSPACE)
        commit = BOUNDARIES
    if commit == BOUNDARIES:
        inputs = _boundaries_inverse(inputs)
        commit = FIXES
    if commit == FIXES:
        inputs = _fixes_inverse(inputs)
        commit = RULES
    if commit == RULES:
        inputs = _rules_inverse(inputs)
        commit = DEVTOOL
    if commit == DEVTOOL:
        inputs = _matrix_inverse(inputs, DEVTOOL)
    if commit in (MATRIX, DEVTOOL):
        inputs = _matrix_inverse(inputs)
    return _build16_inverse(inputs)


@cache
def _first(book):
    initial = previous_tables(book)
    return frozen.previous_inputs(initial, frozen.first_inverse(initial), frozen.FIRST_TABLES, "da458a80")


@cache
def history_tables(book):
    if inventory_commit(book) == ORIGIN:
        return frozen.tables(book)
    changes = map(json.loads, frozen.PREVIOUS.read_bytes().splitlines())
    return frozen.previous_inputs(_first(book), changes, frozen.TABLES, "FE0–10")


def coverage_changes(book):
    from fe11_current import batch_changes, changes

    commit = inventory_commit(book)
    if commit == ORIGIN:
        return set(changes(book, history_tables(book)))
    early = batch_changes(history_tables(book), _first(book), frozen.FIRST_PRODUCT, 6, 74, {"F": 14, "W": 50})
    late = batch_changes(_first(book), previous_tables(book), frozen.PRODUCT, 1, 18, {"F": 6, "W": 12})
    require(not early.keys() & late.keys(), "Unexpected overlapping changes")
    changed = early.keys() | late.keys()
    records = build16_definitions((book / "changes/definitions.jsonl").read_bytes(), commit)
    changed.update(r["id"] for r in records if r["id"].startswith(("F", "W")))
    return changed
