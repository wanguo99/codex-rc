"""Validate the 010 protocol-specific probes before attaching a result to any H or message."""

from itertools import product

from batch import BE, require
from candidate_methods import BOOK, MATRIX, NUMBER, PINS, TOOLS
from candidate_review_inputs import approved
from protocol_review import SIMULATED
from scripts.build.common import digest
from verify_matrix import expect

RECEIPTS = {
    "catalog-version": "7382a8e1682e5f49050edbad61fc98241e9a0c1242878f05bba2f330be10dab0",
    "batch-integrity": "c7ed9e518ea3c3b1fe164c2082588f87b3cec80a169edf7abaf102db7acbd312",
    "preference-retention": "938d9801f7fbfcc44b75071c807899ee8d47bb469fe2c590562af49aa44cff56",
    "restore-triggers": "67c398676d0d52cfde1da95495c507e19ff6ccb75547bce35b7d0971cf6e3b85",
    "plan-apply": "b8522736c3ebd6e84e530964e40f83c980b62856db9f5b7e8631291173514cd4",
    "terminal-states": "889400e9cabbb49abe2c1b68871cb9c13ae7f28c2f64b0057fff97f44844f1b6",
    "message-states": "94805b78dd73c308becdd158e240ff9beb4fcc3f81fae5829ade65b86b3becf1",
}
ENGINES = ("chromium", "firefox", "webkit")
VIEWS = ("desktop", "touch")


def probe(inputs, name):
    approved(inputs, name + ".json", RECEIPTS[name])
    data = inputs.read(name)
    if "number" in data:
        expect(data, number=NUMBER)
    if "pins" in data:
        expect(data, pins=PINS)
    for field in ("matrix", "matrixSha256"):
        if field in data:
            expect(data, **{field: MATRIX})
    if "group" in data:
        expect(data, group="A", run=inputs.groups["A"]["run"])
    for field, groups in (("groups", "AB" if name == "catalog-version" else "ABCD"), ("programs", "CD")):
        if field in data:
            require(set(data[field]) == set(groups), "Incomplete probe")
            for g, r in data[field].items():
                proof = inputs.groups[g]
                expect(r, run=proof["run"])
                for key in ("binarySha256", "frontendSha256"):
                    if key in r:
                        expect(r, **{key: proof[key]})
    return data


def restore(data):
    expect(data, main=PINS["main"], rust=PINS[BE])
    missing = set(product("CD", ("python", "native", "imported")))
    for row in data["results"]:
        k = row["group"], row["case"]
        require(k in missing, "Repeated restore check")
        missing.remove(k)
        failed = row["case"] == "imported"
        expect(row, exit=int(failed), passed=not failed)
        require(set(row["stages"]) == {"H020", "extraE00", "restartE00"}, "Trigger missing")
        for name, state in row["stages"].items():
            expect(state, ok=not failed)
            if name != "H020":
                expect(state, pong=True)
            if failed:
                expect(state, attempts=0, dials=0, initialized=0, timedOut=True, state="offline")
    require(not missing, "Incomplete restore checks")


def maintenance(inputs):
    retention = probe(inputs, "preference-retention")
    expected = [
        ("initial", None),
        ("forward", 200),
        ("legacy", 200),
        ("staleLegacy", 409),
        ("staleFull", 409),
        ("null", 422),
        ("invalid", 422),
        ("restartForward", None),
        ("reverse", 200),
        ("restartReverse", None),
    ]
    for g, entry in retention["groups"].items():
        expect(entry, exit=0, passed=True)
        for row, (name, status) in zip(entry["steps"], expected, strict=True):
            expect(
                row,
                stage=name,
                h015=[200, 200],
                h016=status,
                group=g,
                matches=True,
                viewsExact=[True, True],
                storageExact=None if name == "initial" else True,
                ackExact=True if status == 200 else None,
            )
    integrity = probe(inputs, "batch-integrity")
    for g, entry in integrity["groups"].items():
        expect(entry, exit=0, matchesExpectedReads=True)
        for row, k in zip(entry["cases"], ("normal", "missing", "short", "damaged", "restored"), strict=True):
            mismatch = k in {"missing", "short"} or (k == "damaged" and g in "CD")
            expect(
                row,
                case=k,
                group=g,
                h054=404 if mismatch else 200,
                h068=200,
                matchesExpectedRead=True,
                nativeArchive=0,
                tablesUnchanged=True,
            )
    restore(probe(inputs, "restore-triggers"))


def plan(inputs):
    data = expect(probe(inputs, "plan-apply"), engine="chromium", view="desktop")
    required = ("clients", "immediate", "review", "release", "retry", "lost")
    for g, r in data["groups"].items():
        for row, name in zip(r["cases"], required, strict=True):
            expect(row, case=name, exit=0, passed=True, assets=True)
            require(row["checks"], "Missing H100 assertion")


