"""Present BUILD-16 changes alongside the immutable FE13.4 mapping."""

from collections import defaultdict
import json

from fe11_baseline import index, require
from fe13_inventory import (
    BOUNDARIES,
    DEPENDENCIES,
    DEVTOOL,
    DEVTOOL_PRODUCT,
    FIXES,
    FOUR_BUILD_REVIEWS,
    MATRIX,
    MATRIX_PRODUCT,
    ORIGIN,
    PATCH_UPDATE,
    PROMPTS,
    RULES,
    SSH_ROLES,
    TOUCH,
    WORKSPACE,
    build16_definitions,
    inventory_commit,
    previous_tables,
)
from fe13_mapping_sources import contents, excerpt
from matrix import BOOK


def records(pattern):
    """Keep FE13.4 pinned, including ownership and review metadata."""
    frozen = previous_tables(BOOK)
    for path in sorted(BOOK.glob(pattern)):
        key = path.relative_to(BOOK).as_posix()
        if key in ("mappings/operations.jsonl", "mappings/review.jsonl"):
            yield from map(json.loads, contents(ORIGIN, "docs/product-inventory/" + key))
            continue
        data = frozen[key] if key in frozen else path.read_bytes()
        yield from map(json.loads, data.splitlines())


def historical_reference(commit, key, revision, ref):
    if commit in FOUR_BUILD_REVIEWS and key == "F24-094":
        # The profile revision retained these pointers to the earlier matrix
        # fixtures. Check their relocated definitions, not unrelated lines.
        moves = {
            "tests/build/prepare_matrix.py": {166: 167, 174: 175, 257: 279},
            "tests/build/test_matrix.py": {247: 293, 277: 323},
        }
        path, line = ref.rsplit(":", 1)
        if line.isdecimal() and (target := moves.get(path, {}).get(int(line))):
            require(
                excerpt(DEVTOOL_PRODUCT, ref) == excerpt(commit, f"{path}:{target}"),
                f"Review matrix fixture relocation {ref}",
            )
            return True
    original = excerpt(revision, ref)
    if commit in (PATCH_UPDATE, SSH_ROLES) and key == "F24-103":
        # Main's new release-baseline assertion moved these two test definitions by four lines.
        moved = {
            "tests/build/test_workflows.py:134": "tests/build/test_workflows.py:138",
            "tests/build/test_workflows.py:260": "tests/build/test_workflows.py:264",
        }
        if ref in moved:
            require(original == excerpt(commit, moved[ref]), f"Review workflow test relocation {ref}")
            return True
    if (commit, key, ref) == (PROMPTS, "F24-103", "scripts/build/web-tests.sh:50"):
        # The integrated runner moved its final command up one line. Verify
        # that command exactly while keeping the old location historical.
        runner = contents(commit, "scripts/build/web-tests.sh")
        require(len(runner) == 49 and runner[-1:] == original, "Review browser runner relocation")
        return True
    return original != excerpt(commit, ref)


