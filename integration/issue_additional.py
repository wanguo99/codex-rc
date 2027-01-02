"""Check the additional handoff against fixed issue reports and evidence in Git."""

from collections import Counter
from functools import cache
from hashlib import sha256
import json
from pathlib import PurePosixPath
import re

from batch import BE, FE, INT, ROOT, git, require
from candidate_controls import bound
from issue_followup import FIELDS
from issue_handoff import SNAPSHOT as PRIOR
import issue_index as baseline

SNAPSHOT = "68a287bb9e03ce9bf0e049c1d6b90882e56b9fdc"
DIGEST = "f0878537180e75e2ad0aa820cd1f61023271c9f3d2fd86bb251b077e774266d3"
TABLE = ROOT / "docs/issues/additional.tsv"
SERIES = tuple(f"INT-{i:03}" for i in range(52, 68))
PREFIX = re.compile(r"(?:- )?\[(INT-[0-9]{3}) · (P[0-3])\]")
BATCH = cache(bound(baseline.batch.__wrapped__, SNAPSHOT=SNAPSHOT))


@cache
def published(name):
    return baseline.read(SNAPSHOT, name)


def reports(sha):
    out = {}
    for no, line in enumerate(baseline.read(sha, baseline.REPORT).decode().splitlines(), 1):
        if (entry := PREFIX.match(line)) and entry[1] in SERIES:
            require(entry[1] not in out, "Duplicate issue heading")
            out[entry[1]] = entry[2], no
    return out


@cache
def history():
    first = {}
    versions = git(
        ROOT, "log", "--reverse", "--format=%H", f"{PRIOR}..{SNAPSHOT}", "--", baseline.REPORT
    ).decode()
    for sha in versions.splitlines():
        for key, (priority, line) in reports(sha).items():
            first.setdefault(key, (priority, sha, line))
    current = reports(SNAPSHOT)
    require(not reports(PRIOR) and set(SERIES) == first.keys() == current.keys(), "Gaps in issues")
    return first, current


@cache
def build(cohort):
    main, batch, groups, files = BATCH(cohort)
    name = "matrix.json" if "matrix.json" in files else "increment.json"
    raw = published(f"docs/acceptance/{cohort}/{name}")
    matrix = json.loads(raw)
    require(
        set(matrix["groups"]) == groups
        and matrix["batch"] == batch
        and matrix["branches"]["main"]["commit"] == main,
        "Different matrix",
    )
    return matrix, sha256(raw).hexdigest()


def verify_record(item, cohort, engineering=False, *, first_preflight=False):
    matrix, checksum = build(cohort)
    batch = matrix["batch"]
    require(
        item.get("number", cohort) == cohort and item.get("matrixSha256", checksum) == checksum,
        "Different source",
    )
    if engineering:
        require(
            item["matrix"] == batch
            and item["batch"] != batch
            and item["sameBinary"] is True
            and item["group"] in matrix["groups"],
            "Wrong engineering comparison",
        )
    else:
        require(
            item.get("batch", batch) == batch and item.get("matrix", batch) in (batch, checksum),
            "Wrong evidence cohort",
        )
    if "group" in item:
        require(item["group"] in matrix["groups"], "Unbuilt group")
        proof = matrix["groups"][item["group"]]
        if first_preflight:
            first = json.loads(published("docs/acceptance/014/engineering-D-first.json"))
            require(
                cohort == "014"
                and item["group"] == "D"
                and item["service"] == "shared-python-fixture"
                and item["first"]["batch"] == first["batch"]
                and item["run"] == first["run"] != proof["run"]
                and item["first"]["log"] == first["log"]
                and item["web"] == first["frontendSha256"] == proof["frontendSha256"],
                "Wrong 014 engineering origin",
            )
        elif "run" in item:
            require((item["run"] != proof["run"]) == engineering, "Wrong execution id")
        for field in ("profile", "frontendSha256", "binarySha256"):
            if field in item:
                require(item[field] == proof[field], "Different build outputs")