def completion(inputs):
    from candidate_completion_results import validate, verify_timeline

    for name in (
        "candidate_completion",
        "candidate_completion_results",
        "completion_results",
        "completion_groups_results",
    ):
        inputs.bind(TOOLS / (name + ".py"))
    serial = []
    plans = []
    for name in ("completion", "completion-groups", "regenerate-check", "regenerate-check-repeat"):
        data = inputs.optional(name, required=True)
        if data is None:
            continue
        task = name.removesuffix("-repeat")
        validate(task, data)
        if task == "regenerate-check":
            for row in data["cases"]:
                native = row.get("native", {}).get("counts", {})
                plans.append(
                    [
                        name + ".json",
                        row["case"],
                        row["exit"],
                        "通过" if row["passed"] else "未通过",
                        row.get("failure", ""),
                        row.get("reason", ""),
                        row["checks"],
                        [state["hint"] for state in row.get("states", [])],
                        [k + "=" + str(n) for k, n in sorted(native.items())],
                    ]
                )
            continue
        for attempt, rows in data["attempts"].items():
            if task == "completion":
                rows = {"A-" + r["engine"] + "-" + r["view"]: r for r in rows}
            for label, row in sorted(rows.items()):
                group, engine, view = label.split("-")
                details = row.get("delivery", row.get("terminal", {}))
                serial.append(
                    [
                        name + ".json",
                        attempt,
                        group,
                        engine,
                        view,
                        row["exit"],
                        row.get("failure", ""),
                        row["checks"],
                        *(
                            details.get(k, "")
                            for k in ("completed", "queued", "posts", "emitted", "replays", "webAnswers")
                        ),
                    ]
                )
    if serial:
        inputs.add(
            "completion",
            "回执 轮次 组别 内核 视图 退出 停止位置 已达断言 Python收到完成 Python队列消费 模拟投递 Rust夹具发出完成 Rust夹具重放待办 网页代答",
            serial,
        )
    if plans:
        chronology = inputs.optional("regenerate-check-runs", required=True)
        if chronology is not None:
            verify_timeline(
                chronology,
                [
                    digest(inputs.bind(BOOK / name))
                    for name in ("regenerate-check.json", "regenerate-check-repeat.json")
                ],
            )
        inputs.add("regeneration", "回执 输入 退出 结果 停止或差距 判定 已达断言 提示顺序 原生次数", plans)


def simulations(inputs):
    probe(inputs, "catalog-version")
    responses = expect(
        probe(inputs, "message-states"),
        passed=True,
        serviceStarted=False,
        frontendSha256=inputs.groups["A"]["frontendSha256"],
    )
    require([r["engine"] for r in responses["results"]] == list(ENGINES), "Check message engines")
    for attempt in responses["results"]:
        expect(attempt, exit=0, passed=True, complete=True)
        for row, item in zip(attempt["rows"], ("E05", "T07"), strict=True):
            expect(row, engine=attempt["engine"], id=item, passed=True)
            require(len(row["checks"]) == 5, "Check simulated message")
    terminal = expect(
        probe(inputs, "terminal-states"),
        counts={"ok": 7},
        browser=False,
        realElapsedIdle=False,
        transport="in-memory-substitute",
        clock="synthetic-monotonic",
        exit=0,
    )
    checked = dict(SIMULATED)
    for case in terminal["cases"].values():
        expect(case, status="ok")
        checked[case["row"]] = (
            "A",
            f"terminal-states.{case['operation']}.{case['label']}",
            "仅 A 的 Python ASGI 模拟控制、时钟及状态，无实际终端或真实时长",
        )
    require(set(checked) == {7, 23, 46, 51, 52, 53, 56, 62, 63, 65}, "Missing simulated scope")
    return checked


def switched(inputs, name):
    from candidate_completion import WEB

    path = BOOK / (name + ".json")
    if not path.is_file() and inputs.pending:
        inputs.missing.append(path.name)
        return None
    data = expect(
        inputs.read(name),
        group="A",
        number=NUMBER,
        run=inputs.groups["A"]["run"],
        pins=PINS,
        web=inputs.groups["A"]["frontendSha256"],
        scope="python-source",
        served=WEB["A"],
    )
    for script, checksum in data["tools"].items():
        require(
            "/" not in script and digest(inputs.bind(TOOLS / script)) == checksum,
            "Review changed A fixture: " + name,
        )
    return data["profiles"]


def answer(inputs):
    import answer_uncertain

    approved(
        inputs, "answer-uncertain.json", "ceb6365d5509d89c72816a90666cbcc38e80c49058e189efd11cffc7be347cd5"
    )
    rows = switched(inputs, "answer-uncertain")
    expected = set(product(ENGINES, VIEWS))
    results = []
    for row in rows:
        key = row["engine"], row["view"]
        require(key in expected, "Repeated answer trial")
        expected.remove(key)
        expect(
            row,
            case=None,
            exit=0,
            passed=True,
            assets=True,
            checks=answer_uncertain.CHECKS,
            native=answer_uncertain.NATIVE,
        )
        require(all(type(v["steers"]) is int for v in row["native"]), "Invalid original answer counts")
        results.append(
            [
                "A",
                *key,
                row["exit"],
                row["checks"],
                [v["step"] + "=" + str(v["steers"]) for v in row["native"]],
            ]
        )
    require(not expected, "Missing answer trial")
    inputs.add("answer-uncertain", "组合 内核 视图 退出 已达断言 分步累计原生追加次数", results)


def delivery(inputs):
    import transition_review

    rows = switched(inputs, "delivery-switch")
    if rows is None:
        return
    cases = [
        action + "-" + when for action in ("start", "steer", "interrupt") for when in ("before", "after")
    ]
    expected = set(product(cases, ENGINES, VIEWS))
    output = []
    for r in rows:
        case = r["case"], r["engine"], r["view"]
        require(case in expected, "Duplicate delivery case")
        expected.remove(case)
        expect(r, exit=0, passed=True, assets=True, checks=transition_review.delivery_switch.CHECKS)
        native = r["native"]
        transition_review.native_counts("delivery_switch", r["case"], [native], True)
        output.append(
            ["A", *case, r["exit"], native["first"], len(native["first"]), len(native["second"]), r["checks"]]
        )
    require(not expected, "Missing delivery case")
    inputs.add(
        "delivery-switch", "组合 场景 内核 视图 退出 原目标原生动作 原目标次数 切后目标次数 已达断言", output
    )