def review(book):
    """Check changed references against their actual revisions without upgrading any verdict."""
    commit = inventory_commit(book)
    if commit == ORIGIN:
        return {"commit": commit}, {}

    def current(name):
        return list(map(json.loads, (book / name).read_bytes().splitlines()))

    old = previous_tables(book)
    definitions = build16_definitions((book / "changes/definitions.jsonl").read_bytes(), commit)
    updates = defaultdict(dict)
    edited = {r["id"] for r in definitions if r["id"].startswith(("F", "W"))}
    changed_refs = 0
    superseded = []
    for prefix in sorted({key[:3] for key in edited}):
        group = "features" if prefix.startswith("F") else "interactions"
        file = f"{group}/{prefix}.jsonl"
        before = index(map(json.loads, old[file].splitlines()))
        for item in current(file):
            key = item["id"]
            if key not in edited:
                continue
            updates[key]["product"] = item
            for field in ("frontend", "backend", "sources", "checks"):
                for ref in item.get(field, []):
                    if ref in before[key].get(field, []):
                        continue
                    if historical_reference(commit, key, item["revision"], ref):
                        superseded.append((key, ref))
                        updates[key].setdefault("historicalReferences", []).append(ref)
                    changed_refs += 1

    for name, field in (
        ("acceptance/feature.jsonl", "acceptance"),
        ("acceptance/interaction.jsonl", "acceptance"),
        ("mappings/independent.jsonl", "independent"),
    ):
        for original, item in zip(map(json.loads, old[name].splitlines()), current(name), strict=True):
            if item != original:
                require(item["id"] in edited, f"Unexpected {field} change")
                updates[item["id"]][field] = item

    base = json.loads((book / "baseline.json").read_bytes())
    revisions = {base["revieweeeaea9b"]}
    if commit in (
        MATRIX,
        DEVTOOL,
        RULES,
        FIXES,
        BOUNDARIES,
        WORKSPACE,
        TOUCH,
        PROMPTS,
        *FOUR_BUILD_REVIEWS,
        DEPENDENCIES,
        PATCH_UPDATE,
        SSH_ROLES,
    ):
        revisions.add(MATRIX_PRODUCT)
    moved = revised = 0
    for link in current("sources/relocations.jsonl"):
        if link.get("revision") not in revisions:
            continue
        source = excerpt(base[link["origin"]], link["source"])
        target = excerpt(link["revision"], link["current"])
        stale = target != excerpt(commit, link["current"])
        if stale:
            superseded.append((link["revision"], link["current"]))
        require(link["kind"] == ("区间移动" if source == target else "改写区间"), "Unreviewed relocation")
        moved += source == target
        revised += source != target
        for key in link["items"]:
            updates[key].setdefault("historicalRelocations" if stale else "relocations", []).append(
                {k: v for k, v in link.items() if k != "items"}
            )
    # Changed excerpts remain historical pointers. Require the exact reviewed set.
    workspace = "d559a635e28b605e3b763af40725c62bf31be69c265b2410807bdaf2627f7d23"
    profiles = "2c16ddf6b389ef9402cea6f761077dcdc9a9e2117bbbcbba3f1e80ea7c2ebb2e"
    fingerprints = {
        **dict.fromkeys(FOUR_BUILD_REVIEWS, profiles),
        DEPENDENCIES: "be3f24a07cc3c14f60d27cd4aa3cf6ea40b57c7b7bd171e561e9cb35602ef9a3",
        PATCH_UPDATE: "c71c33705f800fd3be980f443e199360832152777f0956a0de1660f22b92645f",
        SSH_ROLES: "b6d44025f1c823a15da2d2c9ad3233626760e3bad76e830a6aedf7310aaa1bb0",
        PROMPTS: "28ec3172dac934b68e6df6322ef5059e73288ab7004c4863feafa2ec9dce4aab",
        TOUCH: workspace,
        WORKSPACE: workspace,
        BOUNDARIES: "a6865eb1d3cc9a2d8a7fefec6847c8b19826deb526fce686e6d04b69c78bfef7",
        RULES: "3f039f8f539c4a9ad64cf3cd286d9b3445643f2dc6a6f89f7a9bd6a06481f55d",
        FIXES: "3c2644be1fb3d83d1b394cf219159ef7c52a8e3cd33417aa173b459d9e308b7e",
    }
    if commit in fingerprints:
        from hashlib import sha256

        fingerprint = sha256(json.dumps(sorted(superseded)).encode()).hexdigest()
        require(
            fingerprint == fingerprints[commit],
            f"Review superseded excerpts {fingerprint}",
        )
    else:
        require(not superseded, "Review source changes")
    expected = (23, 305, 185, 4) if commit in (MATRIX, DEVTOOL) else (23, 301, 184, 4)
    if commit == SSH_ROLES:
        expected = (285, 558, 185, 4)
    elif commit == PATCH_UPDATE:
        expected = (270, 540, 185, 4)
    elif commit == DEPENDENCIES:
        expected = (254, 540, 185, 4)
    elif commit in FOUR_BUILD_REVIEWS:
        expected = (254, 514, 185, 4)
    elif commit == PROMPTS:
        expected = (254, 501, 185, 4)
    elif commit in fingerprints:
        edits = {RULES: 111, FIXES: 111, BOUNDARIES: 124, WORKSPACE: 253, TOUCH: 253}
        expected = (edits[commit], 490, 185, 4)
    require(
        (len(edited), changed_refs, moved, revised) == expected,
        f"Review source coverage {len(edited)} {changed_refs} {moved} {revised}",
    )
    return dict(
        commit=commit, edited=sorted(edited), changedReferences=changed_refs, moved=moved, revised=revised
    ), dict(updates)
