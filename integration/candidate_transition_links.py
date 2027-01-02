"""010 paired transition observations, separate from A service-side gates and H101 diagnostics."""

from hashlib import sha256
from itertools import product
import re

from batch import FE, require
from candidate_completion import WEB
from candidate_methods import BATCH, BOOK, PINS, TOOLS
from candidate_review_inputs import approved
from transition_sources import original_digest, validate
import transition_review as review
from verify_matrix import checked, expect

DIGESTS = {
    "upload-transport.json": "1d3e14787072d3e5fc6944072e91bd9c1ab5b1a604e77f3b6fac281f983679c8",
    "upload-controls.json": "35ea64a05636a1116f4246e3a8f9a7f4bd0ef40caacce0f58aa2771920cf4b5a",
    "upload-callers.json": "ba2062ed973915a022bb4a7913268cbf3fe115bf5f9af37ff5cfe76b348e9400",
}


def profile(meta, suite, group, proof):
    fixtures = {k: sha256(v).hexdigest() for k, v in review.projected(PINS, suite, group).items()}
    tools = {k: original_digest(TOOLS / (k + ".py")) for k in (*review.SCRIPTS, suite)}
    expect(
        meta,
        batch=BATCH,
        pins=PINS,
        group=group,
        suite=suite,
        run=proof["run"],
        web=proof["frontendSha256"],
        frontendFiles=proof["frontendFiles"],
        served=WEB[group],
        source="python-source" if group in "AB" else "rust-binary",
        service=PINS["main"] if group in "AB" else proof["binarySha256"],
        fixtures=fixtures,
        tools=tools,
    )


def item(suite, row):
    case, engine, view = (row[k] for k in ("case", "engine", "view"))
    checks = review.TYPES[suite].CHECKS
    actual = row["checks"]
    require(
        type(row["exit"]) is int
        and row["passed"] is (row["exit"] == 0)
        and re.fullmatch("[a-f0-9]{64}", row["log"])
        and actual == checks[: len(actual)],
        "Unexpected transition",
    )
    require(row.get("browser") in (None, review.ENGINES[engine]), "Different browser")
    if row["passed"]:
        expect(row, checks=checks, assets=True, browser=review.ENGINES[engine])
    else:
        expect(row, next=checks[len(actual)] if len(actual) < len(checks) else "native-verification")
    facts = review.native_counts(suite, case, row["native"], row["passed"])
    held = "INT.uploadSwitch.held" in actual
    require(held == ("uploadResponse" in row), "Missing or unproven upload response")
    if held:
        expect(row["uploadResponse"], status=201, size=20, edge="browser")
    return (case, engine, view), facts


def original(inputs, suite, group):
    base = suite.replace("_", "-") + "-" + group
    remaining = list(review.all_inputs(suite))
    results = []
    for phase in ("", "-repeat"):
        name = base + phase + ".json"
        path = BOOK / "transitions" / name
        if not remaining:
            require(not path.exists(), "Review extra trials")
            break
        if not path.is_file() and inputs.pending:
            inputs.missing.append("transitions/" + name)
            break
        data = checked(inputs.bind(path))
        profile(data, suite, group, inputs.groups[group])
        failed = []
        for row, expected in zip(data["profiles"], remaining, strict=True):
            key, facts = item(suite, row)
            require(key == expected, "Out of order transition retry")
            case, engine, view = key
            if not row["passed"]:
                failed.append(key)
            first = facts[0] if facts else {}
            first_calls = first.get("first", [])
            results.append(
                [
                    name,
                    group,
                    engine,
                    view,
                    case or "",
                    row["exit"],
                    row.get("next", ""),
                    row.get("line", ""),
                    row["checks"],
                    row.get("uploadResponse", {}).get("status", ""),
                    first.get("originalBytes", ""),
                    first.get("secondFiles", ""),
                    first_calls,
                    len(first_calls) if "first" in first else "",
                    len(first["second"]) if "second" in first else "",
                    [r["step"] + "=" + str(r["steers"]) for r in facts if "step" in r],
                    [
                        k + "=" + str(first[k])
                        for k in ("resumes", "threadStarts", "starts", "steers", "interrupts", "answers")
                        if k in first
                    ],
                    row["log"],
                ]
            )
        remaining = failed
    return results


