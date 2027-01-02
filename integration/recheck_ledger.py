"""Check each new decision against its original row, evidence path and independent commit graph."""

from collections import Counter
import csv
from pathlib import Path
import re

from batch import ROOT, git, require
from review_origins import SCOPE, origins

DOCS = ROOT / "docs"
ISSUES = DOCS / "issues"
CLOSED = {6, 13, 24, 25, 48, 54, 55}
PRIOR = {"仍有差异": 5, "需裁决": 1, "未再现": 12, "需修订用例": 5, "待定位": 8, "专项通过": 3, "阻塞收录": 1}


def table(path):
    with path.open(newline="") as file:
        rows = csv.reader(file, delimiter="\t")
        header = next(rows)
        data = list(rows)
    require(
        len(set(header)) == len(header) and all(len(row) == len(header) for row in data), "Malformed table"
    )
    return data


def existing(name):
    path = ROOT / name.partition("#")[0]
    require(
        not Path(name).is_absolute()
        and path == path.resolve()
        and path.is_relative_to(DOCS)
        and path.is_file(),
        "Unknown or unsafe reference " + name,
    )
    return path


def compare(row, base, index):
    key = f"INT-{index:03d}"
    require(len(row) == 16 and all(cell.strip() for cell in row), "Incomplete " + key)
    require(
        row[0] == base[0] == key
        and [row[i] for i in (1, 2, 3, 4, 5, 7, 10)] == [base[i] for i in (1, 3, 9, 4, 8, 5, 6)],
        "Original record changed " + key,
    )
    require(
        (index in CLOSED) == (base[-1] == "已关闭") == row[14].startswith("已复验关闭"),
        "Review closure " + key,
    )
    if index in CLOSED:
        require(row[15] == base[8], "Wrong historical closure proof")
    else:
        require(row[15] == "未达到", "Needs independent closure review")
    for paths in (row[5], row[11]):
        for path in paths.split("|"):
            existing(path)
    filename, number = row[3].split("#")
    source = existing("docs/issues/" + filename)
    require(int(number) >= 2 and table(source)[int(number) - 2][0] == key, "Wrong handoff line " + key)


def additions(new):
    require(len(new) == 37, "Review the new issue range")
    allowed = {
        "main",
        "feature/rust-rc-integration",
        "feature/rust-rc-frontend",
        "feature/rust-rc-backend",
        "待定位",
    }
    for number, row in enumerate(new, 68):
        require(
            len(row) == 11 and all(x.strip() for x in row) and row[0] == f"INT-{number:03d}",
            "Invalid new issue",
        )
        _, batch, groups, branch, _, _, _, _, refs, state, risk = row
        require(
            batch in SCOPE
            and batch != "017"
            and set(groups) <= set(SCOPE[batch])
            and groups == "".join(sorted(set(groups)))
            and set(branch.split("|")) <= allowed
            and len(set(branch.split("|"))) == len(branch.split("|")),
            "Wrong candidate or owner",
        )
        require(
            risk in ("P1", "P2", "观察")
            and state
            in {
                "专项待回归",
                "已决策待整改",
                "用例已修订",
                "证据不足",
                "保护性重读已观察",
                "用例待修订",
                "仍缺首败归因",
                "首败待定位",
                "经受控入口复现，直连待验",
                "仍有差异",
                "专项通过待完整回归",
            },
            "No new closure without review",
        )
        sources = refs.split("|")
        require(len(sources) == len(set(sources)), "Duplicate evidence for " + row[0])
        require(any(r.startswith(batch + "/") for r in sources), "Missing original batch")
        for ref in sources:
            require(re.fullmatch(r"0(?:18|19|20|21|22|23)/[a-zA-Z0-9-]+\.md", ref), "Invalid finding path")
            existing("docs/acceptance/" + ref)
    return Counter(row[-1] for row in new)


def validate_progress(tasks, followups):
    """Validate the original work breakdown separately from investigation/replay pairs."""
    primary = {f"IT{i:03}": "1" if i <= 499 else "2" for i in range(1, 541)}
    expected = primary | {f"IT495.{i:03}": "2" for i in range(1, 68)}
    require(
        len(tasks) == len(expected) and {r[1]: r[0] for r in tasks} == expected, "Missing or duplicate task"
    )
    refs = set()
    for _, key, title, link in tasks:
        require(title.strip(), "Missing task title")
        if key.startswith("IT495."):
            require(title.startswith("INT-" + key[-3:] + " "), "Wrong issue mapping")
        refs.add(link)
    names = set()
    counts = Counter()
    for key, title, batch, state, observation, link in followups:
        require(
            re.fullmatch(r"IT\d{3}\.\d+\.[LR]", key)
            and key[:5] in primary
            and key not in names
            and title.strip()
            and observation.strip()
            and state in {"completed", "pending"}
            and batch in {*SCOPE, "018+019"},
            "Wrong follow-up scope, status or duplicate",
        )
        names.add(key)
        refs.add(link)
        counts[state] += 1
    require(len(followups) % 2 == 0 and followups, "Missing follow-ups")
    for locate, retest in zip(followups[::2], followups[1::2], strict=True):
        require(
            locate[0].endswith(".L") and retest[0] == locate[0][:-1] + "R" and locate[2] == retest[2],
            "Mismatched investigation and retest",
        )
    for link in refs:
        require(link and not Path(link).is_absolute(), "Expected relative evidence")
        path = (DOCS / "progress" / link.partition("#")[0]).resolve()
        require(
            (path.is_relative_to(DOCS) or path.is_relative_to(ROOT / "integration")) and path.is_file(),
            "Missing task evidence",
        )
    return counts


def run():
    builds = {number: matrix for number, _, matrix in origins()}
    matrix = builds["018"]
    print(
        "017–023 verified groups",
        {number: "".join(sorted(data["groups"])) for number, data in builds.items()},
    )
    current = table(ISSUES / "recheck.tsv")
    original = table(ISSUES / "review.tsv")
    require(len(current) == len(original) == 67, "Changed issue count")
    refs = set()
    for n, (row, base) in enumerate(zip(current, original, strict=True), 1):
        compare(row, base, n)
        if row[8] != "未发现针对性修改":
            refs.update(row[8].split("|"))
    for ref in sorted(refs):
        require(re.fullmatch("[a-f0-9]{8,40}", ref), "Invalid commit ID")
        oid = git(ROOT, "rev-parse", "--verify", ref + "^{commit}").decode().strip()
        require(oid.startswith(ref), "Wrong object")
    active = [r for i, r in enumerate(current, 1) if i not in CLOSED]
    mine = [r for r in active if "feature/rust-rc-integration" in r[2].split("|")]
    require(
        Counter(r[1] for r in active) == {"P1": 12, "P2": 48}
        and Counter(r[4] for r in mine) == PRIOR
        and [r[0] for r in mine if "|" not in r[2]] == ["INT-041", "INT-046"],
        "Changed backlog",
    )
    print(
        f"018 {matrix['batch']} · {len(refs)} commits · 67 issues · 7 historical closures · 60 open · 35 integration"
    )
    print(Counter(row[14] for row in mine))
    print("018+ additional", additions(table(ISSUES / "018-new.tsv")))
    progress = DOCS / "progress"
    print(
        "Follow-ups",
        validate_progress(
            table(progress / "integration-tasks.tsv"), table(progress / "integration-018-followup.tsv")
        ),
    )


if __name__ == "__main__":
    run()
