"""019 Web checks. Revalidate sealed service and Node evidence before publishing safe summaries."""

import argparse
from collections import Counter
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import re

from batch import ROOT, git, read_pins, require
from evidence import checked_group, context
import replay_evidence as evidence
import replay_trace
import replay_refresh
import rollup
from scripts.build.common import digest
import target_019_web as ui
import target_019_web_controls as controls
import target_019_web_domain as domain
import target_019_web_goal as goal
import target_019_web_pair as pair
import target_019_web_receipt as localized
import target_019_web_scroll as scroll
import target_019_web_paging as paging
import target_019_web_depth as depth
import target_019_web_077 as extra
import target_019_web_takeover as takeover

PUBLIC = ROOT / "docs/acceptance/019/matrix.json"
# Record tool hashes per attempt. Recheck the same raw bytes with both readers.
# No blank, rank or W20-057/066 scenario is selected in this verification.
OBSERVED = {
    "replay.py": {
        "c33f835506accfacedca1b853071e27eca9fc36f6af9dd2e2dbc3974fd787768",
        "df77778283606c8a70b67697c6a9c6d4f6b5438485a8c3dc75a416e516e09211",
        "ca75fe283ef748096337e3015e086ba4e075132325ebf841d801ebf0cb28ed60",
    },
    "replay_refresh.py": {
        "aff88335485fa181677069d6642dd11d3fdc5113ef3863e943df9981cb966e90",
        "0456488f1415d1f9cadfb4efc07f80d64fe40c79fe2f1f73a8b75a76940c507e",
        "1e31193a725f627509b45ff6a1a2e3837722609de6c9a02ba16c96679a37a724",
    },
    "paired.py": {
        "21ae5a889f027e8c7efad71b84787b1325114c6fd1cdbc75f2c445d1aab8de7e",
        "967eb7b86073328301f3bdb4101f3b7864374176bb88db7a77ac92252b094b21",
    },
    "rollup.py": {
        "3201927dd00dba92f9e4cd07dbe423724cf73912d0dec33ae4fcce4265759ee7",
        "ac9c115035cb64a30059086e2ad86740a3cdf3f51e1d587d5516105cad8eb575",
    },
}
PAGING = ("scroll", "isolated", "visible", "depth", "extra", "takeover")
PROFILES = (
    pair.PROFILES
    | goal.PROFILES
    | {"localized": ["goal-receipt"]}
    | {profile: ["history"] for profile in PAGING}
)
DRIVERS = {
    **dict.fromkeys(pair.PROFILES, pair),
    **dict.fromkeys(goal.PROFILES, goal),
    "localized": localized,
    "scroll": scroll,
    "isolated": paging,
    "visible": paging,
    "depth": depth,
    "extra": extra,
    "takeover": takeover,
}
ROUTES = {
    "history": {"H080"},
    "goal-usage": {"H088", "H086", "H089"},
    "goal-receipt": {"H088", "H089", "H068"},
    "registry-links": {"H027"},
    "registry-links-unavailable": {"H027"},
    "registry-deadline": {"H026", "H023"},
    "registry-invitations": {"H018"},
    "registry-recovery": {"H018"},
    "clients": set(),
}


def sequence(events, case):
    wanted = {e[3] for e in events if e[2] == "request" and e[4] in ROUTES[case]}
    return [e for e in events if e[2] in ("request", "response", "failed") and e[3] in wanted]


