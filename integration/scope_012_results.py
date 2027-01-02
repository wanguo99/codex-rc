"""Recompute 012 B scope/upload pairs and independent B/D destination controls. No raw messages."""

import argparse
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import require
from baseline_profiles import ENGINES
from frontend_increment import RECORDS, reviewed
import scope_012 as lab
from scripts.build.common import digest, read
import upload_destination_extra_results as dest
import upload_destination_results as direct

BOOKS = {"upload-destination": ("directory",), "scope-and-upload": ("scope", "select", "offer")}
GOAL = "fe13_goal_scope_pair"
UPLOAD = "fe13_upload_catalog_pair"


def goal_checks(action, case):
    plan = ("FE8.H088.plan", "task_fixture_pair", 90)
    goal = ("FE8.H088.goal", "task_fixture_pair", 90)
    steps = [
        ("FE13.goalScope.targets", GOAL, 106),
        plan,
        goal,
        ("FE13.goalScope.edit", GOAL, 171),
        ("FE13.goalScope.denied", GOAL, 184),
        ("W19-022", GOAL, 195),
    ]
    if case == "summary":
        steps.append(("FE13.goalScope.summary", GOAL, 224))
    steps.extend([plan, goal, ("FE13.goalScope.peer", GOAL, 237), ("FE13.goalScope.restored", GOAL, 257)])
    if action == "preview":
        steps.extend([plan, goal, ("FE13.goalScope.preview", GOAL, 265)])
    else:
        steps.extend([goal, ("FE13.goalScope.details", GOAL, 278)])
    steps.append(("FE13.goalScope.readOnly", GOAL, 291))
    return steps


def upload_checks(action, case):
    published = case in ("changed", "stable")
    late = case in ("late", "late-same", "late-batch")
    checks = []
    if action != "picker":
        checks.append(("FE13.offer", 136))
    if action == "list":
        checks.append(("W16-237", 145))
    if not published and action != "picker":
        checks.append(("FE13.unchanged", 204))
    if published or late:
        checks.append(("FE13.held", 174))
    if published:
        checks.append(("FE13.published", 247))
    checks.append(("FE13.upload.trace", 309))
    if case == "late-batch":
        checks.append(("FE13.upload.first", 325))
    elif published or late:
        checks.append(("FE13.upload.waiting", 330))
    if case.startswith("transit"):
        checks.append(("FE13.upload.dispatched", 332))
        checks.append(("FE13.upload.transit", 338) if case == "transit" else ("FE13.upload.transitSame", 344))
    elif case == "changed":
        checks.append(("W16-179" if action == "overflow" else "FE13.upload." + action, 351))
    elif case in ("silent", "native", "late-batch", "late"):
        checks.append(
            {
                "silent": ("FE13.upload.silent", 361),
                "native": ("FE13.upload.nativeConflict", 370),
                "late-batch": ("FE13.upload.second", 376),
                "late": ("FE13.upload.late", 386),
            }[case]
        )
    else:
        code = {
            "list": "W16-238",
            "picker": "W16-163" if case == "batch" else "W16-162",
            "overflow": "W16-178",
            "confirmed": "W16-178",
        }
        checks.extend([(code[action], 396), ("FE13.upload.preflight", 406)])
    return [("FE8.status.scope", "status_controls_pair", 106)] + [(k, UPLOAD, n) for k, n in checks]


def expected(lane, label):
    require(lane != "directory" and label in lab.profiles(lane), "Not a Python Web pair")
    _, _, _, action, case = label.split("-", 4)
    steps = (goal_checks if lane == "scope" else upload_checks)(action, case)
    return [*steps, ("FE3.account.scope", "registry_fixture", 75)]


def trace(scope):
    match = re.fullmatch(
        r"请求 ([A-Za-z0-9/]*)，H086 目录 ([原新无/]+)，延迟交付前上传 (\d+)，H101 回执 ([0-9无/]+)", scope
    )
    require(match, "Unexpected upload trace")
    calls = match[1].split("/") if match[1] else []
    paths = [] if match[2] == "无" else match[2].split("/")
    codes = [] if match[4] == "无" else [int(v) for v in match[4].split("/")]
    require(
        set(calls) <= {"H086", "operations", "H101"}
        and set(paths) <= {"原", "新"}
        and calls.count("H086") == len(paths)
        and calls.count("H101") == len(codes)
        and all(100 <= n < 600 for n in codes)
        and int(match[3]) <= len(codes),
        "Unmatched request and response",
    )
    return dict(
        calls=calls,
        directories=[{"原": "old", "新": "new"}[p] for p in paths],
        early=int(match[3]),
        statuses=codes,
    )