def link(ref):
    path, sep, fragment = ref.partition("#")
    relative = PurePosixPath(path)
    require(
        str(relative) == path
        and ".." not in relative.parts
        and re.fullmatch(r"(?:docs/comparison/)?\d{3}/[A-Za-z0-9_./-]+\.(?:jsonl?|tsv|md)", path),
        "Wrong evidence path",
    )
    comparison = path.startswith("docs/comparison/")
    cohort = relative.parts[2 if comparison else 0]
    main, _, _, _ = BATCH(cohort)
    data = published(path if comparison else "docs/acceptance/" + path)
    require(data.strip(), "Missing evidence")
    if sep:
        require(path.endswith("jobs.jsonl") and fragment == "490-501", "Unknown archived positions")
        records = [json.loads(row) for row in data.splitlines()[489:501]]
        require(
            len(records) == 12
            and {entry["engine"] for entry in records} == {"chromium", "firefox", "webkit"}
            and all(
                entry["line"] == pos
                and entry["failure"] == "assertion"
                and entry["job"].startswith(
                    ("draft_notice_pair-case-retry-", "draft_notice_pair-case-switch-")
                )
                for pos, entry in enumerate(records, 490)
            ),
            "Changed draft failures",
        )
    elif path.endswith(".jsonl") and not path.endswith("/jobs.jsonl"):
        for line in data.splitlines():
            item = json.loads(line)
            require(
                {"group", "batch", "run", "case"} <= item.keys() and type(item.get("passed")) is bool,
                "Missing browser result",
            )
            verify_record(item, cohort)
    elif path.endswith(".json"):
        item = json.loads(data)
        if isinstance(item, dict):
            verify_record(
                item,
                cohort,
                relative.name.startswith("engineering-"),
                first_preflight=path == "014/preflight.json",
            )
    return cohort, main


def validate(text):
    rows = text.splitlines()
    require(
        rows and rows[0].split("\t") == FIELDS and len(rows) == len(SERIES) + 1, "Missing issues or columns"
    )
    first, current = history()
    records = []
    for expected, line in zip(SERIES, rows[1:], strict=True):
        values = line.split("\t")
        require(
            len(values) == len(FIELDS)
            and all(s and s == s.strip() and s.isprintable() and s[0] not in "@+=-" for s in values),
            "Empty or unsafe cell",
        )
        row = dict(zip(FIELDS, values, strict=True))
        require(row["编号"] == expected, "Out of sequence")
        priority, sha, number = first[expected]
        require(
            (row["首报优先级"], row["首报提交"], row["首报行"]) == (priority, sha, str(number))
            and (row["优先级"], row["快照行"]) == (current[expected][0], str(current[expected][1])),
            "Changed report history",
        )
        detail = f"docs/issues/{expected}.md"
        require(
            published(detail).decode().startswith("# " + expected + " ")
            and expected in baseline.read(sha, detail).decode().splitlines()[0],
            "Missing original",
        )
        require(set(baseline.tokens(row["责任分支"], expected)) <= {"main", BE, FE, INT}, "Wrong assignee")
        main, _, groups, _ = BATCH(row["原批次"])
        require(
            all((row["首轮" + g] == "未构建") == (g not in groups) for g in "ABCD"),
            "Wrong original build coverage",
        )
        for field, names in baseline.inventory(main).items():
            if field == "接口" and row[field].startswith("不适用，"):
                require(len(row[field]) > 7, "Missing reason")
                continue
            require(set(baseline.tokens(row[field], expected)) <= names, "Unlisted inventory mapping")
        for field in ("首轮证据", "复测证据"):
            refs = [link(k) for k in baseline.tokens(row[field], expected)]
            require(all(m == main for _, m in refs), "Unexpected main revision")
            if field == "首轮证据":
                require(row["原批次"] in {n for n, _ in refs}, "No first evidence")
        if row["修复提交"] != "未交付":
            short = row["修复提交"]
            require(
                re.fullmatch("[0-9a-f]{8}", short) and short in published(detail).decode(), "Missing repair"
            )
            commit = git(ROOT, "rev-parse", "--verify", short + "^{commit}").decode().strip()
            refs = baseline.tokens(row["复测证据"], expected)
            accepted = {build(link(ref)[0])[0]["branches"][FE]["commit"] for ref in refs}
            require(
                any(git(ROOT, "merge-base", commit, tip).decode().strip() == commit for tip in accepted),
                "Repair absent from tested Web inputs",
            )
        records.append(row)
    require(sha256(text.encode()).hexdigest() == DIGEST, "Review the handoff as a new snapshot")
    return records


if __name__ == "__main__":
    data = validate(TABLE.read_text())
    print(len(data), dict(Counter(row["优先级"] for row in data)))
