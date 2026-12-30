"""Classify only reviewed accessibility markers. Never include raw page text, selectors or failure messages."""

from collections import Counter
from functools import cache
from hashlib import sha256
import json
from math import isfinite
import re

from batch import BE, FE, INT, ROOT, git, require
from history_delta import MAIN
from paired import ENGINES

CANDIDATE = "7b73c57cfefd52cd07a0a1e485b2f6ae6a04360f"
REVIEWED = {
    "main": MAIN,
    FE: CANDIDATE,
    BE: "cae2643a52434faa51f41bb3566dc2fc7e86dab3",
    INT: "8ec1d1c8f1942dbeb08b129007a86b12f44f91e9",
}
DRIVER = "tests/workspace-accessibility.mjs"
CONTROLS = "tests/workspace/accessible-controls.mjs"
SHA = re.compile("[0-9a-f]{64}")
RULES = {"bypass", "color-contrast", "label-content-name-mismatch"}
SURVEYS = (
    "desktop-login desktop-session-list desktop-connections desktop-session-chat "
    "mobile-viewport-chat mobile-chat-uncovered desktop-chat-uncovered desktop-chat-dark "
    "mobile-chat-dark mobile-async-question"
).split()
MOBILE = ["mobile-navigation-drawer", "mobile-settings", "mobile-session-menu"]
LABELS = ["keyboardChoices", "spaceChoices", "panelApprovalFocus"]
TAIL = "terminalAndStatus historySearch delayedSettings unavailableHistorySearch narrowScan".split()


def reviewed(pins):
    require(pins == REVIEWED, "Review the frozen sources before changing the candidate")


@cache
def driver(group):
    require(group in ("A", "B"), "A or B required")
    web = "frontend" if group == "A" else "rust-frontend"
    raw = {p: git(ROOT, "show", f"{CANDIDATE}:{web}/{p}") for p in (DRIVER, CONTROLS, "package.json")}
    pkg = json.loads(raw["package.json"])
    require(pkg["scripts"]["test:accessibility"] == "node " + DRIVER, "Different Web task")
    surveys = SURVEYS + (MOBILE if group == "B" else [])
    labels = LABELS + (["panelSummaryFocus"] if group == "B" else []) + TAIL
    controls = raw[CONTROLS].decode().split("export async function checkAccessibleControls() {")[1]
    require(
        re.findall(r"await survey\(page, '([\w-]+)'\)", raw[DRIVER].decode()) == surveys
        and re.findall(r"^    \[(\w+)[,\]]", controls, re.M) == labels,
        "Review accessibility survey and marker lists",
    )
    return dict(
        header=[f"> {pkg['name']}@{pkg['version']} test:accessibility", "> node " + DRIVER],
        files={name: sha256(data).hexdigest() for name, data in raw.items()},
        surveys=surveys,
        markers=labels,
    )


def survey(row, name):
    require(
        set(row) == {"passes", "name", "incomplete", "violations"}
        and row["name"] == name
        and type(row["passes"]) is int
        and row["passes"] > 0
        and isinstance(row["violations"], list)
        and isinstance(row["incomplete"], list),
        "Review accessibility survey",
    )
    nodes = Counter()
    for item in row["incomplete"]:
        require(
            set(item) == {"id", "nodes"}
            and type(item["id"]) is str
            and type(item["nodes"]) is int
            and item["nodes"] >= 0,
            "Wrong incomplete item",
        )
        nodes[item["id"] if item["id"] in RULES else "other"] += item["nodes"]
    return dict(
        name=name,
        passes=row["passes"],
        violations=len(row["violations"]),
        incompleteRules=len(row["incomplete"]),
        incompleteNodes=dict(nodes),
    )


def parse(group, engine, text, code):
    """Keep only the verified prefix on a red run. Complete runs require every line in order."""
    require(engine in ENGINES and type(code) is int and code in (0, 1), "Unexpected Web execution")
    spec = driver(group)
    lines = [line for line in text.splitlines() if line]
    header = lines[:2] == spec["header"]
    reached, markers = [], []
    if header:
        for name, line in zip(spec["surveys"], lines[2:]):
            if code and not line.startswith('{"name":'):
                break
            reached.append(survey(json.loads(line), name))
        if len(reached) == len(spec["surveys"]):
            for name, line in zip(spec["markers"], lines[2 + len(reached) :]):
                if line != "Verified " + name:
                    break
                markers.append(name)
    if not code:
        require(
            header
            and len(reached) == len(spec["surveys"])
            and all(row["violations"] == 0 for row in reached)
            and markers == spec["markers"]
            and len(lines) == 2 + len(reached) + len(markers),
            "Incomplete or unexpected successful output",
        )
    stop = None
    if code:
        # Only a numeric source location from one of the two reviewed files may be published.
        hit = re.search(
            r"/tests/(workspace-accessibility|workspace/accessible-controls)\.mjs:([1-9]\d{0,3}):", text
        )
        if hit:
            stop = f"tests/{hit[1]}.mjs:{hit[2]}"
    return dict(
        header=header,
        surveys=reached,
        markers=markers,
        stop=stop,
        zoomSaveFocus=(
            "outside-script"
            if group == "A"
            else "chromium-only"
            if engine != "chromium"
            else "unconfirmed"
            if code
            else "completed"
        ),
    )


def common_row(item, engine):
    """Extract safe fields from load_results.py. These are the B-driver runs, even on A."""
    code, data = item["exit"], item["result"]
    require(
        type(code) is int
        and code in (0, 1)
        and item["fixture"] == driver("B")["files"][DRIVER]
        and SHA.fullmatch(item["log"])
        and type(item["seconds"]) in (int, float)
        and isfinite(item["seconds"])
        and 0 < item["seconds"] < 86400
        and type(data["surveys"]) is int
        and data["surveys"] == len(driver("B")["surveys"]) - code
        and type(data["violations"]) is int
        and data["violations"] == 0
        and isinstance(data["incompleteNodes"], dict)
        and set(data["incompleteNodes"]) <= RULES
        and all(type(v) is int and v >= 0 for v in data["incompleteNodes"].values())
        and (not code or engine == "chromium")
        and data.get("failure") == ("zoom-save-focus" if code else None),
        "Review common-driver result",
    )
    return dict(
        exit=code,
        surveys=data["surveys"],
        violations=0,
        incompleteNodes=data["incompleteNodes"],
        logSha256=item["log"],
        zoomSaveFocus="chromium-only" if engine != "chromium" else "timeout" if code else "completed",
    )


def crossover(raw, matrix):
    """Never infer INT-020 from a per-version A run. No cross evidence is a distinct state."""
    jobs = {f"{g}-accessible-{e}": (g, e) for g in "AB" for e in ENGINES}
    if raw is None:
        return {v: None for v in jobs.values()}
    data = json.loads(raw)
    require(
        data["batch"] == matrix["batch"]
        and data["harness"] == matrix["branches"][FE]["commit"]
        and data["web"] == {g: matrix["groups"][g]["frontendSha256"] for g in "AB"},
        "Different comparison batch, frontend or Web resources",
    )
    result = {v: {} for v in jobs.values()}
    required = set(jobs)
    for lane in ("first", "retest"):
        rows = {k: v for k, v in data[lane].items() if "-accessible-" in k}
        require(rows.keys() == required, "Incomplete or unrelated common-driver inputs")
        for name, item in rows.items():
            key = jobs[name]
            result[key][lane] = common_row(item, key[1])
        required = {k for k, row in rows.items() if row["exit"]}
    return result
