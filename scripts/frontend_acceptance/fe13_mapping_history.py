"""Trace frozen FE11/FE12 assertions without promoting them to FE13 results."""

from collections import Counter
import json
import subprocess

from fe11_baseline import index, require
from fe11_snapshot import CURRENT
from fe13_mapping_review import GAPS
from fe13_mapping_sources import HISTORY, PRODUCT, contents, excerpt


def frozen(file):
    return [json.loads(line) for line in contents(HISTORY, f"docs/progress/frontend-{file}.jsonl")]


def numbered(rows, start=1):
    """Stable pointer even for cases without direct checks in the original ledger."""
    return index(dict(row, line=n) for n, row in enumerate(rows, start))


def browser(proof):
    if "webSha256" in proof:
        return {"mock": "三核专项"}
    if "delta" in proof:
        if all(proof["delta"]["ui"].values()):
            return {"mock": "三核增量"}
        return {"mock": "状态层局部"}
    direct, related, review = [], [], set()
    for engine, sample in proof["web"].items():
        if "review" in sample:
            review.update(sample["review"])
            if sample["related"]:
                related.append(engine)
        elif sample:
            direct.append(engine)
    row = {}
    if direct:
        row["mock"] = "三核直接" if len(direct) == 3 else sorted(direct)
    if related:
        row["related"] = sorted(related)
    if review:
        row["review"] = sorted(review)
    return row


def service(key, proof, reports):
    """Only exact IDs in the referenced run qualify. Keep failures separate."""
    direct, limited = [], {}
    for group, sample in proof.get("service", {}).items():
        for line in sample.get("direct", []):
            run = reports["services"][line - 1][group]
            require(key in run.get("direct", []), f"Wrong FE11 service check {key} {group}:{line}")
        if sample.get("direct"):
            direct.append(group)
        reasons = sorted(set(sample) & {"negativeSuffix", "withGap"})
        if reasons:
            limited[group] = reasons
    if "webSha256" in proof:
        for check in proof["checks"]:
            if check.startswith("frontend-fe11-tenth.jsonl:"):
                _, n, group = check.split(":")
                record = reports["tenth"][int(n) - 1]
                require(group == record["group"] and key in record["direct"], f"Wrong retest {key}")
                direct.append(group)
    row = {}
    if direct:
        row["paired"] = sorted(set(direct))
    if limited:
        row["pairedLimits"] = limited
    if "delta" in proof:
        specific = {g: proof["delta"][g] for g in "BD" if g in proof["delta"]}
        if specific:
            row["deltaService"] = specific
    return row


def fe12(key, proof):
    if key in GAPS:
        return {"pairedGap": "D", "difference": proof["difference"]}
    if proof["python"] in {"仅前端夹具", "仅隔离前端夹具"}:
        return {"mock": "状态层局部" if "Vite 状态测试" in proof["environment"] else "三核专项"}
    direct = set()
    for ref in proof["evidence"]:
        if not ref.startswith(("docs/progress/frontend-fe12-peers.", "docs/progress/frontend-fe12-pairs.")):
            continue
        for line in excerpt(HISTORY, ref):
            sample = json.loads(line)
            if key in sample["checks"]:
                direct.add(sample["group"])
    # FE12.W19-517.current and W24-788.omitted are named subset checks.
    # The native W24-794 read-back shares one operation with W24-788.
    if not direct:
        require(key in {"W19-517", "W24-788", "W24-794"}, f"Review FE12 markers {key}")
        return {"pairedSubset": proof["python"], "difference": proof["difference"]}
    return {"paired": sorted(direct)}


class History:
    def __init__(self):
        self.ledger = {}
        # The live ledger may gain new suffixes. Pin the historic versions at
        # source instead of selecting whichever update is last today.
        data = subprocess.check_output(["git", "show", HISTORY + ":docs/progress/frontend.jsonl"])
        for line in data.splitlines():
            row = json.loads(line)
            key = row["id"]
            require(key not in self.ledger, f"Repeated historical W {key}")
            relevant = {
                u["evidence"]["stage"]: u
                for u in row["updates"]
                if u["evidence"]["stage"] in {"FE11.10", "FE12.6"}
            }
            self.ledger[key] = row["life"], row["features"], relevant
        self.features = numbered(frozen("fe12-features"))
        self.independent = numbered(frozen("fe11-independent")[1:], 2)
        self.reports = {name: frozen(f"fe11-{name}") for name in ("services", "tenth")}
        self.results = {}
        self.proofs = {}
        for phase, start in (("fe11", 2), ("fe12", 1)):
            name = f"frontend-{phase}-results.jsonl"
            for n, proof in enumerate(frozen(f"{phase}-results")[start - 1 :], start):
                token = (proof["id"], proof["commit"], phase)
                require(token not in self.results, f"Duplicate proof {token}")
                self.results[token] = (f"{name}:{n}", proof)
                self.proofs[f"{name}:{n}"] = proof
        require(len(self.results) == 7155 + 140, "Incomplete historical evidence")
        require(
            all(r["target"] == PRODUCT and r["inventoryCommit"] == CURRENT for r in self.features.values()),
            "Unexpected FE12 mapping target",
        )

    def interaction(self, key, features):
        life, links, updates = self.ledger[key]
        require(life == "生效" and links == features, f"Wrong historic owner {key}")
        last = updates.get("FE12.6", updates["FE11.10"])
        phase = "fe12" if "FE12.6" in updates else "fe11"
        ref, proof = self.results[key, last["commit"], phase]
        require(
            last["inventoryCommit"] == CURRENT
            and last["status"] == proof["status"]
            and last["evidence"]["features"] == features,
            f"Stale proof {key}",
        )
        row = dict(status=proof["status"], proof=ref, remaining=last["remaining"])
        if phase == "fe12":
            row.update(fe12(key, proof))
        else:
            row.update(browser(proof), **service(key, proof, self.reports))
        return row

    @staticmethod
    def verify(active):
        counts = Counter((r["stage"], r["history"]["status"]) for r in active)
        expected = [
            (629, 154, 7),
            (1300, 618, 2),
            (679, 449, 0),
            (176, 310, 0),
            (791, 777, 0),
            (547, 283, 0),
            (322, 108, 0),
        ]
        require(
            counts
            == {
                (f"FE13.{n}", status): count
                for n, values in enumerate(expected, 5)
                for status, count in zip(("已验证通过", "部分验证", "存在功能差距"), values, strict=True)
                if count
            },
            "Wrong historical denominator, stage or verdict",
        )
        require(
            {r["id"] for r in active if r["history"]["status"] == "存在功能差距"} == GAPS.keys(),
            "Historical gaps changed",
        )
