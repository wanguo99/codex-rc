"""Compare adjacent product inventories without reading Git or the ledger."""

from collections import Counter, defaultdict


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _refs(key, values, known):
    _require(
        isinstance(values, list)
        and all(isinstance(v, str) and v in known for v in values)
        and len(set(values)) == len(values),
        f"{key} 未知或重复关联",
    )
    return values


def _reverse(records, field, features):
    result = defaultdict(list)
    for key, row in records.items():
        for owner in _refs(key, row[field], features):
            result[owner].append(key)
    return {key: sorted(ids) for key, ids in result.items()}


def _changes(before, after):
    missing = object()
    result = {}
    for key in sorted(before):
        a, b = before[key], after[key]
        if a != b:
            result[key] = sorted(k for k in a.keys() | b.keys() if a.get(k, missing) != b.get(k, missing))
    return result


def _active(before, after, links, acceptance, operations, features):
    _require(before.keys() == links.keys() == acceptance.keys(), "交互编号与映射或验收不符")
    active = {k: row for k, row in links.items() if not before[k].get("life")}
    _require(len(active) == 7152, "活动交互数量不符")
    counts = defaultdict(Counter)
    for key, row in before.items():
        mapping = links[key]
        _refs(key, mapping["features"], features)
        _require(
            mapping["features"] and len(mapping["features"]) == len(mapping["corroboration"]),
            f"{key} 交互归属不完整",
        )
        for field in ("life", "successors", "transport", "requires", "examples"):
            _require(row.get(field) == after[key].get(field), f"{key} {field} 关系变化")
        follow = _refs(key, row.get("successors", []), active)
        _require(
            follow == acceptance[key].get("follow", []) and bool(follow) == (key not in active),
            f"{key} 后继不符",
        )
        for field in ("transport", "requires", "examples"):
            counts[field].update(_refs(key, row[field], operations))
    for key, row in operations.items():
        for field, total in (("transport", "calls"), ("requires", "requires"), ("examples", "examples")):
            _require(counts[field][key] == row[total], f"{key} {field} 引用数不符")
    return active


def _schedule(queue, before, after, snapshot, stages, attached, *, rules):
    gaps = {k for k, r in snapshot.items() if r["status"] in {"部分实现", "未实现", "占位实现"}}
    extra = {k for k, r in snapshot.items() if r["status"] == "待核对"}
    _require(before.keys() == gaps and len(extra) == 2 and queue.keys() == gaps | extra, "迁移队列集合变化")
    for stage, row in stages.items():
        if row["requires"] != "-":
            _refs(stage, row["requires"].split(","), stages)
    _require(list(before) == list(after), "主线队列顺序变化")
    # Either complete migration snapshot has the same schedule. A mixture of
    # old and new direct-check flags does not describe either generation.
    _require(
        any(
            all(queue[k].get("directChecks") is t["directChecks"] for k, t in rows.items())
            for rows in (before, after)
        ),
        "迁移队列 directChecks 不符",
    )
    for number, (key, row) in enumerate(before.items(), 1):
        current = after[key]
        _require(
            type(row["order"]) is type(current["order"]) is int and row["order"] == number,
            f"{key} 主线顺序不符",
        )
        if rules and key in {"F11-023", "F11-024", "F11-030"}:
            _require(row["operations"] == ["H101"], f"{key} 旧上传绑定不符")
            row = row | {"operations": ["H086", "H101"]}
        _require(row | {"directChecks": current["directChecks"]} == current, f"{key} 主线排期变化")
        for field, refs in attached.items():
            _require(sorted(current[field]) == refs.get(key, []), f"{key} {field} 不符")
    for key, task in queue.items():
        _require(task["id"] == key and task["priority"] in stages, f"{key} 队列身份或阶段不符")
        for field in ("depends", "joint"):
            _refs(key, task[field], snapshot)
        if key in extra:
            _require(
                (task["order"], task["priority"], task["wave"], task["origin"])
                == (None, "P5", 8, "分支补充"),
                f"{key} 补充排期变化",
            )
        else:
            _require(
                all(task[k] == v for k, v in after[key].items() if k != "directChecks"), f"{key} 迁移排期变化"
            )

    def rank(key):
        t = queue[key]
        return t["priority"], t["wave"], t["order"] or len(before) + 1, key

    _require(list(queue) == sorted(queue, key=rank), "迁移队列顺序变化")


def _import_contract(previous, web, revision):
    """The reviewed H079 addition must leave every other field and operation intact."""
    before = previous["H079"]["behavior"]
    addition = (
        "。旧库导入后，所有者的离线连接缺少验证证明时，errorCode 返回 import_verification_required，"
        "提示「导入后需验证此连接」。手动断开或已禁用恢复时不显示此提示。只读查询不发起连接"
    )
    _require(
        revision["id"] == "H079"
        and revision["kind"] == "修订"
        and revision["commit"] == "69cb0b49e2230e78218e8c73926cf8b380e8880d"
        and revision["prior"] == {"behavior": before}
        and _changes(previous, web) == {"H079": ["behavior"]}
        and web["H079"]["behavior"] == before + addition,
        "H079 导入状态契约或修订历史不符",
    )


