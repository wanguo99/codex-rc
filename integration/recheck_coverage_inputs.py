"""Recompute labelled observations from the public 017 records, never from other batches."""

from collections import Counter
import json

import baseline_scope
from batch import ROOT, FE, git, read_pins, require
from browser_matrix import ORDER, setup
import candidate_migration_data as migration
from candidate_protocols import full_suite
from coverage_index import cell, exact
import models_lab
import observations as obs
from protocol_review_inputs import verify_channels
import protocols
from service_results import category
from scripts.build.common import digest
from verify_matrix import checked, expect

EVIDENCE = "b6a828c0f3ac42f14eab8d502ee6061de3c09203"
COMPARISON = ROOT / "docs/comparison/017"
ACCEPTANCE = ROOT / "docs/acceptance/017"
PINS = ROOT / "integration/batches/017.json"


def frozen():
    require(
        not git(ROOT, "diff", "--name-only", EVIDENCE, "--", COMPARISON, ACCEPTANCE, PINS),
        "Historical evidence differs from b6a828c0",
    )
    pins = read_pins(PINS)
    matrix, _ = setup(ACCEPTANCE, pins)
    return pins, matrix


def history():
    """Count unique active IDs in each historical index independently."""
    result = {}
    for number, groups in (("001", ORDER), ("007", ORDER), ("010", "CD"), ("017", ORDER)):
        pins = read_pins(PINS.with_name(number + ".json"))
        matrix = checked(ACCEPTANCE.parent / number / "matrix.json")
        result[number] = {}
        for group in groups:
            directory = COMPARISON.parent / number / "runtime" / group
            meta = expect(
                checked(directory / "results.json"),
                group=group,
                pins=pins,
                partial=False,
                batch=matrix["batch"],
                run=matrix["groups"][group]["run"],
            )
            rows = baseline_scope.read_rows(directory / "interactions.tsv")
            counts = Counter(r["浏览器依据"] for r in rows)
            require(
                len({r["W"] for r in rows}) == len(rows)
                and digest(directory / "interactions.tsv") == meta["tables"]["interactions.tsv"]
                and counts == meta["counts"]["status"],
                f"Changed runtime index {number}/{group}",
            )
            result[number][group] = counts["部分验证"]
    return result


class BrowserInputs:
    def __init__(self, matrix, known):
        self.matrix = matrix
        self.index = {g: obs.catalogue() for g in ORDER}
        self.profiles = {g: [] for g in ORDER}
        self.hashes = {}
        for name in sorted(obs.SUITES, key=lambda k: k + ".jsonl"):
            for line, row in enumerate(full_suite(self, name), 1):
                group = row["group"]
                profiles = self.profiles[group]
                profiles.append(
                    [
                        name + ".jsonl",
                        str(line),
                        row["case"],
                        row["engine"],
                        row["view"],
                        "通过" if row["passed"] else "未通过",
                    ]
                )
                obs.check_labels(row, known, self.index[group], len(profiles) + 1)

    def lines(self, name):
        path = ACCEPTANCE / (name + ".jsonl")
        self.hashes[path.name] = digest(path)
        return [json.loads(s) for s in path.read_bytes().splitlines()]


def compare_table(path, rows):
    expected = [[cell(v) for v in row] for row in rows]
    actual = [list(r.values()) for r in baseline_scope.read_rows(path)]
    require(expected == actual, f"Evidence links or counts have changed in {path.name}")


def reconstruct(pins, matrix, features, interactions):
    known = {r["W"] for r in interactions}
    browser = BrowserInputs(matrix, known | {r["F"] for r in features})
    result = {}
    for g in ORDER:
        path = COMPARISON / "runtime" / g
        meta = checked(path / "results.json")
        expect(meta["joint"], scope=obs.JOINT_SCOPE, primary=browser.hashes)
        compare_table(path / "scenarios.tsv", browser.profiles[g])
        archive = ACCEPTANCE / ("archive-" + g)
        records = obs.archive(archive, g, matrix, pins, False, known)
        exact(obs.archived_jobs(pins[FE])["python" if g in "AB" else "rust"], records, "FE10 identities")
        expect(meta, archive=digest(archive / "summary.json"), jobs=digest(archive / "jobs.jsonl"))
        w, f = obs.business_tables(features, interactions, [], browser.index[g], obs.archived_labels(records))
        compare_table(path / "interactions.tsv", [r[:-1] for r in w])
        compare_table(path / "features.tsv", [r[:5] + r[-1:] for r in f])
        result[g] = {row[0]: row for row in (*w, *f)}
    return result


