"""Resolve 014 FE feedback, issue scope and candidate versions using local, immutable objects only."""

from collections import Counter
import csv
from functools import cache
from hashlib import sha256
import io
import json
import re

from batch import ROOT, BE, FE, INT, git, require
from coverage_index import BOOK, domains, index, jsonlines
from issue_index import read

# The four-way build pin, the issue snapshot cited by FE, and the later public
# evidence cutoff are independent. No branch name or local working file is read.
PINS = {
    "main": "315a1e8b986f4692015035fe19a591ed0c86f46a",
    FE: "c7f0c6467a8d7840a8f326a979396f692605a3a6",
    BE: "cae2643a52434faa51f41bb3566dc2fc7e86dab3",
    INT: "33a243c85f6ecaef00dee92a072f665e2c4be5ca",
}
ORIGINAL = "7824b25c8223e5da6cfc107c377599b02664dbbd"
CUTOFF = "da235a10144bd40ccabfc11fbe54a12708e661c3"
PROGRESS = "docs/progress/frontend-fe13-"
TABLES = {"initial": (42, 16), "followup": (6, 3), "handoff": (3, 2)}
PRIMARY = (3, 7, 8, 9, 10, 12, 21, 22, 23, 28, 30, 32, 33, 35, 38, 40, 43, 44, 45, 49, 50)
# These five have prose declarations, including abbreviated ranges. Read their
# initial scope from the issue heading, not the later list of related checks.
EXTRA = {
    53: ("008", "P2", [INT, BE], "前端协查", 3, "F22-035 F18-085 F21-094", "W19-621 W19-658"),
    54: (
        "010",
        "P0",
        ["main", FE],
        "原版与新版分查",
        5,
        "F11-023 F11-024 F11-025 F13-010",
        "W16-160 W16-162 W16-178 W16-179 W16-186",
    ),
    55: (
        "010",
        "P0",
        ["main", BE, FE],
        "主线契约与双后端及前端",
        5,
        "F11-023 F11-024 F11-025 F13-010",
        "W16-162 W16-178 W16-179 W16-186",
    ),
    56: (
        "010",
        "P2",
        [FE],
        "前端验收，联调协查",
        3,
        "F11-023 F11-024 F11-025 F11-026 F13-010",
        "W16-162 W16-179 W16-186 W16-191",
    ),
    57: (
        "010",
        "P2",
        ["main"],
        "主线 Python 服务与测试，前端协查",
        7,
        "F02-012 F02-036 F20-009 F20-012",
        "W02-037 W23-069 W23-070",
    ),
}
TICKETS = PRIMARY + tuple(EXTRA)
# Named topics in feedback, plus I089 via the exact INT-056 test revision.
# I080 in the INT-008 row is explicitly excluded by the author.
NAMED = {
    3: [35],
    10: [81],
    28: [7],
    35: [56, 82, 83, 86, 87],
    44: [47, 84],
    54: [79],
    55: [80],
    56: [89],
}
MORE = {
    7: [119],
    8: [120],
    10: [41, 43],
    30: [119],
    35: [48, *range(50, 56), *range(61, 66), 120],
    38: [46, 119],
    43: [119],
    44: [67, 69, 70, 71],
    50: [119],
    53: [73, 75, 77],
    54: [79, 81, 85, 86, 87, 90, 121],
    55: [79, 81, 85, 87, 88, 90, 92, 122],
    56: [94, 96, 98, *range(100, 104)],
    57: [123],
}


def number(i):
    return f"INT-{i:03d}"


def ids(text, prefix):
    return re.findall(rf"\b{prefix}\d\d-\d{{3}}\b", text)


def checksum(raw):
    return sha256(raw).hexdigest()


@cache
def content(path):
    return read(CUTOFF, path)


def doc(path):
    return json.loads(content(path))


def evidence(path):
    return doc("docs/acceptance/" + path)


@cache
def batch(n):
    base = f"docs/acceptance/{n}/"
    pins = doc(f"integration/batches/{n}.json")
    name = "matrix.json" if n in ("001", "007", "010") else "increment.json"
    item = doc(base + name)
    require(
        pins["main"] == PINS["main"]
        and pins.keys() == PINS.keys()
        and pins == {k: r["commit"] for k, r in item["branches"].items()}
        and checksum(content(base + "versions.json")) == item["versions"]
        and item["groups"].keys() == set("ABCD" if name == "matrix.json" else "CD" if n == "006" else "BD"),
        f"Wrong published source {n}",
    )
    return dict(
        pins=pins,
        batch=item["batch"],
        file=base + name,
        sha256=checksum(content(base + name)),
        runs={g: r["run"] for g, r in item["groups"].items()},
    )