def transport(inputs):
    name = "upload-transport.json"
    for label in (
        "candidate_transport",
        "candidate_transitions",
        "upload_transport",
        "upload_transport_results",
    ):
        inputs.bind(TOOLS / (label + ".py"))
    data = checked(approved(inputs, name, DIGESTS[name]))
    validate("010", data)
    output = []
    for stage in ("observed", "relay"):
        for key, row in sorted(data[stage].items()):
            t = row["transport"]
            saved = row["storage"]
            output.append(
                [
                    stage,
                    key,
                    row["exit"],
                    row.get("next", ""),
                    t["hasBuffer"],
                    t["bufferBytes"] if t["hasBuffer"] else "",
                    t["relayedBytes"] or "",
                    t["status"],
                    t["responseVerified"],
                    saved["exact"],
                    saved["originalFiles"],
                    saved["secondFiles"],
                    row["checks"],
                ]
            )
    inputs.add(
        "upload-transport",
        "观察 输入 退出 停止位置 存在请求体缓冲 缓冲字节 转交原件字节 状态码 回执已核 原件一致 原文件数 第二件数 已达断言",
        output,
    )


def mocks(inputs):
    def evidence(name):
        return checked(approved(inputs, name, DIGESTS[name]))

    b = inputs.groups["B"]
    controls = expect(
        evidence("upload-controls.json"),
        batch=BATCH,
        group="B",
        run=b["run"],
        web=b["frontendSha256"],
        commit=PINS[FE],
        runtime=False,
        scope="mock",
    )
    engineering = checked(inputs.bind(BOOK / "engineering-B.json"))
    first = controls["initial010"]
    tap = engineering["suites"]["frontend"]
    expect(
        first,
        sha256=tap["reports"]["fe13.tap"],
        tests=tap["tap"]["fe13"],
        case="before",
        expected=["GET"],
        observed=["GET", "GET"],
    )
    expected = set(product(review.ENGINES, (1, 2, 3)))
    rows = []
    for r in controls["runs"]:
        key = r["engine"], r["attempt"]
        require(key in expected, "Repeated mock")
        expected.remove(key)
        counts = expect(r["counts"], tests=10)
        require(
            counts["pass"] + counts["fail"] == 10 and r["exit"] == int(bool(counts["fail"])),
            "Unexpected mock results",
        )
        rows.append(
            [
                *key,
                r["exit"],
                counts["pass"],
                counts["fail"],
                [e["case"] for e in r.get("assertions", [])],
                r["sha256"],
            ]
        )
    require(not expected and sum(r[3] for r in rows) == 88, "Review mocked controls")
    inputs.add("upload-controls", "内核 序号 退出 通过 失败 失败场景 日志摘要", rows)
    data = expect(evidence("upload-callers.json"), commit=PINS[FE], runtime=False, scope="chromium-mock")
    rows = []
    for mode, source in sorted(data["modes"].items()):
        for idx, r in enumerate(source["replays"], 1):
            expect(r, attempt=idx)
            for observation in r["observations"]:
                rows.append(
                    [
                        mode,
                        idx,
                        r["exit"],
                        observation["case"],
                        observation["passed"],
                        observation["sequence"],
                        observation["callers"],
                        r["log"],
                    ]
                )
    require(len(rows) == 80, "Check observer coverage")
    inputs.add("upload-callers", "模拟观察 序号 整轮退出 场景 是否符合序列 实测顺序 调用来源 日志摘要", rows)


def attach(inputs):
    inputs.bind(TOOLS / "candidate_transition_links.py")
    inputs.bind(TOOLS / "transition_sources.py")
    inputs.bind(TOOLS / "baseline_profiles.py")
    inputs.bind(TOOLS / "transition_review.py")
    inputs.bind(TOOLS / "transition_fixture.py")
    output = []
    for suite in ("answer_uncertain", "delivery_switch", "upload_switch"):
        for group in "ABCD" if suite == "upload_switch" else "BCD":
            output.extend(original(inputs, suite, group))
    inputs.add(
        "transitions",
        "回执 组合 内核 视图 场景 退出 停止位置 停止行 已达断言 H101状态 原件字节 第二件数 原目标原生动作 原目标次数 切后目标次数 分步累计原生追加次数 上传原生次数 日志摘要",
        output,
    )
    transport(inputs)
    mocks(inputs)
