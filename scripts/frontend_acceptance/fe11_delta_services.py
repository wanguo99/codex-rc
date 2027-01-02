"""Reconcile frozen FE11.10 service markers. Never assign an F or W verdict.

Use the FE11.8 review tools and their private service folders. The candidate
must remain the unmodified FE11.7 frontend and script tree. A marker outside
the requested result, e.g. a Rust capacity gap during a layout check, remains
visible alongside any narrower positive result.
"""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from fe11_delta_review import INDEX, catalog
from fe11_delta_run import COMMIT, ENGINES, build
from matrix import require

STANDARD = ("plan", "report", "report-timeout", "interaction-topics")
SUPPLEMENT = ("task_views-start", "task_views-steer", "pending-stack", "pending-expand")
RETENTION = ("selection", "retention")
GROUPS = {"standard": STANDARD, "supplement": SUPPLEMENT, "retention": RETENTION}
LEGACY = "interaction_focus_pair-case-move"
SCOPE = "FE3.account.scope"
NATIVE = "FE11.pending.native"
APPROVAL = "FE11.pending.approval"
SUMMARY = "FE11.pending.summary"
WIDTHS = ("default", "narrow")
DEVICE = {"default": ("mouse", 1360, 840), "narrow": ("touch", 390, 844)}
# Device A is desktop in both variants. Only device B changes viewport.
DUAL = {
    "default": ["W08-130.dual", "W08-131.dual"],
    "narrow": ["W08-132.dual", "W08-133.dual"],
}


def expected_extra(case, width):
    narrow = width == "narrow"
    if case == "selection":
        return ["W08-131.desktop", *DUAL[width], SCOPE, "W08-130.reloaded", SCOPE]
    if case == "pending-expand":
        return [APPROVAL, SUMMARY, "W18-566", SCOPE, NATIVE]
    if case == "pending-stack":
        labels = ["FE7-stack-devices"]
        for n in (427, 428, 429, 444, 445, 446):
            labels.extend([f"W18-{n}", APPROVAL, SUMMARY])
            if n == 427:
                labels.append("W18-565")
        first = [
            572 if narrow else 571,
            546,
            547,
            548,
            550,
            275,
            290,
            576,
            577,
            555,
            549,
            274,
            288,
            574,
            575,
            556,
            557,
            558,
            559,
            560,
        ]
        second = [430, 563, 561, 562, 431, 432, 443, 447, 448, 449, 460, 461, 462, 463, 464, 465, 466, 477]
        return [
            *labels,
            *[f"W18-{n}" for n in first],
            "FE7-stack-draft",
            *[f"W18-{n}" for n in second],
            "FE7-stack-final",
            SCOPE,
            SCOPE,
            NATIVE,
        ]
    require(case == "interaction-topics", "Unknown additional service case")
    labels = ["FE7-async-devices", "FE7-async-display", "W18-564"]
    for offset in (433, 450, 467):
        labels.extend(f"W18-{offset + n}" for n in (0, 1, 2, 6 if narrow else 3, 4, 5, 7, 8, 9))
    return [*labels, "FE7-async-final", SCOPE, SCOPE]


def extra_checks(case, width, finding, row):
    require(width in WIDTHS and finding["status"] == row["status"] == "observed", "Unverified observation")
    expected = expected_extra(case, width)
    calls = row["checks"]
    require([c["id"] for c in calls] == expected, "Missing or changed service actions")
    require(not finding["negative"], "An extra action reported a negative result")
    for column in ("checks", "serviceChecks"):
        require(
            [[c["id"], c["check"]] for c in calls if c["column"] == column] == finding.get(column, []),
            "Wrong result column",
        )
    for i, c in enumerate(calls):
        ident = c["id"]
        if ident == NATIVE:
            require(
                c["column"] == "serviceChecks"
                and c["check"] == "scripts/frontend_acceptance/fe11_pending_pair.py:61",
                "Wrong native check",
            )
            continue
        source = {
            "selection": "fe11_selection_pair",
            "pending-stack": "interaction_stack_pair",
            "pending-expand": "interaction_focus_pair",
            "interaction-topics": "interaction_async_pair",
        }[case]
        if ident == SCOPE:
            source = "registry_fixture"
        if ident in (APPROVAL, SUMMARY):
            source = "fe11_pending_pair"
        require(
            c["column"] == "checks"
            and c["check"].rsplit(":", 1)[0] == "scripts/frontend_acceptance/" + source + ".mjs",
            "Wrong action source",
        )
        desktop = ident in ("W08-131.desktop", "W08-130.reloaded") or (
            ident == SCOPE and SCOPE in expected[:i]
        )
        device, w, h = DEVICE["default" if desktop else width]
        require(c["input"] == device and c["viewport"] == dict(width=w, height=h), "Wrong device or viewport")