def batches():
    fixed = {f"{n:03d}": batch(f"{n:03d}") for n in range(1, 14)}
    require(batch("014")["pins"] == PINS, "Wrong handoff pins")
    require(len({v["batch"] for v in [*fixed.values(), batch("014")]}) == 14, "Batch collision")
    changes = git(ROOT, "diff", "--name-only", fixed["013"]["pins"][FE], PINS[FE]).decode().splitlines()
    require(
        len(changes) == 21
        and all(
            path.startswith(("docs/", "scripts/frontend_acceptance/", "rust-frontend/tests/"))
            for path in changes
        ),
        "013 to 014 includes unreviewed changes",
    )
    return fixed, changes


def catalog():
    main = PINS["main"]
    features = index(domains(main, "features", "F"), "F")
    interactions = index(domains(main, "interactions", "W"), "W")
    mapping = index(jsonlines(main, BOOK + "/mappings/interaction-feature.jsonl"), "W scope")
    require(len(features) == 1442 and len(interactions) == 7158, "Wrong product scope")
    return features, interactions, {k: row["features"] for k, row in mapping.items()}


def scope(fs, ws, products):
    features, interactions, mapping = products
    require(fs and len(set(fs)) == len(fs) and len(set(ws)) == len(ws), "Empty or duplicate scope")
    require(set(fs) <= features.keys(), "Unknown F")
    require(
        all(k in mapping and k in interactions and "life" not in interactions[k] for k in ws), "Unknown W"
    )
    owners = {w: mapping[w] for w in ws}
    linked = {f for values in owners.values() for f in values}
    require(linked <= features.keys(), "Unknown mapped F")
    anywhere = {f for values in mapping.values() for f in values}
    return dict(
        reportedF=fs,
        reportedW=ws,
        ownersByW=owners,
        additionalF=sorted(linked - set(fs)),
        notLinkedHere=sorted(set(fs) - linked),
        noDirectW=sorted(set(fs) - anywhere),
    )


def table_cells(feedback):
    result = {}
    for line, text in enumerate(feedback, 1):
        if text.startswith("| INT-"):
            key, tier, controls, _, _ = [v.strip() for v in text.strip("|").split("|")]
            require(key not in result, "Repeated FE feedback row")
            result[key] = line, tier, ids(controls, "F"), ids(controls, "W")
    require(list(result) == list(map(number, PRIMARY)), "Missing or reordered FE feedback")
    return result