def verify_upload(case, files, ready, traffic):
    expected = {"stable": 1, "same": 1, "late-same": 1, "transit-same": 1, "batch": 2, "late-batch": 1}.get(
        case, 0
    )
    require(
        files == dict(original=expected, replacement=0, complete=expected, extra=0, turns=0),
        "Wrong directory or count",
    )
    require(ready is (None if case in ("changed", "stable") else case != "native"), "Wrong cache condition")
    codes = [409] if case in ("native", "transit") else [201] * expected
    require(
        traffic["statuses"] == codes and traffic["early"] == int(case == "late-batch"), "Wrong HTTP evidence"
    )
    if case in ("silent", "late", "late-batch", "native"):
        require(
            traffic["calls"]
            == {
                "silent": ["H086"],
                "late": ["H086"],
                "late-batch": ["H086", "H101", "H086"],
                "native": ["H086", "H101"],
            }[case],
            "Wrong preflight sequence",
        )
    elif case in ("stable", "same", "batch", "late-same"):
        calls = traffic["calls"]
        if case == "stable":
            require(sorted(calls[:2]) == ["H086", "operations"], "Missing publication read")
            calls = calls[2:]
        require(calls == ["H086", "H101"] * expected, "Unexpected per-file check")
    elif case in ("transit", "transit-same"):
        require(traffic["calls"][-1:] == ["H101"], "Wrong in-flight order")
    if case in ("changed", "silent"):
        require(
            traffic["directories"] == (["old", "new"] if case == "changed" else ["new"]),
            "Wrong directory reads",
        )
    else:
        require(traffic["directories"] and set(traffic["directories"]) == {"old"}, "Unexpected new directory")


def pair(lane, label, code, text, served):
    steps = expected(lane, label)
    _, engine, view, action, case = label.split("-", 4)
    narrow = view == "touch"
    raw = [json.loads(s) for s in text.splitlines() if s.startswith("{") and s.endswith("}")]
    require(len(raw) <= 1 and (code != 0 or raw), "Missing or repeated browser report")
    row = dict(result="failed", checks=[], native=False)
    if not raw:
        return dict(row, reason="no-report")
    r = raw[0]
    require(
        r["backend"] == "python"
        and r["engine"] == engine
        and r.get("browserVersion") in (None, ENGINES[engine])
        and all(r[k] == v for k, v in served.items()),
        "Service, engine or resource mismatch",
    )
    if r.get("browserVersion"):
        row["browser"] = ENGINES[engine]
    if lane == "scope":
        require(r["case"] == action and r["summary"] is (case == "summary"), "Mixed target fixture")
        native = ("FE13.goalScope.native", GOAL, 71)
    else:
        require(r["case"] == case and r["action"] == action, "Mixed upload fixture")
        native = ("FE13.upload.native", UPLOAD, 135)
        files = r["files"]
        require(
            (r["ready"] is None or type(r["ready"]) is bool)
            and isinstance(files, dict)
            and (
                not files
                or (
                    set(files) == {"original", "replacement", "complete", "extra", "turns"}
                    and direct.integers(files, files)
                )
            ),
            "Unexpected SFTP counts",
        )
        row.update(files=files, ready=r["ready"])
    require(len(r["checks"]) <= len(steps), "Excess checks")
    for item, (name, script, line) in zip(r["checks"], steps[: len(r["checks"])], strict=True):
        require(
            item["id"] == name
            and item["check"] == f"{lab.SCRIPTS}/{script}.mjs:{line}"
            and item["input"] == ("touch" if narrow else "mouse")
            and item["viewport"] == (dict(width=390, height=844) if narrow else dict(width=1360, height=840)),
            "Unexpected assertion source, order or viewport",
        )
        row["checks"].append(name)
        if name == "FE13.upload.trace":
            row["trace"] = trace(item["scope"])
    if r["serviceChecks"]:
        key, file, line = native
        require(
            len(r["serviceChecks"]) == 1
            and r["serviceChecks"][0]["id"] == key
            and r["serviceChecks"][0]["check"] == f"{lab.SCRIPTS}/{file}.py:{line}",
            "Service assertion mismatch",
        )
        row["native"] = True
    if code:
        kind = r.get("kind")
        row["reason"] = kind if kind in ("timeout", "assertion", "exception") else "service-or-exit"
        if type(r.get("line")) is int and 0 < r["line"] <= 500:
            row["line"] = r["line"]
        if r.get("failed") in {"start", "login", "native", *(k for k, _, _ in steps)}:
            row["marker"] = r["failed"]
        return row
    require(
        len(steps) == len(r["checks"])
        and row["native"]
        and "browser" in row
        and not set(r).intersection(("boundary", "rejected", "failed", "kind")),
        "Partial success",
    )
    if lane != "scope":
        verify_upload(case, files, r["ready"], row["trace"])
    row["result"] = "passed"
    return row


