"""Reconcile assertion locations from complete branch runs. Never infer W verdicts."""

import argparse
from collections import Counter
from difflib import SequenceMatcher
from functools import lru_cache
import json
from pathlib import Path
import subprocess

from case_assertions import read_cases
from condition_assertions import strip_probe
from fe11_delta import assertion, live_checks
from fe13_inventory import history_tables as tables
from matrix import BOOK, ROOT, HISTORY, matrix, validate, read, require, index
from run_browser import digest, log_digests
from revisions import replacements as branch_replacements

versions = json.loads(tables(BOOK)["baseline.json"])
BRANCH_TESTS = versions[versions["bindings"]["branchWebTests"]]

# These six checks exercise the replacement UI in ee625a36. They must never
# count as re-running the old checkbox or the old descriptive paragraphs.
CURRENT = {
    "V1622": {223: "assert.equal(await action.getAttribute('title'), '发消息整理阶段清单')"},
    "V1628": {244: "assert.equal(await action.getAttribute('title'), '追加消息核对进度')"},
    "V2916": {119: "assert.ok(await toggle.isDisabled())"},
    "V2917": {123: "assert.ok(await toggle.isEnabled())"},
    "V2918": {
        127: "assert.equal((await label.innerText()).trim(), '开启 Plan')",
        128: "assert.match(await label.getAttribute('title'), /只讨论方案，不执行任务/)",
    },
    "V2919": {133: "assert.equal(await toggle.innerText(), '关闭 Plan')"},
}

# A revised contract assertion has the same valid deployment input and
# includes the new fail-closed terminal default. Bind to the entire expression.
UPDATED = {
    # Check the complete built private graph, including an entry that
    # changed names or was split, before and after authentication.
    "V5388": "assert.equal(await loaded(), 0, 'Login must not load private workspace scripts')",
    "V5392": "assert.ok(await loaded(), 'The session workspace loads after authentication')",
    "V5393": "assert.ok(await loaded(), 'The session workspace loads after authentication')",
    "V4958": "assert.deepEqual(await discoverDeployment(signal), { messageLimits: { imageCount: 5 }, sshTerminal: false })",
}


def source_line(anchor, line):
    """Translate the inventory runner's line back to the archived source."""
    if anchor["source"] == anchor["actual"]:
        return line
    path, span = anchor["source"].rsplit(":", 1)
    target, rewritten = anchor["actual"].rsplit(":", 1)
    require(path == target, f"Review relocated file {anchor['id']}")
    old = [int(n) for n in span.split("-")]
    new = [int(n) for n in rewritten.split("-")]
    require(new[0] <= line <= new[-1], f"Assertion outside {anchor['id']}")
    if old[-1] - old[0] != new[-1] - new[0]:
        # The old inventory runner inserted a line before cancelling the
        # confirmation. Only these three assertions are known to correspond.
        require(anchor["id"] in ("V2926", "V2928"), f"Review expanded range {anchor['id']}")
        return {210: 210, 213: 212, 215: 214}[line]
    return old[0] + line - new[0]


def delta_cases():
    cases = index(read("../progress/frontend-delta.jsonl"))
    definitions = {r["id"] for r in read("acceptance/interaction.jsonl") if r.get("delta")}
    require(set(cases) == definitions, "Delta check set changed")
    sources = {}
    relocated = live_checks(ROOT, cases)
    for key, record in cases.items():
        checks = [relocated[ref] for ref in record["checks"]]
        record["checks"] = checks
        require(len(set(checks)) == len(checks) and record["remaining"], f"Invalid delta {key}")
        require(bool(checks) == (key not in {"W24-788", "W24-794"}), f"Review delta coverage {key}")
        for ref in checks:
            name, number = ref.rsplit(":", 1)
            require(name.startswith("frontend/tests/") and ".." not in Path(name).parts, ref)
            if name not in sources:
                sources[name] = (ROOT / name).read_text().splitlines()
            require(int(number) > 0 and "assert." in sources[name][int(number) - 1], f"{key} {ref}")
    return cases


@lru_cache(None)
def original(commit, path):
    return subprocess.check_output(["git", "show", f"{commit}:{path}"], cwd=ROOT).decode().splitlines()