def declarations(feedback, products):
    cells = table_cells(feedback)
    found = {}
    total = 0
    for table, (size, expected) in TABLES.items():
        path = f"docs/issues/{table}.tsv"
        raw = read(ORIGINAL, path)
        require(content(path) == raw, "Original handoff changed")
        rows = list(csv.DictReader(io.StringIO(raw.decode()), delimiter="\t"))
        selected = 0
        for pos, row in enumerate(rows, 2):
            total += 1
            key = row["编号"]
            require(key == number(total), "Incorrect issue number")
            owners = row["责任分支"].split("|")
            if FE not in owners:
                continue
            selected += 1
            line, tier, fs, ws = cells[key]
            first_report = read(row["首报提交"], "docs/issues/README.md").decode().splitlines()
            require(
                tier == row["优先级"] == row["首报优先级"]
                and f"{key} · {tier}" in first_report[int(row["首报行"]) - 1]
                and row["F"] == "|".join(fs)
                and row["W"] == ("|".join(ws) if ws else "不适用，主线三项无直接 W")
                and (bool(ws) or key == "INT-035"),
                f"Feedback priority or scope differs for {key}",
            )
            found[total] = dict(
                id=key,
                priority=tier,
                origin=row["原批次"],
                owners=owners,
                scope=scope(fs, ws, products),
                subject=row["核查对象"],
                source=f"{path}:{pos}",
                feedbackLines=[line, *MORE.get(total, [])],
                firstCommit=row["首报提交"],
                firstLine=int(row["首报行"]),
                reportedFix=row["修复提交"],
                evidence=[row["首轮证据"], row["复测证据"]],
            )
        require(len(rows) == size and selected == expected, f"Wrong issue count in {table}")
    require(
        total == 51
        and tuple(found) == PRIMARY
        and Counter(d["priority"] for d in found.values()) == {"P1": 3, "P2": 18},
        "Wrong FE responsibility selection",
    )
    for n, (origin, tier, owners, role, pos, features, controls) in EXTRA.items():
        key = number(n)
        path = f"docs/issues/{key}.md"
        lines = read(ORIGINAL, path).decode().splitlines()
        heading = f"# {key} · {tier} · "
        require(lines[0].startswith(heading), "Wrong issue heading")
        require(content(path).decode().splitlines()[0] == lines[0], "Issue heading changed")
        # Parse abbreviated IDs and remove links, rather than borrowing IDs from FE.
        raw = re.sub(r"\]\([^)]*\)", "]", lines[pos - 1])
        raw = raw.replace("F11-023～026", "F11-023、F11-024、F11-025、F11-026")
        raw = re.sub(r"(?<=W16-160)、162", "、W16-162", raw)
        raw = raw.replace("[178、179]", "[W16-178、W16-179]").replace("[186]", "[W16-186]")
        raw = raw.replace("W16-178、179", "W16-178、W16-179")
        raw = raw.replace("W16-162、179、186、191", "W16-162、W16-179、W16-186、W16-191")
        require(
            ids(raw, "F") == features.split() and ids(raw, "W") == controls.split(), "Different issue scope"
        )
        require(any(key in feedback[i - 1] for i in MORE[n]), "Missing issue in feedback")
        found[n] = dict(
            id=key,
            priority=tier,
            origin=origin,
            owners=owners,
            role=role,
            scope=scope(features.split(), controls.split(), products),
            subject=lines[0].removeprefix(heading),
            source=f"{path}:{pos}",
            feedbackLines=MORE[n],
            changedSinceFeedback=read(ORIGINAL, path) != content(path),
        )
    require(list(found) == list(TICKETS), "Unexpected issue list")
    return found


@cache
def ancestry(commit):
    return frozenset(git(ROOT, "rev-list", commit).decode().splitlines())


@cache
def length(commit, path):
    return len(read(commit, path).splitlines())


def validate_ref(ref, tests, reports):
    match = re.fullmatch(r"([a-zA-Z0-9./_-]+):(\d+)(?:-(\d+))?", ref)
    require(match is not None, f"Invalid report citation {ref}")
    path, start, end = match.groups()
    commit = reports if path.startswith("docs/") else tests
    require(1 <= int(start) <= int(end or start) <= length(commit, path), f"Invalid citation {ref}")


def validate_ledgers(issues, results, products):
    known = set(products[0]) | {k for k, v in products[1].items() if "life" not in v}
    known_issues = {r["issue"] for r in issues}
    history = ancestry(PINS[FE])
    require(len(issues) == 89 and len(results) == 1098, "Unexpected FE ledger")
    for i, r in enumerate(issues, 1):
        require(
            r["issue"] == f"FE13-I{i:03d}" and set(r["ids"] + r["features"]) <= known,
            "Unknown FE issue or scope",
        )
        require(set(r["fixes"]) <= history, "Missing issue fix")
        for ref in r["evidence"]:
            validate_ref(ref, PINS[FE], PINS[FE])
    require(
        Counter(r["group"] for r in results) == {"rust-mock": 600, "B": 315, "A": 151, "origin-mock": 32},
        "Unexpected FE group",
    )
    commits = {s for row in issues for s in row["fixes"]}
    for r in results:
        require(
            r["id"] in known and ("issue" not in r or r["issue"] in known_issues),
            "Missing FE result reference",
        )
        require((r["group"] in ("A", "B")) == ("backend" in r), "Invalid FE backend")
        commits.update(r.get("fixes", []))
        commits.update(
            r[k] for k in ("commit", "checkout", "backend", "testCommit", "reportCommit") if k in r
        )
    require(commits <= history, "Unresolved FE observation version")
    # Use the version selection in fe13_mapping_results.py, never the current FE tree.
    for r in results:
        tests = r.get("testCommit", r.get("checkout", r["commit"]))
        require(r["evidence"], "Missing FE result citation")
        for ref in r["evidence"]:
            validate_ref(ref, tests, r.get("reportCommit", tests))
    return dict(
        commits=len(commits),
        issueCitations=sum(len(r["evidence"]) for r in issues),
        citations=sum(len(r["evidence"]) for r in results),
        groups=Counter(r["group"] for r in results),
        statuses=Counter(r["status"] for r in results),
        issues=len(issues),
        results=len(results),
    )


