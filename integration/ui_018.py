"""Exercise each frozen Web in isolated workspaces and a shared Python A -> B -> A session."""

import argparse
import json
import os
from pathlib import Path
import re
import sys

from batch import FE, ROOT, git, read_pins, require
from evidence import checked_group, context
from prepare_matrix import extract
from replay import Journal, interruptible
from rollup import tls_files
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from web_lab import run_browser, setup_web

ORIGINAL_SHARED = [
    "workspace/" + s + ".mjs"
    for s in (
        "accessible-controls",
        "task-progress",
        "service-updates",
        "interactions-settings",
        "prompt-library",
        "plan-mode",
    )
]
ACCESS = "workspace-accessibility.mjs"
READ = "workspace-read.mjs"
SHARED = [
    ACCESS
    if s.endswith("/accessible-controls.mjs")
    else READ
    if s.endswith("/interactions-settings.mjs")
    else s
    for s in ORIGINAL_SHARED
]
FOCUS = [
    "fe13/" + s + ".test.mjs"
    for s in (
        "plan-views",
        "update-workspace",
        "settings-focus",
        "interaction-focus",
        "layout-keyboard",
        "layout-viewport",
        "navigation-viewport",
        "plan-gesture",
        "plan-goals",
        "prompt-save",
    )
]
SUITES = {"shared": SHARED, "focus": FOCUS, "switch": [], "viewport": ["fe13/navigation-viewport.test.mjs"]}


def tap_totals(raw, code):
    stats = {}
    for k in ("tests", "pass", "fail", "skipped", "cancelled", "todo"):
        values = re.findall(rb"^# " + k.encode() + rb" (\d+)\s*$", raw, re.M)
        if len(values) != 1:
            return {"passed": False, "complete": False}
        stats[k] = int(values[0])
    complete = stats["tests"] == sum(stats[k] for k in ("pass", "fail", "skipped", "cancelled", "todo"))
    stats.update(
        complete=complete,
        passed=complete
        and code == 0
        and stats["pass"] > 0
        and not (stats["fail"] or stats["cancelled"] or stats["todo"] or stats["skipped"]),
    )
    return stats


def command(name, test):
    if name == ACCESS:
        return ["node", str(test)]
    if name == READ:
        return ["node", str(test), "--through", "interactions-settings"]
    return ["node", "--test", "--test-concurrency=1", str(test)]


def counts(raw, code, name="", group=""):
    if name in (ACCESS, READ):
        if name == ACCESS:
            expected = ["keyboardChoices", "spaceChoices", "panelApprovalFocus"]
            if group == "B":
                expected.append("panelSummaryFocus")
            expected += [
                "terminalAndStatus",
                "historySearch",
                "delayedSettings",
                "unavailableHistorySearch",
                "narrowScan",
            ]
            actual = re.findall(r"^Verified (.+)$", raw.decode(), re.M)
        else:
            expected = [
                "session-list",
                "shell",
                "catalog-chat",
                "preferences-commands",
                "interactions-settings",
            ]
            actual = re.findall(r"^PASS workspace phase: (.+) \(chromium\)$", raw.decode(), re.M)
            if raw.splitlines().count(b"PASS workspace through interactions-settings (chromium)") != 1:
                return {"passed": False, "complete": False}
        ok = actual == expected and code == 0
        return dict(passed=ok, complete=ok, actions=actual if ok else [])
    stats = tap_totals(raw, code)
    names = re.findall(rb"^ok [0-9]+ - (.+)$", raw, re.M)
    if stats["passed"] and (len(names) != stats["pass"] or any(n.endswith(b".mjs") for n in names)):
        return {"passed": False, "complete": False}
    return stats