def _review_revisions(revisions, groups):
    """Walk both 023 product commits backwards, including IDs changed twice."""
    _require(len(revisions) == 190, "023 修订数量不符")
    affected = set()
    for before, after, prior_checks, checks in groups:
        changes = set(_changes(before, after))
        _require(changes == set(_changes(prior_checks, checks)), "023 验收与定义范围不符")
        affected.update(changes)
        records, evidence = dict(after), dict(checks)
        for row in reversed(revisions):
            key = row["id"]
            if key not in changes:
                continue
            result = evidence[key]
            _require(
                row["kind"] == "修订" and row["prior"] and result.get("revision") == row["commit"],
                f"{key} 修订来源不符",
            )
            records[key] = records[key] | row["prior"]
            evidence[key] = result["previous"]
        _require(records == before and evidence == prior_checks, "023 定义或验收历史不符")
    _require({row["id"] for row in revisions} == affected, "023 修订范围不符")


def compare(old, new, queue, *, refresh=None, rules=False, import_status=None, revisions=None):
    """Validate each adjacent catalog revision against its own reviewed changes."""
    _require(
        sum((rules, refresh is not None, import_status is not None, revisions is not None)) <= 1,
        "不能混用清单增量",
    )

    def pair(pattern, count):
        a, b = old(pattern), new(pattern)
        _require(len(a) == count and a.keys() == b.keys(), f"{pattern} 编号集合变化")
        _require(all(k == a[k]["id"] == b[k]["id"] for k in a), f"{pattern} 索引不符")
        return a, b

    def frozen(pattern, count):
        a, b = pair(pattern, count)
        _require(a == b, f"{pattern} 关系变化")
        return a

    features, current = pair("features/F*.jsonl", 1442)
    interactions, latest = pair("interactions/W*.jsonl", 7158)
    acceptance, verdicts = pair("acceptance/feature.jsonl", 1442)
    tasks, scheduled = pair("gaps/tasks.jsonl", 940)
    independent, roles = pair("mappings/independent.jsonl", 500)
    if rules:
        previous, mapping = pair("mappings/interaction-feature.jsonl", 7158)
        _require(
            _changes(previous, mapping) == {f"W17-{n}": ["corroboration"] for n in (218, 219, 220)},
            "017 归属变化",
        )
        previous, operations = pair("mappings/operations.jsonl", 140)
        _require(_changes(previous, operations) == {"H086": ["calls", "owners"]}, "017 操作归属变化")
        _require(
            operations["H086"]["owners"]
            == sorted(previous["H086"]["owners"] + ["F11-023", "F11-024", "F11-030"]),
            "017 上传归属不符",
        )
        previous, web = pair("contracts/web.jsonl", 140)
        _require(
            set(_changes(previous, web))
            == {"H020", "H027", "H054", "H065", "H073", "H075", "H086", "H097", "H101", "E00"}
            and all(row["transport"] == web[key]["transport"] for key, row in previous.items()),
            "017 契约绑定变化",
        )
        previous, checks = pair("acceptance/interaction.jsonl", 7158)
        changed_checks = _changes(previous, checks)
        _require(
            len(changed_checks) == 32
            and all(checks[key].get("previous") == previous[key] for key in changed_checks),
            "017 交互验收历史不符",
        )
        # Only seven individual uploads gained the directory version read.
        expected = dict(interactions)
        for n in (162, 163, 178, 186, 189, 192, 238):
            key = f"W16-{n}"
            _require(expected[key]["transport"] == ["H101"], "017 旧上传交互不符")
            expected[key] = expected[key] | {"transport": ["H086", "H101"]}
    else:
        mapping = frozen("mappings/interaction-feature.jsonl", 7158)
        operations = frozen("mappings/operations.jsonl", 140)
        if revisions is not None:
            previous, web = pair("contracts/web.jsonl", 140)
            old_checks, checks = pair("acceptance/interaction.jsonl", 7158)
            old_api, api = pair("acceptance/operations.jsonl", 140)
            changed_api = _changes(previous, web)
            _require(
                len(changed_api) == 15 and all(v == ["behavior"] for v in changed_api.values()),
                "023 契约变化",
            )
            _review_revisions(
                revisions,
                (
                    (features, current, acceptance, verdicts),
                    (interactions, latest, old_checks, checks),
                    (previous, web, old_api, api),
                ),
            )
        else:
            checks = frozen("acceptance/interaction.jsonl", 7158)
            if import_status is None:
                web = frozen("contracts/web.jsonl", 140)
            else:
                previous, web = pair("contracts/web.jsonl", 140)
                _import_contract(previous, web, import_status)
        expected = interactions
    snapshot = frozen("gaps/rust-snapshot.jsonl", 1442)
    _require(features.keys() == acceptance.keys() == snapshot.keys(), "功能与验收、快照编号不符")
    _require(
        web.keys() == operations.keys() and all(row["owners"] for row in operations.values()), "操作归属不符"
    )
    http = {k: v["transport"] for k, v in web.items() if k.startswith("H")}
    _require(
        http.keys() == {f"H{i:03}" for i in range(1, 115)}
        and all(len(v) == 1 for v in http.values())
        and len({v[0] for v in http.values()}) == 114,
        "HTTP 映射不符",
    )

    active = _active(expected, latest, mapping, checks, operations, features)
    links = _reverse(active, "features", features)
    _require(features.keys() - links.keys() == independent.keys(), "独立功能归属不符")
    for key, row in independent.items():
        _refs(key, row["contracts"], operations)
        _require(row | {"scope": roles[key]["scope"]} == roles[key], f"{key} 独立职责关联变化")
    attached = {
        "interactions": links,
        "operations": _reverse(operations, "owners", features),
        "alsoDeclared": _reverse(operations, "alsoDeclaredBy", features),
        "review": _reverse(frozen("gaps/focus.jsonl", 28), "features", features),
    }
    _schedule(queue, tasks, scheduled, snapshot, frozen("gaps/priorities.jsonl", 7), attached, rules=rules)
    for rows, source in ((tasks, features), (scheduled, current)):
        for key, row in rows.items():
            _require(row["directChecks"] is bool(source[key]["checks"]), f"{key} directChecks 与用例不符")

    changed = _changes(features, current)
    actions = {k: fields for k, fields in _changes(interactions, latest).items() if k in active}
    decisions = _changes(acceptance, verdicts)
    assignments = _changes(tasks, scheduled)
    flags = {k: v for k, v in assignments.items() if "directChecks" in v}
    _require(all(scheduled[k]["directChecks"] for k in flags), "主线直接检查减少")
    for key in decisions if revisions is None else ():
        previous = verdicts[key].get("previous", {})
        _require(
            {k: v for k, v in previous.items() if k != "origin"} == acceptance[key], f"{key} 验收历史不符"
        )
    reasons = defaultdict(list)
    if import_status is not None:
        for owner in operations["H079"]["owners"]:
            reasons[owner].append("H079.behavior")
    for group, changes in (
        ("feature", changed),
        ("acceptance", decisions),
        ("task", assignments),
        ("independent", _changes(independent, roles)),
    ):
        for key, fields in changes.items():
            reasons[key].extend(f"{group}.{field}" for field in fields)
    via_web = set()
    for action, fields in actions.items():
        for owner in active[action]["features"]:
            reasons[owner].extend(f"{action}.{field}" for field in fields)
            via_web.add(owner)
    affected = [key for key in queue if key in reasons]
    counts = (
        len(changed),
        len(actions),
        len(decisions),
        len(flags),
        len(changed.keys() & queue.keys()),
        len((via_web - changed.keys()) & queue.keys()),
        len(affected),
    )
    if rules:
        _require(
            assignments == {k: ["operations"] for k in ("F11-023", "F11-024", "F11-030")}, "017 队列变更不符"
        )
        _require(counts == (37, 52, 24, 0, 25, 1, 26), f"017 增量不符 {counts}")
    elif revisions is not None:
        # These H descriptions clarify individual F/W conditions. They do not
        # reassign every consumer of a shared read such as H027 or H045.
        _require(
            counts == (33, 126, 33, 0, 24, 5, 29) and not assignments and independent == roles,
            f"023 增量不符 {counts}",
        )
    elif import_status is not None:
        _require(
            counts == (0, 0, 0, 0, 0, 0, 6)
            and interactions == latest
            and independent == roles
            and not assignments,
            f"H079 增量不符 {counts}",
        )
    elif refresh is None:
        _require(counts == (41, 62, 5, 4, 27, 4, 31), f"基线增量不符 {counts}")
    else:
        # The same feature changed in BASE-04. Comparing only the two endpoints
        # would hide this second revision behind the original set of 31 reviews.
        key = refresh["id"]
        _require(
            counts == (1, 0, 0, 0, 1, 0, 1)
            and interactions == latest
            and independent == roles
            and changed == {key: ["failure", "revision"]},
            f"相邻清单增量不符 {counts}",
        )
        _require(
            refresh["kind"] == "修订"
            and refresh["prior"] == {field: features[key][field] for field in changed[key]}
            and refresh["commit"] == current[key]["revision"],
            f"{key} 修订历史不符",
        )
    return {
        "affected": affected,
        **({"changedOperations": ["H079"]} if import_status is not None else {}),
        **({"changedOperations": list(changed_api)} if revisions is not None else {}),
        "changedFeatures": list(changed),
        "changedInteractions": list(actions),
        "changedAcceptance": list(decisions),
        "directChecks": list(flags),
        "reasons": {key: reasons[key] for key in affected},
    }