@lru_cache(None)
def relocation(lab, path, base):
    if path.startswith(HISTORY):
        copy = lab / "tests" / path.removeprefix(HISTORY)
        base = BRANCH_TESTS
    else:
        require(path.startswith("frontend/tests/"), f"Unknown check {path}")
        copy = lab / "run" / path
    if not copy.is_file():
        return {}
    before = original(base, path)
    after = [strip_probe(path, n, line) for n, line in enumerate(copy.read_text().splitlines(), 1)]
    if before == after:
        return {n: n for n in range(1, len(before) + 1)}
    # Never count rewritten assertions, ambiguous moved duplicates or deleted
    # lines automatically. Their branch mappings require manual review.
    lookup = {}
    left, right = Counter(before), Counter(after)
    texts = ["\n" + "\n".join(lines) + "\n" for lines in (before, after)]
    for start, end, count in SequenceMatcher(None, before, after, autojunk=False).get_matching_blocks():
        # Repeated assertions such as "no writes" often move as a complete
        # test. Require the identical surrounding block to identify one site
        # on both sides. A repeated one-liner alone is never sufficient.
        block = "\n" + "\n".join(before[start : start + count]) + "\n"
        anchored = count >= 3 and all(text.find(block) == text.rfind(block) != -1 for text in texts)
        for i in range(count):
            if anchored or start == end or left[before[start + i]] == right[after[end + i]] == 1:
                lookup[start + i + 1] = end + i + 1
    return lookup


def read_run(lab):
    meta = json.loads((lab / "run.json").read_text())
    require(not meta.get("originalReviews"), "Historical expectations are diagnostic only")
    require(meta.get("exitCode") == 0, f"{lab.name} not a completed green run")
    require(meta["frontend"] == digest(lab / "run/frontend"), "Frontend snapshot mismatch")
    require(meta["source"] == digest(lab / "run/frontend/src"), "Source mismatch")
    require(meta["assets"] == digest(lab / "run/frontend/dist"), "Build mismatch")
    require(meta["tests"] == digest(lab / "tests"), "Test snapshot mismatch")
    require(meta["tools"] == digest(lab / "tools"), "Test helper mismatch")
    require(meta["logs"] == log_digests(lab), "Incomplete or modified observations")
    hits = Counter()
    for line in (lab / "assertions.jsonl").read_text().splitlines():
        observations = json.loads(line)
        require(all(type(n) is int and n > 0 for n in observations.values()), "Invalid counter")
        hits.update(observations)
    require(len(hits) == meta["assertionLines"], "Incomplete assertions")
    return meta, hits


def additional_hits(lab, meta, hits, delta, found):
    for key, case in delta.items():
        for location in case["checks"]:
            if hits[location]:
                path, number = location.rsplit(":", 1)
                line = int(number) - 1
                source = assertion((ROOT / path).read_text().splitlines(), line)
                actual = (lab / "run" / path).read_text().splitlines()
                observed = [strip_probe(path, n + 1, actual[n]) for n in range(line, line + len(source))]
                require(observed == source, f"Review {location}")
                found.setdefault(key, set()).add((lab.name, location))
    log = lab / "conditions.jsonl"
    if log.exists():
        require(meta["probes"], "Unexpected result probes")
        helper = lab / "tools/condition-probes.mjs"
        require(helper.read_bytes() == Path(__file__).with_name(helper.name).read_bytes(), "Probe changed")
        lines = helper.read_text().splitlines()
        for record in log.read_text().splitlines():
            proof = json.loads(record)
            n = proof["line"]
            require(0 < n <= len(lines) and "check(" in lines[n - 1], f"Missing result check {n}")
            location = f"scripts/frontend_acceptance/{helper.name}:{n}"
            found.setdefault(proof["id"], set()).add((lab.name, location))


def verify_case_basis(key, refs, found, delta, extra, conditions=frozenset()):
    # Per-case checks supplement the original assertion, the full delta
    # checklist or (for condition-only rows) the independent result probe.
    if refs:
        require(all(v in found for v in refs), f"Missing shared assertions for {key}")
        return
    expected = set(delta.get(key, {}).get("checks", []))
    actual = {location for _, location in extra.get(key, ())}
    if key in conditions and key not in delta:
        require(
            any(p.startswith("scripts/frontend_acceptance/condition-probes.mjs:") for p in actual),
            f"Missing condition result for {key}",
        )
        return
    require(expected and expected <= actual, f"Missing shared delta assertions for {key}")


