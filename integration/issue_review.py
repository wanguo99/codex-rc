"""Check the stage 08 disposition against all published handoffs and the paired browser index."""

from collections import Counter, defaultdict
import csv
from functools import cache
from hashlib import sha256
import json
from pathlib import PurePosixPath
import re

from batch import ROOT, require
import issue_additional
import issue_followup
import issue_handoff
import issue_index

# Snapshot of the four handoffs and evidence. Review notes come in the next commit.
SNAPSHOT = "2087a46f1d997c55d8b6d84bc362abcc3ca873e3"
DIGEST = "365c341495cec768187fe76c6acead940030368761e820f1aa03bc76d8a496b6"
PREVIOUS = "17acf9f234c9a2191ea2b77f01a53ca8e215f31a"
REPLAY = "80bf1d17449b17ad7a2a77835aa8e9624cb5d9a5"
REPLAY_DIGEST = "2af1d7b78c95afd5871bc7521b322fd931f9debb834696f29bcc6494c1779fd7"
TABLE = ROOT / "docs/issues/review.tsv"
CLOSED = {f"INT-{n:03}" for n in (6, 13, 24, 25, 48, 54, 55)}
RECHECK = {
    **dict.fromkeys(CLOSED, ("复验通过", "已关闭")),
    "INT-016": ("需裁决", "待裁决"),
    "INT-018": ("阻塞收录", "环境阻塞"),
}
CONTEXT = "docs/comparison/010/changes/contexts.tsv"
HISTORY = (issue_index, issue_followup, issue_handoff, issue_additional)
INHERITED = "编号 优先级 核查对象 责任分支 复验条件 修复提交".split()
FIELDS = "编号 优先级 核查对象 责任分支 本轮判断 最新观察 复验条件 修复提交 本轮证据 交接表行 007至010线索 问题状态".split()
DISPOSITIONS = set("阻塞收录 仍有差异 需裁决 需修订用例 待定位 未再现 专项通过".split())


@cache
def published(path):
    commit = REPLAY if path.startswith("docs/acceptance/017/") else SNAPSHOT
    blob = issue_index.read(commit, path)
    require(blob.strip() and blob == (ROOT / path).read_bytes(), f"Missing or changed evidence: {path}")
    return blob


@cache
def reports():
    records = {}
    for module in HISTORY:
        path = module.TABLE.relative_to(ROOT).as_posix()
        rows = module.validate(published(path).decode())
        for i, row in enumerate(rows, 2):
            key = row["编号"]
            require(key == f"INT-{len(records) + 1:03}", "Missing or repeated issue")
            records[key] = {k: row[k] for k in INHERITED}
            records[key]["交接表行"] = module.TABLE.name + "#" + str(i)
    return records


@cache
def contexts():
    rows = published(CONTEXT)
    info = json.loads(published("docs/comparison/010/changes/summary.json"))["tables"]["contexts"]
    require(info["sha256"] == sha256(rows).hexdigest(), "Changed browser references")
    found = defaultdict(list)
    for i, row in enumerate(csv.DictReader(rows.decode().splitlines(), delimiter="\t"), 2):
        key, group = row["问题"], row["组"]
        require(
            key in reports()
            and group in tuple("ABCD")
            and all(not ref.startswith(group + "@") for ref in found[key]),
            "Bad browser key",
        )
        found[key].append(f"{group}@{i}")
    require(sum(map(len, found.values())) == info["rows"] == 85 and len(found) == 34, "Incomplete contexts")
    return {key: "|".join(values) for key, values in found.items()}


def evidence(ref):
    path = PurePosixPath(ref)
    require(
        str(path) == ref
        and ".." not in path.parts
        and re.fullmatch(
            r"docs/(?:acceptance/[0-9]{3}/[\w./-]+\.(?:jsonl?|md|tsv)|issues/INT-\d{3}(?:-\d{3})?\.md)", ref
        ),
        "Use repository evidence only",
    )
    return published(ref)


def validate_original(text):
    lines = text.splitlines()
    require(
        lines and lines[0].split("\t") == FIELDS and len(lines) == len(reports()) + 1, "Wrong review outline"
    )
    indexes = contexts()
    rows = []
    for no, (key, source) in enumerate(reports().items(), 1):
        cells = lines[no].split("\t")
        require(
            len(cells) == len(FIELDS)
            and all(v and v.strip() == v and v.isprintable() and v[0] not in "@+=-" for v in cells),
            "Empty, unsafe or extra cells",
        )
        row = dict(zip(FIELDS, cells, strict=True))
        require(source.items() <= row.items(), f"{key}: changed handoff, ownership or repair")
        require(
            row["问题状态"] == "未关闭" and row["本轮判断"] in DISPOSITIONS,
            "Replaying a failed run does not close the issue",
        )
        if row["优先级"] == "P0":
            require(row["本轮判断"] == "阻塞收录", "Missing P0 blocker")
        if row["本轮判断"] == "专项通过":
            require(row["修复提交"] != "未交付", "Missing upstream repair")
        require(row["007至010线索"] == indexes.get(key, "—"), "Changed comparison reference")
        for ref in issue_index.tokens(row["本轮证据"], key):
            evidence(ref)
        rows.append(row)
    require(sha256(text.encode()).hexdigest() == DIGEST, "Publish changed notes as a new review")
    return rows


def validate(text):
    """Keep the original handoff intact and check only the nine retested issues."""
    previous = validate_original(issue_index.read(PREVIOUS, "docs/issues/review.tsv").decode())
    lines = text.splitlines()
    require(len(lines) == len(previous) + 1 and lines[0].split("\t") == FIELDS, "Wrong review outline")
    for name in ("versions", "freeze", "matrix"):
        published(f"docs/acceptance/017/{name}.json")
    rows = []
    editable = {"本轮判断", "最新观察", "修复提交", "本轮证据", "问题状态"}
    for old, line in zip(previous, lines[1:], strict=True):
        key = old["编号"]
        cells = line.split("\t")
        require(len(cells) == len(FIELDS), f"{key}: wrong columns")
        row = dict(zip(FIELDS, cells, strict=True))
        rows.append(row)
        if key not in RECHECK:
            require(row == old, f"{key}: outside replay scope")
            continue
        require(all(row[k] == old[k] for k in old.keys() - editable), f"{key}: changed handoff")
        require((row["本轮判断"], row["问题状态"]) == RECHECK[key], f"{key}: unsupported outcome")
        if key in CLOSED:
            require(row["修复提交"] != "未交付", f"{key}: missing repair")
        require(row["本轮证据"].startswith(old["本轮证据"] + "|"), f"{key}: lost evidence")
        refs = issue_index.tokens(row["本轮证据"], key)
        for ref in refs[len(old["本轮证据"].split("|")) :]:
            require(re.fullmatch(r"docs/acceptance/017/[\w-]+\.jsonl?", ref), f"{key}: wrong batch")
            evidence(ref)
    require(sha256(text.encode()).hexdigest() == REPLAY_DIGEST, "Unexpected change to 017 review")
    return rows


if __name__ == "__main__":
    rows = validate(TABLE.read_text(encoding="utf-8"))
    for field in ("优先级", "本轮判断", "问题状态"):
        print(field, dict(Counter(r[field] for r in rows)))