def service(pins, matrix, routes):
    """Keep paired samples on their own side. No mixed samples count as successful."""
    stats = {}
    for pair, ref in (("C", "A"), ("D", "B")):
        data, channels = protocols.group_input(ACCEPTANCE, matrix, pins, pair)
        expect(data, inventory=pins["main"], excluded=["soak"])
        exact(routes, data["http"], "HTTP samples")
        verify_channels(channels, data, digest(ACCEPTANCE / f"service-{pair}.json"), matrix, pins)
        for g, side in ((pair, "rust"), (ref, "python")):
            calls = Counter()
            for code, sides in data["http"].items():
                row = sides[side]
                protocols.samples(row)
                for kind, statuses in row.items():
                    for status, names in statuses.items():
                        require(
                            category(int(status)) == kind
                            and names
                            and names == sorted(set(names))
                            and all(data["attempts"][n][-1]["exit"] == 0 for n in names),
                            f"Untraceable {code} sample {status}",
                        )
                    calls[kind] += 1
            events = (json.loads(r) for r in (ACCEPTANCE / "lifecycle.jsonl").read_bytes().splitlines())
            protocols.event_checks(events, g, matrix["groups"][g]["run"], matrix["batch"])
            stats[g] = dict(
                http=calls,
                channelSuites=len(channels["original"]),
                pairedCases=sum(len(r["cases"]) for r in channels["original"].values()),
            )
    return stats


def gaps(pins, matrix):
    """Use the historical validators first. Matching an old difference does not satisfy a new rule."""
    directory = ACCEPTANCE / "migration"
    stamp = dict(number="017", pins=pins, matrix=digest(ACCEPTANCE / "matrix.json"))
    facts = {}
    for task, name in migration.OUTPUT.items():
        receipt = checked(directory / name.split("/")[-1])
        facts[task] = migration.inspect(stamp, matrix, task, receipt)
    facts["offline"] = migration.review.versions(facts["offline"] + facts.pop("extra"))
    expect(checked(directory / "summary.json"), batch=matrix["batch"], **stamp, **facts)
    models = expect(checked(ACCEPTANCE / "models.json"), batch=matrix["batch"])
    result = {}
    for g in ORDER:
        proof = matrix["groups"][g]
        group = expect(models["groups"][g], run=proof["run"], binary=proof["binarySha256"])
        rows = {}
        for case, variant in zip(group["cases"], models_lab.VARIANTS, strict=True):
            item = case.copy()
            passed = item.pop("passed")
            item.pop("digest")
            require(models_lab.validate(item, g, variant) is passed, "Invalid model evidence")
            rows[variant] = item["models"]
        result[g] = dict(
            damagedH054=facts["integrity"][g]["damaged"],
            emptyModelIds={k: r["empty"] for k, r in rows["empty"].items()},
        )
    return result


def simulation(matrix, active, group):
    """UI-only attempts bind to a bundle. They do not supply server evidence for any group."""
    path = COMPARISON / "ui" / group
    meta = expect(checked(path / "summary.json"), partial=False, through="units")
    proof = matrix["groups"][group]
    expect(
        meta["binding"], group=group, batch=matrix["batch"], run=proof["run"], sha256=proof["frontendSha256"]
    )
    expect(meta, sha256={name: digest(path / name) for name in ("attempts.jsonl", "interactions.tsv")})
    attempts = {
        str(i): json.loads(row)
        for i, row in enumerate((path / "attempts.jsonl").read_bytes().splitlines(), 1)
    }
    require(all(r["number"] == int(i) for i, r in attempts.items()), "Reordered UI history")
    ui = baseline_scope.select_ui(baseline_scope.read_rows(path / "interactions.tsv"), attempts, active)
    alphabet = {"chromium": "C", "firefox": "F", "webkit": "W", "node": "N"}
    return {
        w: "".join(k for env, k in alphabet.items() if row[env]["观察"] == "直接") for w, row in ui.items()
    }