def passed(lane, row):
    return row["result"] in dest.GOOD if lane == "directory" else row["result"] == "passed"


def readout(folder, lane, meta, labels, retry=False):
    require(
        folder.resolve() == folder
        and not folder.is_relative_to(lab.ROOT)
        and read(folder / "source.json") == dict(**meta, lane=lane, retry=retry),
        "Different receipt source",
    )
    ledger = folder / "outcomes.jsonl"
    require(ledger.resolve() == ledger, "Linked ledger")
    entries = [json.loads(s) for s in ledger.read_text().splitlines()]
    require(
        labels and [r["label"] for r in entries] == labels, "Missing, reordered or duplicate observations"
    )
    results = {}
    for entry in entries:
        label = entry["label"]
        stream = folder / (label + ".log")
        raw = stream.read_bytes()
        code = entry["exit"]
        require(
            type(code) is int
            and -127 <= code <= 255
            and stream == stream.resolve()
            and set(entry) == {"label", "start", "finish", "exit", "log"}
            and entry["log"] == sha256(raw).hexdigest(),
            "Private log changed",
        )
        served = meta["groups"][label[0]]["served"]
        if lane == "directory":
            report = dest.observation(label, code, raw.decode(), served)
        else:
            report = pair(lane, label, code, raw.decode(), served)
        results[label] = entry | report
    return dict(
        ledger=digest(ledger), counts=dict(Counter(r["result"] for r in results.values())), results=results
    )


def failures(lane, rows):
    return [k for k in lab.profiles(lane) if not passed(lane, rows[k])]


def validate_pair(lane, label, row):
    steps = [k for k, _, _ in expected(lane, label)]
    _, engine, _, _, case = label.split("-", 4)
    require(
        row["checks"] == steps[: len(row["checks"])]
        and type(row["native"]) is bool
        and row.get("browser") in (None, ENGINES[engine]),
        "Missing or unrelated checks",
    )
    if row["exit"]:
        require(
            row["result"] == "failed"
            and row["reason"] in ("timeout", "exception", "assertion", "service-or-exit", "no-report")
            and ("line" not in row or type(row["line"]) is int and 0 < row["line"] <= 500)
            and ("marker" not in row or row["marker"] in {*steps, "login", "native", "start"}),
            "Unknown failure",
        )
    else:
        require(
            row["native"]
            and row["result"] == "passed"
            and row["checks"] == steps
            and row["browser"] == ENGINES[engine]
            and not set(row).intersection(("reason", "marker", "line")),
            "Missing checks on successful case",
        )
    if lane == "scope":
        require(not set(row).intersection(("ready", "files", "trace")), "Mixed goal and upload evidence")
        return
    require(("trace" in row) == ("FE13.upload.trace" in row["checks"]), "Absent trace")
    if "trace" in row:
        line = row["trace"]
        keys = {"old": "原", "new": "新"}
        encoded = (
            "请求 "
            + "/".join(line["calls"])
            + "，H086 目录 "
            + ("/".join(keys[k] for k in line["directories"]) or "无")
        )
        encoded += f"，延迟交付前上传 {line['early']}，H101 回执 " + (
            "/".join(map(str, line["statuses"])) or "无"
        )
        require(trace(encoded) == line, "Invalid upload counts")
    files = row.get("files", {})
    require(
        not files
        or set(files) == {"original", "replacement", "complete", "turns", "extra"}
        and direct.integers(files, files),
        "Wrong file counts",
    )
    if row["native"]:
        verify_upload(case, files, row["ready"], row["trace"])


def validate_destination(label, row):
    g, _, _, case = label.split("-")
    direct_case = case in lab.extra.DIRECT
    steps = list(direct.CHECKS if direct_case else dest.STEPS)
    require(row["checks"] == steps[: len(row["checks"])], "Unexpected selector assertion")
    if row["exit"]:
        require(
            row["result"] == "unobserved"
            and row["reason"] in ("timeout", "assertion", "exception", "fixture-or-report"),
            "Incomplete observer must remain unverified",
        )
        if "host" in row:
            direct.native(row["host"], g, case)
        if "partial" in row:
            direct.verify_partial(row["partial"])
        return
    classify = direct.verdict if direct_case else dest.verdict
    require(
        row["browser"] == ENGINES["chromium"]
        and row["checks"] == steps
        and row["result"] == classify(g, case, row["page"], row["host"]),
        "Directory verdict mismatch",
    )