def switch(root, browsers, pins, proofs):
    for group in "AB":
        src = root / group / "src"
        info = dict(
            group=group,
            backend=pins["main"],
            frontend=pins["main" if group == "A" else FE],
            backendTree=git(ROOT, "rev-parse", pins["main"] + ":backend").decode().strip(),
            **tls_files(src / "frontend/dist"),
        )
        (src / "fe13-source.json").write_text(json.dumps(info))
    extract(ROOT, pins[FE], root / "fixture", ("scripts/frontend_acceptance",))
    # Preserve the fixture's real listener, temporary SQLite, Service Worker and access checks.
    entry = "fixture/scripts/frontend_acceptance/fe13_web_switch.py"
    bootstrap = (
        "import sys,runpy; sys.path[:0]=['B/src/backend','B/src/scripts','fixture/scripts/frontend_acceptance']; runpy.run_path("
        + repr(entry)
        + ",run_name='__main__')"
    )
    proc = run_browser(
        root,
        browsers,
        root,
        "chromium",
        "switch",
        [sys.executable, "-EsB", "-c", bootstrap, "A/src", "B/src"],
    )
    log = root / "switch.log"
    steps = []
    for line in log.read_bytes().splitlines():
        if not line.startswith(b"{"):
            continue
        data = json.loads(line)
        group = data["group"]
        require(len(steps) < 3 and group == "ABA"[len(steps)], "Unexpected switch order")
        info = json.loads((root / group / "src/fe13-source.json").read_bytes())
        require(all(data[k] == v for k, v in info.items() if k != "backendTree"), "Changed serving identity")
        require(
            data["ok"] is True and data["step"] == len(steps) and re.fullmatch("[0-9.]+", data["version"]),
            "Unverified step",
        )
        steps.append(
            dict(group=group, web=proofs[group]["frontendSha256"], version=data["version"], step=len(steps))
        )
    return dict(
        exit=proc.returncode, log=digest(log), steps=steps, passed=proc.returncode == 0 and len(steps) == 3
    )


def run(matrix, output, browsers, suite):
    require(os.geteuid() and __debug__ and sys.prefix != sys.base_prefix, "Use a private unprivileged venv")
    require(
        output == output.resolve()
        and output.is_relative_to(ROOT / ".local")
        and not any(output.is_relative_to(p) for p in (matrix, browsers, Path(sys.prefix))),
        "Use private scratch space",
    )
    output.mkdir(mode=0o700)
    groups = "B" if suite in ("focus", "viewport") else "AB"
    keys = (
        [("AB", "switch", "chromium", "desktop")]
        if suite == "switch"
        else [(g, name, "chromium", "fixture") for g in groups for name in SUITES[suite]]
    )
    journal = Journal(output, keys)
    with interruptible():
        try:
            journal.save("running")
            pins = read_pins(ROOT / "integration/batches/018.json")
            src = context(matrix, pins)
            public = json.loads((ROOT / "docs/acceptance/018/matrix.json").read_bytes())
            require(src[0]["batch"] == public["batch"], "Wrong batch")
            journal.data.update(batch=public["batch"], pins=pins, driver=digest(Path(__file__)), suite=suite)
            proofs = {}
            for g in groups:
                journal.phase = "prepare-" + g
                journal.save("running")
                target, proof = checked_group(matrix, src, g)
                require(public["groups"][g] == proof, "Wrong product")
                proofs[g] = proof
                source, _ = setup_web(output / g, matrix, pins, target, g)
                if suite in ("focus", "viewport"):
                    # The component harness uses frontend/.vite/component-PID.
                    # Only this invocation's temporary /r is writable.
                    (source / "frontend/.vite").symlink_to("/r", target_is_directory=True)
                journal.data["groups"][g] = {k: proof[k] for k in ("run", "frontendSha256", "binarySha256")}
            journal.phase = "probe"
            journal.save("running")
            for key in keys:
                g, name, engine, _ = key
                journal.emit(key, "started")
                if suite == "switch":
                    row = switch(output, browsers, pins, proofs)
                else:
                    folder = output / g
                    source = folder / "src"
                    label = Path(name).stem
                    test = source / "frontend/tests" / name
                    result = run_browser(
                        source,
                        browsers,
                        folder,
                        engine,
                        label,
                        command(name, test),
                    )
                    log = folder / (label + ".log")
                    row = dict(
                        exit=result.returncode,
                        log=digest(log),
                        test=digest(test),
                        **counts(log.read_bytes(), result.returncode, name, g),
                    )
                for group in g:
                    require(
                        manifest(output / group / "src/frontend/dist")["sha256"]
                        == proofs[group]["frontendSha256"],
                        "Changed web",
                    )
                journal.emit(key, "passed" if row.pop("passed") else "failed", **row)
        except BaseException as exc:
            journal.data["exception"] = type(exc).__name__
            journal.failed = True
            journal.finish(isinstance(exc, KeyboardInterrupt))
            raise
        journal.phase = "complete"
        journal.finish()
    return int(journal.failed)


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("suite", choices=SUITES)
    cli.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    args = cli.parse_args()
    sys.exit(
        run(
            args.matrix.resolve(strict=True),
            args.output.absolute(),
            args.browsers.resolve(strict=True),
            args.suite,
        )
    )