def requested(markers, width):
    other = "narrow" if width == "default" else "default"
    return [n for n in markers if n not in DUAL[other]]


def counterpart(label):
    """A Rust gap for a different assertion cannot explain a missing marker."""
    if label in {
        "W19-349.report",
        "W19-778.repeat",
        "W19-350.cancel",
        "W19-357.invalid",
        "W19-350.replacement",
    }:
        return "FE11.rust.report.gap"
    name = label.removeprefix("FE11.plan.")
    if label.startswith("FE11.plan.") and name in {
        "reportId",
        "oneMore",
        "fiveHundred",
        "long",
        "emptyKeepsConfirmed",
    }:
        return "FE11.rust." + ("empty" if name == "emptyKeepsConfirmed" else name) + ".gap"
    return None


def result(labels, record):
    if record["status"] in ("pending", "failed", "not-supplied"):
        return dict(status=record["status"])
    require(record["status"] == "observed", "Unknown service status")
    present = record["markers"]
    sites = {k: present[k] for k in labels if k in present}
    missing = [k for k in labels if k not in present]
    require(
        all(counterpart(k) and counterpart(k) in record["gaps"] for k in missing),
        "A positive check vanished without its corresponding gap",
    )
    return dict(status="gap" if missing else "observed", missing=missing, sites=sites)


def requirements(rules):
    result = {}
    for rule in rules:
        case, markers = rule.split("=")
        labels = markers.split(",")
        require(
            case not in result and labels and len(set(labels)) == len(labels) and all(labels),
            "Bad service label",
        )
        require(case == LEGACY or any(case in names for names in GROUPS.values()), "Unknown service case")
        require(not any(x.endswith((".gap", ".different")) for x in labels), "Negative expectation")
        result[case] = labels
    return result


def reconcile(item, records):
    checks = {}
    for case, labels in requirements(item["serviceChecks"]).items():
        if case == LEGACY:
            checks[case] = dict(status="historical-replay-required", markers=labels)
            continue
        for width in WIDTHS:
            active = requested(labels, width)
            if not active:
                continue
            for engine in ENGINES:
                key = case + "-" + width + "-" + engine
                checks[key] = result(active, records.get(key, dict(status="not-supplied")))
    return dict(id=item["id"], requirements=item["serviceChecks"], observations=checks)


