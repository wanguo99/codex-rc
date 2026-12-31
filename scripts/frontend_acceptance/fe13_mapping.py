"""Rebuild FE13.4 from immutable history. No static mapping grants a run verdict.

From the repository root, use --jsonl for the frozen 8,600-row index, --check
to verify it, or --id W03-174 (also accepts F and operation IDs) for detail.
--results FILE validates and joins later runs without modifying any ledger.
--evidence-dir DIR joins one audited A/B observation index to --candidate.
--with-attempts verifies both companion files and locates their diagnostic rows.
"""

import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import sys

from fe11_baseline import index, require, tree
from fe11_snapshot import CURRENT, encoded
from fe13_mapping_history import History, numbered
from fe13_mapping_inventory import records, review
from fe13_inventory import inventory_commit
from fe13_mapping_repairs import repair_scopes
from fe13_mapping_review import BOOTSTRAP, GAPS, SCOPE
from fe13_mapping_sources import HISTORY, PRODUCT, Locations, check_checkout, contents, excerpt, unit_sites
from matrix import BOOK, PROGRESS, ROOT

RUST = "925c568ce54df50bdf6b407a993cb876096635ff"
RUST_SNAPSHOTS = {
    "6b5b15e3eadf78f50d22db33193b9fa8803dc87f": (113, 16, 113),
    "881b641535ea74a2ae56984523a57f6215a8bd6a": (99, 14, 90),
    RUST: (61, 5, 18),
    "dc3b2d55a05ae1e7d5e245beead5f465daf20618": (5, 0, 0),
}
EXPORT = PROGRESS.with_name("frontend-fe13-features.jsonl")
STAGES = {
    5: {19},
    6: {8, *range(10, 18)},
    7: {18, 21},
    8: {9, 22},
    9: {2, 3, 4, 5, 6, 20, 23},
    10: {1, 24},
    11: {7},
}
EXCEPTIONS = {"W09-113": 11, "W24-098": 8, **{f"W22-{n}": 10 for n in range(129, 135)}}


def stage(key):
    stages = [s for s, groups in STAGES.items() if int(key[1:3]) in groups]
    require(len(stages) == 1, f"Ambiguous phase for {key}")
    return f"FE13.{EXCEPTIONS.get(key, stages[0])}"


def relations(features, interactions, mapping, old, independent):
    """Compare both directions including every successor. Set coverage alone is insufficient."""
    require(len(features) == 1442 and features.keys() == old.keys(), "Wrong F set")
    require(len(interactions) == 7158 and interactions.keys() == mapping.keys(), "Wrong W set")
    active = {k for k, v in interactions.items() if v.get("life", "生效") == "生效"}
    require(len(active) == 7152, "Wrong active W set")
    linked, retired, previous = defaultdict(list), defaultdict(dict), defaultdict(list)
    for key, entry in mapping.items():
        owners = entry["features"]
        require(owners and len(owners) == len(set(owners)) and set(owners) <= features.keys(), key)
        if key in active:
            require("successors" not in interactions[key], f"Active successor chain {key}")
            for owner in owners:
                linked[owner].append(key)
        else:
            row = interactions[key]
            targets = row["successors"]
            require(
                row["life"] == "已替换"
                and targets
                and set(targets) <= active
                and len(targets) == len(set(targets)),
                f"Broken successors {key}",
            )
            for owner in owners:
                retired[owner][key] = targets
            for target in targets:
                previous[target].append(key)
    require(
        features.keys() - linked.keys() == independent.keys() and len(independent) == 500,
        "Missing or extra independent F",
    )
    for key, row in old.items():
        require(
            sorted(row["activeW"]) == sorted(linked.get(key, [])) and row["retiredW"] == retired.get(key, {}),
            f"FE12 relationship differs {key}",
        )
    return active, previous