def collect(rows, labs, observe=read_run, same_call=None):
    runtime = list(read("evidence/runtime/web.jsonl"))
    base = runtime[0]["base"]
    selected = {
        vid for row in rows for vid, (kind, _) in row["baseline"]["references"].items() if kind == "断言"
    }
    references = {r["id"]: r for r in runtime if r.get("id") in selected}
    anchors = index(r for r in read("evidence/runtime/anchors.jsonl") if r.get("id") in selected)
    require(anchors.keys() == references.keys() == selected, "Missing runtime mappings")
    found = {}
    replacements = set(CURRENT)
    delta = delta_cases()
    extra = {}
    cases = {}
    builds = set()
    for lab in labs:
        meta, hits = observe(lab)
        builds.add((meta["snapshot"], meta["source"], meta["assets"]))
        require(len(builds) == 1, "Separate different frontend snapshots")
        additional_hits(lab, meta, hits, delta, extra)
        read_cases(lab, meta, cases)
        expected = CURRENT | branch_replacements(lab)
        for vid, ref in references.items():
            path = ref["source"].rsplit(":", 1)[0]
            if path.startswith(HISTORY) != (meta["suite"] == "history"):
                continue
            if vid in UPDATED:
                lines = (lab / "run" / path).read_text().splitlines()
                candidates = [i for i, s in enumerate(lines, 1) if s.strip() == UPDATED[vid]]
                if len(candidates) == 1:
                    location = f"{path}:{candidates[0]}"
                    if hits[location]:
                        found.setdefault(vid, set()).add((lab.name, location))
                        replacements.add(vid)
                    continue
            if vid in expected:
                lines = (lab / "tests" / path.removeprefix(HISTORY)).read_text().splitlines()
                if all(
                    strip_probe(path, n, lines[n - 1]).strip() == expression and hits[f"{path}:{n}"] > 0
                    for n, expression in expected[vid].items()
                ):
                    replacements.add(vid)
                    found.setdefault(vid, set()).update((lab.name, f"{path}:{n}") for n in expected[vid])
                continue
            for _, locations in ref["runs"].values():
                for line, _ in locations:
                    old = source_line(anchors[vid], line)
                    n = relocation(lab, path, base).get(old)
                    location = f"{path}:{n}"
                    if n and hits[location] > 0 and (same_call is None or same_call(lab, path, old, n)):
                        found.setdefault(vid, set()).add((lab.name, location))
        relocation.cache_clear()
    conditions = {r["id"] for r in read("acceptance/interaction.jsonl") if r["scope"] == "浏览器条件"}
    require(extra.keys() <= conditions | delta.keys(), "Unexpected W result probe")
    return found, replacements, cases, extra, delta, conditions


def reconcile(rows, labs):
    found, replacements, cases, extra, delta, conditions = collect(rows, labs)
    for row in rows:
        refs = [vid for vid, (kind, _) in row["baseline"]["references"].items() if kind == "断言"]
        checks = {
            ("replacement:" + vid if vid in replacements else vid): sorted(found[vid])
            for vid in refs
            if vid in found
        }
        key = row["id"]
        if key in cases:
            verify_case_basis(key, refs, found, delta, extra, conditions)
            checks["case"] = sorted(cases[key])
        if key in extra:
            require(not refs, f"Review duplicate evidence {key}")
            checks["delta" if key in delta else "result"] = sorted(extra[key])
        yield {
            "id": key,
            "owner": row["owner"],
            "priority": row["priority"],
            "baselineScope": row["baseline"]["scope"],
            "hits": checks,
            "missing": [v for v in refs if v not in found],
            "missingDelta": sorted(
                set(delta.get(key, {}).get("checks", [])) - {x[1] for x in extra.get(key, ())}
            ),
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("labs", type=Path, nargs="+")
    parser.add_argument("--jsonl", action="store_true")
    parser.add_argument("--priority", action="store_true")
    parser.add_argument("--owner", help="FE2 or FE2.1")
    args = parser.parse_args()
    rows = matrix()
    validate(rows)
    if args.priority:
        rows = [r for r in rows if r["priority"]]
    if args.owner:
        rows = [r for r in rows if args.owner in (r["owner"], r["owner"].split(".")[0])]
        require(rows, f"No such stage {args.owner}")
    counts = Counter()
    for result in reconcile(rows, args.labs):
        counts["hit" if result["hits"] else "missing" if result["missing"] else "no-baseline-assertion"] += 1
        if args.jsonl:
            print(json.dumps(result, ensure_ascii=False))
    if not args.jsonl:
        print("Assertion trace only", dict(counts))


if __name__ == "__main__":
    main()