def load(group, roots, lab, binary, partial):
    from fe11_plan_evidence import sources, validate
    from fe11_service_review import complete_lines, review
    from pair_evidence import resources

    assets = resources(lab / "frontend/dist")
    batches = {}
    traces = {}
    identity = {}
    versions = {}
    for batch, folder in roots.items():
        path = folder.resolve(strict=True)
        sources(path, batch)
        keys, findings = review(
            group, path, binary, partial, supplement=batch == "supplement", retention=batch == "retention"
        )
        require(
            all(keys[k] == value for k, value in assets.items()),
            "Service assets differ from the locked frontend",
        )
        meta = {k: v for k, v in keys.items() if k not in {"selected", "supplement", "retention"}}
        if not identity:
            identity = meta
        require(meta == identity, "Different source or Rust executable")
        batches[batch] = dict(
            selected=keys["selected"], snapshot=sha256((path / "snapshot.json").read_bytes()).hexdigest()
        )
        original = {
            (r["name"], r["engine"]): (n, r)
            for n, r in enumerate(complete_lines(path / "results.jsonl", partial), 1)
        }
        for (name, engine), finding in findings.items():
            case, width = name.rsplit("-", 1)
            if case not in GROUPS[batch]:
                continue
            key = name + "-" + engine
            if finding["status"] == "pending":
                traces[key] = dict(status="pending")
                continue
            number, row = original[name, engine]
            location = dict(batch=batch, resultLine=number)
            if finding["status"] == "failed":
                require(not row.get("checks") and not row.get("serviceChecks"), "Failed service with checks")
                traces[key] = dict(**location, **finding)
                continue
            if case in ("pending-stack", "pending-expand", "selection", "interaction-topics"):
                extra_checks(case, width, finding, row)
            else:
                validate(case, group, width, finding, row)
            require(
                versions.setdefault(engine, finding["version"]) == finding["version"],
                "Mixed browser versions",
            )
            markers = {}
            for c in row["checks"]:
                if c["id"] not in finding["negative"]:
                    markers.setdefault(c["id"], []).append(c["check"])
            raw = path / (key + ".jsonl")
            traces[key] = dict(
                **location,
                status="observed",
                markers=markers,
                gaps=finding["negative"],
                raw=sha256(raw.read_bytes()).hexdigest(),
            )
        size = sum(key.startswith(tuple(s + "-" for s in GROUPS[batch])) for key in traces)
        require(size == len(GROUPS[batch]) * len(WIDTHS) * len(ENGINES), "Unexpected scenario count")
    return identity, batches, versions, traces


def bind(item, records, files):
    checked = reconcile(item, records)
    sites = set()
    for anchor in item["checks"]["service"]:
        alias, line = anchor.split(":")
        if alias != "move":
            sites.add(files[alias]["path"] + ":" + line)
    for entry in checked["observations"].values():
        for locations in entry.get("sites", {}).values():
            require(
                locations and all(s in sites for s in locations), "Unindexed service marker for " + item["id"]
            )
    return checked


def audit_tools(services):
    import fe11_plan_evidence
    import fe11_service_review
    import fe11_services
    import fe11_replay_review
    import pair_evidence

    current = {}
    for module in (fe11_plan_evidence, fe11_service_review, fe11_services, fe11_replay_review, pair_evidence):
        source = Path(module.__file__)
        require(
            source.read_bytes() == (services / "scripts/frontend_acceptance" / source.name).read_bytes(),
            "Different service reviewer " + source.name,
        )
        current[source.name] = sha256(source.read_bytes()).hexdigest()
    return current


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("group", choices=("B", "D"))
    cli.add_argument("--candidate", type=Path, required=True)
    cli.add_argument("--rust-binary", type=Path)
    cli.add_argument(
        "--partial", action="store_true", help="For progress only. Not accepted as a complete run"
    )
    for key in GROUPS:
        cli.add_argument("--" + key, type=Path)
    args = cli.parse_args()
    roots = {key: value for key in GROUPS if (value := getattr(args, key))}
    require(roots and (args.partial or len(roots) == len(GROUPS)), "Provide all three batches or --partial")
    parents = {p.resolve(strict=True).parent.parent for p in roots.values()}
    require(len(parents) == 1, "Use one service source tree")
    services = parents.pop()
    candidate = args.candidate.resolve(strict=True)
    build(candidate)
    files, _, items, _, _ = catalog(candidate, services)
    identity, batches, versions, traces = load(args.group, roots, candidate, args.rust_binary, args.partial)
    rows = [bind(item, traces, files) for item in items if item["serviceChecks"]]
    require(len(rows) == 47, "Review service-bearing rows")
    totals = Counter(x["status"] for r in rows for x in r["observations"].values())
    report = dict(
        commit=COMMIT,
        index=INDEX,
        partial=args.partial,
        snapshot=identity,
        reviewers=audit_tools(services),
        batches=batches,
        versions=versions,
        counts=dict(totals),
        traces=traces,
        rows=rows,
    )
    print(json.dumps(report, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
