"""Observe DOM events on a separate, marked export. Never promote them to assertions."""

from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import sys

from contracts import TOOLS, read, require
from ledger import digest, dumps
from proof import SUITES, directory
from snapshot import BASE, BOOK, check_area
from stamps import stamp

SUITE_NAMES = ("workspace", "browser", "operations", "extra")
DISABLED = {
    "EnvironmentEnrollment.465": ["W05-057"],
    "RecoveryQuestionFields.11": ["W03-026", "W03-111"],
    "ModelPermissionsDialog.154": ["W20-144"],
    "ModelPermissionsDialog.164": ["W20-154"],
}
KEYS = {"up", "down", "left", "right", "home", "end", "enter", "tab", "esc", "space"}
TOUCH = ["touchstart", "touchmove", "touchend", "touchcancel"]
BACKDROP = ["pointerdown", "pointerup", "pointercancel", "click"]
OUTPUT = "control-evidence.jsonl"


def expected(label, kind, rule):
    """Use the DOM change event for Vue checkbox, radio and select directives."""
    parts = rule.split("=", 1)[0].removeprefix("@").split(".")
    if kind == "v-model":
        return [
            "change"
            if label.split()[0] == "select" or label.startswith(("input checkbox", "input radio"))
            else "input"
        ]
    event = parts[0]
    if event == "v-on":
        if rule in ('v-on="pullEvents"', 'v-on="railSwipe"', 'v-on="swipe"'):
            return TOUCH
        require(rule in ('v-on="backdropEvents"', 'v-on="scale === 1 ? backdrop : {}"'), rule)
        return BACKDROP
    if event in ("keydown", "keyup"):
        mods = KEYS.intersection(parts[1:])
        if mods:
            [key] = mods
            return [event + "." + ("escape" if key == "esc" else key)]
    return [event]


def templates(scan):
    controls = {}
    relay = 0
    for path, meta in scan["catalog"].items():
        if not path.endswith(".vue"):
            continue
        for a, b, kind, label, _ in meta["hits"]:
            if kind != "entry":
                continue
            name = f"{Path(path).stem}.{a}"
            require(name not in controls, name)
            controls[name] = dict(
                site=name, source=f"frontend/{path}:{a}-{b}", tag=label.split()[0], bindings=[]
            )
        for lo, hi, kind, rule in meta["nodes"]:
            if kind not in ("v-on", "v-model"):
                continue
            [site] = [s for s in meta["hits"] if s[0] <= lo and hi <= s[1]]
            a, b, tag, label, _ = site
            if tag == "relay":
                relay += 1
                continue
            item = controls[f"{Path(path).stem}.{a}"]
            item["bindings"].append([lo, hi, rule.split("=", 1)[0], expected(label, kind, rule)])
    counted = sum(len(c["bindings"]) for c in controls.values())
    require(
        len(controls) == 631
        and counted == 619
        and relay == 212
        and counted + relay == scan["counts"]["v-model"] + scan["counts"]["v-on"],
        "Vue template counts changed",
    )
    for name, c in controls.items():
        tag = c["tag"]
        events = {event for *_, names in c["bindings"] for event in names}
        if name in DISABLED:
            require(tag == "option" and not events, name)
            c["disabled"] = DISABLED[name]
            primary = ["mounted"]
        elif tag in ("button", "summary", "a"):
            primary = ["click"]
        elif tag == "form":
            primary = ["submit"]
        elif tag == "option":
            primary = ["chosen"]
        elif tag == "select":
            primary = ["change"]
        elif tag == "textarea" and not events:
            primary = ["focus", "click", "copy"]
        else:
            primary = sorted(events)
        require(primary, name)
        c["primary"] = primary
    return controls


def read_log(lab, provisional=False):
    marker = lab / "observation-only"
    require(marker.is_file() and not marker.is_symlink(), "Use a separate marked build")
    require(marker.read_text().strip() == metadata()["probe"], "Changed control probe")
    rows = defaultdict(lambda: defaultdict(set))
    passed = {}
    for line in (lab / "logs/observations.tsv").read_text().splitlines():
        suite, name, event = line.split("\t")
        require(re.fullmatch("[a-z0-9:-]+", suite) and re.fullmatch(r"[A-Za-z][A-Za-z0-9]*\.\d+", name), name)
        require(re.fullmatch("[a-z][a-z.-]{0,30}", event), event)
        if suite not in passed:
            log = lab / "logs" / (suite + ".log")
            passed[suite] = log.is_file() and log.read_text().strip().endswith("PASS " + suite)
        if provisional or passed[suite]:
            rows[name][event].add(suite)
    return rows, passed