def check_transport(profile, case, events):
    if case == "clients":
        return
    requests = {e[3]: e[4] for e in events if e[2] == "request"}
    received = {e[3]: e[4] for e in events if e[2] == "response"}
    failed = {e[3] for e in events if e[2] == "failed"}

    def codes(route):
        return [received.get(key) for key, r in requests.items() if r == route]

    if case == "history":
        # Only the fixture checks cursors. Background reads can target the same HTTP route.
        require(503 in codes("H080") and codes("H080")[-1] == 200, "Missing paging rejection or recovery")
    if case == "goal-usage":
        require(
            not codes("H089") and 403 in codes("H086") and 403 in codes("H088") and codes("H088")[-1] == 200,
            "Missing read or unexpected write",
        )
    if case == "goal-receipt":
        require(codes("H089") == [200] * 6, "Unexpected number of goal submissions")
    if profile in ("rate", "identity"):
        require(
            bool(codes("H027")) and codes("H027").count(429) == (4 if profile == "rate" else 0),
            "Wrong identity condition",
        )
    if profile == "network":
        require(
            codes("H018") == [None, 200] * len(pair.DELAYS[case])
            and {i for i in requests if i not in received} == failed,
            "Wrong failure and explicit retry order",
        )
    if profile == "deadline":
        if case == "registry-deadline":
            require(codes("H026") == [201] and codes("H023") == [200] * 5, "Wrong recovery exchanges")
        else:
            require(codes("H018").count(200) >= len(pair.DELAYS[case]), "No accepted ticket reply")


def paired(folder, profile, group, pins, source, proofs):
    record, rows = evidence.collect(folder, pins, source, proofs)
    require(
        group in "AC" if profile in (*pair.PROFILES, *PAGING) else group in "ABCD",
        "Unexpected product profile",
    )
    # Re-evaluate each raw result with both readers, including the runs before refresh counters.
    base = next(file for file in (folder / "results.jsonl", folder / "base-results.jsonl") if file.exists())
    proof, tls = proofs[group]
    for item in map(json.loads, base.read_text().splitlines()):
        key = "-".join(item[name] for name in evidence.replay.FIELDS)
        raw = (folder / "private" / (key + ".out")).read_bytes()
        values = item, raw, tls, record["batch"], proof
        require(rollup.verify(*values) == replay_refresh.verify(*values), "Changed baseline verdict")
    driver = DRIVERS[profile]
    path = Path(driver.__file__)
    require(record["tools"][path.name] == digest(path), "Changed paired runner")
    views = list(dict.fromkeys(r["view"] for r in rows))
    engines = list(dict.fromkeys(r["engine"] for r in rows))
    keys = list(product([group], ["clients", *PROFILES[profile]], engines, views))
    require(keys == [tuple(r[k] for k in evidence.replay.FIELDS) for r in rows], "Unexpected paired input")
    for row, key in zip(rows, keys, strict=True):
        ok = row["state"] == "passed"
        require(not ok or ("trace" in row and "raw" in row), "Missing evidence")
        if "trace" in row:
            path = folder / "private" / ("-".join(key) + ".trace")
            events = replay_trace.check(json.loads(path.read_bytes()), successful=ok)
            row["sequence"] = sequence(events, row["case"])
            if row["case"] == "history":
                row["frames"] = [e[0] for e in events if e[2] == "framereceived"]
                wrapper = path.with_suffix(".err")
                stderr = wrapper.read_text()
                row["wrapper"] = digest(wrapper)
                if "assert len(self.attempts) == 3" in stderr and "AssertionError" in stderr:
                    require(not ok, "Native rejection presented as success")
                    row["nativeCountMismatch"] = True
                if profile in ("depth", "extra", "takeover"):
                    native = [
                        list(map(int, x))
                        for x in re.findall(r"^INT019_NATIVE (\d+) (\d+) (\d+)$", stderr, re.M)
                    ]
                    require([r[0] for r in native] == list(range(1, len(native) + 1)), "Missing peer event")
                    expected = (
                        [[1, 1, 2], [2, 2, 2], [3, 2, 2], [4, 2, 2]]
                        if profile == "takeover"
                        else [[1, 1, 2], [2, 1, 2], [3, 1, 2]]
                    )
                    require(not ok or native == expected, "Unproven native depths")
                    row["native"] = native
            if ok:
                check_transport(profile, row["case"], row["sequence"])
        if "raw" in row:
            path = folder / "private" / ("-".join(key) + ".out")
            raw = json.loads(path.read_bytes()) if path.stat().st_size else {}
            timers = raw.get("accountDeadlines", [])
            require(type(timers) is list and all(map(pair.valid_timer, timers)), "Unexpected deadline")
            if timers:
                row["timerMs"] = [t["elapsed"] for t in timers]
            if ok:
                require(driver.verify(profile, row, raw), "Unproven extra checks")
    return record, rows


