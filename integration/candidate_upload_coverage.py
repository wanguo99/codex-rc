"""Join the independent 010 H101 initial and follow-up observations to the protocol table."""

from collections import Counter
from itertools import product

from batch import require
from candidate_methods import BOOK, NUMBER, TOOLS
from candidate_protocol_probes import ENGINES, VIEWS, switched
from candidate_review_inputs import approved
from verify_matrix import checked, expect

REVIEWED = {
    "upload-destination.json": "870f3283622eb8fd875219ee9794dd4407c48b8eb9f76cda1c74026dd7f67710",
    "upload-destination-extra.json": "0407330374ec1406fa4e33352c1178b95cffef6083643d9e814669ea5b1774ad",
    "upload-destination-pilot.json": "4236633abae03123a497edd3898873f8fb6258e1e53e0bd8d86a1aa16f6d4e56",
    "upload-destination-reads.json": "31651f1fe7f5b52c3dbf2033ea30674c74d71a749af38b5b20468191c84ff1ce",
    "upload-destination-offers.json": "99b1f91b48b69bf60b560cdca7b928e8cbddff25f445e0ab7d4d36fb67036ef7",
    "upload-destination-offer-controls.json": "e20b98f35a1796c3d4da1cb1948f276288cd4ded3e0228eef68ea2685302c63a",
}


def classify(label, row):
    group, engine, view, case = label.split("-")
    exit_code, result = row["exit"], row["result"]
    prefix = [group, engine, view, case, exit_code, result, row.get("reason", "")]
    if exit_code:
        require(result == "unobserved", "An incomplete upload cannot prove its destination")
        return False, [*prefix, *([""] * 10), row["checks"]]
    page, host = row["page"], row["host"]
    expect(host, verified=True, group=group, case=case)
    expect(page, group=group, case=case)
    sent = page["statuses"]
    attempts = page["attempts"]
    require(attempts == len(sent), "Different H101 count")
    misplaced = result == "changed-directory"
    if misplaced:
        require(
            host["changedExact"] > 0 and sent.count(201) == host["changedExact"] + host["originalExact"],
            "Missing H101 acceptance or destination evidence",
        )
    return misplaced, [
        *prefix,
        attempts,
        [str(c) for c in sent],
        host["originalExact"],
        host["changedExact"],
        host["resumes"],
        host["threadStarts"],
        host["starts"],
        host["steers"],
        host["interrupts"],
        host["answers"],
        row["checks"],
    ]


def record(inputs, extra, partial):
    name = "upload-destination" + ("-extra" if extra else "")
    path = BOOK / (name + ".json")
    if not path.is_file() and inputs.pending:
        inputs.missing.append(path.name)
        return []
    source = checked(approved(inputs, path.name, REVIEWED[path.name]))
    if extra:
        import upload_destination_extra_results as checker

        checker.validate(NUMBER, source)
        phases = [(r["phase"], r["results"]) for r in source["attempts"]]
    else:
        import upload_destination_results as checker

        checker.validate(source)
        phases = [(checker.phase(i), r) for i, r in enumerate(source["attempts"])]
        require(len(phases) >= 3, "Need complete initial set and independent confirmation")
    inputs.bind(TOOLS / (checker.__name__ + ".py"))
    data = []
    for phase, rows in phases:
        for label, item in sorted(rows.items()):
            moved, values = classify(label, item)
            data.append([path.name, phase, *values, "是" if moved else "否" if not item["exit"] else "未判"])
            if item["exit"]:
                early = item["partial"]
                host = expect(item["host"], verified=False)
                partial.append(
                    [
                        path.name,
                        phase,
                        label,
                        item["reason"],
                        item["line"],
                        early["attempts"],
                        early["queuedEvents"],
                        early["queuedReads"],
                        early["sequence"],
                        host["originalExact"],
                        host["changedExact"],
                    ]
                )
    return data