def operations(features, interactions):
    contracts = index(records("contracts/web.jsonl"))
    calls = index(records("mappings/operations.jsonl"))
    require(contracts.keys() == calls.keys() and len(calls) == 140, "Different operation sets")
    details = {k: dict(v, transport=contracts[k]["transport"]) for k, v in calls.items()}
    for filename in ("api-v2.json", "events-v2.json"):
        require(
            (ROOT / "docs" / filename).read_text().splitlines()
            == contents(inventory_commit(BOOK), "docs/" + filename),
            f"Contract changed {filename}",
        )
    api = json.loads((ROOT / "docs/api-v2.json").read_bytes())
    routes = {f"{method.upper()} {path}" for path, fields in api["paths"].items() for method in fields}
    http = [a for k, v in details.items() if k.startswith("H") for a in v["transport"]]
    require(len(http) == 114 and set(http) == routes, "HTTP operation mismatch")
    events = json.loads((ROOT / "docs/events-v2.json").read_bytes())
    messages = list(records("contracts/websocket.jsonl"))
    for prefix, channel, path in (
        ("E", "events", events["x-path"]),
        ("T", "terminal", events["x-ssh-terminal"]["path"]),
    ):
        group = [r for k, r in details.items() if k.startswith(prefix)]
        require(
            all(r["transport"] == [f"WEBSOCKET {path}"] for r in group)
            and {m for r in group for m in r["messages"]}
            == {m["消息或控制"] for m in messages if m["通道"] == channel},
            f"Wrong {channel} messages",
        )
    for field, count in (("transport", "calls"), ("requires", "requires"), ("examples", "examples")):
        used = Counter(op for v in interactions.values() for op in v[field])
        require(
            used.keys() <= calls.keys() and all(used[k] == r[count] for k, r in calls.items()),
            f"Wrong {field} mapping",
        )
    by_feature = defaultdict(lambda: defaultdict(list))
    for op, entry in calls.items():
        for role in ("owners", "alsoDeclaredBy"):
            for key in entry[role]:
                require(key in features, f"Unknown {role} of {op}")
                by_feature[key][role].append(op)
    for name, title, field in (("protocol", "原生名称", "rpc"), ("migrations", "迁移版本", "migrations")):
        for entry in records(f"contracts/{name}.jsonl"):
            for key in filter(None, entry["功能编号"].split(",")):
                require(key in features, f"Unknown {field} owner {key}")
                by_feature[key][field].append(entry[title])
    return details, by_feature


def independent_review(feature, links, entry):
    key = feature["id"]
    for field in ("contracts", "rpc", "migrations"):
        found = (
            links.get("owners", []) + links.get("alsoDeclaredBy", [])
            if field == "contracts"
            else links.get(field, [])
        )
        require(set(found) == set(entry[field]), f"Review independent {field} {key}")
    owners = []
    if any(ref.startswith(("backend/", "rust/")) for ref in feature["backend"]):
        owners.append("后端")
    if any(not ref.startswith(("backend/", "rust/")) for ref in feature["backend"]) or (
        key.startswith("F24-") and int(key[4:]) >= 30
    ):
        owners.append("构建与运维")
    if feature["frontend"]:
        owners.append("前端")
    require(owners, f"No owner {key}")
    result = {"owners": owners, "role": entry["role"], "accept": feature["accept"]}
    if not feature["checks"]:
        result["missingCheck"] = True
    if key == "F24-110":
        result["boundary"] = "按 FE13 决定不执行长稳。"
    return result


def dependency(record):
    state = (record["updates"] or [record["implementation"]])[-1]
    row = dict(line=record["line"], status=state["status"])
    key = record["id"]
    queued = record["queue"] is not None or key in {"F21-140", "F21-141"}
    if queued:
        row["queued"] = True
        if state["status"] != "已实现":
            row.update(owner="Rust 后端", priority=record["priority"], difference=state["difference"])
    if key in SCOPE:
        row.update(review=SCOPE[key], previous=record["implementation"]["difference"])
    return row


def follow_up(key, item, history):
    if key in GAPS:
        return dict(owner="Rust 后端", priority="P1", input=GAPS[key], proof=history["proof"])
    if key == "W03-174":
        return dict(owner=BOOTSTRAP["owner"], priority="P0", input=BOOTSTRAP["input"], review="F02-016")
    if key in {"W19-491", "W19-495", "W19-499", "W19-503", "W19-700"}:
        return dict(owner="主线定义与前端", priority="P2", input=item["trigger"], review=history["remaining"])
    return None