def ui_inputs(profile):
    if profile == "web":
        return ui, ui.inputs(list(ui.web_lab.ENGINES)), ui.outcome
    if profile in domain.MODES:
        return (
            domain,
            [("A", controls.SESSION, "node", "domain")],
            domain.full_outcome if profile == "full" else ui.outcome,
        )
    require(profile in controls.MODES, "Unknown UI profile")
    if profile == "wall":
        name = controls.ACTIVE
        parse = controls.bound(ui.outcome, SUITES={name: ui.SUITES[name][-1:]})
        return controls, [("A", name, "chromium", "mixed")], parse
    return controls, [("A", controls.SESSION, "node", "domain")], ui.outcome


def ui_result(folder, profile, entry, parse, pins):
    name = entry["case"]
    text = git(ROOT, "show", pins["main"] + ":" + ui.command(name)[-1]).decode()
    if profile == "import":
        text = domain.move_import(text)
    if profile == "wall":
        text = controls.wall_clock(text)
    log = folder / (name + "-" + entry["engine"] + ".log")
    require(
        digest(log) == entry["logSha256"] and sha256(text.encode()).hexdigest() == entry["script"],
        "Changed UI evidence",
    )
    content = log.read_text()
    code = entry["exit"]
    require(type(code) is int, "Wrong UI exit")
    fields = dict(log=entry["logSha256"], source=entry["script"], exit=code)
    try:
        counts = parse(name, content, code)
    except ValueError:
        require(
            entry["state"] == "invalid-report"
            and code != 0
            and name == controls.SESSION
            and "Vite module runner has been closed." in content
            and "\n1..0\n" in content
            and ui.SUITES[name][0] not in content,
            "Unclassified domain failure",
        )
        fields.update(stage="vite-before-registration", executed=0)
    else:
        require(
            entry["state"] == ("failed" if code else "passed") and counts == entry["tap"],
            "UI status disagreement",
        )
        fields.update(tap=counts)
        if profile == "wall" and not code:
            match = re.findall(r"^# INT031\.elapsed ([0-9]+)$", content, re.M)
            require(len(match) == 1 and int(match[0]) >= 21000, "Incomplete real observation")
            fields["elapsedMs"] = int(match[0])
    return fields


def browser(folder, profile, pins, source, proof):
    driver, keys, parse = ui_inputs(profile)
    run = json.loads((folder / "run.json").read_bytes())
    path = Path(driver.__file__)
    require(
        run["pins"] == pins
        and run["batch"] == source[0]["batch"]
        and run["groups"] == {"A": {"run": proof["run"], "web": proof["frontendSha256"]}}
        and run["serviceStarted"] is False,
        "Wrong Web proof",
    )
    require(
        re.fullmatch("[0-9a-f]{32}", run["attempt"])
        and [tuple(k) for k in run["inputs"]] == keys
        and run["runner"] == digest(path),
        "Wrong UI input",
    )
    require(
        profile == "web" or (run["control"] == profile and run["sharedRunner"] == digest(Path(ui.__file__))),
        "Wrong control",
    )
    journal = folder / "attempts.jsonl"
    entries = list(map(json.loads, journal.read_text().splitlines()))
    require(len(entries) == 2 * len(keys), "Incomplete UI journal")
    rows = []
    for key, begin, end in zip(keys, entries[::2], entries[1::2], strict=True):
        require(
            begin["state"] == "started"
            and all(
                e["attempt"] == run["attempt"] and tuple(e[k] for k in evidence.replay.FIELDS) == key
                for e in (begin, end)
            ),
            "Broken UI order",
        )
        rows.append(
            dict(
                attempt=run["attempt"],
                state=end["state"],
                **dict(zip(evidence.replay.FIELDS, key, strict=True)),
                **ui_result(folder, profile, end, parse, pins),
            )
        )
    failed = any(r["state"] != "passed" for r in rows)
    require(run["state"] == ("failed" if failed else "finished"), "Wrong UI result")
    return dict(
        attempt=run["attempt"],
        count=len(rows),
        tools={path.name: digest(path)},
        source=digest(folder / "run.json"),
        journal=digest(journal),
        state=run["state"],
    ), rows


