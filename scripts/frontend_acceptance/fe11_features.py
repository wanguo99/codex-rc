"""Audit feature constraints and test provenance. Run in a full checkout from the repository root.

A historical line, a current method or an associated W does not prove a feature.
By default print counts. Use --id F18-016 to inspect a feature, or --jsonl for all.
"""

import argparse
import ast
from collections import Counter, defaultdict
from functools import cache
from pathlib import Path
import json

from fe11_baseline import INVENTORY, index, lines, require, tree
from fe11_feature_sites import SUPPLEMENTS, independent_sites
from fe11_snapshot import CURRENT, LIVE, inventory_digest
from matrix import BOOK, ROOT


def records(pattern):
    for path in sorted(BOOK.glob(pattern)):
        yield from map(json.loads, path.read_bytes().splitlines())


def feature_links(features, independent):
    definitions = index(records("interactions/W*.jsonl"))
    mapping = index(records("mappings/interaction-feature.jsonl"))
    require(definitions.keys() == mapping.keys() and len(mapping) == 7158, "Wrong W set")
    active = {k for k, item in definitions.items() if item.get("life", "生效") == "生效"}
    require(len(active) == 7152, "Wrong active W set")
    linked = defaultdict(list)
    replaced = defaultdict(dict)
    for k, item in mapping.items():
        targets = item["features"]
        require(targets and len(set(targets)) == len(targets) and set(targets) <= features.keys(), k)
        for target in targets:
            if k in active:
                linked[target].append(k)
            else:
                follow = definitions[k]["successors"]
                require(follow and set(follow) <= active, k)
                replaced[target][k] = follow
    require(
        features.keys() - linked.keys() == independent.keys() and len(independent) == 500, "Independent F"
    )
    return linked, replaced, {k: definitions[k]["transport"] for k in active}


def span(path, start, end):
    return f"{path}:{start}" + (f"-{end}" if start != end else "")


def compare(source, old, now):
    """Only exact contiguous text within the same file can be relocated automatically."""
    path, nums = source.rsplit(":", 1)
    start, _, end = nums.partition("-")
    a, b = int(start) - 1, int(end or start)
    require(0 <= a < b <= len(old), f"Invalid old anchor {source}")
    body = old[a:b]
    result = {"source": source, "oldText": body[0].strip()[:180]}
    if now is None:
        return dict(result, match="missing")
    if old == now:
        return dict(result, match="sameFile", current=source)
    if now[a:b] == body:
        return dict(result, match="sameLines", current=source)
    result["atOldLine"] = now[a].strip()[:180] if a < len(now) else None
    if len(body[0].strip()) > 9:
        matches = [i for i, line in enumerate(now) if line == body[0] and now[i : i + len(body)] == body]
        if len(matches) == 1:
            return dict(result, match="moved", current=span(path, matches[0] + 1, matches[0] + len(body)))
        if matches:
            return dict(result, match="ambiguous")
    return dict(result, match="outOfRange" if b > len(now) else "changed")


def methods(source):
    """A relocated definition line alone says nothing about the assertions in its body."""
    found = {}
    for cls in ast.parse("\n".join(source)).body:
        if isinstance(cls, ast.ClassDef):
            for node in cls.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith(
                    "test_"
                ):
                    key = f"{cls.name}.{node.name}"
                    require(key not in found, f"Ambiguous test {key}")
                    found[key] = (node.lineno, node.end_lineno)
    return found


def method_match(name, source, old, now, previous, current):
    path, nums = source.rsplit(":", 1)
    start, end = map(int, nums.split("-"))
    require(previous.get(name) == (start, end), f"Wrong historical test {source} {name}")
    if name not in current:
        return {"body": "missing"}
    lo, hi = current[name]
    match = "same" if start == lo else "moved"
    if old[start - 1 : end] != now[lo - 1 : hi]:
        match = "changed"
    return {"body": match, "currentTest": span(path, lo, hi)}


def unique_lines(files):
    """Compare code with indentation removed. Keep only long lines unique in an entire tree."""
    result = {}
    for path, source in files:
        for line, body in enumerate(source, 1):
            text = body.strip()
            if (
                len(text) >= 20
                and any(c.isalpha() for c in text)
                and not text.startswith(("//", "/*", "*", "<!--"))
            ):
                result[text] = None if text in result else f"{path}:{line}"
    return result