class Mapping:
    def __init__(self, rust=RUST):
        self.inventory, self.updated = review(BOOK)
        require(
            {p: b for p, b in tree(PRODUCT).items() if p.startswith("frontend/")}
            == {p: b for p, b in tree(HISTORY).items() if p.startswith("frontend/")},
            "Review FE12 product tree",
        )
        self.features = index(records("features/F*.jsonl"))
        self.interactions = index(records("interactions/W*.jsonl"))
        self.mapping = index(records("mappings/interaction-feature.jsonl"))
        self.independent = index(records("mappings/independent.jsonl"))
        self.review = index(records("mappings/review.jsonl"))
        self.backend = numbered(map(json.loads, contents(rust, "docs/progress/backend.jsonl")))
        require(self.backend.keys() == self.features.keys(), "Different Rust and main F sets")
        require(
            {k for k, r in self.backend.items() if r["implementation"]["status"] == "不适用"} == SCOPE.keys(),
            "Review historical exclusions",
        )
        for ref in BOOTSTRAP["rust"] + BOOTSTRAP["checks"]:
            excerpt(RUST, ref)
        for ref in BOOTSTRAP["origin"]:
            excerpt(CURRENT, ref)
        require(any("W03-174" in line for line in excerpt(HISTORY, BOOTSTRAP["mock"])), "Missing mock")
        self.history = History()
        self.active, self.previous = relations(
            self.features, self.interactions, self.mapping, self.history.features, self.independent
        )
        require(self.history.ledger.keys() == self.interactions.keys(), "Missing historic W")
        require(
            self.history.independent.keys() == {k for k in self.independent if self.features[k]["frontend"]},
            "Missing independent frontend review",
        )
        self.repairs = repair_scopes(self.active | self.features.keys())
        self.operations, self.links = operations(self.features, self.interactions)
        self.web = index(
            dict(row, line=n) for n, row in enumerate(records("evidence/runtime/web.jsonl"), 1) if "id" in row
        )
        self.web_commit = json.loads((BOOK / "baseline.json").read_bytes())["runtimeSnapshot"]
        self.acceptance = {}
        for kind, source in (("feature", self.features), ("interaction", self.interactions)):
            evidence = numbered(records(f"acceptance/{kind}.jsonl"))
            require(evidence.keys() == source.keys(), f"Missing {kind} verdicts")
            self.acceptance.update(evidence)
        units = index(records("evidence/runtime/python.jsonl"))
        used = {u for k in self.features for u in self.acceptance[k].get("unit", [])}
        self.units = unit_sites({k: units[k] for k in sorted(used)})
        changes = defaultdict(list)
        for item in records("changes/verification.jsonl"):
            for key in item["items"]:
                changes[key].append(item["commit"])
        self.sources = Locations(changes)
        require(self.sources.reviewed.keys() <= self.active, "Reviewed an inactive W")
        todo = contents(HISTORY, "docs/progress/frontend-fe12-remaining.tsv")
        self.cases = numbered(csv.DictReader(todo, delimiter="\t"), 2)
        require(self.cases.keys() <= self.active and len(self.cases) == 14, "Unexpected pending cases")

    def feature(self, key, item):
        mapping = self.history.features[key]
        definition = self.acceptance[key]
        history = dict(scope=definition["scope"], status=definition["verdict"], acceptance=definition["line"])
        if key in self.history.independent:
            audit = self.history.independent[key]
            history["independent"] = {k: audit[k] for k in ("line", "web", "unit", "remaining")}
        row = dict(
            id=key,
            name=item["name"],
            definition=f"features/{key[:3]}.jsonl:{int(key[4:])}",
            activeW=mapping["activeW"],
            history=history,
            fe12=mapping["line"],
            rustLedger=dependency(self.backend[key]),
        )
        if definition.get("unit"):
            row["originChecks"] = {u: self.units[u] for u in definition["unit"]}
        if mapping["retiredW"]:
            row["retiredW"] = mapping["retiredW"]
        if item["frontend"]:
            reviewed = [
                r
                for r in mapping["reviewed"]
                if r.startswith("frontend/") and (not r.startswith("frontend/tests/") or key == "F24-107")
            ]
            row.update(self.sources.web(item, reviewed))
        if item["backend"]:
            row["originService"] = self.sources.server(item, mapping["reviewed"])
        if self.links[key]:
            row["operations"] = dict(self.links[key])
        if key in self.independent:
            row["independent"] = independent_review(item, self.links[key], self.independent[key])
        if key == "F02-016":
            row["scopeConflict"] = dict(BOOTSTRAP, commit=RUST)
        return row

    def interaction(self, key, item):
        features = self.mapping[key]["features"]
        row = dict(
            id=key,
            name=item["name"],
            definition=f"interactions/{key[:3]}.jsonl:{int(key[4:])}",
            features=features,
        )
        evidence = self.acceptance[key]
        if key not in self.active:
            life, links, _ = self.history.ledger[key]
            require(
                life == "已替换" and links == features and evidence["follow"] == item["successors"],
                f"Changed retired W {key}",
            )
            return dict(row, successors=item["successors"])
        row["stage"] = stage(key)
        if key in self.previous:
            row["predecessors"] = self.previous[key]
        row.update(self.sources.web(item, []))
        for name in ("transport", "requires", "examples"):
            if item[name]:
                row[name] = item[name]
        row["history"] = self.history.interaction(key, features)
        # Driver lines ran but have no independent observation. Keep them
        # distinct even if the same W also names an assertion or Python case.
        indirect = {k: evidence[k] for k in ("conditions", "driver", "relatedPython") if evidence.get(k)}
        for driver in indirect.get("driver", []):
            sample = self.web[driver]
            require(
                sample["executed"]
                and not sample["observed"]
                and not any(data[1] for data in sample["runs"].values()),
                f"Review driver {driver}",
            )
        if evidence["scope"] != "浏览器断言" or indirect:
            row["inventoryEvidence"] = dict(scope=evidence["scope"], line=evidence["line"], **indirect)
        if key in self.review:
            row["question"] = self.review[key]["question"]
        if key in self.cases:
            row["pendingCase"] = f"frontend-fe12-remaining.tsv:{self.cases[key]['line']}"
        follow = follow_up(key, item, row["history"])
        if follow:
            row["followUp"] = follow
        return row

    def build(self):
        rows = [self.feature(k, r) for k, r in self.features.items()]
        rows.extend(self.interaction(k, r) for k, r in self.interactions.items())
        require(not self.sources.unresolved, f"Missing source candidates {dict(self.sources.unresolved)}")
        for row in rows:
            if row["id"] in self.repairs:
                row["history"]["repairs"] = self.repairs[row["id"]]
        self.history.verify([r for r in rows if "stage" in r])
        require(sum(bool(r.get("rustLedger", {}).get("queued")) for r in rows) == 942, "Wrong Rust queue")
        return index(rows)

    def detail(self, row):
        key = row["id"]
        item = (self.features if key.startswith("F") else self.interactions)[key]
        fields = list(item.get("transport", [])) + item.get("requires", []) + item.get("examples", [])
        for name in ("owners", "alsoDeclaredBy"):
            fields += self.links[key].get(name, [])
        accepted = self.acceptance[key]
        web = {
            k: [self.web[ref] for ref in accepted[k]]
            for k in ("assertions", "conditions", "driver", "relatedPython")
            if key in self.active and accepted.get(k)
        }
        details = {}
        if key in self.updated:
            details["workingInventory"] = {"commit": self.inventory["commit"], **self.updated[key]}
        if web:
            details["inventoryWeb"] = dict(snapshot=self.web_commit, **web)
        if key in self.active:
            details["historicalResult"] = self.history.proofs[row["history"]["proof"]]
        return dict(
            row,
            **details,
            product=item,
            acceptance=accepted,
            contracts={k: self.operations[k] for k in sorted(set(fields))},
        )


