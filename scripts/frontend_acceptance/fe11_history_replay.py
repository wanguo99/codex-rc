"""Replay independent history titles in two reviewed suites, preserving their red parent runs."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from case_assertions import read_cases
from run_browser import digest, log_digests, require

# Ordered full TAP titles and file names from a 183/183 run of 68b918a5.
TITLES = "d235ff662687729f2ab1cbbc40276c686b0e9b082374b868900451e8bc32dbb5"
FILES = "ef08e9655c7be609be6e90f2829ab03cc169c2c086fde1ff1397fda46ed2ba56"
RED = {
    "工作计划浮窗自身聚焦时，带修饰键的四向移动和 Home 仍更新浮窗布局": "tests/paths/paths-mid-remark.test.mjs:287",
    "发送进度请求时锁定操作，失败可再发，成功保持禁用直至新阶段修订": "tools/case_groups/planning_request.mjs:38",
    "工作计划浮窗仅聚焦自身时响应方向键，拖动不接管按钮或正文": "tools/case_groups/planning_window.mjs:14",
    "浮窗缺少当前会话控制时禁用按钮，模式未定或连接只读时保留明确状态": "tools/case_groups/planning_request.mjs:92",
}
PLAN_FAILURES = {
    "tests/paths/paths-mid-remark.test.mjs:287": ("ERR_ASSERTION", "+   60\n    -   36"),
    "tools/case_groups/planning_request.mjs:38": (
        "locator.isEnabled: Timeout 5000ms",
        "/^(生成计划|更新计划)$/",
    ),
    "tools/case_groups/planning_window.mjs:14": ("ERR_ASSERTION", "W19-023", "Shift 加方向键调整大小"),
    "tools/case_groups/planning_request.mjs:92": ("ERR_ASSERTION", "W19-347", "+   false,\n    -   true,"),
}
PLAN_PROBES = {
    f"tests/{name}.test.mjs"
    for name in (
        "planning-panels",
        "planning-stages",
        "planning-goals",
        "planning-mode",
        "planning-tools",
        "late-plans",
    )
}
# W08-130 and W08-132 now require the selected row to stay highlighted.
ROW_FILES = "780224563c2b0d947a5e336c0f5045a245f0c1cb601f62c16b5c6d9ad1b9cb7d"
ROW_TITLES = "6479cf168f181592194594875c3f83d23ef4582d0a428c6666ba74720b8c5903"
ROW_RED = {
    device
    + " quick panel tracks its own button and is dismissed by a second activation or the same row": "tools/case_groups/catalog_rows.mjs:143"
    for device in ("desktop", "mobile")
}


def checksum(text):
    return hashlib.sha256(text.encode()).hexdigest()


def ordered(lines):
    return checksum("\n".join(lines) + "\n")


def tap(text, failures):
    titles = re.findall(r"^# Subtest: (.*)$", text, re.M)
    outcomes = re.findall(r"^(?:not )?ok (\d+) - (.*)$", text, re.M)
    expected = [(str(i), name) for i, name in enumerate(titles, 1)]
    require(titles and len(set(titles)) == len(titles) and outcomes == expected, "Invalid TAP titles")
    blocks = re.split(r"(?=^# Subtest: )", text, flags=re.M)
    bad = [block for block in blocks if "\nnot ok " in block]
    require(len(bad) == len(failures), "Unexpected failures")
    for block, (title, location) in zip(bad, failures.items(), strict=True):
        site = re.search(r"/" + re.escape(location) + r":\d+\)", block)
        require(block.startswith(f"# Subtest: {title}\n") and site, "Failure changed")
        if title in RED:
            require(all(detail in block for detail in PLAN_FAILURES[location]), "Unexpected plan failure")
        if title in ROW_RED:
            code = "W08-130" if title.startswith("desktop ") else "W08-132"
            require(
                re.search(rf"^    {code}$", block, re.M) and "ERR_ASSERTION" in block and "inset" in block,
                "Expected the old selected-row paint assertion",
            )
    n = len(titles)
    summary = f"1..{n}\n# tests {n}\n# suites 0\n# pass {n - len(bad)}\n# fail {len(bad)}\n"
    require(summary + "# cancelled 0\n# skipped 0\n# todo 0\n" in text, "Incomplete TAP")
    return titles


def required_logs(meta):
    files = ordered(meta["files"])
    require(files in {FILES, ROW_FILES}, "Unreviewed scope")
    expected = {"output.log", "observed.txt", "assertions.jsonl", "cases.jsonl"}
    conditions = {"tests/" + name for name in meta["files"]}.intersection(meta["probes"])
    # Only the plan set contains condition probes. The two organization
    # files have detailed cases but no condition driver of their own.
    require(
        meta["probes"] and conditions == (PLAN_PROBES if files == FILES else set()),
        "Changed condition coverage",
    )
    if files == FILES:
        expected.add("conditions.jsonl")
    return expected


def verify_files(lab, meta):
    for key, path in (
        ("tests", "tests"),
        ("tools", "tools"),
        ("source", "run/frontend/src"),
        ("assets", "run/frontend/dist"),
        ("frontend", "run/frontend"),
    ):
        require(digest(lab / path) == meta[key], "Changed " + key)
    require((lab / "snapshot").read_text() == meta["snapshot"], "Changed snapshot")
    logs = log_digests(lab)
    require(logs.keys() == required_logs(meta), "Missing or unexpected log")
    cases = {}
    read_cases(lab, meta, cases)
    require(cases, "No detailed results")
    counts = [json.loads(line) for line in (lab / "assertions.jsonl").read_text().splitlines()]
    require(
        counts and all(type(n) is int and n > 0 for row in counts for n in row.values()),
        "Missing or invalid assertion observations",
    )
    return logs


def original(lab):
    raw = (lab / "run.json").read_text()
    meta = json.loads(raw)
    require(meta["suite"] == "history" and meta["exitCode"] == 1, "Expected full red history input")
    files = ordered(meta["files"])
    require(files in {FILES, ROW_FILES} and not meta["engineOverride"], "Unexpected scope")
    red, signature = (RED, TITLES) if files == FILES else (ROW_RED, ROW_TITLES)
    require(verify_files(lab, meta) == meta["logs"], "Changed parent evidence")
    titles = tap((lab / "output.log").read_text(), red)
    require(ordered(titles) == signature, "Unexpected full test list")
    require(not any(not (lab / "tests" / name).is_file() for name in meta["files"]), "Missing test file")
    return meta, {
        "kind": "partialReplay",
        "parent": checksum(raw),
        "reader": checksum(Path(__file__).read_text()),
        "original": digest(lab / "original"),
        "excluded": red,
        "selected": [s for s in titles if s not in red],
    }


def replay(parent, meta, selection):
    lab = Path(tempfile.mkdtemp(prefix="fe11-replay-", dir=parent.parent))
    print(lab.name, flush=True)
    for path in ("original", "run", "tests", "tools"):
        shutil.copytree(parent / path, lab / path, symlinks=True, ignore=shutil.ignore_patterns(".vite"))
    shutil.copyfile(parent / "snapshot", lab / "snapshot")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("RC_", "CODEX_RC_", "PLAYWRIGHT_"))}
    env.update(RC_INVENTORY_LAB=str(lab), RC_ASSERT_DIR=str(lab), PLAYWRIGHT_BROWSER=meta["engine"])
    env["NODE_OPTIONS"] = " ".join(
        "--import=" + (lab / "tools" / name).as_uri() for name in ("observe.mjs", "observe-async.mjs")
    )
    node = subprocess.check_output(["node", "--version"], text=True, env=env).strip()
    require(node == meta["node"], "Changed Node version")
    pattern = "^(?:" + "|".join(map(re.escape, selection["selected"])) + ")$"
    cmd = ["node", "--test", "--test-reporter=tap", f"--test-concurrency={meta['jobs']}"]
    cmd += ["--test-name-pattern=" + pattern] + [str(lab / "tests" / file) for file in meta["files"]]
    with (lab / "output.log").open("w") as log:
        subprocess.run(cmd, cwd=lab / "run", env=env, stdout=log, stderr=subprocess.STDOUT, check=True)
    evidence = {**selection, "logs": verify_files(lab, meta)}
    (lab / "partial.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2))
    return lab


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parent", type=Path)
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    parent = args.parent.resolve()
    meta, selection = original(parent)
    lab = args.verify or replay(parent, meta, selection)
    require(not (lab / "run.json").exists(), "A replay must stay separate from complete runs")
    evidence = json.loads((lab / "partial.json").read_text())
    require(evidence == {**selection, "logs": verify_files(lab, meta)}, "Changed replay manifest")
    require(selection["original"] == digest(lab / "original"), "Changed observer input")
    require(tap((lab / "output.log").read_text(), {}) == selection["selected"], "Changed selection")
    n = len(selection["selected"])
    total = n + len(selection["excluded"])
    print(f"Independent replay {n}/{n}. Parent remains {n}/{total}.")


if __name__ == "__main__":
    main()