def collect(lab, scan, strict=True, provisional=False):
    rows, passed = read_log(lab, provisional)
    if strict:
        require(not provisional and set(passed) == set(SUITE_NAMES) and all(passed.values()), passed)
        # Do not mix events left behind by an earlier failed attempt with a rerun.
        require(
            set((lab / "coverage").iterdir()) == {directory(lab, s) for s in SUITE_NAMES},
            "Observation evidence requires a dedicated run, one attempt per suite",
        )
        for suite in SUITE_NAMES:
            current = directory(lab, suite)
            require((current / "source").read_text().strip() == stamp(suite), ("Changed inputs", suite))
            log = (lab / "logs" / (suite + ".log")).read_text()
            count = SUITES[suite][0]
            if count != 0:
                for field, number in (
                    ("pass", count),
                    ("tests", count),
                    ("skipped", 0),
                    ("fail", 0),
                    ("todo", 0),
                    ("cancelled", 0),
                ):
                    found = re.findall(r"^# " + field + r" (\d+)$", log, re.M)
                    require(
                        len(found) == 1
                        and (int(found[0]) == number if number is not None else int(found[0]) > 0),
                        (suite, field, found, number),
                    )
    result = [metadata()]
    sites = templates(scan)
    valid = {
        f"{Path(p).stem}.{s[0]}"
        for p, v in scan["catalog"].items()
        if p.endswith(".vue")
        for s in v["hits"]
        if s[2] != "relay"
    }
    require(set(rows) <= valid, ("Unrecognized observation", sorted(rows.keys() - valid)))
    for name, item in sites.items():
        expected = set(item["primary"]) | {event for *_, events in item["bindings"] for event in events}
        observed = {key: sorted(v) for key, v in sorted(rows[name].items()) if key in expected}
        if "disabled" in item:
            require(
                not {"available", "chosen"}.intersection(rows[name]), ("Unexpected enabled placeholder", name)
            )
        result.append(dict(**item, observed=observed))
    return result


def metadata():
    return dict(
        record="observation",
        base=BASE,
        probe=digest((TOOLS / "probe.mjs").read_bytes()),
        suites={k: stamp(k) for k in SUITE_NAMES},
    )


def validate(scan, raw, entries=None):
    require(raw and raw[0] == metadata(), "Missing or stale observation metadata")
    templates_by_id = templates(scan)
    require(len(raw) == len(templates_by_id) + 1, "Missing template observations")
    used = set()
    missed = []
    phases = 0
    for template, row in zip(templates_by_id.values(), raw[1:], strict=True):
        observed = row["observed"]
        require(row == dict(**template, observed=observed), ("Observation coordinates", row["site"]))
        needed = {e for *_, values in row["bindings"] for e in values}
        phases += sum(len(values) for *_, values in row["bindings"])
        allowed = set(row["primary"]) | needed
        require(observed.keys() <= allowed, row["site"])
        if not observed.keys() & set(row["primary"]) or needed - observed.keys():
            missed.append((row["site"], sorted(allowed - observed.keys())))
        for witnesses in observed.values():
            require(
                witnesses and witnesses == sorted(set(witnesses)) and set(witnesses) <= set(SUITE_NAMES),
                row["site"],
            )
            used.update(witnesses)
        if entries is not None and "disabled" in row:
            path, start = row["source"].split(":")
            start = int(start.split("-")[0])
            for key in row["disabled"]:
                entry = entries[key]
                require(
                    any(
                        ref.startswith(path + ":")
                        and int(ref.split(":")[1].split("-")[0])
                        <= start
                        <= int(ref.split(":")[1].split("-")[-1])
                        for ref in entry["sources"]
                    ),
                    key,
                )
                require(entry["verification"]["status"] == "断言通过", key)
    require(not missed, ("Missing DOM event", missed))
    require(used == set(SUITE_NAMES) and phases == 667, ("Missing observation suite or phase", used, phases))
    native = sum(len(row["bindings"]) for row in templates_by_id.values())
    total = scan["counts"]["v-model"] + scan["counts"]["v-on"]
    return dict(
        sites=len(templates_by_id), disabled=len(DISABLED), phases=phases, native=native, relay=total - native
    )


def save_or_compare(lab, write=False):
    scan = read(lab / "scan.json")
    current = collect(lab, scan)
    print(dumps(validate(scan, current)))
    path = BOOK / OUTPUT
    if write:
        require(path.resolve() == path and (not path.exists() or path.stat().st_nlink == 1), path)
        path.write_text("".join(dumps(r) + "\n" for r in current))
    else:
        # Suite attribution may vary. Require full coverage of the same elements and directives.
        previous = [json.loads(line) for line in path.read_text().splitlines()]
        require(validate(scan, previous) == validate(scan, current), "Observed event counts changed")


def report(lab, provisional=False):
    rows = collect(lab, read(lab / "scan.json"), strict=False, provisional=provisional)[1:]
    (lab / "observations.jsonl").write_text("".join(dumps(item) + "\n" for item in rows))
    counts = Counter()
    for item in rows:
        events = item["observed"].keys()
        missing = {e for *_, values in item["bindings"] for e in values} - events
        if not events & set(item["primary"]) or missing:
            print(item["site"], item["tag"], ",".join(sorted(missing or set(item["primary"]))), sep="\t")
            counts["incomplete"] += 1
        elif item.get("disabled"):
            counts["disabled"] += 1
        else:
            counts["event"] += 1
    print(dict(counts), file=sys.stderr)


if __name__ == "__main__":
    report(check_area(sys.argv[1]), "--provisional" in sys.argv)