def validate(book, data):
    source = data["source"]
    pins, pub = reviewed("012")
    require(
        data["collector"] == digest(Path(__file__))
        and set(data["lanes"]) == set(BOOKS[book])
        and source["pins"] == pins
        and source["number"] == "012"
        and source["matrix"] == RECORDS["012"]
        and source["freeze"]
        == read(lab.PUBLIC / "freeze.json")
        == {k: pub[k] for k in ("batch", "versions", "snapshot")}
        and set(source["groups"]) == {"B", "D"}
        and all(source[k] == v for k, v in lab.fingerprints().items()),
        "Unmatched 012 proof",
    )
    for group, meta in source["groups"].items():
        proof = pub["groups"][group]
        served = meta["served"]
        require(
            meta
            == dict(
                run=proof["run"],
                service=pins["main"] if group == "B" else proof["binarySha256"],
                web=proof["frontendSha256"],
                served=source["groups"]["B"]["served"],
            )
            and served["publicFiles"] + sum(served["compressedFiles"].values()) == proof["frontendFiles"]
            and set(served["compressedFiles"]) == {"br", "gzip"}
            and all(re.fullmatch(r"[0-9a-f]{64}", served[k]) for k in ("manifestSha256", "compressedSha256")),
            "Different candidate",
        )
    for lane, attempts in data["lanes"].items():
        labels = lab.profiles(lane)
        previous = None
        for phase in ("first", "retry"):
            if not labels:
                break
            attempt = attempts[phase]
            rows = attempt["results"]
            require(
                set(rows) == set(labels)
                and attempt["counts"] == dict(Counter(r["result"] for r in rows.values())),
                "Unexpected case or status",
            )
            ledger = sha256()
            for key in labels:
                row = rows[key]
                start, finish = (datetime.fromisoformat(row[k]) for k in ("start", "finish"))
                require(
                    row["label"] == key
                    and start.tzinfo == finish.tzinfo == timezone.utc
                    and start < finish
                    and (not previous or previous < start)
                    and type(row["exit"]) is int
                    and -127 <= row["exit"] <= 255
                    and re.fullmatch("[0-9a-f]{64}", row["log"]),
                    "Mixed attempt",
                )
                previous = finish
                item = {k: row[k] for k in ("label", "start", "finish", "exit", "log")}
                ledger.update((json.dumps(item, sort_keys=True) + "\n").encode())
                if lane == "directory":
                    validate_destination(key, row)
                else:
                    validate_pair(lane, key, row)
            require(ledger.hexdigest() == attempt["ledger"], "Unmatched execution sequence")
            if phase == "first":
                labels = failures(lane, rows)
        require(set(attempts) == ({"first", "retry"} if labels else {"first"}), "Missing or spurious retry")


def collect(book, matrix, root):
    _, meta = lab.binding(matrix)
    data = dict(source=meta, collector=digest(Path(__file__)), lanes={})
    for lane in BOOKS[book]:
        first = readout(root / lane, lane, meta, lab.profiles(lane))
        attempts = {"first": first}
        retry = failures(lane, first["results"])
        if retry:
            attempts["retry"] = readout(root / (lane + "-retry"), lane, meta, retry, True)
        data["lanes"][lane] = attempts
    return data


def main():
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("book", choices=tuple(BOOKS))
    p.add_argument("--matrix", type=Path)
    p.add_argument("--root", type=Path)
    p.add_argument("--publish", action="store_true")
    p.add_argument("--retry", choices=lab.LANES)
    a = p.parse_args()
    path = lab.PUBLIC / (a.book + ".json")
    require(
        bool(a.root) == bool(a.matrix) and (a.matrix or not (a.publish or a.retry)),
        "Need both private sources",
    )
    if a.retry:
        require(a.retry in BOOKS[a.book] and not a.publish, "Invalid retry selection")
        _, meta = lab.binding(a.matrix.absolute())
        info = readout(a.root.absolute() / a.retry, a.retry, meta, lab.profiles(a.retry))
        print("\n".join(failures(a.retry, info["results"])))
        return
    data = collect(a.book, a.matrix.absolute(), a.root.absolute()) if a.root else read(path)
    validate(a.book, data)
    if a.publish:
        with path.open("x") as output:
            print(json.dumps(data, sort_keys=True, indent=2), file=output)
    require(data == read(path), "Different public evidence")
    for lane, attempts in data["lanes"].items():
        print(lane, {k: item["counts"] for k, item in attempts.items()})


if __name__ == "__main__":
    main()