class Sources:
    def __init__(self, commit):
        self.pins = json.loads((BOOK / "baseline.json").read_bytes())
        self.commit = commit
        if commit:
            require(
                {p: b for p, b in tree(commit).items() if p.startswith("docs/product-inventory/")}
                == {p: b for p, b in tree(CURRENT).items() if p.startswith("docs/product-inventory/")},
                "Target has a different inventory",
            )

    @cache
    def current(self, path):
        if self.commit:
            blob = tree(self.commit).get(path)
            return lines(blob) if blob else None
        file = ROOT / path
        return file.read_text(encoding="utf-8").splitlines() if file.is_file() else None

    def revision(self, path, revision=None):
        if path.startswith("docs/web-feature-inventory/"):
            return self.pins["frontendAccepted"]
        if path.startswith(("scripts/rust", "scripts/test-rust", "rust/")):
            return self.pins["backend"]
        return revision or self.pins["review014c2f5e"]

    @cache
    def trace(self, ref, revision=None):
        path = ref.rsplit(":", 1)[0]
        commit = self.revision(path, revision)
        return {"commit": commit, **compare(ref, lines(tree(commit)[path]), self.current(path))}

    @cache
    def tests(self, path, commit=None):
        return methods(lines(tree(commit)[path]) if commit else self.current(path) or [])

    def added_tests(self, key):
        # FE11.6 added these tests. Keep older target commits inspectable.
        name = "frontend/tests/build-contracts.mjs"
        if key in ("F24-137", "F24-155") and self.current(name) is not None:
            value = self.locate(f"{name}#test('{key} ")
            require(len(value["lines"]) == 1, f"Duplicate build test {key}")
            return [value]
        return []

    def archived(self, record):
        key, ref = record["id"], record["source"]
        trace = self.trace(ref, self.pins["runtimeSnapshot"])
        result = {"id": key, **trace}
        if key.startswith(("U", "V")):
            result["runtimeSnapshot"] = self.pins["runtimeSnapshot"]
        if key.startswith("V"):
            return dict(result, suites=sorted(record["runs"]), observed=sorted(record["observed"]))
        result.update(test=record["test"], historicalResult=record["result"])
        if key.startswith("U"):
            path, commit = ref.rsplit(":", 1)[0], trace["commit"]
            if key in ("U0529", "U0535"):
                # Preserve the old assertions verbatim alongside the changed empty-plan rules.
                lo, hi = (100, 101) if key == "U0529" else (374, 376)
                result["supersededAssertions"] = {
                    "source": span(path, lo, hi),
                    "lines": lines(tree(commit)[path])[lo - 1 : hi],
                }
            result.update(
                method_match(
                    record["test"],
                    ref,
                    lines(tree(commit)[path]),
                    self.current(path),
                    self.tests(path, commit),
                    self.tests(path),
                )
            )
        return result

    @cache
    def unique(self, commit):
        prefix = "frontend/src/"
        if commit:
            names = sorted(tree(commit))
        else:
            names = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / prefix).rglob("*") if p.is_file())
        return unique_lines(
            (p, lines(tree(commit)[p]) if commit else self.current(p))
            for p in names
            if p.startswith(prefix) and Path(p).suffix in (".ts", ".vue", ".css", ".mjs", ".js")
        )

    def candidates(self, references):
        """Show possible moves, never select a new implementation by basename or position."""
        for ref in references:
            path, nums = ref["source"].rsplit(":", 1)
            commit = ref["commit"]
            if (
                ref.get("current")
                and len(ref["oldText"]) >= 20
                and not ref["oldText"].startswith(("//", "/*", "*", "<!--"))
            ):
                yield {
                    "source": ref["source"],
                    "commit": commit,
                    "current": ref["current"],
                    "match": ref["match"],
                }
                continue
            if not path.startswith("frontend/src/"):
                continue
            a, _, b = nums.partition("-")
            content = lines(tree(commit)[path])
            for n in range(int(a), int(b or a) + 1):
                text = content[n - 1].strip()
                location = self.unique(self.commit).get(text)
                if location and self.unique(commit).get(text) == f"{path}:{n}":
                    yield {
                        "source": f"{path}:{n}",
                        "commit": commit,
                        "current": location,
                        "text": text[:180],
                        "match": "uniqueLine",
                    }
                    break

    def locate(self, marker):
        path, text = marker.split("#", 1)
        hits = [i for i, line in enumerate(self.current(path) or [], 1) if text in line]
        require(hits, f"Missing current anchor {marker}")
        return {"path": path, "text": text, "lines": hits}

    def mappings(self, features, independent):
        anchors = independent_sites(features, independent, lambda path: self.current(path) or [])
        require(len(anchors) == 166, "Independent frontend F")
        reviews = defaultdict(list)
        for keys, note, markers in SUPPLEMENTS:
            locations = [self.locate(ref) for ref in markers]
            require(all(len(location["lines"]) == 1 for location in locations), f"Ambiguous {keys}")
            for k in keys.split():
                require(k in features, f"Unknown reviewed F {k}")
                reviews[k].append({"boundary": note, "sites": locations})
        return anchors, reviews