def diagnostics(inputs):
    import upload_destination_reads as reads
    import upload_destination_offers as offers
    import upload_destination_offer_controls as controls

    rows = []
    # Pilot failure is retained even after the projected observer's name was corrected.
    for key, tool, review in (
        ("pilot", reads, None),
        ("reads", reads, reads.inspect),
        ("offers", offers, offers.validate),
        ("offer-controls", controls, controls.validate),
    ):
        name = "upload-destination-" + key + ".json"
        raw = checked(approved(inputs, name, REVIEWED[name]))
        inputs.bind(TOOLS / (tool.__name__ + ".py"))
        require(set(raw["attempts"]) == set(tool.PROFILES), "Unexpected diagnostic scope")
        if review:
            expect(raw, source=tool.binding())
        for label, attempt in sorted(raw["attempts"].items()):
            g, engine, view, case = tool.PROFILES[label]
            row = [name, label, g, engine, view, case, attempt["exit"]]
            if not review:
                expect(attempt, exit=1, line=34, failed="INT.destination.original", checks=[])
                rows.append([*row, "夹具异常", *([""] * 9)])
                continue
            review(label, attempt)
            page, host = attempt["page"], attempt["host"]
            expect(host, group=g, case=case, verified=True)
            expect(page, group=g, case=case)
            stats = attempt.get("reads", {}).get("reads", [])
            transfer = attempt.get("transfer", {})
            rows.append(
                [
                    *row,
                    attempt["result"],
                    *(
                        sum(r["phase"] == phase for r in stats) if stats else ""
                        for phase in ("before", "after")
                    ),
                    transfer.get("clicks", ""),
                    transfer.get("cancels", ""),
                    page["attempts"],
                    [str(code) for code in page["statuses"]],
                    host["originalExact"],
                    host["changedExact"],
                    attempt["checks"],
                ]
            )
    require(len(rows) == 12, "Missing upload diagnostics")
    inputs.add(
        "upload-diagnostics",
        "回执 场景 组别 内核 视图 输入 退出 观察 选前H086 选后H086 确认点击 取消点击 H101次数 状态码 原目录原件 变化目录原件 已达断言",
        rows,
    )


def destination(inputs):
    partial = []
    primary = record(inputs, False, partial)
    addition = record(inputs, True, partial)
    if not primary:
        return set()
    rows = primary + addition
    if addition:
        require(len(rows) == 102 and len(partial) == 3, "Missing 010 upload records")
        inputs.add(
            "upload-partial",
            "回执 阶段 输入 原因 停止行 已观测H101 暂缓事件 暂缓读取 已见顺序 暂见原目录 暂见变化目录",
            partial,
        )
        diagnostics(inputs)
    result = {r[2] for r in primary if r[-1] == "是"}
    first = [r for r in primary if r[1] in ("desktop", "additional")]
    require(len(first) == 72, "Missing primary H101 profiles")
    confirm = {r[2]: r[-1] for r in primary if r[1] == "confirmation" and r[5] == "late"}
    require(
        confirm == dict.fromkeys("ABCD", "是") and result == set("ABCD"),
        "Review directory destination and changed H101 verdict",
    )
    inputs.add(
        "upload-destination",
        "回执 阶段 组别 内核 视图 场景 退出 观察 未判原因 H101次数 状态码 原目录原件 变化目录原件 恢复 新会话 启动 补充 中断 应答 已达断言 确认误投",
        rows,
    )
    return result


def service_observation(row, phase):
    import upload_switch

    values = [phase, row["engine"], row["view"], row["exit"], row.get("failure", ""), row["checks"]]
    require(row["checks"] == upload_switch.CHECKS[: len(row["checks"])], "Unexpected service gate step")
    if row["passed"]:
        expect(
            row,
            exit=0,
            assets=True,
            checks=upload_switch.CHECKS,
            browser=upload_switch.VERSIONS[row["engine"]],
        )
        facts = expect(row["upload"], **upload_switch.EXPECTED)
        require(
            facts["release"] in ("send-returned", "send-error")
            and type(facts["resumes"]) is int
            and facts["resumes"] >= 0,
            "Unverified release or resume count",
        )
    else:
        require(row["exit"] != 0 and "upload" not in row, "Unverified service gate counts")
        facts = {}
    return [
        *values,
        *(
            facts.get(k, "")
            for k in (
                "posts",
                "status",
                "originalBytes",
                "secondFiles",
                "resumes",
                "threadStarts",
                "starts",
                "steers",
                "interrupts",
                "answers",
                "release",
            )
        ),
    ]


def in_flight(inputs):
    records = switched(inputs, "upload-switch")
    if records is None:
        return False
    expected = set(product(ENGINES, VIEWS))
    observed = []
    failed = set()
    for row in records:
        profile = row["engine"], row["view"]
        require(profile in expected, "Duplicate upload switch")
        expected.remove(profile)
        if not row["passed"]:
            failed.add(profile)
        observed.append(service_observation(row, "首轮"))
    require(not expected, "Missing upload switch profile")
    if failed:
        more = switched(inputs, "upload-switch-repeat")
        if more is None:
            return False
        require(
            Counter((r["engine"], r["view"]) for r in more) == Counter(failed),
            "Each original failure should remain traceable",
        )
        for row in more:
            observed.append(service_observation(row, "复测"))
    else:
        require(not (BOOK / "upload-switch-repeat.json").exists(), "Review extra service gate attempts")
    inputs.add(
        "upload-switch",
        "轮次 内核 视图 退出 停止位置 已达断言 H101次数 状态码 原件字节 第二件数 恢复 新会话 启动 补充 中断 答复 放行",
        observed,
    )
    return bool(failed)