def topic_numbers(n):
    return [f"FE13-I{i:03d}" for i in NAMED.get(n, [])]


def link_ledgers(found, issues, results):
    """Keep narrative links, shared identifiers, and literal INT mentions distinct."""
    by_id = {r["issue"]: r for r in issues}
    keep = set()
    linked = set()
    for n, d in found.items():
        targets = set(d["scope"]["reportedF"] + d["scope"]["reportedW"])
        direct = [i for i, r in enumerate(results, 1) if r["id"] in targets]
        mentions = [i for i, r in enumerate(results, 1) if re.search(rf"{d['id']}(?!\d)", str(r))]
        same = [k for k, r in by_id.items() if targets.intersection(r["ids"])]
        topics = topic_numbers(n)
        cited = sorted(set(k for i in direct + mentions if (k := results[i - 1].get("issue"))))
        linked.update(same + topics + cited)
        keep.update(direct + mentions)
        d["frontend"] = dict(
            relatedIssues=topics,
            sharedIds=same,
            sharedResultLines=direct,
            mentions=mentions,
            issueOnResult=cited,
            scopeMissingResult=sorted(targets - {results[i - 1]["id"] for i in direct}),
        )
    wanted = ("issue", "title", "priority", "status", "owner", "fixes", "ids", "features")
    fields = (
        "id",
        "group",
        "kind",
        "status",
        "commit",
        "backend",
        "testCommit",
        "checkout",
        "reportCommit",
        "issue",
        "fixes",
    )
    return dict(
        issues={k: {j: by_id[k][j] for j in wanted} for k in sorted(linked | {"FE13-I085", "FE13-I088"})},
        results={str(i): {j: results[i - 1][j] for j in fields if j in results[i - 1]} for i in sorted(keep)},
    )


def history_context(refs, batch_info, feedback):
    """Inclusion of a revision in the Git history does not imply the associated test ran."""
    issues = list(refs["issues"].values())
    fixes = {s for row in [*issues, *refs["results"].values()] for s in row["fixes"]}
    # Extra versions identify a harness, an experiment baseline, and validator changes.
    for short in ("bfbaa8e3", "8cae03fb", "b6867cce", "661cc2c3", "7d94c8a6"):
        matches = {r for r in ancestry(PINS[FE]) if r.startswith(short)}
        require(len(matches) == 1, "Unknown feedback revision")
        fixes.update(matches)
    result = {}
    for sha in sorted(fixes):
        require(sha[:8] not in result, "Ambiguous revision prefix")
        result[sha[:8]] = dict(
            commit=sha,
            feedbackLines=[i for i, line in enumerate(feedback, 1) if sha[:8] in line],
            issues=[row["issue"] for row in issues if sha in row["fixes"]],
            ancestorIn=[n for n, d in batch_info.items() if sha in ancestry(d["pins"][FE])] + ["014"],
        )
    return result


def sources(batch_info):
    raw = {
        PROGRESS + k: read(PINS[FE], PROGRESS + k) for k in ("feedback.md", "issues.jsonl", "results.jsonl")
    }
    text = raw[PROGRESS + "feedback.md"].decode().splitlines()
    require(ORIGINAL in text[6] and PINS["main"][:8] in text[7], "Incorrect FE handoff source")
    issues, results = (
        [json.loads(line) for line in raw[PROGRESS + k + ".jsonl"].splitlines()]
        for k in ("issues", "results")
    )
    products = catalog()
    found = declarations(text, products)
    facts = validate_ledgers(issues, results, products)
    refs = link_ledgers(found, issues, results)
    history = history_context(refs, batch_info, text)
    for n in NAMED:
        body = "\n".join(text[i - 1] for i in found[n]["feedbackLines"])
        for key in topic_numbers(n):
            named = key[-4:] in body
            implicit = (
                n == 56 and key == "FE13-I089" and "5cf8d78d" in body and key in history["5cf8d78d"]["issues"]
            )
            require(named or implicit, f"Missing FE link {key}")
    return found, dict(
        digests={k: checksum(v) for k, v in raw.items()}, summary=facts, revisions=history, **refs
    )