def changed_anchors(features, changes):
    # F09-079, F09-080 and F15-015 mix old references with new lines.
    # Never assign an entire F to a new commit just because its wording changed.
    previous = index(
        json.loads(line)
        for name, blob in tree(INVENTORY).items()
        if name.startswith("docs/product-inventory/features/F") and name.endswith(".jsonl")
        for line in lines(blob)
    )
    require(previous.keys() == features.keys(), "Review new F identifiers")
    revisions = {}
    for k, feature in features.items():
        for name in ("frontend", "backend", "checks"):
            for ref in set(feature[name]) - set(previous[k][name]):
                require(len(changes[k]) == 1, f"Review new anchor {k} {ref}")
                revisions[k, ref] = changes[k][0]["commit"]
    return revisions


def runtime_records():
    web = records("evidence/runtime/web.jsonl")
    return index(
        [
            *records("evidence/runtime/python.jsonl"),
            *records("evidence/runtime/rust.jsonl"),
            *(row for row in web if row["record"] == "check"),
        ]
    )


def audit(commit=None):
    require(inventory_digest(BOOK) == LIVE, f"Expected inventory {CURRENT}")
    features = index(records("features/F*.jsonl"))
    acceptance = index(records("acceptance/feature.jsonl"))
    independent = index(records("mappings/independent.jsonl"))
    contracts = index(records("contracts/web.jsonl"))
    require(features.keys() == acceptance.keys() and len(features) == 1442, "Wrong F set")
    linked, replaced, transports = feature_links(features, independent)
    sources = Sources(commit)
    anchors, reviews = sources.mappings(features, independent)
    runtime = runtime_records()
    checks = {}
    changes = defaultdict(list)
    for change in records("changes/verification.jsonl"):
        for k in set(change["items"]) & features.keys():
            changes[k].append({field: value for field, value in change.items() if field != "items"})

    revisions = changed_anchors(features, changes)
    result = []
    for k, feature in features.items():
        archived = acceptance[k]
        evidence = []
        for name in ("unit", "skipped", "rust", "assertions", "conditions", "driver"):
            for item in (archived, archived.get("previous", {})):
                for n in item.get(name, []):
                    if n not in checks:
                        checks[n] = sources.archived(runtime[n])
                    evidence.append({"role": name, "previous": item is not archived, **checks[n]})
        references = {
            name: [
                sources.trace(ref, revisions.get((k, ref), feature.get("revision"))) for ref in feature[name]
            ]
            for name in ("frontend", "backend", "checks")
        }
        candidates = [] if k in independent else list(sources.candidates(references["frontend"]))
        mapping = independent.get(k)
        api = {op: contracts[op]["transport"] for op in (mapping["contracts"] if mapping else ())}
        limits = ["静态追溯。既往验收和当前锚点均不能判定本轮业务结果。"]
        if linked.get(k):
            limits.append("需另核 F 约束，关联 W 及其直接传输接口不能代替 F 验收。")
        if candidates:
            limits.append("源码候选仅为原址或文字匹配，不保证行为一致。")
        if feature["frontend"] and feature["backend"]:
            limits.append("前端入口无法证明服务端处理。")
        if not feature["checks"]:
            limits.append("清单未列直接测试。")
        if archived["scope"] in {"浏览器驱动", "浏览器条件"}:
            limits.append("驱动或条件不足以证明预期结果。")
        result.append(
            {
                "inventoryCommit": CURRENT,
                "target": commit or "working-tree",
                **{
                    name: feature[name]
                    for name in ("id", "name", "when", "flow", "data", "protocol", "failure", "accept")
                },
                "independent": mapping,
                "contractTransport": api,
                "activeW": linked.get(k, []),
                "transportViaW": {w: transports[w] for w in linked.get(k, []) if transports[w]},
                "retiredW": replaced.get(k, {}),
                "references": references,
                "frontendAnchor": anchors.get(k),
                "frontendCandidates": candidates,
                "supplementaryReview": reviews.get(k, []),
                "additionalTests": sources.added_tests(k),
                "historicalAcceptance": archived,
                "historicalRuntime": evidence,
                "mainVerification": changes.get(k, []),
                "limitations": limits,
            }
        )
    return result


