"""Carry verified frontend notices across a bounded portable asset history.

The caller authenticates the old reports, checks the full export and index
marker, and rebuilds the old active frontend under the new 'previous' label.
"""

from copy import deepcopy

from rust_candidate_assets import NPM_PATH, Notices
from rust_linux_candidate import COMMIT, SHA256, check_notices, require
from rust_retained_history import LIMIT, HistoryPlan


def _generation(names):
    require(isinstance(names, (list, tuple, frozenset)), "Invalid generation type")
    group = frozenset(names)
    require(
        group and len(group) == len(names) and all(isinstance(n, str) and n for n in group),
        "Invalid generation",
    )
    return group


def _origins(inventory, manifest, active):
    commit, parent = inventory["commit"], inventory["previousCommit"]
    require(COMMIT.fullmatch(commit) and commit != parent, "Invalid previous identity")
    expected = {"current"}
    if parent is not None:
        require(COMMIT.fullmatch(parent), "Invalid parent commit")
        expected.add("previous")
    groups = []
    if manifest is not None:
        require(
            parent and manifest["commit"] == commit and manifest["previousCommit"] == parent,
            "Mismatched history manifest",
        )
        groups = manifest["assetHistory"]
    require(isinstance(groups, list) and len(groups) <= LIMIT, "Invalid history length")
    if "historySources" in inventory:
        rows = inventory["historySources"]
    else:
        # Legacy two-source reports cannot identify an earlier generation.
        require(len(groups) <= 1, "Missing history sources")
        if groups:
            require(
                {"assets/" + n for n in groups[0]} == inventory["previousAssets"].keys(),
                "Unproven legacy generation",
            )
        rows = [{"tag": "previous", "commit": parent}] if groups else []
    require(isinstance(rows, list) and len(rows) == len(groups), "Incomplete history sources")
    origins = {active: ("current", commit)}
    seen = {commit}
    number = 0
    for index, (group, row) in enumerate(zip(groups, rows, strict=True)):
        key = _generation(group)
        require(key not in origins and row.keys() == {"tag", "commit"}, "Ambiguous history source")
        tag, revision = row["tag"], row["commit"]
        require(COMMIT.fullmatch(revision) and revision not in seen, "Invalid history commit")
        if tag == "previous":
            require(index == 0 and revision == parent, "Wrong immediate predecessor")
        else:
            number += 1
            require(tag == f"history{number}" and revision != parent, "Unexpected history label")
        origins[key] = (tag, revision)
        expected.add(tag)
        seen.add(revision)
    require(inventory["frontend"].keys() == expected, "Missing or extra frontend source")
    return origins


def _web(web, tag, new_tag):
    """Change only the package label prefix. Keep paths and ownership maps intact."""
    require(SHA256.fullmatch(web["lockSha256"]) and web["packages"], "Missing frontend lock or packages")
    labels = {}
    for label, package in web["packages"].items():
        prefix, _, suffix = label.partition("/")
        path, _, version = suffix.rpartition("@")
        require(
            prefix == tag
            and NPM_PATH.fullmatch(path)
            and not {"..", "."}.intersection(path.split("/"))
            and version
            and version == package["version"]
            and package["license"].strip(),
            "Invalid frontend component or license",
        )
        labels[label] = new_tag + "/" + suffix
    copy = deepcopy(web)
    copy["packages"] = {labels[k]: v for k, v in copy["packages"].items()}
    return copy, labels


def _check_active(inventory, review, sources, notices):
    check_notices(inventory, review)
    require(review["requiresManualReview"] is True, "Missing notice review flag")
    refs = review["components"].values()
    require(
        {key for files in refs for key in files} == review["textsBySha256"].keys()
        and all(name.strip() for files in refs for name in files.values())
        and all(path.strip() for path in review["standardLicenseSources"].values()),
        "Missing notice mapping or unreferenced text",
    )
    for key in ("commit", "previousCommit", "packageSha256"):
        require(key not in review or review[key] == inventory[key], "Mismatched notice report")
    require(sources.keys() == {"current", "previous"}, "Expected only the two rebuilt frontends")
    rebuilt = sources["previous"]
    old, labels = _web(inventory["frontend"]["current"], "current", "previous")
    # The authenticated old export may have a stamped index and additional
    # compressed representations. Neither changes the rebuilt component map.
    for field in ("version", "lockSha256", "packages", "modules", "fonts"):
        require(old.get(field) == rebuilt.get(field), "Previous frontend differs from rebuild")
    notices.report()
    expected = {key for web in sources.values() for key in web["packages"]}
    require(
        {key for key in notices.components if "/node_modules/" in key} == expected,
        "Missing or extra rebuilt notices",
    )
    for label, target in labels.items():
        refs = review["components"][label]
        require(
            refs == notices.components[target]
            and review["standardLicenseSources"].get(label) == notices.substitutions.get(target)
            and all(review["textsBySha256"][key] == notices.texts[key] for key in refs),
            "Previous license differs from rebuild",
        )


def inherit(
    previous_inventory, previous_review, previous_manifest, plan: HistoryPlan, sources, notices: Notices
) -> list:
    """Return one origin per planned generation. Publish additions only after all checks."""
    extra, pending, result = {}, Notices(), []
    try:
        _check_active(previous_inventory, previous_review, sources, notices)
        active = _generation(plan.previous_active)
        origins = _origins(previous_inventory, previous_manifest, active)
        require(len(plan.history) <= LIMIT, "Too many planned generations")
        for group in plan.history:
            key = _generation(group)
            require(key in origins, "Unknown or repeated history generation")
            tag, commit = origins.pop(key)
            if key == active:
                result.append({"tag": "previous", "commit": commit})
                continue
            target = f"history{len(extra) + 1}"
            extra[target], labels = _web(previous_inventory["frontend"][tag], tag, target)
            for label, new_label in labels.items():
                refs = previous_review["components"][label]
                pending.add(
                    new_label,
                    {name: previous_review["textsBySha256"][h].encode() for h, name in refs.items()},
                )
                require(pending.components[new_label] == refs, "Ambiguous notice mapping")
                if label in previous_review["standardLicenseSources"]:
                    pending.substitutions[new_label] = previous_review["standardLicenseSources"][label]
            result.append({"tag": target, "commit": commit})
        require(
            not pending.components.keys() & (notices.components.keys() | notices.substitutions.keys())
            and all(
                notices.texts[h] == pending.texts[h] for h in pending.texts.keys() & notices.texts.keys()
            ),
            "Conflicting notice data",
        )
    except (KeyError, AttributeError, TypeError) as exc:
        raise ValueError("Incomplete frontend license evidence") from exc
    sources.update(extra)
    notices.components.update(pending.components)
    notices.texts.update(pending.texts)
    notices.substitutions.update(pending.substitutions)
    return result
