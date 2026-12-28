"""Replay only independently named W19 history tests, preserving the red parent run."""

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
    n = len(titles)
    summary = f"1..{n}\n# tests {n}\n# suites 0\n# pass {n - len(bad)}\n# fail {len(bad)}\n"
    require(summary + "# cancelled 0\n# skipped 0\n# todo 0\n" in text, "Incomplete TAP")
    return titles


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
    require(len(logs) == 5, "Missing log")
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
    require(ordered(meta["files"]) == FILES and not meta["engineOverride"], "Unexpected scope")
    require(verify_files(lab, meta) == meta["logs"], "Changed parent evidence")
    titles = tap((lab / "output.log").read_text(), RED)
    require(ordered(titles) == TITLES, "Unexpected full test list")
    require(not any(not (lab / "tests" / name).is_file() for name in meta["files"]), "Missing test file")
    return meta, {
        "kind": "partialReplay",
        "parent": checksum(raw),
        "reader": checksum(Path(__file__).read_text()),
        "original": digest(lab / "original"),
        "excluded": RED,
        "selected": [s for s in titles if s not in RED],
    }


def replay(parent, meta, selection):
    lab = Path(tempfile.mkdtemp(prefix="w19-replay-", dir=parent.parent))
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
    print("W19 partial replay 179/179. Parent remains 179/183.")


if __name__ == "__main__":
    main()