def supplemental(row, prefix):
    return any(
        site["path"].startswith(prefix) and not site["path"].startswith("frontend/tests/")
        for item in row["supplementaryReview"]
        for site in item["sites"]
    )


def summary(rows):
    runtime = {check["id"]: check for row in rows for check in row["historicalRuntime"]}
    return {
        "features": len(rows),
        "withActiveW": sum(bool(row["activeW"]) for row in rows),
        "independent": sum(bool(row["independent"]) for row in rows),
        "independentFrontend": sum(bool(row["frontendAnchor"]) for row in rows),
        "nonUniqueFrontendAnchors": [
            row["id"] for row in rows if row["frontendAnchor"] and len(row["frontendAnchor"]["lines"]) != 1
        ],
        "supplementaryReview": sum(bool(row["supplementaryReview"]) for row in rows),
        "frontendReferences": sum(bool(row["references"]["frontend"]) for row in rows),
        "backendReferences": sum(bool(row["references"]["backend"]) for row in rows),
        "scopeWithoutDirectCheck": Counter(
            row["historicalAcceptance"]["scope"] for row in rows if not row["references"]["checks"]
        ),
        "withFrontendCandidates": sum(bool(row["frontendCandidates"]) for row in rows),
        "missingFrontend": [
            row["id"]
            for row in rows
            if row["references"]["frontend"]
            and not row["frontendAnchor"]
            and not row["frontendCandidates"]
            and not supplemental(row, "frontend/")
        ],
        "missingBackend": [
            row["id"]
            for row in rows
            if row["references"]["backend"]
            and not any(r.get("current") for r in row["references"]["backend"])
            and not supplemental(row, "backend/")
        ],
        "historicalVerdict": Counter(row["historicalAcceptance"]["verdict"] for row in rows),
        "withoutDirectCheck": sum(not row["references"]["checks"] for row in rows),
        "pointers": {
            name: Counter(ref["match"] for row in rows for ref in row["references"][name])
            for name in ("frontend", "backend", "checks")
        },
        "uniqueEvidence": Counter(key[0] for key in runtime),
        "pythonBodies": Counter(item["body"] for item in runtime.values() if "body" in item),
        "removedPythonTestNames": [key for key in sorted(runtime) if runtime[key].get("body") == "missing"],
    }


def mapping(row):
    """Keep implementation candidates separate from the inventory's historical test references."""
    anchors = row["additionalTests"] + [s for review in row["supplementaryReview"] for s in review["sites"]]
    if row["frontendAnchor"]:
        anchors.append(row["frontendAnchor"])
    return {
        **{k: row[k] for k in ("id", "target", "inventoryCommit", "activeW", "retiredW")},
        "frontendCandidates": sorted({r["current"] for r in row["frontendCandidates"] if r.get("current")}),
        "backendCandidates": sorted({r["current"] for r in row["references"]["backend"] if r.get("current")}),
        "reviewed": sorted({f"{a['path']}:{n}" for a in anchors for n in a["lines"]}),
        "independentFrontend": bool(row["frontendAnchor"]),
        "historicalChecks": sorted({r["id"] for r in row["historicalRuntime"]}),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit", help="target Git commit in full, default working tree")
    parser.add_argument("--id", action="append", help="print detail for each selected F")
    parser.add_argument(
        "--strict", action="store_true", help="require a current source or candidate for each declared side"
    )
    parser.add_argument("--independent", action="store_true", help="only F without an active W")
    parser.add_argument(
        "--frontend-only", action="store_true", help="only F with declared frontend references"
    )
    parser.add_argument("--jsonl", action="store_true", help="print structured records instead of counts")
    parser.add_argument("--mapping", action="store_true", help="compact current F, W and candidate locations")
    args = parser.parse_args()
    rows = [
        row
        for row in audit(args.commit)
        if (not args.independent or row["independent"])
        and (not args.frontend_only or row["references"]["frontend"])
    ]
    if args.id:
        rows = [row for row in rows if row["id"] in args.id]
        require({row["id"] for row in rows} == set(args.id), "Unknown or filtered F")
    if args.strict:
        coverage = summary(rows)
        for side in ("missingFrontend", "missingBackend"):
            require(not coverage[side], f"Review {side} {coverage[side]}")
    if args.jsonl or args.mapping:
        for row in rows:
            if args.mapping:
                row = mapping(row)
            print(json.dumps(row, ensure_ascii=False, separators=(",", ":")))
    else:
        result = (
            rows
            if args.id
            else {"inventoryCommit": CURRENT, "target": args.commit or "working-tree", **summary(rows)}
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