def export(matrix, folders):
    require(digest(ui.PINS) == ui.PINS_SHA, "Wrong batch")
    pins = read_pins(ui.PINS)
    source = context(matrix, pins)
    public = json.loads(PUBLIC.read_bytes())
    require(
        public["batch"] == source[0]["batch"]
        and {k: v["commit"] for k, v in public["branches"].items()} == pins,
        "Wrong public batch",
    )
    proofs = {}
    for group in "ABCD":
        target, proof = checked_group(matrix, source, group)
        require(
            all(proof[k] == public["groups"][group][k] for k in evidence.PROOF), "Public receipt mismatch"
        )
        proofs[group] = proof, rollup.tls_files(target / "frontend/dist")
    data = {"ui": [], "paired": [], "contrast": [], "paging": []}
    info = dict(batch=public["batch"], matrix=digest(PUBLIC), pins=pins, tools={}, attempts={}, files={})
    for folder in folders:
        label = folder.name
        require(
            re.fullmatch("[a-z]+-[abcd](?:-[0-9]+)?", label) and label not in info["attempts"],
            "Bad run label",
        )
        profile, g, *_ = label.split("-")
        group = g.upper()
        if profile in PROFILES:
            record, rows = paired(folder, profile, group, pins, source, proofs)
            bucket = (
                "paging"
                if profile in PAGING
                else "contrast"
                if profile in ("scope", "localized")
                else "paired"
            )
        else:
            require(group == "A", "Original UI only")
            record, rows = browser(folder, profile, pins, source, proofs[group][0])
            bucket = "ui"
        require(
            record["attempt"] not in {a["attempt"] for a in info["attempts"].values()}, "Repeated attempt"
        )
        for file, sha in record.pop("tools").items():
            if file in OBSERVED:
                require(
                    sha in OBSERVED[file]
                    and all(
                        not r["case"].startswith("blank-") and "W20-057/066" not in r.get("checks", [])
                        for r in rows
                    ),
                    "Changed tool scope",
                )
                record.setdefault("tools", {})[file] = sha
            else:
                require(info["tools"].setdefault(file, sha) == sha, "Mixed tool revisions")
        output = data[bucket]
        record.update(
            group=group,
            profile=profile,
            run=proofs[group][0]["run"],
            file=f"web-{bucket}.jsonl",
            first=len(output) + 1,
            last=len(output) + len(rows),
            status=Counter(r["state"] for r in rows),
        )
        info["attempts"][label] = record
        output.extend(rows)
    files = {}
    for bucket, rows in data.items():
        if not rows:
            continue
        name = f"web-{bucket}.jsonl"
        content = "".join(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n" for row in rows)
        info["files"][name] = dict(
            count=len(rows),
            status=Counter(r["state"] for r in rows),
            sha256=sha256(content.encode()).hexdigest(),
        )
        files[name] = content
    files["web-runs.json"] = json.dumps(info, sort_keys=True, indent=2) + "\n"
    return files


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("folders", nargs="+", type=Path)
    args = cli.parse_args()
    files = export(args.matrix.resolve(strict=True), args.folders)
    args.output.mkdir(mode=0o700)
    for name, text in files.items():
        with (args.output / name).open("x") as handle:
            handle.write(text)
        print(name, len(text.splitlines()))