def statistics(rows, rust):
    active = [r for r in rows.values() if "stage" in r]
    queue = [r for r in rows.values() if r.get("rustLedger", {}).get("queued")]
    pending = [r for r in queue if r["rustLedger"]["status"] != "已实现"]
    blocked = {w for r in pending for w in r["activeW"]}
    return dict(
        inventory=CURRENT,
        product=PRODUCT,
        history=HISTORY,
        rust=rust,
        features=sum(k.startswith("F") for k in rows),
        independent=sum("independent" in r for r in rows.values()),
        active=len(active),
        replaced=sum("successors" in r for r in rows.values()),
        links=sum(len(r["features"]) for r in active),
        stages=Counter(r["stage"] for r in active),
        historical=Counter(r["history"]["status"] for r in active),
        rustQueue=Counter(r["rustLedger"]["status"] for r in queue),
        pendingFeatures=len(pending),
        pendingWithW=sum(bool(r["activeW"]) for r in pending),
        pendingW=len(blocked),
        historicalOfPendingW=Counter(rows[k]["history"]["status"] for k in blocked),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-commit", default=RUST, help="Full SHA for a separate Rust ledger comparison")
    parser.add_argument("--id", action="append", help="Inspect a W, F or operation")
    parser.add_argument("--check", action="store_true", help="Compare the frozen index byte for byte")
    parser.add_argument("--check-checkout", action="store_true", help="Compare mapped A/B Web spans to disk")
    parser.add_argument("--candidate", help="Check the frozen Web spans against a later full frontend commit")
    parser.add_argument("--jsonl", action="store_true", help="Emit the static index")
    parser.add_argument("--results", type=Path, help="Validate an additional FE13 JSONL evidence file")
    parser.add_argument("--evidence-dir", type=Path, help="Validate and join a candidate's A/B index")
    parser.add_argument(
        "--with-attempts",
        action="store_true",
        help="Verify Python failure histories and Web batch records, with line references for --id",
    )
    args = parser.parse_args()
    if args.with_attempts and not args.evidence_dir:
        parser.error("--with-attempts requires --evidence-dir")
    if args.evidence_dir and not args.candidate:
        parser.error("--evidence-dir requires --candidate")
    if args.jsonl and (args.id or args.results or args.candidate):
        parser.error("The static export cannot include filtered IDs or candidate observations")
    audit = Mapping(args.rust_commit)
    rows = audit.build()
    if args.check_checkout:
        for row in rows.values():
            for name in ("origin", "rustCandidates", "rustReviewed"):
                for ref in row.get(name, []):
                    check_checkout(ref)
    if args.check or args.jsonl:
        data = b"".join(map(encoded, rows.values()))
        if args.check:
            require(EXPORT.read_bytes() == data, "Published FE13.4 mapping differs")
        if args.jsonl:
            sys.stdout.buffer.write(data)
            return
    summary = statistics(rows, args.rust_commit)
    summary["workingInventory"] = audit.inventory
    if args.rust_commit in RUST_SNAPSHOTS:
        require(
            tuple(summary[k] for k in ("pendingFeatures", "pendingWithW", "pendingW"))
            == RUST_SNAPSHOTS[args.rust_commit],
            "Review the selected Rust ledger denominator",
        )
    targets = {}
    if args.candidate:
        from fe13_mapping_candidate import reconcile

        targets, summary["candidate"] = reconcile(rows, args.candidate)
    results = {}
    if args.results:
        from fe13_mapping_results import results_by_id, result_summary

        results = results_by_id(args.results, rows)
        summary["observations"] = result_summary(results)
    if args.evidence_dir:
        import fe13_observations

        if args.with_attempts:
            raw = (args.evidence_dir / "summary.json").read_bytes()
        metadata, counts, observed = fe13_observations.load(args.evidence_dir, args.candidate, rows)
        summary["candidate"]["evidence"] = dict(metadata, distinct=counts)
        if args.with_attempts:
            from fe13_mapping_results import attempt_index

            headers, references = attempt_index(args.evidence_dir, raw, observed)
            summary["candidate"]["attempts"] = headers
    if args.id:
        for key in args.id:
            require(key in rows or key in audit.operations, f"Unknown ID {key}")
            detail = audit.detail(rows[key]) if key in rows else audit.operations[key]
            if args.candidate:
                detail["candidate"] = {
                    "commit": args.candidate,
                    "inventory": summary["candidate"]["inventory"],
                    "web": targets.get(key, {}),
                }
                if args.evidence_dir and key in rows:
                    related = fe13_observations.related(rows[key], observed)
                    detail["candidate"]["evidence"] = dict(metadata, interactions=related)
                    if args.with_attempts:
                        detail["candidate"]["attemptReferences"] = {
                            r["id"]: references[r["id"]] for r in related if r["id"] in references
                        }
            if results:
                detail["observations"] = results.get(key, [])
            print(json.dumps(detail, ensure_ascii=False, indent=2))
    else:
        print(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True))
    if args.candidate and summary["candidate"]["unresolved"]:
        raise SystemExit("Review changed Web references before accepting this candidate")


if __name__ == "__main__":
    main()
