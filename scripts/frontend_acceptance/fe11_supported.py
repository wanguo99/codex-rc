"""Confirm the runnable titles of three specific browser runs, preserving all skips."""

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from fe11_history_replay import checksum, ordered, tap
from hits import read_run
from run_browser import digest, log_digests, require

KIND = "supportedTitles"
WORKSPACE = {
    "notifications: reuse the workspace opened from /central/": "",
    "notifications: reuse the workspace opened from /central/login": "",
    "session touch: swipe from avatar scrolls, hold text to reorder pinned accounts after returning": " Chromium CDP",
}
HISTORY = {
    "the prompt textarea resizes vertically within the dialog and a denied read can be retried": (
        " No native textarea resize in an unstyled control document"
    ),
}


def scope(meta):
    if (
        meta["suite"] == "workspace"
        and meta["files"] == ["workspace/notifications.mjs", "workspace/session-selection.mjs"]
        and meta["engine"] in {"webkit", "firefox"}
    ):
        return WORKSPACE, "d1466bb2c10fb9c1321d12bba09f5d4f061b468a3ea7fdf97f88643381f81325"
    require(
        meta["suite"] == "history"
        and meta["files"] == ["composer-prompts.test.mjs"]
        and meta["engine"] == "webkit",
        "Unknown skip scope",
    )
    return HISTORY, "84b097974edb105752dd09b26ff534a8bae091f4a3ffbe80e695f7f108d19cc6"


def supported(text, skipped, signature):
    names = re.findall(r"^# Subtest: (.*)$", text, re.M)
    results = re.findall(r"^ok (\d+) - (.*)$", text, re.M)
    expected = [
        (str(i), n + (" # SKIP" + skipped[n] if n in skipped else "")) for i, n in enumerate(names, 1)
    ]
    require(
        names
        and ordered(names) == signature
        and len(set(names)) == len(names)
        and skipped.keys() < set(names),
        "Unexpected title list",
    )
    require(results == expected and text.count("# SKIP") == len(skipped), "Changed skips")
    selected = [n for n in names if n not in skipped]
    summary = (
        f"1..{len(names)}\n# tests {len(names)}\n# suites 0\n# pass {len(selected)}\n"
        f"# fail 0\n# cancelled 0\n# skipped {len(skipped)}\n# todo 0\n"
    )
    require(
        summary in text
        and text.count("TAP version 13") == text.count("\n# tests ") == 1
        and not re.search(r"^\s*(?:not ok |Bail out!|ok .*# TODO)", text, re.M | re.I),
        "Incomplete parent TAP",
    )
    return selected


def original(parent):
    meta, counts = read_run(parent)
    require(meta["probes"] and not meta["engineOverride"] and counts, "Incomplete observations")
    require(not (parent / "partial.json").exists(), "Nested partial run")
    skipped, signature = scope(meta)
    require(bool(meta["cases"]) == (meta["suite"] == "history"), "Missing case groups")
    return meta, {
        "kind": KIND,
        "parent": checksum((parent / "run.json").read_text()),
        "reader": checksum(Path(__file__).read_text()),
        "original": digest(parent / "original"),
        "excluded": skipped,
        "selected": supported((parent / "output.log").read_text(), skipped, signature),
    }


def replay(parent):
    meta, selection = original(parent)
    lab = Path(tempfile.mkdtemp(prefix="supported-", dir=parent.parent))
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
    directory = lab / ("run/frontend/tests" if meta["suite"] == "workspace" else "tests")
    pattern = "^(?:" + "|".join(map(re.escape, selection["selected"])) + ")$"
    cmd = ["node", "--test", "--test-reporter=tap", f"--test-concurrency={meta['jobs']}"]
    cmd += ["--test-name-pattern=" + pattern] + [str(directory / file) for file in meta["files"]]
    with (lab / "output.log").open("w") as log:
        subprocess.run(cmd, cwd=lab / "run", env=env, stdout=log, stderr=subprocess.STDOUT, check=True)
    evidence = {**selection, "logs": log_digests(lab)}
    (lab / "partial.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2))
    return lab


def verify(parent, lab):
    meta, selection = original(parent)
    require(not (lab / "run.json").exists(), "Mixed full and partial run")
    evidence = json.loads((lab / "partial.json").read_text())
    require(evidence == {**selection, "logs": log_digests(lab)}, "Changed evidence")
    require(evidence["logs"].keys() == meta["logs"].keys(), "Incomplete logs")
    for path in ("original", "run/frontend", "tests", "tools"):
        require(digest(parent / path) == digest(lab / path), f"Changed {path}")
    require(
        (parent / "snapshot").read_text() == (lab / "snapshot").read_text() == meta["snapshot"],
        "Changed snapshot",
    )
    require(tap((lab / "output.log").read_text(), {}) == evidence["selected"], "Changed selection")
    counts = Counter()
    for row in map(json.loads, (lab / "assertions.jsonl").read_bytes().splitlines()):
        require(row and all(type(n) is int and n > 0 for n in row.values()), "Invalid counters")
        counts.update(row)
    require(counts, "No assertion results")
    return meta, evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parent", type=Path)
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    parent = args.parent.resolve()
    lab = args.verify or replay(parent)
    meta, result = verify(parent, lab)
    print(
        meta["suite"],
        meta["engine"],
        len(result["selected"]),
        "confirmed,",
        len(result["excluded"]),
        "still skipped",
    )


if __name__ == "__main__":
    main()
